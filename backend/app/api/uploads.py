"""Request helpers shared by the claim routes.

Reads a JSON or multipart claim with bounded file uploads, pairs each file with its declared
document, runs the pipeline under the local Qdrant lock, and maps failures to safe HTTP errors.
"""

import logging
from pathlib import Path

from fastapi import HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from ..core.config import Settings
from ..pipeline.adjudication import PipelineDeps, UploadedDocument, default_transcriber, run_adjudication_pipeline
from ..schemas import ClaimIntake, SupportingDocument
from ..services.documents.reader import MAX_BYTES, MAX_PAGES
from ..services.llm.explainer import AdjudicationError
from ..services.llm.extractor import ExtractionError
from ..services.rag.retriever import RetrievalError
from ..services.rules.engine import PolicyDataError
from ..services.rules.facts import KB
from ..services.rules.verifier import VerificationError

logger = logging.getLogger(__name__)

ADJUDICATE_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/ClaimIntake"}},
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["claim"],
                    "properties": {
                        "claim": {"type": "string", "description": "JSON-encoded ClaimIntake payload."},
                        "files": {
                            "type": "array",
                            "items": {"type": "string", "format": "binary"},
                            "description": "Optional supporting documents (TXT, PDF, JPEG, PNG).",
                        },
                    },
                }
            },
        },
    }
}


def kb_path(request: Request) -> Path:
    return getattr(request.app.state, "knowledge_base", KB)


def settings_for(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if isinstance(settings, Settings) else Settings()


def pipeline_deps(request: Request) -> PipelineDeps:
    """The models and search the pipeline uses, set up at startup."""
    deps = getattr(request.app.state, "pipeline_deps", None)
    if deps is not None:
        return deps
    return PipelineDeps(transcribe=default_transcriber(settings_for(request)), knowledge_base=kb_path(request))


def run_locked(lock, claim: ClaimIntake, uploads: list[UploadedDocument], deps: PipelineDeps):
    """Run the pipeline; the local on-disk Qdrant client allows one user at a time."""
    if lock is None:
        return run_adjudication_pipeline(claim, uploads, deps=deps)
    with lock:
        return run_adjudication_pipeline(claim, uploads, deps=deps)


async def read_bounded_upload(upload: UploadFile, *, max_bytes: int = MAX_BYTES) -> UploadedDocument:
    """Read an uploaded file, stopping as soon as it is too large."""
    filename = Path(upload.filename or "document").name or "document"
    mime = (upload.content_type or "").partition(";")[0].strip().lower()
    too_big = f"Uploaded document exceeds the {max_bytes // 1024**2} MiB limit."
    if upload.size is not None and upload.size > max_bytes:
        raise HTTPException(status_code=413, detail=too_big)
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=too_big)
    if not data:
        raise HTTPException(status_code=400, detail="Empty or oversized document")
    return UploadedDocument(document_id=filename, filename=filename, mime_type=mime, data=data)


def _attach(upload: UploadedDocument, document_id: str) -> UploadedDocument:
    return UploadedDocument(
        document_id=document_id, filename=upload.filename, mime_type=upload.mime_type, data=upload.data
    )


def pair_uploads(claim: ClaimIntake, uploads: list[UploadedDocument]) -> tuple[ClaimIntake, list[UploadedDocument]]:
    """Match files to declared documents by file name, then fill remaining slots in order."""
    if not uploads:
        return claim, []
    if len(uploads) > MAX_PAGES:
        raise HTTPException(status_code=413, detail="Too many uploaded supporting documents.")
    if not claim.documents:
        docs = [SupportingDocument(document_id=f"doc-{i}", file_name=u.filename) for i, u in enumerate(uploads, 1)]
        return claim.model_copy(update={"documents": docs}), [_attach(u, d.document_id) for u, d in zip(uploads, docs)]
    if len(uploads) > len(claim.documents):
        raise HTTPException(status_code=400, detail="Uploaded files exceed declared claim documents.")
    remaining, paired, unmatched = list(claim.documents), [], []
    for upload in uploads:
        match = next((d for d in remaining if d.file_name and d.file_name == upload.filename), None)
        if match is None:
            unmatched.append(upload)
            continue
        remaining.remove(match)
        paired.append(_attach(upload, match.document_id))
    paired.extend(_attach(u, d.document_id) for u, d in zip(unmatched, remaining))
    return claim, paired


def _parse_claim(raw: str | bytes) -> ClaimIntake:
    """Turn the claim JSON into a validated ClaimIntake."""
    try:
        return ClaimIntake.model_validate_json(raw)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc


async def _read_uploads(items: list) -> list[UploadedDocument]:
    """Read each file, enforcing the file count, per-file size and combined size limits."""
    if len(items) > MAX_PAGES:
        raise HTTPException(status_code=413, detail="Too many uploaded supporting documents.")
    uploads, total = [], 0
    for item in items:
        uploads.append(await read_bounded_upload(item))
        total += len(uploads[-1].data)
        if total > MAX_BYTES * 2:
            raise HTTPException(status_code=413, detail="Combined uploaded documents exceed size limit.")
    return uploads


async def _parse_multipart(request: Request) -> tuple[ClaimIntake, list[UploadedDocument]]:
    """Read the claim and its files from a form upload, checking every limit."""
    form = await request.form()
    items = [i for i in form.getlist("files") if isinstance(i, (UploadFile, StarletteUploadFile))]
    try:
        raw = form.get("claim")
        if not isinstance(raw, str) or not raw.strip():
            raise RequestValidationError(
                [{"loc": ("body", "claim"), "msg": "Missing claim JSON", "type": "value_error"}]
            )
        return _parse_claim(raw), await _read_uploads(items)
    finally:
        for item in items:
            await item.close()


async def parse_adjudicate_request(request: Request) -> tuple[ClaimIntake, list[UploadedDocument]]:
    """Accept application/json (claim only) or multipart/form-data ("claim" JSON + "files")."""
    content_type = (request.headers.get("content-type") or "").partition(";")[0].strip().lower()
    if content_type == "application/json":
        body = await request.body()
        if len(body) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Request payload exceeds maximum supported size.")
        claim, uploads = _parse_claim(body), []
    elif content_type == "multipart/form-data":
        claim, uploads = await _parse_multipart(request)
    else:
        raise HTTPException(
            status_code=415, detail="Unsupported content type; use application/json or multipart/form-data."
        )
    return pair_uploads(claim, uploads)


def describe_pipeline_error(exc: Exception) -> tuple[int, str]:
    """Turn a pipeline failure into (HTTP status, safe message); never echoes document text."""
    if isinstance(exc, TimeoutError):
        return 504, "Claim adjudication timed out."
    cause = exc
    while cause is not None:
        if "RESOURCE_EXHAUSTED" in str(cause):
            return 429, "The AI provider's rate limit was reached. Wait a minute and adjudicate again."
        cause = cause.__cause__
    if isinstance(exc, ValueError):
        return (413 if "oversized" in str(exc).lower() else 400), str(exc)
    if isinstance(exc, RetrievalError):
        return 503, "Policy retrieval service unavailable."
    if isinstance(exc, ExtractionError):
        msg = str(exc).lower()
        if "invalid structured" in msg or "matching source quote" in msg:
            return 502, "Entity extraction returned invalid output."
        return 503, "Claim extraction service unavailable."
    if isinstance(exc, AdjudicationError):
        return 503, "Adjudication service unavailable."
    if isinstance(exc, (VerificationError, PolicyDataError)):
        return 500, "Verification or policy data error."
    return 500, "Adjudication processing failed."
