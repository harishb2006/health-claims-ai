"""FastAPI application: starts MongoDB, Qdrant and the embedding client, then mounts the routes.

Also sets restrictive CORS, a safe validation-error message (field names only, never input
values) and adds the claim/response schemas to the OpenAPI document.
"""
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic.json_schema import models_json_schema
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError
from qdrant_client import QdrantClient

import anyio

from .api.claims import router as claims_router
from .api.rate_limit import RateLimiter, rate_limit_middleware
from .api.policies import router as policies_router
from .api.health import router as health_router
from .api.samples import router as samples_router
from .core.config import Settings
from .pipeline.adjudication import PipelineDeps, default_transcriber, make_retriever
from .schemas import AdjudicationResponse, ClaimIntake, ExtractedClaimEntities, PolicyClause
from .services.llm.clinical_review import live_reviewer
from .services.rag.exclusion_screen import live_screen
from .services.llm.explainer_agent import live_agent
from .services.rules.facts import KB
from .services.rag.embeddings import GeminiEmbeddings
from .services.rag.indexer import index_policies
from .services.rag.retriever import RetrievalError

logger = logging.getLogger(__name__)
startup_log = logging.getLogger("uvicorn.error")  # shown in the server log by default


def _build_index(client: QdrantClient, collection: str, embeddings: GeminiEmbeddings) -> bool:
    """Index the knowledge base into an empty local store. A failure leaves search off, not the app down."""
    try:
        count = index_policies(client, collection, KB, embeddings.embed, embeddings.dimensions)
        startup_log.info("Indexed %d policy records into %s", count, collection)
        return True
    except Exception as exc:  # provider or disk failure: start without retrieval
        startup_log.error("Startup indexing failed (%s); policy search is disabled until restart", type(exc).__name__)
        try:
            if client.collection_exists(collection):
                client.delete_collection(collection)  # never keep a half-built index
        except Exception:
            pass
        return False


def _missing_embedding_retriever(claim, policy_id, policy_version):
    raise RetrievalError("Set CLAIMS_PROVIDER_API_KEY when using an external Qdrant endpoint.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    app.state.settings = settings
    app.state.knowledge_base = KB
    app.state.qdrant_lock = None
    app.state.claim_tasks = {}

    qdrant_client: QdrantClient | None = None
    embeddings: GeminiEmbeddings | None = None
    retriever = None

    mongo = AsyncMongoClient(settings.mongodb_uri.get_secret_value(), serverSelectionTimeoutMS=3000)
    app.state.claim_records = mongo[settings.mongodb_database]["claims"]
    try:
        if settings.qdrant_url:
            qdrant_api_key = (
                settings.qdrant_api_key.get_secret_value()
                if settings.qdrant_api_key
                else None
            )
            qdrant_client = QdrantClient(
                url=settings.qdrant_url,
                api_key=qdrant_api_key,
                timeout=min(30, max(5, int(settings.request_timeout_seconds))),
            )
            if settings.provider_api_key:
                embeddings = GeminiEmbeddings(settings)
                retriever = make_retriever(qdrant_client, settings.qdrant_collection, embeddings.embed)
            else:
                retriever = _missing_embedding_retriever
        else:
            local_path = (
                Path(settings.qdrant_path)
                if settings.qdrant_path
                else Path(__file__).resolve().parents[1] / ".qdrant"
            )
            if settings.provider_api_key:
                qdrant_client = QdrantClient(path=str(local_path))
                embeddings = GeminiEmbeddings(settings)
                app.state.qdrant_lock = threading.Lock()
                ready = qdrant_client.collection_exists(settings.qdrant_collection)
                if not ready and settings.auto_index:
                    ready = await anyio.to_thread.run_sync(
                        _build_index, qdrant_client, settings.qdrant_collection, embeddings)
                if ready:
                    retriever = make_retriever(qdrant_client, settings.qdrant_collection, embeddings.embed)

        app.state.qdrant_client = qdrant_client
        app.state.embeddings = embeddings
        app.state.pipeline_deps = PipelineDeps(
            transcribe=default_transcriber(settings),
            retrieve=retriever,
            review_claim=live_reviewer(settings),
            screen_exclusions=live_screen(settings),
            explain_agent=live_agent(settings),
            knowledge_base=KB,
        )
        yield
    finally:
        for task in list(getattr(app.state, "claim_tasks", {}).values()):
            task.cancel()
        await mongo.close()
        if qdrant_client is not None:
            qdrant_client.close()
        if embeddings is not None:
            embeddings.client.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    application = FastAPI(title=cfg.app_name, version="0.1.0", lifespan=lifespan)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    limiter = RateLimiter(cfg.rate_limit_requests, cfg.rate_limit_window_seconds)
    application.middleware("http")(rate_limit_middleware(limiter, cfg.trust_forwarded_for))

    application.include_router(health_router)
    application.include_router(samples_router)
    application.include_router(claims_router)
    application.include_router(policies_router)
    application.state.settings = cfg

    @application.exception_handler(PyMongoError)
    async def database_unavailable(request: Request, exc: PyMongoError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "Claim storage unavailable. Check MongoDB and retry."})


    def contract_openapi():
        spec = FastAPI.openapi(application)
        schemas = spec.setdefault("components", {}).setdefault("schemas", {})
        missing = [
            item
            for item in (
                (ClaimIntake, "validation"),
                (PolicyClause, "validation"),
                (AdjudicationResponse, "serialization"),
            )
            if item[0].__name__ not in schemas
        ]
        if missing:
            _, contracts = models_json_schema(
                missing,
                ref_template="#/components/schemas/{model}",
            )
            schemas.update(contracts["$defs"])
        return spec

    application.openapi = contract_openapi

    @application.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Validation errors may contain raw document text or identifiers.
        logger.warning("Request validation failed")
        # Name only fields this service defines; never echo what the user typed.
        known = {*ExtractedClaimEntities.model_fields, "entities", "claim_id", "narrative", "documents"}
        problems = [f"{error['loc'][-1]}: {error['msg']}" for error in exc.errors()
                    if error.get("loc") and error["loc"][-1] in known]
        detail = "Invalid request data" + (f". {'; '.join(problems[:5])}" if problems else "")
        return JSONResponse(status_code=422, content={"detail": detail})

    return application


app = create_app()
