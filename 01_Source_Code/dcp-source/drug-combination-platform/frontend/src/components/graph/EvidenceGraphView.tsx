/** Interactive evidence knowledge graph.
 *
 * Nodes and edges come from the backend's graph endpoint; nothing is synthesised
 * in the browser. Layout is deterministic: node types are assigned to columns so
 * the two ingredients sit on the outside and shared entities fall between them,
 * which is what makes a shared enzyme or a shared adverse effect visible at a
 * glance. Edges are styled by evidence grade, and selecting one opens its
 * provenance.
 */
import { useCallback, useMemo, useState } from 'react';
import ReactFlow, {
  Background,
  Controls,
  type Edge,
  type EdgeMouseHandler,
  MarkerType,
  MiniMap,
  type Node,
  type NodeMouseHandler,
  Position,
} from 'reactflow';
import 'reactflow/dist/style.css';
import type { EvidenceGrade, EvidenceListItem, GraphEdge, GraphNode, GraphResponse } from '@/types/api';
import { GRADE_LABEL, nodeTypeColor } from '@/lib/evidence';
import { Badge, Button, Panel, SectionTitle, cx } from '@/components/ui/primitives';
import { GradeBadge, ProvenanceLine } from '@/components/evidence/EvidenceBits';
import { titleCase } from '@/lib/format';

/** Column order, left to right. Ingredient A, shared biology, then ingredient B. */
const COLUMN_FOR_TYPE: Record<string, number> = {
  ActiveIngredient: 0,
  ChemicalStructure: 1,
  Mechanism: 2,
  TherapeuticTarget: 2,
  BiologicalPathway: 3,
  Enzyme: 3,
  Transporter: 3,
  Interaction: 4,
  AdverseEffect: 4,
  ToxicityEndpoint: 5,
  Formulation: 5,
  CompatibilityFinding: 5,
  Study: 6,
  EvidenceSource: 6,
  DoseContext: 6,
};

const COLUMN_X = [40, 260, 490, 740, 1000, 1250, 1500];
const ROW_HEIGHT = 62;

const DASH_FOR_GRADE: Partial<Record<EvidenceGrade, string>> = {
  computational_prediction: '4 3',
  mechanistic_hypothesis: '2 4',
  no_evidence: '1 5',
};

function gradeStroke(grade: EvidenceGrade): string {
  switch (grade) {
    case 'human_clinical':
    case 'human_observational':
      return '#1F7A4D';
    case 'animal_in_vivo':
    case 'in_vitro':
      return '#0E7C86';
    case 'computational_prediction':
      return '#5A6B81';
    case 'mechanistic_hypothesis':
      return '#B26A00';
    default:
      return '#C3CEDC';
  }
}

function buildLayout(
  nodes: GraphNode[],
  edges: GraphEdge[],
  visibleGrades: Set<EvidenceGrade>,
): { rfNodes: Node[]; rfEdges: Edge[] } {
  const keptEdges = edges.filter((e) => visibleGrades.has(e.grade));
  const connected = new Set<string>();
  keptEdges.forEach((e) => {
    connected.add(e.source);
    connected.add(e.target);
  });

  const byColumn = new Map<number, GraphNode[]>();
  nodes
    .filter((n) => connected.has(n.id) || keptEdges.length === 0)
    .forEach((node) => {
      const col = COLUMN_FOR_TYPE[node.type] ?? 6;
      const bucket = byColumn.get(col) ?? [];
      bucket.push(node);
      byColumn.set(col, bucket);
    });

  const rfNodes: Node[] = [];
  byColumn.forEach((bucket, col) => {
    const offset = -((bucket.length - 1) * ROW_HEIGHT) / 2;
    bucket.forEach((node, index) => {
      const color = nodeTypeColor(node.type);
      rfNodes.push({
        id: node.id,
        position: { x: COLUMN_X[Math.min(col, COLUMN_X.length - 1)], y: 420 + offset + index * ROW_HEIGHT },
        data: { label: node.label, nodeType: node.type, properties: node.properties },
        sourcePosition: Position.Right,
        targetPosition: Position.Left,
        style: {
          width: 186,
          padding: '7px 9px',
          border: `1px solid ${color}`,
          borderLeft: `3px solid ${color}`,
          borderRadius: 2,
          background: '#FFFFFF',
          color: '#0B1F3A',
          fontSize: 11,
          fontFamily: 'IBM Plex Sans, system-ui, sans-serif',
          textAlign: 'left' as const,
          lineHeight: 1.3,
        },
      });
    });
  });

  const rfEdges: Edge[] = keptEdges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: edge.label,
    labelShowBg: true,
    labelBgPadding: [4, 2] as [number, number],
    labelBgStyle: { fill: '#F4F6F9', fillOpacity: 0.95 },
    labelStyle: { fontSize: 9, fill: '#4C6484', fontFamily: 'IBM Plex Mono, monospace' },
    style: {
      stroke: gradeStroke(edge.grade),
      strokeWidth: edge.is_experimental ? 1.6 : 1.1,
      strokeDasharray: DASH_FOR_GRADE[edge.grade],
    },
    markerEnd: { type: MarkerType.ArrowClosed, color: gradeStroke(edge.grade), width: 14, height: 14 },
    data: edge,
  }));

  return { rfNodes, rfEdges };
}

export function EvidenceGraphView({
  graph,
  evidenceById,
}: {
  graph: GraphResponse;
  evidenceById: Record<string, EvidenceListItem>;
}) {
  const allGrades = useMemo(
    () => Array.from(new Set(graph.edges.map((e) => e.grade))),
    [graph.edges],
  );
  const [visible, setVisible] = useState<Set<EvidenceGrade>>(() => new Set(allGrades));
  const [selected, setSelected] = useState<
    { kind: 'node'; node: GraphNode } | { kind: 'edge'; edge: GraphEdge } | null
  >(null);

  const { rfNodes, rfEdges } = useMemo(
    () => buildLayout(graph.nodes, graph.edges, visible),
    [graph.nodes, graph.edges, visible],
  );

  const toggleGrade = useCallback((grade: EvidenceGrade) => {
    setVisible((current) => {
      const next = new Set(current);
      if (next.has(grade)) next.delete(grade);
      else next.add(grade);
      return next;
    });
  }, []);

  const onNodeClick: NodeMouseHandler = useCallback(
    (_, node) => {
      const found = graph.nodes.find((n) => n.id === node.id);
      if (found) setSelected({ kind: 'node', node: found });
    },
    [graph.nodes],
  );

  const onEdgeClick: EdgeMouseHandler = useCallback(
    (_, edge) => {
      const found = graph.edges.find((e) => e.id === edge.id);
      if (found) setSelected({ kind: 'edge', edge: found });
    },
    [graph.edges],
  );

  if (graph.edges.length === 0) {
    return (
      <Panel>
        <div className="px-5 py-8 text-center">
          <p className="text-sm font-medium text-ink">
            The graph holds no relationships for this pair
          </p>
          <p className="mx-auto mt-1.5 max-w-measure text-sm text-ink-muted">
            A graph showing only two ingredient names would carry no information, so none is
            drawn. Relationships appear once a source provides a target, enzyme, adverse effect or
            compatibility finding to connect.
          </p>
        </div>
      </Panel>
    );
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
      <Panel className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
          <span className="font-mono text-2xs uppercase tracking-[0.1em] text-ink-faint">
            Filter by evidence grade
          </span>
          {allGrades.map((grade) => (
            <button
              key={grade}
              type="button"
              onClick={() => toggleGrade(grade)}
              className={cx(
                'border px-2 py-0.5 font-mono text-2xs uppercase tracking-[0.08em] transition-colors duration-fast',
                visible.has(grade)
                  ? 'border-ink bg-ink text-paper'
                  : 'border-line-strong bg-paper text-ink-faint',
              )}
              aria-pressed={visible.has(grade)}
            >
              {GRADE_LABEL[grade]}
            </button>
          ))}
          <span className="ml-auto font-mono text-2xs text-ink-faint">
            {rfNodes.length} nodes · {rfEdges.length} edges
          </span>
        </div>
        <div className="h-[620px] w-full bg-mist">
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            onNodeClick={onNodeClick}
            onEdgeClick={onEdgeClick}
            fitView
            minZoom={0.15}
            maxZoom={2}
            proOptions={{ hideAttribution: false }}
          >
            <Background color="#DCE3EC" gap={18} size={1} />
            <Controls showInteractive={false} />
            <MiniMap
              pannable
              zoomable
              nodeColor={(node) => nodeTypeColor(String(node.data?.nodeType ?? ''))}
              maskColor="rgba(244,246,249,0.75)"
            />
          </ReactFlow>
        </div>
      </Panel>

      <div className="space-y-4">
        <Panel>
          <div className="px-4 py-3">
            <SectionTitle hint="Line colour encodes evidence grade; dashed lines are computational or hypothetical.">
              Legend
            </SectionTitle>
            <ul className="space-y-1.5">
              {allGrades.map((grade) => (
                <li key={grade} className="flex items-center gap-2 text-xs text-ink-soft">
                  <svg width="26" height="8" aria-hidden>
                    <line
                      x1="0"
                      y1="4"
                      x2="26"
                      y2="4"
                      stroke={gradeStroke(grade)}
                      strokeWidth="2"
                      strokeDasharray={DASH_FOR_GRADE[grade]}
                    />
                  </svg>
                  {GRADE_LABEL[grade]}
                </li>
              ))}
            </ul>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {Object.keys(graph.statistics.nodes_by_type).map((type) => (
                <span
                  key={type}
                  className="flex items-center gap-1.5 border border-line px-1.5 py-0.5 text-2xs text-ink-muted"
                >
                  <span
                    className="inline-block h-2 w-2"
                    style={{ background: nodeTypeColor(type) }}
                    aria-hidden
                  />
                  {type}
                </span>
              ))}
            </div>
          </div>
        </Panel>

        <Panel>
          <div className="px-4 py-3">
            <SectionTitle>Selection</SectionTitle>
            {!selected ? (
              <p className="text-sm text-ink-muted">
                Select a node or a relationship to inspect its evidence and provenance.
              </p>
            ) : selected.kind === 'node' ? (
              <div>
                <Badge
                  className="mb-2"
                  title={selected.node.type}
                >
                  {titleCase(selected.node.type)}
                </Badge>
                <p className="text-sm font-semibold text-ink">{selected.node.label}</p>
                <dl className="mt-2 space-y-1.5">
                  {Object.entries(selected.node.properties ?? {}).map(([k, v]) => (
                    <div key={k} className="border-b border-line pb-1.5">
                      <dt className="font-mono text-2xs uppercase tracking-[0.08em] text-ink-faint">
                        {k}
                      </dt>
                      <dd className="break-words text-xs text-ink-soft">
                        {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                      </dd>
                    </div>
                  ))}
                </dl>
                <Button
                  size="sm"
                  variant="ghost"
                  className="mt-3"
                  onClick={() => setSelected(null)}
                >
                  Clear selection
                </Button>
              </div>
            ) : (
              <EdgeDetail edge={selected.edge} evidenceById={evidenceById} />
            )}
          </div>
        </Panel>
      </div>
    </div>
  );
}

function EdgeDetail({
  edge,
  evidenceById,
}: {
  edge: GraphEdge;
  evidenceById: Record<string, EvidenceListItem>;
}) {
  const items = edge.evidence_ids.map((id) => evidenceById[id]).filter(Boolean);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge>{edge.type}</Badge>
        <GradeBadge grade={edge.grade} short />
      </div>
      <p className="mt-2 text-sm font-semibold text-ink">{edge.label}</p>
      <p className="mt-1 font-mono text-2xs text-ink-faint">
        {edge.source} → {edge.target}
      </p>
      {Object.entries(edge.properties ?? {}).length > 0 ? (
        <dl className="mt-2 space-y-1">
          {Object.entries(edge.properties).map(([k, v]) => (
            <div key={k} className="text-xs">
              <dt className="inline font-mono text-2xs uppercase tracking-[0.08em] text-ink-faint">
                {k}:{' '}
              </dt>
              <dd className="inline text-ink-soft">
                {typeof v === 'object' ? JSON.stringify(v) : String(v)}
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
      <div className="mt-3">
        <SectionTitle>Supporting evidence ({edge.evidence_ids.length})</SectionTitle>
        {items.length === 0 ? (
          <p className="text-xs text-ink-muted">
            Evidence ids: {edge.evidence_ids.join(', ') || 'none recorded'}
          </p>
        ) : (
          <ul className="space-y-2">
            {items.map((item) => (
              <li key={item.evidence_id} className="border border-line bg-mist px-2.5 py-2">
                <p className="text-xs text-ink-soft">{item.statement}</p>
                <ProvenanceLine
                  sourceName={item.source_name}
                  title={item.title}
                  url={item.url}
                  studyType={item.study_type}
                  publicationDate={item.publication_date}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
