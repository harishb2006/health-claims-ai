"""M07 explanation contracts; the rule engine owns all financial fields."""
from typing import Literal

from pydantic import Field

from . import Decision, PolicyCitation, Schema, Text
from .rules import RuleAssessment


class ExplanationSelection(Schema):
    suggested_decision: Decision
    rationale_rule_ids: list[Text] = Field(
        max_length=4, description="Ordered rule explanations that best justify the decision."
    )
    cited_clause_ids: list[Text]
    unresolved_fields: list[Text]


class AdjudicationDraft(RuleAssessment):
    policy_citations: list[PolicyCitation]
    rationale_rule_ids: list[Text]
    explanation_source: Literal["model_selection", "rule_fallback"]
    fallback_reason: Text | None = None
