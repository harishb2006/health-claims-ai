import logging
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from .config import Settings
from .schemas import AdjudicationResponse, ClaimIntake, PolicyClause


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


logger = logging.getLogger(__name__)

app = FastAPI(title=Settings().app_name, version="0.1.0")


@app.get("/", response_model=HealthResponse)
@app.get("/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    return HealthResponse()


# Publish the milestone contracts before the processing endpoints exist.
def contract_openapi():
    spec = FastAPI.openapi(app)
    if "ClaimIntake" not in spec["components"]["schemas"]:
        _, contracts = models_json_schema(
            [(ClaimIntake, "validation"), (PolicyClause, "validation"),
             (AdjudicationResponse, "serialization")],
            ref_template="#/components/schemas/{model}",
        )
        spec["components"]["schemas"].update(contracts["$defs"])
    return spec


app.openapi = contract_openapi


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Validation errors may contain raw document text or identifiers.
    logger.warning("Request validation failed")
    return JSONResponse(status_code=422, content={"detail": "Invalid request data"})
