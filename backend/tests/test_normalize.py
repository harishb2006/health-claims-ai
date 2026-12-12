"""Formats seen on Indian claim documents: Rs amounts and day/month/year dates."""

import unittest
from datetime import date

from backend.app.schemas.claim import FactEvidence
from backend.app.services.rules.engine import _review_signals
from backend.app.services.rules.facts import normalize


class NormalizeTests(unittest.TestCase):
    def test_rupee_spellings_mean_inr(self):
        for raw in ("Rs", "Rs.", "rs", "₹", "INR"):
            self.assertEqual(normalize("currency", raw), "INR")

    def test_day_first_dates_are_read_when_unambiguous(self):
        self.assertEqual(normalize("service_start", "14/06/2024"), date(2024, 6, 14))
        self.assertEqual(normalize("service_start", "25-06-2024"), date(2024, 6, 25))
        self.assertEqual(normalize("service_start", "05/05/2024"), date(2024, 5, 5))

    def test_ambiguous_day_month_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize("service_start", "03/04/2026")

    def test_scanned_patient_names_that_differ_are_flagged(self):
        evidence = [
            FactEvidence(field="patient_name", value="Meera Nair", source="form", uncertain=False),
            FactEvidence(
                field="patient_name",
                value="Mamidi Rao",
                source="document",
                document_id="preauth",
                page=1,
                uncertain=True,
            ),
        ]
        self.assertIn("conflicting_patient_name", [s.code for s in _review_signals(evidence)])


if __name__ == "__main__":
    unittest.main()
