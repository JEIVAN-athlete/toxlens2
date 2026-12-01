/** Typed API client.
 *
 * Calls are made against a relative `/api` path so the deployed bundle carries
 * no hostname; Vite proxies to the backend in development. Every failure is
 * surfaced as an `ApiRequestError` carrying the backend's structured error code,
 * because the UI distinguishes "not found" from "source unavailable" from
 * "validation failed", and a thrown string would lose that.
 */
import type {
  AnalysisResult,
  AnalysisStatusResponse,
  AnalysisSummaryRow,
  ApiError,
  DashboardResponse,
  EvidenceResponse,
  GraphResponse,
  HealthResponse,
  ModelsStatus,
  ReferenceMetadata,
  ResolvePairResponse,
  ResolveResponse,
  Suggestion,
} from '@/types/api';

const BASE = '/api/v1';

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail?: Record<string, unknown> | null;

  constructor(status: number, payload: Partial<ApiError>) {
    super(payload.message ?? `Request failed with status ${status}`);
    this.name = 'ApiRequestError';
    this.status = status;
    this.code = payload.code ?? 'unknown_error';
    this.detail = payload.detail ?? null;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let payload: Partial<ApiError> = {};
    try {
      payload = (await response.json()) as Partial<ApiError>;
    } catch {
      payload = { message: response.statusText };
    }
    throw new ApiRequestError(response.status, payload);
  }

  const contentType = response.headers.get('content-type') ?? '';
  if (contentType.includes('application/json')) {
    return (await response.json()) as T;
  }
  return (await response.text()) as unknown as T;
}

export interface AnalysisCreatePayload {
  ingredient_a: string;
  ingredient_b: string;
  therapeutic_area?: string | null;
  research_objective?: string | null;
  dosage_form?: string | null;
  additional_context?: string | null;
}

export interface EvidenceQuery {
  grade?: string;
  source_type?: string;
  combination_only?: boolean;
  experimental_only?: boolean;
  search?: string;
  limit?: number;
}

export const api = {
  health: () => request<HealthResponse>('/health'),
  dashboard: () => request<DashboardResponse>('/dashboard'),
  modelsStatus: () => request<ModelsStatus>('/models/status'),
  referenceMetadata: () => request<ReferenceMetadata>('/reference/metadata'),

  suggest: (query: string) =>
    request<Suggestion[]>(`/drugs/suggest?q=${encodeURIComponent(query)}`),

  resolve: (query: string) =>
    request<ResolveResponse>('/drugs/resolve', {
      method: 'POST',
      body: JSON.stringify({ query }),
    }),

  resolvePair: (a: string, b: string) =>
    request<ResolvePairResponse>('/drugs/resolve-pair', {
      method: 'POST',
      body: JSON.stringify({ a: { query: a }, b: { query: b } }),
    }),

  startAnalysis: (payload: AnalysisCreatePayload) =>
    request<AnalysisStatusResponse>('/analysis/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listAnalyses: () => request<AnalysisSummaryRow[]>('/analysis'),
  analysisStatus: (id: string) => request<AnalysisStatusResponse>(`/analysis/${id}`),
  analysisResult: (id: string) => request<AnalysisResult>(`/analysis/${id}/result`),
  analysisGraph: (id: string) => request<GraphResponse>(`/analysis/${id}/graph`),

  analysisEvidence: (id: string, query: EvidenceQuery = {}) => {
    const params = new URLSearchParams();
    if (query.grade) params.set('grade', query.grade);
    if (query.source_type) params.set('source_type', query.source_type);
    if (query.combination_only) params.set('combination_only', 'true');
    if (query.experimental_only) params.set('experimental_only', 'true');
    if (query.search) params.set('search', query.search);
    if (query.limit) params.set('limit', String(query.limit));
    const qs = params.toString();
    return request<EvidenceResponse>(`/analysis/${id}/evidence${qs ? `?${qs}` : ''}`);
  },

  analysisReportMarkdown: (id: string) => request<string>(`/analysis/${id}/report`),

  reportUrl: (id: string, format: 'markdown' | 'pdf') =>
    `${BASE}/analysis/${id}/report${format === 'pdf' ? '?format=pdf' : ''}`,
};
