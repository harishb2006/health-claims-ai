"""M4: hybrid (dense + BM25) search for clauses of the selected policy version."""
from ...schemas import ClaimIntake
from .base import result

KEY = "policy_rag"
LABEL = "Policy Retrieval (RAG)"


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
    if not clauses:
        return {"hits": hits}, result(KEY, LABEL, "flagged", "No clause matched this claim's description.")
    details = [f"{hit.record_id} {hit.section or ''}: {hit.excerpt}" for hit in clauses]
    return {"hits": hits}, result(KEY, LABEL, "passed", f"Retrieved {len(clauses)} clause(s) from {policy_id} {version}.",
                                  details, [hit.citation for hit in clauses])
