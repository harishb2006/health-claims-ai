"""The rules engine: dates, exclusions, deductible, co-pay, limits and rounding."""

import json
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from backend.app.schemas import ClaimIntake, Decision
from backend.app.services.documents.reader import PageText
from backend.app.services.llm.extractor import extract_claim
from backend.app.services.rules.engine import PolicyDataError, evaluate_rules
from backend.app.services.rules.facts import KB

CORE_EXAMPLES = {
    "HIST-01",
    "HIST-02",
    "HIST-03",
    "HIST-04",
}  # rule-engine fixtures; later examples are advisory narratives


def intake(**changes):
    fields = dict(
        policy_id="DEMO-CARE",
        active_member=True,
        enrolled_on="2026-01-01",
        service_start="2026-03-01",
        procedure="inpatient",
        elective_cosmetic=False,
        billed_amount="10000.00",
        currency="INR",
        prior_annual_payments="0.00",
    )
    return extract_claim(ClaimIntake(claim_id="rule-test", entities=fields | changes))


class RuleTests(unittest.TestCase):
    def test_four_historical_fixtures_against_binding_source(self):
        history = json.loads((KB / "historical_examples/demo-care.json").read_text())
        source = json.loads((KB / "synthetic_policies/demo-care.json").read_text())
        clauses = {c["clause_id"]: c["text"] for c in source["clauses"]}
        for row in (r for r in history["examples"] if r["example_id"] in CORE_EXAMPLES):
            with self.subTest(example=row["example_id"]):
                fields = row["facts"].copy()
                fields["service_start"] = fields.pop("service_date")
                fields["procedure"] = fields.pop("service")
                evaluation = evaluate_rules(intake(**fields))
                expected = row["expected"]
                self.assertEqual(evaluation.decision.value, expected["decision"])
                amount = expected["approved_amount"]
                self.assertEqual(evaluation.approved_amount, Decimal(amount) if amount is not None else None)
                citations = [c for r in evaluation.rule_results for c in r.policy_citations]
                self.assertTrue(set(expected["clause_ids"]) <= {c.clause_id for c in citations})
                for citation in citations:
                    self.assertEqual(citation.excerpt, clauses[citation.clause_id])
                    self.assertEqual(citation.policy_version, source["policy_version"])

    def test_date_and_enrollment_boundaries(self):
        for start, decision in [
            ("2026-01-01", Decision.APPROVE),
            ("2026-12-31", Decision.APPROVE),
            ("2025-12-31", Decision.REJECT),
            ("2027-01-01", Decision.REJECT),
        ]:
            with self.subTest(start=start):
                result = evaluate_rules(intake(service_start=start, procedure="emergency", policy_version="2026.1"))
                self.assertEqual(result.decision, decision)
        for start, decision in [("2026-01-30", Decision.REJECT), ("2026-01-31", Decision.PARTIALLY_APPROVE)]:
            self.assertEqual(evaluate_rules(intake(service_start=start)).decision, decision)
        for changes in (dict(active_member=False), dict(enrolled_on="2026-03-02")):
            self.assertEqual(evaluate_rules(intake(**changes)).approved_amount, 0)

    def test_known_exclusion_precedes_missing_financials(self):
        result = evaluate_rules(intake(elective_cosmetic=True, prior_annual_payments=None, billed_amount=None))
        self.assertEqual((result.decision, result.approved_amount), (Decision.REJECT, 0))
        self.assertEqual(evaluate_rules(intake(procedure="other")).decision, Decision.REJECT)
        self.assertEqual(
            evaluate_rules(intake(procedure="unclassified surgery")).decision, Decision.NEEDS_MORE_INFORMATION
        )

    def test_classification_uses_explicit_setting(self):
        result = evaluate_rules(intake(procedure="appendectomy", claim_type="inpatient"))
        self.assertEqual(result.approved_amount, 8100)
        result = evaluate_rules(intake(procedure="inpatient", claim_type="emergency"))
        self.assertIsNone(result.approved_amount)

    def test_half_up_and_member_share_before_caps(self):
        rounded = evaluate_rules(intake(billed_amount="1000.05"))
        self.assertEqual(rounded.financial_breakdown.copay_amount, Decimal(".01"))
        self.assertEqual(rounded.approved_amount, Decimal(".04"))
        limited = evaluate_rules(intake(billed_amount="51000", prior_annual_payments="75000"))
        b = limited.financial_breakdown
        self.assertEqual(
            [
                b.deductible_amount,
                b.copay_amount,
                b.per_claim_cap_reduction,
                b.annual_cap_reduction,
                limited.approved_amount,
            ],
            [1000, 5000, 15000, 5000, 25000],
        )
        for changes in [dict(billed_amount="5"), dict(prior_annual_payments="100001")]:
            result = evaluate_rules(intake(**changes))
            self.assertEqual((result.decision, result.approved_amount), (Decision.REJECT, 0))

    def test_missing_or_unsupported_information(self):
        for changes in [
            dict(prior_annual_payments=None),
            dict(elective_cosmetic=None),
            dict(currency="USD"),
            dict(billed_amount="100.001"),
            dict(policy_id="UNKNOWN-PLAN"),
            dict(policy_version="unknown"),
            dict(service_start="2027-01-01"),
        ]:
            with self.subTest(changes=changes):
                result = evaluate_rules(intake(**changes))
                self.assertEqual(result.decision, Decision.NEEDS_MORE_INFORMATION)
                self.assertIsNone(result.approved_amount)
                self.assertTrue(result.missing_information)

    def test_invoice_conflict_is_a_review_signal(self):
        claim = ClaimIntake(claim_id="conflict", entities=intake().entities, documents=[dict(document_id="invoice")])
        pages = {"invoice": [PageText(1, "Invoice total 2000", "native", False)]}
        assessment = extract_claim(
            claim,
            pages,
            extract=lambda _: {
                "facts": [dict(field="billed_amount", value="2000", excerpt="Invoice total 2000", uncertain=False)]
            },
        )
        result = evaluate_rules(assessment)
        self.assertEqual(result.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertTrue(result.review_required)
        (signal,) = result.fraud_signals
        self.assertEqual(signal.code, "conflicting_billed_amount")
        self.assertEqual(len(signal.evidence_ids), 2)
        self.assertFalse(evaluate_rules(intake()).fraud_signals)

    def test_unknown_rules_and_damaged_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "kb"
            shutil.copytree(KB, root)
            path = root / "structured_rules/demo-care.json"
            original = json.loads(path.read_text())
            path.write_text(json.dumps(original | {"rules": original["rules"][:-1]}))
            self.assertIsNone(evaluate_rules(intake(), knowledge_base=root).approved_amount)
            original["rules"][0]["clause_id"] = "absent"
            path.write_text(json.dumps(original))
            with self.assertRaises(PolicyDataError):
                evaluate_rules(intake(), knowledge_base=root)
