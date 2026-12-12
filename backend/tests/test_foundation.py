"""Basic contracts: settings, schemas and the health check."""

import json
import os
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from pydantic import ValidationError

from backend.app.core.config import Settings
from backend.app.main import app
from backend.app.schemas import (
    AdjudicationResponse,
    ClaimIntake,
    Decision,
    PolicyClause,
)


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.response = dict(
            claim_id="C1",
            decision="Approve",
            reasoning="Clause A covers the service.",
            policy_citations=[dict(policy_id="P1", policy_version="v1", clause_id="A", page=1)],
            approved_amount="101.10",
            confidence_score=0.9,
            claimed_amount="101.10",
            currency="INR",
            confidence_basis="Policy match",
            review_required=False,
        )

    def test_intake_round_trip(self):
        claim = ClaimIntake(
            claim_id="C1",
            entities=dict(service_start="2026-01-01", billed_amount="101.10"),
            documents=[dict(document_id="D1")],
        )
        self.assertEqual(claim.entities.service_start, date(2026, 1, 1))
        self.assertEqual(claim.entities.billed_amount, Decimal("101.10"))
        self.assertIsNone(claim.entities.currency)
        self.assertEqual(ClaimIntake.model_validate_json(claim.model_dump_json()), claim)

    def test_unknown_information(self):
        claim = ClaimIntake(claim_id="C1")
        self.assertIsNone(claim.documents)
        self.assertIsNone(claim.entities)
        result = AdjudicationResponse(
            **(
                self.response
                | dict(
                    decision="Needs More Information",
                    approved_amount=None,
                    confidence_score=None,
                    policy_citations=None,
                )
            )
        )
        self.assertIsNone(result.approved_amount)

    def test_supported_outcomes(self):
        outcomes = ["Approve", "Partially Approve", "Reject", "Needs More Information"]
        self.assertEqual({d.value for d in Decision}, set(outcomes))
        amounts = dict(zip(outcomes, ["101.10", "50", "0", None], strict=True))
        for outcome in outcomes:
            with self.subTest(outcome=outcome):
                result = AdjudicationResponse(
                    **(self.response | dict(decision=outcome, approved_amount=amounts[outcome]))
                )
                self.assertEqual(result.decision.value, outcome)

    def test_nested_response(self):
        clause = PolicyClause(policy_id="P1", policy_version="v1", clause_id="A", text="Covered service")
        result = AdjudicationResponse(
            **self.response,
            financial_breakdown=dict(copay_amount="0.10"),
            evidence=[dict(evidence_id="E1", excerpt=clause.text, source_document_id="P1")],
            rule_results=[dict(rule_id="R1", result="pass", explanation="Service matches")],
            fraud_signals=[dict(code="duplicate", description="Repeated reference")],
            missing_information=[dict(field="member_id", reason="Identifier absent")],
        )
        self.assertEqual(json.loads(result.model_dump_json())["approved_amount"], "101.10")
        self.assertEqual(result.financial_breakdown.copay_amount, Decimal("0.10"))

    def test_invalid_intake(self):
        for changes in [
            dict(claim_id=" "),
            dict(unknown=True),
            dict(entities=dict(billed_amount="-1")),
            dict(entities=dict(service_start="2026-02-30")),
            dict(entities=dict(service_start="2026-01-02", service_end="2026-01-01")),
            dict(documents=[dict(file_name="orphan.pdf")]),
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                ClaimIntake.model_validate(dict(claim_id="C1") | changes)

    def test_invalid_response(self):
        for changes in [
            dict(decision="Reject"),
            dict(decision="Needs More Information"),
            dict(policy_citations=[dict(policy_id="P", policy_version="1", clause_id="A")]),
            dict(decision="Pending"),
            dict(reasoning=" "),
            dict(confidence_score=1.01),
            dict(approved_amount="-1"),
            dict(policy_citations=[dict(policy_id="P1")]),
            dict(financial_breakdown=dict(copay_amount="NaN")),
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                AdjudicationResponse.model_validate(self.response | changes)
        for field in ("reasoning", "approved_amount", "confidence_score", "policy_citations"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                AdjudicationResponse.model_validate({k: v for k, v in self.response.items() if k != field})

    def test_openapi_contracts(self):
        spec = app.openapi()
        self.assertIn("/health", spec["paths"])
        schemas = spec["components"]["schemas"]
        self.assertIn("ClaimIntake", schemas)
        self.assertIn("AdjudicationResponse", schemas)
        self.assertIn("PolicyClause", schemas)

    def test_settings_hide_secrets(self):
        with patch.dict(os.environ, CLAIMS_PROVIDER_API_KEY="unit-test-placeholder"):
            settings = Settings(_env_file=None)
        self.assertEqual(settings.provider_api_key.get_secret_value(), "unit-test-placeholder")
        self.assertNotIn("unit-test-placeholder", repr(settings))
        self.assertNotIn("provider_api_key", settings.model_dump())

    def test_validation_error_omits_input_from_response_and_log(self):
        import asyncio

        from fastapi import Request
        from fastapi.exceptions import RequestValidationError

        handler = app.exception_handlers[RequestValidationError]
        error = RequestValidationError([{"input": "sensitive-test-text"}])
        with self.assertLogs("backend.app.main", level="WARNING") as logs:
            response = asyncio.run(handler(Request({"type": "http"}), error))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(json.loads(response.body), {"detail": "Invalid request data"})
        self.assertNotIn("sensitive-test-text", str(logs.output))
