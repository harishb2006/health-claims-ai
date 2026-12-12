"""Step 7, the Fraud Agent: signals for a human reviewer. A signal never rejects a claim.

Two kinds, labelled in the step details: rule checks in plain Python (bill far above the
pre-authorisation, totals that do not add up, repeated lines, sources that disagree) and one model call
that reads the whole claim like a medical reviewer. A model finding is kept only if it quotes the claim.
"""

from collections import Counter
from decimal import Decimal

from ...schemas import FraudSignal
from ...services.llm.clinical_review import ReviewError, claim_text, review_claim
from ...services.rules.engine import preauth_review_ratio
from ...services.rules.facts import executable_rules
from .base import document_label, result

KEY = "fraud_check"
LABEL = "Fraud Agent"
FORM_FIELDS = ("patient_name", "provider", "claim_type", "procedure", "diagnosis", "service_start", "service_end")


def claim_evidence(claim, intake, pages) -> str:
    """The form facts and every readable document, or "" when there is no document text."""
    documents = [
        (document_label(claim, doc_id), "\n".join(page.text for page in doc_pages))
        for doc_id, doc_pages in pages.items()
        if any(page.text.strip() for page in doc_pages)
    ]
    if not documents:
        return ""
    facts = intake.entities.model_dump(mode="json", exclude_none=True)
    form = [f"{field.replace('_', ' ').capitalize()}: {facts[field]}" for field in FORM_FIELDS if field in facts]
    return claim_text(form, documents)


def _rule_signals(intake, knowledge_base) -> list[FraudSignal]:
    """The checks that need no model."""
    facts, items = intake.entities, intake.line_items
    signals = []

    def flag(code, description):
        signals.append(FraudSignal(code=code, description=description))

    ratio = preauth_review_ratio(knowledge_base, intake)
    if ratio and facts.billed_amount and facts.preauth_amount and facts.billed_amount > facts.preauth_amount * ratio:
        flag(
            "bill_exceeds_preauth",
            f"Final bill {facts.billed_amount:.2f} is more than {(ratio - 1) * 100:.0f}% "
            f"above the pre-authorised {facts.preauth_amount:.2f}.",
        )
    total = sum((item.amount for item in items), Decimal(0))
    if items and facts.billed_amount and total != facts.billed_amount:
        flag(
            "line_items_total_mismatch",
            f"Bill line items add up to {total:.2f} but the stated total is {facts.billed_amount:.2f}.",
        )
    repeated = [key for key, count in Counter((i.description.casefold(), i.amount) for i in items).items() if count > 1]
    for name, amount in repeated:
        flag("duplicate_line_item", f"'{name}' of {amount:.2f} is billed more than once.")
    return signals


def _keyword_removed(intake, knowledge_base) -> set[str]:
    """Bill lines the policy's own non-medical keywords already remove."""
    facts = intake.entities
    rules = (
        executable_rules(facts.policy_id, intake.applicable_policy_version, knowledge_base)
        if facts.policy_id and intake.applicable_policy_version
        else None
    )
    keywords = next(
        (
            rule["parameters"]["excluded_keywords"]
            for rule in (rules or {}).get("rules", [])
            if rule["kind"] == "non_medical"
        ),
        [],
    )
    return {
        item.description.casefold()
        for item in intake.line_items
        if any(word in item.description.casefold() for word in keywords)
    }


def _ai_signals(review, removed: set[str]) -> list[FraudSignal]:
    """A flag for each inconsistency, and for each non-medical line the policy keywords did not catch."""
    signals = [
        FraudSignal(code="clinical_inconsistency", description=finding.description)
        for finding in review.consistency_findings
    ]
    signals += [
        FraudSignal(
            code="llm_non_medical_item",
            description=f"'{label.description}' may be non-medical ({label.reason}); the amount was not changed.",
        )
        for label in review.item_labels
        if label.label == "non_medical" and label.description.casefold() not in removed
    ]
    return signals


def _ask_model(state, deps) -> tuple[list[FraudSignal], list[str], str, str | None]:
    """Return (signals, detail lines, "ran" / "skipped" / "failed", the model's explanation)."""
    intake = state["intake"]
    text = claim_evidence(state["claim"], intake, state.get("pages", {}))
    if deps.review_claim is None or not text:
        return [], ["AI check: not run."], "skipped", None
    try:
        review = review_claim(text, intake.line_items, deps.review_claim)
    except ReviewError:
        signal = FraudSignal(
            code="clinical_review_unavailable",
            description="The AI reviewer could not be reached; a person should review.",
        )
        return [signal], [f"AI check: {signal.description}"], "failed", None

    signals = _ai_signals(review, _keyword_removed(intake, deps.knowledge_base))
    details = [f"AI finding: {f.description} (quoted: {' | '.join(f.quotes)})" for f in review.consistency_findings]
    details += [
        f"AI bill line '{label.description}': {label.label.replace('_', '-')} ({label.reason})"
        for label in review.item_labels
    ]
    details += [f"AI flag: {s.description}" for s in signals if s.code == "llm_non_medical_item"]
    return signals, details or ["AI check: nothing inconsistent."], "ran", review.explanation or None


def run(state, deps):
    """Combine rule signals and AI signals for a human reviewer."""
    rules = state["rules"]
    rule_signals = _rule_signals(state["intake"], deps.knowledge_base)
    ai_signals, ai_details, ai_status, explanation = _ask_model(state, deps)
    earlier = list(rules.fraud_signals) + list(state.get("agent_signals", []))
    signals = earlier + rule_signals + ai_signals
    if signals:
        rules = rules.model_copy(update={"fraud_signals": signals, "review_required": True})
    details = [f"Rule check: {signal.description}" for signal in earlier + rule_signals] + ai_details
    if ai_status == "failed":
        status, summary = "failed", "The AI check could not run."
    elif signals:
        status, summary = "flagged", f"{len(signals)} signal(s) for manual review."
    else:
        status, summary = "passed", "No inconsistencies found."
    return {"rules": rules}, result(KEY, LABEL, status, summary, details, ai_explanation=explanation)
