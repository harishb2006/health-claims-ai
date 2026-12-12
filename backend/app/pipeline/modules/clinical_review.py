"""Step 4: the model reads the whole claim like a medical reviewer (one call).

Mismatches it can quote, and bill lines it thinks are non-medical but the policy keywords missed,
become review flags. They never change the decision or the amount.
"""
from ...schemas import DocumentType, FraudSignal
from ...services.llm.clinical_review import ReviewError, claim_text, review_claim
from ...services.rules.facts import executable_rules
from .base import document_label, result

KEY = "clinical_review"
LABEL = "Clinical Review (LLM)"
FORM_FIELDS = ("patient_name", "provider", "claim_type", "procedure", "diagnosis", "service_start", "service_end")


def _keyword_removed(intake, knowledge_base) -> set[str]:
    """Bill lines the policy's own non-medical keywords already remove."""
    facts = intake.entities
    rules = (executable_rules(facts.policy_id, intake.applicable_policy_version, knowledge_base)
             if facts.policy_id and intake.applicable_policy_version else None)
    keywords = next((rule["parameters"]["excluded_keywords"] for rule in (rules or {}).get("rules", [])
                     if rule["kind"] == "non_medical"), [])
    return {item.description.casefold() for item in intake.line_items
            if any(word in item.description.casefold() for word in keywords)}


def _claim_text(claim, intake, pages) -> str:
    """The form facts and every readable document, or "" when there is nothing to review."""
    documents = [(document_label(claim, doc_id), "\n".join(page.text for page in doc_pages))
                 for doc_id, doc_pages in pages.items() if any(page.text.strip() for page in doc_pages)]
    if not documents:
        return ""
    facts = intake.entities.model_dump(mode="json", exclude_none=True)
    form = [f"{field.replace('_', ' ').capitalize()}: {facts[field]}" for field in FORM_FIELDS if field in facts]
    return claim_text(form, documents)


def _review_signals(review, removed: set[str]) -> list[FraudSignal]:
    """A flag for each inconsistency, and for each non-medical line the policy keywords did not catch."""
    signals = [FraudSignal(code="clinical_inconsistency", description=finding.description)
               for finding in review.consistency_findings]
    signals += [FraudSignal(code="llm_non_medical_item",
                            description=f"'{label.description}' may be non-medical ({label.reason}); "
                                        "the amount was not changed.")
                for label in review.item_labels
                if label.label == "non_medical" and label.description.casefold() not in removed]
    return signals


def run(state, deps):
    claim, intake, pages = state["claim"], state["intake"], state.get("pages", {})
    if deps.review_claim is None:
        return {"clinical_signals": []}, result(KEY, LABEL, "not_run", "Clinical review model not configured.")
    text = _claim_text(claim, intake, pages)
    if not text:
        return {"clinical_signals": []}, result(KEY, LABEL, "not_run", "No document text to review.")
    try:
        review = review_claim(text, intake.line_items, deps.review_claim)
    except ReviewError:
        signal = FraudSignal(code="clinical_review_unavailable",
                             description="The clinical review model could not be reached; a person should review.")
        return {"clinical_signals": [signal]}, result(KEY, LABEL, "failed", "Clinical review could not run.",
                                                      [signal.description])

    signals = _review_signals(review, _keyword_removed(intake, deps.knowledge_base))
    details = [f"Finding: {f.description} (quoted: {' | '.join(f.quotes)})" for f in review.consistency_findings]
    details += [f"Bill line '{label.description}': {label.label.replace('_', '-')} ({label.reason})"
                for label in review.item_labels]
    if signals:
        status, summary = "flagged", f"{len(signals)} point(s) for a reviewer."
    else:
        status, summary = "passed", "Documents are clinically consistent."
    return {"clinical_signals": signals}, result(KEY, LABEL, status, summary, details)
