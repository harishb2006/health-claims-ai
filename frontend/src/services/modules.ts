export const MODULE_DESCRIPTIONS: Record<string, string> = {
  intake_check: 'Are the mandatory documents attached?',
  digitisation: 'Reading text from each document, including scans',
  extraction: 'Extracting claim facts and checking the documents agree',
  policy_rag: 'Retrieving the relevant clauses of the selected policy',
  coverage_rules: 'Eligibility, coverage, exclusions and waiting period',
  financials: 'Non-medical items, deductible, co-pay and limits',
  fraud_check: 'Signals that need a human reviewer',
  interpretation: 'Explaining the result from the policy rules',
  verification: 'Checking citations, amounts and consistency',
};

export const MODULE_ICON: Record<string, string> = {
  passed: '✓', flagged: '!', failed: '✕', not_run: '–', completed: '✓', running: '…', pending: '○',
};
