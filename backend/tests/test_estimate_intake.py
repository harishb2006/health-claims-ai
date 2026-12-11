import unittest
from unittest.mock import Mock

from backend.app.schemas import ClaimIntake, Decision
from backend.app.services.document_processor import PageText
from backend.app.services.entity_extractor import extract_claim
from backend.app.services.rule_engine import evaluate_rules


class EstimateTests(unittest.TestCase):
    def intake(self, invoice="", selected=None):
        pages = {"quote": [PageText(1, "Policy number ABC-2026\nClaim reference REF-42\n"
                                    "Proposed procedure Lens implantation\nEstimated amount 38,000", "native", False),
                           PageText(2, "Billing status: Estimate only\nTOTAL ESTIMATED\n36,000\n"
                                    "Amount claimed Not determined\nPayment received 0", "native", False)]}
        if invoice:
            pages["final"] = [PageText(1, invoice, "native", False)]
        claim = ClaimIntake(claim_id="estimate", entities={"policy_id": selected},
                            documents=[{"document_id": k} for k in pages])
        return extract_claim(claim, pages, extract=Mock(side_effect=AssertionError("Unexpected model call")))

    def test_provisional_amounts_are_not_claims_or_fraud(self):
        intake = self.intake()
        self.assertEqual(intake.entities.policy_id, "ABC-2026")
        rules = evaluate_rules(intake)
        self.assertEqual(rules.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertEqual(rules.fraud_signals, [])
        self.assertIsNone(rules.approved_amount)
        self.assertIsNone(rules.claimed_amount)
        questions = {q.field: q.reason for q in rules.missing_information}
        self.assertEqual(set(questions), {"final_bill", "service_confirmation", "policy_id"})
        self.assertIn("36,000 (page 2)", questions["final_bill"])
        self.assertIn("38,000 (page 1)", questions["final_bill"])

    def test_form_policy_conflict_survives(self):
        questions = {q.field: q.reason for q in self.intake(selected="OTHER").clarifications}
        self.assertIn("OTHER", questions["policy_id"])
        self.assertIn("ABC-2026", questions["policy_id"])

    def test_separate_completed_service_and_final_bill(self):
        intake = self.intake("Procedure: inpatient\nService date: 2026-12-12\nBilled amount: INR 30000")
        self.assertEqual(intake.entities.billed_amount, 30000)
        self.assertEqual([q.field for q in intake.clarifications], ["policy_id"])
        self.assertFalse(evaluate_rules(intake).fraud_signals)

    def test_conflicting_final_charges_remain_reviewable(self):
        result = evaluate_rules(self.intake("Billed amount: INR 30000\nBilled amount: INR 29000"))
        self.assertEqual([s.code for s in result.fraud_signals], ["conflicting_billed_amount"])
