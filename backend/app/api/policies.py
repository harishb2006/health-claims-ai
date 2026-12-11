"""Admin publication and read-only inspection of the policy search index."""
import hmac
import re
from contextlib import nullcontext
from datetime import date

import anyio
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import APIKeyHeader
from qdrant_client import models
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ..schemas import ClaimIntake
from ..schemas.api import IndexProgress, PolicyClauseSummary, PolicySummary
from ..schemas.evidence import RankedEvidence
from ..services.document_processor import MAX_BYTES
from ..services.policy_library import POLICY_PDF_MAX_BYTES, VersionConflict, index_progress, prepare_policy, publish_policy, published_policies
from ..services.retrieval_service import retrieve
from .claims import _kb_path, _load_policies, _read_bounded_upload

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])


def _index(request):
    state = request.app.state
    if getattr(state, "qdrant_client", None) is None:
        raise HTTPException(503, "Policy index unavailable. Configure Qdrant and the embedding provider.")
    return state.qdrant_client


def _embeddings(request):
    embeddings = getattr(request.app.state, "embeddings", None)
    if embeddings is None:
        raise HTTPException(503, "Configure the server embedding provider to index or search policies.")
    return embeddings


def _scope(request, policy_id, version):
    settings = request.app.state.settings
    for policy in _load_policies(_kb_path(request)).policies:
        if (policy.policy_id, policy.policy_version) == (policy_id, version):
            return settings.qdrant_collection, False
    for policy in published_policies(settings.policy_catalog_path):
        if (policy.policy_id, policy.policy_version) == (policy_id, version):
            return settings.qdrant_collection + "_uploads", True
    raise HTTPException(404, "Policy version not found.")


ADMIN_HEADER = APIKeyHeader(name="X-Admin-Key", auto_error=False)
UPLOAD_FIELDS = {
    "policy_id": {"type": "string"}, "policy_version": {"type": "string"}, "name": {"type": "string"},
    "effective_from": {"type": "string", "format": "date"},
    "effective_through": {"type": "string", "format": "date"},
    "file": {"type": "string", "format": "binary"},
}


@router.post("", response_model=PolicySummary, openapi_extra={"requestBody": {"required": True, "content": {
    "multipart/form-data": {"schema": {"type": "object", "properties": UPLOAD_FIELDS, "required": list(UPLOAD_FIELDS)}}
}}})
async def upload_policy(request: Request, admin_key: str | None = Depends(ADMIN_HEADER)):
    settings = request.app.state.settings
    secret = settings.policy_admin_key
    if not secret or not secret.get_secret_value():
        raise HTTPException(503, "Policy uploads are disabled. Configure the server policy admin key.")
    if not hmac.compare_digest((admin_key or "").encode(),
                               secret.get_secret_value().encode()):
        raise HTTPException(403, "Enter a valid policy admin key.")
    if request.headers.get("content-type", "").partition(";")[0] != "multipart/form-data":
        raise HTTPException(415, "Use a multipart policy upload.")

    class BodyTooLarge(MultiPartException):
        pass

    async def bounded_body():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > POLICY_PDF_MAX_BYTES + 16384:
                raise BodyTooLarge("Policy upload exceeds the 32 MiB limit.")
            yield chunk

    try:
        form = await MultiPartParser(request.headers, bounded_body(), max_files=1,
                                     max_fields=5, max_part_size=1024).parse()
    except BodyTooLarge as exc:
        raise HTTPException(413, exc.message) from exc
    except MultiPartException as exc:
        raise HTTPException(400, "Invalid multipart policy upload.") from exc
    try:
        try:
            policy_id, version, name, start, end = [form[key].strip() for key in
                ("policy_id", "policy_version", "name", "effective_from", "effective_through")]
            start, end = date.fromisoformat(start), date.fromisoformat(end)
            file = form["file"]
            if not isinstance(file, UploadFile) or not name or len(name) > 160 or end < start:
                raise ValueError
            if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", s) for s in (policy_id, version)):
                raise ValueError
        except (KeyError, AttributeError, ValueError):
            raise HTTPException(422, "Provide a file, policy ID, version, name and valid effective date range.")
        mime = (file.content_type or "").partition(";")[0].strip().lower()
        upload = await _read_bounded_upload(file, max_bytes=POLICY_PDF_MAX_BYTES if mime == "application/pdf" else MAX_BYTES)
    finally:
        await form.close()
    if upload.mime_type not in {"text/plain", "application/pdf"}:
        raise HTTPException(415, "Upload a TXT or text-based PDF policy.")

    def index():
        if any(p.policy_id == policy_id for p in _load_policies(_kb_path(request)).policies):
            raise HTTPException(409, "This policy ID belongs to the built-in rule catalog. Choose another ID.")
        try:
            policy = prepare_policy(upload, policy_id, version, name, start, end)
        except UnicodeError as exc:
            raise HTTPException(422, "TXT policies must use UTF-8 encoding.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        client, embeddings = _index(request), _embeddings(request)
        try:
            with getattr(request.app.state, "qdrant_lock", None) or nullcontext():
                publish_policy(policy, settings, client, embeddings)
        except VersionConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(503, "Indexing failed. Check storage and embedding configuration, then retry.") from exc
        return policy

    return await anyio.to_thread.run_sync(index)


@router.get("/{policy_id}/{version}/progress", response_model=IndexProgress)
def upload_progress(request: Request, policy_id: str, version: str):
    return index_progress(request.app.state.settings.policy_catalog_path, policy_id, version)


@router.get("/{policy_id}/{version}/clauses", response_model=list[PolicyClauseSummary])
def indexed_clauses(request: Request, policy_id: str, version: str):
    collection, uploaded = _scope(request, policy_id, version)
    client = _index(request)
    scope = models.Filter(must=[
        models.FieldCondition(key=key, match=models.MatchValue(value=value))
        for key, value in (("policy_id", policy_id), ("policy_version", version), ("binding", not uploaded))
    ])
    try:
        with getattr(request.app.state, "qdrant_lock", None) or nullcontext():
            points = []
            offset = None
            while True:
                batch, offset = client.scroll(collection, scroll_filter=scope, limit=100, offset=offset,
                                              with_payload=True, with_vectors=False)
                points.extend(batch)
                if offset is None:
                    break
        clauses = [PolicyClauseSummary(**{key: p.payload.get(key) for key in PolicyClauseSummary.model_fields})
                   for p in points]
        return sorted(clauses, key=lambda c: (c.page or 0, c.clause_id))
    except Exception as exc:
        raise HTTPException(503, "Could not read indexed clauses. Check that the policy index is available.") from exc


@router.get("/{policy_id}/{version}/search", response_model=list[RankedEvidence])
def search_policy(request: Request, policy_id: str, version: str, q: str = Query(min_length=1, max_length=1000)):
    collection, uploaded = _scope(request, policy_id, version)
    client, embeddings = _index(request), _embeddings(request)
    if not q.strip():
        raise HTTPException(422, "Enter a search term.")
    try:
        with getattr(request.app.state, "qdrant_lock", None) or nullcontext():
            return retrieve(client, collection, embeddings.embed, ClaimIntake(claim_id="search", narrative=q),
                            policy_id, version, searchable_only=uploaded)
    except Exception as exc:
        raise HTTPException(503, "Policy search failed. Check the index and embedding provider.") from exc
