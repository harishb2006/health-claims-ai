"""The FastAPI application: start here.

lifespan() connects to MongoDB and the policy search store when the server starts and closes them
when it stops. create_app() adds CORS, the rate limit, the routes and the safe error messages.
"""

import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic.json_schema import models_json_schema
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError
from qdrant_client import QdrantClient

from .api.claims import router as claims_router
from .api.health import router as health_router
from .api.policies import router as policies_router
from .api.rate_limit import CLIENT_HEADER, rate_limit_middleware
from .api.samples import router as samples_router
from .core.config import Settings
from .pipeline.adjudication import PipelineDeps, default_transcriber, make_retriever
from .schemas import AdjudicationResponse, ClaimIntake, ExtractedClaimEntities, PolicyClause
from .services.llm.clinical_review import live_reviewer
from .services.llm.decision_review import live_decision_review
from .services.rag.embeddings import GeminiEmbeddings
from .services.rag.exclusion_screen import live_screen
from .services.rag.indexer import index_policies
from .services.rag.policy_agent import live_policy_agent
from .services.rag.retriever import RetrievalError
from .services.rules.facts import KB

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


def _remote_retriever(app: FastAPI, settings: Settings):
    """Policy search on a hosted Qdrant server (CLAIMS_QDRANT_URL). It is indexed separately."""
    api_key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    app.state.qdrant_client = QdrantClient(
        url=settings.qdrant_url, api_key=api_key, timeout=min(30, max(5, int(settings.request_timeout_seconds)))
    )
    if not settings.provider_api_key:
        return _missing_embedding_retriever
    app.state.embeddings = GeminiEmbeddings(settings)
    return make_retriever(app.state.qdrant_client, settings.qdrant_collection, app.state.embeddings.embed)


async def _local_retriever(app: FastAPI, settings: Settings):
    """Policy search in a folder on disk, built at startup if missing. None means search is off."""
    if not settings.provider_api_key:
        return None
    path = settings.qdrant_path or str(Path(__file__).resolve().parents[1] / ".qdrant")
    client = app.state.qdrant_client = QdrantClient(path=str(Path(path)))
    embeddings = app.state.embeddings = GeminiEmbeddings(settings)
    app.state.qdrant_lock = threading.Lock()  # the on-disk store allows one user at a time
    ready = client.collection_exists(settings.qdrant_collection)
    if not ready and settings.auto_index:
        ready = await anyio.to_thread.run_sync(_build_index, client, settings.qdrant_collection, embeddings)
    return make_retriever(client, settings.qdrant_collection, embeddings.embed) if ready else None


def _live_pipeline_deps(settings: Settings, retriever) -> PipelineDeps:
    """The real models behind the pipeline. Tests replace these with fakes."""
    return PipelineDeps(
        transcribe=default_transcriber(settings),
        retrieve=retriever,
        # "light" mode saves model calls: one direct exclusion check instead of the searching agent.
        policy_agent=live_policy_agent(settings) if settings.agent_mode == "full" else None,
        screen_exclusions=live_screen(settings),
        review_claim=live_reviewer(settings),
        review_decision=live_decision_review(settings),
        knowledge_base=KB,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open the database and search index at startup and close them at shutdown."""
    settings = app.state.settings
    app.state.knowledge_base = KB
    app.state.claim_tasks = {}
    app.state.qdrant_client = app.state.embeddings = app.state.qdrant_lock = None

    mongo = AsyncMongoClient(settings.mongodb_uri.get_secret_value(), serverSelectionTimeoutMS=3000)
    app.state.claim_records = mongo[settings.mongodb_database]["claims"]
    try:
        if settings.qdrant_url:
            retriever = _remote_retriever(app, settings)
        else:
            retriever = await _local_retriever(app, settings)
        app.state.pipeline_deps = _live_pipeline_deps(settings, retriever)
        yield
    finally:
        for task in list(app.state.claim_tasks.values()):
            task.cancel()
        await mongo.close()
        if app.state.qdrant_client is not None:
            app.state.qdrant_client.close()
        if app.state.embeddings is not None:
            app.state.embeddings.client.close()


async def database_unavailable(request: Request, exc: PyMongoError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "Claim storage unavailable. Check MongoDB and retry."})


async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Name only fields this service defines; errors may contain document text or identifiers."""
    logger.warning("Request validation failed")
    known = {*ExtractedClaimEntities.model_fields, "entities", "claim_id", "narrative", "documents"}
    problems = [
        f"{error['loc'][-1]}: {error['msg']}"
        for error in exc.errors()
        if error.get("loc") and error["loc"][-1] in known
    ]
    detail = "Invalid request data" + (f". {'; '.join(problems[:5])}" if problems else "")
    return JSONResponse(status_code=422, content={"detail": detail})


def _add_contract_schemas(application: FastAPI) -> None:
    """Show the claim and decision models in /docs; the routes read the raw request, so FastAPI misses them."""

    def openapi():
        """Describe the file upload form in the API documentation."""
        spec = FastAPI.openapi(application)
        schemas = spec.setdefault("components", {}).setdefault("schemas", {})
        missing = [
            (model, mode)
            for model, mode in (
                (ClaimIntake, "validation"),
                (PolicyClause, "validation"),
                (AdjudicationResponse, "serialization"),
            )
            if model.__name__ not in schemas
        ]
        if missing:
            _, contracts = models_json_schema(missing, ref_template="#/components/schemas/{model}")
            schemas.update(contracts["$defs"])
        return spec

    application.openapi = openapi


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app: middleware, routes and error handling."""
    cfg = settings or Settings()
    application = FastAPI(title=cfg.app_name, version="0.1.0", lifespan=lifespan)
    application.state.settings = cfg

    # Added before CORS so CORS wraps it and the browser can read a 429 message.
    application.middleware("http")(rate_limit_middleware(cfg))
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept", CLIENT_HEADER],
    )

    for router in (health_router, samples_router, claims_router, policies_router):
        application.include_router(router)
    application.add_exception_handler(PyMongoError, database_unavailable)
    application.add_exception_handler(RequestValidationError, invalid_request)
    _add_contract_schemas(application)
    return application


app = create_app()
