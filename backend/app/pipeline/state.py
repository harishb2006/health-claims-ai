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
from ..schemas.review import AuditConcern
from ..schemas.rules import RuleAssessment
from ..services.documents.reader import PageText
from ..services.rules.facts import KB


@dataclass(frozen=True)
class UploadedDocument:
    """One uploaded file held in memory for this request only."""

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
    policy_agent: Callable | None = None  # model with search tools; None means one direct call
    screen_exclusions: Callable | None = None  # one-call exclusion check (light mode and fallback)
    review_claim: Callable | None = None  # Fraud Agent's model; None runs the rule checks only
    review_decision: Callable | None = None  # Decision Review Agent; None uses the plain selector
    knowledge_base: Path = field(default_factory=lambda: KB)
    on_stage: Callable[[str, str], None] | None = None


class AdjudicationState(TypedDict, total=False):
    """What the pipeline steps pass to each other."""

    claim: ClaimIntake
    uploads: list[UploadedDocument]
    preextracted_pages: dict[str, list[PageText]]
    intake_issues: list[MissingInformation]
    pages: dict[str, list[PageText]]
    intake: IntakeAssessment
    agent_signals: list[FraudSignal]
    hits: list[RankedEvidence]
    possible_exclusions: list[ExclusionVerdict]
    rules: RuleAssessment
    draft: AdjudicationDraft
    audit_concerns: list[AuditConcern]
    verification: VerificationResult
    response: AdjudicationResponse
    modules: list[ModuleResult]
