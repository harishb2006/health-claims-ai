"""What the two review agents may return: the Fraud Agent's findings and the Decision Review Agent's audit.

Every finding and concern must quote the claim; neither agent sets a decision or an amount.
"""

from typing import Literal

from . import Decision, Schema, Text


class ConsistencyFinding(Schema):
    description: Text
    quotes: list[Text]


# The model's view of one bill line.
class ItemLabel(Schema):
    description: Text
    label: Literal["medical", "non_medical", "unclear"]
    reason: Text


class ClinicalReview(Schema):
    # No length limits here: Gemini rejects nested limits as "too many states". The reader applies them.
    consistency_findings: list[ConsistencyFinding]
    item_labels: list[ItemLabel]
    explanation: str = ""


class AuditConcern(Schema):
    concern: Text
    quote: Text


class DecisionReview(Schema):
    """The Decision Review Agent's answer: an explanation selection plus audit concerns (no length limits)."""

    suggested_decision: Decision
    rationale_rule_ids: list[Text]
    cited_clause_ids: list[Text]
    unresolved_fields: list[Text]
    concerns: list[AuditConcern]
    explanation: str = ""
