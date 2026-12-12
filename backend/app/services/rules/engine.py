"""The decision itself: apply a policy's machine-readable rules to the claim facts.

Order: eligibility, coverage, exclusions, waiting period, then the money (Decimal only):
non-medical items, deductible, co-pay, per-claim cap, annual cap. No model is involved.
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
    """True if this policy version has rules the code can run."""
    try:
        return executable_rules(policy_id, version, root) is not None
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise PolicyDataError("Could not load verified policy rules") from exc


EXPECTED_PARAMETERS = {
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


def _citation(policy_id, version, clause) -> PolicyCitation:
    return PolicyCitation(
        policy_id=policy_id,
        policy_version=version,
        clause_id=clause["clause_id"],
        excerpt=clause["text"],
        page=clause.get("page"),
    )


def _read_policy_files(root, policy_id, version):
    """The policy wording and its rules file, as listed in the manifest."""

    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    entries = [
        p for p in read("manifest.json")["policies"] if (p["policy_id"], p["policy_version"]) == (policy_id, version)
    ]
    if not entries:
        raise UnsupportedTerms("Unknown policy version.")
    (entry,) = entries
    policy, rules = read(entry["document"]), read(entry["rules"])
    if any((record["policy_id"], record["policy_version"]) != (policy_id, version) for record in (policy, rules)):
        raise PolicyDataError("Policy and rules have different identities")
    return policy, rules


def _index_rules(policy_id, version, rules, clauses):
    """Group the rules by kind and attach the clause each one comes from."""
    by_kind = {}
    citations = {}
    for rule in rules["rules"]:
        kind = rule["kind"]
        clause = clauses[rule["clause_id"]]
        if kind in by_kind or rule["rule_id"] in citations:
            raise UnsupportedTerms("Unexpected or repeated rule.")
        by_kind[kind] = rule
        citations[rule["rule_id"]] = _citation(policy_id, version, clause)
    if set(by_kind) != set(EXPECTED_PARAMETERS):
        raise UnsupportedTerms("Unsupported mandatory rule set.")
    if any(set(by_kind[kind]["parameters"]) != fields for kind, fields in EXPECTED_PARAMETERS.items()):
        raise UnsupportedTerms("Unsupported mandatory rule parameters.")
    return by_kind, citations


def _check_values(params):
    """Amounts, rates and day counts must be complete and sensible for every covered service."""
    categories = set(params["coverage"]["covered_services"])
    share, limits = params["member_share"], params["limits"]
    days_by_service = params["wait"]["minimum_elapsed_days"]
    by_service = [share["deductible"], share["copay_fraction"], limits["per_claim"], days_by_service]
    if not categories or any(set(values) != categories for values in by_service):
        raise PolicyDataError("Missing or inconsistent service-specific policy parameters")
    for value in [*share["deductible"].values(), *limits["per_claim"].values(), limits["annual_per_member"]]:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0 or not _whole_paise(amount):
            raise PolicyDataError("Invalid monetary policy parameter")
    if any(not 0 <= Decimal(rate) <= 1 for rate in share["copay_fraction"].values()):
        raise PolicyDataError("Invalid policy copay fraction")
    if any(type(days) is not int or days < 0 for days in days_by_service.values()):
        raise PolicyDataError("Invalid policy waiting period")


def _check_supported_mechanics(params):
    """The engine implements one order of calculation; a policy asking for another is not guessed."""
    decision, eligibility, limits = params["decision"], params["eligibility"], params["limits"]
    unsupported = (
        decision["unresolved_payable"] is not None
        or Decimal(decision["denied_payable"]) != 0
        or decision["payment_order"] != ["deductible", "copay", "per_claim_cap", "remaining_annual_cap"]
        or decision["precedence"]
        != ["resolve_applicability", "verified_disqualifier", "require_payment_facts", "calculate_payment"]
        or params["exclusion"] != {"elective_cosmetic": True, "effect": "exclude", "overrides": "coverage"}
        or params["coverage"]["confirmed_other"] != "excluded"
        or eligibility["active_member"] is not True
        or eligibility["service_on_or_after_enrollment"] is not True
        or limits["prior_payments_required"] is not True
        or limits["period"] != "calendar_year"
        or params["member_share"]["copay_rounding"] != ROUND_HALF_UP
        or params["member_share"]["minor_unit"] != "0.01"
    )
    if unsupported:
        raise UnsupportedTerms("Unsupported policy mechanics.")


def _listed_clause_citations(policy_id, version, listed, clauses):
    """A citation for each specific exclusion clause."""
    citations = {}
    for entry in listed:
        clause = clauses[entry["clause_id"]]
        if not entry["terms"] or not all(isinstance(t, str) and t.strip() for t in entry["terms"]):
            raise PolicyDataError("Listed exclusion without search terms")
        citations[clause["clause_id"]] = _citation(policy_id, version, clause)
    return citations


def _load_rules(root, policy_id, version):
    """Load and validate one policy: rules by kind, their citations, and the listed-exclusion clauses."""
    try:
        policy, rules = _read_policy_files(root, policy_id, version)
        clauses = {c["clause_id"]: c for c in policy["clauses"]}
        if len(clauses) != len(policy["clauses"]):
            raise PolicyDataError("Ambiguous policy clause IDs")
        by_kind, citations = _index_rules(policy_id, version, rules, clauses)
        params = {kind: rule["parameters"] for kind, rule in by_kind.items()}
        _check_values(params)
        _check_supported_mechanics(params)
        clause_citations = _listed_clause_citations(
            policy_id, version, params["listed_exclusions"]["exclusions"], clauses
        )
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
    """Flag sources that give different values for the same important fact."""
    signals = []
    for field in (
        "billed_amount",
        "service_start",
        "service_end",
        "diagnosis",
        "procedure",
        "patient_name",
        "member_id",
    ):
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
            signals.append(
                FraudSignal(
                    code=f"conflicting_{field}",
                    evidence_ids=ids,
                    description=f"Sources report different {field.replace('_', ' ')} values.",
                )
            )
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


class _Assessment:
    """The result being built for one claim, plus what each rule step needs to add to it."""

    def __init__(self, intake: IntakeAssessment):
        """Start from "Needs More Information" until the rules say otherwise."""
        facts = intake.entities
        self.intake, self.facts = intake, facts
        self.signals = _review_signals(intake.evidence)
        self.issues = {q.field: q for q in intake.clarifications}
        self.result = RuleAssessment(
            claim_id=intake.claim_id,
            decision=Decision.NEEDS_MORE_INFORMATION,
            reasoning="We cannot decide this claim yet because some information is missing or unclear.",
            claimed_amount=facts.billed_amount,
            currency=facts.currency,
            review_required=True,
            missing_information=list(self.issues.values()),
            fraud_signals=self.signals,
        )
        self.denied: list[str] = []
        self.rules: dict = {}
        self.citations: dict = {}
        self.clause_citations: dict = {}

    def terms(self, kind):
        return self.rules[kind]["parameters"]

    def ask(self, field, question):
        """Add a question once per field."""
        if field not in self.issues:
            self.issues[field] = MissingInformation(field=field, reason=question)
            self.result.missing_information.append(self.issues[field])

    def record(self, kind, status, explanation, citations=None):
        """Add one rule result with its policy clause."""
        rule_id = self.rules[kind]["rule_id"]
        self.result.rule_results.append(
            RuleEvaluationResult(
                rule_id=rule_id,
                result=status,
                explanation=explanation,
                policy_citations=citations or [self.citations[rule_id]],
            )
        )

    def check(self, kind, passed, explanation, citations=None):
        """Record a yes/no/unknown rule; a definite "no" disqualifies the claim."""
        status = "unknown" if passed is None else "pass" if passed else "fail"
        self.record(kind, status, explanation, citations)
        if passed is False:
            self.denied.append(explanation)


def _load_applicable_rules(claim: _Assessment, knowledge_base: Path) -> bool:
    """Find the one policy version that covers this claim. False means we have to ask."""
    facts = claim.facts
    version = claim.intake.applicable_policy_version or facts.policy_version
    if (
        not version
        or not facts.service_start
        or (facts.policy_version and facts.policy_version != version)
        or not _is_executable(knowledge_base, facts.policy_id, version)
    ):
        if not claim.result.missing_information:
            claim.ask("policy_version", "Please supply an applicable policy version with supported rules.")
        return False
    try:
        claim.rules, claim.citations, claim.clause_citations = _load_rules(knowledge_base, facts.policy_id, version)
    except UnsupportedTerms as exc:
        claim.ask("policy_version", f"{exc} Please supply supported policy terms.")
        return False
    return True


def _outside_policy_dates(claim: _Assessment) -> bool:
    """True if the treatment falls outside the policy period."""
    eligibility, facts = claim.terms("eligibility"), claim.facts
    return facts.service_start < date.fromisoformat(eligibility["effective_from"]) or (
        facts.service_end or facts.service_start
    ) > date.fromisoformat(eligibility["effective_through"])


def _check_eligibility(claim: _Assessment, outside: bool):
    """Was the member covered on the treatment date?"""
    facts = claim.facts
    before_enrollment = facts.enrolled_on is not None and facts.service_start < facts.enrolled_on
    eligible = None if facts.active_member is None or facts.enrolled_on is None else True
    if outside or facts.active_member is False or before_enrollment:
        eligible = False
    claim.check(
        "eligibility",
        eligible,
        {
            True: "The member was covered on the treatment date.",
            False: "This claim is not payable because the member was not covered on the treatment date.",
            None: "We need to confirm the member was covered on the treatment date.",
        }[eligible],
    )


def _check_coverage(claim: _Assessment) -> str:
    """Return the service category (e.g. inpatient), or "" when it is not confirmed."""
    covered = claim.terms("coverage")["covered_services"]
    procedure = (claim.facts.procedure or "").strip().casefold()
    claim_type = (claim.facts.claim_type or "").strip().casefold()
    # Either field may state the category. A clinical procedure name alone does not
    # establish an inpatient or emergency setting.
    categories = {procedure, claim_type} & {*covered, "other"}
    service = next(iter(categories)) if len(categories) == 1 else ""
    status = True if service in covered else False if service == "other" else None
    claim.check(
        "coverage",
        status,
        {
            True: "This type of treatment is covered.",
            False: "This claim is not payable because the policy covers only hospital admission and emergency care.",
            None: "We could not tell whether this was a hospital admission or an emergency.",
        }[status],
    )
    if status is None:
        claim.ask("procedure", "Was this inpatient, emergency, or a confirmed other service?")
    return service


def _check_cosmetic_exclusion(claim: _Assessment):
    """Cosmetic treatment done by choice is not covered."""
    cosmetic = claim.facts.elective_cosmetic
    claim.check(
        "exclusion",
        None if cosmetic is None else not cosmetic,
        {
            True: "This claim is not payable because the policy does not cover cosmetic treatment done by choice.",
            False: "This was not reported as cosmetic treatment.",
            None: "We need to know whether this was cosmetic treatment done by choice.",
        }[cosmetic],
    )


def _exclusion_question(clause_id: str, possible_exclusions: Sequence[ExclusionVerdict]) -> str:
    """Used as both the rule's explanation and the question asked, so the reasoning says it once."""
    quote = next(v.claim_quote for v in possible_exclusions if v.clause_id == clause_id)
    return f'Policy clause {clause_id} may exclude this treatment ("{quote}"). Please confirm whether it applies.'


def _check_listed_exclusions(claim: _Assessment, possible_exclusions: Sequence[ExclusionVerdict]) -> list[str]:
    """Reject on a listed term. Return clauses that only the search and model point to.

    Those are never enough to reject; they become a question for a person.
    """
    literal = _listed_exclusion(claim.terms("listed_exclusions")["exclusions"], claim.facts)
    if literal:
        clause_id, term = literal
        claim.check(
            "listed_exclusions",
            False,
            f"This claim is not payable because the policy does not cover '{term}' (clause {clause_id}).",
            [claim.clause_citations[clause_id]],
        )
        return []
    flagged = list(
        dict.fromkeys(
            v.clause_id
            for v in possible_exclusions
            if v.verdict in ("applies", "unclear") and v.clause_id in claim.clause_citations
        )
    )
    if flagged:
        claim.record(
            "listed_exclusions",
            "unknown",
            " ".join(_exclusion_question(c, possible_exclusions) for c in flagged),
            [claim.clause_citations[c] for c in flagged],
        )
    elif not claim.facts.procedure:
        claim.record(
            "listed_exclusions", "unknown", "We cannot check the excluded list until the treatment is confirmed."
        )
    else:
        claim.record("listed_exclusions", "pass", "This treatment is not on the list of things the policy excludes.")
    return flagged


def _check_waiting_period(claim: _Assessment, service: str):
    """Has the member waited long enough since joining?"""
    facts = claim.facts
    days = claim.terms("wait")["minimum_elapsed_days"].get(service)
    elapsed = (facts.service_start - facts.enrolled_on).days if facts.enrolled_on else None
    waited = None if days is None or elapsed is None else elapsed >= days
    if waited is None:
        sentence = "We could not check the waiting period."
    elif waited:
        sentence = f"The waiting period is complete: {elapsed} days since joining, {days} needed."
    else:
        sentence = (
            f"This claim is not payable because treatment was {elapsed} days after joining, "
            f"and the policy needs a wait of {days} days."
        )
    claim.check("wait", waited, sentence)


def _reject(claim: _Assessment) -> RuleAssessment:
    """A rule disqualified the claim: nothing is payable."""
    result = claim.result
    result.decision = Decision.REJECT
    result.approved_amount = Decimal("0.00")
    result.reasoning = " ".join(claim.denied)
    result.review_required = bool(claim.signals)
    claim.record("decision", "fail", "So nothing will be paid.")
    return result


def _ask_about_flagged_clauses(claim: _Assessment, flagged: list[str], possible_exclusions: Sequence[ExclusionVerdict]):
    """Turn exclusions found only by search into questions for a person."""
    if not flagged:
        return
    for clause_id in flagged:
        claim.ask(f"exclusion_{clause_id}", _exclusion_question(clause_id, possible_exclusions))
    claim.result.fraud_signals.append(
        FraudSignal(
            code="possible_policy_exclusion",
            evidence_ids=flagged,
            description=f"Possible policy exclusion {', '.join(flagged)} found by policy search.",
        )
    )


def _ask_for_payment_facts(claim: _Assessment):
    """Ask for anything the calculation needs and does not have."""
    facts = claim.facts
    currency = claim.terms("member_share")["currency"]
    if not _whole_paise(facts.billed_amount) or facts.billed_amount == 0:
        claim.ask("billed_amount", "Please confirm the total bill amount.")
    if not _whole_paise(facts.prior_annual_payments):
        claim.ask("prior_annual_payments", "Please confirm how much was already paid this year.")
    if facts.currency != currency:
        claim.ask("currency", f"Please confirm the bill in {currency}.")
    for field in ("active_member", "enrolled_on", "elective_cosmetic"):
        if getattr(facts, field) is None:
            claim.ask(field, f"Please confirm {field.replace('_', ' ')}.")


def _defer_payment(claim: _Assessment) -> RuleAssessment:
    """Questions remain, so no amount is calculated."""
    claim.record("member_share", "unknown", "The amount will be worked out once this is cleared up.")
    claim.record("limits", "unknown", "The amount will be worked out once this is cleared up.")
    claim.record("decision", "unknown", claim.result.reasoning)
    return claim.result


def _non_medical_items(claim: _Assessment) -> tuple[list, Decimal]:
    """The bill lines the policy never pays for."""
    keywords = claim.terms("non_medical")["excluded_keywords"]
    items = [item for item in claim.intake.line_items if any(word in item.description.casefold() for word in keywords)]
    total = sum((item.amount for item in items), Decimal(0))
    if total > claim.facts.billed_amount or not _whole_paise(total):
        # Items that exceed the bill cannot be trusted; the fraud check reports the mismatch.
        return [], Decimal(0)
    return items, total


def _calculate_payment(claim: _Assessment, service: str) -> RuleAssessment:
    """bill - non-medical - deductible - co-pay, then the per-claim and annual caps."""
    share, limits = claim.terms("member_share"), claim.terms("limits")
    bill = claim.facts.billed_amount
    non_medical, excluded = _non_medical_items(claim)
    eligible_bill = bill - excluded
    deductible = min(eligible_bill, Decimal(share["deductible"][service]))
    balance = eligible_bill - deductible
    copay = (balance * Decimal(share["copay_fraction"][service])).quantize(
        Decimal(share["minor_unit"]), rounding=ROUND_HALF_UP
    )
    after_share = balance - copay
    capped = min(after_share, Decimal(limits["per_claim"][service]))
    remaining = max(Decimal(0), Decimal(limits["annual_per_member"]) - claim.facts.prior_annual_payments)
    payable = min(capped, remaining)

    result = claim.result
    result.approved_amount = payable
    result.financial_breakdown = PaymentBreakdown(
        deductible_amount=deductible,
        copay_amount=copay,
        excluded_amount=excluded,
        per_claim_cap_reduction=after_share - capped,
        annual_cap_reduction=capped - payable,
        remaining_before_claim=remaining,
    )
    if payable == bill:
        result.decision = Decision.APPROVE
    elif payable == 0:
        result.decision = Decision.REJECT
    else:
        result.decision = Decision.PARTIALLY_APPROVE
    money = claim.facts.currency
    if payable == bill:
        result.reasoning = f"The full bill of {money} {bill:.2f} will be paid."
    elif payable == 0:
        result.reasoning = "Nothing will be paid: no amount is left after the policy deductions and limits."
    else:
        result.reasoning = f"{money} {payable:.2f} of the {money} {bill:.2f} bill will be paid."
    result.review_required = bool(claim.signals)
    if non_medical:
        listed = ", ".join(f"{item.description} {item.amount:.2f}" for item in non_medical)
        claim.record(
            "non_medical",
            "pass",
            f"The policy does not pay for non-medical items, so {excluded:.2f} was removed: {listed}.",
        )
    claim.record(
        "member_share",
        "pass",
        f"Your own share is a fixed deductible of {deductible:.2f} and then a co-pay of {copay:.2f}.",
    )
    claim.record(
        "limits", "pass", f"The per-claim limit allows {capped:.2f}, and {remaining:.2f} is left of the yearly limit."
    )
    claim.record("decision", "pass", result.reasoning)
    return result


def evaluate_rules(
    intake: IntakeAssessment, *, knowledge_base: Path = KB, possible_exclusions: Sequence[ExclusionVerdict] = ()
) -> RuleAssessment:
    """Run every rule in order and return the decision, amounts and questions."""
    claim = _Assessment(intake)
    if not _load_applicable_rules(claim, knowledge_base):
        return claim.result
    outside = _outside_policy_dates(claim)
    if not intake.applicable_policy_version and not (claim.facts.policy_version and outside):
        claim.ask("policy_version", "Please resolve the policy version for these service dates.")
        return claim.result

    _check_eligibility(claim, outside)
    service = _check_coverage(claim)
    _check_cosmetic_exclusion(claim)
    flagged = _check_listed_exclusions(claim, possible_exclusions)
    _check_waiting_period(claim, service)
    if claim.denied:
        return _reject(claim)

    _ask_about_flagged_clauses(claim, flagged, possible_exclusions)
    _ask_for_payment_facts(claim)
    if claim.issues:
        return _defer_payment(claim)
    return _calculate_payment(claim, service)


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
