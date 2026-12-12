"""Step 5, policy retrieval (RAG): hybrid (dense + BM25) search of the selected policy version.

Lists the binding clauses found, plus similar past decisions (advisory only). Then the model
reads any retrieved specific-exclusion clause against the claim; a clause it says may apply
becomes a question for a reviewer in the coverage rules. It can never reject a claim.
"""
import json

from ...schemas import ClaimIntake, DocumentType
from ...services.rag.exclusion_screen import screen_exclusions
from ...services.rules.engine import listed_exclusion_clause_ids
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


def _claim_text(claim, intake, pages) -> str:
    """Procedure, diagnosis and the discharge summary: what the claim says was treated."""
    facts = intake.entities
    lines = [f"Procedure: {facts.procedure}" if facts.procedure else "",
             f"Diagnosis: {facts.diagnosis}" if facts.diagnosis else ""]
    summaries = {doc.document_id for doc in claim.documents or [] if doc.document_type == DocumentType.DISCHARGE_SUMMARY}
    for doc_id in summaries:
        lines += [page.text for page in pages.get(doc_id, [])]
    return "\n".join(line for line in lines if line.strip())


def _search(claim, intake, text, deps) -> list:
    """Search this policy version with the claim's own words, including the discharge summary."""
    narrative = "\n".join(part for part in (claim.narrative, text) if part)
    query = ClaimIntake(claim_id=claim.claim_id, submitted_on=claim.submitted_on,
                        narrative=narrative or None, entities=intake.entities, documents=claim.documents)
    return list(deps.retrieve(query, intake.entities.policy_id, intake.applicable_policy_version))


def _screen(intake, text, clauses, deps) -> list:
    """Ask the model about each retrieved specific-exclusion clause. Returns its verdicts."""
    listed = listed_exclusion_clause_ids(deps.knowledge_base, intake)
    exclusions = [hit for hit in clauses if hit.record_id in listed]
    if not exclusions or deps.screen_exclusions is None:
        return []
    return screen_exclusions(text, exclusions, deps.screen_exclusions)


def run(state, deps):
    claim, intake = state["claim"], state["intake"]
    policy_id, version = intake.entities.policy_id, intake.applicable_policy_version
    if not policy_id or not version:
        return {"hits": []}, result(KEY, LABEL, "not_run", "No applicable policy version to search.")
    if deps.retrieve is None:
        return {"hits": []}, result(KEY, LABEL, "not_run",
                                    "Search index not configured; binding rules are still applied in full.")
    text = _claim_text(claim, intake, state.get("pages", {}))
    hits = _search(claim, intake, text, deps)
    clauses = [hit for hit in hits if hit.binding and hit.citation]
    examples = [hit for hit in hits if not hit.binding]
    details = [f"{hit.record_id} {hit.section or ''}: {hit.excerpt}" for hit in clauses]
    details += [_past_decision(hit) for hit in examples]

    verdicts = _screen(intake, text, clauses, deps)
    details += [f"Exclusion screen: {v.clause_id} {v.verdict.replace('_', ' ')}"
                + (f' ("{v.claim_quote}")' if v.verdict != "not_applicable" else "") for v in verdicts]
    flagged = [v for v in verdicts if v.verdict != "not_applicable"]
    updates = {"hits": hits, "possible_exclusions": verdicts}

    if not clauses:
        return updates, result(KEY, LABEL, "flagged", "No clause matched this claim's description.", details)
    summary = f"Retrieved {len(clauses)} clause(s) from {policy_id} {version}"
    summary += f" and {len(examples)} similar past decision(s)." if examples else "."
    if flagged:
        summary += f" Possible exclusion: {', '.join(v.clause_id for v in flagged)}."
    return updates, result(KEY, LABEL, "flagged" if flagged else "passed", summary, details,
                           [hit.citation for hit in clauses])
