// The New claim form: its fields, how they are checked, and how they become a request.
import type { ClaimIntake, ExtractedClaimEntities, PolicySummary } from '../types/claims.ts';

/** The three documents a hospital claim needs, in upload order. */
export const DOCUMENT_SLOTS = [
  { type: 'final_bill', label: 'Final itemised bill', hint: 'Line items and grand total' },
  { type: 'discharge_summary', label: 'Discharge summary', hint: 'Diagnosis, procedure, admission and discharge dates' },
  { type: 'preauth', label: 'Pre-authorisation', hint: 'Approved request and approved amount' },
] as const;

export type DocumentSlotType = (typeof DOCUMENT_SLOTS)[number]['type'];
export type DocumentFiles = Partial<Record<DocumentSlotType, File>>;

export function emptyForm() {
  return {
    claim_id: 'CL-' + Math.random().toString(36).slice(2, 8).toUpperCase(),
    patient_name: '',
    member_id: '',
    policy: '', // "POLICY-ID|version"
    provider: '',
    claim_type: '',
    procedure: '',
    diagnosis: '',
    service_start: '',
    service_end: '',
    enrolled_on: '',
    active_member: '',
    elective_cosmetic: '',
    prior_annual_payments: '',
    billed_amount: '',
    currency: 'INR',
    narrative: '',
  };
}

export type ClaimFormValues = ReturnType<typeof emptyForm>;

const TEXT_FIELDS = [
  'patient_name', 'member_id', 'provider', 'claim_type', 'procedure', 'diagnosis',
  'service_start', 'service_end', 'enrolled_on', 'prior_annual_payments', 'billed_amount', 'currency',
] as const;

const AMOUNT_FIELDS = ['billed_amount', 'prior_annual_payments'] as const;

/** "₹ 45,000.00", "INR 45000" and "Rs. 45,000/-" all become "45000.00" or "45000". */
export function cleanAmount(value: string): string {
  return value.replace(/₹|inr|rs\.?|\/-|[,\s]/gi, '');
}

function cleanCurrency(value: string): string {
  const upper = value.trim().toUpperCase();
  return ['RS', 'RS.', '₹'].includes(upper) ? 'INR' : upper;
}

/** A readable problem with the form, or an empty string. */
export function formProblem(form: ClaimFormValues): string {
  for (const field of AMOUNT_FIELDS) {
    const amount = cleanAmount(form[field]);
    if (form[field].trim() && !/^\d+(\.\d+)?$/.test(amount)) {
      return `${field === 'billed_amount' ? 'Claimed amount' : 'Already paid this year'} must be a number, for example 45000.`;
    }
  }
  if (form.currency.trim() && !/^[A-Z]{3}$/.test(cleanCurrency(form.currency))) {
    return 'Currency must be a three-letter code such as INR.';
  }
  if (form.service_start && form.service_end && form.service_end < form.service_start) {
    return 'Discharge date is before the admission date.';
  }
  return '';
}

/** Turn the typed values into claim facts. Blank fields are left out, so the service asks instead of guessing. */
function buildEntities(form: ClaimFormValues): ExtractedClaimEntities {
  const entities: Record<string, string | boolean> = {};
  for (const field of TEXT_FIELDS) {
    let value = form[field].trim();
    if (field === 'billed_amount' || field === 'prior_annual_payments') value = cleanAmount(value);
    if (field === 'currency' && value) value = cleanCurrency(value);
    if (value) entities[field] = value;
  }
  if (form.policy) {
    const [policyId, version] = form.policy.split('|');
    entities.policy_id = policyId;
    entities.policy_version = version;
  }
  for (const field of ['active_member', 'elective_cosmetic'] as const) {
    if (form[field]) entities[field] = form[field] === 'yes';
  }
  return entities as ExtractedClaimEntities;
}

export function buildClaim(form: ClaimFormValues, files: DocumentFiles): { claim: ClaimIntake; uploads: File[] } {
  const documents: NonNullable<ClaimIntake['documents']> = [];
  const uploads: File[] = [];
  for (const { type } of DOCUMENT_SLOTS) {
    const file = files[type];
    if (!file) continue;
    // The server pairs a file with its declared document by name, so names must be unique.
    const named = new File([file], `${type}-${file.name}`, { type: file.type || 'text/plain' });
    documents.push({ document_id: type, document_type: type, file_name: named.name });
    uploads.push(named);
  }

  const claim: ClaimIntake = {
    claim_id: form.claim_id.trim(),
    require_documents: true,
    entities: buildEntities(form),
    documents,
  };
  if (form.narrative.trim()) claim.narrative = form.narrative.trim();
  return { claim, uploads };
}

/** Fill the form and document slots from a loaded sample. The claim ID stays freshly generated. */
export function sampleToForm(claim: ClaimIntake, uploads: File[], policies: PolicySummary[]) {
  const entities = (claim.entities ?? {}) as unknown as Record<string, unknown>;
  const form = emptyForm();
  const values = form as Record<string, string>;
  for (const field of TEXT_FIELDS) {
    if (entities[field] != null) values[field] = String(entities[field]);
  }
  for (const field of ['active_member', 'elective_cosmetic'] as const) {
    if (typeof entities[field] === 'boolean') form[field] = entities[field] ? 'yes' : 'no';
  }
  const policy = policies.find((p) => p.policy_id === entities.policy_id);
  if (policy) form.policy = `${policy.policy_id}|${policy.policy_version}`;
  form.narrative = claim.narrative ?? '';

  const files: DocumentFiles = {};
  for (const { type } of DOCUMENT_SLOTS) {
    const declared = claim.documents?.find((d) => d.document_type === type);
    const file = uploads.find((f) => f.name === declared?.file_name);
    if (file) files[type] = file;
  }
  return { form, files };
}
