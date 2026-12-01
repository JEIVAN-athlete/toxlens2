/** Presentation rules for evidence semantics.
 *
 * Colour in this interface carries meaning, so the mapping lives in one place:
 * experimental grades read as supported, computational and hypothetical grades
 * read as neutral or cautionary, and "no evidence" is given a visible treatment
 * of its own rather than being hidden.
 */
import type { ConcernLevel, EvidenceGrade, SummaryCategory } from '@/types/api';

export const GRADE_LABEL: Record<EvidenceGrade, string> = {
  human_clinical: 'Human clinical',
  human_observational: 'Human observational',
  animal_in_vivo: 'Animal in vivo',
  in_vitro: 'In vitro',
  computational_prediction: 'Computational prediction',
  mechanistic_hypothesis: 'Mechanistic hypothesis',
  no_evidence: 'No evidence found',
};

export const GRADE_SHORT: Record<EvidenceGrade, string> = {
  human_clinical: 'Clinical',
  human_observational: 'Observational',
  animal_in_vivo: 'Animal',
  in_vitro: 'In vitro',
  computational_prediction: 'Computed',
  mechanistic_hypothesis: 'Hypothesis',
  no_evidence: 'None',
};

export const GRADE_ORDER: EvidenceGrade[] = [
  'human_clinical',
  'human_observational',
  'animal_in_vivo',
  'in_vitro',
  'computational_prediction',
  'mechanistic_hypothesis',
  'no_evidence',
];

/** Tailwind classes per grade. Experimental grades are the only ones in green. */
export const GRADE_CLASS: Record<EvidenceGrade, string> = {
  human_clinical: 'bg-supported-soft text-supported border-supported/30',
  human_observational: 'bg-supported-soft text-supported border-supported/25',
  animal_in_vivo: 'bg-accent-soft text-accent-deep border-accent/30',
  in_vitro: 'bg-accent-soft text-accent-deep border-accent/25',
  computational_prediction: 'bg-neutralsig-soft text-neutralsig border-neutralsig/30',
  mechanistic_hypothesis: 'bg-caution-soft text-caution border-caution/30',
  no_evidence: 'bg-mist-deep text-ink-muted border-line-strong',
};

export const GRADE_DOT: Record<EvidenceGrade, string> = {
  human_clinical: 'bg-supported',
  human_observational: 'bg-supported/70',
  animal_in_vivo: 'bg-accent',
  in_vitro: 'bg-accent/70',
  computational_prediction: 'bg-neutralsig',
  mechanistic_hypothesis: 'bg-caution',
  no_evidence: 'bg-line-strong',
};

export function isExperimentalGrade(grade: EvidenceGrade): boolean {
  return (
    grade === 'human_clinical' ||
    grade === 'human_observational' ||
    grade === 'animal_in_vivo' ||
    grade === 'in_vitro'
  );
}

export const CONCERN_LABEL: Record<ConcernLevel, string> = {
  significant: 'Significant',
  concern: 'Concern',
  monitor: 'Monitor',
  informational: 'Informational',
  none: 'None identified',
};

export const CONCERN_CLASS: Record<ConcernLevel, string> = {
  significant: 'bg-risk-soft text-risk border-risk/30',
  concern: 'bg-risk-soft text-risk border-risk/25',
  monitor: 'bg-caution-soft text-caution border-caution/30',
  informational: 'bg-neutralsig-soft text-neutralsig border-neutralsig/30',
  none: 'bg-supported-soft text-supported border-supported/25',
};

export const SUMMARY_CLASS: Record<SummaryCategory, string> = {
  promising_evidence_profile: 'bg-supported-soft text-supported border-supported/30',
  further_investigation_required: 'bg-caution-soft text-caution border-caution/30',
  significant_concerns_identified: 'bg-risk-soft text-risk border-risk/30',
  insufficient_evidence: 'bg-neutralsig-soft text-neutralsig border-neutralsig/30',
};

/** Dimension status vocabulary used by the assessment layer. */
export const DIMENSION_STATUS_CLASS: Record<string, string> = {
  supported: 'bg-supported-soft text-supported border-supported/30',
  concern: 'bg-risk-soft text-risk border-risk/30',
  significant: 'bg-risk-soft text-risk border-risk/30',
  monitor: 'bg-caution-soft text-caution border-caution/30',
  insufficient_evidence: 'bg-neutralsig-soft text-neutralsig border-neutralsig/30',
  not_evaluated: 'bg-mist-deep text-ink-muted border-line-strong',
  none_identified: 'bg-supported-soft text-supported border-supported/25',
};

export function dimensionStatusLabel(status: string): string {
  return status
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ');
}

export const SOURCE_STATUS_CLASS: Record<string, string> = {
  ok: 'bg-supported-soft text-supported border-supported/30',
  empty: 'bg-caution-soft text-caution border-caution/30',
  unavailable: 'bg-risk-soft text-risk border-risk/30',
  disabled: 'bg-mist-deep text-ink-muted border-line-strong',
};

export const NODE_TYPE_COLOR: Record<string, string> = {
  ActiveIngredient: '#0B1F3A',
  ChemicalStructure: '#1B3557',
  TherapeuticTarget: '#0E7C86',
  BiologicalPathway: '#0A5F67',
  Enzyme: '#B26A00',
  Transporter: '#8A5200',
  Mechanism: '#4C6484',
  Interaction: '#B3261E',
  AdverseEffect: '#B3261E',
  ToxicityEndpoint: '#5A6B81',
  Formulation: '#1F7A4D',
  CompatibilityFinding: '#1F7A4D',
  Study: '#4C6484',
  EvidenceSource: '#7B8DA6',
  DoseContext: '#7B8DA6',
};

export function nodeTypeColor(type: string): string {
  return NODE_TYPE_COLOR[type] ?? '#4C6484';
}
