"""Final verification: citations, amounts, consistency and confidence."""

import os
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from qdrant_client import QdrantClient

from backend.app.schemas import (
    AdjudicationResponse,
    ClaimIntake,
    Decision,
    PolicyCitation,
)
from backend.app.schemas.evidence import RankedEvidence
from backend.app.services.documents.reader import PageText
from backend.app.services.llm.explainer import adjudicate
from backend.app.services.llm.extractor import extract_claim
from backend.app.services.rag.indexer import index_policies
from backend.app.services.rag.retriever import retrieve
from backend.app.services.rules.engine import PolicyDataError, evaluate_rules
from backend.app.services.rules.facts import KB
from backend.app.services.rules.verifier import VerificationError, verify_adjudication
from backend.tests.test_adjudicator import cases, retrieved_clause, selection
from backend.tests.test_retrieval import embed


def make_verified_bundle(case_index=0, *, with_hits=True):
    intake, rules, expected = list(cases())[case_index]
    rule_ids = ["DC-R2", "DC-R5", "DC-R3", "DC-R6"]
    hits = [retrieved_clause(rules)] if with_hits else []
    model = Mock(return_value=selection(rules, rule_ids[case_index]))
    draft = adjudicate(intake, rules, hits, invoke=model)
    return intake, rules, draft, hits, expected


class VerifierTests(unittest.TestCase):
    def test_four_outcomes_verify_end_to_end_with_retrieval(self):
        client = QdrantClient(":memory:")
        self.addCleanup(client.close)
        index_policies(client, "kb", KB, embed, 7)

        rule_ids = ["DC-R2", "DC-R5", "DC-R3", "DC-R6"]
        for (intake, rules, expected), rule_id in zip(cases(), rule_ids, strict=True):
            with self.subTest(decision=expected["decision"]):
                claim = ClaimIntake(claim_id=intake.claim_id, entities=intake.entities)
                hits = retrieve(
                    client,
                    "kb",
                    embed,
                    claim,
                    intake.entities.policy_id,
                    intake.applicable_policy_version,
                )
                draft = adjudicate(intake, rules, hits, invoke=Mock(return_value=selection(rules, rule_id)))
                result = verify_adjudication(intake, rules, draft, hits)

                self.assertTrue(result.verified, result.issues)
                self.assertFalse(result.downgraded)
                self.assertEqual(result.issues, [])
                resp = result.response
                self.assertEqual(resp.decision.value, expected["decision"])
                self.assertEqual(resp.approved_amount, rules.approved_amount)
                self.assertTrue(resp.policy_citations)
                self.assertGreaterEqual(resp.confidence_score, 0.0)
                self.assertLessEqual(resp.confidence_score, 1.0)
                self.assertIn("not a calibrated probability", resp.confidence_basis.lower())
                self.assertEqual(resp.review_required, expected["decision"] == "Needs More Information")
                round_trip = AdjudicationResponse.model_validate_json(resp.model_dump_json())
                self.assertEqual(round_trip.decision, resp.decision)

    def test_rule_fallback_verifies_with_lower_confidence(self):
        intake, rules, _, hits, _ = make_verified_bundle(0, with_hits=True)
        model_draft = adjudicate(intake, rules, hits, invoke=Mock(return_value=selection(rules, "DC-R2")))
        fallback_draft = adjudicate(intake, rules, hits, invoke=Mock(return_value="{bad json"))
        self.assertEqual(fallback_draft.explanation_source, "rule_fallback")

        verified_model = verify_adjudication(intake, rules, model_draft, hits)
        verified_fallback = verify_adjudication(intake, rules, fallback_draft, hits)
        self.assertTrue(verified_fallback.verified)
        self.assertFalse(verified_fallback.downgraded)
        self.assertLess(verified_fallback.confidence.score, verified_model.confidence.score)
        self.assertIn("rule_fallback", verified_fallback.response.confidence_basis)

    def test_out_of_term_explicit_version_reject_verifies_cleanly(self):
        intake = extract_claim(
            ClaimIntake(
                claim_id="out-of-term",
                entities=dict(
                    policy_id="DEMO-CARE",
                    policy_version="2026.1",
                    active_member=True,
                    enrolled_on="2026-01-01",
                    service_start="2025-12-31",
                    procedure="emergency",
                    elective_cosmetic=False,
                    billed_amount="10000.00",
                    currency="INR",
                    prior_annual_payments="0.00",
                ),
            )
        )
        rules = evaluate_rules(intake)
        draft = adjudicate(intake, rules, invoke=Mock(return_value=selection(rules, "DC-R1")))
        result = verify_adjudication(intake, rules, draft)
        self.assertTrue(result.verified, result.issues)
        self.assertEqual(result.response.decision, Decision.REJECT)
        self.assertEqual(result.response.approved_amount, Decimal("0.00"))
        self.assertEqual([c.clause_id for c in result.response.policy_citations], ["DC-1"])

    def test_unresolved_policy_never_manufactures_citations_and_explains(self):
        for entities in (None, dict(policy_id="UNKNOWN-PLAN", procedure="personal comfort item")):
            with self.subTest(entities=entities):
                intake = extract_claim(ClaimIntake(claim_id="unresolved", entities=entities))
                rules = evaluate_rules(intake)
                draft = adjudicate(
                    intake,
                    rules,
                    invoke=Mock(
                        return_value=dict(
                            suggested_decision="Needs More Information",
                            rationale_rule_ids=[],
                            cited_clause_ids=[],
                            unresolved_fields=[m.field for m in rules.missing_information],
                        )
                    ),
                )
                result = verify_adjudication(intake, rules, draft)
                self.assertTrue(result.verified, result.issues)
                self.assertFalse(result.downgraded)
                self.assertEqual(result.response.decision, Decision.NEEDS_MORE_INFORMATION)
                self.assertIsNone(result.response.approved_amount)
                self.assertEqual(result.response.policy_citations, [])
                self.assertTrue(result.response.review_required)
                self.assertIn("unavailable", result.response.reasoning.lower())
                self.assertLess(result.confidence.score, 0.4)

    def test_adversarial_citations_are_caught_and_downgraded(self):
        intake, rules, draft, hits, _ = make_verified_bundle(1, with_hits=False)
        bad_citations = [
            PolicyCitation(policy_id="DEMO-CARE", policy_version="2026.1", clause_id="DC-999", excerpt="Made up."),
            PolicyCitation(
                policy_id="OTHER-PLAN",
                policy_version="2026.1",
                clause_id="OP-1",
                excerpt="A clause from a different policy.",
            ),
            PolicyCitation(
                policy_id="DEMO-CARE",
                policy_version="2025.0",
                clause_id="DC-5",
                excerpt=draft.policy_citations[0].excerpt,
            ),
            PolicyCitation(
                policy_id="DEMO-CARE",
                policy_version="2026.1",
                clause_id="DC-5",
                excerpt="Altered excerpt wording.",
            ),
            PolicyCitation(
                policy_id="DEMO-CARE",
                policy_version="2026.1",
                clause_id="DC-5",
                excerpt=draft.policy_citations[0].excerpt,
                page=99,
            ),
            PolicyCitation(
                policy_id="DEMO-CARE",
                policy_version="2026.1",
                clause_id="HIST-01",
                excerpt="Historical example masquerading as policy.",
            ),
        ]
        for bad in bad_citations:
            with self.subTest(bad_clause=bad.clause_id, version=bad.policy_version):
                tampered = draft.model_copy(update={"policy_citations": [bad]})
                result = verify_adjudication(intake, rules, tampered, hits)
                self.assertFalse(result.verified)
                self.assertTrue(result.downgraded)
                self.assertEqual(result.response.decision, Decision.NEEDS_MORE_INFORMATION)
                self.assertIsNone(result.response.approved_amount)
                self.assertIsNone(result.response.financial_breakdown)
                self.assertEqual(result.response.policy_citations, [])
                self.assertTrue(result.response.review_required)

        bad_hit = RankedEvidence(
            evidence_id="bad-hit",
            record_id="DC-999",
            policy_id="DEMO-CARE",
            policy_version="2026.1",
            source_type="synthetic_policy",
            binding=True,
            excerpt="Fabricated clause",
            source_document_id="synthetic_policies/demo-care.json",
            citation=bad_citations[0],
        )
        hit_result = verify_adjudication(intake, rules, draft, [bad_hit])
        self.assertFalse(hit_result.verified)
        self.assertTrue(hit_result.downgraded)
        self.assertEqual(hit_result.response.decision, Decision.NEEDS_MORE_INFORMATION)

    def test_adversarial_rationale_and_citation_support_are_caught(self):
        approve_intake, approve_rules, approve_draft, _, _ = make_verified_bundle(0, with_hits=False)
        reject_intake, reject_rules, reject_draft, _, _ = make_verified_bundle(2, with_hits=False)
        dc2_citation = next(r for r in reject_rules.rule_results if r.rule_id == "DC-R2").policy_citations[0]

        adversarial_cases = [
            (approve_intake, approve_rules, approve_draft.model_copy(update={"policy_citations": []})),
            (
                approve_intake,
                approve_rules,
                approve_draft.model_copy(update={"rationale_rule_ids": ["UNKNOWN-RULE"]}),
            ),
            (
                approve_intake,
                approve_rules,
                approve_draft.model_copy(
                    update={
                        "policy_citations": approve_draft.policy_citations + [dc2_citation],
                        "rationale_rule_ids": ["DC-R5"],
                    }
                ),
            ),
            (
                approve_intake,
                approve_rules,
                approve_draft.model_copy(update={"reasoning": "Approved as an exception for a VIP member."}),
            ),
            (
                reject_intake,
                reject_rules,
                reject_draft.model_copy(
                    update={
                        "rationale_rule_ids": ["DC-R2"],
                        "policy_citations": [dc2_citation],
                        "reasoning": reject_rules.reasoning + " Service category is covered.",
                    }
                ),
            ),
        ]
        for idx, (intake, rules, bad_draft) in enumerate(adversarial_cases):
            with self.subTest(case=idx):
                result = verify_adjudication(intake, rules, bad_draft)
                self.assertFalse(result.verified)
                self.assertTrue(result.downgraded)
                self.assertEqual(result.response.decision, Decision.NEEDS_MORE_INFORMATION)
                self.assertIsNone(result.response.approved_amount)

    def test_adversarial_amounts_and_contradictory_decisions_are_caught(self):
        intake, rules, draft, _, _ = make_verified_bundle(1, with_hits=False)
        bad_breakdown = rules.financial_breakdown.model_copy(update={"deductible_amount": Decimal("0.00")})
        mutations = [
            {"approved_amount": Decimal("9999.00")},
            {"approved_amount": Decimal("10000.00")},
            {"claimed_amount": Decimal("12000.00")},
            {"currency": "USD"},
            {"financial_breakdown": bad_breakdown},
            {"decision": Decision.APPROVE},
            {"decision": Decision.REJECT},
            {"decision": Decision.APPROVE, "approved_amount": Decimal("10000.00")},
            {"decision": Decision.REJECT, "approved_amount": Decimal("0.00")},
        ]
        for update in mutations:
            with self.subTest(update=update):
                bad_draft = draft.model_copy(update=update)
                result = verify_adjudication(intake, rules, bad_draft)
                self.assertFalse(result.verified)
                self.assertTrue(result.downgraded)
                self.assertEqual(result.response.decision, Decision.NEEDS_MORE_INFORMATION)
                self.assertIsNone(result.response.approved_amount)
                self.assertIsNone(result.response.financial_breakdown)

    def test_incomplete_evidence_cannot_be_approved(self):
        intake, rules, draft, _, _ = make_verified_bundle(0, with_hits=False)
        incomplete_intake = intake.model_copy(update={"applicable_policy_version": None})
        result = verify_adjudication(incomplete_intake, rules, draft)
        self.assertFalse(result.verified)
        self.assertTrue(result.downgraded)
        self.assertEqual(result.response.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertIsNone(result.response.approved_amount)

        unknown_rule = rules.rule_results[0].model_copy(update={"result": "unknown"})
        incomplete_rules = rules.model_copy(update={"rule_results": [unknown_rule, *rules.rule_results[1:]]})
        result2 = verify_adjudication(intake, incomplete_rules, draft)
        self.assertFalse(result2.verified)
        self.assertTrue(result2.downgraded)
        self.assertEqual(result2.response.decision, Decision.NEEDS_MORE_INFORMATION)

    def test_review_flags_and_fraud_signals_preserved(self):
        base = list(cases())[0][0]
        claim = ClaimIntake(
            claim_id="conflict-review",
            entities=base.entities,
            documents=[dict(document_id="invoice")],
        )
        pages = {"invoice": [PageText(1, "Invoice total 2000", "native", False)]}
        intake = extract_claim(
            claim,
            pages,
            extract=lambda _: {
                "facts": [dict(field="billed_amount", value="2000", excerpt="Invoice total 2000", uncertain=False)]
            },
        )
        rules = evaluate_rules(intake)
        draft = adjudicate(intake, rules, invoke=Mock(return_value=selection(rules, "DC-R5")))
        clean_result = verify_adjudication(intake, rules, draft)
        self.assertTrue(clean_result.verified)
        self.assertTrue(clean_result.response.review_required)
        self.assertEqual([s.code for s in clean_result.response.fraud_signals], ["conflicting_billed_amount"])

        # Adversarial draft attempts to clear review flag and drop fraud signal.
        tampered = draft.model_copy(update={"review_required": False, "fraud_signals": []})
        caught = verify_adjudication(intake, rules, tampered)
        self.assertFalse(caught.verified)
        self.assertTrue(caught.downgraded)
        self.assertTrue(caught.response.review_required)
        self.assertEqual([s.code for s in caught.response.fraud_signals], ["conflicting_billed_amount"])

    def test_technical_errors_raise_instead_of_disguising_as_missing_info(self):
        intake, rules, draft, _, _ = make_verified_bundle(0, with_hits=False)
        with self.assertRaises(VerificationError):
            verify_adjudication(intake, rules.model_copy(update={"claim_id": "other"}), draft)
        with self.assertRaises(VerificationError):
            verify_adjudication(intake, rules, draft.model_copy(update={"claim_id": "other"}))
        with self.assertRaises(VerificationError):
            verify_adjudication(intake, rules.model_copy(update={"currency": "USD"}), draft)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "kb"
            shutil.copytree(KB, root)
            (root / "manifest.json").write_text("{corrupt json", encoding="utf-8")
            with self.assertRaises(PolicyDataError):
                verify_adjudication(intake, rules, draft, knowledge_base=root)

    def test_confidence_heuristic_decreases_with_uncertainty(self):
        intake_ok, rules_ok, draft_ok, hits_ok, _ = make_verified_bundle(0, with_hits=True)
        res_with_hits = verify_adjudication(intake_ok, rules_ok, draft_ok, hits_ok)
        res_no_hits = verify_adjudication(intake_ok, rules_ok, draft_ok, ())
        res_fallback = verify_adjudication(
            intake_ok,
            rules_ok,
            adjudicate(intake_ok, rules_ok, hits_ok, invoke=Mock(return_value="{bad")),
            hits_ok,
        )

        # Uncertain scanned observation lowers source certainty and total confidence.
        uncertain_evidence = list(intake_ok.evidence) + [
            intake_ok.evidence[0].model_copy(update={"source": "document", "uncertain": True})
        ]
        uncertain_intake = intake_ok.model_copy(update={"evidence": uncertain_evidence})
        res_uncertain = verify_adjudication(uncertain_intake, rules_ok, draft_ok, hits_ok)

        # Needs More Information (1 missing field) < complete claim.
        intake_nmi1, rules_nmi1, draft_nmi1, hits_nmi1, _ = make_verified_bundle(3, with_hits=True)
        res_nmi1 = verify_adjudication(intake_nmi1, rules_nmi1, draft_nmi1, hits_nmi1)

        # Needs More Information (2 missing fields) < (1 missing field).
        nmi2_entities = intake_nmi1.entities.model_copy(update={"elective_cosmetic": None})
        intake_nmi2 = extract_claim(ClaimIntake(claim_id="nmi2", entities=nmi2_entities))
        rules_nmi2 = evaluate_rules(intake_nmi2)
        draft_nmi2 = adjudicate(
            intake_nmi2, rules_nmi2, hits_nmi1, invoke=Mock(return_value=selection(rules_nmi2, "DC-R6"))
        )
        res_nmi2 = verify_adjudication(intake_nmi2, rules_nmi2, draft_nmi2, hits_nmi1)

        # Conflicting billed amount decreases consistency and score.
        conflict_intake = extract_claim(
            ClaimIntake(claim_id="conflict-score", entities=intake_nmi1.entities, documents=[dict(document_id="inv")]),
            {"inv": [PageText(1, "Total 9999", "native", False)]},
            extract=lambda _: {
                "facts": [dict(field="billed_amount", value="9999", excerpt="Total 9999", uncertain=False)]
            },
        )
        conflict_rules = evaluate_rules(conflict_intake)
        conflict_draft = adjudicate(
            conflict_intake, conflict_rules, hits_nmi1, invoke=Mock(return_value=selection(conflict_rules, "DC-R6"))
        )
        res_conflict = verify_adjudication(conflict_intake, conflict_rules, conflict_draft, hits_nmi1)

        # Downgraded adversarial draft gets lowest confidence.
        res_downgraded = verify_adjudication(
            intake_ok,
            rules_ok,
            draft_ok.model_copy(update={"approved_amount": Decimal("99999.00")}),
            hits_ok,
        )

        scores = [
            res_with_hits.confidence.score,
            res_no_hits.confidence.score,
            res_fallback.confidence.score,
            res_uncertain.confidence.score,
            res_nmi1.confidence.score,
            res_nmi2.confidence.score,
            res_conflict.confidence.score,
            res_downgraded.confidence.score,
        ]
        for s in scores:
            self.assertGreaterEqual(s, 0.0)
            self.assertLessEqual(s, 1.0)
            self.assertEqual(s, round(s, 2))

        self.assertGreater(res_with_hits.confidence.score, res_no_hits.confidence.score)
        self.assertGreater(res_with_hits.confidence.score, res_fallback.confidence.score)
        self.assertGreater(res_with_hits.confidence.score, res_uncertain.confidence.score)
        self.assertGreater(res_with_hits.confidence.score, res_nmi1.confidence.score)
        self.assertGreater(res_nmi1.confidence.score, res_nmi2.confidence.score)
        self.assertGreater(res_nmi1.confidence.score, res_conflict.confidence.score)
        self.assertGreater(res_nmi1.confidence.score, res_downgraded.confidence.score)


@unittest.skipUnless(
    os.getenv("CLAIMS_LIVE_VERIFICATION") == "1" or os.getenv("CLAIMS_LIVE_ADJUDICATION") == "1",
    "opt-in live end-to-end verification smoke test",
)
class LiveVerificationTest(unittest.TestCase):
    def test_four_synthetic_decisions_verified(self):
        client = QdrantClient(":memory:")
        self.addCleanup(client.close)
        index_policies(client, "kb", KB, embed, 7)
        for intake, rules, expected in cases():
            with self.subTest(decision=expected["decision"]):
                claim = ClaimIntake(claim_id=intake.claim_id, entities=intake.entities)
                hits = retrieve(
                    client,
                    "kb",
                    embed,
                    claim,
                    intake.entities.policy_id,
                    intake.applicable_policy_version,
                )
                draft = adjudicate(intake, rules, hits)
                result = verify_adjudication(intake, rules, draft, hits)
                self.assertTrue(result.verified, result.issues)
                self.assertFalse(result.downgraded)
                self.assertEqual(result.response.decision.value, expected["decision"])
                self.assertEqual(result.response.approved_amount, rules.approved_amount)
