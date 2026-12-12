"""Core request/response contract: claim intake, the four decisions and the decision response.

Money is Decimal; unknown values stay None instead of being guessed.
"""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1)]
Money = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False, strict=True)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DocumentType(StrEnum):
    """The kinds of document a claim can include."""

    PREAUTH = "preauth"
    FINAL_BILL = "final_bill"
    DISCHARGE_SUMMARY = "discharge_summary"
    OTHER = "other"


class SupportingDocument(Schema):
    """A document the claim says is attached."""

    document_id: Text
    document_type: Text | None = None  # a DocumentType value in the document workflow
    file_name: Text | None = None
    issued_on: date | None = None


class ExtractedClaimEntities(Schema):
    """The facts of a claim. Every field is optional because documents may not state it."""

    policy_version: Text | None = None
    active_member: bool | None = None
    enrolled_on: date | None = None
    elective_cosmetic: bool | None = None
    prior_annual_payments: Money | None = None
    claim_type: Text | None = None
    symptoms: list[Text] | None = None
    policy_terms: list[Text] | None = None
    member_id: Text | None = None
    policy_id: Text | None = None
    provider: Text | None = None
    diagnosis: Text | None = None
    procedure: Text | None = None
    service_start: date | None = None
    service_end: date | None = None
    billed_amount: Money | None = None
    currency: Currency | None = None
    patient_name: Text | None = None
    preauth_amount: Money | None = None

    @model_validator(mode="after")
    def check_service_dates(self) -> Self:
        """Service cannot end before it starts."""
        if self.service_start and self.service_end and self.service_end < self.service_start:
            raise ValueError("service_end must be on or after service_start")
        return self


class ClaimIntake(Schema):
    """A claim as submitted: form facts, free text and documents."""

    claim_id: Text
    submitted_on: date | None = None
    narrative: Text | None = None
    entities: ExtractedClaimEntities | None = None
    documents: list[SupportingDocument] | None = None
    # True for the document workflow: final bill, discharge summary and pre-auth are mandatory.
    require_documents: bool = False


class PolicyCitation(Schema):
    """A quoted clause of one policy version."""

    policy_id: Text
    policy_version: Text
    excerpt: Text | None = None
    clause_id: Text
    page: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def require_source(self) -> Self:
        """A retrieved passage must say where it came from."""
        if self.excerpt is None and self.page is None:
            raise ValueError("a citation requires an excerpt or page")
        return self


class PolicyClause(Schema):
    """One clause of a policy as stored in the knowledge base."""

    policy_id: Text
    policy_version: Text
    clause_id: Text
    page: Annotated[int, Field(ge=1)] | None = None
    text: Text


class RetrievedEvidence(Schema):
    """A passage found by policy search."""

    evidence_id: Text
    excerpt: Text
    source_document_id: Text
    citation: PolicyCitation | None = None
    relevance_score: Score | None = None


class RuleEvaluationResult(Schema):
    """Whether one policy rule passed, failed or could not be checked."""

    rule_id: Text
    result: Literal["pass", "fail", "unknown"]
    explanation: Text
    policy_citations: list[PolicyCitation] | None = None


class FinancialBreakdown(Schema):
    """How much each policy term took off the bill."""

    deductible_amount: Money | None = None
    copay_amount: Money | None = None
    excluded_amount: Money | None = None
    per_claim_cap_reduction: Money | None = None
    annual_cap_reduction: Money | None = None


class BillLineItem(Schema):
    description: Text
    amount: Money


class FraudSignal(Schema):
    """A warning for a human reviewer; never a rejection."""

    code: Text
    description: Text
    evidence_ids: list[Text] | None = None


class MissingInformation(Schema):
    field: Text
    reason: Text


class Decision(StrEnum):
    """The four possible outcomes."""

    APPROVE = "Approve"
    PARTIALLY_APPROVE = "Partially Approve"
    REJECT = "Reject"
    NEEDS_MORE_INFORMATION = "Needs More Information"


class ModuleResult(Schema):
    """What one pipeline module found. One row on the claim screen."""

    module_id: Text
    name: Text
    status: Literal["passed", "flagged", "failed", "not_run"]
    summary: Text
    details: list[Text] = Field(default_factory=list)
    citations: list[PolicyCitation] = Field(default_factory=list)
    ai_explanation: str | None = None  # an agent's own plain-words account; display only


class AdjudicationResponse(Schema):
    """The final answer returned by the API."""

    claim_id: Text
    decision: Decision
    reasoning: Text
    policy_citations: list[PolicyCitation] | None
    claimed_amount: Money | None
    currency: Currency | None
    confidence_basis: Text
    review_required: bool
    approved_amount: Money | None
    confidence_score: Score | None
    financial_breakdown: FinancialBreakdown | None = None
    evidence: list[RetrievedEvidence] | None = None
    rule_results: list[RuleEvaluationResult] | None = None
    fraud_signals: list[FraudSignal] | None = None
    missing_information: list[MissingInformation] | None = None
    modules: list[ModuleResult] | None = None

    @model_validator(mode="after")
    def check_payable_amount(self) -> Self:
        """The approved amount must agree with the decision."""
        if self.decision == Decision.NEEDS_MORE_INFORMATION and self.approved_amount is not None:
            raise ValueError("unresolved payable amount must be null")
        if self.decision == Decision.REJECT and self.approved_amount != 0:
            raise ValueError("rejection requires zero payable")
        if self.decision in (Decision.APPROVE, Decision.PARTIALLY_APPROVE):
            if self.approved_amount is None or self.approved_amount <= 0:
                raise ValueError("approval requires a positive payable amount")
            if self.claimed_amount is not None and self.approved_amount > self.claimed_amount:
                raise ValueError("approved amount exceeds claimed amount")
        return self
