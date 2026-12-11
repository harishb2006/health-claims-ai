import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pypdfium2 as pdfium
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.pipeline.adjudication import PipelineDeps
from backend.tests.test_api import pdf_bytes
from backend.tests.test_retrieval import embed


class PolicyLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = Settings(_env_file=None, policy_admin_key="test", embedding_dimensions=6,
                                 policy_catalog_path=Path(tmp.name) / "catalog.sqlite3")
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.db = QdrantClient(":memory:")
        self.addCleanup(self.db.close)
        self.app.state.qdrant_client = self.db
        self.app.state.embeddings = SimpleNamespace(embed=Mock(side_effect=embed))
        self.base = "/api/v1/policies"
        self.detail = self.base + "/TEST/v1"
        self.txt = ("policy.txt", b"[A1] Emergency coverage.\n\n[A2] Elective cosmetic exclusion.", "text/plain")

    def upload(self, file=None, key="test", **fields):
        data = dict(policy_id="TEST", name="Test", policy_version="v1", effective_from="2026-01-01",
                    effective_through="2026-12-31")
        return self.client.post(self.base, data=data | fields, headers={"X-Admin-Key": key},
                                files={"file": file or self.txt})

    def test_upload_catalog_clauses_and_scored_search(self):
        first = self.upload()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["status"], "Searchable only")
        self.assertEqual(first.json(), self.upload().json())
        self.app.state.embeddings.embed.assert_called_once()
        self.assertEqual(self.upload(name="Changed").status_code, 409)
        self.assertEqual(len(self.client.get(self.base).json()["policies"]), 3)
        self.assertEqual(self.client.get(self.detail + "/progress").json(), {"indexed": 2, "total": 2})
        clauses = self.client.get(self.detail + "/clauses").json()
        self.assertEqual([(c["clause_id"], c["page"]) for c in clauses], [("A1", 1), ("A2", 1)])
        self.assertEqual(self.upload(file=("p.pdf", pdf_bytes(), "application/pdf"), policy_version="v2").status_code, 200)
        hits = self.client.get(self.detail + "/search", params={"q": "elective cosmetic"}).json()
        self.assertEqual(hits[0]["record_id"], "A2")
        self.assertTrue(all(h["policy_version"] == "v1" and not h["binding"] for h in hits))
        self.assertGreater(hits[0]["bm25_score"], 0)
        self.assertGreater(hits[0]["dense_score"], 0)
        self.assertGreater(hits[0]["relevance_score"], 0)

    def test_search_only_adjudication_and_claim_document_isolation(self):
        self.assertEqual(self.upload().status_code, 200)
        claim = self.client.get("/api/v1/demo/claims").json()["samples"][0]["claim"]
        claim["entities"].update(policy_id="TEST", policy_version="v1")
        self.app.state.pipeline_deps = PipelineDeps(invoke_adjudicator=Mock(return_value={}))
        resp = self.client.post("/api/v1/claims/adjudicate", json=claim)
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json()["decision"], "Needs More Information")
        self.assertIsNone(resp.json()["approved_amount"])
        count = self.db.count(self.settings.qdrant_collection + "_uploads").count
        self.client.post("/api/v1/documents/extract", files={"file": ("bill.txt", b"Bill", "text/plain")}).raise_for_status()
        self.assertEqual(self.db.count(self.settings.qdrant_collection + "_uploads").count, count)

    def test_large_ten_page_policy_pdf(self):
        buf = io.BytesIO()
        with pdfium.PdfDocument(pdf_bytes()) as source, pdfium.PdfDocument.new() as doc:
            for _ in range(10):
                doc.import_pages(source)
            doc.save(buf)
        # Legal PDF whitespace before the startxref marker exercises the old byte boundary.
        pdf = buf.getvalue().replace(b"startxref", b" " * (6 * 1024**2) + b"startxref")
        response = self.upload(file=("ten-pages.pdf", pdf, "application/pdf"))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([c["page"] for c in response.json()["clauses"]], list(range(1, 11)))

    def test_pdf_long_clause_indexes_continuations_on_original_page(self):
        line = "Emergency care includes assessment and treatment. " * 2
        # A native PDF text object with tightly spaced lines and no paragraph breaks.
        lines = ["[BEN-1] " + line] + [line] * 49
        operators = ") Tj T* (".join(lines)
        pdf = pdf_bytes(") Tj /F1 1 Tf 1 TL (" + operators)
        file = ("wording.pdf", pdf, "application/pdf")
        response = self.upload(file=file)
        self.assertEqual(response.status_code, 200, response.text)
        clauses = response.json()["clauses"]
        self.assertEqual([c["clause_id"] for c in clauses], ["BEN-1", "BEN-1~2"])
        self.assertTrue(all(c["page"] == 1 and len(c["text"]) <= 4000 for c in clauses))
        self.assertEqual(" ".join(" ".join(c["text"] for c in clauses).split()), " ".join(" ".join(lines).split()))
        self.assertEqual(self.client.get(self.detail + "/progress").json(), {"indexed": 2, "total": 2})
        self.assertEqual(self.upload(file=file).json(), response.json())
        self.app.state.embeddings.embed.assert_called_once()

    def test_oversized_policy_pdf_reports_limit(self):
        response = self.upload(file=("large.pdf", b" " * (32 * 1024**2 + 20000), "application/pdf"))
        self.assertEqual(response.status_code, 413)
        self.assertIn("32 MiB", response.json()["detail"])
        self.app.state.embeddings.embed.assert_not_called()

    def test_rejects_invalid_uploads(self):
        self.assertEqual(self.upload(key="wrong").status_code, 403)
        self.assertEqual(self.upload(policy_id="DEMO-CARE").status_code, 409)
        self.assertEqual(self.upload(effective_through="2025-01-01").status_code, 422)
        self.assertEqual(self.upload(file=("p.txt", b"%PDF-wrong", "text/plain")).status_code, 422)
        self.assertEqual(self.upload(file=("p.pdf", pdf_bytes(""), "application/pdf")).status_code, 422)
        self.assertEqual(self.upload(file=("p.txt", b"x" * (5 * 1024**2 + 1), "text/plain")).status_code, 413)
        self.assertEqual(self.upload(file=("p.png", b"data", "image/png")).status_code, 415)
        self.assertFalse(self.settings.policy_catalog_path.exists())
        self.settings.policy_admin_key = None
        self.assertEqual(self.upload().status_code, 503)

    def test_failed_index_is_hidden_and_retryable(self):
        self.app.state.embeddings.embed.side_effect = RuntimeError("Private provider failure")
        resp = self.upload()
        self.assertEqual(resp.status_code, 503)
        self.assertNotIn("Private", resp.text)
        self.assertEqual(len(self.client.get(self.base).json()["policies"]), 2)
        self.assertEqual(self.client.get(self.detail + "/clauses").status_code, 404)
        self.app.state.embeddings.embed.side_effect = embed
        self.assertEqual(self.upload().status_code, 200)
