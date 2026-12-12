"""Step 8: consistency signals for a human reviewer (e.g. bill far above the pre-authorisation).

A signal flags the claim for review; it never rejects a claim by itself.
"""
from collections import Counter
from decimal import Decimal

from ...schemas import FraudSignal
from ...services.rules.engine import preauth_review_ratio
from .base import result

KEY = "fraud_check"
LABEL = "Fraud & Consistency Check"


def run(state, deps):
    intake, rules = state["intake"], state["rules"]
    facts, items = intake.entities, intake.line_items
    signals = list(rules.fraud_signals) + list(state.get("clinical_signals", []))

    def flag(code, description):
        signals.append(FraudSignal(code=code, description=description))

    ratio = preauth_review_ratio(deps.knowledge_base, intake)
    if ratio and facts.billed_amount and facts.preauth_amount and facts.billed_amount > facts.preauth_amount * ratio:
        flag("bill_exceeds_preauth", f"Final bill {facts.billed_amount:.2f} is more than {(ratio - 1) * 100:.0f}% "
                                     f"above the pre-authorised {facts.preauth_amount:.2f}.")
    total = sum((item.amount for item in items), Decimal(0))
    if items and facts.billed_amount and total != facts.billed_amount:
        flag("line_items_total_mismatch",
             f"Bill line items add up to {total:.2f} but the stated total is {facts.billed_amount:.2f}.")
    repeated = [key for key, count in Counter((i.description.casefold(), i.amount) for i in items).items() if count > 1]
    for name, amount in repeated:
        flag("duplicate_line_item", f"'{name}' of {amount:.2f} is billed more than once.")

    if signals:
        rules = rules.model_copy(update={"fraud_signals": signals, "review_required": True})
    summary = f"{len(signals)} signal(s) for manual review." if signals else "No inconsistencies found."
    return {"rules": rules}, result(KEY, LABEL, "flagged" if signals else "passed", summary,
                                    [signal.description for signal in signals])
