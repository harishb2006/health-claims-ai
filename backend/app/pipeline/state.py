"""Shared inputs, dependencies and state that the pipeline modules read and write.

PipelineDeps lets tests swap the model, retriever and transcriber for fakes.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

from ..schemas import AdjudicationResponse, ClaimIntake, FraudSignal, MissingInformation, ModuleResult
from ..schemas.claim import IntakeAssessment
from ..schemas.decision import AdjudicationDraft, VerificationResult
from ..schemas.evidence import ExclusionVerdict, RankedEvidence
from ..schemas.rules import RuleAssessment
from ..services.rules.facts import KB
from ..services.documents.reader import PageText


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
    review_claim: Callable | None = None  # clinical review model; None skips that step
    explain_agent: Callable | None = None  # tool-calling explainer; None uses the plain selector
    screen_exclusions: Callable | None = None  # RAG exclusion screen model; None skips the screen
    knowledge_base: Path = field(default_factory=lambda: KB)
    on_stage: Callable[[str, str], None] | None = None


class AdjudicationState(TypedDict, total=False):
    claim: ClaimIntake
    uploads: list[UploadedDocument]
    preextracted_pages: dict[str, list[PageText]]
    intake_issues: list[MissingInformation]
    pages: dict[str, list[PageText]]
    intake: IntakeAssessment
    clinical_signals: list[FraudSignal]
    hits: list[RankedEvidence]
    possible_exclusions: list[ExclusionVerdict]
    rules: RuleAssessment
    draft: AdjudicationDraft
    verification: VerificationResult
    response: AdjudicationResponse
    modules: list[ModuleResult]
