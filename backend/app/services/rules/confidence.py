"""Heuristic confidence score from evidence completeness, consistency and verified support.

It is not a calibrated probability and never decides eligibility.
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
) -> ConfidenceAssessment:
    """Compute a deterministic 0-1 heuristic confidence score and component basis."""
    decision = final_decision or rules.decision
    missing = list(rules.missing_information if missing_information is None else missing_information)
    signals = list(rules.fraud_signals if fraud_signals is None else fraud_signals)

    if rules.rule_results:
        decided_rules = sum(1 for r in rules.rule_results if r.result in {"pass", "fail"})
        rule_ratio = decided_rules / len(rules.rule_results)
    else:
        rule_ratio = 0.0
    missing_factor = 1.0 / (1.0 + 0.5 * len(missing))
    completeness = rule_ratio * missing_factor
    if intake.applicable_policy_version is None and decision == Decision.NEEDS_MORE_INFORMATION:
        completeness = min(completeness, 0.25)

    consistency = max(0.0, 1.0 - 0.35 * len(signals) - (0.40 if downgraded else 0.0))

    total_evidence = len(intake.evidence)
    if total_evidence:
        confirmed = sum(1 for item in intake.evidence if not item.uncertain)
        certainty = confirmed / total_evidence
    else:
        confirmed = 0
        certainty = 0.0

    cited_keys = {(c.policy_id, c.policy_version, c.clause_id) for c in verified_citations}
    corroborated = any(
        h.binding and (h.policy_id, h.policy_version, h.record_id) in cited_keys
        for h in hits
    )
    if not verified_citations:
        policy_support = 0.0
    elif downgraded:
        policy_support = 0.20
    else:
        base_support = 0.40 if decision == Decision.NEEDS_MORE_INFORMATION else 0.60
        model_bonus = 0.20 if explanation_source == "model_selection" else 0.0
        retrieval_bonus = 0.20 if corroborated else 0.0
        policy_support = min(1.0, base_support + model_bonus + retrieval_bonus)

    components = ConfidenceComponents(
        completeness=round(completeness, 2),
        consistency=round(consistency, 2),
        certainty=round(certainty, 2),
        policy_support=round(policy_support, 2),
    )

    weighted = (
        COMPONENT_WEIGHTS["completeness"] * completeness
        + COMPONENT_WEIGHTS["consistency"] * consistency
        + COMPONENT_WEIGHTS["certainty"] * certainty
        + COMPONENT_WEIGHTS["policy_support"] * policy_support
    )
    multiplier = 0.35 if downgraded else 0.65 if decision == Decision.NEEDS_MORE_INFORMATION else 0.95
    score = round(max(0.0, min(1.0, weighted * multiplier)), 2)

    uncertain_count = total_evidence - confirmed
    factors = [
        f"verified_citations={len(verified_citations)}",
        f"retrieval_corroborated={str(corroborated).lower()}",
        f"explanation_source={explanation_source}",
        f"missing_fields={len(missing)}",
        f"uncertain_facts={uncertain_count}/{total_evidence}",
        f"review_signals={len(signals)}",
    ]
    if downgraded:
        factors.append("verification_downgrade=true")
    if decision == Decision.NEEDS_MORE_INFORMATION and not verified_citations:
        factors.append("citations_unavailable_for_unresolved_policy=true")

    basis = (
        "Heuristic confidence (not a calibrated probability): "
        f"completeness={components.completeness:.2f} (w=0.30), "
        f"consistency={components.consistency:.2f} (w=0.25), "
        f"source_certainty={components.certainty:.2f} (w=0.20), "
        f"policy_support={components.policy_support:.2f} (w=0.25); "
        + ", ".join(factors)
        + "."
    )
    return ConfidenceAssessment(score=score, basis=basis, components=components)
