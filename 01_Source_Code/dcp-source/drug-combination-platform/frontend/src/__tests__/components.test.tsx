/** Component rendering, focused on the states that carry meaning:
 *  a gap must be visible, a hypothesis must be labelled, an unreachable source
 *  must be stated, and an uninformative graph must say so rather than draw two
 *  floating nodes.
 */
import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import {
  FindingCard,
  GapPanel,
  GradeBadge,
  ModuleFindings,
  SourceStatusBadge,
} from '@/components/evidence/EvidenceBits';
import { EvidenceGraphView } from '@/components/graph/EvidenceGraphView';
import { EndpointProbabilityChart } from '@/components/charts/Charts';
import type { EndpointPrediction, Finding, GraphResponse } from '@/types/api';

const hypothesis: Finding = {
  id: 'pks-1',
  module: 'pk',
  headline: 'Both ingredients are cleared via CYP2C9',
  detail: 'Shared clearance becomes significant only if the route is saturated.',
  grade: 'mechanistic_hypothesis',
  evidence_ids: ['cur-1'],
  concern_level: 'monitor',
  mechanism: 'Shared clearance route: CYP2C9',
  conflicts_with: [],
};

describe('evidence components', () => {
  it('labels a mechanistic hypothesis as such on the finding itself', () => {
    render(<FindingCard finding={hypothesis} />);
    expect(screen.getByText(/Hypothesis/i)).toBeInTheDocument();
    expect(screen.getByText(hypothesis.headline)).toBeInTheDocument();
  });

  it('shows the mechanism and the count of supporting records', () => {
    render(<FindingCard finding={hypothesis} />);
    expect(screen.getByText(/Shared clearance route/)).toBeInTheDocument();
    expect(screen.getByText(/supporting evidence \(1\)/i)).toBeInTheDocument();
  });

  it('renders every grade with a human-readable label', () => {
    render(<GradeBadge grade="human_clinical" />);
    expect(screen.getByText('Human clinical')).toBeInTheDocument();
  });

  it('renders missing evidence as content rather than hiding it', () => {
    render(
      <GapPanel
        gaps={[
          'No quantitative exposure change was available from any source for this pair.',
        ]}
      />,
    );
    expect(screen.getByText(/Missing evidence \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/No quantitative exposure change/)).toBeInTheDocument();
  });

  it('renders nothing when there are no gaps, rather than an empty box', () => {
    const { container } = render(<GapPanel gaps={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('states an empty module as an explicit absence of findings', () => {
    render(
      <ModuleFindings
        findings={[]}
        emptyTitle="No pharmacokinetic finding was established"
        emptyDescription="That is a coverage statement, not a conclusion."
      />,
    );
    expect(
      screen.getByText('No pharmacokinetic finding was established'),
    ).toBeInTheDocument();
    expect(screen.getByText(/coverage statement/)).toBeInTheDocument();
  });

  it('marks an unreachable source as unavailable', () => {
    render(<SourceStatusBadge status="unavailable" />);
    expect(screen.getByText('Unavailable')).toBeInTheDocument();
  });
});

describe('graph view', () => {
  const emptyGraph: GraphResponse = {
    analysis_id: 'an_1',
    backend: 'embedded',
    nodes: [
      { id: 'api:a', type: 'ActiveIngredient', label: 'A', properties: {} },
      { id: 'api:b', type: 'ActiveIngredient', label: 'B', properties: {} },
    ],
    edges: [],
    statistics: {
      n_nodes: 2,
      n_edges: 0,
      nodes_by_type: { ActiveIngredient: 2 },
      edges_by_type: {},
      edges_by_evidence_grade: {},
    },
  };

  it('refuses to draw a graph that would only show two ingredient names', () => {
    render(<EvidenceGraphView graph={emptyGraph} evidenceById={{}} />);
    expect(screen.getByText(/holds no relationships/i)).toBeInTheDocument();
    expect(screen.getByText(/would carry no information/i)).toBeInTheDocument();
  });

  it('renders grade filters when relationships exist', () => {
    const graph: GraphResponse = {
      ...emptyGraph,
      edges: [
        {
          id: 'e1',
          source: 'api:a',
          target: 'api:b',
          type: 'HAS_REPORTED_COMBINATION_EFFECT',
          label: 'reported combination effect',
          grade: 'human_clinical',
          grade_display: 'Human clinical evidence',
          is_experimental: true,
          evidence_ids: ['cur-1'],
          properties: {},
        },
      ],
      statistics: {
        ...emptyGraph.statistics,
        n_edges: 1,
        edges_by_type: { HAS_REPORTED_COMBINATION_EFFECT: 1 },
        edges_by_evidence_grade: { human_clinical: 1 },
      },
    };
    render(<EvidenceGraphView graph={graph} evidenceById={{}} />);
    expect(screen.getByText(/Filter by evidence grade/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Human clinical' })).toBeInTheDocument();
  });
});

describe('endpoint chart', () => {
  it('says so when no prediction is available instead of drawing an empty axis', () => {
    render(<EndpointProbabilityChart predictions={[]} />);
    expect(screen.getByText(/No endpoint predictions available/i)).toBeInTheDocument();
  });

  it('accepts real predictions without error', () => {
    const predictions: EndpointPrediction[] = [
      {
        endpoint: 'NR-AR',
        label: 'Androgen receptor',
        probability: 0.12,
        calibrated: true,
        threshold: 0.35,
        flagged_active: false,
        model_family: 'random_forest',
        model_version: 'NR-AR-v1',
        test_auprc: 0.4,
        test_auprc_baseline: 0.043,
        test_auroc: 0.78,
        test_mcc: 0.5,
        in_applicability_domain: true,
        max_train_similarity: 0.8,
        applicability_note: null,
        measured_in_training_data: false,
        measured_value: null,
        measured_note: null,
        interpretation: null,
      },
    ];
    const { container } = render(<EndpointProbabilityChart predictions={predictions} />);
    expect(container.querySelector('.recharts-responsive-container')).toBeTruthy();
  });
});
