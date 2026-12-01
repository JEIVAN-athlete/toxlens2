import { useAnalysis } from './common';
import { MoleculeCard } from '@/components/molecule/MoleculeCard';
import {
  Badge,
  Banner,
  BulletList,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
} from '@/components/ui/primitives';
import { GradeBadge } from '@/components/evidence/EvidenceBits';
import {
  DIMENSION_STATUS_CLASS,
  SUMMARY_CLASS,
  dimensionStatusLabel,
} from '@/lib/evidence';

export function OverviewSection() {
  const result = useAnalysis();
  const assessment = result.assessment;

  return (
    <div className="space-y-5">
      {assessment ? (
        <Panel>
          <PanelHeader
            eyebrow="Research prioritisation label"
            title={assessment.summary.label}
            subtitle={assessment.summary.meaning}
            actions={<Badge className={SUMMARY_CLASS[assessment.summary.category]}>{assessment.summary.label}</Badge>}
          />
          <PanelBody className="space-y-4">
            <div>
              <SectionTitle hint="The explicit rules that produced this label.">
                How this label was derived
              </SectionTitle>
              <BulletList items={assessment.summary.rationale} />
              <p className="mt-2 max-w-prose text-xs text-ink-muted">
                {assessment.summary.rule_basis}
              </p>
            </div>
            <Banner tone="caution" title="Scope of this label">
              {assessment.summary.disclaimer}
            </Banner>
          </PanelBody>
        </Panel>
      ) : null}

      {assessment ? (
        <Panel>
          <PanelHeader
            title="Assessment dimensions"
            subtitle={assessment.no_single_score_rationale}
          />
          <PanelBody>
            <div className="grid gap-3 md:grid-cols-2">
              {assessment.dimensions.map((dim) => (
                <article key={dim.key} className="border border-line bg-paper px-4 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <h4 className="text-sm font-semibold text-ink">{dim.label}</h4>
                    <Badge
                      className={
                        DIMENSION_STATUS_CLASS[dim.status] ?? DIMENSION_STATUS_CLASS.not_evaluated
                      }
                    >
                      {dimensionStatusLabel(dim.status)}
                    </Badge>
                  </div>
                  <p className="mt-1.5 text-sm text-ink-soft">{dim.headline}</p>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <GradeBadge grade={dim.governing_grade} short />
                    <span className="font-mono text-2xs text-ink-faint">
                      {dim.n_findings} finding{dim.n_findings === 1 ? '' : 's'}
                    </span>
                  </div>
                  {dim.gaps.length > 0 ? (
                    <details className="mt-2.5">
                      <summary className="cursor-pointer font-mono text-2xs uppercase tracking-[0.1em] text-caution">
                        {dim.gaps.length} gap{dim.gaps.length === 1 ? '' : 's'}
                      </summary>
                      <div className="mt-2">
                        <BulletList items={dim.gaps} tone="caution" icon="◦" />
                      </div>
                    </details>
                  ) : null}
                </article>
              ))}
            </div>
          </PanelBody>
        </Panel>
      ) : null}

        {assessment && assessment.recommended_investigations.length > 0 ? (
        <Panel>
          <PanelHeader
            title="Recommended investigations"
            subtitle="Consolidated across every module, in the order the modules produced them."
          />
          <PanelBody>
            <ol className="space-y-2">
              {assessment.recommended_investigations.map((item, i) => (
                <li key={i} className="flex gap-3 text-sm text-ink-soft">
                  <span className="font-mono text-2xs tabular-nums text-accent-deep">
                    {String(i + 1).padStart(2, '0')}
                  </span>
                  <span className="max-w-prose">{item}</span>
                </li>
              ))}
            </ol>
          </PanelBody>
        </Panel>
      ) : null}
    </div>
  );
}