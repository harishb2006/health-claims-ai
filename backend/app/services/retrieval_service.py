"""Hybrid search over one policy version: dense + BM25, merged with reciprocal rank fusion.

Filters keep results to the selected policy and version, so policies never mix.
"""
import math
from collections import Counter, defaultdict
from collections.abc import Callable

from qdrant_client import QdrantClient, models

from ..schemas import ClaimIntake, PolicyCitation
from ..schemas.evidence import RankedEvidence
from .policy_indexer import term_counts, term_index


class RetrievalError(RuntimeError):
    """The embedding provider or evidence store could not complete a search."""


def build_query(claim: ClaimIntake) -> str:
    parts = []
    facts = claim.entities
    if facts:
        parts.extend([facts.claim_type, facts.procedure, facts.diagnosis])
        parts.extend(facts.symptoms or [])
        parts.extend(facts.policy_terms or [])
    parts.append(claim.narrative)
    return " ".join(dict.fromkeys(part for part in parts if part))[:4000]


def retrieve(client: QdrantClient, collection: str, embed: Callable, claim: ClaimIntake,
             policy_id: str, policy_version: str, *, history: bool = False,
             limit: int = 5, searchable_only: bool = False) -> list[RankedEvidence]:
    """Search clauses by default. Request advisory examples in a separate call."""
    if not policy_id.strip() or not policy_version.strip() or not 1 <= limit <= 50:
        raise ValueError("Provide a policy, version and limit from 1 to 50")
    if claim.entities and claim.entities.policy_id and claim.entities.policy_id != policy_id:
        raise ValueError("Selected policy conflicts with claim policy")
    query = build_query(claim)
    indices = sorted({term_index(word) for word in term_counts(query)
                      if word not in {"a", "an", "and", "for", "in", "is", "of", "on", "or", "the", "to"}})
    if not indices:
        return []
    types = ["synthetic_historical_example"] if history else ["public_policy", "synthetic_policy"]
    scope = models.Filter(must=[
        models.FieldCondition(key="policy_id", match=models.MatchValue(value=policy_id)),
        models.FieldCondition(key="policy_version", match=models.MatchValue(value=policy_version)),
        models.FieldCondition(key="binding", match=models.MatchValue(value=not (history or searchable_only))),
        models.FieldCondition(key="source_type", match=models.MatchAny(any=types)),
    ])
    try:
        dense, = embed([query])
        if not dense or not all(map(math.isfinite, dense)) or not any(dense):
            raise ValueError("Invalid query embedding")
    except Exception as exc:
        raise RetrievalError("Query embedding failed") from exc

    sparse = models.SparseVector(indices=indices, values=[1.0] * len(indices))
    scores = defaultdict(dict)
    fusion = Counter()
    payloads = {}
    for name, vector, threshold in [("dense", dense, 0.45), ("bm25", sparse, 0.5)]:
        try:
            hits = client.query_points(collection, query=vector, using=name, query_filter=scope,
                                       limit=4 * limit, score_threshold=threshold, with_payload=True).points
        except Exception as exc:
            raise RetrievalError(f"{name} policy search failed") from exc
        for rank, hit in enumerate(hits, 1):
            key = str(hit.id)
            scores[key][name] = hit.score
            fusion[key] += 1 / (60 + rank)
            payloads[key] = hit.payload

    result = []
    for key in sorted(fusion, key=lambda k: (-fusion[k], k))[:limit]:
        p = payloads[key]
        citation = None if history else PolicyCitation(
            policy_id=policy_id, policy_version=policy_version, clause_id=p["clause_id"],
            page=p.get("page"), excerpt=p["text"])
        result.append(RankedEvidence(
            evidence_id=key, record_id=p["record_id"], excerpt=p["text"], citation=citation,
            source_document_id=p["source_file"], source_url=p.get("source_url"), section=p.get("section"),
            source_type=p["source_type"], binding=p["binding"], policy_id=p["policy_id"],
            policy_version=p["policy_version"], relevance_score=fusion[key],
            dense_score=scores[key].get("dense"), bm25_score=scores[key].get("bm25")))
    return result
