import { Link } from 'react-router-dom';
import { useDashboard } from '@/hooks/useApi';
import { PageHeader } from '@/components/layout/AppShell';
import {
  Badge,
  BulletList,
  Button,
  EmptyState,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
  Spinner,
  StatTile,
  Banner,
} from '@/components/ui/primitives';
import { SUMMARY_CLASS } from '@/lib/evidence';
import { formatRelative, titleCase } from '@/lib/format';
import type { SummaryCategory } from '@/types/api';

export function DashboardPage() {
  const { data, isLoading, isError, error } = useDashboard();

  if (isLoading) return <Spinner label="Loading platform status…" />;
  if (isError || !data) {
    return (
      <Banner tone="risk" title="The backend could not be reached">
        {(error as Error)?.message ??
          'Start the API with `uvicorn app.main:app --reload` and reload this page.'}
      </Banner>
    );
  }

  const { counts, platform, models, recent_analyses: recent } = data;

  return (
    <>
      <PageHeader
        eyebrow="Platform overview"
        title="Combination assessment workspace"
        description={platform.purpose}
        actions={
          <Link to="/new">
            <Button variant="primary">Start new assessment</Button>
          </Link>
        }
      />

      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <StatTile label="Completed" value={counts.completed_analyses} caption="assessments finished" />
        <StatTile label="In progress" value={counts.in_progress_analyses} caption="currently running" />
        <StatTile
          label="Failed"
          value={counts.failed_analyses}
          caption="recorded with their error"
          tone={counts.failed_analyses > 0 ? 'caution' : 'default'}
        />
        <StatTile label="Evidence items" value={counts.evidence_items} caption="stored with provenance" />
        <StatTile
          label="Combination-specific"
          value={counts.combination_specific_evidence}
          caption="pair-level evidence records"
          tone={counts.combination_specific_evidence > 0 ? 'supported' : 'caution'}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
        <Panel>
          <PanelHeader
            title="Recent assessments"
            subtitle="Every run is persisted with its stage log, evidence and graph."
            actions={
              <Link to="/analyses">
                <Button size="sm">View all</Button>
              </Link>
            }
          />
          {recent.length === 0 ? (
            <PanelBody>
              <EmptyState
                title="No assessments yet"
                description="Start with two active pharmaceutical ingredients to produce an evidence-backed assessment."
                action={
                  <Link to="/new">
                    <Button variant="primary">New assessment</Button>
                  </Link>
                }
              />
            </PanelBody>
          ) : (
            <ul>
              {recent.map((row) => (
                <li key={row.analysis_id} className="border-b border-line last:border-0">
                  <Link
                    to={`/analyses/${row.analysis_id}`}
                    className="block px-5 py-3.5 transition-colors duration-fast hover:bg-mist"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-ink">
                        {row.ingredient_a_name ?? '—'}{' '}
                        <span className="text-ink-faint">+</span> {row.ingredient_b_name ?? '—'}
                      </p>
                      <div className="flex items-center gap-1.5">
                        {row.summary_category ? (
                          <Badge className={SUMMARY_CLASS[row.summary_category as SummaryCategory]}>
                            {row.summary_label}
                          </Badge>
                        ) : (
                          <Badge>{titleCase(row.status)}</Badge>
                        )}
                      </div>
                    </div>
                    <p className="mt-1 font-mono text-2xs text-ink-faint">
                      {row.analysis_id} · {formatRelative(row.created_at)} · {row.n_findings}{' '}
                      findings
                    </p>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <div className="space-y-4">
          <Panel>
            <PanelHeader title="Model availability" eyebrow="Predictive layer" />
            <PanelBody className="space-y-3">
              <div className="flex items-baseline justify-between">
                <span className="text-sm text-ink-muted">Single-ingredient endpoints</span>
                <span className="text-xl font-semibold tabular-nums text-ink">
                  {models.n_endpoints_available}
                </span>
              </div>
              <div
                className={`border px-3 py-2.5 text-sm ${
                  models.combination_capability.available
                    ? 'border-supported/30 bg-supported-soft'
                    : 'border-caution/40 bg-caution-soft'
                }`}
              >
                <p className="font-semibold text-ink">
                  Combination prediction:{' '}
                  {models.combination_capability.available ? 'available' : 'not served'}
                </p>
                <p className="mt-1 text-xs text-ink-soft">{models.combination_capability.reason}</p>
              </div>
              <Link to="/models">
                <Button size="sm">Model and dataset detail</Button>
              </Link>
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="Scope limits" eyebrow="What this platform does not do" />
            <PanelBody>
              <BulletList items={platform.scope_limits} tone="caution" icon="◦" />
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="Environment" />
            <PanelBody>
              <SectionTitle>Build</SectionTitle>
              <p className="font-mono text-xs text-ink-soft">
                {platform.name} v{platform.version} · {platform.environment}
              </p>
            </PanelBody>
          </Panel>
        </div>
      </div>
    </>
  );
}
