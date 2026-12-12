"""Step 5: eligibility, coverage, exclusions and waiting period.

Deterministic Python over the knowledge-base rules; no model is involved.
"""

from ...services.rules.engine import FINANCIAL_KINDS, evaluate_rules, rule_ids_of_kind
from .base import result

KEY = "coverage_rules"
LABEL = "Coverage & Exclusion Rules"


def run(state, deps):
    """Apply the eligibility, coverage, exclusion and waiting period rules."""
    intake = state["intake"]
    rules = evaluate_rules(
        intake, knowledge_base=deps.knowledge_base, possible_exclusions=state.get("possible_exclusions", ())
    )
    financial = rule_ids_of_kind(deps.knowledge_base, intake, FINANCIAL_KINDS)
    checks = [rule for rule in rules.rule_results if rule.rule_id not in financial]
    details = [f"{rule.result.upper()}: {rule.explanation}" for rule in checks]
    citations = [citation for rule in checks for citation in rule.policy_citations or []]
    if not checks:
        status, summary = "not_run", "Rules could not be applied: " + rules.reasoning
    elif any(rule.result == "fail" for rule in checks):
        status, summary = "failed", "A policy condition disqualifies this claim."
    elif any(rule.result == "unknown" for rule in checks):
        status, summary = "flagged", "Some conditions cannot be confirmed yet."
    else:
        status, summary = "passed", "Eligibility, coverage, exclusions and waiting period are met."
    return {"rules": rules}, result(KEY, LABEL, status, summary, details, citations)
