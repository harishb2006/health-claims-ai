"""What the clinical review model may return: inconsistencies it found and a label per bill line.

Every finding must quote the claim documents; the review never sets a decision or an amount.
"""
from typing import Literal

from . import Schema, Text


class ConsistencyFinding(Schema):
    description: Text
    quotes: list[Text]


class ItemLabel(Schema):
    description: Text
    label: Literal["medical", "non_medical", "unclear"]
    reason: Text


class ClinicalReview(Schema):
    # No length limits here: Gemini rejects nested limits as "too many states". The reader applies them.
    consistency_findings: list[ConsistencyFinding]
    item_labels: list[ItemLabel]
