"""Hybrid search inside one policy version.

Two searches run, by meaning (dense vectors) and by exact words (BM25), and their rankings are
merged with reciprocal rank fusion. A filter keeps other policies and versions out.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Callable

from qdrant_client import QdrantClient, models

from ...schemas import ClaimIntake, PolicyCitation
from ...schemas.evidence import RankedEvidence
from .indexer import term_counts, term_index


class RetrievalError(RuntimeError):
    """The embedding provider or evidence store could not complete a search."""


def build_query(claim: ClaimIntake) -> str:
    """The words that describe the claim: treatment, diagnosis, symptoms and description."""
    parts = []
    facts = claim.entities
    if facts:
        parts.extend([facts.claim_type, facts.procedure, facts.diagnosis])
        parts.extend(facts.symptoms or [])
        parts.extend(facts.policy_terms or [])
    parts.append(claim.narrative)
    return " ".join(dict.fromkeys(part for part in parts if part))[:4000]


STOP_WORDS = {"a", "an", "and", "for", "in", "is", "of", "on", "or", "the", "to"}
MINIMUM_SCORE = {"dense": 0.45, "bm25": 0.5}
RANK_CONSTANT = 60  # the usual reciprocal rank fusion constant


def _scope(policy_id: str, policy_version: str, history: bool) -> models.Filter:
    """Only this policy version, and either its clauses or its past decisions."""
    types = ["synthetic_historical_example"] if history else ["synthetic_policy"]
    return models.Filter(
        must=[
            models.FieldCondition(key="policy_id", match=models.MatchValue(value=policy_id)),
            models.FieldCondition(key="policy_version", match=models.MatchValue(value=policy_version)),
            models.FieldCondition(key="binding", match=models.MatchValue(value=not history)),
            models.FieldCondition(key="source_type", match=models.MatchAny(any=types)),
        ]
    )


def _embed_query(embed: Callable, query: str) -> list[float]:
    """The vector for a search query."""
    try:
        (dense,) = embed([query])
        if not dense or not all(map(math.isfinite, dense)) or not any(dense):
            raise ValueError("Invalid query embedding")
    except Exception as exc:
        raise RetrievalError("Query embedding failed") from exc
    return dense


def _search_and_fuse(client: QdrantClient, collection: str, vectors: dict, scope: models.Filter, limit: int):
    """Run both searches. A record's fused score adds up 1 / (60 + its rank) over the searches."""
    scores = defaultdict(dict)
    fused = Counter()
    payloads = {}
    for name, vector in vectors.items():
        try:
            hits = client.query_points(
                collection,
                query=vector,
                using=name,
                query_filter=scope,
                limit=4 * limit,
                score_threshold=MINIMUM_SCORE[name],
                with_payload=True,
            ).points
        except Exception as exc:
            raise RetrievalError(f"{name} policy search failed") from exc
        for rank, hit in enumerate(hits, 1):
            key = str(hit.id)
            scores[key][name] = hit.score
            fused[key] += 1 / (RANK_CONSTANT + rank)
            payloads[key] = hit.payload
    best = sorted(fused, key=lambda k: (-fused[k], k))[:limit]
    return [(key, payloads[key], fused[key], scores[key]) for key in best]


def _evidence(key: str, payload: dict, fused: float, scores: dict, history: bool) -> RankedEvidence:
    """A search hit; a clause carries a citation, a past decision never does."""
    citation = (
        None
        if history
        else PolicyCitation(
            policy_id=payload["policy_id"],
            policy_version=payload["policy_version"],
            clause_id=payload["clause_id"],
            page=payload.get("page"),
            excerpt=payload["text"],
        )
    )
    return RankedEvidence(
        evidence_id=key,
        record_id=payload["record_id"],
        excerpt=payload["text"],
        citation=citation,
        source_document_id=payload["source_file"],
        source_url=payload.get("source_url"),
        section=payload.get("section"),
        source_type=payload["source_type"],
        binding=payload["binding"],
        policy_id=payload["policy_id"],
        policy_version=payload["policy_version"],
        relevance_score=fused,
        dense_score=scores.get("dense"),
        bm25_score=scores.get("bm25"),
    )


def retrieve(
    client: QdrantClient,
    collection: str,
    embed: Callable,
    claim: ClaimIntake,
    policy_id: str,
    policy_version: str,
    *,
    history: bool = False,
    limit: int = 5,
) -> list[RankedEvidence]:
    """Search this policy's clauses, or with history=True its past decisions."""
    if not policy_id.strip() or not policy_version.strip() or not 1 <= limit <= 50:
        raise ValueError("Provide a policy, version and limit from 1 to 50")
    if claim.entities and claim.entities.policy_id and claim.entities.policy_id != policy_id:
        raise ValueError("Selected policy conflicts with claim policy")
    query = build_query(claim)
    words = sorted({term_index(word) for word in term_counts(query) if word not in STOP_WORDS})
    if not words:
        return []
    vectors = {
        "dense": _embed_query(embed, query),
        "bm25": models.SparseVector(indices=words, values=[1.0] * len(words)),
    }
    scope = _scope(policy_id, policy_version, history)
    hits = _search_and_fuse(client, collection, vectors, scope, limit)
    return [_evidence(key, payload, fused, scores, history) for key, payload, fused, scores in hits]
