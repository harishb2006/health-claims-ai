"""Run the 12-claim synthetic benchmark against the live FastAPI/LangGraph pipeline."""
import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.schemas import AdjudicationResponse, Decision, PolicyCitation
from backend.app.services.claim_validator import KB
from backend.app.services.verifier import _load_kb_sources, _verify_citation

EVAL_DIR = Path(__file__).resolve().parent
CLASSES = [d.value for d in Decision]


def _money_equal(actual: str | None, expected: str | None) -> bool:
    if actual is None and expected is None:
        return True
    if actual is None or expected is None:
        return False
    return Decimal(actual) == Decimal(expected)


def _is_false_approval(expected: str, predicted: str) -> bool:
    if predicted in {"Approve", "Partially Approve"} and expected in {"Reject", "Needs More Information"}:
        return True
    if predicted == "Approve" and expected == "Partially Approve":
        return True
    return False


def _is_false_rejection(expected: str, predicted: str) -> bool:
    return predicted == "Reject" and expected in {"Approve", "Partially Approve", "Needs More Information"}


def _verify_returned_citations(
    citations: list[dict],
    policy_id: str | None,
    kb_clauses: dict,
    historical_ids: set,
) -> tuple[int, int]:
    if not citations:
        return 0, 0
    valid = 0
    for raw in citations:
        cit = PolicyCitation.model_validate(raw)
        scope = (cit.policy_id, cit.policy_version) if (not policy_id or cit.policy_id == policy_id) else (policy_id, cit.policy_version)
        if _verify_citation(cit, scope, kb_clauses, historical_ids) is None:
            valid += 1
    return valid, len(citations)


def compute_metrics(records: list[dict], kb_path: Path = KB) -> dict:
    kb_clauses, historical_ids = _load_kb_sources(kb_path)
    total = len(records)
    completed = [r for r in records if r["status_code"] == 200 and r["response"] is not None]
    errors = [r for r in records if r not in completed]

    matrix = {exp: {pred: 0 for pred in CLASSES} for exp in CLASSES}
    false_approvals: list[str] = []
    false_rejections: list[str] = []
    decision_correct = 0

    determinable_total = 0
    determinable_correct = 0
    unresolved_null_total = 0
    unresolved_null_correct = 0

    total_citations = 0
    valid_citations = 0
    clause_hit_cases = 0
    clause_match_cases = 0

    review_correct = 0
    fraud_correct = 0
    recall_scores: list[float] = []
    latencies = [r["duration_seconds"] for r in records]

    for rec in records:
        exp_dec = rec["expected"]["expected_decision"]
        resp = rec["response"]
        if resp is None:
            continue
        pred_dec = resp["decision"]
        matrix[exp_dec][pred_dec] += 1
        if pred_dec == exp_dec:
            decision_correct += 1
        if _is_false_approval(exp_dec, pred_dec):
            false_approvals.append(rec["claim_id"])
        if _is_false_rejection(exp_dec, pred_dec):
            false_rejections.append(rec["claim_id"])

        if rec["expected"]["amount_determinable"]:
            determinable_total += 1
            if _money_equal(resp["approved_amount"], rec["expected"]["expected_approved_amount"]):
                determinable_correct += 1
        else:
            unresolved_null_total += 1
            if resp["approved_amount"] is None:
                unresolved_null_correct += 1

        c_valid, c_total = _verify_returned_citations(
            resp.get("policy_citations") or [],
            rec.get("submitted_policy_id"),
            kb_clauses,
            historical_ids,
        )
        valid_citations += c_valid
        total_citations += c_total

        expected_clauses = rec["expected"].get("expected_any_clauses") or []
        cited_ids = {c["clause_id"] for c in (resp.get("policy_citations") or [])}
        if expected_clauses:
            clause_hit_cases += 1
            if any(cid in cited_ids for cid in expected_clauses):
                clause_match_cases += 1

        if resp["review_required"] == rec["expected"]["expected_review_required"]:
            review_correct += 1
        actual_fraud = sorted(s["code"] for s in (resp.get("fraud_signals") or []))
        expected_fraud = sorted(rec["expected"]["expected_fraud_signal_codes"])
        if actual_fraud == expected_fraud:
            fraud_correct += 1

        relevant = rec["expected"].get("retrieval_relevant_clauses")
        ev = resp.get("evidence") or []
        if relevant and ev:
            retrieved_ids = {
                item["citation"]["clause_id"]
                for item in ev
                if item.get("citation") and item["citation"].get("clause_id")
            }
            recall_scores.append(len(set(relevant) & retrieved_ids) / len(set(relevant)))

    per_class = {}
    for cls in CLASSES:
        tp = matrix[cls][cls]
        fp = sum(matrix[other][cls] for other in CLASSES if other != cls)
        fn = sum(matrix[cls][other] for other in CLASSES if other != cls)
        precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else "N/A"
        recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else "N/A"
        per_class[cls] = {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall}

    return {
        "total_claims": total,
        "completed_runs": len(completed),
        "error_runs": len(errors),
        "decision_accuracy": round(decision_correct / total, 4) if total else "N/A",
        "decision_correct_count": decision_correct,
        "confusion_matrix": matrix,
        "per_class_metrics": per_class,
        "false_approval_definition": (
            "Predicting Approve/Partially Approve for expected Reject or Needs More Information, "
            "or predicting full Approve when expected Partially Approve."
        ),
        "false_approvals": false_approvals,
        "false_rejection_definition": (
            "Predicting Reject when ground truth is Approve, Partially Approve, or Needs More Information."
        ),
        "false_rejections": false_rejections,
        "amount_accuracy_determinable": (
            round(determinable_correct / determinable_total, 4) if determinable_total else "N/A"
        ),
        "determinable_correct_count": determinable_correct,
        "determinable_total_count": determinable_total,
        "unresolved_null_amount_accuracy": (
            round(unresolved_null_correct / unresolved_null_total, 4) if unresolved_null_total else "N/A"
        ),
        "citation_validity_rate": round(valid_citations / total_citations, 4) if total_citations else "N/A",
        "valid_citations_count": valid_citations,
        "total_citations_count": total_citations,
        "expected_clause_coverage_rate": (
            round(clause_match_cases / clause_hit_cases, 4) if clause_hit_cases else "N/A"
        ),
        "review_flag_accuracy": round(review_correct / len(completed), 4) if completed else "N/A",
        "fraud_signal_accuracy": round(fraud_correct / len(completed), 4) if completed else "N/A",
        "retrieval_recall_at_5": round(sum(recall_scores) / len(recall_scores), 4) if recall_scores else "N/A",
        "latency_seconds": {
            "total": round(sum(latencies), 3),
            "mean": round(statistics.mean(latencies), 3) if latencies else 0.0,
            "min": round(min(latencies), 3) if latencies else 0.0,
            "max": round(max(latencies), 3) if latencies else 0.0,
        },
    }


def run_evaluation(
    sample_path: Path = EVAL_DIR / "sample_claims.json",
    expected_path: Path = EVAL_DIR / "expected_results.json",
    output_path: Path = EVAL_DIR / "results.json",
) -> dict:
    samples_doc = json.loads(sample_path.read_text(encoding="utf-8"))
    expected_doc = json.loads(expected_path.read_text(encoding="utf-8"))
    expected_by_id = {row["claim_id"]: row for row in expected_doc["cases"]}

    settings = Settings()
    app = create_app(settings)
    records: list[dict] = []

    with TestClient(app) as client:
        retrieval_active = bool(getattr(app.state, "qdrant_client", None))
        for item in samples_doc["claims"]:
            claim_id = item["claim_id"]
            intake = item["intake"]
            attachments = item.get("attachments") or []
            started = time.perf_counter()

            if attachments:
                files = []
                for att in attachments:
                    att_path = EVAL_DIR / att["path"]
                    files.append(("files", (att_path.name, att_path.read_bytes(), att["mime_type"])))
                http_resp = client.post(
                    "/api/v1/claims/adjudicate",
                    data={"claim": json.dumps(intake)},
                    files=files,
                )
            else:
                http_resp = client.post("/api/v1/claims/adjudicate", json=intake)

            duration = round(time.perf_counter() - started, 3)
            parsed = None
            error_detail = None
            if http_resp.status_code == 200:
                parsed = AdjudicationResponse.model_validate(http_resp.json()).model_dump(mode="json")
            else:
                error_detail = http_resp.text

            records.append(
                {
                    "claim_id": claim_id,
                    "scenario": item["scenario"],
                    "policy_source_type": item["policy_source_type"],
                    "submitted_policy_id": (intake.get("entities") or {}).get("policy_id"),
                    "status_code": http_resp.status_code,
                    "duration_seconds": duration,
                    "error": error_detail,
                    "expected": expected_by_id[claim_id],
                    "response": parsed,
                }
            )

    metrics = compute_metrics(records)
    report = {
        "benchmark_version": samples_doc["benchmark_version"],
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "configuration": {
            "chat_provider": settings.chat_provider,
            "chat_model": settings.ollama_model if settings.chat_provider == "ollama" else settings.generation_model,
            "embedding_model": settings.embedding_model,
            "retrieval_active": retrieval_active,
            "retrieval_note": (
                "Qdrant dense + BM25 hybrid retrieval active."
                if retrieval_active
                else "Dense Qdrant retrieval not configured (no Gemini embedding key / local .qdrant index); mandatory deterministic rules and KB verification executed directly."
            ),
        },
        "metrics": metrics,
        "runs": records,
    }
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=EVAL_DIR / "sample_claims.json")
    parser.add_argument("--expected", type=Path, default=EVAL_DIR / "expected_results.json")
    parser.add_argument("--output", type=Path, default=EVAL_DIR / "results.json")
    args = parser.parse_args()
    report = run_evaluation(args.samples, args.expected, args.output)
    m = report["metrics"]
    print(
        f"Evaluated {m['completed_runs']}/{m['total_claims']} claims | "
        f"Decision accuracy: {m['decision_accuracy']} ({m['decision_correct_count']}/{m['total_claims']}) | "
        f"Amount accuracy: {m['amount_accuracy_determinable']} | "
        f"Citation validity: {m['citation_validity_rate']} | "
        f"Total time: {m['latency_seconds']['total']}s"
    )


if __name__ == "__main__":
    main()
