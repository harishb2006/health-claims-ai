"""Step 6: show how the payable amount was calculated.

The rule engine does all arithmetic in Decimal; this module only reports the breakdown.
"""

from .base import result

KEY = "financials"
LABEL = "Financial Calculation"


def run(state, deps):
    """Show each line of the payment calculation."""
    rules = state["rules"]
    breakdown = rules.financial_breakdown
    if breakdown is None:
        if rules.approved_amount == 0:
            return {}, result(KEY, LABEL, "failed", "Nothing is payable because the claim is disqualified.")
        return {}, result(KEY, LABEL, "not_run", "Payable amount is undetermined until missing facts are supplied.")
    currency = rules.currency
    rows = [
        ("Claimed", rules.claimed_amount),
        ("Non-medical items removed", breakdown.excluded_amount),
        ("Deductible", breakdown.deductible_amount),
        ("Co-pay", breakdown.copay_amount),
        ("Per-claim limit reduction", breakdown.per_claim_cap_reduction),
        ("Annual limit reduction", breakdown.annual_cap_reduction),
        ("Payable", rules.approved_amount),
    ]
    details = [f"{label}: {currency} {amount:,.2f}" for label, amount in rows]
    reduced = rules.approved_amount < rules.claimed_amount
    summary = f"{currency} {rules.approved_amount:,.2f} payable of {rules.claimed_amount:,.2f} claimed."
    return {}, result(KEY, LABEL, "flagged" if reduced else "passed", summary, details)
