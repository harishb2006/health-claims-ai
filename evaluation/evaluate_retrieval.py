"""Measure policy search on its own: does the expected clause come back near the top?

Compares dense search only, BM25 keyword search only, and the hybrid of both (reciprocal rank
fusion, as the app uses). Cases and expected clauses are in retrieval_cases.json, written first.
Uses the live embedding model and the local index (CLAIMS_QDRANT_PATH, or backend/.qdrant).
Stop the API first: the local index allows one process. Run from the project root:
    backend/venv/bin/python -m evaluation.evaluate_retrieval
"""

import json
from collections import Counter
from pathlib import Path

from qdrant_client import QdrantClient, models

from backend.app.core.config import Settings
from backend.app.services.rag.embeddings import GeminiEmbeddings
from backend.app.services.rag.indexer import term_counts, term_index

EVAL_DIR = Path(__file__).resolve().parent
POLICY = ("DEMO-CARE", "2026.1")
DEPTH = 20  # candidates per method; enough to find where the expected clause ranks


def rankings(client, collection, embed, query: str) -> dict[str, list[str]]:
    """Clause IDs in rank order for dense, BM25 and their fusion (no score thresholds, to compare fairly)."""
    scope = models.Filter(
        must=[
            models.FieldCondition(key="policy_id", match=models.MatchValue(value=POLICY[0])),
            models.FieldCondition(key="policy_version", match=models.MatchValue(value=POLICY[1])),
            models.FieldCondition(key="binding", match=models.MatchValue(value=True)),
        ]
    )
    indices = sorted({term_index(term) for term in term_counts(query)})
    sparse = models.SparseVector(indices=indices, values=[1.0] * len(indices))
    found = {}
    for name, vector in (("dense", embed([query])[0]), ("bm25", sparse)):
        points = client.query_points(
            collection, query=vector, using=name, query_filter=scope, limit=DEPTH, with_payload=True
        ).points
        found[name] = [p.payload["record_id"] for p in points]
    fused = Counter()
    for ranked in found.values():
        for rank, clause in enumerate(ranked, 1):
            fused[clause] += 1 / (60 + rank)
    found["hybrid"] = sorted(fused, key=lambda c: (-fused[c], c))
    return found


def score(cases, ranked_lists, k=3) -> dict:
    """recall@k: share of cases whose clause is in the top k. MRR: mean of 1/rank (0 if not found)."""
    hits, reciprocal = 0, 0.0
    for case, ranked in zip(cases, ranked_lists):
        if case["expected_clause"] in ranked[:k]:
            hits += 1
        if case["expected_clause"] in ranked:
            reciprocal += 1 / (ranked.index(case["expected_clause"]) + 1)
    return {f"recall@{k}": round(hits / len(cases), 3), "mrr": round(reciprocal / len(cases), 3)}


def main():
    """Measure how often each search method finds the right clause."""
    cases = json.loads((EVAL_DIR / "retrieval_cases.json").read_text())["cases"]
    settings = Settings()
    path = settings.qdrant_path or str(EVAL_DIR.parent / "backend" / ".qdrant")
    embeddings = GeminiEmbeddings(settings)
    client = QdrantClient(path=path)
    try:
        per_case = [rankings(client, settings.qdrant_collection, embeddings.embed, c["query"]) for c in cases]
    finally:
        client.close()
    report = {method: score(cases, [r[method] for r in per_case]) for method in ("dense", "bm25", "hybrid")}
    report["cases"] = [{**c, **{m: r[m][:3] for m in ("dense", "bm25", "hybrid")}} for c, r in zip(cases, per_case)]
    (EVAL_DIR / "retrieval_results.json").write_text(json.dumps(report, indent=2) + "\n")
    for method in ("dense", "bm25", "hybrid"):
        print(f"{method:7} recall@3 {report[method]['recall@3']:.3f}  MRR {report[method]['mrr']:.3f}")


if __name__ == "__main__":
    main()
