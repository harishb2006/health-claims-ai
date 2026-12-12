"""Read the line items of a final itemised bill.

Plain regex, no model, so it is predictable; totals and tax lines are skipped.
"""

import re
from collections.abc import Sequence
from decimal import Decimal

from ...schemas import BillLineItem
from .reader import PageText

# "Room charges ........ 12,000.00" or "2. Registration fee: INR 500"
# An amount must have two decimals or a currency in front, so dates and IDs never match.
LINE_ITEM = re.compile(
    r"^\s*(?:\d{1,3}[.)]\s+)?(?P<name>[A-Za-z][A-Za-z0-9 &/(),'+-]*?)\s*[:|.\t -]*\s+"
    r"(?:(?:INR|Rs\.?|₹)\s*(?P<priced>\d[\d,]*(?:\.\d{1,2})?)|(?P<plain>\d[\d,]*\.\d{2}))\s*$"
)
SUMMARY_LINE = re.compile(r"total|amount|balance|paid|advance|deposit|discount|payable|approved|estimate|gst|tax", re.I)


def parse_line_items(pages: Sequence[PageText]) -> list[BillLineItem]:
    """Read "description  amount" lines from the bill text."""
    items = []
    for page in pages:
        for line in page.text.splitlines():
            match = LINE_ITEM.match(line)
            if not match or SUMMARY_LINE.search(match["name"]):
                continue
            amount = Decimal((match["priced"] or match["plain"]).replace(",", ""))
            items.append(BillLineItem(description=match["name"].strip(" .:-"), amount=amount))
    return items
