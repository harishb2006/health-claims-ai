"""M8: the model picks and orders the rule explanations. It cannot change the decision or amounts."""
from ...services.adjudicator import adjudicate
from .base import result

KEY = "interpretation"
LABEL = "Policy Interpretation (LLM)"


def run(state, deps):
    draft = adjudicate(state["intake"], state["rules"], state.get("hits", ()), invoke=deps.invoke_adjudicator)
    if draft.explanation_source == "rule_fallback":
        status, summary = "flagged", "Model answer was rejected; rule text is shown instead."
    else:
        status, summary = "passed", "Explanation grounded in the applied policy rules."
    return {"draft": draft}, result(KEY, LABEL, status, summary, [draft.reasoning], draft.policy_citations)
