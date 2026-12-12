"""Read-only policy routes: the policy catalog and a hybrid search over one policy version.

The catalog is read from knowledge_base/manifest.json. Search uses the same dense + BM25
retrieval as the claim pipeline, so reviewers can see what RAG would return for a query.
"""

import json
import logging
from contextlib import nullcontext
from pathlib import Path

import anyio
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import ValidationError

from ..schemas import ClaimIntake
from ..schemas.api import PolicyCatalogResponse, PolicyClauseSummary, PolicySummary
from ..schemas.evidence import RankedEvidence
from ..services.rag.retriever import retrieve
from ..services.rules.engine import PolicyDataError
from .uploads import kb_path

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])

SYNTHETIC_NOTICE = (
    "Synthetic demonstration only: all member/claim records and executable policy rules are synthetic. "
    "No real patient data or production insurance advice."
)


def load_policies(kb: Path) -> PolicyCatalogResponse:
    """Read every policy in the knowledge base, with its wording and provenance."""

    def read(path: str) -> dict:
        return json.loads((kb / path).read_text(encoding="utf-8"))

    try:
        manifest = read("manifest.json")
        summaries = []
        for entry in manifest["policies"]:
            doc, rules = read(entry["document"]), read(entry["rules"])
            summaries.append(
                PolicySummary(
                    policy_id=doc["policy_id"],
                    policy_version=doc["policy_version"],
                    source_type=doc["source_type"],
                    title=doc["title"],
                    provenance=doc.get("provenance") or doc.get("publisher"),
                    url=doc.get("url"),
                    effective_from=doc.get("effective_from"),
                    effective_through=doc.get("effective_through"),
                    usage=doc.get("usage"),
                    clauses=[
                        PolicyClauseSummary(
                            clause_id=c["clause_id"], section=c.get("section"), page=c.get("page"), text=c["text"]
                        )
                        for c in doc["clauses"]
                    ],
                    status="Verified rules" if doc["source_type"] == "synthetic_policy" else "Limited public excerpt",
                    unsupported_notes=list(rules.get("unsupported", [])),
                )
            )
        history = manifest.get("historical_context")
        count = len(read(history["file"]).get("examples", [])) if history else 0
        return PolicyCatalogResponse(
            synthetic_only_notice=SYNTHETIC_NOTICE, policies=summaries, historical_examples_count=count
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValidationError) as exc:
        raise PolicyDataError("Could not load policy catalog") from exc


@router.get("", response_model=PolicyCatalogResponse)
async def list_policies(request: Request) -> PolicyCatalogResponse:
    """The policy catalog for the Policies page."""
    try:
        return await anyio.to_thread.run_sync(load_policies, kb_path(request))
    except PolicyDataError as exc:
        logger.error("Failed to load policy catalog")
        raise HTTPException(status_code=500, detail="Policy knowledge base could not be loaded.") from exc


@router.get("/{policy_id}/{version}/search", response_model=list[RankedEvidence])
def search_policy(request: Request, policy_id: str, version: str, q: str = Query(min_length=1, max_length=1000)):
    """Hybrid search inside one policy version, showing the scores."""
    if not any(
        (p.policy_id, p.policy_version) == (policy_id, version) for p in load_policies(kb_path(request)).policies
    ):
        raise HTTPException(404, "Policy version not found.")
    state = request.app.state
    client, embeddings = getattr(state, "qdrant_client", None), getattr(state, "embeddings", None)
    if client is None or embeddings is None:
        raise HTTPException(503, "Policy search is not configured. Set CLAIMS_PROVIDER_API_KEY and index the policies.")
    if not q.strip():
        raise HTTPException(422, "Enter a search term.")
    try:
        with getattr(state, "qdrant_lock", None) or nullcontext():
            return retrieve(
                client,
                state.settings.qdrant_collection,
                embeddings.embed,
                ClaimIntake(claim_id="search", narrative=q),
                policy_id,
                version,
            )
    except Exception as exc:
        raise HTTPException(503, "Policy search failed. Check the index and embedding provider.") from exc
