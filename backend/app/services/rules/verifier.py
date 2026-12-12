"""Independently verify a draft decision against the knowledge base and the rule results.

Citations must match real clause text, and amounts must equal the rule engine's.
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
from .facts import KB, executable_rules
from .confidence import score_confidence
from .engine import PolicyDataError


class VerificationError(RuntimeError):
    """Technical context or contract error prevented verification."""


def _load_kb_sources(knowledge_base: Path) -> tuple[dict[tuple[str, str], dict[str, dict]], set[tuple[str, str, str]]]:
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


def _resolve_scope(intake: IntakeAssessment, rules: RuleAssessment,
                   knowledge_base: Path = KB) -> tuple[str, str] | None:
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
    allowed = [rules.reasoning, *(r.explanation for r in rules.rule_results), *(m.reason for m in rules.missing_information)]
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
        cuts = (breakdown.excluded_amount + breakdown.deductible_amount + breakdown.copay_amount
                + breakdown.per_claim_cap_reduction + breakdown.annual_cap_reduction)
        if claimed is None or claimed - cuts != approved:
            issues.append("Financial breakdown does not add up to the approved amount.")
    return issues


def _verify_amounts_and_outcome(
    intake: IntakeAssessment,
    rules: RuleAssessment,
    draft: AdjudicationDraft,
) -> list[str]:
    issues: list[str] = []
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

    decision = draft.decision
    approved = draft.approved_amount
    claimed = draft.claimed_amount
    issues.extend(money_issues(decision, claimed, approved, draft.financial_breakdown))
    if decision == Decision.APPROVE:
        if approved is None or approved <= 0:
            issues.append("Approve requires a positive payable amount.")
        elif claimed is not None and approved != claimed:
            issues.append("Full Approve requires approved amount equal to claimed amount.")
    elif decision == Decision.PARTIALLY_APPROVE:
        if approved is None or approved <= 0:
            issues.append("Partially Approve requires a positive payable amount.")
        elif claimed is None or approved >= claimed:
            issues.append("Partially Approve requires approved amount strictly below claimed amount.")

    if decision in {Decision.APPROVE, Decision.PARTIALLY_APPROVE}:
        if not intake.applicable_policy_version:
            issues.append("Approval requires a resolved applicable policy version.")
        if intake.clarifications or rules.missing_information or draft.missing_information:
            issues.append("Approval is unsupported while material missing information remains.")
        if not rules.rule_results or any(r.result != "pass" for r in rules.rule_results):
            issues.append("Approval requires all evaluated deterministic rules to pass.")
    elif decision == Decision.REJECT:
        has_failed = any(r.result == "fail" for r in rules.rule_results)
        if not rules.rule_results:
            issues.append("Rejection requires verified rule evaluation results.")
        elif not has_failed and (rules.missing_information or any(r.result == "unknown" for r in rules.rule_results)):
            issues.append("Rejection without a verified disqualifier cannot ignore missing payment facts.")

    if draft.fraud_signals != rules.fraud_signals:
        issues.append("Draft altered or dropped rule fraud signals.")
    if (rules.review_required or bool(rules.fraud_signals)) and not draft.review_required:
        issues.append("Draft cleared required human review flag.")
    if draft.missing_information != rules.missing_information:
        issues.append("Draft altered or dropped required missing information items.")
    return issues


def verify_adjudication(
    intake: IntakeAssessment,
    rules: RuleAssessment,
    draft: AdjudicationDraft,
    hits: Sequence[RankedEvidence] = (),
    *,
    knowledge_base: Path = KB,
) -> VerificationResult:
    """Verify citations, rule constraints, amounts, and rationale; downgrade unsupported drafts."""
    if intake.claim_id != rules.claim_id or intake.claim_id != draft.claim_id:
        raise VerificationError("Claim ID mismatch across intake, rule assessment, and adjudication draft")
    if rules.claimed_amount != intake.entities.billed_amount or rules.currency != intake.entities.currency:
        raise VerificationError("Rule assessment does not match intake claim facts")

    policy_clauses, historical_ids = _load_kb_sources(knowledge_base)
    scope = _resolve_scope(intake, rules, knowledge_base)
    issues: list[str] = []

    verified_hits: list[RankedEvidence] = []
    for hit in hits:
        if hit.source_type == "synthetic_historical_example":
            if hit.binding or hit.citation is not None:
                issues.append(f"Historical example {hit.record_id} was marked binding or supplied a citation.")
            else:
                verified_hits.append(hit)
            continue
        if (
            scope is None
            or (hit.policy_id, hit.policy_version) != scope
            or not hit.binding
            or hit.citation is None
            or hit.citation.clause_id != hit.record_id
            or hit.citation.excerpt != hit.excerpt
        ):
            issues.append(f"Retrieved evidence {hit.record_id} failed scope or provenance checks.")
            continue
        hit_error = _verify_citation(hit.citation, scope, policy_clauses, historical_ids)
        if hit_error:
            issues.append(hit_error)
            continue
        verified_hits.append(hit)

    for rule in rules.rule_results:
        for citation in rule.policy_citations or []:
            err = _verify_citation(citation, scope, policy_clauses, historical_ids)
            if err:
                issues.append(f"Rule {rule.rule_id} citation error: {err}")

    verified_citations: list[PolicyCitation] = []
    seen_clauses: set[str] = set()
    for citation in draft.policy_citations:
        err = _verify_citation(citation, scope, policy_clauses, historical_ids)
        if err:
            issues.append(err)
            continue
        if citation.clause_id not in seen_clauses:
            seen_clauses.add(citation.clause_id)
            verified_citations.append(citation)

    by_id = {r.rule_id: r for r in rules.rule_results}
    unknown_rules = [rid for rid in draft.rationale_rule_ids if rid not in by_id]
    if unknown_rules:
        issues.append(f"Draft selected unknown rationale rule IDs: {', '.join(unknown_rules)}.")

    selected_rules = [by_id[rid] for rid in draft.rationale_rule_ids if rid in by_id]
    selected_clause_ids = {c.clause_id for rule in selected_rules for c in (rule.policy_citations or [])}

    if verified_citations and selected_rules and not seen_clauses <= selected_clause_ids:
        issues.append("Draft cited policy clauses unrelated to the selected rationale rules.")
    elif verified_citations and not selected_rules:
        issues.append("Draft cited policy clauses without supporting rationale rule IDs.")

    if draft.decision in {Decision.APPROVE, Decision.PARTIALLY_APPROVE, Decision.REJECT}:
        if not verified_citations:
            issues.append(f"{draft.decision.value} requires at least one verified policy citation.")
        if not selected_rules:
            issues.append(f"{draft.decision.value} requires supporting rationale rule IDs.")
        if draft.decision in {Decision.APPROVE, Decision.PARTIALLY_APPROVE}:
            if any(rule.result != "pass" for rule in selected_rules):
                issues.append("Approval rationale cannot rely on failed or unknown rules.")
        elif draft.decision == Decision.REJECT:
            failed_ids = {r.rule_id for r in rules.rule_results if r.result == "fail"}
            if failed_ids and not failed_ids.intersection(draft.rationale_rule_ids):
                issues.append("Rejection rationale must cite a verified failing rule.")
            elif not failed_ids and not any(
                c.clause_id in seen_clauses for r in selected_rules for c in (r.policy_citations or [])
            ):
                issues.append("Zero-payable rejection must cite verified financial or limit rules.")
    elif not rules.rule_results and (draft.rationale_rule_ids or verified_citations):
        issues.append("Unresolved policy cannot carry rule rationale or binding citations.")

    # A clause the policy search flagged as a possible exclusion is the reason for the question,
    # so it is always cited, whichever explanations the model picked.
    flagged = {clause for signal in rules.fraud_signals if signal.code == "possible_policy_exclusion"
               for clause in signal.evidence_ids or []}
    for rule in rules.rule_results:
        for citation in rule.policy_citations or []:
            if (citation.clause_id in flagged and citation.clause_id not in seen_clauses
                    and not _verify_citation(citation, scope, policy_clauses, historical_ids)):
                seen_clauses.add(citation.clause_id)
                verified_citations.append(citation)

    if _ungrounded_reasoning(draft, rules):
        issues.append("Draft reasoning contains unsupported or contradictory rationale.")

    issues.extend(_verify_amounts_and_outcome(intake, rules, draft))

    unique_issues = list(dict.fromkeys(issues))
    downgraded = bool(unique_issues)
    verified = not downgraded

    if downgraded:
        final_decision = Decision.NEEDS_MORE_INFORMATION
        final_approved = None
        final_breakdown = None
        final_review = True
        final_missing = list(rules.missing_information)
        if all(item.field != "verification" for item in final_missing):
            final_missing.append(
                MissingInformation(
                    field="verification",
                    reason="Adjudication draft failed verification: " + "; ".join(unique_issues),
                )
            )
        final_reasoning = (
            "Draft adjudication could not be verified and was safely downgraded to Needs More Information: "
            + "; ".join(unique_issues)
        )
        if not verified_citations:
            final_reasoning += " No verified policy citations are available."
    else:
        final_decision = rules.decision
        final_approved = rules.approved_amount
        final_breakdown = (
            FinancialBreakdown(
                deductible_amount=rules.financial_breakdown.deductible_amount,
                copay_amount=rules.financial_breakdown.copay_amount,
                excluded_amount=rules.financial_breakdown.excluded_amount,
                per_claim_cap_reduction=rules.financial_breakdown.per_claim_cap_reduction,
                annual_cap_reduction=rules.financial_breakdown.annual_cap_reduction,
            )
            if rules.financial_breakdown is not None
            else None
        )
        final_review = bool(
            rules.review_required or rules.fraud_signals or final_decision == Decision.NEEDS_MORE_INFORMATION
        )
        final_missing = list(rules.missing_information)
        final_reasoning = draft.reasoning
        if final_decision == Decision.NEEDS_MORE_INFORMATION and not verified_citations:
            final_reasoning += (
                " Policy citations are unavailable because an applicable policy or version has not been verified."
            )

    confidence = score_confidence(
        intake,
        rules,
        verified_citations,
        final_decision=final_decision,
        missing_information=final_missing,
        fraud_signals=rules.fraud_signals,
        hits=verified_hits,
        explanation_source=draft.explanation_source,
        downgraded=downgraded,
    )

    response_evidence = [
        RetrievedEvidence(
            evidence_id=hit.evidence_id,
            excerpt=hit.excerpt,
            source_document_id=hit.source_document_id,
            citation=hit.citation,
            relevance_score=hit.relevance_score,
        )
        for hit in verified_hits
    ]

    response = AdjudicationResponse(
        claim_id=intake.claim_id,
        decision=final_decision,
        reasoning=final_reasoning,
        policy_citations=verified_citations,
        claimed_amount=rules.claimed_amount,
        currency=rules.currency,
        confidence_basis=confidence.basis,
        review_required=final_review,
        approved_amount=final_approved,
        confidence_score=confidence.score,
        financial_breakdown=final_breakdown,
        evidence=response_evidence,
        rule_results=list(rules.rule_results),
        fraud_signals=list(rules.fraud_signals),
        missing_information=final_missing,
    )

    return VerificationResult(
        verified=verified,
        downgraded=downgraded,
        issues=unique_issues,
        confidence=confidence,
        response=response,
    )
