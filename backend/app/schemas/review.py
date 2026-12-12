"""What the clinical review model may return: inconsistencies it found and a label per bill line.

Every finding must quote the claim documents; the review never sets a decision or an amount.
"""
from typing import Literal

from pydantic import Field

from . import Schema, Text


class ConsistencyFinding(Schema):
    description: Text
    quotes: list[Text] = Field(min_length=1, max_length=4)


class ItemLabel(Schema):
    description: Text
    label: Literal["medical", "non_medical", "unclear"]
    reason: Text


class ClinicalReview(Schema):
    consistency_findings: list[ConsistencyFinding] = Field(max_length=8)
    item_labels: list[ItemLabel] = Field(max_length=60)
