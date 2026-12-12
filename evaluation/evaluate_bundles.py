"""Run the 10 document bundles through the live API and score them against expected_bundles.json.

Uses the real models configured in backend/.env. Run from the project root:
    backend/venv/bin/python -m evaluation.evaluate_bundles [case-name ...]
"""
import json
import mimetypes
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app

from .evaluate import compute_metrics

EVAL_DIR = Path(__file__).resolve().parent
PAUSE_SECONDS = 20  # the Gemini free tier allows 15 requests a minute


def run(only: list[str]) -> dict:
    expected = {row["claim_id"]: row for row in
                json.loads((EVAL_DIR / "expected_bundles.json").read_text())["cases"]}
    settings = Settings()
    records = []
    with TestClient(create_app(settings)) as client:
        retrieval_active = client.app.state.pipeline_deps.retrieve is not None
        for folder in sorted((EVAL_DIR / "claims").iterdir()):
            if only and folder.name not in only:
                continue
            claim = json.loads((folder / "form.json").read_text())
            files = [("files", (doc["file_name"], (folder / doc["file_name"]).read_bytes(),
                                mimetypes.guess_type(doc["file_name"])[0])) for doc in claim["documents"]]
            if records:
                time.sleep(PAUSE_SECONDS)
            started = time.perf_counter()
            reply = client.post("/api/v1/claims/adjudicate", data={"claim": json.dumps(claim)}, files=files)
            seconds = round(time.perf_counter() - started, 1)
            body = reply.json() if reply.status_code == 200 else None
            records.append({"claim_id": folder.name, "status_code": reply.status_code, "duration_seconds": seconds,
                            "submitted_policy_id": claim["entities"]["policy_id"], "expected": expected[folder.name],
                            "error": None if body else reply.text, "response": body})
            print(f"{folder.name:32} {reply.status_code} {seconds:6}s  "
                  f"expected {expected[folder.name]['expected_decision']} / got "
                  f"{body['decision'] + ' ' + str(body['approved_amount']) if body else reply.text}", flush=True)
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
        (EVAL_DIR / "results_bundles.json").write_text(json.dumps(report, indent=2) + "\n")
    m = report["metrics"]
    print(f"decision {m['decision_correct_count']}/{m['total_claims']}, amounts "
          f"{m['determinable_correct_count']}/{m['determinable_total_count']}, citations valid "
          f"{m['valid_citations_count']}/{m['total_citations_count']}, errors {m['error_runs']}")
