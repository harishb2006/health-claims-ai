"""Read explicitly provisional cost documents without turning a quote into a bill."""
import re
from dataclasses import dataclass, field
from decimal import Decimal

from ..schemas import MissingInformation
from ..schemas.claim import FactEvidence
from .document_processor import PageText


# Match statements about the status of this document, not a passing mention of an estimate.
PROVISIONAL = re.compile(
    r"\b(?:billing status[ \t:–-]*)?estimate only\b|\bestimated costs? only\b",
    re.I,
)
FINAL_SECTION = re.compile(
    r"^\s*(?:\d+[.)]\s*)?(?:final (?:itemi[sz]ed )?(?:invoice|bill)|paid invoice)"
    r"(?:\s*[:#].*)?\s*$", re.I | re.M,
)
POLICY = re.compile(r"^\s*policy (?:number|id)\s*:?\s+([\w.-]+)\s*$", re.I | re.M)
ESTIMATE = re.compile(
    r"(?:estimated amount|total estimated|total estimate)\s*[:■₹$€]?\s*"
    r"(?:(?:INR|USD|EUR)\s*)?(\d[\d,]*(?:\.\d+)?)", re.I,
)
PLANNED_SERVICE = re.compile(r"^(?:planned|proposed) procedure[ \t]*:?[ \t]+([^\r\n]+)", re.I | re.M)
PLANNED_STAY = re.compile(
    r"^Admission\s*/\s*discharge\s*:?\s+(\d{1,2} [A-Za-z]+ \d{4})\s*/\s*(\d{1,2} [A-Za-z]+ \d{4})",
    re.I | re.M,
)


@dataclass
class EstimateContext:
    policy_evidence: list[FactEvidence] = field(default_factory=list)
    estimates: list[tuple[str, int]] = field(default_factory=list)
    procedures: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    stays: list[str] = field(default_factory=list)

    def read(self, doc_id: str, page: PageText):
        for match in POLICY.finditer(page.text):
            self.policy_evidence.append(FactEvidence(field="policy_id", value=match[1],
                excerpt=match[0].strip(), source="document", document_id=doc_id,
                page=page.page, uncertain=page.uncertain))
        for match in ESTIMATE.finditer(page.text):
            self.estimates.append((match[1], page.page))
        for match in PLANNED_SERVICE.finditer(page.text):
            self.procedures.append(match[1].strip())
        for match in re.finditer(r"^Treatment category[ \t]*:?[ \t]+([^\r\n]+)", page.text, re.I | re.M):
            self.categories.append(match[1].strip())
        for match in PLANNED_STAY.finditer(page.text):
            self.stays.append(f"{match[1]} to {match[2]} (page {page.page})")

    def clarify(self, intake):
        # Other attachments can independently document the actual expense and service.
        actual = {f.field.value for f in intake.evidence if f.source == "document" and not f.uncertain
                  and f.field != "policy_id" and getattr(intake.entities, f.field.value) is not None}
        questions = {q.field: q.reason for q in intake.clarifications}
        if "billed_amount" not in actual:
            detail = ""
            if self.estimates:
                amounts = {Decimal(value.replace(",", "")) for value, _ in self.estimates}
                label = "The estimates differ: " if len(amounts) > 1 else "Documented estimate: "
                detail = label + ", ".join(f"{value} (page {page})"
                                           for value, page in dict.fromkeys(self.estimates)) + ". "
            questions.setdefault("final_bill", detail + "Please provide the final itemised bill and its currency.")
            for name in ("billed_amount", "currency"):
                if getattr(intake.entities, name) is None and not any(f.field == name for f in intake.evidence):
                    questions.pop(name, None)
        if not {"procedure", "service_start"} <= actual:
            planned = "Planned procedure: " + self.procedures[0] + ". " if self.procedures else ""
            if self.categories:
                planned += "Treatment category: " + self.categories[0] + ". "
            stay = "Listed admission and discharge: " + self.stays[0] + ". " if self.stays else ""
            questions["service_confirmation"] = planned + stay + "Please confirm which procedure was performed and when."
            for name in ("procedure", "service_start"):
                if not any(f.field == name for f in intake.evidence):
                    questions.pop(name, None)
        if not intake.entities.policy_id and "policy_id" in questions and self.policy_evidence:
            identifiers = ", ".join(dict.fromkeys(f.value for f in self.policy_evidence))
            selected = [f.value for f in intake.evidence if f.source == "form" and f.field == "policy_id"]
            if selected and any(f.value != selected[0] for f in self.policy_evidence):
                questions["policy_id"] = (f"The form specifies {selected[0]}. The document lists {identifiers}. "
                                          "Please confirm which policy applies and provide its verified terms.")
        if intake.entities.policy_id and "policy_id" in questions and not intake.applicable_policy_version:
            questions["policy_id"] = f"Please provide verified coverage terms for policy {intake.entities.policy_id}."
        intake.clarifications = [MissingInformation(field=k, reason=v) for k, v in questions.items()]
        return intake


def separate_estimate_pages(doc_id, pages, context):
    """An appended final invoice and subsequent pages retain normal extraction."""
    if not any(PROVISIONAL.search(page.text) for page in pages):
        return False, pages
    other_pages = []
    in_final = False
    for page in pages:
        match = FINAL_SECTION.search(page.text)
        if not in_final and match:
            context.read(doc_id, PageText(page.page, page.text[:match.start()], page.method, page.uncertain))
            page = PageText(page.page, page.text[match.start():], page.method, page.uncertain)
            in_final = True
        if in_final or not page.text.strip():
            other_pages.append(page)
        else:
            context.read(doc_id, page)
    return True, other_pages
