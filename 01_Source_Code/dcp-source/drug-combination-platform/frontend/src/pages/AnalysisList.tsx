import { Link } from 'react-router-dom';
import { useAnalyses } from '@/hooks/useApi';
import { PageHeader } from '@/components/layout/AppShell';
import {
  Badge,
  Button,
  EmptyState,
  Panel,
  PanelBody,
  Spinner,
  Banner,
} from '@/components/ui/primitives';
import { SUMMARY_CLASS } from '@/lib/evidence';
import { formatDateTime, titleCase } from '@/lib/format';
import type { SummaryCategory } from '@/types/api';

export function AnalysisListPage() {
  const { data, isLoading, isError, error } = useAnalyses();

  if (isLoading) return <Spinner label="Loading assessments…" />;
  if (isError || !data) {
    return (
      <Banner tone="risk" title="Could not load assessments">
        {(error as Error)?.message}
      </Banner>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow="History"
        title="Assessments"
        description="Every assessment is persisted with its stage log, evidence records and graph."
        actions={
          <Link to="/new">
            <Button variant="primary">New assessment</Button>
          </Link>
        }
      />
      <Panel>
        {data.length === 0 ? (
          <PanelBody>
            <EmptyState title="No assessments recorded yet" />
          </PanelBody>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="border-b border-line bg-mist text-left">
                  {['Pair', 'Outcome', 'Findings', 'Evidence', 'Started', 'Status'].map((h) => (
                    <th
                      key={h}
                      className="px-4 py-2.5 font-mono text-2xs font-medium uppercase tracking-[0.1em] text-ink-muted"
                    >
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.map((row) => (
                  <tr key={row.analysis_id} className="border-b border-line hover:bg-mist">
                    <td className="px-4 py-3">
                      <Link
                        to={`/analyses/${row.analysis_id}`}
                        className="font-medium text-ink hover:text-accent-deep hover:underline"
                      >
                        {row.ingredient_a_name ?? row.analysis_id} + {row.ingredient_b_name ?? '—'}
                      </Link>
                      <p className="font-mono text-2xs text-ink-faint">{row.analysis_id}</p>
                    </td>
                    <td className="px-4 py-3">
                      {row.summary_category ? (
                        <Badge className={SUMMARY_CLASS[row.summary_category as SummaryCategory]}>
                          {row.summary_label}
                        </Badge>
                      ) : (
                        <span className="text-ink-faint">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3 tabular-nums text-ink-soft">{row.n_findings}</td>
                    <td className="px-4 py-3 tabular-nums text-ink-soft">{row.n_evidence}</td>
                    <td className="px-4 py-3 text-xs text-ink-muted">
                      {formatDateTime(row.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge
                        className={
                          row.status === 'failed'
                            ? 'border-risk/40 bg-risk-soft text-risk'
                            : row.status === 'completed'
                              ? 'border-supported/30 bg-supported-soft text-supported'
                              : undefined
                        }
                      >
                        {titleCase(row.status)}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}
