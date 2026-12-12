"""Helpers shared by the modules."""
from ...schemas import DocumentType, ModuleResult

DOCUMENT_LABELS = {
    DocumentType.PREAUTH: "Pre-authorisation",
    DocumentType.FINAL_BILL: "Final itemised bill",
    DocumentType.DOCTOR_NOTES: "Doctor notes",
    DocumentType.OTHER: "Other document",
}


def document_label(claim, document_id: str) -> str:
    for doc in claim.documents or []:
        if doc.document_id == document_id and doc.document_type:
            return DOCUMENT_LABELS.get(doc.document_type, doc.document_type)
    return document_id


def result(key, label, status, summary, details=(), citations=()) -> ModuleResult:
    return ModuleResult(module_id=key, name=label, status=status, summary=summary,
                        details=list(details), citations=list(citations))
