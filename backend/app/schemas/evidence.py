"""A ranked search hit from the policy index (dense + BM25, fused with RRF).

binding=False marks a historical example: advisory context, never a policy clause.
"""

from typing import Literal

from . import RetrievedEvidence, Schema, Text


class RankedEvidence(RetrievedEvidence):
    """A scoped search hit. relevance_score holds reciprocal rank fusion."""

    policy_id: Text
    policy_version: Text
    record_id: Text
    source_type: Literal["synthetic_policy", "synthetic_historical_example"]
    binding: bool
    section: Text | None = None
    source_url: Text | None = None
    dense_score: float | None = None
    bm25_score: float | None = None


class ExclusionVerdict(Schema):
    """The model's reading of one retrieved exclusion clause against this claim (RAG exclusion screen)."""

    clause_id: Text
    verdict: Literal["applies", "unclear", "not_applicable"]
    claim_quote: str  # empty when not_applicable
