import type {
  AdjudicationResponse,
  ClaimIntake,
  DemoClaimsResponse,
  DocumentExtractionResponse,
  PolicyCatalogResponse,
  PolicySummary,
  PolicyClauseSummary,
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

export async function checkHealth(signal?: AbortSignal): Promise<{ status: 'ok' }> {
  return requestJson<{ status: 'ok' }>('/health', { signal });
}

export async function fetchPolicies(signal?: AbortSignal): Promise<PolicyCatalogResponse> {
  return requestJson<PolicyCatalogResponse>('/api/v1/policies', { signal });
}

export async function fetchDemoClaims(signal?: AbortSignal): Promise<DemoClaimsResponse> {
  return requestJson<DemoClaimsResponse>('/api/v1/demo/claims', { signal });
}

export async function extractDocument(
  file: File,
  documentId?: string,
  signal?: AbortSignal,
): Promise<DocumentExtractionResponse> {
  const formData = new FormData();
  formData.append('file', file);
  if (documentId?.trim()) {
    formData.append('document_id', documentId.trim());
  }
  return requestJson<DocumentExtractionResponse>('/api/v1/documents/extract', {
    method: 'POST',
    body: formData,
    signal,
  });
}

export async function createClaim(
  claim: ClaimIntake,
  files: File[] = [],
  signal?: AbortSignal,
): Promise<SavedClaim> {
  if (files.length > 0) {
    const formData = new FormData();
    formData.append('claim', JSON.stringify(claim));
    for (const file of files) {
      formData.append('files', file);
    }
    return requestJson<SavedClaim>('/api/v1/claims', {
      method: 'POST',
      body: formData,
      signal,
    });
  }

  return requestJson<SavedClaim>('/api/v1/claims', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(claim),
    signal,
  });
}

export interface StageProgress {
  key: string;
  label: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
}

export interface ClaimSummary {
  id: string;
  claim_id: string;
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

export function listClaims(
  search: string,
  decision: string,
  before?: string,
  signal?: AbortSignal,
  dateFrom?: string,
  dateTo?: string,
) {
  const params = new URLSearchParams({ search });
  if (decision) params.set('decision', decision);
  if (before) params.set('before', before);
  if (dateFrom) params.set('date_from', dateFrom);
  if (dateTo) params.set('date_to', dateTo);
  return requestJson<ClaimSummary[]>('/api/v1/claims?' + params, { signal });
}

export const readClaim = (id: string, signal?: AbortSignal) =>
  requestJson<SavedClaim>('/api/v1/claims/' + encodeURIComponent(id), { signal });

export const deleteClaim = (id: string) =>
  requestJson<{ deleted: boolean; id: string }>('/api/v1/claims/' + encodeURIComponent(id), {
    method: 'DELETE',
  });

export function uploadPolicy(body: FormData, adminKey: string) {
  return requestJson<PolicySummary>('/api/v1/policies', {
    method: 'POST', body, headers: { 'X-Admin-Key': adminKey },
  });
}

function policyPath(policy: Pick<PolicySummary, 'policy_id' | 'policy_version'>) {
  return '/api/v1/policies/' + encodeURIComponent(policy.policy_id) + '/' + encodeURIComponent(policy.policy_version);
}

export function policyIndexProgress(id: string, version: string, signal: AbortSignal) {
  return requestJson<{ indexed: number; total: number }>(
    policyPath({ policy_id: id, policy_version: version }) + '/progress', { signal },
  );
}

export function indexedClauses(policy: PolicySummary, signal: AbortSignal) {
  return requestJson<PolicyClauseSummary[]>(policyPath(policy) + '/clauses', { signal });
}

export interface PolicyHit {
  record_id: string;
  citation: { page: number | null };
  excerpt: string;
  relevance_score: number;
}

export function searchPolicy(policy: PolicySummary, query: string) {
  return requestJson<PolicyHit[]>(policyPath(policy) + '/search?' + new URLSearchParams({ q: query }));
}
