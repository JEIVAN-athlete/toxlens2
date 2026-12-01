/** Ingredient identity panel.
 *
 * Shows the resolved identity, where the structure came from, and what the
 * input string said about salt or stereochemistry — because a different salt
 * form is a real formulation difference, and an undefined stereocentre means
 * the input does not identify a single substance.
 */
import type { Ingredient } from '@/types/api';
import { Badge, KeyValue, Panel, PanelBody, PanelHeader, SectionTitle, BulletList } from '@/components/ui/primitives';
import { SourceStatusBadge } from '@/components/evidence/EvidenceBits';
import { formatNumber, titleCase } from '@/lib/format';

export function MoleculeCard({ ingredient, slot }: { ingredient: Ingredient; slot: 'A' | 'B' }) {
  const d = ingredient.descriptors ?? {};
  return (
    <Panel>
      <PanelHeader
        eyebrow={`API ${slot}`}
        title={ingredient.preferred_name ?? ingredient.query}
        subtitle={ingredient.therapeutic_class ?? undefined}
        actions={
          <div className="flex flex-wrap items-center gap-1.5">
            {ingredient.narrow_therapeutic_index ? (
              <Badge className="border-caution/40 bg-caution-soft text-caution">
                Narrow therapeutic index
              </Badge>
            ) : null}
            <Badge>{ingredient.resolved ? 'Resolved' : 'Unresolved'}</Badge>
          </div>
        }
      />
      <PanelBody className="space-y-4">
        {ingredient.canonical_smiles ? (
          <div>
            <SectionTitle>Canonical SMILES</SectionTitle>
            <p className="break-all border border-line bg-mist px-3 py-2 font-mono text-xs text-ink">
              {ingredient.canonical_smiles}
            </p>
          </div>
        ) : null}

        <KeyValue
          entries={[
            ['Molecular formula', ingredient.molecular_formula ?? '—'],
            ['Molecular weight', ingredient.molecular_weight ? `${formatNumber(ingredient.molecular_weight, 2)} g/mol` : '—'],
            ['InChIKey', ingredient.inchikey ? <span className="font-mono text-xs">{ingredient.inchikey}</span> : '—'],
            ['Structure source', ingredient.structure_source ? titleCase(ingredient.structure_source) : '—'],
            ['cLogP', formatNumber(d.MolLogP, 2)],
            ['TPSA', d.TPSA !== undefined ? `${formatNumber(d.TPSA, 1)} Å²` : '—'],
            ['H-bond donors / acceptors', d.NumHDonors !== undefined ? `${d.NumHDonors} / ${d.NumHAcceptors}` : '—'],
            ['Rotatable bonds', d.NumRotatableBonds !== undefined ? String(d.NumRotatableBonds) : '—'],
          ]}
        />

        {ingredient.mechanism ? (
          <div>
            <SectionTitle>Mechanism of action</SectionTitle>
            <p className="max-w-prose text-sm text-ink-soft">{ingredient.mechanism}</p>
          </div>
        ) : null}

        {ingredient.targets.length > 0 ? (
          <div>
            <SectionTitle>Therapeutic targets</SectionTitle>
            <div className="flex flex-wrap gap-1.5">
              {ingredient.targets.map((t, i) => (
                <Badge key={i} className="border-accent/30 bg-accent-soft text-accent-deep">
                  {String(t.name ?? t)}
                  {t.action ? ` · ${String(t.action)}` : ''}
                </Badge>
              ))}
            </div>
          </div>
        ) : null}

        {(ingredient.cyp.substrate.length > 0 ||
          ingredient.cyp.inhibitor.length > 0 ||
          ingredient.cyp.inducer.length > 0) ? (
          <div>
            <SectionTitle>Cytochrome P450 roles</SectionTitle>
            <div className="flex flex-wrap gap-1.5">
              {ingredient.cyp.substrate.map((e) => (
                <Badge key={`s-${e}`}>substrate · {e}</Badge>
              ))}
              {ingredient.cyp.inhibitor.map((e, i) => (
                <Badge key={`i-${i}`} className="border-caution/40 bg-caution-soft text-caution">
                  inhibitor · {e.enzyme} ({e.strength})
                </Badge>
              ))}
              {ingredient.cyp.inducer.map((e, i) => (
                <Badge key={`d-${i}`} className="border-caution/40 bg-caution-soft text-caution">
                  inducer · {e.enzyme} ({e.strength})
                </Badge>
              ))}
            </div>
          </div>
        ) : null}

        {ingredient.indications.length > 0 ? (
          <div>
            <SectionTitle>Approved indications identified</SectionTitle>
            <BulletList items={ingredient.indications} />
          </div>
        ) : null}

        {ingredient.form.notes.length > 0 ? (
          <div>
            <SectionTitle>Form notes</SectionTitle>
            <BulletList items={ingredient.form.notes} tone="caution" icon="◦" />
          </div>
        ) : null}

        {ingredient.missing_information.length > 0 ? (
          <div>
            <SectionTitle hint="Named absences, not omissions.">Missing information</SectionTitle>
            <BulletList items={ingredient.missing_information} tone="caution" icon="◦" />
          </div>
        ) : null}

        {ingredient.source_statuses.length > 0 ? (
          <div>
            <SectionTitle>Source status</SectionTitle>
            <ul className="space-y-1.5">
              {ingredient.source_statuses.map((s, i) => (
                <li key={i} className="flex flex-wrap items-center gap-2 text-xs text-ink-muted">
                  <SourceStatusBadge status={s.status} />
                  <span className="font-medium text-ink-soft">{s.source}</span>
                  {s.detail ? <span className="max-w-prose">{s.detail}</span> : null}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </PanelBody>
    </Panel>
  );
}
