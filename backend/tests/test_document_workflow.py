"""The form + pre-auth + final bill + discharge summary workflow, with the language model faked."""

import io
import unittest
from decimal import Decimal

from PIL import Image

from backend.app.pipeline.adjudication import PipelineDeps, UploadedDocument, run_adjudication_pipeline
from backend.app.schemas import ClaimIntake, Decision, SupportingDocument

PREAUTH = """PRE-AUTHORISATION REQUEST
Patient name: Asha Rao
Policy ID: DEMO-CARE
Claim type: inpatient
Procedure: Appendectomy
Diagnosis: Acute appendicitis
Approved amount: INR {preauth}
"""
BILL = """FINAL ITEMISED BILL
Patient name: Asha Rao
Hospital: Green Valley Hospital
Admission date: 2026-03-01
Discharge date: 2026-03-03
Room charges            4000.00
Surgery charges         5500.00
Registration charges     500.00
Currency: INR
Grand total: 10000.00
"""
NOTES = """DISCHARGE SUMMARY
Patient name: Asha Rao
Diagnosis: {diagnosis}
Procedure: Appendectomy
"""


def run(documents, *, extract=lambda text: {"facts": []}, transcribe=None, bill_type="text/plain", **facts):
    form = (
        dict(
            policy_id="DEMO-CARE",
            active_member=True,
            enrolled_on="2026-01-01",
            claim_type="inpatient",
            elective_cosmetic=False,
            prior_annual_payments="0",
            billed_amount="10000",
            currency="INR",
            patient_name="Asha Rao",
        )
        | facts
    )
    claim = ClaimIntake(
        claim_id="DOC-1",
        require_documents=True,
        entities=form,
        documents=[SupportingDocument(document_id=kind, document_type=kind) for kind in documents],
    )
    uploads = []
    for kind, content in documents.items():
        if kind == "final_bill" and bill_type == "image/png":
            buffer = io.BytesIO()
            Image.new("RGB", (8, 8), "white").save(buffer, format="PNG")
            uploads.append(UploadedDocument(kind, f"{kind}.png", bill_type, buffer.getvalue()))
        else:
            uploads.append(UploadedDocument(kind, f"{kind}.txt", "text/plain", content.encode()))
    # The fake model returns nothing for prose and an invalid explanation, so rule text is used.
    deps = PipelineDeps(extract=extract, transcribe=transcribe, invoke_adjudicator=lambda messages: {})
    return run_adjudication_pipeline(claim, uploads, deps=deps).response


def bundle(preauth="10000", diagnosis="Appendicitis"):
    return {
        "preauth": PREAUTH.format(preauth=preauth),
        "final_bill": BILL,
        "discharge_summary": NOTES.format(diagnosis=diagnosis),
    }


def modules(response):
    return {module.module_id: module for module in response.modules}


class DocumentWorkflowTests(unittest.TestCase):
    def test_partial_approval_removes_non_medical_items(self):
        response = run(bundle())
        self.assertEqual(response.decision, Decision.PARTIALLY_APPROVE, response.reasoning)
        # 10000 - 500 registration - 1000 deductible = 8500, less 10% copay
        self.assertEqual(response.approved_amount, Decimal("7650.00"))
        self.assertEqual(response.financial_breakdown.excluded_amount, Decimal("500.00"))
        self.assertIn("DC-8", [citation.clause_id for module in response.modules for citation in module.citations])
        self.assertEqual(
            [module.module_id for module in response.modules],
            [
                "intake_check",
                "digitisation",
                "extraction",
                "policy_rag",
                "coverage_rules",
                "financials",
                "fraud_check",
                "interpretation",
                "verification",
            ],
        )
        self.assertEqual(modules(response)["fraud_check"].status, "passed")

    def test_missing_discharge_summary_needs_more_information(self):
        documents = bundle()
        del documents["discharge_summary"]
        response = run(documents)
        self.assertEqual(response.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertIsNone(response.approved_amount)
        self.assertIn("discharge_summary_document", [item.field for item in response.missing_information])
        self.assertEqual(modules(response)["intake_check"].status, "failed")

    def test_disqualifier_rejects_even_with_a_missing_document(self):
        documents = bundle()
        del documents["discharge_summary"]
        response = run(documents, elective_cosmetic=True)
        self.assertEqual((response.decision, response.approved_amount), (Decision.REJECT, 0))

    def test_bill_far_above_preauth_is_flagged_not_rejected(self):
        response = run(bundle(preauth="5000"))
        self.assertIn("bill_exceeds_preauth", [signal.code for signal in response.fraud_signals])
        self.assertTrue(response.review_required)
        self.assertEqual(response.decision, Decision.PARTIALLY_APPROVE)

    def test_documents_that_disagree_need_clarification(self):
        response = run(bundle(diagnosis="Fractured wrist"))
        self.assertEqual(response.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertIn("conflicting_diagnosis", [signal.code for signal in response.fraud_signals])

    def test_a_bill_line_is_not_read_as_a_second_procedure(self):
        def fake(text):
            if "Surgery charges" not in text:
                return {"facts": []}
            return {
                "facts": [dict(field="procedure", value="Surgery charges", excerpt="Surgery charges", uncertain=False)]
            }

        response = run(bundle(), extract=fake)
        self.assertEqual(response.decision, Decision.PARTIALLY_APPROVE, response.reasoning)

    def test_a_bill_line_is_not_read_as_the_claim_total(self):
        def fake(text):
            line = "Surgery charges         5500.00"
            if line not in text:
                return {"facts": []}
            return {"facts": [dict(field="billed_amount", value="5500.00", excerpt=line, uncertain=False)]}

        response = run(bundle(), extract=fake)
        self.assertEqual(response.decision, Decision.PARTIALLY_APPROVE, response.reasoning)
        self.assertEqual(response.claimed_amount, Decimal("10000.00"))

    def test_scanned_preauth_amount_and_symptoms_do_not_block_payment(self):
        preauth = PREAUTH.format(preauth="10000") + "Symptoms: abdominal pain\n"

        def fake(text):
            if "abdominal pain" not in text:
                return {"facts": []}
            return {
                "facts": [
                    dict(field="symptoms", value="abdominal pain", excerpt="Symptoms: abdominal pain", uncertain=False)
                ]
            }

        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), "white").save(buffer, format="PNG")
        claim = ClaimIntake(
            claim_id="DOC-2",
            require_documents=True,
            entities=dict(
                policy_id="DEMO-CARE",
                active_member=True,
                enrolled_on="2026-01-01",
                claim_type="inpatient",
                elective_cosmetic=False,
                prior_annual_payments="0",
                billed_amount="10000",
                currency="INR",
                patient_name="Asha Rao",
                procedure="Appendectomy",
                diagnosis="Appendicitis",
                service_start="2026-03-01",
                service_end="2026-03-03",
            ),
            documents=[
                SupportingDocument(document_id=k, document_type=k)
                for k in ("preauth", "final_bill", "discharge_summary")
            ],
        )
        uploads = [
            UploadedDocument("preauth", "preauth.png", "image/png", buffer.getvalue()),
            UploadedDocument("final_bill", "final_bill.txt", "text/plain", BILL.encode()),
            UploadedDocument(
                "discharge_summary",
                "discharge_summary.txt",
                "text/plain",
                NOTES.format(diagnosis="Appendicitis").encode(),
            ),
        ]
        deps = PipelineDeps(extract=fake, transcribe=lambda data, mime: preauth, invoke_adjudicator=lambda messages: {})
        response = run_adjudication_pipeline(claim, uploads, deps=deps).response
        self.assertEqual(response.decision, Decision.PARTIALLY_APPROVE, response.reasoning)

    def test_part_of_a_bill_line_is_not_read_as_a_procedure(self):
        def fake(text):
            line = "Surgery charges         5500.00"
            if line not in text:
                return {"facts": []}
            return {"facts": [dict(field="procedure", value="Surgery", excerpt=line, uncertain=False)]}

        response = run(bundle(), extract=fake)
        self.assertEqual(response.decision, Decision.PARTIALLY_APPROVE, response.reasoning)

    def test_unreadable_bill_asks_for_a_readable_copy(self):
        response = run(bundle() | {"final_bill": b""}, transcribe=lambda data, mime: "", bill_type="image/png")
        self.assertEqual(response.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertIn("readable copy", response.reasoning)
        self.assertNotIn("estimate", response.reasoning)

    def test_estimate_uploaded_as_final_bill_asks_for_the_final_bill(self):
        estimate = BILL.replace("FINAL ITEMISED BILL", "COST ESTIMATE - ESTIMATE ONLY, NOT A FINAL BILL")
        response = run(bundle() | {"final_bill": estimate})
        self.assertEqual(response.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertIsNone(response.approved_amount)
        self.assertIn("final_bill_document", [item.field for item in response.missing_information])

    def test_form_amount_must_match_the_final_bill(self):
        response = run(bundle(), billed_amount="12000")
        self.assertEqual(response.decision, Decision.NEEDS_MORE_INFORMATION)
        self.assertIn("billed_amount", [item.field for item in response.missing_information])


if __name__ == "__main__":
    unittest.main()
