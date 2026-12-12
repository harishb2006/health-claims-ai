"""Claim routes: adjudicate now, or save a claim and adjudicate it in the background.

POST /adjudicate returns the decision directly. POST "" saves the claim in MongoDB and returns
at once; GET/DELETE read, list and remove saved claims while their progress updates live.
"""

import asyncio
import logging
import re
from datetime import date, datetime, time, timedelta, timezone

import anyio
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Query, Request

from ..schemas import AdjudicationResponse, Decision
from .claim_store import ClaimSummary, DeleteClaimResponse, SavedClaim, initial_steps, run_claim_background
from .uploads import (
    ADJUDICATE_OPENAPI_EXTRA,
    describe_pipeline_error,
    parse_adjudicate_request,
    pipeline_deps,
    run_locked,
    settings_for,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/claims", tags=["claims"])


@router.post("/adjudicate", response_model=AdjudicationResponse, openapi_extra=ADJUDICATE_OPENAPI_EXTRA)
async def adjudicate_claim(request: Request) -> AdjudicationResponse:
    """Decide a claim and return the result in the same request (nothing is saved)."""
    claim, uploads = await parse_adjudicate_request(request)
    lock = getattr(request.app.state, "qdrant_lock", None)
    try:
        verification = await asyncio.wait_for(
            anyio.to_thread.run_sync(run_locked, lock, claim, uploads, pipeline_deps(request)),
            timeout=settings_for(request).request_timeout_seconds,
        )
    except Exception as exc:
        status, detail = describe_pipeline_error(exc)
        logger.warning("Claim adjudication failed (%s)", status)
        raise HTTPException(status_code=status, detail=detail) from exc
    return verification.response


@router.post("", response_model=SavedClaim, status_code=201, openapi_extra=ADJUDICATE_OPENAPI_EXTRA)
async def create_claim(request: Request) -> SavedClaim:
    """Save a new claim and decide it in the background; the UI then polls its progress."""
    claim, uploads = await parse_adjudicate_request(request)
    oid = ObjectId()
    facts = claim.entities
    saved = SavedClaim(
        id=str(oid),
        claim_id=claim.claim_id,
        created_at=datetime.now(timezone.utc),
        patient_name=facts.patient_name if facts else None,
        provider=facts.provider if facts else None,
        adjudication_status="pending",
        progress=0,
        claimed_amount=facts.billed_amount if facts else None,
        currency=facts.currency if facts else None,
        steps=initial_steps(),
    )
    await request.app.state.claim_records.insert_one({"_id": oid, **saved.model_dump(mode="json")})
    state = request.app.state
    if not isinstance(getattr(state, "claim_tasks", None), dict):
        state.claim_tasks = {}
    state.claim_tasks[saved.id] = asyncio.create_task(
        run_claim_background(
            request.app,
            oid,
            claim,
            uploads,
            pipeline_deps(request),
            settings_for(request).request_timeout_seconds,
            getattr(state, "qdrant_lock", None),
        )
    )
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
    """Saved claims, newest first, filtered by search text and decision."""
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="date_from must be on or before date_to.")
    query = _list_query(before, search, decision, date_from, date_to)
    cursor = request.app.state.claim_records.find(query, {"result": 0, "steps": 0, "_id": 0}).sort("_id", -1).limit(50)
    return await cursor.to_list(length=50)


def _start_of_day(day: date) -> ObjectId:
    return ObjectId.from_datetime(datetime.combine(day, time.min, tzinfo=timezone.utc))


def _list_query(
    before: str | None, search: str, decision: Decision | None, date_from: date | None, date_to: date | None
) -> dict:
    """MongoDB filter for the claims list. ObjectIds embed their creation time, so dates become _id ranges."""
    id_filter: dict[str, ObjectId] = {}
    if before:
        id_filter["$lt"] = ObjectId(before)
    if date_from:
        id_filter["$gte"] = _start_of_day(date_from)
    if date_to:
        end = _start_of_day(date_to + timedelta(days=1))
        id_filter["$lt"] = min(id_filter["$lt"], end) if "$lt" in id_filter else end
    query: dict = {"_id": id_filter} if id_filter else {}
    if search.strip():
        query["claim_id"] = {"$regex": re.escape(search.strip()), "$options": "i"}
    if decision:
        query["decision"] = decision.value
    return query


@router.get("/{record_id}", response_model=SavedClaim)
async def read_claim(record_id: str, request: Request) -> SavedClaim:
    """One saved claim with its progress and result."""
    doc = None
    if ObjectId.is_valid(record_id):
        doc = await request.app.state.claim_records.find_one({"_id": ObjectId(record_id)}, {"_id": 0})
    if doc is None:
        raise HTTPException(status_code=404, detail="Saved claim not found.")
    return doc


@router.delete("/{record_id}", response_model=DeleteClaimResponse)
async def delete_claim(record_id: str, request: Request) -> DeleteClaimResponse:
    """Delete a saved claim."""
    if not ObjectId.is_valid(record_id):
        raise HTTPException(status_code=404, detail="Saved claim not found.")
    tasks = getattr(request.app.state, "claim_tasks", None)
    task = tasks.pop(record_id, None) if isinstance(tasks, dict) else None
    if task is not None and not task.done():
        task.cancel()
    result = await request.app.state.claim_records.delete_one({"_id": ObjectId(record_id)})
    if getattr(result, "deleted_count", 0) == 0:
        raise HTTPException(status_code=404, detail="Saved claim not found.")
    return DeleteClaimResponse(deleted=True, id=record_id)
