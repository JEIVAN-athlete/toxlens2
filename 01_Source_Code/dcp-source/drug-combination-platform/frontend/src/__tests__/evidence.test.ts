/** The presentation rules that carry scientific meaning. */
import { describe, expect, it } from 'vitest';
import {
  GRADE_CLASS,
  GRADE_LABEL,
  GRADE_ORDER,
  SUMMARY_CLASS,
  isExperimentalGrade,
} from '@/lib/evidence';
import type { EvidenceGrade } from '@/types/api';

describe('evidence grade presentation', () => {
  it('labels every grade the backend can emit', () => {
    const backendGrades: EvidenceGrade[] = [
      'human_clinical',
      'human_observational',
      'animal_in_vivo',
      'in_vitro',
      'computational_prediction',
      'mechanistic_hypothesis',
      'no_evidence',
    ];
    for (const grade of backendGrades) {
      expect(GRADE_LABEL[grade]).toBeTruthy();
      expect(GRADE_CLASS[grade]).toBeTruthy();
    }
  });

  it('orders grades strongest first, matching the backend ranking', () => {
    expect(GRADE_ORDER[0]).toBe('human_clinical');
    expect(GRADE_ORDER[GRADE_ORDER.length - 1]).toBe('no_evidence');
    expect(GRADE_ORDER.indexOf('in_vitro')).toBeLessThan(
      GRADE_ORDER.indexOf('computational_prediction'),
    );
  });

  it('treats only measured grades as experimental', () => {
    expect(isExperimentalGrade('human_clinical')).toBe(true);
    expect(isExperimentalGrade('in_vitro')).toBe(true);
    expect(isExperimentalGrade('computational_prediction')).toBe(false);
    expect(isExperimentalGrade('mechanistic_hypothesis')).toBe(false);
    expect(isExperimentalGrade('no_evidence')).toBe(false);
  });

  it('never renders a hypothesis in the colour reserved for supported findings', () => {
    expect(GRADE_CLASS.mechanistic_hypothesis).not.toContain('supported');
    expect(GRADE_CLASS.computational_prediction).not.toContain('supported');
    expect(GRADE_CLASS.human_clinical).toContain('supported');
  });

  it('gives each summary category a distinct treatment', () => {
    expect(SUMMARY_CLASS.significant_concerns_identified).toContain('risk');
    expect(SUMMARY_CLASS.promising_evidence_profile).toContain('supported');
    expect(SUMMARY_CLASS.insufficient_evidence).not.toContain('supported');
  });
});
