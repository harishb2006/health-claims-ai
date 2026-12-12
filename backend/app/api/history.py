"""Mongo-backed dashboard submissions with real-time LangGraph stage progress and delete."""
import asyncio
import logging
import re
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

import anyio
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..pipeline.adjudication import (
    PIPELINE_STAGES,
    PipelineDeps,
    UploadedDocument,
    run_adjudication_pipeline,
)
from ..schemas import AdjudicationResponse, ClaimIntake, Decision, Money
from .claims import (
    ADJUDICATE_OPENAPI_EXTRA,
    _pipeline_deps,
    _settings,
    describe_pipeline_error,
    parse_adjudicate_request,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/claims", tags=["dashboard"])


class StageProgress(BaseModel):
    key: str
    label: str
    status: Literal["pending", "running", "completed", "failed"] = "pending"


class ClaimSummary(BaseModel):
    id: str
    claim_id: str
    patient_name: str | None = None
    provider: str | None = None
    created_at: datetime
    adjudication_status: Literal["pending", "processing", "completed", "failed"] = "completed"
    progress: int = 100
    decision: Decision | None = None
    claimed_amount: Money | None = None
    approved_amount: Money | None = None
    currency: str | None = None
    error_message: str | None = None


class SavedClaim(ClaimSummary):
    steps: list[StageProgress] = Field(default_factory=list)
    result: AdjudicationResponse | None = None


class DeleteClaimResponse(BaseModel):
    deleted: bool
    id: str


def _initial_steps() -> list[StageProgress]:
    return [StageProgress(key=key, label=label, status="pending") for key, label in PIPELINE_STAGES]


async def _run_claim_background(
    app,
    oid: ObjectId,
    claim: ClaimIntake,
    uploads: list[UploadedDocument],
    base_deps: PipelineDeps,
    timeout_seconds: float,
    qdrant_lock,
) -> None:
    record_id = str(oid)
    steps = [{"key": key, "label": label, "status": "pending"} for key, label in PIPELINE_STAGES]
    step_index = {key: idx for idx, (key, _) in enumerate(PIPELINE_STAGES)}

    async def persist_progress(status_val: str, pct: int, steps_copy: list[dict]) -> None:
        await app.state.claim_records.update_one(
            {"_id": oid},
            {
                "$set": {
                    "adjudication_status": status_val,
                    "progress": pct,
                    "steps": steps_copy,
                }
            },
        )

    def on_stage(stage_key: str, stage_status: str) -> None:
        idx = step_index.get(stage_key)
        if idx is None:
            return
        steps[idx]["status"] = stage_status
        completed = sum(1 for s in steps if s["status"] == "completed")
        pct = min(99, round(100 * completed / len(steps)))
        snapshot = [dict(s) for s in steps]
        anyio.from_thread.run(persist_progress, "processing", pct, snapshot)

    deps = replace(base_deps, on_stage=on_stage)

    def _run():
        if qdrant_lock is not None:
            with qdrant_lock:
                return run_adjudication_pipeline(claim, uploads, deps=deps)
        return run_adjudication_pipeline(claim, uploads, deps=deps)

    try:
        await persist_progress("processing", 0, [dict(s) for s in steps])
        verification = await asyncio.wait_for(
            anyio.to_thread.run_sync(_run),
            timeout=timeout_seconds,
        )
        resp = verification.response
        for s in steps:
            s["status"] = "completed"
        dumped = resp.model_dump(mode="json")
        await app.state.claim_records.update_one(
            {"_id": oid},
            {
                "$set": {
                    "adjudication_status": "completed",
                    "progress": 100,
                    "steps": [dict(s) for s in steps],
                    "decision": resp.decision.value,
                    "claimed_amount": dumped["claimed_amount"],
                    "approved_amount": dumped["approved_amount"],
                    "currency": resp.currency,
                    "error_message": None,
                    "result": dumped,
                }
            },
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _, detail = describe_pipeline_error(exc)
        logger.warning("Background adjudication failed for %s: %s", record_id, detail)
        for s in steps:
            if s["status"] == "running":
                s["status"] = "failed"
        await app.state.claim_records.update_one(
            {"_id": oid},
            {
                "$set": {
                    "adjudication_status": "failed",
                    "steps": [dict(s) for s in steps],
                    "error_message": detail,
                }
            },
        )
    finally:
        tasks = getattr(app.state, "claim_tasks", None)
        if isinstance(tasks, dict):
            tasks.pop(record_id, None)


@router.post("", response_model=SavedClaim, status_code=201, openapi_extra=ADJUDICATE_OPENAPI_EXTRA)
async def create_claim(request: Request) -> SavedClaim:
    settings = _settings(request)
    deps = _pipeline_deps(request)
    claim, uploads = await parse_adjudicate_request(request)

    oid = ObjectId()
    record_id = str(oid)
    entities = claim.entities
    saved = SavedClaim(
        id=record_id,
        claim_id=claim.claim_id,
        patient_name=entities.patient_name if entities else None,
        provider=entities.provider if entities else None,
        created_at=datetime.now(timezone.utc),
        adjudication_status="pending",
        progress=0,
        decision=None,
        claimed_amount=entities.billed_amount if entities else None,
        approved_amount=None,
        currency=entities.currency if entities else None,
        error_message=None,
        steps=_initial_steps(),
        result=None,
    )
    await request.app.state.claim_records.insert_one({"_id": oid, **saved.model_dump(mode="json")})

    tasks = getattr(request.app.state, "claim_tasks", None)
    if not isinstance(tasks, dict):
        tasks = {}
        request.app.state.claim_tasks = tasks
    qdrant_lock = getattr(request.app.state, "qdrant_lock", None)

    task = asyncio.create_task(
        _run_claim_background(
            request.app,
            oid,
            claim,
            uploads,
            deps,
            settings.request_timeout_seconds,
            qdrant_lock,
        )
    )
    tasks[record_id] = task
    return saved


@router.get("", response_model=list[ClaimSummary])
async def list_claims(
    request: Request,
    before: str | None = Query(None, pattern=r"^[0-9a-f]{24}$"),
    search: str = Query("", max_length=120),
    decision: Decision | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[ClaimSummary]:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from must be on or before date_to.")

    id_filter: dict[str, ObjectId] = {}
    if before:
        id_filter["$lt"] = ObjectId(before)
    if date_from:
        start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        id_filter["$gte"] = ObjectId.from_datetime(start_dt)
    if date_to:
        end_dt = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)
        end_oid = ObjectId.from_datetime(end_dt)
        id_filter["$lt"] = min(id_filter["$lt"], end_oid) if "$lt" in id_filter else end_oid

    query: dict = {"_id": id_filter} if id_filter else {}
    if search.strip():
        query["claim_id"] = {"$regex": re.escape(search.strip()), "$options": "i"}
    if decision:
        query["decision"] = decision.value
    cursor = (
        request.app.state.claim_records.find(query, {"result": 0, "steps": 0, "_id": 0})
        .sort("_id", -1)
        .limit(50)
    )
    return await cursor.to_list(length=50)


@router.get("/{record_id}", response_model=SavedClaim)
async def read_claim(record_id: str, request: Request) -> SavedClaim:
    doc = (
        await request.app.state.claim_records.find_one({"_id": ObjectId(record_id)}, {"_id": 0})
        if ObjectId.is_valid(record_id)
        else None
    )
    if doc is None:
        raise HTTPException(status_code=404, detail="Saved claim not found.")
    return doc


@router.delete("/{record_id}", response_model=DeleteClaimResponse)
async def delete_claim(record_id: str, request: Request) -> DeleteClaimResponse:
    if not ObjectId.is_valid(record_id):
        raise HTTPException(status_code=404, detail="Saved claim not found.")
    tasks = getattr(request.app.state, "claim_tasks", None)
    if isinstance(tasks, dict):
        task = tasks.pop(record_id, None)
        if task is not None and not task.done():
            task.cancel()
    res = await request.app.state.claim_records.delete_one({"_id": ObjectId(record_id)})
    if getattr(res, "deleted_count", 0) == 0:
        raise HTTPException(status_code=404, detail="Saved claim not found.")
    return DeleteClaimResponse(deleted=True, id=record_id)
