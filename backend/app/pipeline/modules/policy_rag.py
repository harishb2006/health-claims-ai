"""Step 4, the Policy Agent (RAG): find the policy wording that matters for this claim.

A first hybrid (dense + BM25) search always runs. Then the agent may search again in its own words and
judges any specific-exclusion clause it saw. A clause that may apply becomes a question for a reviewer in
the coverage rules; it can never reject a claim. Without the agent, one model call does the judging.
"""

import json

from ...schemas import ClaimIntake, DocumentType, ExtractedClaimEntities, FraudSignal
from ...services.rag.exclusion_screen import screen_exclusions
from ...services.rag.policy_agent import run_policy_agent
from ...services.rag.retriever import build_query
from ...services.rules.engine import listed_exclusion_clause_ids
from .base import result

KEY = "policy_rag"
LABEL = "Policy Agent (RAG)"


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
    lines = [
        f"Procedure: {facts.procedure}" if facts.procedure else "",
        f"Diagnosis: {facts.diagnosis}" if facts.diagnosis else "",
    ]
    summaries = {
        doc.document_id for doc in claim.documents or [] if doc.document_type == DocumentType.DISCHARGE_SUMMARY
    }
    for doc_id in summaries:
        lines += [page.text for page in pages.get(doc_id, [])]
    return "\n".join(line for line in lines if line.strip())


def _first_query(claim, intake, text) -> ClaimIntake:
    """The baseline search uses the whole claim, so citations exist even if the agent fails."""
    narrative = "\n".join(part for part in (claim.narrative, text) if part)
    return ClaimIntake(
        claim_id=claim.claim_id,
        submitted_on=claim.submitted_on,
        narrative=narrative or None,
        entities=intake.entities,
        documents=claim.documents,
    )


def _retrieve(deps, intake, query: ClaimIntake) -> list:
    return list(deps.retrieve(query, intake.entities.policy_id, intake.applicable_policy_version))


def _search_in_own_words(deps, intake):
    """The agent's search_policy tool: the same hybrid search, with the agent's wording."""

    def search(words: str) -> list:
        entities = ExtractedClaimEntities(policy_id=intake.entities.policy_id)
        return _retrieve(deps, intake, ClaimIntake(claim_id=intake.claim_id, narrative=words[:500], entities=entities))

    return search


def _search_lines(query: str, clauses: list) -> list[str]:
    """What a reader needs to see the search working: the query, each clause and its scores."""

    def score(value):
        return "-" if value is None else f"{value:.2f}"

    lines = [f'Searched: "{" ".join(query.split())[:160]}"']
    lines += [
        f"{hit.record_id} {hit.section or ''} (meaning {score(hit.dense_score)}, keyword "
        f"{score(hit.bm25_score)}, combined {hit.relevance_score:.3f}): {hit.excerpt}"
        for hit in clauses
    ]
    return lines


def _judge_exclusions(deps, intake, text, clauses) -> tuple[list, list, list[str]]:
    """Return (verdicts, the agent's searches, its explanation, notes). Notes explain a failed check."""
    exclusion_ids = listed_exclusion_clause_ids(deps.knowledge_base, intake)
    if not exclusion_ids or not text:
        return [], [], None, []
    notes = []
    if deps.policy_agent is not None:
        try:
            verdicts, searches, explanation = run_policy_agent(
                text, clauses, exclusion_ids, invoke=deps.policy_agent, search=_search_in_own_words(deps, intake)
            )
            return verdicts, searches, explanation, notes
        except Exception:
            notes.append("The agent could not finish; one direct model call was used instead.")
    exclusions = [hit for hit in clauses if hit.record_id in exclusion_ids]
    if deps.screen_exclusions is None:
        return [], [], None, notes
    try:
        return screen_exclusions(text, exclusions, deps.screen_exclusions), [], None, notes
    except Exception:
        return (
            [],
            [],
            None,
            [*notes, "UNAVAILABLE: the exclusion check could not run; a person should check exclusions."],
        )


def _skipped(reason: str):
    return {"hits": []}, result(KEY, LABEL, "not_run", reason)


def run(state, deps):
    """Search the policy, let the agent judge exclusions and report what it found."""
    claim, intake = state["claim"], state["intake"]
    policy_id, version = intake.entities.policy_id, intake.applicable_policy_version
    if not policy_id or not version:
        return _skipped("No applicable policy version to search.")
    if deps.retrieve is None:
        return _skipped("Search index not configured; binding rules are still applied in full.")

    text = _claim_text(claim, intake, state.get("pages", {}))
    first_query = _first_query(claim, intake, text)
    first_hits = _retrieve(deps, intake, first_query)
    clauses = [hit for hit in first_hits if hit.binding and hit.citation]
    examples = [hit for hit in first_hits if not hit.binding]
    verdicts, searches, explanation, notes = _judge_exclusions(deps, intake, text, clauses)

    details = _search_lines(build_query(first_query), clauses)
    hits = {hit.record_id: hit for hit in first_hits}
    for query, found in searches:
        details += _search_lines(query, found)
        hits.update((hit.record_id, hit) for hit in found if hit.record_id not in hits)
    details += [_past_decision(hit) for hit in examples]
    details += [
        f"Exclusion verdict: {v.clause_id} {v.verdict.replace('_', ' ')}"
        + (f' ("{v.claim_quote}")' if v.verdict != "not_applicable" else "")
        for v in verdicts
    ]
    details += notes

    updates = {"hits": list(hits.values()), "possible_exclusions": verdicts}
    unavailable = any(note.startswith("UNAVAILABLE") for note in notes)
    if unavailable:
        updates["agent_signals"] = [
            FraudSignal(code="exclusion_check_unavailable", description="The policy exclusion check could not run.")
        ]
    flagged = [v.clause_id for v in verdicts if v.verdict != "not_applicable"]
    citations = [hit.citation for hit in hits.values() if hit.binding and hit.citation]
    if not citations:
        return updates, result(KEY, LABEL, "flagged", "No clause matched this claim's description.", details)
    summary = f"{1 + len(searches)} search(es) found {len(citations)} clause(s) in {policy_id} {version}"
    summary += f" and {len(examples)} similar past decision(s)." if examples else "."
    if flagged:
        summary += f" Possible exclusion: {', '.join(flagged)}."
    status = "flagged" if flagged or notes else "passed"
    return updates, result(KEY, LABEL, status, summary, details, citations, explanation)
