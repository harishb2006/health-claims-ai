import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic.json_schema import models_json_schema

from .api.health import router as health_router
from .core.config import Settings
from .schemas import AdjudicationResponse, ClaimIntake, PolicyClause


logger = logging.getLogger(__name__)

app = FastAPI(title=Settings().app_name, version="0.1.0")


app.include_router(health_router)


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
