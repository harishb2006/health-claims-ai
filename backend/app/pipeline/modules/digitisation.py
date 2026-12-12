"""Step 2: turn each uploaded file into page text.

Native text is read directly; scans and images go to the vision model and are marked uncertain.
"""

import io

from ...services.documents.reader import extract_document
from .base import document_label, result

KEY = "digitisation"
LABEL = "Document Digitisation"


def run(state, deps):
    """Turn every uploaded file into page text; scans go to the vision model."""
    claim = state["claim"]
    pages = {doc_id: list(doc_pages) for doc_id, doc_pages in state.get("preextracted_pages", {}).items()}
    for upload in state.get("uploads", []):
        with io.BytesIO(upload.data) as stream:
            pages[upload.document_id] = extract_document(
                stream, upload.filename, upload.mime_type, transcribe=deps.transcribe
            )

    details, unreadable, scanned = [], 0, 0
    for doc_id, doc_pages in pages.items():
        visual = sum(page.method == "visual" for page in doc_pages)
        empty = sum(not page.text.strip() for page in doc_pages)
        unreadable += empty
        scanned += visual
        how = f"{visual} read by vision model" if visual else "native text"
        details.append(
            f"{document_label(claim, doc_id)}: {len(doc_pages)} page(s), {how}"
            + (f", {empty} unreadable" if empty else "")
        )
    if not pages:
        return {"pages": pages}, result(KEY, LABEL, "not_run", "No documents to read.")
    if unreadable:
        status, summary = "failed", f"{unreadable} page(s) could not be read."
    elif scanned:
        status, summary = "flagged", f"{scanned} scanned page(s); their values need a matching form entry."
    else:
        status, summary = "passed", f"Read {len(pages)} document(s)."
    return {"pages": pages}, result(KEY, LABEL, status, summary, details)
