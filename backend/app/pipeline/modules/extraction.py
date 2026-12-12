"""Step 3: pull claim facts from the form and documents and check that they agree.

Also reads the final bill's line items for the financial step.
"""

from ...schemas import DocumentType
from ...services.documents.bill_parser import parse_line_items
from ...services.llm.extractor import extract_claim
from .base import document_label, result

KEY = "extraction"
LABEL = "Data Extraction & Cross-check"


def _fact_lines(claim, intake) -> list[str]:
    """One readable line per extracted fact, naming where it was found."""
    lines = []
    for field, value in intake.entities.model_dump(mode="json", exclude_none=True).items():
        sources = dict.fromkeys(
            "form"
            if item.source == "form"
            else document_label(claim, item.document_id)
            if item.document_id
            else item.source
            for item in intake.evidence
            if item.field == field
        )
        shown = ", ".join(value) if isinstance(value, list) else value
        lines.append(f"{field.replace('_', ' ').capitalize()}: {shown} ({', '.join(sources) or 'derived'})")
    return lines


def run(state, deps):
    """Collect the claim facts and list anything missing or contradictory."""
    claim, pages = state["claim"], state.get("pages", {})
    intake = extract_claim(claim, pages, extract=deps.extract)
    bills = [doc.document_id for doc in claim.documents or [] if doc.document_type == DocumentType.FINAL_BILL]
    line_items = [item for doc_id in bills for item in parse_line_items(pages.get(doc_id, ()))]
    intake = intake.model_copy(
        update={
            "line_items": line_items,
            "clarifications": [*state.get("intake_issues", []), *intake.clarifications],
        }
    )

    details = _fact_lines(claim, intake) + [f"Bill line: {i.description} {i.amount:.2f}" for i in line_items]
    missing_uploads = {item.field for item in state.get("intake_issues", [])}
    questions = [item.reason for item in intake.clarifications if item.field not in missing_uploads]
    status = "flagged" if questions else "passed"
    summary = (
        f"{len(questions)} item(s) need clarification."
        if questions
        else f"{len(details)} facts extracted and consistent."
    )
    return {"intake": intake}, result(KEY, LABEL, status, summary, [*questions, *details])
