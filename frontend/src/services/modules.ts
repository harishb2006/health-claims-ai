export const MODULE_DESCRIPTIONS: Record<string, string> = {
  intake_check: 'Are the mandatory documents attached?',
  digitisation: 'Reading text from each document, including scans',
  extraction: 'Extracting claim facts and checking the documents agree',
  clinical_review: 'AI reviewer: do the diagnosis, procedure and bill items fit together?',
  policy_rag: 'Retrieving the relevant clauses of the selected policy',
  coverage_rules: 'Eligibility, coverage, exclusions and waiting period',
  financials: 'Non-medical items, deductible, co-pay and limits',
  fraud_check: 'Signals that need a human reviewer',
  interpretation: 'AI agent looks up the rules and policy, then explains the result',
  verification: 'Checking citations, amounts and consistency',
};

export const MODULE_ICON: Record<string, string> = {
  passed: '✓', flagged: '!', failed: '✕', not_run: '–', completed: '✓', running: '…', pending: '○',
};
