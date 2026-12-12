// Calls to the FastAPI backend. Base URL comes from VITE_API_BASE_URL.
import type {
  AdjudicationResponse,
  ClaimIntake,
  PolicyCatalogResponse,
  PolicySummary,
} from '../types/claims.ts';

const RAW_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? 'http://127.0.0.1:8000';
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '');

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === 'string' && payload.detail.trim()) {
      return new ApiError(response.status, payload.detail);
    }
  } catch {
    // Non-JSON error body; fall back to HTTP status text.
  }
  return new ApiError(response.status, `Request failed with HTTP ${response.status}`);
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init);
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

export async function fetchPolicies(signal?: AbortSignal): Promise<PolicyCatalogResponse> {
  return requestJson<PolicyCatalogResponse>('/api/v1/policies', { signal });
}

// An anonymous id kept in this browser, so the server can limit submissions per user.
function clientId() {
  let id = localStorage.getItem('claims-client-id');
  if (!id) {
    // randomUUID only exists on https and localhost.
    id = crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    localStorage.setItem('claims-client-id', id);
  }
  return id;
}

/** Send the form and its documents together. Files are not stored on the server. */
export function createClaim(claim: ClaimIntake, files: File[]) {
  const body = new FormData();
  body.append('claim', JSON.stringify(claim));
  for (const file of files) {
    body.append('files', file);
  }
  const headers = { 'X-Client-Id': clientId() };
  return requestJson<SavedClaim>('/api/v1/claims', { method: 'POST', body, headers });
}

export interface StageProgress {
  key: string;
  label: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
}

export interface ClaimSummary {
  id: string;
  claim_id: string;
  patient_name?: string | null;
  provider?: string | null;
  created_at: string;
  adjudication_status: 'pending' | 'processing' | 'completed' | 'failed';
  progress: number;
  decision: AdjudicationResponse['decision'] | null;
  claimed_amount?: string | null;
  approved_amount: string | null;
  currency: string | null;
  error_message?: string | null;
}

export interface SavedClaim extends ClaimSummary {
  steps: StageProgress[];
  result: AdjudicationResponse | null;
}

export function listClaims(search: string, decision: string, signal?: AbortSignal) {
  const params = new URLSearchParams({ search });
  if (decision) params.set('decision', decision);
  return requestJson<ClaimSummary[]>('/api/v1/claims?' + params, { signal });
}

export const readClaim = (id: string, signal?: AbortSignal) =>
  requestJson<SavedClaim>('/api/v1/claims/' + encodeURIComponent(id), { signal });

export const deleteClaim = (id: string) =>
  requestJson<{ deleted: boolean; id: string }>('/api/v1/claims/' + encodeURIComponent(id), {
    method: 'DELETE',
  });

function policyPath(policy: Pick<PolicySummary, 'policy_id' | 'policy_version'>) {
  return '/api/v1/policies/' + encodeURIComponent(policy.policy_id) + '/' + encodeURIComponent(policy.policy_version);
}

/** One result of the hybrid (dense + BM25) policy search. */
export interface PolicyHit {
  record_id: string;
  excerpt: string;
  section?: string | null;
  citation: { clause_id: string; page?: number | null } | null;
  relevance_score: number;
  dense_score?: number | null;
  bm25_score?: number | null;
  binding: boolean;
  source_type: string;
}

export function searchPolicy(policy: PolicySummary, query: string) {
  return requestJson<PolicyHit[]>(policyPath(policy) + '/search?' + new URLSearchParams({ q: query }));
}

/** A synthetic sample claim that can be loaded into the form. Inputs only. */
export interface SampleCase {
  case: string;
  patient_name: string | null;
  procedure: string | null;
  files: string[];
}

export const listSamples = (signal?: AbortSignal) => requestJson<SampleCase[]>('/api/v1/samples', { signal });

/** Download the sample's form and documents, ready to put into the New Claim page. */
export async function loadSample(sample: SampleCase): Promise<{ claim: ClaimIntake; files: File[] }> {
  const base = '/api/v1/samples/' + encodeURIComponent(sample.case) + '/';
  const claim = await requestJson<ClaimIntake>(base + 'form.json');
  const files = await Promise.all(
    sample.files.map(async (name) => {
      const response = await fetch(`${API_BASE_URL}${base}${encodeURIComponent(name)}`);
      if (!response.ok) throw await parseError(response);
      const blob = await response.blob();
      return new File([blob], name, { type: blob.type });
    }),
  );
  return { claim, files };
}
