export type Decision =
  | 'Approve'
  | 'Partially Approve'
  | 'Reject'
  | 'Needs More Information';

export type SourceType = 'synthetic_policy' | 'public_policy';

export type RuleResultStatus = 'pass' | 'fail' | 'unknown';

export interface SupportingDocument {
  document_id: string;
  document_type?: string | null;
  file_name?: string | null;
  issued_on?: string | null;
}

export interface ExtractedClaimEntities {
  policy_version?: string | null;
  active_member?: boolean | null;
  enrolled_on?: string | null;
  elective_cosmetic?: boolean | null;
  prior_annual_payments?: string | null;
  claim_type?: string | null;
  symptoms?: string[] | null;
  policy_terms?: string[] | null;
  member_id?: string | null;
  policy_id?: string | null;
  provider?: string | null;
  diagnosis?: string | null;
  procedure?: string | null;
  service_start?: string | null;
  service_end?: string | null;
  billed_amount?: string | null;
  currency?: string | null;
}

export interface ClaimIntake {
  claim_id: string;
  submitted_on?: string | null;
  narrative?: string | null;
  entities?: ExtractedClaimEntities | null;
  documents?: SupportingDocument[] | null;
}

export interface PolicyCitation {
  policy_id: string;
  policy_version: string;
  excerpt?: string | null;
  clause_id: string;
  page?: number | null;
}

export interface RetrievedEvidence {
  evidence_id: string;
  excerpt: string;
  source_document_id: string;
  citation?: PolicyCitation | null;
  relevance_score?: number | null;
}

export interface RuleEvaluationResult {
  rule_id: string;
  result: RuleResultStatus;
  explanation: string;
  policy_citations?: PolicyCitation[] | null;
}

export interface FinancialBreakdown {
  deductible_amount?: string | null;
  copay_amount?: string | null;
  excluded_amount?: string | null;
}

export interface FraudSignal {
  code: string;
  description: string;
  evidence_ids?: string[] | null;
}

export interface MissingInformation {
  field: string;
  reason: string;
}

export interface AdjudicationResponse {
  claim_id: string;
  decision: Decision;
  reasoning: string;
  policy_citations: PolicyCitation[] | null;
  claimed_amount: string | null;
  currency: string | null;
  confidence_basis: string;
  review_required: boolean;
  approved_amount: string | null;
  confidence_score: number | null;
  financial_breakdown?: FinancialBreakdown | null;
  evidence?: RetrievedEvidence[] | null;
  rule_results?: RuleEvaluationResult[] | null;
  fraud_signals?: FraudSignal[] | null;
  missing_information?: MissingInformation[] | null;
}

export interface ExtractedPage {
  page: number;
  text: string;
  method: string;
  uncertain: boolean;
}

export interface DocumentExtractionResponse {
  document_id: string;
  file_name: string;
  mime_type: string;
  pages: ExtractedPage[];
  has_uncertain_pages: boolean;
}

export interface PolicyClauseSummary {
  clause_id: string;
  section?: string | null;
  page?: number | null;
  text: string;
}

export interface PolicySummary {
  status: "Verified rules" | "Limited public excerpt" | "Searchable only";
  policy_id: string;
  policy_version: string;
  source_type: SourceType;
  title: string;
  provenance?: string | null;
  url?: string | null;
  effective_from?: string | null;
  effective_through?: string | null;
  usage?: string | null;
  clauses: PolicyClauseSummary[];
  unsupported_notes: string[];
}

export interface PolicyCatalogResponse {
  synthetic_only_notice: string;
  policies: PolicySummary[];
  historical_examples_count: number;
}

export interface DemoClaimSample {
  supporting_bill?: string | null;
  sample_id: string;
  title: string;
  description: string;
  expected_decision: Decision;
  claim: ClaimIntake;
}

export interface DemoClaimsResponse {
  synthetic_only_notice: string;
  samples: DemoClaimSample[];
}

export type TriStateBool = '' | 'true' | 'false';

export interface ClaimFormState {
  claim_id: string;
  policy_id: string;
  policy_version: string;
  narrative: string;
  procedure: string;
  claim_type: string;
  diagnosis: string;
  provider: string;
  symptoms: string;
  policy_terms: string;
  active_member: TriStateBool;
  elective_cosmetic: TriStateBool;
  enrolled_on: string;
  service_start: string;
  service_end: string;
  billed_amount: string;
  currency: string;
  prior_annual_payments: string;
}
