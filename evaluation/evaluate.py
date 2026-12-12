"""Run the sample claim bundles through the real API and score them against expected_results.json.

Uses the live models configured in backend/.env (no mocks). Stop the API server first: the local
Qdrant index allows one process. Run from the project root:
    backend/venv/bin/python -m evaluation.evaluate             # all cases, writes results.json
    backend/venv/bin/python -m evaluation.evaluate C01-...     # selected cases, prints only
"""

import json
import mimetypes
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.app.schemas import Decision, PolicyCitation
from backend.app.services.rules.facts import KB
from backend.app.services.rules.verifier import _load_kb_sources, _verify_citation

EVAL_DIR = Path(__file__).resolve().parent
PAUSE_SECONDS = 45  # up to ~10 model calls per claim; the Gemini free tier allows 15 a minute
MAX_RETRIES = 2  # recorded per case in results.json
OUTCOMES = [d.value for d in Decision]
PAID = {"Approve", "Partially Approve"}


def same_money(actual, expected) -> bool:
    """Compare two amounts as numbers, not text."""
    if actual is None or expected is None:
        return actual is expected
    return Decimal(actual) == Decimal(expected)


def compute_metrics(records: list[dict]) -> dict:
    """Accuracy, false approvals/rejections, amounts, citation validity and review flags."""
    kb_clauses, historical_ids = _load_kb_sources(KB)
    done = [r for r in records if r["response"]]
    matrix = {e: {p: 0 for p in OUTCOMES} for e in OUTCOMES}
    correct, false_approvals, false_rejections = 0, [], []
    amounts_ok = amounts_total = 0
    citations_ok = citations_total = clause_hits = clause_cases = 0
    review_ok = fraud_ok = 0

    for record in done:
        expected, response = record["expected"], record["response"]
        want, got = expected["expected_decision"], response["decision"]
        matrix[want][got] += 1
        correct += want == got
        if got in PAID and (want not in PAID or (got == "Approve" and want == "Partially Approve")):
            false_approvals.append(record["claim_id"])
        if got == "Reject" and want != "Reject":
            false_rejections.append(record["claim_id"])
        if expected["amount_determinable"]:
            amounts_total += 1
            amounts_ok += same_money(response["approved_amount"], expected["expected_approved_amount"])

        cited = response.get("policy_citations") or []
        for raw in cited:
            citation = PolicyCitation.model_validate(raw)
            scope = (citation.policy_id, citation.policy_version)
            citations_ok += _verify_citation(citation, scope, kb_clauses, historical_ids) is None
            citations_total += 1
        if expected["expected_any_clauses"]:
            clause_cases += 1
            clause_hits += bool({c["clause_id"] for c in cited} & set(expected["expected_any_clauses"]))

        review_ok += response["review_required"] == expected["expected_review_required"]
        codes = sorted(s["code"] for s in response.get("fraud_signals") or [])
        fraud_ok += codes == sorted(expected["expected_fraud_signal_codes"])

    def ratio(part, whole):
        return round(part / whole, 4) if whole else "N/A"

    latencies = [r["duration_seconds"] for r in records]
    return {
        "total_claims": len(records),
        "completed_runs": len(done),
        "error_runs": len(records) - len(done),
        "decision_accuracy": ratio(correct, len(records)),
        "decision_correct_count": correct,
        "confusion_matrix": matrix,
        "false_approvals": false_approvals,
        "false_rejections": false_rejections,
        "amount_accuracy_determinable": ratio(amounts_ok, amounts_total),
        "determinable_correct_count": amounts_ok,
        "determinable_total_count": amounts_total,
        "citation_validity_rate": ratio(citations_ok, citations_total),
        "valid_citations_count": citations_ok,
        "total_citations_count": citations_total,
        "expected_clause_coverage_rate": ratio(clause_hits, clause_cases),
        "review_flag_accuracy": ratio(review_ok, len(done)),
        "fraud_signal_accuracy": ratio(fraud_ok, len(done)),
        "latency_seconds": {
            "mean": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
            "max": max(latencies, default=0.0),
        },
    }


def submit(client: TestClient, folder: Path):
    """POST the bundle's form and documents exactly as the UI does."""
    claim = json.loads((folder / "form.json").read_text())
    files = [
        (
            "files",
            (doc["file_name"], (folder / doc["file_name"]).read_bytes(), mimetypes.guess_type(doc["file_name"])[0]),
        )
        for doc in claim["documents"]
    ]
    return client.post("/api/v1/claims/adjudicate", data={"claim": json.dumps(claim)}, files=files)


def run(only: list[str]) -> dict:
    """Submit every sample claim and score the answers."""
    expected = {row["claim_id"]: row for row in json.loads((EVAL_DIR / "expected_results.json").read_text())["cases"]}
    settings = Settings()
    folders = [f for f in sorted((EVAL_DIR / "claims").iterdir()) if f.is_dir() and (not only or f.name in only)]
    records = []
    with TestClient(create_app(settings)) as client:
        retrieval_active = client.app.state.pipeline_deps.retrieve is not None
        for folder in folders:
            if records:
                time.sleep(PAUSE_SECONDS)
            started = time.perf_counter()
            reply = submit(client, folder)
            retries = 0
            while reply.status_code >= 500 and retries < MAX_RETRIES:  # the model provider is often briefly busy
                retries += 1
                time.sleep(PAUSE_SECONDS)
                started = time.perf_counter()
                reply = submit(client, folder)
            seconds = round(time.perf_counter() - started, 1)
            body = reply.json() if reply.status_code == 200 else None
            records.append(
                {
                    "claim_id": folder.name,
                    "status_code": reply.status_code,
                    "duration_seconds": seconds,
                    "retries": retries,
                    "expected": expected[folder.name],
                    "error": None if body else reply.text,
                    "response": body,
                }
            )
            outcome = f"{body['decision']} {body['approved_amount']}" if body else reply.text
            print(
                f"{folder.name:36} {seconds:5}s  expected {expected[folder.name]['expected_decision']} / got {outcome}",
                flush=True,
            )
    return {
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        "configuration": {
            "chat_provider": settings.chat_provider,
            "chat_model": settings.generation_model if settings.chat_provider == "gemini" else settings.ollama_model,
            "embedding_model": settings.embedding_model,
            "retrieval_active": retrieval_active,
        },
        "metrics": compute_metrics(records),
        "runs": records,
    }


if __name__ == "__main__":
    report = run(sys.argv[1:])
    if not sys.argv[1:]:
        (EVAL_DIR / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    m = report["metrics"]
    print(
        f"decisions {m['decision_correct_count']}/{m['total_claims']}, amounts "
        f"{m['determinable_correct_count']}/{m['determinable_total_count']}, citations valid "
        f"{m['valid_citations_count']}/{m['total_citations_count']}, errors {m['error_runs']}"
    )
