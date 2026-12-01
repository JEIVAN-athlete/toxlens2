/** Candidate input.
 *
 * Resolution runs against the backend before an assessment can start, so the
 * researcher confirms the normalised identities — including salt form and
 * stereochemistry caveats — rather than discovering later that a name matched
 * something unintended. Submitting the same ingredient twice is refused here and
 * again server-side.
 */
import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '@/lib/api';
import { useStartAnalysis, useSuggestions } from '@/hooks/useApi';
import { PageHeader } from '@/components/layout/AppShell';
import {
  Badge,
  Banner,
  BulletList,
  Button,
  Panel,
  PanelBody,
  PanelHeader,
  SectionTitle,
  Spinner,
  TextArea,
  TextField,
} from '@/components/ui/primitives';
import type { Ingredient } from '@/types/api';
import { formatNumber } from '@/lib/format';

function IngredientPicker({
  slot,
  value,
  onChange,
  resolved,
  resolving,
  onResolve,
}: {
  slot: 'A' | 'B';
  value: string;
  onChange: (v: string) => void;
  resolved: Ingredient | null;
  resolving: boolean;
  onResolve: () => void;
}) {
  const { data: suggestions } = useSuggestions(value);
  const [focused, setFocused] = useState(false);

  return (
    <Panel>
      <PanelHeader
        eyebrow={`Active pharmaceutical ingredient ${slot}`}
        title={resolved?.preferred_name ?? `Select API ${slot}`}
        subtitle={resolved?.therapeutic_class ?? 'Enter a generic name, a synonym, or a SMILES string.'}
      />
      <PanelBody className="space-y-3">
        <div className="relative">
          <TextField
            id={`api-${slot}`}
            label={`Name or SMILES`}
            value={value}
            onChange={onChange}
            placeholder={slot === 'A' ? 'e.g. metformin' : 'e.g. sitagliptin'}
            maxLength={300}
          />
          <div onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} />
          {focused && suggestions && suggestions.length > 0 ? (
            <ul className="absolute z-20 mt-1 w-full border border-line-strong bg-paper shadow-overlay">
              {suggestions.slice(0, 8).map((s) => (
                <li key={s.key}>
                  <button
                    type="button"
                    onMouseDown={() => {
                      onChange(s.name);
                      setFocused(false);
                    }}
                    className="flex w-full items-baseline justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-mist"
                  >
                    <span className="text-ink">{s.name}</span>
                    <span className="text-2xs text-ink-faint">{s.therapeutic_class}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          <Button onClick={onResolve} disabled={!value.trim() || resolving} size="sm">
            {resolving ? 'Resolving…' : 'Resolve identity'}
          </Button>
          {suggestions && suggestions.length > 0 && !resolved ? (
            <span className="text-xs text-ink-muted">
              {suggestions.length} catalogue match{suggestions.length === 1 ? '' : 'es'}
            </span>
          ) : null}
        </div>

        {resolving ? <Spinner label="Resolving against catalogue and external sources…" /> : null}

        {resolved ? (
          <div className="space-y-3 border-t border-line pt-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge
                className={
                  resolved.resolved
                    ? 'border-supported/30 bg-supported-soft text-supported'
                    : 'border-risk/40 bg-risk-soft text-risk'
                }
              >
                {resolved.resolved ? 'Identity confirmed' : 'Not resolved'}
              </Badge>
              {resolved.narrow_therapeutic_index ? (
                <Badge className="border-caution/40 bg-caution-soft text-caution">
                  Narrow therapeutic index
                </Badge>
              ) : null}
              {resolved.structure_source ? <Badge>{resolved.structure_source}</Badge> : null}
            </div>

            {resolved.canonical_smiles ? (
              <p className="break-all border border-line bg-mist px-2.5 py-2 font-mono text-2xs text-ink">
                {resolved.canonical_smiles}
              </p>
            ) : null}

            <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs">
              <div>
                <dt className="text-ink-faint">Formula</dt>
                <dd className="text-ink">{resolved.molecular_formula ?? '—'}</dd>
              </div>
              <div>
                <dt className="text-ink-faint">MW</dt>
                <dd className="tabular-nums text-ink">
                  {resolved.molecular_weight ? formatNumber(resolved.molecular_weight, 2) : '—'}
                </dd>
              </div>
              <div className="col-span-2">
                <dt className="text-ink-faint">InChIKey</dt>
                <dd className="font-mono text-2xs text-ink">{resolved.inchikey ?? '—'}</dd>
              </div>
            </dl>

            {resolved.form.notes.length > 0 ? (
              <div>
                <SectionTitle>Form caveats</SectionTitle>
                <BulletList items={resolved.form.notes} tone="caution" icon="◦" />
              </div>
            ) : null}

            {resolved.unresolved_reason ? (
              <Banner tone="caution" title="Identity could not be fully resolved">
                {resolved.unresolved_reason}
              </Banner>
            ) : null}
          </div>
        ) : null}
      </PanelBody>
    </Panel>
  );
}

export function NewAnalysisPage() {
  const navigate = useNavigate();
  const start = useStartAnalysis();

  const [a, setA] = useState('');
  const [b, setB] = useState('');
  const [resolvedA, setResolvedA] = useState<Ingredient | null>(null);
  const [resolvedB, setResolvedB] = useState<Ingredient | null>(null);
  const [resolvingA, setResolvingA] = useState(false);
  const [resolvingB, setResolvingB] = useState(false);
  const [therapeuticArea, setTherapeuticArea] = useState('');
  const [objective, setObjective] = useState('');
  const [dosageForm, setDosageForm] = useState('');
  const [context, setContext] = useState('');
  const [conflict, setConflict] = useState<string | null>(null);

  useEffect(() => setResolvedA(null), [a]);
  useEffect(() => setResolvedB(null), [b]);

  const duplicate = useMemo(() => {
    if (resolvedA?.inchikey && resolvedB?.inchikey) {
      return resolvedA.inchikey === resolvedB.inchikey;
    }
    return Boolean(a.trim()) && a.trim().toLowerCase() === b.trim().toLowerCase();
  }, [a, b, resolvedA, resolvedB]);

  async function resolve(slot: 'A' | 'B') {
    const query = slot === 'A' ? a : b;
    const setResolving = slot === 'A' ? setResolvingA : setResolvingB;
    const setResolved = slot === 'A' ? setResolvedA : setResolvedB;
    setResolving(true);
    setConflict(null);
    try {
      const response = await api.resolve(query);
      setResolved(response.ingredient ?? (response as unknown as Ingredient));
    } catch (err) {
      setConflict((err as Error).message);
    } finally {
      setResolving(false);
    }
  }

  async function submit() {
    setConflict(null);
    if (duplicate) {
      setConflict(
        'API A and API B resolve to the same active ingredient. A combination assessment needs two different ingredients.',
      );
      return;
    }
    try {
      const pair = await api.resolvePair(a, b);
      if (pair.conflict) {
        setConflict(pair.conflict);
        return;
      }
    } catch {
      // Pair pre-check is advisory; the backend validates again on start.
    }
    const status = await start.mutateAsync({
      ingredient_a: a.trim(),
      ingredient_b: b.trim(),
      therapeutic_area: therapeuticArea.trim() || null,
      research_objective: objective.trim() || null,
      dosage_form: dosageForm.trim() || null,
      additional_context: context.trim() || null,
    });
    navigate(`/analyses/${status.analysis_id}`);
  }

  return (
    <>
      <PageHeader
        eyebrow="New combination assessment"
        title="Candidate ingredients"
        description="Both ingredients are normalised before the assessment runs. Optional context is recorded in the report but is never treated as evidence."
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <IngredientPicker
          slot="A"
          value={a}
          onChange={setA}
          resolved={resolvedA}
          resolving={resolvingA}
          onResolve={() => void resolve('A')}
        />
        <IngredientPicker
          slot="B"
          value={b}
          onChange={setB}
          resolved={resolvedB}
          resolving={resolvingB}
          onResolve={() => void resolve('B')}
        />
      </div>

      {duplicate && (a.trim() || b.trim()) ? (
        <div className="mt-4">
          <Banner tone="risk" title="Both slots refer to the same ingredient">
            A combination assessment requires two distinct active ingredients. Salt forms and
            stereoisomers of the same parent structure are also refused, because they share an
            active moiety.
          </Banner>
        </div>
      ) : null}

      {conflict ? (
        <div className="mt-4">
          <Banner tone="caution" title="Cannot start this assessment">
            {conflict}
          </Banner>
        </div>
      ) : null}

      <Panel className="mt-4">
        <PanelHeader
          title="Research context"
          subtitle="Optional. Recorded for traceability and used to focus literature queries."
        />
        <PanelBody className="grid gap-4 md:grid-cols-2">
          <TextField
            id="therapeutic-area"
            label="Intended therapeutic area"
            value={therapeuticArea}
            onChange={setTherapeuticArea}
            placeholder="e.g. type 2 diabetes"
            maxLength={300}
          />
          <TextField
            id="dosage-form"
            label="Proposed dosage form"
            value={dosageForm}
            onChange={setDosageForm}
            placeholder="e.g. immediate-release fixed-dose tablet"
            maxLength={200}
            hint="Drives the formulation compatibility questions asked."
          />
          <TextArea
            id="objective"
            label="Research objective"
            value={objective}
            onChange={setObjective}
            placeholder="What decision should this assessment support?"
            maxLength={4000}
          />
          <TextArea
            id="context"
            label="Additional context"
            value={context}
            onChange={setContext}
            placeholder="Known constraints, prior in-house data, intended patient population…"
            maxLength={8000}
          />
        </PanelBody>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-5 py-4">
          <p className="max-w-prose text-xs text-ink-muted">
            The assessment reports what the available sources support. An objective stated here is
            not evidence for it.
          </p>
          <Button
            variant="primary"
            onClick={() => void submit()}
            disabled={!a.trim() || !b.trim() || duplicate || start.isPending}
          >
            {start.isPending ? 'Starting…' : 'Start assessment'}
          </Button>
        </div>
      </Panel>

      {start.isError ? (
        <div className="mt-4">
          <Banner tone="risk" title="The assessment could not be started">
            {(start.error as Error).message}
          </Banner>
        </div>
      ) : null}
    </>
  );
}
