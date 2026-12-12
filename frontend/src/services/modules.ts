// The description of each pipeline step and the icon for each status.
export const MODULE_DESCRIPTIONS: Record<string, string> = {
  intake_check: 'Are the mandatory documents attached?',
  digitisation: 'Reading text from each document, including scans',
  extraction: 'Extracting claim facts and checking the documents agree',
  policy_rag: 'AI agent searches the selected policy and checks its exclusions',
  coverage_rules: 'Eligibility, coverage, exclusions and waiting period',
  financials: 'Non-medical items, deductible, co-pay and limits',
  fraud_check: 'Rule checks and an AI reviewer raise signals for a person',
  interpretation: 'AI agent explains the decision and audits it against the documents',
  verification: 'Checking citations, amounts and consistency',
};

export const MODULE_ICON: Record<string, string> = {
  passed: '✓', flagged: '!', failed: '✕', not_run: '–', completed: '✓', running: '…', pending: '○',
};
