"""Response shapes for the policy catalog route (GET /api/v1/policies).

Each policy lists its clauses, provenance and whether its rules are verified for adjudication.
"""

from datetime import date
from typing import Literal

from pydantic import Field

from . import Schema, Text


class PolicyClauseSummary(Schema):
    """One clause as shown on the Policies page."""

    clause_id: Text
    section: Text | None = None
    page: int | None = Field(default=None, ge=1)
    text: Text


class PolicySummary(Schema):
    """One policy as shown on the Policies page."""

    policy_id: Text
    policy_version: Text
    source_type: Literal["synthetic_policy"]
    title: Text
    provenance: Text | None = None
    url: Text | None = None
    effective_from: date | None = None
    effective_through: date | None = None
    usage: Text | None = None
    clauses: list[PolicyClauseSummary]
    status: Literal["Verified rules", "Limited public excerpt"]
    unsupported_notes: list[Text] = Field(default_factory=list)


class PolicyCatalogResponse(Schema):
    """Everything the Policies page needs."""

    synthetic_only_notice: Text
    policies: list[PolicySummary]
    historical_examples_count: int = Field(ge=0)
