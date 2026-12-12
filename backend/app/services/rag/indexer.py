"""Load policy clauses and past decisions into the search database (Qdrant).

Each record gets a meaning vector and a BM25 word vector. IDs are stable, so indexing twice is safe.
"""

import hashlib
import json
import math
import re
from collections import Counter
from itertools import batched
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import models


def load_records(root: Path):
    """Every clause in the manifest (binding) and every historical example (not binding)."""

    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    manifest = read("manifest.json")
    records = []
    for entry in manifest["policies"]:
        policy = read(entry["document"])
        for clause in policy["clauses"]:
            records.append(
                {
                    **clause,
                    "record_id": clause["clause_id"],
                    "policy_id": policy["policy_id"],
                    "policy_version": policy["policy_version"],
                    "source_type": policy["source_type"],
                    "source_file": entry["document"],
                    "source_url": policy.get("url"),
                    "binding": True,
                }
            )
    history_path = manifest["historical_context"]["file"]
    history = read(history_path)
    for example in history["examples"]:
        records.append(
            {
                **example,
                "record_id": example["example_id"],
                "policy_id": history["policy_id"],
                "policy_version": history["policy_version"],
                "source_type": history["source_type"],
                "source_file": history_path,
                "binding": False,
                "text": json.dumps(example, ensure_ascii=False),
            }
        )
    return records


def term_counts(text):
    return Counter(re.findall(r"\w+", text.casefold()))


def term_index(term):
    return int.from_bytes(hashlib.blake2s(term.encode(), digest_size=4).digest(), "big")


def bm25_vectors(texts):
    """One sparse vector per text: rarer words and shorter texts weigh more (standard BM25)."""
    counts = [term_counts(text) for text in texts]
    avg_length = sum(c.total() for c in counts) / len(counts)
    frequencies = Counter(term for c in counts for term in c)
    for c in counts:
        weights = Counter()
        for term, tf in c.items():
            df = frequencies[term]
            idf = math.log1p((len(counts) - df + 0.5) / (df + 0.5))
            norm = 1.2 * (0.25 + 0.75 * c.total() / avg_length)
            weights[term_index(term)] += idf * tf * 2.2 / (tf + norm)
        yield models.SparseVector(indices=list(weights), values=list(weights.values()))


def _ensure_collection(client, collection, dimensions) -> None:
    """Create the collection, or check an existing one has the vectors we are about to write."""
    if not client.collection_exists(collection):
        client.create_collection(
            collection,
            vectors_config={"dense": models.VectorParams(size=dimensions, distance=models.Distance.COSINE)},
            sparse_vectors_config={"bm25": models.SparseVectorParams()},
        )
    params = client.get_collection(collection).config.params
    if (
        not isinstance(params.vectors, dict)
        or "dense" not in params.vectors
        or params.vectors["dense"].size != dimensions
        or params.vectors["dense"].distance != models.Distance.COSINE
        or "bm25" not in (params.sparse_vectors or {})
    ):
        raise ValueError("Incompatible collection vector configuration")


def _point(record, sparse, dense, dimensions) -> models.PointStruct:
    """Build one search record with both its meaning and keyword vectors."""
    if len(dense) != dimensions or not all(map(math.isfinite, dense)) or not any(dense):
        raise ValueError("Invalid dense embedding")
    identity = [record[k] for k in ("policy_id", "policy_version", "source_type", "record_id")]
    return models.PointStruct(
        id=str(uuid5(NAMESPACE_URL, json.dumps(identity))), payload=record, vector={"dense": dense, "bm25": sparse}
    )


def index_policies(client, collection, root, embed, dimensions) -> int:
    """Write the whole knowledge base into the collection and return the record count."""
    records = load_records(root)
    _ensure_collection(client, collection, dimensions)
    sparse_vectors = bm25_vectors([record["text"] for record in records])
    for batch in batched(zip(records, sparse_vectors, strict=True), 16):
        dense_vectors = embed([record["text"] for record, _ in batch])
        points = [
            _point(record, sparse, dense, dimensions)
            for (record, sparse), dense in zip(batch, dense_vectors, strict=True)
        ]
        client.upsert(collection, points=points, wait=True)
    return len(records)
