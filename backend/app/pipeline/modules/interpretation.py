"""Step 9: explain the decision from the policy rules.

A tool-calling agent looks up the rule results, the amount and the policy wording, then submits
which rules and clauses explain the outcome. It cannot change the decision or the amounts. If the
agent fails, the plain one-call selector runs; if that fails too, the rule text is shown.
"""
from ...services.llm.explainer import adjudicate
from ...services.llm.explainer_agent import AgentFailed, run_agent
from ...services.rules.engine import FINANCIAL_KINDS, rule_ids_of_kind
from .base import result

KEY = "interpretation"
LABEL = "Policy Interpretation (LLM)"


def _ask_agent(intake, rules, hits, amount_rules, deps):
    """Returns (draft, notes). draft is None when there is no agent or it failed."""
    if deps.explain_agent is None or not rules.rule_results:
        return None, []
    try:
        draft, lookups = run_agent(intake, rules, hits, invoke=deps.explain_agent, retrieve=deps.retrieve,
                                   amount_rule_ids=amount_rules)
    except AgentFailed as exc:
        return None, [f"Agent fell back to the plain selector: {exc}"]
    except Exception:
        return None, ["Agent fell back to the plain selector: the model request failed."]
    return draft, [f"Agent looked up: {lookup}" for lookup in lookups] or ["Agent answered without lookups."]


def run(state, deps):
    intake, rules, hits = state["intake"], state["rules"], state.get("hits", ())
    amount_rules = rule_ids_of_kind(deps.knowledge_base, intake, FINANCIAL_KINDS - {"decision"})
    draft, notes = _ask_agent(intake, rules, hits, amount_rules, deps)
    by_agent = draft is not None
    if draft is None:
        draft = adjudicate(intake, rules, hits, invoke=deps.invoke_adjudicator, amount_rule_ids=amount_rules)
    if draft.explanation_source == "rule_fallback":
        status, summary = "flagged", "Model answer was rejected; rule text is shown instead."
    elif by_agent:
        status, summary = "passed", "Agent explanation grounded in the applied policy rules."
    else:
        status, summary = "passed", "Explanation grounded in the applied policy rules."
    return {"draft": draft}, result(KEY, LABEL, status, summary, [draft.reasoning, *notes],
                                    draft.policy_citations)
