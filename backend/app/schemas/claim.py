"""Facts extracted from a claim and where each came from (form, narrative or document page).

IntakeAssessment is what the rules see: reconciled facts plus any questions to ask.
"""

from enum import StrEnum
from typing import Literal

from pydantic import Field

from . import BillLineItem, ExtractedClaimEntities, MissingInformation, Schema, Text

# Keep the structured-output allowlist aligned with the intake contract.
FactField = StrEnum("FactField", {name: name for name in ExtractedClaimEntities.model_fields})


# One fact the model read, with the exact words it came from.
class QuotedFact(Schema):
    field: FactField
    value: Text = Field(description="Exact value copied from the source. One item per list entry.")
    excerpt: Text = Field(description="Exact surrounding text supporting the field and value.")
    uncertain: bool


class ModelExtraction(Schema):
    facts: list[QuotedFact]


class FactEvidence(Schema):
    """One fact and where it was read from."""

    field: FactField
    value: Text
    source: Literal["form", "narrative", "document"]
    document_id: Text | None = None
    page: int | None = Field(default=None, ge=1)
    excerpt: Text | None = None
    uncertain: bool


class IntakeAssessment(Schema):
    """The agreed claim facts, the policy version and the open questions."""

    claim_id: Text
    entities: ExtractedClaimEntities
    applicable_policy_version: Text | None
    evidence: list[FactEvidence]
    clarifications: list[MissingInformation]
    line_items: list[BillLineItem] = Field(default_factory=list)
