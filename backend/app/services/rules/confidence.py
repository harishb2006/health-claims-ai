"""The confidence score: a weighted formula over four things, not a probability.

Completeness, consistency, how certain the sources were, and how well the policy supports it.
Then the audit_concerns factor: each concern the Decision Review Agent can quote from the claim
takes 10% off (at most 30%). It can only lower the score. It never changes a decision.
"""

from collections.abc import Sequence
from typing import Literal

from ...schemas import Decision, FraudSignal, MissingInformation, PolicyCitation
from ...schemas.claim import IntakeAssessment
from ...schemas.decision import ConfidenceAssessment, ConfidenceComponents
from ...schemas.evidence import RankedEvidence
from ...schemas.rules import RuleAssessment

COMPONENT_WEIGHTS = {
    "completeness": 0.30,
    "consistency": 0.25,
    "certainty": 0.20,
    "policy_support": 0.25,
}
AUDIT_PENALTY = 0.10
MAX_AUDIT_CONCERNS = 3


def _completeness(intake, rules, decision, missing_count) -> float:
    """Share of rules with a definite answer, reduced for each missing fact."""
    decided = sum(1 for r in rules.rule_results if r.result in {"pass", "fail"})
    ratio = decided / len(rules.rule_results) if rules.rule_results else 0.0
    completeness = ratio / (1.0 + 0.5 * missing_count)
    if intake.applicable_policy_version is None and decision == Decision.NEEDS_MORE_INFORMATION:
        return min(completeness, 0.25)
    return completeness


def _policy_support(decision, citations, corroborated, explanation_source, downgraded) -> float:
    """How well verified policy clauses back the decision."""
    if not citations:
        return 0.0
    if downgraded:
        return 0.20
    support = 0.40 if decision == Decision.NEEDS_MORE_INFORMATION else 0.60
    if explanation_source == "model_selection":
        support += 0.20
    if corroborated:  # the policy search also found a cited clause
        support += 0.20
    return min(1.0, support)


def _basis(components: ConfidenceComponents, factors: list[str]) -> str:
    """The one-line explanation of the score."""
    return (
        "Heuristic confidence (not a calibrated probability): "
        f"completeness={components.completeness:.2f} (w=0.30), "
        f"consistency={components.consistency:.2f} (w=0.25), "
        f"source_certainty={components.certainty:.2f} (w=0.20), "
        f"policy_support={components.policy_support:.2f} (w=0.25), "
        f"audit_concerns factor={components.audit_concerns:.2f}; " + ", ".join(factors) + "."
    )


def score_confidence(
    intake: IntakeAssessment,
    rules: RuleAssessment,
    verified_citations: Sequence[PolicyCitation],
    *,
    final_decision: Decision | None = None,
    missing_information: Sequence[MissingInformation] | None = None,
    fraud_signals: Sequence[FraudSignal] | None = None,
    hits: Sequence[RankedEvidence] = (),
    explanation_source: Literal["model_selection", "rule_fallback"] = "model_selection",
    downgraded: bool = False,
    audit_concerns: int = 0,
) -> ConfidenceAssessment:
    """A score from 0 to 1, with the numbers behind it."""
    decision = final_decision or rules.decision
    missing = list(rules.missing_information if missing_information is None else missing_information)
    signals = list(rules.fraud_signals if fraud_signals is None else fraud_signals)
    cited = {(c.policy_id, c.policy_version, c.clause_id) for c in verified_citations}
    corroborated = any(h.binding and (h.policy_id, h.policy_version, h.record_id) in cited for h in hits)
    total = len(intake.evidence)
    confirmed = sum(1 for item in intake.evidence if not item.uncertain)

    values = {
        "completeness": _completeness(intake, rules, decision, len(missing)),
        "consistency": max(0.0, 1.0 - 0.35 * len(signals) - (0.40 if downgraded else 0.0)),
        "certainty": confirmed / total if total else 0.0,
        "policy_support": _policy_support(decision, verified_citations, corroborated, explanation_source, downgraded),
    }
    weighted = sum(COMPONENT_WEIGHTS[name] * value for name, value in values.items())
    multiplier = 0.35 if downgraded else 0.65 if decision == Decision.NEEDS_MORE_INFORMATION else 0.95
    audit_factor = 1.0 - AUDIT_PENALTY * min(max(audit_concerns, 0), MAX_AUDIT_CONCERNS)
    score = round(max(0.0, min(1.0, weighted * multiplier * audit_factor)), 2)

    factors = [
        f"verified_citations={len(verified_citations)}",
        f"retrieval_corroborated={str(corroborated).lower()}",
        f"explanation_source={explanation_source}",
        f"missing_fields={len(missing)}",
        f"uncertain_facts={total - confirmed}/{total}",
        f"review_signals={len(signals)}",
    ]
    if audit_concerns:
        factors.append(f"audit_concerns={audit_concerns}")
    if downgraded:
        factors.append("verification_downgrade=true")
    if decision == Decision.NEEDS_MORE_INFORMATION and not verified_citations:
        factors.append("citations_unavailable_for_unresolved_policy=true")

    components = ConfidenceComponents(
        **{name: round(value, 2) for name, value in values.items()}, audit_concerns=round(audit_factor, 2)
    )
    return ConfidenceAssessment(score=score, basis=_basis(components, factors), components=components)
