/** The analysis workspace.
 *
 * While an assessment runs this shows the backend's real stage log, polled from
 * the status endpoint. Nothing advances on a timer: a stage turns green when the
 * server says it finished, and a stage that fails says so and names its error.
 */
import { NavLink, Outlet, useParams } from 'react-router-dom';
import { useAnalysisResult, useAnalysisStatus } from '@/hooks/useApi';
import { PageHeader } from '@/components/layout/AppShell';
import {
  Badge,
  Banner,
  Button,
  LinkButton,
  Panel,
  PanelBody,
  PanelHeader,
  Spinner,
  cx,
} from '@/components/ui/primitives';
import { SUMMARY_CLASS } from '@/lib/evidence';
import { api } from '@/lib/api';
import { formatDateTime, formatDuration } from '@/lib/format';
import type { StageStatus } from '@/types/api';

const SECTIONS = [
  { to: '', label: 'Overview', end: true },
  { to: 'pk', label: 'PK' },
  { to: 'pd', label: 'PD' },
  { to: 'toxicity', label: 'Toxicity' },
  { to: 'formulation', label: 'Formulation' },
  { to: 'graph', label: 'Evidence graph' },
  { to: 'evidence', label: 'Evidence explorer' },
  { to: 'report', label: 'Report' },
];

function StageRow({ stage }: { stage: StageStatus }) {
  const tone =
    stage.status === 'completed'
      ? 'border-supported bg-supported'
      : stage.status === 'running'
        ? 'border-accent bg-accent animate-pulse'
        : stage.status === 'failed'
          ? 'border-risk bg-risk'
          : stage.status === 'skipped'
            ? 'border-line-strong bg-mist-deep'
            : 'border-line-strong bg-paper';
  return (
    <li className="flex items-center gap-3 py-1.5">
      <span className={cx('h-2.5 w-2.5 shrink-0 border', tone)} aria-hidden />
      <span
        className={cx(
          'flex-1 text-sm',
          stage.status === 'pending' ? 'text-ink-faint' : 'text-ink-soft',
        )}
      >
        {stage.label}
      </span>
      {stage.error ? (
        <span className="max-w-[40ch] truncate text-xs text-risk" title={stage.error}>
          {stage.error}
        </span>
      ) : null}
      <span className="font-mono text-2xs tabular-nums text-ink-faint">
        {stage.status === 'completed' || stage.status === 'failed'
          ? formatDuration(stage.duration_ms)
          : stage.status}
      </span>
    </li>
  );
}

export function AnalysisWorkspace() {
  const { id } = useParams<{ id: string }>();
  const status = useAnalysisStatus(id);
  const terminal = status.data?.status === 'completed' || status.data?.status === 'failed';
  const result = useAnalysisResult(id, terminal);

  if (status.isLoading) return <Spinner label="Loading assessment…" />;
  if (status.isError || !status.data) {
    return (
      <Banner tone="risk" title="Assessment not found">
        {(status.error as Error)?.message ?? 'No assessment exists with this identifier.'}
      </Banner>
    );
  }

  const s = status.data;
  const running = s.status === 'queued' || s.status === 'running';
  const summary = result.data?.assessment?.summary;

  return (
    <>
      <PageHeader
        eyebrow="Combination assessment"
        title={`${s.ingredient_a_name ?? s.analysis_id} + ${s.ingredient_b_name ?? ''}`.trim()}
        description={
          <span className="font-mono text-xs text-ink-faint">
            {s.analysis_id} · started {formatDateTime(s.created_at)}
          </span>
        }
        actions={
          <div className="flex items-center gap-2">
            {summary ? (
              <Badge className={SUMMARY_CLASS[summary.category]}>{summary.label}</Badge>
            ) : (
              <Badge>{s.status}</Badge>
            )}
            {terminal && s.status === 'completed' ? (
              <LinkButton href={api.reportUrl(s.analysis_id, 'markdown')} download>
                Export Markdown
              </LinkButton>
            ) : null}
          </div>
        }
      />

      {running ? (
        <Panel className="mb-6">
          <PanelHeader
            title="Assessment in progress"
            subtitle="Progress reflects the backend's stage log. Each stage reports when the server completes it."
            actions={
              <span className="font-mono text-sm tabular-nums text-ink">
                {s.progress_percent}%
              </span>
            }
          />
          <PanelBody>
            <div className="mb-4 h-1 w-full bg-mist-deep">
              <div
                className="h-1 bg-accent transition-all duration-500"
                style={{ width: `${s.progress_percent}%` }}
              />
            </div>
            <ul className="divide-y divide-line">
              {s.stages.map((stage) => (
                <StageRow key={stage.key} stage={stage} />
              ))}
            </ul>
          </PanelBody>
        </Panel>
      ) : null}

      {s.status === 'failed' ? (
        <div className="mb-6 space-y-4">
          <Banner tone="risk" title={`Assessment failed: ${s.error_code ?? 'unknown error'}`}>
            {s.error_message ?? 'No further detail was recorded.'}
          </Banner>
          <Panel>
            <PanelHeader title="Stage log at the point of failure" />
            <PanelBody>
              <ul className="divide-y divide-line">
                {s.stages.map((stage) => (
                  <StageRow key={stage.key} stage={stage} />
                ))}
              </ul>
            </PanelBody>
          </Panel>
        </div>
      ) : null}

      {terminal && s.status === 'completed' ? (
        <>
          <nav className="mb-5 flex flex-wrap gap-1 border-b border-line" aria-label="Assessment sections">
            {SECTIONS.map((section) => (
              <NavLink
                key={section.to || 'overview'}
                to={section.to}
                end={section.end}
                className={({ isActive }) =>
                  cx(
                    '-mb-px border-b-2 px-3.5 py-2 text-sm transition-colors duration-fast',
                    isActive
                      ? 'border-accent font-medium text-ink'
                      : 'border-transparent text-ink-muted hover:border-line-strong hover:text-ink',
                  )
                }
              >
                {section.label}
              </NavLink>
            ))}
          </nav>
          {result.isLoading ? (
            <Spinner label="Loading assessment result…" />
          ) : result.isError ? (
            <Banner tone="risk" title="The result could not be loaded">
              {(result.error as Error).message}
            </Banner>
          ) : (
            <Outlet context={{ result: result.data }} />
          )}
        </>
      ) : null}

      {running ? (
        <Panel>
          <PanelBody>
            <p className="text-sm text-ink-muted">
              Results appear here as soon as the workflow finishes. You can leave this page — the
              assessment continues server-side and is persisted.
            </p>
            <Button className="mt-3" size="sm" onClick={() => void status.refetch()}>
              Refresh now
            </Button>
          </PanelBody>
        </Panel>
      ) : null}
    </>
  );
}
