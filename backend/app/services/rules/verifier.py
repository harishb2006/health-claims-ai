"""Double-check a draft decision before it is returned.

Cited clauses must match the real policy wording and amounts must match the rule engine.
Any problem turns the claim into Needs More Information.
"""

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from ...schemas import (
    AdjudicationResponse,
    Decision,
    FinancialBreakdown,
    MissingInformation,
    PolicyCitation,
    RetrievedEvidence,
)
from ...schemas.claim import IntakeAssessment
from ...schemas.decision import AdjudicationDraft, VerificationResult
from ...schemas.evidence import RankedEvidence
from ...schemas.rules import RuleAssessment
from .confidence import score_confidence
from .engine import PolicyDataError
from .facts import KB, executable_rules


class VerificationError(RuntimeError):
    """The inputs do not belong together, so nothing can be verified."""


def _load_kb_sources(knowledge_base: Path) -> tuple[dict[tuple[str, str], dict[str, dict]], set[tuple[str, str, str]]]:
    """The exact clause texts that citations are checked against."""

    def read(path: str) -> dict:
        return json.loads((knowledge_base / path).read_text(encoding="utf-8"))

    try:
        manifest = read("manifest.json")
        policy_clauses: dict[tuple[str, str], dict[str, dict]] = {}
        for entry in manifest["policies"]:
            policy = read(entry["document"])
            identity = (policy["policy_id"], policy["policy_version"])
            if identity != (entry["policy_id"], entry["policy_version"]):
                raise PolicyDataError("Manifest and policy document identities disagree")
            clauses = {clause["clause_id"]: clause for clause in policy["clauses"]}
            if len(clauses) != len(policy["clauses"]):
                raise PolicyDataError("Duplicate clause IDs in policy document")
            policy_clauses[identity] = clauses

        historical_ids: set[tuple[str, str, str]] = set()
        history_cfg = manifest.get("historical_context")
        if history_cfg:
            history = read(history_cfg["file"])
            for example in history["examples"]:
                historical_ids.add((history["policy_id"], history["policy_version"], example["example_id"]))
        return policy_clauses, historical_ids
    except PolicyDataError:
        raise
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise PolicyDataError("Could not load knowledge base source documents") from exc


def _resolve_scope(
    intake: IntakeAssessment, rules: RuleAssessment, knowledge_base: Path = KB
) -> tuple[str, str] | None:
    """Which policy and version this claim is allowed to quote."""
    policy_id = intake.entities.policy_id
    if not policy_id:
        return None
    if intake.applicable_policy_version:
        return (policy_id, intake.applicable_policy_version)
    if (
        rules.decision == Decision.REJECT
        and intake.entities.policy_version
        and executable_rules(policy_id, intake.entities.policy_version, knowledge_base)
    ):
        return (policy_id, intake.entities.policy_version)
    return None


def _verify_citation(
    citation: PolicyCitation,
    scope: tuple[str, str] | None,
    policy_clauses: dict[tuple[str, str], dict[str, dict]],
    historical_ids: set[tuple[str, str, str]],
) -> str | None:
    """A citation must match the policy wording exactly."""
    if (citation.policy_id, citation.policy_version, citation.clause_id) in historical_ids:
        return f"Nonbinding historical example {citation.clause_id} cannot be cited as policy."
    if scope is None:
        return f"Citation {citation.clause_id} is unsupported because applicable policy scope is unresolved."
    if (citation.policy_id, citation.policy_version) != scope:
        return (
            f"Citation {citation.clause_id} targets {citation.policy_id} {citation.policy_version}, "
            f"outside applicable policy {scope[0]} {scope[1]}."
        )
    clauses = policy_clauses.get(scope)
    if not clauses or citation.clause_id not in clauses:
        return f"Cited clause {citation.clause_id} does not exist in {scope[0]} {scope[1]}."
    source = clauses[citation.clause_id]
    if citation.excerpt is None or citation.excerpt != source["text"]:
        return f"Citation {citation.clause_id} excerpt does not match source policy wording."
    if citation.page != source.get("page"):
        return f"Citation {citation.clause_id} page does not match source policy metadata."
    return None


def _ungrounded_reasoning(draft: AdjudicationDraft, rules: RuleAssessment) -> bool:
    """True if the reasoning says anything the rules did not."""
    if not draft.reasoning.strip():
        return True
    if rules.reasoning not in draft.reasoning:
        return True
    by_id = {r.rule_id: r for r in rules.rule_results}
    if draft.explanation_source == "model_selection":
        for rule_id in draft.rationale_rule_ids:
            rule = by_id.get(rule_id)
            if rule and rule.explanation not in draft.reasoning:
                return True
    allowed = [
        rules.reasoning,
        *(r.explanation for r in rules.rule_results),
        *(m.reason for m in rules.missing_information),
    ]
    remainder = draft.reasoning
    for sentence in sorted(set(allowed), key=len, reverse=True):
        remainder = remainder.replace(sentence, "")
    return bool(remainder.strip())


def money_issues(decision: Decision, claimed: Decimal | None, approved: Decimal | None, breakdown) -> list[str]:
    """The money invariant every claim must satisfy, exact to the paisa.

    claimed - non-medical - deductible - co-pay - per-claim cut - annual cut = approved
    """
    if decision == Decision.NEEDS_MORE_INFORMATION:
        if approved is not None or breakdown is not None:
            return ["Needs More Information requires a null payable amount and no financial breakdown."]
        return []
    issues = []
    if decision == Decision.REJECT and approved != Decimal("0"):
        issues.append("Reject requires zero payable amount.")
    if decision in {Decision.APPROVE, Decision.PARTIALLY_APPROVE} and breakdown is None:
        issues.append("A payable claim requires a financial breakdown.")
    if approved is None:
        return issues
    if claimed is not None and approved > claimed:
        issues.append("Approved amount cannot exceed the claimed amount.")
    if breakdown is not None:
        cuts = (
            breakdown.excluded_amount
            + breakdown.deductible_amount
            + breakdown.copay_amount
            + breakdown.per_claim_cap_reduction
            + breakdown.annual_cap_reduction
        )
        if claimed is None or claimed - cuts != approved:
            issues.append("Financial breakdown does not add up to the approved amount.")
    return issues


PAYABLE = {Decision.APPROVE, Decision.PARTIALLY_APPROVE}


def _draft_copies_rules(rules: RuleAssessment, draft: AdjudicationDraft) -> list[str]:
    """The draft only explains: every decision, amount, flag and question must come from the rules."""
    issues = []
    if draft.decision != rules.decision:
        issues.append(f"Draft decision {draft.decision.value} contradicts rule decision {rules.decision.value}.")
    if draft.claimed_amount != rules.claimed_amount:
        issues.append("Draft claimed amount disagrees with deterministic rule assessment.")
    if draft.approved_amount != rules.approved_amount:
        issues.append("Draft approved amount disagrees with deterministic rule calculation.")
    if draft.currency != rules.currency:
        issues.append("Draft currency disagrees with deterministic rule currency.")
    if draft.financial_breakdown != rules.financial_breakdown:
        issues.append("Draft financial breakdown disagrees with deterministic rule breakdown.")
    return issues


def _amount_fits_decision(draft: AdjudicationDraft) -> list[str]:
    """The amount must agree with the decision."""
    decision, approved, claimed = draft.decision, draft.approved_amount, draft.claimed_amount
    if decision == Decision.APPROVE:
        if approved is None or approved <= 0:
            return ["Approve requires a positive payable amount."]
        if claimed is not None and approved != claimed:
            return ["Full Approve requires approved amount equal to claimed amount."]
    elif decision == Decision.PARTIALLY_APPROVE:
        if approved is None or approved <= 0:
            return ["Partially Approve requires a positive payable amount."]
        if claimed is None or approved >= claimed:
            return ["Partially Approve requires approved amount strictly below claimed amount."]
    return []


def _facts_support_decision(intake: IntakeAssessment, rules: RuleAssessment, draft: AdjudicationDraft) -> list[str]:
    """Approval needs complete facts and passing rules; rejection needs a verified reason."""
    issues = []
    if draft.decision in PAYABLE:
        if not intake.applicable_policy_version:
            issues.append("Approval requires a resolved applicable policy version.")
        if intake.clarifications or rules.missing_information or draft.missing_information:
            issues.append("Approval is unsupported while material missing information remains.")
        if not rules.rule_results or any(r.result != "pass" for r in rules.rule_results):
            issues.append("Approval requires all evaluated deterministic rules to pass.")
    elif draft.decision == Decision.REJECT:
        has_failed = any(r.result == "fail" for r in rules.rule_results)
        if not rules.rule_results:
            issues.append("Rejection requires verified rule evaluation results.")
        elif not has_failed and (rules.missing_information or any(r.result == "unknown" for r in rules.rule_results)):
            issues.append("Rejection without a verified disqualifier cannot ignore missing payment facts.")
    return issues


def _review_items_kept(rules: RuleAssessment, draft: AdjudicationDraft) -> list[str]:
    """Verification may not drop a warning or question."""
    issues = []
    if draft.fraud_signals != rules.fraud_signals:
        issues.append("Draft altered or dropped rule fraud signals.")
    if (rules.review_required or bool(rules.fraud_signals)) and not draft.review_required:
        issues.append("Draft cleared required human review flag.")
    if draft.missing_information != rules.missing_information:
        issues.append("Draft altered or dropped required missing information items.")
    return issues


def _check_amounts_and_outcome(intake: IntakeAssessment, rules: RuleAssessment, draft: AdjudicationDraft) -> list[str]:
    """The draft must keep the rules' decision and money."""
    return [
        *_draft_copies_rules(rules, draft),
        *money_issues(draft.decision, draft.claimed_amount, draft.approved_amount, draft.financial_breakdown),
        *_amount_fits_decision(draft),
        *_facts_support_decision(intake, rules, draft),
        *_review_items_kept(rules, draft),
    ]


class _Sources:
    """The real policy wording, and the policy version this claim may cite."""

    def __init__(self, intake: IntakeAssessment, rules: RuleAssessment, knowledge_base: Path):
        self.policy_clauses, self.historical_ids = _load_kb_sources(knowledge_base)
        self.scope = _resolve_scope(intake, rules, knowledge_base)

    def problem_with(self, citation: PolicyCitation) -> str | None:
        return _verify_citation(citation, self.scope, self.policy_clauses, self.historical_ids)


def _check_retrieved(hits: Sequence[RankedEvidence], sources: _Sources, issues: list[str]) -> list[RankedEvidence]:
    """Keep the search results that are genuine; report the rest."""
    verified = []
    for hit in hits:
        if hit.source_type == "synthetic_historical_example":
            if hit.binding or hit.citation is not None:
                issues.append(f"Historical example {hit.record_id} was marked binding or supplied a citation.")
            else:
                verified.append(hit)
            continue
        if (
            sources.scope is None
            or (hit.policy_id, hit.policy_version) != sources.scope
            or not hit.binding
            or hit.citation is None
            or hit.citation.clause_id != hit.record_id
            or hit.citation.excerpt != hit.excerpt
        ):
            issues.append(f"Retrieved evidence {hit.record_id} failed scope or provenance checks.")
            continue
        problem = sources.problem_with(hit.citation)
        if problem:
            issues.append(problem)
            continue
        verified.append(hit)
    return verified


def _check_citations(
    rules: RuleAssessment, draft: AdjudicationDraft, sources: _Sources, issues: list[str]
) -> list[PolicyCitation]:
    """Check the clauses behind each rule, then the clauses the draft cites (without repeats)."""
    for rule in rules.rule_results:
        for citation in rule.policy_citations or []:
            problem = sources.problem_with(citation)
            if problem:
                issues.append(f"Rule {rule.rule_id} citation error: {problem}")

    verified: dict[str, PolicyCitation] = {}
    for citation in draft.policy_citations:
        problem = sources.problem_with(citation)
        if problem:
            issues.append(problem)
        else:
            verified.setdefault(citation.clause_id, citation)
    return list(verified.values())


def _check_rationale(rules: RuleAssessment, draft: AdjudicationDraft, citations: list[PolicyCitation]) -> list[str]:
    """The cited clauses must belong to the rules the draft chose to explain the decision."""
    issues = []
    cited = {c.clause_id for c in citations}
    by_id = {r.rule_id: r for r in rules.rule_results}
    unknown_rules = [rid for rid in draft.rationale_rule_ids if rid not in by_id]
    if unknown_rules:
        issues.append(f"Draft selected unknown rationale rule IDs: {', '.join(unknown_rules)}.")

    selected_rules = [by_id[rid] for rid in draft.rationale_rule_ids if rid in by_id]
    selected_clause_ids = {c.clause_id for rule in selected_rules for c in (rule.policy_citations or [])}
    if citations and selected_rules and not cited <= selected_clause_ids:
        issues.append("Draft cited policy clauses unrelated to the selected rationale rules.")
    elif citations and not selected_rules:
        issues.append("Draft cited policy clauses without supporting rationale rule IDs.")

    if draft.decision not in PAYABLE | {Decision.REJECT}:
        if not rules.rule_results and (draft.rationale_rule_ids or citations):
            issues.append("Unresolved policy cannot carry rule rationale or binding citations.")
        return issues

    if not citations:
        issues.append(f"{draft.decision.value} requires at least one verified policy citation.")
    if not selected_rules:
        issues.append(f"{draft.decision.value} requires supporting rationale rule IDs.")
    if draft.decision in PAYABLE:
        if any(rule.result != "pass" for rule in selected_rules):
            issues.append("Approval rationale cannot rely on failed or unknown rules.")
        return issues
    failed_ids = {r.rule_id for r in rules.rule_results if r.result == "fail"}
    if failed_ids and not failed_ids.intersection(draft.rationale_rule_ids):
        issues.append("Rejection rationale must cite a verified failing rule.")
    elif not failed_ids and not cited & selected_clause_ids:
        issues.append("Zero-payable rejection must cite verified financial or limit rules.")
    return issues


def _with_flagged_exclusions(
    rules: RuleAssessment, citations: list[PolicyCitation], sources: _Sources
) -> list[PolicyCitation]:
    """A clause flagged as a possible exclusion is why we are asking, so it is always cited."""
    flagged = {
        clause
        for signal in rules.fraud_signals
        if signal.code == "possible_policy_exclusion"
        for clause in signal.evidence_ids or []
    }
    result = {c.clause_id: c for c in citations}
    for rule in rules.rule_results:
        for citation in rule.policy_citations or []:
            if citation.clause_id in flagged and not sources.problem_with(citation):
                result.setdefault(citation.clause_id, citation)
    return list(result.values())


def _downgraded(rules: RuleAssessment, issues: list[str], citations: list[PolicyCitation]) -> dict:
    """What we return instead of an unverified draft: no payment, and a person must look."""
    problems = "; ".join(issues)
    missing = list(rules.missing_information)
    if all(item.field != "verification" for item in missing):
        missing.append(
            MissingInformation(field="verification", reason="Adjudication draft failed verification: " + problems)
        )
    reasoning = "The automatic checks did not pass, so a person needs to look at this claim: "
    reasoning += problems
    if not citations:
        reasoning += " No verified policy citations are available."
    return {
        "decision": Decision.NEEDS_MORE_INFORMATION,
        "approved_amount": None,
        "financial_breakdown": None,
        "review_required": True,
        "missing_information": missing,
        "reasoning": reasoning,
    }


def _accepted(rules: RuleAssessment, draft: AdjudicationDraft, citations: list[PolicyCitation]) -> dict:
    """The rule engine's numbers with the draft's explanation."""
    breakdown = rules.financial_breakdown
    if breakdown is not None:
        breakdown = FinancialBreakdown(
            deductible_amount=breakdown.deductible_amount,
            copay_amount=breakdown.copay_amount,
            excluded_amount=breakdown.excluded_amount,
            per_claim_cap_reduction=breakdown.per_claim_cap_reduction,
            annual_cap_reduction=breakdown.annual_cap_reduction,
        )
    reasoning = draft.reasoning
    if rules.decision == Decision.NEEDS_MORE_INFORMATION and not citations:
        reasoning += " Policy clauses are unavailable because we could not yet tell which policy applies."
    review = bool(rules.review_required or rules.fraud_signals or rules.decision == Decision.NEEDS_MORE_INFORMATION)
    return {
        "decision": rules.decision,
        "approved_amount": rules.approved_amount,
        "financial_breakdown": breakdown,
        "review_required": review,
        "missing_information": list(rules.missing_information),
        "reasoning": reasoning,
    }


def _evidence(hit: RankedEvidence) -> RetrievedEvidence:
    """The passages used, attached to the response."""
    return RetrievedEvidence(
        evidence_id=hit.evidence_id,
        excerpt=hit.excerpt,
        source_document_id=hit.source_document_id,
        citation=hit.citation,
        relevance_score=hit.relevance_score,
    )


def _check_same_claim(intake: IntakeAssessment, rules: RuleAssessment, draft: AdjudicationDraft) -> None:
    """All inputs must belong to the same claim."""
    if intake.claim_id != rules.claim_id or intake.claim_id != draft.claim_id:
        raise VerificationError("Claim ID mismatch across intake, rule assessment, and adjudication draft")
    if rules.claimed_amount != intake.entities.billed_amount or rules.currency != intake.entities.currency:
        raise VerificationError("Rule assessment does not match intake claim facts")


def verify_adjudication(
    intake: IntakeAssessment,
    rules: RuleAssessment,
    draft: AdjudicationDraft,
    hits: Sequence[RankedEvidence] = (),
    *,
    knowledge_base: Path = KB,
    audit_concerns: int = 0,
) -> VerificationResult:
    """Verify citations, rule constraints, amounts and rationale; downgrade unsupported drafts."""
    _check_same_claim(intake, rules, draft)
    sources = _Sources(intake, rules, knowledge_base)

    issues: list[str] = []
    verified_hits = _check_retrieved(hits, sources, issues)
    citations = _check_citations(rules, draft, sources, issues)
    issues += _check_rationale(rules, draft, citations)
    citations = _with_flagged_exclusions(rules, citations, sources)
    if _ungrounded_reasoning(draft, rules):
        issues.append("Draft reasoning contains unsupported or contradictory rationale.")
    issues += _check_amounts_and_outcome(intake, rules, draft)

    issues = list(dict.fromkeys(issues))
    outcome = _downgraded(rules, issues, citations) if issues else _accepted(rules, draft, citations)
    confidence = score_confidence(
        intake,
        rules,
        citations,
        final_decision=outcome["decision"],
        missing_information=outcome["missing_information"],
        fraud_signals=rules.fraud_signals,
        hits=verified_hits,
        explanation_source=draft.explanation_source,
        downgraded=bool(issues),
        audit_concerns=audit_concerns,
    )
    if audit_concerns:  # a quoted concern asks for a person; it never changes decision or money
        outcome["review_required"] = True
    response = AdjudicationResponse(
        claim_id=intake.claim_id,
        policy_citations=citations,
        claimed_amount=rules.claimed_amount,
        currency=rules.currency,
        confidence_basis=confidence.basis,
        confidence_score=confidence.score,
        evidence=[_evidence(hit) for hit in verified_hits],
        rule_results=list(rules.rule_results),
        fraud_signals=list(rules.fraud_signals),
        **outcome,
    )
    return VerificationResult(
        verified=not issues,
        downgraded=bool(issues),
        issues=issues,
        confidence=confidence,
        response=response,
    )
