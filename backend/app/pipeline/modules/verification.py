"""Step 9: check citations, amounts and consistency, then produce the final decision.

If anything fails the check, the claim is downgraded to Needs More Information for review.
"""

from ...services.rules.verifier import verify_adjudication
from .base import result

KEY = "verification"
LABEL = "Decision Verification"


def run(state, deps):
    """Verify the draft, score confidence and produce the final response."""
    verification = verify_adjudication(
        state["intake"],
        state["rules"],
        state["draft"],
        state.get("hits", ()),
        knowledge_base=deps.knowledge_base,
        audit_concerns=len(state.get("audit_concerns", [])),
    )
    response = verification.response
    if verification.verified:
        status, summary = "passed", f"Decision verified: {response.decision.value}."
    else:
        status, summary = "failed", "Draft failed verification and was downgraded."
    details = [*verification.issues, response.confidence_basis]
    updates = {"verification": verification, "response": response}
    return updates, result(KEY, LABEL, status, summary, details, response.policy_citations or [])
