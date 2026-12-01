/** Models and datasets.
 *
 * This page exists so a reviewer can check the modelling claims without reading
 * the code: which endpoints have models, how they were split, what they scored
 * against the base rate, and — stated plainly — that no combination model is
 * served and why.
 */
import { useModelsStatus } from '@/hooks/useApi';
import { PageHeader } from '@/components/layout/AppShell';
import {
  Badge,
  Banner,
  BulletList,
  KeyValue,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
  Spinner,
  StatTile,
} from '@/components/ui/primitives';
import { ModelPerformanceChart } from '@/components/charts/Charts';
import { formatNumber, titleCase } from '@/lib/format';

export function ModelsPage() {
  const { data, isLoading, isError, error } = useModelsStatus();

  if (isLoading) return <Spinner label="Loading model status…" />;
  if (isError || !data) {
    return (
      <Banner tone="risk" title="Model status could not be loaded">
        {(error as Error)?.message}
      </Banner>
    );
  }

  const protocol = data.training_summary?.protocol ?? {};
  const environment = data.training_summary?.environment ?? {};

  return (
    <>
      <PageHeader
        eyebrow="Predictive layer"
        title="Models and datasets"
        description="Single-ingredient endpoint models, their evaluation protocol, and the limits of what they support."
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-4">
        <StatTile label="Endpoints served" value={data.n_endpoints_available} />
        <StatTile
          label="Trained"
          value={data.training_summary?.n_trained ?? '—'}
          caption="models with evaluation"
        />
        <StatTile
          label="Skipped"
          value={data.training_summary?.n_skipped ?? '—'}
          caption="insufficient data"
        />
        <StatTile
          label="Combination models"
          value={data.combination_capability.available ? 'yes' : 'none'}
          tone={data.combination_capability.available ? 'supported' : 'caution'}
        />
      </div>

      <div className="mb-5">
        <Banner tone="caution" title="No drug-combination model is served">
          {data.combination_capability.reason}
        </Banner>
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.5fr_1fr]">
        <Panel>
          <PanelHeader
            title="Held-out test performance by endpoint"
            subtitle="Measured once on the scaffold-split test set, after model and threshold selection were complete."
          />
          <PanelBody>
            <ModelPerformanceChart endpoints={data.endpoints} />
          </PanelBody>
        </Panel>

        <div className="space-y-4">
          <Panel>
            <PanelHeader title="Evaluation protocol" />
            <PanelBody>
              <KeyValue
                columns={1}
                entries={Object.entries(protocol).map(([k, v]) => [titleCase(k), String(v)])}
              />
              <p className="mt-3 text-xs text-ink-muted">
                Random seed {String(data.training_summary?.random_seed ?? '—')} · featuriser{' '}
                <span className="font-mono">{data.featurizer_version}</span>
              </p>
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="Training environment" />
            <PanelBody>
              <KeyValue
                columns={1}
                entries={Object.entries(environment).map(([k, v]) => [titleCase(k), String(v)])}
              />
            </PanelBody>
          </Panel>

          <Panel>
            <PanelHeader title="How to read these numbers" />
            <PanelBody>
              <BulletList
                items={[
                  'AUPRC is reported against the positive-class base rate because the endpoints are strongly imbalanced; accuracy would be misleading.',
                  'Probabilities served by the API are calibrated on validation data, never on the test set.',
                  'A prediction outside the applicability domain is flagged rather than silently returned.',
                  'A compound present in an endpoint’s training data is marked as a measured value, not a prediction.',
                  'Model confidence describes agreement with the training distribution. It is not a measure of scientific evidence quality.',
                ]}
              />
            </PanelBody>
          </Panel>
        </div>
      </div>

      <Panel className="mt-4">
        <PanelHeader
          title="Endpoint inventory"
          subtitle="One model per endpoint. Endpoints are never merged into a single toxicity label."
        />
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-line bg-mist text-left">
                {[
                  'Endpoint',
                  'Assay',
                  'Model',
                  'Version',
                  'Test AUPRC',
                  'Base rate',
                  'AUROC',
                  'MCC',
                  'Test n',
                  'Split',
                ].map((h) => (
                  <th
                    key={h}
                    className="whitespace-nowrap px-3 py-2 font-mono text-2xs uppercase tracking-[0.1em] text-ink-muted"
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.endpoints.map((e) => (
                <tr key={e.endpoint} className="border-b border-line align-top">
                  <td className="px-3 py-2 font-medium text-ink">{e.endpoint}</td>
                  <td className="max-w-[40ch] px-3 py-2 text-xs text-ink-muted">{e.label}</td>
                  <td className="px-3 py-2">
                    <Badge>{e.model_family}</Badge>
                  </td>
                  <td className="px-3 py-2 font-mono text-2xs text-ink-muted">{e.model_version}</td>
                  <td className="px-3 py-2 tabular-nums text-ink">{formatNumber(e.test_auprc, 3)}</td>
                  <td className="px-3 py-2 tabular-nums text-ink-muted">
                    {formatNumber(e.test_auprc_baseline, 3)}
                  </td>
                  <td className="px-3 py-2 tabular-nums text-ink-muted">
                    {formatNumber(e.test_auroc, 3)}
                  </td>
                  <td className="px-3 py-2 tabular-nums text-ink-muted">
                    {formatNumber(e.test_mcc, 3)}
                  </td>
                  <td className="px-3 py-2 tabular-nums text-ink-muted">{e.test_n ?? '—'}</td>
                  <td className="px-3 py-2 text-xs text-ink-muted">{e.split_strategy}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {Object.keys(data.load_errors).length > 0 ? (
          <PanelBody>
            <SectionTitle>Artifact load errors</SectionTitle>
            <BulletList
              items={Object.entries(data.load_errors).map(([k, v]) => `${k}: ${v}`)}
              tone="caution"
              icon="◦"
            />
          </PanelBody>
        ) : null}
      </Panel>
    </>
  );
}
