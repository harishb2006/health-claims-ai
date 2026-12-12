"""Shared inputs, dependencies and state that the pipeline modules read and write.

PipelineDeps lets tests swap the model, retriever and transcriber for fakes.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

from ..schemas import AdjudicationResponse, ClaimIntake, MissingInformation, ModuleResult
from ..schemas.claim import IntakeAssessment
from ..schemas.decision import AdjudicationDraft, VerificationResult
from ..schemas.evidence import RankedEvidence
from ..schemas.rules import RuleAssessment
from ..services.claim_validator import KB
from ..services.document_processor import PageText


@dataclass(frozen=True)
class UploadedDocument:
    document_id: str
    filename: str
    mime_type: str
    data: bytes


@dataclass
class PipelineDeps:
    """External services. Tests replace them with fakes."""

    transcribe: Callable[[bytes, str], str] | None = None
    extract: Callable[[str], Any] | None = None
    retrieve: Callable[[ClaimIntake, str, str], list[RankedEvidence]] | None = None
    invoke_adjudicator: Callable | None = None
    knowledge_base: Path = field(default_factory=lambda: KB)
    on_stage: Callable[[str, str], None] | None = None


class AdjudicationState(TypedDict, total=False):
    claim: ClaimIntake
    uploads: list[UploadedDocument]
    preextracted_pages: dict[str, list[PageText]]
    intake_issues: list[MissingInformation]
    pages: dict[str, list[PageText]]
    intake: IntakeAssessment
    hits: list[RankedEvidence]
    rules: RuleAssessment
    draft: AdjudicationDraft
    verification: VerificationResult
    response: AdjudicationResponse
    modules: list[ModuleResult]
