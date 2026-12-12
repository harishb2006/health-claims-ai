"""Saving, listing, reading and deleting claims."""

import os
import time
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.pipeline.adjudication import PIPELINE_STAGES, PipelineDeps
from backend.app.schemas import ClaimIntake, Decision
from backend.app.services.llm.extractor import extract_claim
from backend.app.services.rules.engine import evaluate_rules
from backend.app.services.rules.facts import KB
from backend.tests.test_adjudicator import cases, selection


class _FakeCursor:
    def __init__(self, docs: list[dict], projection: dict | None = None):
        self._docs = docs
        self._projection = projection

    def sort(self, field: str, direction: int):
        reverse = direction < 0
        self._docs = sorted(self._docs, key=lambda d: d[field], reverse=reverse)
        return self

    def limit(self, count: int):
        self._docs = self._docs[:count]
        return self

    async def to_list(self, length: int = 50):
        out = []
        for doc in self._docs[:length]:
            row = dict(doc)
            if self._projection:
                for key, inc in self._projection.items():
                    if inc == 0:
                        row.pop(key, None)
            out.append(row)
        return out


class _FakeCollection:
    def __init__(self):
        self.docs: list[dict] = []

    async def insert_one(self, doc: dict):
        self.docs.append(dict(doc))

    async def update_one(self, query: dict, update: dict):
        for doc in self.docs:
            if doc.get("_id") == query.get("_id"):
                for key, val in update.get("$set", {}).items():
                    doc[key] = val
                return SimpleNamespace(matched_count=1)
        return SimpleNamespace(matched_count=0)

    async def delete_one(self, query: dict):
        for idx, doc in enumerate(self.docs):
            if doc.get("_id") == query.get("_id"):
                self.docs.pop(idx)
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)

    def find(self, query: dict, projection: dict | None = None):
        matched = []
        for doc in self.docs:
            if "decision" in query and doc.get("decision") != query["decision"]:
                continue
            if "claim_id" in query:
                pattern = query["claim_id"]["$regex"]
                import re

                if not re.search(pattern, doc.get("claim_id", ""), re.IGNORECASE):
                    continue
            if "_id" in query:
                id_q = query["_id"]
                oid = doc["_id"]
                if "$gte" in id_q and oid < id_q["$gte"]:
                    continue
                if "$lt" in id_q and oid >= id_q["$lt"]:
                    continue
            matched.append(dict(doc))
        return _FakeCursor(matched, projection)

    async def find_one(self, query: dict, projection: dict | None = None):
        for doc in self.docs:
            if doc.get("_id") == query.get("_id"):
                row = dict(doc)
                if projection:
                    for key, inc in projection.items():
                        if inc == 0:
                            row.pop(key, None)
                return row
        return None


def _wait_for_terminal(client: TestClient, record_id: str, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = client.get(f"/api/v1/claims/{record_id}")
        assert resp.status_code == 200, resp.text
        data = resp.json()
        if data["adjudication_status"] in {"completed", "failed"}:
            return data
        time.sleep(0.02)
    raise AssertionError("Timed out waiting for background adjudication")


class HistoryApiTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(Settings(_env_file=None))
        self.collection = _FakeCollection()

    def _configure_deps(self, claim_payload: dict) -> None:
        intake = extract_claim(ClaimIntake.model_validate(claim_payload))
        rules = evaluate_rules(intake)
        rule_id = "DC-R3" if rules.decision == Decision.REJECT else "DC-R5"
        self.app.state.settings = Settings(_env_file=None, request_timeout_seconds=5.0)
        self.app.state.knowledge_base = KB
        self.app.state.claim_records = self.collection
        self.app.state.pipeline_deps = PipelineDeps(
            invoke_adjudicator=Mock(return_value=selection(rules, rule_id)),
            knowledge_base=KB,
        )

    def test_dashboard_saves_each_outcome_with_the_bill_as_the_charge(self):
        with TestClient(self.app) as client:
            self.app.state.claim_records = self.collection
            self.app.state.pipeline_deps = PipelineDeps(
                extract=lambda text: {"facts": []}, invoke_adjudicator=Mock(return_value={}), knowledge_base=KB
            )
            for intake, _, expected in cases():
                with self.subTest(claim=intake.claim_id):
                    facts = intake.entities
                    bill = (
                        f"Policy ID: {facts.policy_id}\nProcedure: {facts.procedure}\n"
                        f"Total billed amount: {facts.currency} {facts.billed_amount}\n"
                        f"Service date: {facts.service_start.isoformat()}"
                    )
                    # The uploaded bill is the only source of the charge.
                    claim = ClaimIntake(
                        claim_id=intake.claim_id, entities=facts.model_copy(update={"billed_amount": None})
                    )
                    response = client.post(
                        "/api/v1/claims",
                        data={"claim": claim.model_dump_json()},
                        files={"files": ("bill.txt", bill, "text/plain")},
                    )
                    self.assertEqual(response.status_code, 201, response.text)
                    saved = _wait_for_terminal(client, response.json()["id"])
                    self.assertEqual(saved["decision"], expected["decision"])
                    self.assertEqual(saved["approved_amount"], expected["approved_amount"])

    def test_create_progress_filter_read_and_delete_saved_claims(self):
        claim_partial = {
            "claim_id": "HIST-SAVE-1",
            "entities": {
                "policy_id": "DEMO-CARE",
                "active_member": True,
                "enrolled_on": "2026-01-01",
                "service_start": "2026-03-01",
                "procedure": "inpatient",
                "elective_cosmetic": False,
                "billed_amount": "10000.00",
                "currency": "INR",
                "prior_annual_payments": "0.00",
            },
        }
        claim_reject = {
            "claim_id": "HIST-SAVE-2",
            "entities": {
                "policy_id": "DEMO-CARE",
                "active_member": True,
                "enrolled_on": "2026-01-01",
                "service_start": "2026-03-01",
                "procedure": "inpatient",
                "elective_cosmetic": True,
                "billed_amount": "5000.00",
                "currency": "INR",
                "prior_annual_payments": "0.00",
            },
        }

        with TestClient(self.app) as client:
            self._configure_deps(claim_partial)
            created = client.post("/api/v1/claims", json=claim_partial)
            self.assertEqual(created.status_code, 201, created.text)
            initial = created.json()
            self.assertEqual(initial["adjudication_status"], "pending")
            self.assertEqual(len(initial["steps"]), len(PIPELINE_STAGES))

            saved = _wait_for_terminal(client, initial["id"])
            self.assertEqual(saved["adjudication_status"], "completed")
            self.assertEqual(saved["progress"], 100)
            self.assertTrue(all(s["status"] == "completed" for s in saved["steps"]))
            self.assertEqual(saved["decision"], "Partially Approve")
            self.assertEqual(saved["approved_amount"], "8100.00")
            self.assertEqual(saved["result"]["decision"], "Partially Approve")

            self._configure_deps(claim_reject)
            created2 = client.post("/api/v1/claims", json=claim_reject)
            self.assertEqual(created2.status_code, 201)
            _wait_for_terminal(client, created2.json()["id"])

            listed = client.get("/api/v1/claims")
            self.assertEqual(listed.status_code, 200)
            rows = listed.json()
            self.assertEqual([r["claim_id"] for r in rows], ["HIST-SAVE-2", "HIST-SAVE-1"])

            filtered = client.get("/api/v1/claims", params={"decision": "Reject", "search": "SAVE-2"})
            self.assertEqual(filtered.status_code, 200)
            self.assertEqual(len(filtered.json()), 1)

            today = date.today().isoformat()
            date_filtered = client.get("/api/v1/claims", params={"date_from": today, "date_to": today})
            self.assertEqual(date_filtered.status_code, 200)
            self.assertEqual(len(date_filtered.json()), 2)

            bad_dates = client.get("/api/v1/claims", params={"date_from": "2026-12-31", "date_to": "2026-01-01"})
            self.assertEqual(bad_dates.status_code, 400)

            deleted = client.delete(f"/api/v1/claims/{saved['id']}")
            self.assertEqual(deleted.status_code, 200)
            self.assertEqual(deleted.json(), {"deleted": True, "id": saved["id"]})
            self.assertEqual(client.get(f"/api/v1/claims/{saved['id']}").status_code, 404)
            self.assertEqual(client.delete(f"/api/v1/claims/{saved['id']}").status_code, 404)
            self.assertEqual(client.delete("/api/v1/claims/not-an-oid").status_code, 404)

    def test_background_failure_marks_claim_failed(self):
        claim = {
            "claim_id": "HIST-FAIL-1",
            "entities": {
                "policy_id": "DEMO-CARE",
                "active_member": True,
                "enrolled_on": "2026-01-01",
                "service_start": "2026-03-01",
                "procedure": "emergency",
                "elective_cosmetic": False,
                "billed_amount": "5000.00",
                "currency": "INR",
                "prior_annual_payments": "0.00",
            },
        }
        with TestClient(self.app) as client:
            self.app.state.settings = Settings(_env_file=None, request_timeout_seconds=5.0)
            self.app.state.knowledge_base = KB
            self.app.state.claim_records = self.collection
            self.app.state.pipeline_deps = PipelineDeps(
                invoke_adjudicator=Mock(side_effect=TimeoutError("Model timeout")),
                knowledge_base=KB,
            )

            created = client.post("/api/v1/claims", json=claim)
            self.assertEqual(created.status_code, 201)
            failed = _wait_for_terminal(client, created.json()["id"])
            self.assertEqual(failed["adjudication_status"], "failed")
            self.assertIsNone(failed["result"])
            self.assertIn("unavailable", failed["error_message"].lower())

    def test_mongodb_error_returns_503(self):
        with TestClient(self.app) as client:
            failing = Mock()
            failing.find = Mock(side_effect=PyMongoError("connection refused"))
            self.app.state.claim_records = failing

            resp = client.get("/api/v1/claims")
            self.assertEqual(resp.status_code, 503)
            self.assertIn("MongoDB", resp.json()["detail"])


@unittest.skipUnless(os.getenv("CLAIMS_LIVE_MONGODB") == "1", "opt-in live MongoDB persistence test")
class LiveMongoHistoryTests(unittest.TestCase):
    def test_round_trip_with_local_mongodb(self):
        db_name = f"claims_ai_test_{ObjectId()}"
        settings = Settings(mongodb_database=db_name)
        app = create_app(settings)
        claim = {
            "claim_id": "MONGO-LIVE-1",
            "entities": {
                "policy_id": "DEMO-CARE",
                "active_member": True,
                "enrolled_on": "2026-01-01",
                "service_start": "2026-03-01",
                "procedure": "inpatient",
                "elective_cosmetic": False,
                "billed_amount": "10000.00",
                "currency": "INR",
                "prior_annual_payments": "0.00",
            },
        }
        intake = extract_claim(ClaimIntake.model_validate(claim))
        rules = evaluate_rules(intake)

        try:
            with TestClient(app) as client:
                app.state.pipeline_deps = PipelineDeps(
                    invoke_adjudicator=Mock(return_value=selection(rules, "DC-R5")),
                    knowledge_base=KB,
                )
                created = client.post("/api/v1/claims", json=claim)
                self.assertEqual(created.status_code, 201, created.text)
                record_id = created.json()["id"]
                finished = _wait_for_terminal(client, record_id)
                self.assertEqual(finished["adjudication_status"], "completed")
                listed = client.get("/api/v1/claims")
                self.assertEqual([r["id"] for r in listed.json()], [record_id])
                deleted = client.delete(f"/api/v1/claims/{record_id}")
                self.assertEqual(deleted.status_code, 200)
                self.assertEqual(client.get("/api/v1/claims").json(), [])
        finally:
            from pymongo import MongoClient

            mc = MongoClient(settings.mongodb_uri.get_secret_value())
            mc.drop_database(db_name)
            mc.close()
