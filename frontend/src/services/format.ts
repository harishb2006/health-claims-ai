import type {
  ClaimFormState,
  ClaimIntake,
  ExtractedClaimEntities,
  PolicySummary,
  TriStateBool,
} from '../types/claims.ts';

export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024;
export const ALLOWED_UPLOAD_EXTENSIONS = ['.txt', '.pdf', '.png', '.jpg', '.jpeg'] as const;

export function emptyClaimForm(claimId = 'CL-' + crypto.randomUUID().slice(0, 8).toUpperCase()): ClaimFormState {
  return {
    claim_id: claimId,
    policy_id: '',
    policy_version: '',
    narrative: '',
    procedure: '',
    claim_type: '',
    diagnosis: '',
    provider: '',
    symptoms: '',
    policy_terms: '',
    active_member: '',
    elective_cosmetic: '',
    enrolled_on: '',
    service_start: '',
    service_end: '',
    billed_amount: '',
    currency: '',
    prior_annual_payments: '',
  };
}

function toTriState(val: boolean | null | undefined): TriStateBool {
  if (val === true) return 'true';
  if (val === false) return 'false';
  return '';
}

function fromTriState(val: TriStateBool): boolean | undefined {
  if (val === 'true') return true;
  if (val === 'false') return false;
  return undefined;
}

export function claimToFormState(claim: ClaimIntake): ClaimFormState {
  const e = claim.entities ?? {};
  return {
    claim_id: claim.claim_id,
    policy_id: e.policy_id ?? '',
    policy_version: e.policy_version ?? '',
    narrative: claim.narrative ?? '',
    procedure: e.procedure ?? '',
    claim_type: e.claim_type ?? '',
    diagnosis: e.diagnosis ?? '',
    provider: e.provider ?? '',
    symptoms: e.symptoms?.join(', ') ?? '',
    policy_terms: e.policy_terms?.join(', ') ?? '',
    active_member: toTriState(e.active_member),
    elective_cosmetic: toTriState(e.elective_cosmetic),
    enrolled_on: e.enrolled_on ?? '',
    service_start: e.service_start ?? '',
    service_end: e.service_end ?? '',
    billed_amount: e.billed_amount ?? '',
    currency: e.currency ?? '',
    prior_annual_payments: e.prior_annual_payments ?? '',
  };
}

function cleanText(value: string): string | undefined {
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : undefined;
}

function splitList(value: string): string[] | undefined {
  const items = value
    .split(',')
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  return items.length > 0 ? items : undefined;
}

export function buildClaimIntake(form: ClaimFormState): ClaimIntake {
  const claimId = form.claim_id.trim();
  if (!claimId) {
    throw new Error('Claim ID is required.');
  }

  const entities: ExtractedClaimEntities = {};
  const assign = <K extends keyof ExtractedClaimEntities>(
    key: K,
    val: ExtractedClaimEntities[K] | undefined,
  ) => {
    if (val !== undefined) {
      entities[key] = val;
    }
  };

  assign('policy_id', cleanText(form.policy_id));
  assign('policy_version', cleanText(form.policy_version));
  assign('procedure', cleanText(form.procedure));
  assign('claim_type', cleanText(form.claim_type));
  assign('diagnosis', cleanText(form.diagnosis));
  assign('provider', cleanText(form.provider));
  assign('symptoms', splitList(form.symptoms));
  assign('policy_terms', splitList(form.policy_terms));
  assign('active_member', fromTriState(form.active_member));
  assign('elective_cosmetic', fromTriState(form.elective_cosmetic));
  assign('enrolled_on', cleanText(form.enrolled_on));
  assign('service_start', cleanText(form.service_start));
  assign('service_end', cleanText(form.service_end));
  assign('billed_amount', cleanText(form.billed_amount));
  assign('currency', cleanText(form.currency)?.toUpperCase());
  assign('prior_annual_payments', cleanText(form.prior_annual_payments));

  const payload: ClaimIntake = { claim_id: claimId };
  const narrative = cleanText(form.narrative);
  if (narrative !== undefined) {
    payload.narrative = narrative;
  }
  if (Object.keys(entities).length > 0) {
    payload.entities = entities;
  }
  return payload;
}

export interface FormattedMoney {
  text: string;
  isUnknown: boolean;
  isZero: boolean;
}

export function formatMoney(
  amount: string | null | undefined,
  currency: string | null | undefined,
): FormattedMoney {
  if (amount === null || amount === undefined || amount.trim() === '') {
    return { text: 'Undetermined (Null)', isUnknown: true, isZero: false };
  }
  const normalized = amount.trim();
  const isZero = /^0+(?:\.0+)?$/.test(normalized);
  const numeric = Number(normalized);
  const code = currency?.trim() ? `${currency.trim()} ` : '';
  if (!Number.isFinite(numeric)) {
    return { text: `${code}${normalized}`, isUnknown: false, isZero };
  }
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(numeric);
  return {
    text: `${code}${formatted}`,
    isUnknown: false,
    isZero,
  };
}

function toMinorUnits(amount: string): bigint | null {
  const match = amount.trim().match(/^(\d+)(?:\.(\d{1,2}))?$/);
  if (!match) return null;
  const whole = BigInt(match[1]);
  const frac = BigInt((match[2] ?? '').padEnd(2, '0'));
  return whole * 100n + frac;
}

export function computeMemberShare(
  claimed: string | null | undefined,
  approved: string | null | undefined,
  currency: string | null | undefined,
): FormattedMoney {
  if (!claimed || approved === null || approved === undefined) {
    return { text: 'Undetermined (Null)', isUnknown: true, isZero: false };
  }
  const claimedMinor = toMinorUnits(claimed);
  const approvedMinor = toMinorUnits(approved);
  if (claimedMinor === null || approvedMinor === null) {
    return { text: 'Undetermined (Null)', isUnknown: true, isZero: false };
  }
  const diff = claimedMinor > approvedMinor ? claimedMinor - approvedMinor : 0n;
  const major = `${diff / 100n}.${String(diff % 100n).padStart(2, '0')}`;
  return formatMoney(major, currency);
}

export function validateUploadFile(file: { name: string; size: number }): string | null {
  const lower = file.name.toLowerCase();
  const hasAllowedExt = ALLOWED_UPLOAD_EXTENSIONS.some((ext) => lower.endsWith(ext));
  if (!hasAllowedExt) {
    return `${file.name}: unsupported file type. Use TXT, PDF, PNG, or JPEG.`;
  }
  if (file.size <= 0) {
    return `${file.name}: file is empty.`;
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return `${file.name}: exceeds the 5 MiB size limit.`;
  }
  return null;
}

export function resolvePolicySourceLabel(
  policies: PolicySummary[],
  policyId: string | null | undefined,
  policyVersion: string | null | undefined,
): { label: string; kind: 'synthetic' | 'public' | 'unresolved' } {
  if (!policyId) {
    return { label: 'Unresolved Policy Scope', kind: 'unresolved' };
  }
  const match = policies.find(
    (p) => p.policy_id === policyId && (!policyVersion || p.policy_version === policyVersion),
  );
  if (!match) {
    return { label: `Unverified Scope (${policyId})`, kind: 'unresolved' };
  }
  if (match.status === 'Searchable only') return { label: 'Searchable only', kind: 'unresolved' };
  if (match.source_type === 'public_policy') {
    return { label: 'Public Policy Excerpt', kind: 'public' };
  }
  return { label: 'Synthetic Demo Policy', kind: 'synthetic' };
}
