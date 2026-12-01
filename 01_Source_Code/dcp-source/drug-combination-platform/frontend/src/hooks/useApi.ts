/** TanStack Query hooks.
 *
 * The analysis-status hook polls while work is in flight and stops the moment
 * the backend reports a terminal state, so progress in the UI is the backend's
 * real stage log rather than an animation on a timer.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, type AnalysisCreatePayload, type EvidenceQuery } from '@/lib/api';

export const queryKeys = {
  health: ['health'] as const,
  dashboard: ['dashboard'] as const,
  models: ['models'] as const,
  reference: ['reference'] as const,
  analyses: ['analyses'] as const,
  status: (id: string) => ['analysis', id, 'status'] as const,
  result: (id: string) => ['analysis', id, 'result'] as const,
  graph: (id: string) => ['analysis', id, 'graph'] as const,
  evidence: (id: string, q: EvidenceQuery) => ['analysis', id, 'evidence', q] as const,
  report: (id: string) => ['analysis', id, 'report'] as const,
  suggest: (q: string) => ['suggest', q] as const,
};

export function useHealth() {
  return useQuery({ queryKey: queryKeys.health, queryFn: api.health, refetchInterval: 60_000 });
}

export function useDashboard() {
  return useQuery({ queryKey: queryKeys.dashboard, queryFn: api.dashboard });
}

export function useModelsStatus() {
  return useQuery({ queryKey: queryKeys.models, queryFn: api.modelsStatus });
}

export function useReferenceMetadata() {
  return useQuery({
    queryKey: queryKeys.reference,
    queryFn: api.referenceMetadata,
    staleTime: Infinity,
  });
}

export function useAnalyses() {
  return useQuery({ queryKey: queryKeys.analyses, queryFn: api.listAnalyses });
}

export function useSuggestions(query: string) {
  return useQuery({
    queryKey: queryKeys.suggest(query),
    queryFn: () => api.suggest(query),
    enabled: query.trim().length >= 2,
    staleTime: 60_000,
  });
}

export function useStartAnalysis() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (payload: AnalysisCreatePayload) => api.startAnalysis(payload),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: queryKeys.analyses });
      void client.invalidateQueries({ queryKey: queryKeys.dashboard });
    },
  });
}

/** Polls only while the analysis is queued or running. */
export function useAnalysisStatus(id: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.status(id ?? ''),
    queryFn: () => api.analysisStatus(id as string),
    enabled: Boolean(id) && enabled,
    refetchInterval: (query) => {
      const state = query.state.data?.status;
      return state === 'queued' || state === 'running' ? 1500 : false;
    },
  });
}

export function useAnalysisResult(id: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.result(id ?? ''),
    queryFn: () => api.analysisResult(id as string),
    enabled: Boolean(id) && enabled,
  });
}

export function useAnalysisGraph(id: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.graph(id ?? ''),
    queryFn: () => api.analysisGraph(id as string),
    enabled: Boolean(id) && enabled,
  });
}

export function useAnalysisEvidence(id: string | undefined, query: EvidenceQuery) {
  return useQuery({
    queryKey: queryKeys.evidence(id ?? '', query),
    queryFn: () => api.analysisEvidence(id as string, query),
    enabled: Boolean(id),
  });
}

export function useAnalysisReport(id: string | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.report(id ?? ''),
    queryFn: () => api.analysisReportMarkdown(id as string),
    enabled: Boolean(id) && enabled,
  });
}
