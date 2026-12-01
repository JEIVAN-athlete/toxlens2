/** Charts.
 *
 * Every chart here is driven by values the backend returned. There are no
 * illustrative or placeholder series: when a dataset is empty the component
 * renders an explicit empty state instead of a plausible-looking shape.
 */
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EndpointPrediction, ModelEndpointStatus } from '@/types/api';
import { EmptyState } from '@/components/ui/primitives';
import { formatNumber } from '@/lib/format';

const AXIS = { fontSize: 11, fill: '#4C6484', fontFamily: 'IBM Plex Mono, monospace' };
const GRID = '#DCE3EC';

function TooltipBox({
  active,
  payload,
  label,
  render,
}: {
  active?: boolean;
  payload?: { payload: Record<string, unknown> }[];
  label?: string | number;
  render: (row: Record<string, unknown>) => React.ReactNode;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="border border-line-strong bg-paper px-3 py-2 text-xs shadow-overlay">
      <p className="font-mono text-2xs uppercase tracking-[0.1em] text-ink-faint">{label}</p>
      <div className="mt-1 text-ink">{render(payload[0].payload)}</div>
    </div>
  );
}

/** Per-endpoint calibrated probability for one ingredient. */
export function EndpointProbabilityChart({
  predictions,
}: {
  predictions: EndpointPrediction[];
}) {
  const rows = predictions
    .filter((p) => p.probability !== null)
    .map((p) => ({
      endpoint: p.endpoint,
      probability: p.probability ?? 0,
      threshold: p.threshold ?? 0.5,
      flagged: Boolean(p.flagged_active),
      inDomain: p.in_applicability_domain,
      auprc: p.test_auprc,
      measured: p.measured_in_training_data,
    }))
    .sort((a, b) => b.probability - a.probability);

  if (rows.length === 0) {
    return (
      <EmptyState
        title="No endpoint predictions available"
        description="No model artifacts were loaded for this ingredient, or the structure could not be featurised."
        tone="caution"
      />
    );
  }

  return (
    <div className="h-[320px] w-full">
      <ResponsiveContainer>
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 36, bottom: 4, left: 4 }}>
          <CartesianGrid stroke={GRID} horizontal={false} />
          <XAxis
            type="number"
            domain={[0, 1]}
            ticks={[0, 0.25, 0.5, 0.75, 1]}
            tick={AXIS}
            stroke={GRID}
          />
          <YAxis type="category" dataKey="endpoint" width={104} tick={AXIS} stroke={GRID} />
          <Tooltip
            content={
              <TooltipBox
                render={(row) => (
                  <>
                    <p>
                      Calibrated probability{' '}
                      <strong>{formatNumber(Number(row.probability), 3)}</strong>
                    </p>
                    <p className="text-ink-muted">
                      Decision threshold {formatNumber(Number(row.threshold), 2)} · test AUPRC{' '}
                      {formatNumber(Number(row.auprc), 3)}
                    </p>
                    {row.measured ? (
                      <p className="text-caution">
                        This compound is in the training data for this endpoint — the value shown is
                        recall, not prediction.
                      </p>
                    ) : null}
                    {!row.inDomain ? (
                      <p className="text-caution">Outside the applicability domain.</p>
                    ) : null}
                  </>
                )}
              />
            }
          />
          <ReferenceLine x={0.5} stroke="#7B8DA6" strokeDasharray="3 3" />
          <Bar dataKey="probability" barSize={13} radius={[0, 1, 1, 0]}>
            {rows.map((row) => (
              <Cell
                key={row.endpoint}
                fill={row.flagged ? '#B3261E' : row.inDomain ? '#0E7C86' : '#B26A00'}
              />
            ))}
            <LabelList
              dataKey="probability"
              position="right"
              formatter={(v: number) => formatNumber(v, 2)}
              style={{ fontSize: 10, fill: '#4C6484', fontFamily: 'IBM Plex Mono, monospace' }}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Test AUPRC against the positive-class base rate, per endpoint. */
export function ModelPerformanceChart({ endpoints }: { endpoints: ModelEndpointStatus[] }) {
  const rows = endpoints
    .filter((e) => e.test_auprc !== null)
    .map((e) => ({
      endpoint: e.endpoint,
      auprc: e.test_auprc ?? 0,
      baseline: e.test_auprc_baseline ?? 0,
      auroc: e.test_auroc,
      mcc: e.test_mcc,
      n: e.test_n,
    }))
    .sort((a, b) => b.auprc - a.auprc);

  if (rows.length === 0) {
    return <EmptyState title="No evaluated models" tone="caution" />;
  }

  return (
    <div className="h-[340px] w-full">
      <ResponsiveContainer>
        <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 48, left: 4 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="endpoint"
            tick={{ ...AXIS, fontSize: 10 }}
            stroke={GRID}
            angle={-38}
            textAnchor="end"
            interval={0}
          />
          <YAxis domain={[0, 1]} tick={AXIS} stroke={GRID} />
          <Tooltip
            content={
              <TooltipBox
                render={(row) => (
                  <>
                    <p>
                      Test AUPRC <strong>{formatNumber(Number(row.auprc), 3)}</strong> vs base rate{' '}
                      {formatNumber(Number(row.baseline), 3)}
                    </p>
                    <p className="text-ink-muted">
                      AUROC {formatNumber(Number(row.auroc), 3)} · MCC{' '}
                      {formatNumber(Number(row.mcc), 3)} · n = {String(row.n)}
                    </p>
                  </>
                )}
              />
            }
          />
          <Bar dataKey="auprc" fill="#0E7C86" barSize={16} name="Test AUPRC" />
          <Bar dataKey="baseline" fill="#C3CEDC" barSize={16} name="Positive base rate" />
        </BarChart>
      </ResponsiveContainer>
      <p className="mt-2 text-xs text-ink-muted">
        Teal is the model's precision–recall area on the held-out scaffold split; grey is the
        positive-class base rate, which is what a no-skill model would achieve. The gap between
        them is the signal.
      </p>
    </div>
  );
}

/** Counts of nodes or edges by category in the evidence graph. */
export function CategoryBarChart({
  data,
  colorFor,
  height = 240,
}: {
  data: Record<string, number>;
  colorFor?: (key: string) => string;
  height?: number;
}) {
  const rows = Object.entries(data)
    .map(([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value);
  if (rows.length === 0) return <EmptyState title="Nothing to chart" />;
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer>
        <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 28, bottom: 4, left: 4 }}>
          <CartesianGrid stroke={GRID} horizontal={false} />
          <XAxis type="number" tick={AXIS} stroke={GRID} allowDecimals={false} />
          <YAxis type="category" dataKey="name" width={150} tick={{ ...AXIS, fontSize: 10 }} stroke={GRID} />
          <Tooltip content={<TooltipBox render={(row) => <p>{String(row.value)} items</p>} />} />
          <Bar dataKey="value" barSize={12}>
            {rows.map((row) => (
              <Cell key={row.name} fill={colorFor ? colorFor(row.name) : '#0E7C86'} />
            ))}
            <LabelList
              dataKey="value"
              position="right"
              style={{ fontSize: 10, fill: '#4C6484', fontFamily: 'IBM Plex Mono, monospace' }}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
