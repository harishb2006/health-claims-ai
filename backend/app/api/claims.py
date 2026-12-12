"""Versioned API endpoints for policies, document extraction, demo claims, and adjudication."""
import asyncio
import json
import logging
import threading
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.datastructures import UploadFile as StarletteUploadFile

from ..core.config import Settings
from ..pipeline.adjudication import (
    PipelineDeps,
    UploadedDocument,
    default_transcriber,
    run_adjudication_pipeline,
)
from ..schemas import AdjudicationResponse, ClaimIntake, Decision, SupportingDocument
from ..schemas.api import (
    DemoClaimSample,
    DemoClaimsResponse,
    DocumentExtractionResponse,
    ExtractedPage,
    PolicyCatalogResponse,
    PolicyClauseSummary,
    PolicySummary,
)
from ..services.adjudicator import AdjudicationError
from ..services.claim_validator import KB
from ..services.document_processor import MAX_BYTES, MAX_PAGES, extract_document
from ..services.entity_extractor import ExtractionError
from ..services.retrieval_service import RetrievalError
from ..services.policy_library import published_policies
from ..services.rule_engine import PolicyDataError
from ..services.verifier import VerificationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["claims"])

SYNTHETIC_NOTICE = (
    "Synthetic demonstration only: all member/claim records and DEMO-CARE policy rules are synthetic. "
    "No real patient data or production insurance advice."
)

ADJUDICATE_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {"$ref": "#/components/schemas/ClaimIntake"},
            },
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["claim"],
                    "properties": {
                        "claim": {
                            "type": "string",
                            "description": "JSON-encoded ClaimIntake payload.",
                        },
                        "files": {
                            "type": "array",
                            "items": {"type": "string", "format": "binary"},
                            "description": "Optional supporting documents (TXT, PDF, JPEG, PNG).",
                        },
                    },
                },
            },
        },
    }
}


def _kb_path(request: Request) -> Path:
    return getattr(request.app.state, "knowledge_base", KB)


def _settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    return settings if isinstance(settings, Settings) else Settings()


def _pipeline_deps(request: Request) -> PipelineDeps:
    deps = getattr(request.app.state, "pipeline_deps", None)
    if deps is not None:
        return deps
    settings = _settings(request)
    return PipelineDeps(transcribe=default_transcriber(settings), knowledge_base=_kb_path(request))


async def _read_bounded_upload(upload: UploadFile, *, max_bytes: int = MAX_BYTES) -> UploadedDocument:
    filename = Path(upload.filename or "document").name or "document"
    mime = (upload.content_type or "").partition(";")[0].strip().lower()
    if upload.size is not None and upload.size > max_bytes:
        raise HTTPException(status_code=413, detail=f"Uploaded document exceeds the {max_bytes // 1024**2} MiB limit.")
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Uploaded document exceeds the {max_bytes // 1024**2} MiB limit.")
    if not data:
        raise HTTPException(status_code=400, detail="Empty or oversized document")
    return UploadedDocument(document_id=filename, filename=filename, mime_type=mime, data=data)


def _load_policies(kb: Path) -> PolicyCatalogResponse:
    def read(path: str) -> dict:
        return json.loads((kb / path).read_text(encoding="utf-8"))

    try:
        manifest = read("manifest.json")
        summaries: list[PolicySummary] = []
        for entry in manifest["policies"]:
            doc = read(entry["document"])
            rules = read(entry["rules"])
            clauses = [
                PolicyClauseSummary(
                    clause_id=c["clause_id"],
                    section=c.get("section"),
                    page=c.get("page"),
                    text=c["text"],
                )
                for c in doc["clauses"]
            ]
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
                    clauses=clauses,
                    status="Verified rules" if doc["source_type"] == "synthetic_policy" else "Limited public excerpt",
                    unsupported_notes=list(rules.get("unsupported", [])),
                )
            )
        history_count = 0
        if manifest.get("historical_context"):
            history = read(manifest["historical_context"]["file"])
            history_count = len(history.get("examples", []))
        return PolicyCatalogResponse(
            synthetic_only_notice=SYNTHETIC_NOTICE,
            policies=summaries,
            historical_examples_count=history_count,
        )
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValidationError) as exc:
        raise PolicyDataError("Could not load policy catalog") from exc


def _build_demo_claims(kb: Path) -> DemoClaimsResponse:
    try:
        history = json.loads((kb / "historical_examples/demo-care.json").read_text(encoding="utf-8"))
        policy_id = history["policy_id"]
        examples = {row["example_id"]: row for row in history["examples"]}
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise PolicyDataError("Could not load demo claims") from exc

    def from_example(sample_id: str, title: str, description: str, row_id: str) -> DemoClaimSample:
        row = examples[row_id]
        facts = dict(row["facts"], policy_id=policy_id)
        facts["service_start"] = facts.pop("service_date")
        facts["procedure"] = facts.pop("service")
        return DemoClaimSample(
            sample_id=sample_id,
            title=title,
            description=description,
            expected_decision=Decision(row["expected"]["decision"]),
            claim=ClaimIntake(claim_id=f"DEMO-{row_id}", entities=facts),
        )

    samples = [
        from_example(
            "demo-approve-emergency",
            "Emergency care — Full Approval",
            "Active member emergency visit within 2026 policy term; zero deductible and zero copay.",
            "HIST-01",
        ),
        from_example(
            "demo-partial-inpatient",
            "Inpatient care — Partial Approval",
            "Inpatient stay after 30-day wait: INR 1,000 deductible and 10% half-up copay leave INR 8,100.",
            "HIST-02",
        ),
        from_example(
            "demo-reject-cosmetic",
            "Elective cosmetic — Rejection",
            "Elective cosmetic procedure is expressly excluded even in an inpatient setting (INR 0 payable).",
            "HIST-03",
        ),
        from_example(
            "demo-missing-prior-payments",
            "Unknown prior payments — Needs More Information",
            "Prior annual payments are null; deterministic rules require clarification instead of assuming zero.",
            "HIST-04",
        ),
        DemoClaimSample(
            sample_id="demo-partial-annual-cap",
            title="Inpatient cap + annual limit — Partial Approval",
            description="INR 51,000 inpatient bill with INR 75,000 prior annual payments caps payable at INR 25,000.",
            expected_decision=Decision.PARTIALLY_APPROVE,
            claim=ClaimIntake(
                claim_id="DEMO-CAP-01",
                entities={
                    "policy_id": "DEMO-CARE",
                    "active_member": True,
                    "enrolled_on": "2026-01-01",
                    "service_start": "2026-04-10",
                    "procedure": "inpatient",
                    "elective_cosmetic": False,
                    "billed_amount": "51000.00",
                    "currency": "INR",
                    "prior_annual_payments": "75000.00",
                },
            ),
        ),
        DemoClaimSample(
            sample_id="demo-medicare-unsupported",
            title="Public Medicare snapshot — Needs More Information",
            description="Public 42 USC 1395y(a)(6) excerpt lacks applicability facts; handled conservatively.",
            expected_decision=Decision.NEEDS_MORE_INFORMATION,
            claim=ClaimIntake(
                claim_id="DEMO-MC-01",
                narrative="Patient requests reimbursement for a personal comfort item under Medicare.",
                entities={
                    "policy_id": "US-MEDICARE-1395Y",
                    "procedure": "personal comfort item",
                    "billed_amount": "150.00",
                    "currency": "USD",
                },
            ),
        ),
    ]
    for sample in samples:
        facts = sample.claim.entities
        lines = [f"Policy ID: {facts.policy_id}", f"Procedure: {facts.procedure}",
                 f"Total billed amount: {facts.currency} {facts.billed_amount}"]
        if facts.service_start:
            lines.append(f"Service date: {facts.service_start.isoformat()}")
        sample.supporting_bill = "\n".join(lines)
    return DemoClaimsResponse(synthetic_only_notice=SYNTHETIC_NOTICE, samples=samples)


@router.get("/policies", response_model=PolicyCatalogResponse)
async def list_policies(request: Request) -> PolicyCatalogResponse:
    kb = _kb_path(request)
    try:
        catalog = await anyio.to_thread.run_sync(_load_policies, kb)
        catalog.policies.extend(await anyio.to_thread.run_sync(published_policies, _settings(request).policy_catalog_path))
        return catalog
    except PolicyDataError as exc:
        logger.error("Failed to load policy catalog")
        raise HTTPException(status_code=500, detail="Policy knowledge base could not be loaded.") from exc


@router.get("/demo/claims", response_model=DemoClaimsResponse)
async def list_demo_claims(request: Request) -> DemoClaimsResponse:
    kb = _kb_path(request)
    try:
        return await anyio.to_thread.run_sync(_build_demo_claims, kb)
    except PolicyDataError as exc:
        logger.error("Failed to load demo claims")
        raise HTTPException(status_code=500, detail="Demo claim samples could not be loaded.") from exc


@router.post("/documents/extract", response_model=DocumentExtractionResponse)
async def extract_uploaded_document(
    request: Request,
    file: Annotated[UploadFile, File(description="Supporting document (TXT, PDF, JPEG, PNG, <= 5 MiB)")],
    document_id: Annotated[str | None, Form()] = None,
) -> DocumentExtractionResponse:
    settings = _settings(request)
    deps = _pipeline_deps(request)
    try:
        upload = await _read_bounded_upload(file)
    finally:
        await file.close()

    doc_id = (document_id or "").strip() or upload.filename
    transcriber = deps.transcribe or default_transcriber(settings)

    def _run():
        import io

        with io.BytesIO(upload.data) as stream:
            return extract_document(stream, upload.filename, upload.mime_type, transcribe=transcriber)

    try:
        pages = await asyncio.wait_for(
            anyio.to_thread.run_sync(_run),
            timeout=settings.request_timeout_seconds,
        )
    except TimeoutError as exc:
        logger.warning("Document extraction timed out")
        raise HTTPException(status_code=504, detail="Document extraction timed out.") from exc
    except ValueError as exc:
        status = 413 if "oversized" in str(exc).lower() else 400
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    except ExtractionError as exc:
        logger.warning("Document extraction provider failure")
        raise HTTPException(status_code=503, detail="Document extraction service unavailable.") from exc

    extracted_pages = [
        ExtractedPage(page=p.page, text=p.text, method=p.method, uncertain=p.uncertain)
        for p in pages
    ]
    return DocumentExtractionResponse(
        document_id=doc_id,
        file_name=upload.filename,
        mime_type=upload.mime_type,
        pages=extracted_pages,
        has_uncertain_pages=any(p.uncertain for p in extracted_pages),
    )


def _pair_uploads(claim: ClaimIntake, raw_uploads: list[UploadedDocument]) -> tuple[ClaimIntake, list[UploadedDocument]]:
    if not raw_uploads:
        return claim, []
    if len(raw_uploads) > MAX_PAGES:
        raise HTTPException(status_code=413, detail="Too many uploaded supporting documents.")

    if not claim.documents:
        docs = [
            SupportingDocument(document_id=f"doc-{idx}", file_name=upload.filename)
            for idx, upload in enumerate(raw_uploads, 1)
        ]
        paired = [
            UploadedDocument(
                document_id=doc.document_id,
                filename=upload.filename,
                mime_type=upload.mime_type,
                data=upload.data,
            )
            for doc, upload in zip(docs, raw_uploads, strict=True)
        ]
        return claim.model_copy(update={"documents": docs}), paired

    if len(raw_uploads) > len(claim.documents):
        raise HTTPException(status_code=400, detail="Uploaded files exceed declared claim documents.")

    remaining = list(claim.documents)
    paired: list[UploadedDocument] = []
    unmatched: list[UploadedDocument] = []
    for upload in raw_uploads:
        match = next((doc for doc in remaining if doc.file_name and doc.file_name == upload.filename), None)
        if match is not None:
            remaining.remove(match)
            paired.append(
                UploadedDocument(
                    document_id=match.document_id,
                    filename=upload.filename,
                    mime_type=upload.mime_type,
                    data=upload.data,
                )
            )
        else:
            unmatched.append(upload)

    for upload, doc in zip(unmatched, remaining, strict=False):
        paired.append(
            UploadedDocument(
                document_id=doc.document_id,
                filename=upload.filename,
                mime_type=upload.mime_type,
                data=upload.data,
            )
        )
    return claim, paired


async def parse_adjudicate_request(request: Request) -> tuple[ClaimIntake, list[UploadedDocument]]:
    content_type = (request.headers.get("content-type") or "").partition(";")[0].strip().lower()
    raw_uploads: list[UploadedDocument] = []

    if content_type == "application/json":
        body = await request.body()
        if len(body) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Request payload exceeds maximum supported size.")
        try:
            claim = ClaimIntake.model_validate_json(body)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc
    elif content_type == "multipart/form-data":
        form = await request.form()
        upload_items = [item for item in form.getlist("files") if isinstance(item, (UploadFile, StarletteUploadFile))]
        try:
            claim_raw = form.get("claim")
            if not isinstance(claim_raw, str) or not claim_raw.strip():
                raise RequestValidationError([{"loc": ("body", "claim"), "msg": "Missing claim JSON", "type": "value_error"}])
            try:
                claim = ClaimIntake.model_validate_json(claim_raw)
            except ValidationError as exc:
                raise RequestValidationError(exc.errors()) from exc

            if len(upload_items) > MAX_PAGES:
                raise HTTPException(status_code=413, detail="Too many uploaded supporting documents.")
            total_bytes = 0
            for item in upload_items:
                uploaded = await _read_bounded_upload(item)
                total_bytes += len(uploaded.data)
                if total_bytes > MAX_BYTES * 2:
                    raise HTTPException(status_code=413, detail="Combined uploaded documents exceed size limit.")
                raw_uploads.append(uploaded)
        finally:
            for item in upload_items:
                await item.close()
    else:
        raise HTTPException(
            status_code=415,
            detail="Unsupported content type; use application/json or multipart/form-data.",
        )

    return _pair_uploads(claim, raw_uploads)


def describe_pipeline_error(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, TimeoutError):
        return 504, "Claim adjudication timed out."
    cause = exc
    while cause is not None:
        if "RESOURCE_EXHAUSTED" in str(cause):
            return 429, "The AI provider's rate limit was reached. Wait a minute and adjudicate again."
        cause = cause.__cause__
    if isinstance(exc, ValueError):
        status = 413 if "oversized" in str(exc).lower() else 400
        return status, str(exc)
    if isinstance(exc, RetrievalError):
        return 503, "Policy retrieval service unavailable."
    if isinstance(exc, ExtractionError):
        msg = str(exc).lower()
        status = 502 if ("invalid structured" in msg or "matching source quote" in msg) else 503
        detail = "Entity extraction returned invalid output." if status == 502 else "Claim extraction service unavailable."
        return status, detail
    if isinstance(exc, AdjudicationError):
        return 503, "Adjudication service unavailable."
    if isinstance(exc, (VerificationError, PolicyDataError)):
        return 500, "Verification or policy data error."
    return 500, "Adjudication processing failed."


@router.post(
    "/claims/adjudicate",
    response_model=AdjudicationResponse,
    openapi_extra=ADJUDICATE_OPENAPI_EXTRA,
)
async def adjudicate_claim(request: Request) -> AdjudicationResponse:
    settings = _settings(request)
    deps = _pipeline_deps(request)
    claim, uploads = await parse_adjudicate_request(request)

    # Lock around local Qdrant storage access when using an on-disk Qdrant client.
    qdrant_lock: threading.Lock | None = getattr(request.app.state, "qdrant_lock", None)

    def _run_pipeline():
        if qdrant_lock is not None:
            with qdrant_lock:
                return run_adjudication_pipeline(claim, uploads, deps=deps)
        return run_adjudication_pipeline(claim, uploads, deps=deps)

    try:
        verification = await asyncio.wait_for(
            anyio.to_thread.run_sync(_run_pipeline),
            timeout=settings.request_timeout_seconds,
        )
    except Exception as exc:
        status, detail = describe_pipeline_error(exc)
        logger.warning("Claim adjudication failed (%s)", status)
        raise HTTPException(status_code=status, detail=detail) from exc

    return verification.response
