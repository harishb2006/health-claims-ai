"""Helpers shared by the modules: document labels and the ModuleResult builder.

Labels match the UI: Final itemised bill, Discharge summary, Pre-authorisation.
"""

from ...schemas import DocumentType, ModuleResult

DOCUMENT_LABELS = {
    DocumentType.PREAUTH: "Pre-authorisation",
    DocumentType.FINAL_BILL: "Final itemised bill",
    DocumentType.DISCHARGE_SUMMARY: "Discharge summary",
    DocumentType.OTHER: "Other document",
}


def document_label(claim, document_id: str) -> str:
    """The name the user sees for a document, such as "Final itemised bill"."""
    for doc in claim.documents or []:
        if doc.document_id == document_id and doc.document_type:
            return DOCUMENT_LABELS.get(doc.document_type, doc.document_type)
    return document_id


def result(key, label, status, summary, details=(), citations=(), ai_explanation=None) -> ModuleResult:
    """Build the status row one module adds to the response."""
    return ModuleResult(
        module_id=key,
        name=label,
        status=status,
        summary=summary,
        details=list(details),
        citations=list(citations),
        ai_explanation=ai_explanation,
    )
