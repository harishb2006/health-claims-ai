import io
import math
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from PIL import Image, ImageDraw
from qdrant_client import QdrantClient

from backend.app.services.document_processor import MAX_BYTES, MAX_PAGES, extract_document
from backend.app.services.policy_indexer import bm25_vectors, index_policies, term_index

ROOT = Path(__file__).resolve().parents[1] / "knowledge_base"


def native_pdf():
    stream = b"BT /F1 12 Tf 10 60 Td (Synthetic invoice) Tj ET"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Resources "
               b"<< /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(data)
    data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode())
    return bytes(data)


def image_fixture(fmt, pages=1):
    im = Image.new("RGB", (180, 50), "white")
    ImageDraw.Draw(im).text((5, 5), "Synthetic invoice", fill="black")
    buf = io.BytesIO()
    if pages > 1:
        im.save(buf, format=fmt, save_all=True, append_images=[im] * (pages - 1))
    else:
        im.save(buf, format=fmt)
    return buf.getvalue()


class IngestionTests(unittest.TestCase):
    def test_native_sources(self):
        for data, filename, mime in [(b"Synthetic invoice", "bill.txt", "text/plain"),
                                     (native_pdf(), "bill.pdf", "application/pdf")]:
            result, = extract_document(io.BytesIO(data), filename, mime)
            self.assertEqual((result.text, result.page, result.uncertain), ("Synthetic invoice", 1, False))

    def test_visual_sources(self):
        for fmt, name, mime in [("JPEG", "bill.jpg", "image/jpeg"), ("PNG", "bill.png", "image/png"),
                                ("PDF", "bill.pdf", "application/pdf")]:
            data = image_fixture(fmt)
            model = Mock(return_value="Synthetic invoice")
            result, = extract_document(io.BytesIO(data), name, mime, model)
            self.assertEqual(result.text, "Synthetic invoice")
            self.assertTrue(result.uncertain)
            model.assert_called_once()
            self.assertEqual(extract_document(io.BytesIO(data), name, mime)[0].text, "")

    def test_invalid_uploads(self):
        for data, name, mime in [(b"", "a.txt", "text/plain"), (b"x" * (MAX_BYTES + 1), "a.txt", "text/plain"),
                                 (b"fake", "a.pdf", "application/pdf"), (b"%PDF-broken", "a.pdf", "application/pdf"),
                                 (b"fake", "a.png", "image/png"), (image_fixture("JPEG"), "a.png", "image/png"),
                                 (b"x", "a.jpg", "text/plain"), (b"x\x00", "a.txt", "text/plain"),
                                 (image_fixture("PDF", MAX_PAGES + 1), "a.pdf", "application/pdf")]:
            with self.subTest(name=name, size=len(data)), self.assertRaises(ValueError):
                extract_document(io.BytesIO(data), name, mime)

    def test_idempotent_local_index(self):
        with closing(QdrantClient(":memory:")) as client:
            def embed(texts):
                return [[1.0, 0.5] for _ in texts]
            def snapshot():
                return {p.id: p.payload for p in client.scroll("kb", limit=100)[0]}
            self.assertEqual(index_policies(client, "kb", ROOT, embed, 2), 17)
            first = snapshot()
            index_policies(client, "kb", ROOT, embed, 2)
            self.assertEqual(first, snapshot())
            self.assertEqual(len(first), 17)
            self.assertEqual(sum(p["binding"] for p in first.values()), 9)
            with self.assertRaises(ValueError):
                index_policies(client, "kb", ROOT, embed, 3)
            with self.assertRaises(ValueError):
                index_policies(client, "kb", ROOT, lambda texts: [[float("nan"), 0]] * len(texts), 2)
            public, = [p for p in first.values() if p["source_type"] == "public_policy"]
            self.assertTrue(public["source_url"])
            self.assertEqual(public["clause_id"], "1395y-a-6")

    def test_bm25_frequency_and_length_normalization(self):
        first, _ = bm25_vectors(["cap cap", "cap claim coverage policy"])
        self.assertEqual(first.indices, [term_index("cap")])
        expected = math.log1p(0.5 / 2.5) * 2 * 2.2 / (2 + 1.2 * (0.25 + 0.75 * 2 / 3))
        self.assertAlmostEqual(first.values[0], expected)
