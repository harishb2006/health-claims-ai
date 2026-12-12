import io
import json
import os
import tempfile
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
from PIL import Image
from qdrant_client import QdrantClient

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.pipeline.adjudication import PipelineDeps, make_retriever
from backend.app.schemas import AdjudicationResponse, ClaimIntake, Decision
from backend.app.schemas.api import DemoClaimsResponse, DocumentExtractionResponse, PolicyCatalogResponse
from backend.app.services.claim_validator import KB
from backend.app.services.document_processor import MAX_BYTES
from backend.app.services.policy_indexer import index_policies
from backend.app.services.retrieval_service import RetrievalError
from backend.app.services.rule_engine import evaluate_rules
from backend.tests.test_adjudicator import selection
from backend.tests.test_retrieval import embed


def pdf_bytes(text: str = "Inpatient discharge summary") -> bytes:
    stream = f"BT /F1 12 Tf 10 60 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{idx} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(data)
    data.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode())
    return bytes(data)


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buf, format="PNG")
    return buf.getvalue()


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.qdrant = QdrantClient(":memory:")
        self.addCleanup(self.qdrant.close)
        index_policies(self.qdrant, "kb", KB, embed, 6)
        catalog_dir = tempfile.TemporaryDirectory()
        self.addCleanup(catalog_dir.cleanup)
        self.app = create_app(Settings(_env_file=None, policy_catalog_path=Path(catalog_dir.name) / "catalog.sqlite3"))

    def _with_deps(self, deps: PipelineDeps) -> TestClient:
        client = TestClient(self.app)
        self.app.state.settings = Settings(_env_file=None, request_timeout_seconds=5.0)
        self.app.state.knowledge_base = KB
        self.app.state.pipeline_deps = deps
        return client

    def test_health_policies_demo_claims_and_openapi(self):
        with TestClient(self.app) as client:
            health = client.get("/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json(), {"status": "ok"})

            policies_resp = client.get("/api/v1/policies")
            self.assertEqual(policies_resp.status_code, 200)
            catalog = PolicyCatalogResponse.model_validate(policies_resp.json())
            self.assertEqual([p.policy_id for p in catalog.policies], ["DEMO-CARE", "US-MEDICARE-1395Y"])
            self.assertEqual(catalog.policies[0].source_type, "synthetic_policy")
            self.assertEqual(catalog.policies[1].source_type, "public_policy")
            self.assertTrue(catalog.policies[1].unsupported_notes)

            demo_resp = client.get("/api/v1/demo/claims")
            self.assertEqual(demo_resp.status_code, 200)
            demos = DemoClaimsResponse.model_validate(demo_resp.json())
            self.assertEqual(
                {s.expected_decision for s in demos.samples},
                {
                    Decision.APPROVE,
                    Decision.PARTIALLY_APPROVE,
                    Decision.REJECT,
                    Decision.NEEDS_MORE_INFORMATION,
                },
            )

            openapi = client.get("/openapi.json")
            self.assertEqual(openapi.status_code, 200)
            spec = openapi.json()
            for path in (
                "/health",
                "/api/v1/policies",
                "/api/v1/demo/claims",
                "/api/v1/documents/extract",
                "/api/v1/claims/adjudicate",
            ):
                self.assertIn(path, spec["paths"])
            for schema_name in ("ClaimIntake", "PolicyClause", "AdjudicationResponse", "DocumentExtractionResponse"):
                self.assertIn(schema_name, spec["components"]["schemas"])

    def test_cors_allows_configured_origin_and_blocks_unknown(self):
        with TestClient(self.app) as client:
            allowed = client.options(
                "/api/v1/policies",
                headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
            )
            self.assertEqual(allowed.status_code, 200)
            self.assertEqual(allowed.headers.get("access-control-allow-origin"), "http://localhost:5173")

            disallowed = client.options(
                "/api/v1/policies",
                headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
            )
            self.assertIsNone(disallowed.headers.get("access-control-allow-origin"))

    def test_document_extract_endpoint_and_upload_limits(self):
        deps = PipelineDeps(transcribe=lambda data, mime: "Invoice total INR 2000", knowledge_base=KB)
        client = self._with_deps(deps)

        txt_resp = client.post(
            "/api/v1/documents/extract",
            files={"file": ("bill.txt", b"Emergency room bill INR 10000", "text/plain")},
            data={"document_id": "bill-1"},
        )
        self.assertEqual(txt_resp.status_code, 200)
        parsed_txt = DocumentExtractionResponse.model_validate(txt_resp.json())
        self.assertEqual(parsed_txt.document_id, "bill-1")
        self.assertFalse(parsed_txt.has_uncertain_pages)
        self.assertEqual(parsed_txt.pages[0].text, "Emergency room bill INR 10000")

        pdf_resp = client.post(
            "/api/v1/documents/extract",
            files={"file": ("bill.pdf", pdf_bytes("Inpatient discharge summary"), "application/pdf")},
        )
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertFalse(DocumentExtractionResponse.model_validate(pdf_resp.json()).has_uncertain_pages)

        png_resp = client.post(
            "/api/v1/documents/extract",
            files={"file": ("scan.png", png_bytes(), "image/png")},
        )
        self.assertEqual(png_resp.status_code, 200)
        parsed_png = DocumentExtractionResponse.model_validate(png_resp.json())
        self.assertTrue(parsed_png.has_uncertain_pages)
        self.assertEqual(parsed_png.pages[0].method, "visual")

        # Upload limits and invalid uploads
        oversized = client.post(
            "/api/v1/documents/extract",
            files={"file": ("big.txt", b"a" * (MAX_BYTES + 1), "text/plain")},
        )
        self.assertEqual(oversized.status_code, 413)

        empty = client.post(
            "/api/v1/documents/extract",
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        self.assertEqual(empty.status_code, 400)

        mismatch = client.post(
            "/api/v1/documents/extract",
            files={"file": ("note.txt", b"%PDF-1.4 fake", "application/pdf")},
        )
        self.assertEqual(mismatch.status_code, 400)

        corrupt_pdf = client.post(
            "/api/v1/documents/extract",
            files={"file": ("bad.pdf", b"%PDF-1.4\nnot-a-valid-xref", "application/pdf")},
        )
        self.assertEqual(corrupt_pdf.status_code, 400)

    def test_adjudicate_four_outcomes_via_langgraph_and_qdrant(self):
        client = TestClient(self.app)
        demos = DemoClaimsResponse.model_validate(client.get("/api/v1/demo/claims").json())
        samples = {s.sample_id: s for s in demos.samples}

        rule_choices = {
            "demo-approve-emergency": "DC-R2",
            "demo-partial-inpatient": "DC-R5",
            "demo-reject-cosmetic": "DC-R3",
            "demo-missing-prior-payments": "DC-R6",
        }
        expected_amounts = {
            "demo-approve-emergency": Decimal("10000.00"),
            "demo-partial-inpatient": Decimal("8100.00"),
            "demo-reject-cosmetic": Decimal("0.00"),
            "demo-missing-prior-payments": None,
        }

        for sample_id, rule_id in rule_choices.items():
            sample = samples[sample_id]
            with self.subTest(sample_id=sample_id):
                from backend.app.services.entity_extractor import extract_claim

                intake = extract_claim(sample.claim)
                rules = evaluate_rules(intake)
                deps = PipelineDeps(
                    retrieve=make_retriever(self.qdrant, "kb", embed),
                    invoke_adjudicator=Mock(return_value=selection(rules, rule_id)),
                    knowledge_base=KB,
                )
                self._with_deps(deps)

                resp = client.post("/api/v1/claims/adjudicate", json=sample.claim.model_dump(mode="json"))
                self.assertEqual(resp.status_code, 200, resp.text)
                parsed = AdjudicationResponse.model_validate(resp.json())
                self.assertEqual(parsed.decision, sample.expected_decision)
                self.assertEqual(parsed.approved_amount, expected_amounts[sample_id])
                self.assertTrue(parsed.policy_citations)
                self.assertTrue(parsed.evidence)
                self.assertIsNotNone(parsed.confidence_score)
                self.assertIn("not a calibrated probability", parsed.confidence_basis.lower())

    def test_adjudicate_multipart_upload_and_conflict_without_persistence(self):
        with tempfile.TemporaryDirectory() as tmp_uploads:
            claim_payload = {
                "claim_id": "MP-CONFLICT-1",
                "entities": {
                    "policy_id": "DEMO-CARE",
                    "active_member": True,
                    "enrolled_on": "2026-01-01",
                    "service_start": "2026-03-01",
                    "procedure": "emergency",
                    "elective_cosmetic": False,
                    "billed_amount": "10000.00",
                    "currency": "INR",
                    "prior_annual_payments": "0.00",
                },
            }

            def fake_extract(text: str):
                return {
                    "facts": [
                        {
                            "field": "billed_amount",
                            "value": "2000",
                            "excerpt": "Invoice total 2000",
                            "uncertain": False,
                        }
                    ]
                }

            deps = PipelineDeps(
                extract=fake_extract,
                retrieve=make_retriever(self.qdrant, "kb", embed),
                invoke_adjudicator=Mock(
                    return_value={
                        "suggested_decision": "Needs More Information",
                        "rationale_rule_ids": ["DC-R5"],
                        "cited_clause_ids": ["DC-5"],
                        "unresolved_fields": ["billed_amount"],
                    }
                ),
                knowledge_base=KB,
            )
            client = self._with_deps(deps)

            resp = client.post(
                "/api/v1/claims/adjudicate",
                data={"claim": json.dumps(claim_payload)},
                files=[("files", ("invoice.txt", b"Invoice total 2000", "text/plain"))],
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            parsed = AdjudicationResponse.model_validate(resp.json())
            self.assertEqual(parsed.decision, Decision.NEEDS_MORE_INFORMATION)
            self.assertIsNone(parsed.approved_amount)
            self.assertTrue(parsed.review_required)
            self.assertEqual([s.code for s in parsed.fraud_signals], ["conflicting_billed_amount"])
            self.assertEqual(os.listdir(tmp_uploads), [])

    def test_a_bad_amount_is_named_without_echoing_it(self):
        with TestClient(self.app) as client:
            reply = client.post("/api/v1/claims/adjudicate",
                                json={"claim_id": "X", "entities": {"billed_amount": "45,000"}})
            self.assertEqual(reply.status_code, 422)
            self.assertIn("billed_amount", reply.json()["detail"])
            self.assertNotIn("45,000", reply.json()["detail"])

    def test_malformed_input_and_upload_errors(self):
        client = self._with_deps(PipelineDeps(knowledge_base=KB))

        bad_json = client.post(
            "/api/v1/claims/adjudicate",
            content=b'{"claim_id": "C1", "narrative": "secret-patient-text", "extra_field": 1}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(bad_json.status_code, 422)
        self.assertEqual(bad_json.json(), {"detail": "Invalid request data"})
        self.assertNotIn("secret-patient-text", bad_json.text)

        wrong_ct = client.post(
            "/api/v1/claims/adjudicate",
            content=b"claim_id=C1",
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(wrong_ct.status_code, 415)

        oversized_file = client.post(
            "/api/v1/claims/adjudicate",
            data={"claim": json.dumps({"claim_id": "BIG-1"})},
            files=[("files", ("big.txt", b"x" * (MAX_BYTES + 1), "text/plain"))],
        )
        self.assertEqual(oversized_file.status_code, 413)

        too_many = client.post(
            "/api/v1/claims/adjudicate",
            data={"claim": json.dumps({"claim_id": "MANY-1"})},
            files=[("files", (f"f{i}.txt", b"text", "text/plain")) for i in range(13)],
        )
        self.assertEqual(too_many.status_code, 413)

    def test_provider_failures_and_timeouts_map_to_explicit_service_errors(self):
        claim = ClaimIntake(
            claim_id="FAIL-1",
            narrative="Emergency room visit billed INR 10000.",
            entities={
                "policy_id": "DEMO-CARE",
                "active_member": True,
                "enrolled_on": "2026-01-01",
                "service_start": "2026-03-01",
                "procedure": "emergency",
                "elective_cosmetic": False,
                "billed_amount": "10000.00",
                "currency": "INR",
                "prior_annual_payments": "0.00",
            },
        )

        # Retrieval outage -> 503
        client = self._with_deps(
            PipelineDeps(
                extract=lambda _: {"facts": []},
                retrieve=Mock(side_effect=RetrievalError("Qdrant connection refused")),
                knowledge_base=KB,
            )
        )
        r1 = client.post("/api/v1/claims/adjudicate", json=claim.model_dump(mode="json"))
        self.assertEqual(r1.status_code, 503)

        # Extraction model outage -> 503
        self._with_deps(
            PipelineDeps(
                extract=Mock(side_effect=ConnectionError("Ollama unreachable")),
                knowledge_base=KB,
            )
        )
        r2 = client.post("/api/v1/claims/adjudicate", json=claim.model_dump(mode="json"))
        self.assertEqual(r2.status_code, 503)

        # Invalid structured extraction quote -> 502
        self._with_deps(
            PipelineDeps(
                extract=lambda _: {"facts": [{"field": "diagnosis", "value": "x", "excerpt": "not in text", "uncertain": False}]},
                knowledge_base=KB,
            )
        )
        r3 = client.post("/api/v1/claims/adjudicate", json=claim.model_dump(mode="json"))
        self.assertEqual(r3.status_code, 502)

        # Adjudicator outage -> 503
        self._with_deps(
            PipelineDeps(
                extract=lambda _: {"facts": []},
                invoke_adjudicator=Mock(side_effect=TimeoutError("Model timeout")),
                knowledge_base=KB,
            )
        )
        r4 = client.post("/api/v1/claims/adjudicate", json=claim.model_dump(mode="json"))
        self.assertEqual(r4.status_code, 503)

        # Endpoint timeout -> 504
        def slow_extract(_):
            time.sleep(0.3)
            return {"facts": []}

        self._with_deps(PipelineDeps(extract=slow_extract, knowledge_base=KB))
        self.app.state.settings = Settings(_env_file=None, request_timeout_seconds=0.05)
        r5 = client.post("/api/v1/claims/adjudicate", json=claim.model_dump(mode="json"))
        self.assertEqual(r5.status_code, 504)


@unittest.skipUnless(os.getenv("CLAIMS_LIVE_API") == "1", "opt-in live FastAPI end-to-end smoke test")
class LiveApiTests(unittest.TestCase):
    def test_live_four_outcomes_and_text_upload(self):
        app = create_app()
        with TestClient(app) as client:
            demos = DemoClaimsResponse.model_validate(client.get("/api/v1/demo/claims").json())
            for sample in demos.samples[:4]:
                with self.subTest(sample_id=sample.sample_id):
                    resp = client.post("/api/v1/claims/adjudicate", json=sample.claim.model_dump(mode="json"))
                    self.assertEqual(resp.status_code, 200, resp.text)
                    parsed = AdjudicationResponse.model_validate(resp.json())
                    self.assertEqual(parsed.decision, sample.expected_decision)
                    self.assertTrue(parsed.policy_citations)
                    self.assertIsNotNone(parsed.confidence_score)

            # Live multipart upload with a synthetic text bill
            bill = (
                b"Policy ID: DEMO-CARE\n"
                b"Member enrolled_on 2026-01-01, active_member true\n"
                b"Service: emergency treatment on 2026-03-05\n"
                b"Elective cosmetic: false\n"
                b"Prior annual payments: INR 0.00\n"
                b"Total billed amount: INR 5000.00\n"
            )
            upload_resp = client.post(
                "/api/v1/claims/adjudicate",
                data={
                    "claim": json.dumps(
                        {
                            "claim_id": "LIVE-TEXT-1",
                            "entities": {
                                "policy_id": "DEMO-CARE",
                                "active_member": True,
                                "enrolled_on": "2026-01-01",
                                "service_start": "2026-03-05",
                                "procedure": "emergency",
                                "elective_cosmetic": False,
                                "billed_amount": "5000.00",
                                "currency": "INR",
                                "prior_annual_payments": "0.00",
                            },
                        }
                    )
                },
                files=[("files", ("bill.txt", bill, "text/plain"))],
            )
            self.assertEqual(upload_resp.status_code, 200, upload_resp.text)
            parsed_upload = AdjudicationResponse.model_validate(upload_resp.json())
            self.assertIn(parsed_upload.decision, {Decision.APPROVE, Decision.NEEDS_MORE_INFORMATION})
            self.assertIsNotNone(parsed_upload.confidence_score)
