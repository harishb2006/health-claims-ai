import json
import unittest
from pathlib import Path

from backend.app.schemas import ClaimIntake, Decision
from evaluation.evaluate import EVAL_DIR, compute_metrics


class EvaluationBenchmarkTests(unittest.TestCase):
    def test_benchmark_fixtures_and_ground_truth_cover_all_outcomes(self):
        samples = json.loads((EVAL_DIR / "sample_claims.json").read_text(encoding="utf-8"))
        expected = json.loads((EVAL_DIR / "expected_results.json").read_text(encoding="utf-8"))

        self.assertEqual(len(samples["claims"]), 12)
        self.assertEqual(len(expected["cases"]), 12)
        self.assertEqual(
            [c["claim_id"] for c in samples["claims"]],
            [c["claim_id"] for c in expected["cases"]],
        )

        for item in samples["claims"]:
            ClaimIntake.model_validate(item["intake"])
            for att in item.get("attachments") or []:
                self.assertTrue((EVAL_DIR / att["path"]).is_file(), att["path"])

        decisions = [c["expected_decision"] for c in expected["cases"]]
        for outcome in Decision:
            self.assertEqual(decisions.count(outcome.value), 3, outcome.value)

        source_types = {c["policy_source_type"] for c in expected["cases"]}
        self.assertEqual(source_types, {"synthetic_policy", "public_policy"})

    def test_recorded_results_metrics_are_reproducible(self):
        report = json.loads((EVAL_DIR / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["runs"]), 12)
        self.assertEqual(compute_metrics(report["runs"]), report["metrics"])
