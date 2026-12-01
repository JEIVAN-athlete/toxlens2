/** Toxicity workspace.
 *
 * The layout enforces the separation the science requires: each ingredient's
 * individual evidence sits in its own column, combination-specific evidence has
 * a panel of its own that is populated only from pair-level sources, and there
 * is no element anywhere that merges the two into a single risk figure. Where
 * no combination evidence exists, the panel says so in those words.
 */
import { useAnalysis, evidenceIndex } from './common';
import type { EndpointPrediction, IndividualToxicity } from '@/types/api';
import {
  Badge,
  Banner,
  EmptyState,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
  StatTile,
  cx,
} from '@/components/ui/primitives';
import { GapPanel, ModuleFindings, RecommendationPanel } from '@/components/evidence/EvidenceBits';
import { EndpointProbabilityChart } from '@/components/charts/Charts';
import { formatNumber, formatProbability } from '@/lib/format';

function PredictionTable({ predictions }: { predictions: EndpointPrediction[] }) {
  if (predictions.length === 0) {
    return <EmptyState title="No endpoint predictions available" tone="caution" />;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-line bg-mist text-left">
            {['Endpoint', 'Probability', 'Threshold', 'Flag', 'Test AUPRC', 'Domain'].map((h) => (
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
          {predictions.map((p) => (
            <tr key={p.endpoint} className="border-b border-line align-top">
              <td className="px-3 py-2">
                <p className="font-medium text-ink">{p.endpoint}</p>
                <p className="max-w-[34ch] text-2xs text-ink-muted">{p.label}</p>
                {p.measured_in_training_data ? (
                  <Badge className="mt-1 border-caution/40 bg-caution-soft text-caution">
                    measured value, not a prediction
                  </Badge>
                ) : null}
              </td>
              <td className="px-3 py-2 tabular-nums text-ink">
                {formatProbability(p.probability)}
                {p.calibrated ? (
                  <span className="ml-1 text-2xs text-ink-faint">cal.</span>
                ) : (
                  <span className="ml-1 text-2xs text-caution">uncal.</span>
                )}
              </td>
              <td className="px-3 py-2 tabular-nums text-ink-muted">
                {formatNumber(p.threshold, 2)}
              </td>
              <td className="px-3 py-2">
                {p.flagged_active === null ? (
                  <span className="text-ink-faint">—</span>
                ) : p.flagged_active ? (
                  <Badge className="border-risk/40 bg-risk-soft text-risk">active</Badge>
                ) : (
                  <Badge className="border-supported/30 bg-supported-soft text-supported">
                    inactive
                  </Badge>
                )}
              </td>
              <td className="px-3 py-2 tabular-nums text-ink-muted">
                {formatNumber(p.test_auprc, 3)}
                {p.test_auprc_baseline !== null ? (
                  <span className="ml-1 text-2xs text-ink-faint">
                    (base {formatNumber(p.test_auprc_baseline, 3)})
                  </span>
                ) : null}
              </td>
              <td className="px-3 py-2">
                {p.in_applicability_domain ? (
                  <span className="text-xs text-ink-muted">
                    in · {formatNumber(p.max_train_similarity, 2)}
                  </span>
                ) : (
                  <Badge className="border-caution/40 bg-caution-soft text-caution">outside</Badge>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function IndividualPanel({ data, slot }: { data: IndividualToxicity; slot: 'A' | 'B' }) {
  return (
    <Panel>
      <PanelHeader
        eyebrow={`API ${slot} · individual evidence only`}
        title={data.ingredient}
        subtitle={data.note}
        actions={
          data.narrow_therapeutic_index ? (
            <Badge className="border-caution/40 bg-caution-soft text-caution">
              Narrow therapeutic index
            </Badge>
          ) : null
        }
      />
      <PanelBody className="space-y-4">
        {data.model_summary ? (
          <div className="grid gap-3 sm:grid-cols-4">
            <StatTile label="Endpoints" value={data.model_summary.n_endpoints_evaluated} />
            <StatTile
              label="Flagged active"
              value={data.model_summary.n_flagged_active}
              tone={data.model_summary.n_flagged_active > 0 ? 'caution' : 'default'}
            />
            <StatTile
              label="Outside domain"
              value={data.model_summary.n_out_of_applicability_domain}
              tone={data.model_summary.n_out_of_applicability_domain > 0 ? 'caution' : 'default'}
            />
            <StatTile
              label="Measured, not predicted"
              value={data.model_summary.n_recalled_from_training_data}
              caption="present in training data"
            />
          </div>
        ) : null}

        {data.documented_adverse_effects.length > 0 ? (
          <div>
            <SectionTitle>Documented adverse effects</SectionTitle>
            <ul className="space-y-1.5">
              {data.documented_adverse_effects.map((e, i) => (
                <li key={i} className="flex flex-wrap items-baseline gap-2 text-sm">
                  <Badge>{e.organ_system}</Badge>
                  <span className="max-w-prose text-ink-soft">{e.effect}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <EmptyState title="No documented adverse effects in the available sources" tone="caution" />
        )}

        {data.structural_alerts.length > 0 ? (
          <div>
            <SectionTitle hint="Substructure matches. A structural alert is a reason to test, not a finding of toxicity.">
              Structural alerts
            </SectionTitle>
            <ul className="space-y-1.5">
              {data.structural_alerts.map((alert, i) => (
                <li key={i} className="border border-line bg-mist px-3 py-2 text-sm">
                  <p className="font-medium text-ink">{alert.alert}</p>
                  {alert.description ? (
                    <p className="mt-0.5 text-xs text-ink-muted">{alert.description}</p>
                  ) : null}
                  {alert.note ? <p className="mt-0.5 text-xs text-caution">{alert.note}</p> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        <div>
          <SectionTitle hint={data.model_summary?.note}>
            Single-molecule endpoint predictions
          </SectionTitle>
          <EndpointProbabilityChart predictions={data.model_predictions} />
          <details className="mt-3">
            <summary className="cursor-pointer font-mono text-2xs uppercase tracking-[0.1em] text-accent-deep">
              Show per-endpoint numbers and model performance
            </summary>
            <div className="mt-2">
              <PredictionTable predictions={data.model_predictions} />
            </div>
          </details>
        </div>
      </PanelBody>
    </Panel>
  );
}

export function ToxicitySection() {
  const result = useAnalysis();
  const module = result.modules?.toxicity;

  if (!module) {
    return (
      <Banner tone="caution" title="The toxicity module produced no output">
        No toxicity assessment was recorded for this run.
      </Banner>
    );
  }

  const detail = module.detail as unknown as {
    individual_a: IndividualToxicity;
    individual_b: IndividualToxicity;
    combination_specific: {
      status: string;
      established: boolean;
      documented_pair_facts: number;
      retrieved_combination_records: number;
      retrieved_experimental_records: number;
      model_available: boolean;
      model_unavailable_reason: string;
      note: string;
    };
    shared_profile: {
      shared_organ_systems: string[];
      organ_systems_a_only: string[];
      organ_systems_b_only: string[];
      shared_effect_axes: { label: string; organ_system?: string; concern?: string }[];
      note: string;
    };
    separation_guarantee: string;
  };

  const index = evidenceIndex(module);
  const combination = detail.combination_specific;
  const shared = detail.shared_profile;

  const combinationFindings = module.findings.filter((f) => f.id.startsWith('txcomb'));
  const otherFindings = module.findings.filter((f) => !f.id.startsWith('txcomb'));

  return (
    <div className="space-y-5">
      <Banner tone="info" title="How this section is organised">
        {detail.separation_guarantee}
      </Banner>

      <Panel className={combination.established ? 'border-risk/40' : 'border-caution/40'}>
        <PanelHeader
          eyebrow="Combination-specific evidence"
          title={
            combination.established
              ? 'Pair-level evidence was located'
              : 'Combination-specific toxicity has not been established from the available evidence.'
          }
          subtitle={combination.note}
        />
        <PanelBody className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <StatTile
              label="Documented pair facts"
              value={combination.documented_pair_facts}
              tone={combination.documented_pair_facts > 0 ? 'risk' : 'caution'}
            />
            <StatTile
              label="Retrieved combination records"
              value={combination.retrieved_combination_records}
              tone={combination.retrieved_combination_records > 0 ? 'supported' : 'caution'}
            />
            <StatTile
              label="Experimental pair records"
              value={combination.retrieved_experimental_records}
              tone={combination.retrieved_experimental_records > 0 ? 'supported' : 'caution'}
            />
          </div>

          <Banner tone="caution" title="No combination toxicity model is served">
            {combination.model_unavailable_reason}
          </Banner>

          <div>
            <SectionTitle hint="Populated exclusively from sources that studied the two ingredients together.">
              Pair-level findings
            </SectionTitle>
            <ModuleFindings
              findings={combinationFindings}
              evidence={index}
              emptyTitle="No pair-level finding was located"
              emptyDescription="No source in this assessment studied the two ingredients together. Individual-ingredient predictions are not combined to fill this gap."
            />
          </div>
        </PanelBody>
      </Panel>

      <Panel>
        <PanelHeader
          title="Overlapping single-agent liabilities"
          subtitle={shared.note}
        />
        <PanelBody className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <div>
              <SectionTitle>Shared organ systems</SectionTitle>
              {shared.shared_organ_systems.length === 0 ? (
                <p className="text-xs text-ink-faint">none identified</p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {shared.shared_organ_systems.map((s) => (
                    <Badge key={s} className="border-risk/40 bg-risk-soft text-risk">
                      {s}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
            <div>
              <SectionTitle>{result.ingredient_a?.preferred_name ?? 'A'} only</SectionTitle>
              <div className="flex flex-wrap gap-1.5">
                {shared.organ_systems_a_only.map((s) => (
                  <Badge key={s}>{s}</Badge>
                ))}
              </div>
            </div>
            <div>
              <SectionTitle>{result.ingredient_b?.preferred_name ?? 'B'} only</SectionTitle>
              <div className="flex flex-wrap gap-1.5">
                {shared.organ_systems_b_only.map((s) => (
                  <Badge key={s}>{s}</Badge>
                ))}
              </div>
            </div>
          </div>

          {shared.shared_effect_axes.length > 0 ? (
            <div>
              <SectionTitle>Shared effect axes</SectionTitle>
              <ul className="space-y-2">
                {shared.shared_effect_axes.map((axis, i) => (
                  <li
                    key={i}
                    className={cx('border px-3 py-2.5', 'border-caution/40 bg-caution-soft/50')}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-semibold text-ink">{axis.label}</p>
                      {axis.organ_system ? <Badge>{axis.organ_system}</Badge> : null}
                    </div>
                    {axis.concern ? (
                      <p className="mt-1 max-w-prose text-sm text-ink-soft">{axis.concern}</p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </PanelBody>
      </Panel>

      <div className="grid gap-4 xl:grid-cols-2">
        <IndividualPanel data={detail.individual_a} slot="A" />
        <IndividualPanel data={detail.individual_b} slot="B" />
      </div>

      {otherFindings.length > 0 ? (
        <div>
          <SectionTitle>Other toxicity findings</SectionTitle>
          <ModuleFindings
            findings={otherFindings}
            evidence={index}
            emptyTitle="No further findings"
          />
        </div>
      ) : null}

      <GapPanel gaps={module.evidence_gaps} />
      <RecommendationPanel items={module.recommended_investigations} />
    </div>
  );
}
