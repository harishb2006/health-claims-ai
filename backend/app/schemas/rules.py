"""Deterministic constraints passed to the explanation and verification stages."""
from pydantic import Field

from . import (
    Currency, Decision, FinancialBreakdown, FraudSignal, MissingInformation, Money,
    RuleEvaluationResult, Schema, Text,
)


class PaymentBreakdown(FinancialBreakdown):
    per_claim_cap_reduction: Money
    annual_cap_reduction: Money
    remaining_before_claim: Money


class RuleAssessment(Schema):
    claim_id: Text
    decision: Decision
    reasoning: Text
    claimed_amount: Money | None
    approved_amount: Money | None = None
    currency: Currency | None
    financial_breakdown: PaymentBreakdown | None = None
    rule_results: list[RuleEvaluationResult] = Field(default_factory=list)
    missing_information: list[MissingInformation] = Field(default_factory=list)
    fraud_signals: list[FraudSignal] = Field(default_factory=list)
    review_required: bool
