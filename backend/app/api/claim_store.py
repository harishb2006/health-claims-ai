"""Saved-claim records in MongoDB and the background job that fills them in.

A saved claim starts as "pending"; the background runner executes the pipeline, writes each
stage's status as it changes (so the UI can show live progress), then stores the final result.
"""

import asyncio
import logging
from dataclasses import replace
from datetime import datetime
from typing import Literal

import anyio
from bson import ObjectId
from pydantic import BaseModel, Field

from ..pipeline.adjudication import PIPELINE_STAGES, PipelineDeps, UploadedDocument
from ..schemas import AdjudicationResponse, ClaimIntake, Decision, Money
from .uploads import describe_pipeline_error, run_locked

logger = logging.getLogger(__name__)


class StageProgress(BaseModel):
    """The state of one pipeline step, for the progress bar."""

    key: str
    label: str
    status: Literal["pending", "running", "completed", "failed"] = "pending"


class ClaimSummary(BaseModel):
    """One row of the claims list."""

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


def initial_steps() -> list[StageProgress]:
    return [StageProgress(key=key, label=label) for key, label in PIPELINE_STAGES]


async def run_claim_background(
    app,
    oid: ObjectId,
    claim: ClaimIntake,
    uploads: list[UploadedDocument],
    base_deps: PipelineDeps,
    timeout_seconds: float,
    qdrant_lock,
) -> None:
    """Run the pipeline for a saved claim and record progress and the result in MongoDB."""
    records = app.state.claim_records
    steps = [step.model_dump() for step in initial_steps()]
    position = {key: i for i, (key, _) in enumerate(PIPELINE_STAGES)}

    async def save(fields: dict) -> None:
        await records.update_one({"_id": oid}, {"$set": {**fields, "steps": [dict(s) for s in steps]}})

    def on_stage(stage_key: str, stage_status: str) -> None:
        # Called from the worker thread for every stage transition.
        """Save that a step has started or finished."""
        if stage_key not in position:
            return
        steps[position[stage_key]]["status"] = stage_status
        done = sum(s["status"] == "completed" for s in steps)
        anyio.from_thread.run(
            save, {"adjudication_status": "processing", "progress": min(99, round(100 * done / len(steps)))}
        )

    deps = replace(base_deps, on_stage=on_stage)
    try:
        await save({"adjudication_status": "processing", "progress": 0})
        verification = await asyncio.wait_for(
            anyio.to_thread.run_sync(run_locked, qdrant_lock, claim, uploads, deps), timeout=timeout_seconds
        )
        response = verification.response
        dumped = response.model_dump(mode="json")
        for step in steps:
            step["status"] = "completed"
        await save(
            {
                "adjudication_status": "completed",
                "progress": 100,
                "decision": response.decision.value,
                "claimed_amount": dumped["claimed_amount"],
                "approved_amount": dumped["approved_amount"],
                "currency": response.currency,
                "error_message": None,
                "result": dumped,
            }
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _, detail = describe_pipeline_error(exc)
        logger.warning("Background adjudication failed for %s: %s", oid, detail)
        for step in steps:
            if step["status"] == "running":
                step["status"] = "failed"
        await save({"adjudication_status": "failed", "error_message": detail})
    finally:
        tasks = getattr(app.state, "claim_tasks", None)
        if isinstance(tasks, dict):
            tasks.pop(str(oid), None)
