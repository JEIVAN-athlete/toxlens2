/** PK and PD workspaces.
 *
 * The PK view visualises the metabolic routes each ingredient uses and marks
 * where they meet, since a shared or opposing route is the thing a reviewer is
 * looking for. The PD view does the same for targets, pathways and overlapping
 * effect axes. Neither view invents a magnitude: direction and grade come from
 * the backend, exposure ratios are shown only where a source stated one.
 */
import { useAnalysis } from './common';
import { ModuleSection } from './ModuleSection';
import { Badge, Panel, PanelBody, PanelHeader, SectionTitle, EmptyState, cx } from '@/components/ui/primitives';
import type { Ingredient } from '@/types/api';

function routeSets(ing: Ingredient | null) {
  if (!ing) return { substrate: [], inhibitor: [], inducer: [], transporter: [] };
  return {
    substrate: ing.cyp.substrate,
    inhibitor: ing.cyp.inhibitor.map((i) => `${i.enzyme} (${i.strength})`),
    inducer: ing.cyp.inducer.map((i) => `${i.enzyme} (${i.strength})`),
    transporter: [...ing.transporters.substrate, ...ing.transporters.inhibitor],
  };
}

function RouteColumn({
  ingredient,
  align,
  sharedEnzymes,
}: {
  ingredient: Ingredient | null;
  align: 'left' | 'right';
  sharedEnzymes: Set<string>;
}) {
  const routes = routeSets(ingredient);
  const groups: [string, string[]][] = [
    ['Substrate of', routes.substrate],
    ['Inhibits', routes.inhibitor],
    ['Induces', routes.inducer],
    ['Transporters', routes.transporter],
  ];
  return (
    <div className={cx(align === 'right' ? 'text-right' : 'text-left')}>
      <p className="text-sm font-semibold text-ink">{ingredient?.preferred_name ?? '—'}</p>
      <div className="mt-3 space-y-3">
        {groups.map(([label, values]) => (
          <div key={label}>
            <p className="font-mono text-2xs uppercase tracking-[0.1em] text-ink-faint">{label}</p>
            {values.length === 0 ? (
              <p className="mt-1 text-xs text-ink-faint">no record</p>
            ) : (
              <div
                className={cx(
                  'mt-1 flex flex-wrap gap-1.5',
                  align === 'right' ? 'justify-end' : 'justify-start',
                )}
              >
                {values.map((value) => {
                  const enzyme = value.split(' ')[0];
                  const isShared = sharedEnzymes.has(enzyme);
                  return (
                    <Badge
                      key={value}
                      className={
                        isShared
                          ? 'border-caution/50 bg-caution-soft text-caution'
                          : 'border-line-strong bg-mist text-ink-muted'
                      }
                      title={isShared ? 'This route is shared with the other ingredient' : undefined}
                    >
                      {value}
                    </Badge>
                  );
                })}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function PkSection() {
  const result = useAnalysis();
  const a = result.ingredient_a;
  const b = result.ingredient_b;

  const enzymesA = new Set([
    ...(a?.cyp.substrate ?? []),
    ...(a?.cyp.inhibitor ?? []).map((i) => i.enzyme),
    ...(a?.cyp.inducer ?? []).map((i) => i.enzyme),
  ]);
  const enzymesB = new Set([
    ...(b?.cyp.substrate ?? []),
    ...(b?.cyp.inhibitor ?? []).map((i) => i.enzyme),
    ...(b?.cyp.inducer ?? []).map((i) => i.enzyme),
  ]);
  const shared = new Set([...enzymesA].filter((e) => enzymesB.has(e)));

  return (
    <ModuleSection
      module={result.modules?.pk}
      title="Pharmacokinetic interaction assessment"
      description="Absorption, distribution, metabolism and elimination routes, and where the two ingredients meet on them."
      emptyTitle="No pharmacokinetic finding was established"
      emptyDescription="No shared or directional route was identified in the available sources. That is a coverage statement, not a conclusion that no interaction exists."
    >
      <Panel>
        <PanelHeader
          title="Metabolic and transporter routes"
          subtitle="Amber marks a route both ingredients use, which is where competition can occur."
        />
        <PanelBody>
          <div className="grid items-start gap-6 md:grid-cols-[1fr_auto_1fr]">
            <RouteColumn ingredient={a} align="left" sharedEnzymes={shared} />
            <div className="flex flex-col items-center gap-2 self-center">
              <span className="font-mono text-2xs uppercase tracking-[0.1em] text-ink-faint">
                shared
              </span>
              {shared.size === 0 ? (
                <span className="text-xs text-ink-faint">none</span>
              ) : (
                <div className="flex flex-col gap-1.5">
                  {[...shared].map((enzyme) => (
                    <Badge key={enzyme} className="border-caution/50 bg-caution-soft text-caution">
                      {enzyme}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
            <RouteColumn ingredient={b} align="right" sharedEnzymes={shared} />
          </div>
          <p className="mt-4 max-w-prose text-xs text-ink-muted">
            A shared clearance route raises a question; it does not by itself establish an
            interaction. Whether exposure actually changes depends on route saturation at the
            intended doses, the fraction cleared by that route, and each ingredient's therapeutic
            index. No exposure ratio is estimated by this platform.
          </p>
        </PanelBody>
      </Panel>
    </ModuleSection>
  );
}

export function PdSection() {
  const result = useAnalysis();
  const a = result.ingredient_a;
  const b = result.ingredient_b;

  const targetsA = new Set((a?.targets ?? []).map((t) => String(t.name ?? t)));
  const targetsB = new Set((b?.targets ?? []).map((t) => String(t.name ?? t)));
  const sharedTargets = [...targetsA].filter((t) => targetsB.has(t));
  const sharedPathways = (a?.pathways ?? []).filter((p) => (b?.pathways ?? []).includes(p));
  const sharedEffects = (a?.pd_effects ?? []).filter((e) => (b?.pd_effects ?? []).includes(e));

  return (
    <ModuleSection
      module={result.modules?.pd}
      title="Pharmacodynamic interaction assessment"
      description="Targets, pathways and effect axes where the two ingredients could reinforce or oppose one another."
      emptyTitle="No pharmacodynamic finding was established"
      emptyDescription="No shared target, pathway or effect axis was identified in the available sources."
    >
      <Panel>
        <PanelHeader
          title="Mechanistic overlap"
          subtitle="Overlap raises a question that needs combination evidence; it is not itself evidence of synergy or antagonism."
        />
        <PanelBody className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            {[
              ['Shared targets', sharedTargets],
              ['Shared pathways', sharedPathways],
              ['Shared effect axes', sharedEffects],
            ].map(([label, items]) => (
              <div key={label as string}>
                <SectionTitle>{label as string}</SectionTitle>
                {(items as string[]).length === 0 ? (
                  <p className="text-xs text-ink-faint">none identified in the reviewed evidence</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {(items as string[]).map((item) => (
                      <Badge
                        key={item}
                        className="border-caution/50 bg-caution-soft text-caution"
                      >
                        {item.replace(/_/g, ' ')}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {[a, b].map((ing, i) =>
              ing ? (
                <div key={i} className="border border-line px-3 py-2.5">
                  <p className="text-sm font-semibold text-ink">{ing.preferred_name}</p>
                  <p className="mt-1 text-xs text-ink-muted">{ing.mechanism ?? 'No mechanism recorded.'}</p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {ing.pd_effects.length === 0 ? (
                      <span className="text-xs text-ink-faint">no effect axes recorded</span>
                    ) : (
                      ing.pd_effects.map((e) => <Badge key={e}>{e.replace(/_/g, ' ')}</Badge>)
                    )}
                  </div>
                </div>
              ) : null,
            )}
          </div>

          {sharedTargets.length === 0 && sharedPathways.length === 0 && sharedEffects.length === 0 ? (
            <EmptyState
              title="No mechanistic overlap was identified"
              description="Distinct mechanisms mean the ingredients are not obviously redundant. They are not, by themselves, a therapeutic rationale."
            />
          ) : null}
        </PanelBody>
      </Panel>
    </ModuleSection>
  );
}

export function FormulationSection() {
  const result = useAnalysis();
  const a = result.ingredient_a;
  const b = result.ingredient_b;
  const dosageForm = result.request.dosage_form;

  return (
    <ModuleSection
      module={result.modules?.formulation}
      title="Formulation compatibility assessment"
      description={
        dosageForm
          ? `Assessed against the proposed dosage form: ${dosageForm}.`
          : 'No dosage form was specified, so the assessment covers general compatibility questions only.'
      }
      emptyTitle="No compatibility evidence was located"
      emptyDescription="Compatibility and stability are established experimentally. Absence of published data is not evidence of compatibility."
    >
      <Panel>
        <PanelHeader
          title="Physicochemical properties relevant to co-formulation"
          subtitle="Computed descriptors and recorded formulation properties. Computed values are estimates, not measurements."
        />
        <PanelBody>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="border-b border-line bg-mist text-left">
                  <th className="px-3 py-2 font-mono text-2xs uppercase tracking-[0.1em] text-ink-muted">
                    Property
                  </th>
                  <th className="px-3 py-2 font-mono text-2xs uppercase tracking-[0.1em] text-ink-muted">
                    {a?.preferred_name ?? 'API A'}
                  </th>
                  <th className="px-3 py-2 font-mono text-2xs uppercase tracking-[0.1em] text-ink-muted">
                    {b?.preferred_name ?? 'API B'}
                  </th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['Molecular weight', a?.molecular_weight?.toFixed(2), b?.molecular_weight?.toFixed(2)],
                  ['cLogP (computed)', a?.descriptors?.MolLogP?.toFixed(2), b?.descriptors?.MolLogP?.toFixed(2)],
                  ['TPSA (computed)', a?.descriptors?.TPSA?.toFixed(1), b?.descriptors?.TPSA?.toFixed(1)],
                  ['H-bond donors', a?.descriptors?.NumHDonors, b?.descriptors?.NumHDonors],
                  ['Aromatic rings', a?.descriptors?.NumAromaticRings, b?.descriptors?.NumAromaticRings],
                  [
                    'Aqueous solubility (recorded)',
                    a?.formulation?.aqueous_solubility as string | undefined,
                    b?.formulation?.aqueous_solubility as string | undefined,
                  ],
                  [
                    'Photosensitive (recorded)',
                    a?.formulation?.photosensitive === undefined
                      ? undefined
                      : String(a.formulation.photosensitive),
                    b?.formulation?.photosensitive === undefined
                      ? undefined
                      : String(b.formulation.photosensitive),
                  ],
                  [
                    'Narrow therapeutic index',
                    a ? String(a.narrow_therapeutic_index) : undefined,
                    b ? String(b.narrow_therapeutic_index) : undefined,
                  ],
                ].map(([label, left, right]) => (
                  <tr key={String(label)} className="border-b border-line">
                    <td className="px-3 py-2 text-ink-muted">{String(label)}</td>
                    <td className="px-3 py-2 tabular-nums text-ink">
                      {left === undefined || left === null ? (
                        <span className="text-ink-faint">no record</span>
                      ) : (
                        String(left)
                      )}
                    </td>
                    <td className="px-3 py-2 tabular-nums text-ink">
                      {right === undefined || right === null ? (
                        <span className="text-ink-faint">no record</span>
                      ) : (
                        String(right)
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {a?.formulation?.notes || b?.formulation?.notes ? (
            <div className="mt-4 space-y-2">
              <SectionTitle>Recorded formulation notes</SectionTitle>
              {[a, b].map((ing, i) =>
                ing?.formulation?.notes ? (
                  <p key={i} className="max-w-prose text-sm text-ink-soft">
                    <span className="font-medium">{ing.preferred_name}:</span>{' '}
                    {String(ing.formulation.notes)}
                  </p>
                ) : null,
              )}
            </div>
          ) : null}
        </PanelBody>
      </Panel>
    </ModuleSection>
  );
}
