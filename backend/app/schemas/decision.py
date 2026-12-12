"""Contracts for the model's explanation (step 9) and the verifier's result (step 10).

The deterministic rules own every financial field; the model can only explain them.
"""

from typing import Literal

from pydantic import Field

from . import AdjudicationResponse, Decision, PolicyCitation, Schema, Score, Text
from .rules import RuleAssessment


# The model's answer: which rules explain the decision.
class ExplanationSelection(Schema):
    suggested_decision: Decision
    rationale_rule_ids: list[Text] = Field(
        max_length=4, description="Ordered rule explanations that best justify the decision."
    )
    cited_clause_ids: list[Text]
    unresolved_fields: list[Text]


class AdjudicationDraft(RuleAssessment):
    """A decision before verification."""

    policy_citations: list[PolicyCitation]
    rationale_rule_ids: list[Text]
    explanation_source: Literal["model_selection", "rule_fallback"]
    fallback_reason: Text | None = None


class ConfidenceComponents(Schema):
    """The parts that make up the confidence score."""

    completeness: Score
    consistency: Score
    certainty: Score
    policy_support: Score
    audit_concerns: Score = 1.0  # a factor that only lowers the score


class ConfidenceAssessment(Schema):
    """The confidence score and how it was reached."""

    score: Score
    basis: Text
    components: ConfidenceComponents


class VerificationResult(Schema):
    """The outcome of the final checks."""

    verified: bool
    downgraded: bool
    issues: list[Text] = Field(default_factory=list)
    confidence: ConfidenceAssessment
    response: AdjudicationResponse
