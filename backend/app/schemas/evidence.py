from typing import Literal

from . import RetrievedEvidence, Text


class RankedEvidence(RetrievedEvidence):
    """A scoped search hit. relevance_score holds reciprocal rank fusion."""
    policy_id: Text
    policy_version: Text
    record_id: Text
    source_type: Literal["synthetic_policy", "public_policy", "synthetic_historical_example"]
    binding: bool
    section: Text | None = None
    source_url: Text | None = None
    dense_score: float | None = None
    bm25_score: float | None = None
