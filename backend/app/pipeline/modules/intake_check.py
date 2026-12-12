"""Step 1: are the mandatory documents attached?

Required: final itemised bill, discharge summary and pre-authorisation (when the form asks for them).
"""

from ...schemas import DocumentType, MissingInformation
from .base import DOCUMENT_LABELS, result

KEY = "intake_check"
LABEL = "Intake Check"
REQUIRED = (DocumentType.FINAL_BILL, DocumentType.DISCHARGE_SUMMARY, DocumentType.PREAUTH)


def run(state, deps):
    """Check that all required documents are attached."""
    claim = state["claim"]
    attached = [doc.document_type for doc in claim.documents or []]
    details = [f"{DOCUMENT_LABELS[kind]}: {'attached' if kind in attached else 'not attached'}" for kind in REQUIRED]
    missing = [kind for kind in REQUIRED if kind not in attached] if claim.require_documents else []
    issues = [
        MissingInformation(field=f"{kind.value}_document", reason=f"Please upload the {DOCUMENT_LABELS[kind].lower()}.")
        for kind in missing
    ]
    if missing:
        summary = "Missing: " + ", ".join(DOCUMENT_LABELS[kind] for kind in missing)
    elif claim.require_documents:
        summary = "All three required documents are attached."
    else:
        summary = "Claim accepted without the document checklist."
    return {"intake_issues": issues}, result(KEY, LABEL, "failed" if missing else "passed", summary, details)
