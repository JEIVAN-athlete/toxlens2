/** Graph, evidence explorer and report sections. */
import { useMemo, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useAnalysisEvidence, useAnalysisGraph, useAnalysisReport } from '@/hooks/useApi';
import { useAnalysis } from './common';
import { EvidenceGraphView } from '@/components/graph/EvidenceGraphView';
import { CategoryBarChart } from '@/components/charts/Charts';
import {
  Badge,
  Banner,
  Button,
  EmptyState,
  LinkButton,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
  Spinner,
  StatTile,
  TextField,
  cx,
} from '@/components/ui/primitives';
import { EvidenceListRow, GradeDistribution, ProvenanceLine } from '@/components/evidence/EvidenceBits';
import { GRADE_LABEL, nodeTypeColor } from '@/lib/evidence';
import { api } from '@/lib/api';
import { titleCase } from '@/lib/format';
import type { EvidenceGrade, EvidenceListItem } from '@/types/api';

export function GraphSection() {
  const { id } = useParams<{ id: string }>();
  const graph = useAnalysisGraph(id);
  const evidence = useAnalysisEvidence(id, { limit: 500 });

  const evidenceById = useMemo(() => {
    const index: Record<string, EvidenceListItem> = {};
    (evidence.data?.items ?? []).forEach((item) => {
      index[item.evidence_id] = item;
    });
    return index;
  }, [evidence.data]);

  if (graph.isLoading) return <Spinner label="Loading evidence graph…" />;
  if (graph.isError || !graph.data) {
    return (
      <Banner tone="risk" title="The graph could not be loaded">
        {(graph.error as Error)?.message}
      </Banner>
    );
  }

  const stats = graph.data.statistics;

  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader
          eyebrow={`Graph backend: ${graph.data.backend}`}
          title="Evidence knowledge graph"
          subtitle="Entities and relationships built from this assessment's findings. Every relationship carries the evidence grade behind it, and selecting one shows its provenance."
        />
        <PanelBody>
          <div className="grid gap-3 sm:grid-cols-4">
            <StatTile label="Nodes" value={stats.n_nodes} />
            <StatTile label="Relationships" value={stats.n_edges} />
            <StatTile label="Node types" value={Object.keys(stats.nodes_by_type).length} />
            <StatTile label="Relationship types" value={Object.keys(stats.edges_by_type).length} />
          </div>
          <div className="mt-4">
            <SectionTitle>Relationships by evidence grade</SectionTitle>
            <GradeDistribution counts={stats.edges_by_evidence_grade} />
          </div>
        </PanelBody>
      </Panel>

      <EvidenceGraphView graph={graph.data} evidenceById={evidenceById} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel>
          <PanelHeader title="Nodes by type" />
          <PanelBody>
            <CategoryBarChart data={stats.nodes_by_type} colorFor={nodeTypeColor} height={280} />
          </PanelBody>
        </Panel>
        <Panel>
          <PanelHeader title="Relationships by type" />
          <PanelBody>
            <CategoryBarChart data={stats.edges_by_type} height={280} />
          </PanelBody>
        </Panel>
      </div>
    </div>
  );
}

export function EvidenceSection() {
  const { id } = useParams<{ id: string }>();
  const [search, setSearch] = useState('');
  const [grade, setGrade] = useState<string>('');
  const [sourceType, setSourceType] = useState<string>('');
  const [combinationOnly, setCombinationOnly] = useState(false);
  const [experimentalOnly, setExperimentalOnly] = useState(false);
  const [selected, setSelected] = useState<EvidenceListItem | null>(null);

  const query = useAnalysisEvidence(id, {
    search: search.trim() || undefined,
    grade: grade || undefined,
    source_type: sourceType || undefined,
    combination_only: combinationOnly || undefined,
    experimental_only: experimentalOnly || undefined,
    limit: 500,
  });

  if (query.isLoading) return <Spinner label="Loading evidence…" />;
  if (query.isError || !query.data) {
    return (
      <Banner tone="risk" title="Evidence could not be loaded">
        {(query.error as Error)?.message}
      </Banner>
    );
  }

  const data = query.data;

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
      <Panel className="overflow-hidden">
        <PanelHeader
          title="Evidence explorer"
          subtitle={`${data.returned} of ${data.total} records. Every record keeps its source, grade and limitations.`}
        />
        <div className="space-y-3 border-b border-line bg-mist px-4 py-3">
          <TextField
            id="evidence-search"
            label="Search statements"
            value={search}
            onChange={setSearch}
            placeholder="e.g. bleeding, CYP2C9, dissolution"
          />
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label
                htmlFor="grade-filter"
                className="block font-mono text-2xs uppercase tracking-[0.1em] text-ink-muted"
              >
                Evidence grade
              </label>
              <select
                id="grade-filter"
                value={grade}
                onChange={(e) => setGrade(e.target.value)}
                className="mt-1 border border-line-strong bg-paper px-2 py-1.5 text-sm text-ink"
              >
                <option value="">All grades</option>
                {data.available_filters.grades.map((g) => (
                  <option key={g} value={g}>
                    {GRADE_LABEL[g as EvidenceGrade] ?? g}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="source-filter"
                className="block font-mono text-2xs uppercase tracking-[0.1em] text-ink-muted"
              >
                Source type
              </label>
              <select
                id="source-filter"
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value)}
                className="mt-1 border border-line-strong bg-paper px-2 py-1.5 text-sm text-ink"
              >
                <option value="">All sources</option>
                {data.available_filters.source_types.map((s) => (
                  <option key={s} value={s}>
                    {titleCase(s)}
                  </option>
                ))}
              </select>
            </div>
            <label className="flex items-center gap-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={combinationOnly}
                onChange={(e) => setCombinationOnly(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#0E7C86]"
              />
              Combination-specific only
            </label>
            <label className="flex items-center gap-2 text-sm text-ink-soft">
              <input
                type="checkbox"
                checked={experimentalOnly}
                onChange={(e) => setExperimentalOnly(e.target.checked)}
                className="h-3.5 w-3.5 accent-[#0E7C86]"
              />
              Experimental only
            </label>
            {(search || grade || sourceType || combinationOnly || experimentalOnly) && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setSearch('');
                  setGrade('');
                  setSourceType('');
                  setCombinationOnly(false);
                  setExperimentalOnly(false);
                }}
              >
                Clear filters
              </Button>
            )}
          </div>
        </div>
        {data.items.length === 0 ? (
          <PanelBody>
            <EmptyState
              title="No evidence matches these filters"
              description="Widen the filters, or clear them to see every record retained for this assessment."
            />
          </PanelBody>
        ) : (
          <div className="max-h-[720px] overflow-y-auto">
            {data.items.map((item) => (
              <EvidenceListRow key={item.evidence_id} item={item} onSelect={setSelected} />
            ))}
          </div>
        )}
      </Panel>

      <Panel>
        <PanelHeader title="Record detail" />
        <PanelBody>
          {!selected ? (
            <p className="text-sm text-ink-muted">
              Select a record to inspect its full provenance, dose context and limitations.
            </p>
          ) : (
            <div className="space-y-3">
              <p className="font-mono text-2xs text-ink-faint">{selected.evidence_id}</p>
              <p className="text-sm text-ink">{selected.statement}</p>
              <div className="flex flex-wrap gap-1.5">
                <Badge>{GRADE_LABEL[selected.grade]}</Badge>
                <Badge>{titleCase(selected.source_type)}</Badge>
                {selected.about_combination ? (
                  <Badge className="border-accent/40 bg-accent-soft text-accent-deep">
                    Combination-specific
                  </Badge>
                ) : null}
              </div>
              <ProvenanceLine
                sourceName={selected.source_name}
                title={selected.title}
                url={selected.url}
                studyType={selected.study_type}
                experimentalModel={selected.experimental_model}
                publicationDate={selected.publication_date}
              />
              {selected.dose_context?.description ? (
                <div>
                  <SectionTitle>Dose context</SectionTitle>
                  <p className="text-sm text-ink-soft">{selected.dose_context.description}</p>
                </div>
              ) : null}
              {selected.limitations.length > 0 ? (
                <div>
                  <SectionTitle>Limitations</SectionTitle>
                  <ul className="space-y-1">
                    {selected.limitations.map((l, i) => (
                      <li key={i} className="text-xs text-caution">
                        {l}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {selected.modules.length > 0 ? (
                <div>
                  <SectionTitle>Used by modules</SectionTitle>
                  <div className="flex flex-wrap gap-1.5">
                    {selected.modules.map((m) => (
                      <Badge key={m}>{m}</Badge>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </PanelBody>
      </Panel>
    </div>
  );
}

export function ReportSection() {
  const { id } = useParams<{ id: string }>();
  const result = useAnalysis();
  const report = useAnalysisReport(id);

  return (
    <div className="space-y-4">
      <Panel>
        <PanelHeader
          title="Research assessment report"
          subtitle="Generated from this assessment's findings. Every statement in it carries the grade and source recorded during the run."
          actions={
            <div className="flex items-center gap-2">
              <LinkButton href={api.reportUrl(result.analysis_id, 'markdown')} download>
                Download Markdown
              </LinkButton>
              <LinkButton href={api.reportUrl(result.analysis_id, 'pdf')} variant="primary">
                PDF
              </LinkButton>
            </div>
          }
        />
        <PanelBody>
          <p className="max-w-prose text-xs text-ink-muted">
            PDF export requires a rendering backend on the server; if it is unavailable the API
            returns a message saying so and the Markdown export remains available.
          </p>
        </PanelBody>
      </Panel>

      {report.isLoading ? (
        <Spinner label="Rendering report…" />
      ) : report.isError ? (
        <Banner tone="risk" title="The report could not be rendered">
          {(report.error as Error).message}
        </Banner>
      ) : (
        <Panel>
          <PanelBody>
            <pre
              className={cx(
                'max-h-[760px] overflow-auto whitespace-pre-wrap border border-line bg-mist px-4 py-4',
                'font-mono text-xs leading-5 text-ink',
              )}
            >
              {String(report.data ?? '')}
            </pre>
          </PanelBody>
        </Panel>
      )}
    </div>
  );
}
