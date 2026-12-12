"""Step 8, the Decision Review Agent: explain the decision and audit it.

One model call picks which rule explanations justify the outcome and lists any concern it can quote from
the claim. It cannot change the decision or the amounts. If it fails, the plain explanation selector is
used and nothing is audited.
"""

from ...services.llm.decision_review import review_decision
from ...services.llm.explainer import AdjudicationError, adjudicate
from ...services.rules.engine import FINANCIAL_KINDS, rule_ids_of_kind
from .base import result
from .fraud_check import claim_evidence

KEY = "interpretation"
LABEL = "Decision Review Agent"


def _draft_and_concerns(state, deps) -> tuple:
    """Return (draft, concerns, explanation, note). Without the agent, the plain rule selector is used."""
    intake, rules, hits = state["intake"], state["rules"], state.get("hits", ())
    amount_rules = rule_ids_of_kind(deps.knowledge_base, intake, FINANCIAL_KINDS - {"decision"})
    plain = {"amount_rule_ids": amount_rules}
    if deps.review_decision is None or not rules.rule_results:
        return adjudicate(intake, rules, hits, invoke=deps.invoke_adjudicator, **plain), [], None, None
    text = claim_evidence(state["claim"], intake, state.get("pages", {}))
    try:
        draft, concerns, explanation = review_decision(intake, rules, hits, text, invoke=deps.review_decision, **plain)
        return draft, concerns, explanation, None
    except AdjudicationError:
        draft = adjudicate(intake, rules, hits, invoke=deps.invoke_adjudicator, **plain)
        return (
            draft,
            [],
            None,
            "The review agent failed; the plain explanation selector was used and nothing was audited.",
        )


def run(state, deps):
    """Explain the decision and record any audit concerns."""
    draft, concerns, explanation, note = _draft_and_concerns(state, deps)
    details = [draft.reasoning]
    details += [f'Audit concern: {c.concern} (quoted: "{c.quote}")' for c in concerns]
    if note:
        details.append(note)
    if draft.explanation_source == "rule_fallback":
        status, summary = "flagged", "Rule text is shown instead of the model's explanation."
    elif concerns:
        status, summary = "flagged", f"Explained; {len(concerns)} audit concern(s) lower the confidence."
    else:
        status, summary = "passed", "Explanation grounded in the applied policy rules."
    return (
        {"draft": draft, "audit_concerns": concerns},
        result(KEY, LABEL, status, summary, details, draft.policy_citations, explanation),
    )
