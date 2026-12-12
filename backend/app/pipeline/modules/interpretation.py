"""M8: the model picks and orders the rule explanations.

It cannot change the decision or the amounts; invalid output falls back to the rule text.
"""
from ...services.llm.explainer import adjudicate
from ...services.rules.engine import FINANCIAL_KINDS, rule_ids_of_kind
from .base import result

KEY = "interpretation"
LABEL = "Policy Interpretation (LLM)"


def run(state, deps):
    amount_rules = rule_ids_of_kind(deps.knowledge_base, state["intake"], FINANCIAL_KINDS - {"decision"})
    draft = adjudicate(state["intake"], state["rules"], state.get("hits", ()), invoke=deps.invoke_adjudicator,
                       amount_rule_ids=amount_rules)
    if draft.explanation_source == "rule_fallback":
        status, summary = "flagged", "Model answer was rejected; rule text is shown instead."
    else:
        status, summary = "passed", "Explanation grounded in the applied policy rules."
    return {"draft": draft}, result(KEY, LABEL, status, summary, [draft.reasoning], draft.policy_citations)
