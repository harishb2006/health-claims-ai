"""One file per module (ten steps). Each has KEY, LABEL and run(state, deps) -> (state updates, ModuleResult).

The order of MODULES is the order of adjudication and the order of rows on the claim screen.
"""
from . import (
    clinical_review,
    coverage_rules,
    digitisation,
    extraction,
    financials,
    fraud_check,
    intake_check,
    interpretation,
    policy_rag,
    verification,
)

MODULES = (
    intake_check,
    digitisation,
    extraction,
    clinical_review,
    policy_rag,
    coverage_rules,
    financials,
    fraud_check,
    interpretation,
    verification,
)
