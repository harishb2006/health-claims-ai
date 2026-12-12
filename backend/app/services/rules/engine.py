"""Decide a claim from the binding machine rules of an executable policy in the knowledge base.

Decimal arithmetic in the policy's order: non-medical items, deductible, copay, caps.
"""
import json
import re
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from ...schemas import Decision, FraudSignal, MissingInformation, PolicyCitation, RuleEvaluationResult
from ...schemas.claim import IntakeAssessment
from ...schemas.evidence import ExclusionVerdict
from ...schemas.rules import PaymentBreakdown, RuleAssessment
from .facts import KB, comparison_key, executable_rules, merge_values, normalize


FINANCIAL_KINDS = {"non_medical", "member_share", "limits", "decision"}


class PolicyDataError(RuntimeError):
    """A binding rule or its source cannot be loaded or verified."""


class UnsupportedTerms(ValueError):
    """This version uses a rule or payment order outside the implemented scope."""


def _is_executable(root, policy_id, version):
    try:
        return executable_rules(policy_id, version, root) is not None
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise PolicyDataError("Could not load verified policy rules") from exc


def _load_rules(root, policy_id, version):
    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    try:
        entries = [p for p in read("manifest.json")["policies"]
                   if (p["policy_id"], p["policy_version"]) == (policy_id, version)]
        if not entries:
            raise UnsupportedTerms("Unknown policy version.")
        entry, = entries
        policy, rules = read(entry["document"]), read(entry["rules"])
        if any((record["policy_id"], record["policy_version"]) != (policy_id, version)
               for record in (policy, rules)):
            raise PolicyDataError("Policy and rules have different identities")
        clauses = {c["clause_id"]: c for c in policy["clauses"]}
        if len(clauses) != len(policy["clauses"]):
            raise PolicyDataError("Ambiguous policy clause IDs")
        by_kind = {}
        citations = {}
        for rule in rules["rules"]:
            kind = rule["kind"]
            clause = clauses[rule["clause_id"]]
            if kind in by_kind or rule["rule_id"] in citations:
                raise UnsupportedTerms("Unexpected or repeated rule.")
            by_kind[kind] = rule
            citations[rule["rule_id"]] = PolicyCitation(
                policy_id=policy_id, policy_version=version, clause_id=clause["clause_id"],
                excerpt=clause["text"], page=clause.get("page"))
        expected_parameters = {
            "eligibility": {"active_member", "effective_from", "effective_through", "service_on_or_after_enrollment"},
            "coverage": {"covered_services", "confirmed_other"},
            "exclusion": {"elective_cosmetic", "effect", "overrides"},
            "wait": {"minimum_elapsed_days"},
            "member_share": {"currency", "deductible", "copay_fraction", "copay_rounding", "minor_unit"},
            "limits": {"per_claim", "annual_per_member", "period", "prior_payments_required"},
            "decision": {"precedence", "payment_order", "unresolved_payable", "denied_payable"},
            "non_medical": {"excluded_keywords"},
            "listed_exclusions": {"exclusions"},
        }
        if set(by_kind) != set(expected_parameters):
            raise UnsupportedTerms("Unsupported mandatory rule set.")
        params = {kind: rule["parameters"] for kind, rule in by_kind.items()}
        if any(set(params[k]) != fields for k, fields in expected_parameters.items()):
            raise UnsupportedTerms("Unsupported mandatory rule parameters.")
        categories = set(params["coverage"]["covered_services"])
        share, limits = params["member_share"], params["limits"]
        by_service = [share["deductible"], share["copay_fraction"], limits["per_claim"],
                      params["wait"]["minimum_elapsed_days"]]
        if not categories or any(set(values) != categories for values in by_service):
            raise PolicyDataError("Missing or inconsistent service-specific policy parameters")
        for value in [*share["deductible"].values(), *limits["per_claim"].values(), limits["annual_per_member"]]:
            amount = Decimal(value)
            if not amount.is_finite() or amount < 0 or not _whole_paise(amount):
                raise PolicyDataError("Invalid monetary policy parameter")
        if any(not 0 <= Decimal(rate) <= 1 for rate in share["copay_fraction"].values()):
            raise PolicyDataError("Invalid policy copay fraction")
        if any(type(days) is not int or days < 0 for days in params["wait"]["minimum_elapsed_days"].values()):
            raise PolicyDataError("Invalid policy waiting period")
        if (params["decision"]["unresolved_payable"] is not None or Decimal(params["decision"]["denied_payable"]) != 0
                or params["decision"]["payment_order"] != ["deductible", "copay", "per_claim_cap", "remaining_annual_cap"]
                or params["decision"]["precedence"] != ["resolve_applicability", "verified_disqualifier",
                                                        "require_payment_facts", "calculate_payment"]
                or params["exclusion"] != {"elective_cosmetic": True, "effect": "exclude", "overrides": "coverage"}
                or params["coverage"]["confirmed_other"] != "excluded"
                or params["eligibility"]["active_member"] is not True
                or params["eligibility"]["service_on_or_after_enrollment"] is not True
                or params["limits"]["prior_payments_required"] is not True
                or params["limits"]["period"] != "calendar_year"
                or params["member_share"]["copay_rounding"] != ROUND_HALF_UP
                or params["member_share"]["minor_unit"] != "0.01"):
            raise UnsupportedTerms("Unsupported policy mechanics.")
        clause_citations = {}
        for listed in params["listed_exclusions"]["exclusions"]:
            clause = clauses[listed["clause_id"]]
            if not listed["terms"] or not all(isinstance(t, str) and t.strip() for t in listed["terms"]):
                raise PolicyDataError("Listed exclusion without search terms")
            clause_citations[clause["clause_id"]] = PolicyCitation(
                policy_id=policy_id, policy_version=version, clause_id=clause["clause_id"],
                excerpt=clause["text"], page=clause.get("page"))
        ratio = Decimal(rules["review"]["bill_over_preauth_ratio"])
        if not ratio.is_finite() or ratio < 1:
            raise PolicyDataError("Invalid pre-authorisation review ratio")
        for key in ("effective_from", "effective_through"):
            if params["eligibility"][key] != policy[key]:
                raise PolicyDataError("Policy dates and rule dates disagree")
        return by_kind, citations, clause_citations
    except UnsupportedTerms:
        raise
    except (OSError, KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise PolicyDataError("Could not load verified policy rules") from exc


def _review_signals(evidence):
    signals = []
    for field in ("billed_amount", "service_start", "service_end", "diagnosis", "procedure",
                  "patient_name", "member_id"):
        values = {}
        ids = []
        for index, item in enumerate(evidence):
            # Scanned (uncertain) values count too: two patient names on the scans must reach a reviewer.
            if item.field != field:
                continue
            try:
                value = normalize(field, item.value)
            except ValueError:
                continue
            values[comparison_key(field, value)] = value
            ids.append(f"evidence[{index}]")
        if len(merge_values(field, values)) > 1:
            signals.append(FraudSignal(code=f"conflicting_{field}", evidence_ids=ids,
                                       description=f"Sources report different {field.replace('_', ' ')} values."))
    return signals


def _whole_paise(amount):
    # Bound arithmetic to the exact precision supported for this demo.
    return amount is not None and amount < Decimal("1e18") and amount == amount.quantize(Decimal("0.01"))


def _listed_exclusion(listed, facts):
    """The first listed exclusion whose term appears as a whole word in the procedure or diagnosis."""
    text = f"{facts.procedure or ''} {facts.diagnosis or ''}".casefold()
    for entry in listed:
        for term in entry["terms"]:
            if re.search(rf"\b{re.escape(term.casefold())}\b", text):
                return entry["clause_id"], term
    return None


def evaluate_rules(intake: IntakeAssessment, *, knowledge_base: Path = KB,
                   possible_exclusions: Sequence[ExclusionVerdict] = ()) -> RuleAssessment:
    facts = intake.entities
    signals = _review_signals(intake.evidence)
    issues = {q.field: q for q in intake.clarifications}
    result = RuleAssessment(claim_id=intake.claim_id, decision=Decision.NEEDS_MORE_INFORMATION,
                            reasoning="Policy applicability or material claim facts require clarification.",
                            claimed_amount=facts.billed_amount, currency=facts.currency, review_required=True,
                            missing_information=list(issues.values()), fraud_signals=signals)

    def ask(field, question):
        if field not in issues:
            issues[field] = MissingInformation(field=field, reason=question)
            result.missing_information.append(issues[field])

    version = intake.applicable_policy_version or facts.policy_version
    if (not version or not facts.service_start or (facts.policy_version and facts.policy_version != version)
            or not _is_executable(knowledge_base, facts.policy_id, version)):
        if not result.missing_information:
            ask("policy_version", "Please supply an applicable policy version with supported rules.")
        return result
    try:
        rules, citations, clause_citations = _load_rules(knowledge_base, facts.policy_id, version)
    except UnsupportedTerms as exc:
        ask("policy_version", f"{exc} Please supply supported policy terms.")
        return result

    def record(kind, status, explanation, citation=None):
        rule_id = rules[kind]["rule_id"]
        result.rule_results.append(RuleEvaluationResult(rule_id=rule_id, result=status,
                                   explanation=explanation, policy_citations=[citation or citations[rule_id]]))

    terms = {kind: rule["parameters"] for kind, rule in rules.items()}
    eligibility = terms["eligibility"]
    outside = (facts.service_start < date.fromisoformat(eligibility["effective_from"])
               or (facts.service_end or facts.service_start) > date.fromisoformat(eligibility["effective_through"]))
    if not intake.applicable_policy_version and not (facts.policy_version and outside):
        ask("policy_version", "Please resolve the policy version for these service dates.")
        return result

    denied = []
    def check(kind, passed, explanation):
        record(kind, "unknown" if passed is None else "pass" if passed else "fail", explanation)
        if passed is False:
            denied.append(explanation)

    before_enrollment = facts.enrolled_on is not None and facts.service_start < facts.enrolled_on
    eligible = None if facts.active_member is None or facts.enrolled_on is None else True
    if outside or facts.active_member is False or before_enrollment:
        eligible = False
    check("eligibility", eligible, {True: "Active membership and service dates meet the policy terms.",
                                   False: "Membership or service dates fall outside eligibility terms.",
                                   None: "Membership or enrollment date requires confirmation."}[eligible])

    covered = terms["coverage"]["covered_services"]
    service = (facts.procedure or "").strip().casefold()
    # Either field may contain the explicit category; clinical procedure names
    # do not establish an inpatient or emergency setting on their own.
    categories = {service, (facts.claim_type or "").strip().casefold()} & {*covered, "other"}
    service = next(iter(categories)) if len(categories) == 1 else ""
    covered_status = True if service in covered else False if service == "other" else None
    check("coverage", covered_status, {True: "Service category is covered.", False: "Confirmed category is excluded.",
                                      None: "Service category is unconfirmed."}[covered_status])
    if covered_status is None:
        ask("procedure", "Was this inpatient, emergency, or a confirmed other service?")
    cosmetic = facts.elective_cosmetic
    check("exclusion", None if cosmetic is None else not cosmetic,
          {True: "Elective cosmetic treatment is excluded.", False: "No elective cosmetic exclusion reported.",
           None: "Elective cosmetic status is unknown."}[cosmetic])
    # Specific exclusions: a listed term in the procedure or diagnosis is a verified disqualifier.
    # A clause that only the policy search and the model point to is never enough to reject;
    # it is sent to a person as a question (see below).
    listed = terms["listed_exclusions"]["exclusions"]
    literal = _listed_exclusion(listed, facts)
    flagged = [] if literal else list(dict.fromkeys(
        v.clause_id for v in possible_exclusions if v.verdict in ("applies", "unclear") and v.clause_id in clause_citations))
    if literal:
        clause_id, term = literal
        check("listed_exclusions", False, f"'{term}' is excluded by clause {clause_id}.")
        result.rule_results[-1].policy_citations = [clause_citations[clause_id]]
    elif flagged:
        record("listed_exclusions", "unknown",
               f"Policy search found exclusion clause {', '.join(flagged)} that may apply; a reviewer must confirm.",
               clause_citations[flagged[0]])
        result.rule_results[-1].policy_citations = [clause_citations[c] for c in flagged]
    else:
        record("listed_exclusions", "pass", "No specific exclusion matches the procedure or diagnosis.")
    days = terms["wait"]["minimum_elapsed_days"].get(service)
    elapsed = (facts.service_start - facts.enrolled_on).days if facts.enrolled_on else None
    waited = None if days is None or elapsed is None else elapsed >= days
    check("wait", waited, "Waiting period cannot be verified." if waited is None else
          f"{elapsed} calendar days elapsed against a {days}-day minimum.")

    if denied:
        result.decision = Decision.REJECT
        result.approved_amount = Decimal("0.00")
        result.reasoning = " ".join(denied)
        result.review_required = bool(signals)
        record("decision", "fail", "A verified disqualifier independently determines zero payable.")
        return result

    for clause_id in flagged:
        quote = next(v.claim_quote for v in possible_exclusions if v.clause_id == clause_id)
        ask(f"exclusion_{clause_id}", f"Policy clause {clause_id} may exclude this treatment (\"{quote}\"). "
                                      "Please confirm whether it applies.")
    if flagged:
        result.fraud_signals.append(FraudSignal(code="possible_policy_exclusion", evidence_ids=flagged,
                                                description=f"Possible policy exclusion {', '.join(flagged)} found by policy search."))
    share, limits = terms["member_share"], terms["limits"]
    bill, prior = facts.billed_amount, facts.prior_annual_payments
    if not _whole_paise(bill) or bill == 0:
        ask("billed_amount", "Please confirm a positive bill in whole minor units within the supported range.")
    if not _whole_paise(prior):
        ask("prior_annual_payments", "Please confirm prior annual payments in whole minor units.")
    if facts.currency != share["currency"]:
        ask("currency", f"Please confirm the bill in {share['currency']}.")
    for field in ("active_member", "enrolled_on", "elective_cosmetic"):
        if getattr(facts, field) is None:
            ask(field, f"Please confirm {field.replace('_', ' ')}.")
    if issues:
        record("member_share", "unknown", "Payment deferred pending clarification.")
        record("limits", "unknown", "Final capped payment cannot be established.")
        record("decision", "unknown", result.reasoning)
        return result

    keywords = terms["non_medical"]["excluded_keywords"]
    non_medical = [item for item in intake.line_items
                   if any(word in item.description.casefold() for word in keywords)]
    excluded = sum((item.amount for item in non_medical), Decimal(0))
    if excluded > bill or not _whole_paise(excluded):
        # Items that exceed the bill cannot be trusted; the fraud check reports the mismatch.
        non_medical, excluded = [], Decimal(0)
    eligible_bill = bill - excluded
    deductible = min(eligible_bill, Decimal(share["deductible"][service]))
    balance = eligible_bill - deductible
    copay = (balance * Decimal(share["copay_fraction"][service])).quantize(
        Decimal(share["minor_unit"]), rounding=ROUND_HALF_UP)
    after_share = balance - copay
    capped = min(after_share, Decimal(limits["per_claim"][service]))
    remaining = max(Decimal(0), Decimal(limits["annual_per_member"]) - prior)
    payable = min(capped, remaining)
    result.approved_amount = payable
    result.financial_breakdown = PaymentBreakdown(deductible_amount=deductible, copay_amount=copay,
        excluded_amount=excluded, per_claim_cap_reduction=after_share - capped,
        annual_cap_reduction=capped - payable, remaining_before_claim=remaining)
    result.decision = Decision.APPROVE if payable == bill else Decision.REJECT if payable == 0 else Decision.PARTIALLY_APPROVE
    result.reasoning = f"Policy member share and limits leave {payable:.2f} {facts.currency} payable on {bill:.2f} billed."
    result.review_required = bool(signals)
    if non_medical:
        listed = ", ".join(f"{item.description} {item.amount:.2f}" for item in non_medical)
        record("non_medical", "pass", f"Removed non-medical items of {excluded:.2f}: {listed}.")
    record("member_share", "pass", f"Applied deductible {deductible:.2f} then copay {copay:.2f}.")
    record("limits", "pass", f"Per-claim limit leaves {capped:.2f}; annual balance is {remaining:.2f}.")
    record("decision", "pass", result.reasoning)
    return result


def rule_ids_of_kind(knowledge_base: Path, intake: IntakeAssessment, kinds: set[str]) -> set[str]:
    """IDs of the applicable policy's rules of the given kinds (used to group results for display)."""
    facts = intake.entities
    version = intake.applicable_policy_version or facts.policy_version
    if not version or not _is_executable(knowledge_base, facts.policy_id, version):
        return set()
    try:
        rules, _, _ = _load_rules(knowledge_base, facts.policy_id, version)
    except UnsupportedTerms:
        return set()
    return {rule["rule_id"] for kind, rule in rules.items() if kind in kinds}


def preauth_review_ratio(knowledge_base: Path, intake: IntakeAssessment) -> Decimal | None:
    """How far a final bill may exceed the pre-authorisation before a person should review it."""
    version = intake.applicable_policy_version or intake.entities.policy_version
    if not version or not _is_executable(knowledge_base, intake.entities.policy_id, version):
        return None
    rules = executable_rules(intake.entities.policy_id, version, knowledge_base)
    try:
        return Decimal(rules["review"]["bill_over_preauth_ratio"])
    except (KeyError, TypeError, InvalidOperation) as exc:
        raise PolicyDataError("Could not load the pre-authorisation review ratio") from exc


def listed_exclusion_clause_ids(knowledge_base: Path, intake: IntakeAssessment) -> set[str]:
    """Clause IDs of the policy's specific exclusions; the RAG exclusion screen only judges these."""
    facts = intake.entities
    version = intake.applicable_policy_version or facts.policy_version
    if not version or not _is_executable(knowledge_base, facts.policy_id, version):
        return set()
    try:
        _, _, clause_citations = _load_rules(knowledge_base, facts.policy_id, version)
    except UnsupportedTerms:
        return set()
    return set(clause_citations)
