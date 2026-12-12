"""Run from the project root with python -m backend.scripts.index_policies."""
import argparse
from pathlib import Path

from qdrant_client import QdrantClient

from backend.app.core.config import Settings
from backend.app.services.embedding_service import GeminiEmbeddings
from backend.app.services.policy_indexer import index_policies

BACKEND = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", default="claims_m03_v1")
    args = parser.parse_args()
    settings = Settings()
    embeddings = GeminiEmbeddings(settings)
    try:
        client = QdrantClient(path=settings.qdrant_path or str(BACKEND / ".qdrant"))
        try:
            count = index_policies(client, args.collection, BACKEND / "knowledge_base",
                                   embeddings.embed, embeddings.dimensions)
            print(f"Indexed {count} policy clauses and historical examples in {args.collection}")
        finally:
            client.close()
    finally:
        embeddings.client.close()


if __name__ == "__main__":
    main()
