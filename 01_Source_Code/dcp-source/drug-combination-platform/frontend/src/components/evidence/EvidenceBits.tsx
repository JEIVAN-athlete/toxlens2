/** Evidence-aware display components.
 *
 * Every finding, every piece of evidence and every gap is rendered through one
 * of these, so a grade label and a provenance line are structurally impossible
 * to omit. A hypothesis and a clinical finding can therefore never acquire the
 * same visual authority — the failure the legacy project made.
 */
import { useState } from 'react';
import type { EvidenceGrade, EvidenceItem, EvidenceListItem, Finding } from '@/types/api';
import {
  CONCERN_CLASS,
  CONCERN_LABEL,
  GRADE_CLASS,
  GRADE_DOT,
  GRADE_LABEL,
  GRADE_SHORT,
  SOURCE_STATUS_CLASS,
} from '@/lib/evidence';
import { Badge, BulletList, Dot, EmptyState, Panel, SectionTitle, cx } from '@/components/ui/primitives';
import { titleCase } from '@/lib/format';

export function GradeBadge({ grade, short = false }: { grade: EvidenceGrade; short?: boolean }) {
  return (
    <Badge className={GRADE_CLASS[grade]} title={`Evidence grade: ${GRADE_LABEL[grade]}`}>
      <Dot className={GRADE_DOT[grade]} />
      {short ? GRADE_SHORT[grade] : GRADE_LABEL[grade]}
    </Badge>
  );
}

export function ConcernBadge({ level }: { level: Finding['concern_level'] }) {
  return <Badge className={CONCERN_CLASS[level]}>{CONCERN_LABEL[level]}</Badge>;
}

export function SourceStatusBadge({ status }: { status: string }) {
  return (
    <Badge className={SOURCE_STATUS_CLASS[status] ?? SOURCE_STATUS_CLASS.disabled}>
      {titleCase(status)}
    </Badge>
  );
}

export function FindingCard({
  finding,
  evidence,
  onEvidenceClick,
}: {
  finding: Finding;
  evidence?: Record<string, EvidenceItem>;
  onEvidenceClick?: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const linked = finding.evidence_ids
    .map((id) => evidence?.[id])
    .filter((e): e is EvidenceItem => Boolean(e));

  return (
    <article className="border border-line bg-paper">
      <div className="flex flex-wrap items-start justify-between gap-2 px-4 pt-3">
        <h4 className="min-w-0 flex-1 text-sm font-semibold leading-5 text-ink">
          {finding.headline}
        </h4>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <GradeBadge grade={finding.grade} short />
          <ConcernBadge level={finding.concern_level} />
        </div>
      </div>
      <p className="max-w-prose px-4 pt-2 text-sm text-ink-soft">{finding.detail}</p>
      {finding.mechanism ? (
        <p className="mx-4 mt-2.5 border-l-2 border-accent/40 bg-accent-soft/50 px-3 py-2 text-xs text-ink-soft">
          <span className="font-mono text-2xs uppercase tracking-[0.1em] text-accent-deep">
            Mechanism
          </span>
          <br />
          {finding.mechanism}
        </p>
      ) : null}
      {finding.conflicts_with.length > 0 ? (
        <p className="mx-4 mt-2.5 border-l-2 border-caution px-3 py-1.5 text-xs text-caution">
          Conflicts with {finding.conflicts_with.length} other finding
          {finding.conflicts_with.length === 1 ? '' : 's'} — both are shown rather than
          reconciled.
        </p>
      ) : null}
      <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line px-4 py-2">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="font-mono text-2xs uppercase tracking-[0.1em] text-accent-deep hover:underline"
        >
          {open ? 'Hide' : 'Show'} supporting evidence ({finding.evidence_ids.length})
        </button>
        {finding.evidence_ids.slice(0, 3).map((id) => (
          <button
            key={id}
            type="button"
            onClick={() => onEvidenceClick?.(id)}
            className="font-mono text-2xs text-ink-faint hover:text-accent-deep hover:underline"
          >
            {id}
          </button>
        ))}
      </div>
      {open ? (
        <div className="space-y-2 border-t border-line bg-mist px-4 py-3">
          {linked.length > 0 ? (
            linked.map((item) => <EvidenceRow key={item.id} item={item} />)
          ) : (
            <p className="text-xs text-ink-muted">
              Evidence records for this finding are listed in the Evidence Explorer under the ids
              above.
            </p>
          )}
        </div>
      ) : null}
    </article>
  );
}

export function EvidenceRow({ item }: { item: EvidenceItem }) {
  const p = item.provenance;
  return (
    <div className="border border-line bg-paper px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <GradeBadge grade={item.grade} short />
        <Badge>{titleCase(p.source_type)}</Badge>
        {p.identifier ? (
          <span className="font-mono text-2xs text-ink-faint">{p.identifier}</span>
        ) : null}
      </div>
      <p className="mt-2 max-w-prose text-sm text-ink-soft">{item.statement}</p>
      <ProvenanceLine
        sourceName={p.source_name}
        title={p.title}
        url={p.url}
        studyType={p.study_type}
        experimentalModel={p.experimental_model}
        publicationDate={p.publication_date}
      />
      {item.quantitative_effect ? (
        <p className="mt-1.5 font-mono text-xs text-ink">{item.quantitative_effect}</p>
      ) : null}
      {item.dose_context?.description ? (
        <p className="mt-1.5 text-xs text-ink-muted">Dose context: {item.dose_context.description}</p>
      ) : null}
      {item.limitations.length > 0 ? (
        <ul className="mt-1.5 space-y-1">
          {item.limitations.map((l, i) => (
            <li key={i} className="text-xs text-caution">
              Limitation: {l}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export function ProvenanceLine({
  sourceName,
  title,
  url,
  studyType,
  experimentalModel,
  publicationDate,
}: {
  sourceName: string;
  title?: string | null;
  url?: string | null;
  studyType?: string | null;
  experimentalModel?: string | null;
  publicationDate?: string | null;
}) {
  const parts = [studyType, experimentalModel, publicationDate].filter(Boolean) as string[];
  return (
    <p className="mt-1.5 text-xs text-ink-muted">
      <span className="font-medium text-ink-soft">{sourceName}</span>
      {title ? <> · {title}</> : null}
      {parts.length > 0 ? <> · {parts.join(' · ')}</> : null}
      {url ? (
        <>
          {' · '}
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent-deep underline decoration-accent/40 hover:decoration-accent"
          >
            source
          </a>
        </>
      ) : null}
    </p>
  );
}

export function EvidenceListRow({
  item,
  onSelect,
}: {
  item: EvidenceListItem;
  onSelect?: (item: EvidenceListItem) => void;
}) {
  return (
    <button
      type="button"
      onClick={() => onSelect?.(item)}
      className="block w-full border-b border-line px-4 py-3 text-left transition-colors duration-fast hover:bg-mist"
    >
      <div className="flex flex-wrap items-center gap-1.5">
        <GradeBadge grade={item.grade} short />
        {item.about_combination ? (
          <Badge className="border-accent/40 bg-accent-soft text-accent-deep">
            Combination-specific
          </Badge>
        ) : null}
        <Badge>{titleCase(item.source_type)}</Badge>
        {item.modules.map((m) => (
          <span key={m} className="font-mono text-2xs text-ink-faint">
            {m}
          </span>
        ))}
      </div>
      <p className="mt-1.5 max-w-prose text-sm text-ink">{item.statement}</p>
      <ProvenanceLine
        sourceName={item.source_name}
        title={item.title}
        url={item.url}
        studyType={item.study_type}
        experimentalModel={item.experimental_model}
        publicationDate={item.publication_date}
      />
    </button>
  );
}

/** Gaps are rendered as content, never as an absence of content. */
export function GapPanel({
  gaps,
  title = 'Missing evidence',
  description,
}: {
  gaps: string[];
  title?: string;
  description?: string;
}) {
  if (gaps.length === 0) return null;
  return (
    <Panel className="border-caution/40 bg-caution-soft/40">
      <div className="px-4 py-3">
        <SectionTitle hint={description}>
          {title} ({gaps.length})
        </SectionTitle>
        <BulletList items={gaps} tone="caution" icon="◦" />
      </div>
    </Panel>
  );
}

export function RecommendationPanel({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <Panel>
      <div className="px-4 py-3">
        <SectionTitle hint="Experiments that would resolve the gaps above.">
          Recommended investigations ({items.length})
        </SectionTitle>
        <ol className="space-y-1.5">
          {items.map((item, i) => (
            <li key={i} className="flex gap-2.5 text-sm text-ink-soft">
              <span className="font-mono text-2xs tabular-nums text-accent-deep">
                {String(i + 1).padStart(2, '0')}
              </span>
              <span className="max-w-prose">{item}</span>
            </li>
          ))}
        </ol>
      </div>
    </Panel>
  );
}

export function ModuleFindings({
  findings,
  evidence,
  emptyTitle,
  emptyDescription,
  onEvidenceClick,
}: {
  findings: Finding[];
  evidence?: Record<string, EvidenceItem>;
  emptyTitle: string;
  emptyDescription?: string;
  onEvidenceClick?: (id: string) => void;
}) {
  if (findings.length === 0) {
    return <EmptyState title={emptyTitle} description={emptyDescription} tone="caution" />;
  }
  return (
    <div className="space-y-3">
      {findings.map((f) => (
        <FindingCard key={f.id} finding={f} evidence={evidence} onEvidenceClick={onEvidenceClick} />
      ))}
    </div>
  );
}

export function GradeDistribution({ counts }: { counts: Record<string, number> }) {
  const entries = Object.entries(counts).filter(([, n]) => n > 0);
  const total = entries.reduce((sum, [, n]) => sum + n, 0);
  if (total === 0) return null;
  return (
    <div>
      <div className="flex h-2 w-full overflow-hidden border border-line">
        {entries.map(([grade, n]) => (
          <div
            key={grade}
            className={cx(GRADE_DOT[grade as EvidenceGrade] ?? 'bg-line-strong')}
            style={{ width: `${(n / total) * 100}%` }}
            title={`${GRADE_LABEL[grade as EvidenceGrade] ?? grade}: ${n}`}
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
        {entries.map(([grade, n]) => (
          <span key={grade} className="flex items-center gap-1.5 text-2xs text-ink-muted">
            <Dot className={GRADE_DOT[grade as EvidenceGrade] ?? 'bg-line-strong'} />
            {GRADE_LABEL[grade as EvidenceGrade] ?? grade} · {n}
          </span>
        ))}
      </div>
    </div>
  );
}
