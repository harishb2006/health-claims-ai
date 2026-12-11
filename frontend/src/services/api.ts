import type {
  AdjudicationResponse,
  ClaimIntake,
  DemoClaimsResponse,
  DocumentExtractionResponse,
  PolicyCatalogResponse,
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

export async function adjudicateClaim(
  claim: ClaimIntake,
  files: File[] = [],
  signal?: AbortSignal,
): Promise<AdjudicationResponse> {
  if (files.length > 0) {
    const formData = new FormData();
    formData.append('claim', JSON.stringify(claim));
    for (const file of files) {
      formData.append('files', file);
    }
    return requestJson<AdjudicationResponse>('/api/v1/claims/adjudicate', {
      method: 'POST',
      body: formData,
      signal,
    });
  }

  return requestJson<AdjudicationResponse>('/api/v1/claims/adjudicate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(claim),
    signal,
  });
}
