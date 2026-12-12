"""Reconcile facts from the form, narrative and documents into one set of claim facts.

Values that disagree or cannot be parsed become questions, never silent guesses.
"""

import json
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from ...schemas import ExtractedClaimEntities, MissingInformation
from ...schemas.claim import FactEvidence, IntakeAssessment

KB = Path(__file__).resolve().parents[3] / "knowledge_base"
LIST_FIELDS = {"symptoms", "policy_terms"}
MONEY_FIELDS = {"billed_amount", "prior_annual_payments", "preauth_amount"}
DATE_FIELDS = {"enrolled_on", "service_start", "service_end"}
# Free text where "Appendicitis" and "Acute appendicitis" describe the same thing.
DESCRIPTIVE_FIELDS = {"diagnosis", "procedure", "provider"}
EXACT_FIELDS = {"policy_id", "policy_version", "member_id"}
# The form has no input for these and they never set eligibility or payment (the pre-auth amount only
# raises a review flag), so reading one from a scan is not a reason to hold the claim.
ADVISORY_FIELDS = {"symptoms", "policy_terms", "preauth_amount"}
QUESTIONS = {
    "policy_id": "Which policy covers this claim?",
    "service_start": "On what date did the service begin (YYYY-MM-DD)?",
    "procedure": "Which treatment or service was billed?",
    "billed_amount": "What is the total billed amount?",
    "currency": "Which currency is the bill in?",
}
# Facts needed before any executable (machine-rule) policy can decide a claim.
RULE_QUESTIONS = {
    "active_member": "Was the member actively enrolled on the service date?",
    "enrolled_on": "On what date did enrollment begin?",
    "elective_cosmetic": "Was the service an elective cosmetic treatment?",
    "prior_annual_payments": "How much has this policy already paid for this member in the service year?",
}


def normalize(field, raw):
    """Turn the text of one fact into a typed value, or raise ValueError if it is unclear."""
    if field in LIST_FIELDS:
        return raw
    if field in DATE_FIELDS:
        # ISO dates and written month names are unambiguous. 14/06/2024 is too (day > 12),
        # but 03/04/2026 could be March or April, so it is rejected.
        numeric = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", raw.strip())
        if numeric:
            day, month, year = map(int, numeric.groups())
            if day <= 12 and day != month:
                raise ValueError("Ambiguous day/month order")
            return date(year, month, day)
        for pattern in ("%d %B %Y", "%d %b %Y", "%d-%b-%Y"):
            try:
                return datetime.strptime(raw, pattern).date()
            except ValueError:
                pass
        return date.fromisoformat(raw)
    if field in MONEY_FIELDS:
        if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?", raw):
            raise ValueError("Unrecognized monetary amount")
        raw = raw.replace(",", "")
    if field == "currency":
        raw = {"₹": "INR", "RS": "INR", "RS.": "INR", "€": "EUR"}.get(raw.strip().upper(), raw.strip().upper())
    value = ExtractedClaimEntities.model_validate({field: raw})
    return getattr(value, field)


def comparison_key(field, value):
    return value.casefold() if isinstance(value, str) and field not in EXACT_FIELDS else value


def merge_values(field, values: dict) -> dict:
    """Drop a description that is only a shorter form of another one."""
    if field not in DESCRIPTIVE_FIELDS:
        return values
    return {key: value for key, value in values.items() if not any(key != other and key in other for other in values)}


def executable_rules(policy_id, version, root: Path = KB) -> dict | None:
    """The machine rules of a policy version marked "executable" in the knowledge base, else None."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["policies"]:
        if (entry["policy_id"], entry["policy_version"]) == (policy_id, version):
            rules = json.loads((root / entry["rules"]).read_text(encoding="utf-8"))
            return rules if rules.get("executable") is True else None
    return None


def select_policy(facts, questions):
    """The one policy version whose dates cover the treatment, if there is exactly one."""
    if not facts.policy_id:
        return None
    manifest = json.loads((KB / "manifest.json").read_text())
    candidates = [p for p in manifest["policies"] if p["policy_id"] == facts.policy_id]
    dated = []
    for entry in candidates:
        if facts.policy_version and facts.policy_version != entry["policy_version"]:
            continue
        policy = json.loads((KB / entry["document"]).read_text())
        if not facts.service_start or not policy.get("effective_from") or not policy.get("effective_through"):
            continue
        if (
            date.fromisoformat(policy["effective_from"])
            <= facts.service_start
            <= (facts.service_end or facts.service_start)
            <= date.fromisoformat(policy["effective_through"])
        ):
            dated.append(entry["policy_version"])
    if not candidates:
        questions["policy_id"] = "Please identify a supported policy or supply the applicable policy wording."
    elif facts.service_start and len(dated) != 1:
        questions["policy_version"] = "Please provide policy wording and effective dates that cover the service period."
    return dated[0] if len(dated) == 1 else None


def _resolve_field(field: str, items: list[FactEvidence]):
    """Combine every mention of one fact. Returns (value, None) or (None, question to ask)."""
    label = field.replace("_", " ")
    values, confirmed = {}, set()
    for item in items:
        try:
            value = normalize(field, item.value)
        except ValueError:
            return None, f"Please confirm the exact {label} in a standard format."
        key = comparison_key(field, value)
        values.setdefault(key, value)
        if not item.uncertain:
            confirmed.add(key)
    values = merge_values(field, values)
    if field in DESCRIPTIVE_FIELDS:
        confirmed = {key for key in values if any(seen in key for seen in confirmed)}
    if field not in LIST_FIELDS and len(values) > 1:
        return None, f"Your documents give different values for the {label}. Which one is correct?"
    if confirmed != values.keys() and field not in ADVISORY_FIELDS:
        return None, f"Please confirm the uncertain {label} against the original record."
    return (list(values.values()) if field in LIST_FIELDS else next(iter(values.values()))), None


def _resolve_all(evidence: list[FactEvidence]):
    """The agreed facts, and a question for each fact that is unclear or disputed."""
    observations = defaultdict(list)
    for fact in evidence:
        observations[fact.field.value].append(fact)
    resolved, questions = {}, {}
    for field, items in observations.items():
        value, question = _resolve_field(field, items)
        if question:
            questions[field] = question
        else:
            resolved[field] = value
    start, end = resolved.get("service_start"), resolved.get("service_end")
    if start and end and end < start:
        del resolved["service_start"], resolved["service_end"]
        questions["service_end"] = "Please confirm both dates; the stated service end precedes its start."
    return ExtractedClaimEntities.model_validate(resolved), questions


def _add_required_questions(facts: ExtractedClaimEntities, version: str | None, questions: dict) -> None:
    """Ask for whatever the chosen policy needs to decide the claim and we do not have."""
    required = dict(QUESTIONS)
    machine_rules = executable_rules(facts.policy_id, version) if version else None
    if machine_rules:
        required.update(RULE_QUESTIONS)
        currency = next(
            (rule["parameters"]["currency"] for rule in machine_rules["rules"] if rule["kind"] == "member_share"), None
        )
        if facts.currency and currency and facts.currency != currency:
            questions["currency"] = f"Please supply the billed amount in the policy currency ({currency})."
    if facts.billed_amount == 0:
        questions["billed_amount"] = "Please confirm the positive amount being claimed."
    for field, question in required.items():
        if getattr(facts, field) is None:
            questions.setdefault(field, question)


def assess(claim_id: str, evidence: list[FactEvidence], issues: list[MissingInformation]) -> IntakeAssessment:
    """One set of claim facts, the policy version that applies, and the questions still open."""
    facts, questions = _resolve_all(evidence)
    version = select_policy(facts, questions)
    if any(field in questions for field in ("policy_version", "service_start", "service_end")):
        version = None
    _add_required_questions(facts, version, questions)
    return IntakeAssessment(
        claim_id=claim_id,
        entities=facts,
        applicable_policy_version=version,
        evidence=evidence,
        clarifications=issues + [MissingInformation(field=field, reason=reason) for field, reason in questions.items()],
    )
