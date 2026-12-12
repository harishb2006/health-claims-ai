"""M4: hybrid (dense + BM25) search of the selected policy version.

Lists the binding clauses found, plus similar past decisions. Past decisions are advisory
context only: the deterministic rules, never these examples, decide the claim.
"""
import json

from ...schemas import ClaimIntake
from .base import result

KEY = "policy_rag"
LABEL = "Policy Retrieval (RAG)"


def _past_decision(hit) -> str:
    """Summarise a historical example (indexed as its JSON text) in one line."""
    try:
        expected = json.loads(hit.excerpt)["expected"]
        text = f"{expected['decision']} — {expected['rationale']}"
    except (ValueError, KeyError, TypeError):
        text = hit.excerpt
    return f"Similar past decision (advisory, not binding): {hit.record_id} {text}"


def run(state, deps):
    claim, intake = state["claim"], state["intake"]
    policy_id, version = intake.entities.policy_id, intake.applicable_policy_version
    if not policy_id or not version:
        return {"hits": []}, result(KEY, LABEL, "not_run", "No applicable policy version to search.")
    if deps.retrieve is None:
        return {"hits": []}, result(KEY, LABEL, "not_run",
                                    "Search index not configured; binding rules are still applied in full.")
    query_claim = ClaimIntake(claim_id=claim.claim_id, submitted_on=claim.submitted_on,
                              narrative=claim.narrative, entities=intake.entities, documents=claim.documents)
    hits = list(deps.retrieve(query_claim, policy_id, version))
    clauses = [hit for hit in hits if hit.binding and hit.citation]
    examples = [hit for hit in hits if not hit.binding]
    details = [f"{hit.record_id} {hit.section or ''}: {hit.excerpt}" for hit in clauses]
    details += [_past_decision(hit) for hit in examples]
    if not clauses:
        return {"hits": hits}, result(KEY, LABEL, "flagged", "No clause matched this claim's description.", details)
    summary = f"Retrieved {len(clauses)} clause(s) from {policy_id} {version}"
    summary += f" and {len(examples)} similar past decision(s)." if examples else "."
    return {"hits": hits}, result(KEY, LABEL, "passed", summary, details, [hit.citation for hit in clauses])
