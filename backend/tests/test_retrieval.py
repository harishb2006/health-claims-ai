import os
import unittest
from pathlib import Path
from unittest.mock import Mock

from qdrant_client import QdrantClient, models

from backend.app.schemas import ClaimIntake, ExtractedClaimEntities
from backend.app.services.rag.indexer import index_policies
from backend.app.services.rag.retriever import build_query, retrieve, RetrievalError

KB = Path(__file__).resolve().parents[1] / "knowledge_base"
# Each synthetic query has one expected source clause, fixed before execution.
FIXTURES = [("covered categories emergency treatment", "DC-2"),
            ("elective cosmetic", "DC-3"), ("elapsed calendar days enrollment", "DC-4"),
            ("deductible copay paise", "DC-5")]


def embed(texts):
    # Deterministic stand-in only for the provider. Both Qdrant searches are real.
    return [[float(word in text.lower()) for word in ("categories", "cosmetic", "elapsed", "copay", "elective")]
            + [0.1, float("astronomy" in text.lower())] for text in texts]


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        index_policies(self.client, "kb", KB, embed, 7)

    def search(self, text, policy="DEMO-CARE", version="2026.1", **kwargs):
        claim = ClaimIntake(claim_id="C1", entities=ExtractedClaimEntities(procedure=text))
        return retrieve(self.client, "kb", embed, claim, policy, version, **kwargs)

    def test_fixture_recall_and_citations(self):
        for text, expected in FIXTURES:
            with self.subTest(query=text):
                hits = self.search(text, limit=3)
                self.assertIn(expected, [hit.record_id for hit in hits])
                for hit in hits:
                    self.assertEqual(hit.citation.excerpt, hit.excerpt)
                    self.assertEqual(hit.citation.clause_id, hit.record_id)
                    self.assertTrue(hit.section)
                    self.assertTrue(hit.binding)

    def test_fusion_adds_both_ranks(self):
        top = self.search("elective cosmetic")[0]
        self.assertEqual(top.record_id, "DC-3")
        self.assertGreater(top.dense_score, 0)
        self.assertGreater(top.bm25_score, 0)
        self.assertAlmostEqual(top.relevance_score, 2 / 61)

    def test_policy_version_and_history_isolation(self):
        # Plant an identical cosmetic exclusion in a different policy version.
        points, _ = self.client.scroll("kb", limit=32, with_vectors=True)
        p = next(point for point in points if point.payload["record_id"] == "DC-3")
        self.client.upsert("kb", [models.PointStruct(id=42, vector=p.vector,
                           payload=p.payload | {"policy_id": "DEMO-CARE", "policy_version": "other"})])
        hits = self.search("elective cosmetic")
        self.assertTrue(all(h.policy_version == "2026.1" and h.policy_id == "DEMO-CARE" for h in hits))
        public = self.search("personal comfort items", "US-MEDICARE-1395Y", "USCODE-2023")
        self.assertEqual([h.record_id for h in public], ["1395y-a-6"])
        self.assertTrue(public[0].source_url)
        examples = self.search("cosmetic", history=True)
        self.assertTrue(examples)
        self.assertTrue(all(not h.binding and h.citation is None for h in examples))
        self.assertEqual(self.search("cosmetic", version="missing"), [])

    def test_empty_and_weak(self):
        self.assertEqual(self.search("astronomy telescope"), [])
        unused = Mock()
        self.assertEqual(retrieve(self.client, "kb", unused, ClaimIntake(claim_id="C"),
                                  "DEMO-CARE", "2026.1"), [])
        unused.assert_not_called()

    def test_query_and_service_errors(self):
        claim = ClaimIntake(claim_id="C1", narrative="inpatient", entities=ExtractedClaimEntities(
            procedure="inpatient", symptoms=["pain"], policy_id="DEMO-CARE", member_id="private"))
        self.assertEqual(build_query(claim), "inpatient pain")
        with self.assertRaises(ValueError):
            retrieve(self.client, "kb", embed, claim, "OTHER", "1")
        with self.assertRaisesRegex(RetrievalError, "embedding"):
            retrieve(self.client, "kb", Mock(side_effect=TimeoutError), claim, "DEMO-CARE", "2026.1")
        with self.assertRaisesRegex(RetrievalError, "search failed"):
            retrieve(self.client, "absent", embed, claim, "DEMO-CARE", "2026.1")


@unittest.skipUnless(os.environ.get("CLAIMS_LIVE_RETRIEVAL") == "1",
                     "opt-in live Gemini retrieval smoke test")
class LiveRetrievalTest(unittest.TestCase):
    def test_indexed_policy_query(self):
        from backend.app.core.config import Settings
        from backend.app.services.rag.embeddings import GeminiEmbeddings

        index_path = KB.parent / ".qdrant"
        self.assertTrue(index_path.is_dir(), "Run the M03 index command first")
        client = QdrantClient(path=str(index_path))
        self.addCleanup(client.close)
        embeddings = GeminiEmbeddings(Settings())
        self.addCleanup(embeddings.client.close)
        claim = ClaimIntake(claim_id="live-smoke", narrative="elective cosmetic treatment")
        hits = retrieve(client, "claims_m03_v1", embeddings.embed, claim, "DEMO-CARE", "2026.1")
        self.assertIn("DC-3", [hit.record_id for hit in hits])
