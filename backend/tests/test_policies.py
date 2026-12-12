import json
import unittest
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from backend.app.schemas import Decision, PolicyClause

CORE_EXAMPLES = {"HIST-01", "HIST-02", "HIST-03", "HIST-04"}  # rule-engine fixtures; later examples are advisory narratives


ROOT = Path(__file__).resolve().parents[1] / "knowledge_base"


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class KnowledgeBaseTests(unittest.TestCase):
    def test_manifest_and_scoped_rule_links(self):
        manifest = read("manifest.json")
        seen = set()
        files = {"manifest.json", manifest["historical_context"]["file"]}
        for entry in manifest["policies"]:
            policy = read(entry["document"])
            rules = read(entry["rules"])
            identity = (entry["policy_id"], entry["policy_version"])
            self.assertNotIn(identity, seen)
            seen.add(identity)
            for record in (policy, rules):
                self.assertEqual((record["policy_id"], record["policy_version"]), identity)
            self.assertEqual(policy["source_type"], entry["source_type"])
            clauses = set()
            for clause in policy["clauses"]:
                parsed = PolicyClause(policy_id=identity[0], policy_version=identity[1],
                                      clause_id=clause["clause_id"], text=clause["text"])
                self.assertTrue(clause["section"])
                self.assertNotIn(parsed.clause_id, clauses)
                clauses.add(parsed.clause_id)
            rule_ids = [r["rule_id"] for r in rules["rules"]]
            self.assertEqual(len(rule_ids), len(set(rule_ids)))
            linked = {r["clause_id"] for r in rules["rules"]}
            linked |= {item["clause_id"] for r in rules["rules"] if r["kind"] == "listed_exclusions"
                       for item in r["parameters"]["exclusions"]}
            self.assertEqual(linked, clauses)
            files.update([entry["document"], entry["rules"]])
        self.assertEqual(files, {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.json")})

    def test_public_scope(self):
        source = read("public_policies/medicare.json")
        rules = read("structured_rules/medicare.json")
        self.assertEqual(source["source_type"], "public_policy")
        self.assertTrue(source["url"].startswith("https://www.govinfo.gov/"))
        self.assertEqual(source["clauses"][0]["section"], "42 USC 1395y(a)(6)")
        condition = rules["rules"][0]["parameters"]["requires"]
        self.assertIs(condition["hospice_care"], False)
        self.assertIs(condition["applicability_verified"], True)
        self.assertTrue(rules["unsupported"])
        self.assertEqual(rules["fallback"], Decision.NEEDS_MORE_INFORMATION)

    def test_nonbinding_examples_and_four_outcomes(self):
        manifest = read("manifest.json")
        history = read(manifest["historical_context"]["file"])
        self.assertIs(manifest["historical_context"]["binding"], False)
        self.assertIs(history["binding"], False)
        self.assertEqual(history["source_type"], "synthetic_historical_example")
        policy = read("synthetic_policies/demo-care.json")
        for key in ("policy_id", "policy_version"):
            self.assertEqual(history[key], policy[key])
        clauses = {c["clause_id"] for c in policy["clauses"]}
        examples = history["examples"]
        self.assertEqual(len({x["example_id"] for x in examples}), len(examples))
        self.assertEqual({x["expected"]["decision"] for x in examples}, set(Decision))
        for example in examples:
            expected = example["expected"]
            if example["example_id"] not in CORE_EXAMPLES:
                self.assertTrue(set(expected["clause_ids"]) <= clauses)
                continue
            self.assertTrue(set(expected["clause_ids"]) <= clauses)
            self.assertTrue(expected["rationale"])
            if expected["decision"] == Decision.NEEDS_MORE_INFORMATION:
                self.assertIsNone(expected["approved_amount"])
                self.assertIsNone(example["facts"]["prior_annual_payments"])
            elif expected["decision"] == Decision.REJECT:
                self.assertEqual(Decimal(expected["approved_amount"]), 0)
                self.assertTrue(example["facts"]["elective_cosmetic"])

    def test_synthetic_terms_and_payment_fixtures(self):
        policy = read("synthetic_policies/demo-care.json")
        terms = {r["kind"]: r["parameters"] for r in read("structured_rules/demo-care.json")["rules"]}
        for key in ("effective_from", "effective_through"):
            self.assertEqual(date.fromisoformat(policy[key]), date.fromisoformat(terms["eligibility"][key]))
        self.assertEqual(terms["exclusion"]["overrides"], "coverage")
        self.assertEqual(terms["decision"]["payment_order"],
                         ["deductible", "copay", "per_claim_cap", "remaining_annual_cap"])
        for example in read("historical_examples/demo-care.json")["examples"]:
            if example["example_id"] not in CORE_EXAMPLES or \
                    example["expected"]["decision"] not in (Decision.APPROVE, Decision.PARTIALLY_APPROVE):
                continue
            facts = example["facts"]
            service = facts["service"]
            elapsed = date.fromisoformat(facts["service_date"]) - date.fromisoformat(facts["enrolled_on"])
            self.assertGreaterEqual(elapsed.days, terms["wait"]["minimum_elapsed_days"][service])
            share = terms["member_share"]
            limits = terms["limits"]
            base = Decimal(facts["billed_amount"]) - Decimal(share["deductible"][service])
            copay = (base * Decimal(share["copay_fraction"][service])).quantize(
                Decimal(share["minor_unit"]), rounding=ROUND_HALF_UP)
            remaining = Decimal(limits["annual_per_member"]) - Decimal(facts["prior_annual_payments"])
            payable = min(base - copay, remaining, Decimal(limits["per_claim"][service]))
            self.assertEqual(payable, Decimal(example["expected"]["approved_amount"]))
