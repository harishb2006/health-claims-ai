"""An agent's explanation is display text: kept when it matches the claim, hidden when it invents."""

import unittest

from backend.app.services.llm.explanation import checked_explanation

SOURCE = "Grand total: 10,000.00. Clause DC-9 excludes dental treatment."


class ExplanationTests(unittest.TestCase):
    def test_numbers_from_the_claim_or_policy_are_allowed_in_any_format(self):
        text = "The bill is INR 10000 and clause DC-9 excludes dental work."
        self.assertEqual(checked_explanation(text, SOURCE), text)

    def test_an_invented_amount_or_clause_hides_the_whole_explanation(self):
        for text in ("I approved INR 12,500.", "Clause DC-31 applies."):
            self.assertIsNone(checked_explanation(text, SOURCE))

    def test_missing_or_oversized_text_is_hidden(self):
        for text in (None, "", "   ", "word " * 200):
            self.assertIsNone(checked_explanation(text, SOURCE))


if __name__ == "__main__":
    unittest.main()
