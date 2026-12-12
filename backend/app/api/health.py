"""Liveness routes: GET / and GET /health return {"status": "ok"}.

They touch no database or model, so they are safe for hosting health checks.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


@router.get("/", response_model=HealthResponse)
@router.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    return HealthResponse()
