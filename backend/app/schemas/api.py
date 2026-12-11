"""Typed API schemas for policies, document extraction, and demo claims."""
from datetime import date
from typing import Literal

from pydantic import Field

from . import ClaimIntake, Decision, Schema, Text


class ExtractedPage(Schema):
    page: int = Field(ge=1)
    text: str
    method: Text
    uncertain: bool


class DocumentExtractionResponse(Schema):
    document_id: Text
    file_name: Text
    mime_type: Text
    pages: list[ExtractedPage]
    has_uncertain_pages: bool


class PolicyClauseSummary(Schema):
    clause_id: Text
    section: Text | None = None
    page: int | None = Field(default=None, ge=1)
    text: Text


class PolicySummary(Schema):
    policy_id: Text
    policy_version: Text
    source_type: Literal["synthetic_policy", "public_policy"]
    title: Text
    provenance: Text | None = None
    url: Text | None = None
    effective_from: date | None = None
    effective_through: date | None = None
    usage: Text | None = None
    clauses: list[PolicyClauseSummary]
    status: Literal["Verified rules", "Limited public excerpt", "Searchable only"]
    unsupported_notes: list[Text] = Field(default_factory=list)


class IndexProgress(Schema):
    indexed: int = Field(ge=0)
    total: int = Field(ge=0)


class PolicyCatalogResponse(Schema):
    synthetic_only_notice: Text
    policies: list[PolicySummary]
    historical_examples_count: int = Field(ge=0)


class DemoClaimSample(Schema):
    supporting_bill: str | None = None
    sample_id: Text
    title: Text
    description: Text
    expected_decision: Decision
    claim: ClaimIntake


class DemoClaimsResponse(Schema):
    synthetic_only_notice: Text
    samples: list[DemoClaimSample]
