"""Serve the synthetic sample claim inputs (form and documents) from evaluation/claims/.

Inputs only: expected and actual results live outside these folders and are never served.
"""

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

SAMPLES_DIR = Path(__file__).resolve().parents[3] / "evaluation" / "claims"

router = APIRouter(prefix="/api/v1/samples", tags=["samples"])


def _cases() -> dict[str, dict]:
    """Case name -> its parsed form.json."""
    return {path.parent.name: json.loads(path.read_text()) for path in sorted(SAMPLES_DIR.glob("*/form.json"))}


def _file_names(form: dict) -> list[str]:
    return [document["file_name"] for document in form["documents"]]


@router.get("")
def list_samples() -> list[dict]:
    """The synthetic sample cases offered on the New Claim page."""
    return [
        {
            "case": name,
            "patient_name": form["entities"].get("patient_name"),
            "procedure": form["entities"].get("procedure"),
            "files": _file_names(form),
        }
        for name, form in _cases().items()
    ]


@router.get("/{case}/{file_name}")
def read_sample_file(case: str, file_name: str) -> FileResponse:
    # Both names must match the allow-list, so no path built from user input can escape.
    """One input file of a sample case (never its expected result)."""
    form = _cases().get(case)
    if form is None or file_name not in ["form.json", *_file_names(form)]:
        raise HTTPException(status_code=404, detail="Sample file not found.")
    return FileResponse(SAMPLES_DIR / case / file_name)
