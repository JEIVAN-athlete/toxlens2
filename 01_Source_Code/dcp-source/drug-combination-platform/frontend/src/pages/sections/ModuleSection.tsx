/** Shared renderer for the PK, PD and formulation workspaces.
 *
 * Each of these is the same shape: findings with grades, named gaps, and the
 * experiments that would close them. Rendering them through one component keeps
 * the "a gap is content" rule in a single place.
 */
import type { ReactNode } from 'react';
import type { ModuleResult } from '@/types/api';
import {
  Banner,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
  StatTile,
} from '@/components/ui/primitives';
import {
  GapPanel,
  ModuleFindings,
  RecommendationPanel,
} from '@/components/evidence/EvidenceBits';
import { evidenceIndex } from './common';
import { isExperimentalGrade } from '@/lib/evidence';

export function ModuleSection({
  module,
  title,
  description,
  emptyTitle,
  emptyDescription,
  children,
}: {
  module?: ModuleResult;
  title: string;
  description: string;
  emptyTitle: string;
  emptyDescription?: string;
  children?: ReactNode;
}) {
  if (!module) {
    return (
      <Banner tone="caution" title={`${title} did not run`}>
        This module produced no output for this assessment.
      </Banner>
    );
  }

  const index = evidenceIndex(module);
  const experimental = module.findings.filter((f) => isExperimentalGrade(f.grade)).length;
  const concerns = module.findings.filter(
    (f) => f.concern_level === 'significant' || f.concern_level === 'concern',
  ).length;

  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader title={title} subtitle={description} />
        <PanelBody>
          <div className="grid gap-3 sm:grid-cols-4">
            <StatTile label="Findings" value={module.findings.length} />
            <StatTile
              label="Experimentally backed"
              value={experimental}
              caption="clinical, animal or in vitro"
              tone={experimental > 0 ? 'supported' : 'caution'}
            />
            <StatTile
              label="Concerns"
              value={concerns}
              tone={concerns > 0 ? 'risk' : 'default'}
            />
            <StatTile
              label="Named gaps"
              value={module.evidence_gaps.length}
              tone={module.evidence_gaps.length > 0 ? 'caution' : 'default'}
            />
          </div>
          {module.inconclusive ? (
            <div className="mt-4">
              <Banner tone="caution" title="This module is inconclusive">
                The sources consulted did not provide enough to characterise this dimension. The
                gaps below state precisely what is missing.
              </Banner>
            </div>
          ) : null}
        </PanelBody>
      </Panel>

      {children}

      <div>
        <SectionTitle hint="Each finding carries its evidence grade and the records behind it.">
          Findings
        </SectionTitle>
        <ModuleFindings
          findings={module.findings}
          evidence={index}
          emptyTitle={emptyTitle}
          emptyDescription={emptyDescription}
        />
      </div>

      <GapPanel
        gaps={module.evidence_gaps}
        description="Absences are reported, not hidden. Each line is something the sources did not establish."
      />
      <RecommendationPanel items={module.recommended_investigations} />
    </div>
  );
}
