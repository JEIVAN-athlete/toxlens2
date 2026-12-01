import { useOutletContext } from 'react-router-dom';
import type { AnalysisResult, EvidenceItem, ModuleResult } from '@/types/api';

export function useAnalysis(): AnalysisResult {
  return useOutletContext<{ result: AnalysisResult }>().result;
}

/** Index a module's evidence by id so findings can resolve their own sources. */
export function evidenceIndex(module?: ModuleResult): Record<string, EvidenceItem> {
  const index: Record<string, EvidenceItem> = {};
  (module?.evidence ?? []).forEach((item) => {
    index[item.id] = item;
  });
  return index;
}

export function allEvidenceIndex(result: AnalysisResult): Record<string, EvidenceItem> {
  const index: Record<string, EvidenceItem> = {};
  Object.values(result.modules ?? {}).forEach((module) => {
    module?.evidence.forEach((item) => {
      index[item.id] = item;
    });
  });
  return index;
}
