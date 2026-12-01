/** The design system.
 *
 * Surfaces are defined by 1px borders rather than shadows, spacing is on a 4px
 * grid, and there is one accent colour. The intent is an instrument panel for
 * reading dense scientific output, not a deck of floating cards.
 */
import type { ReactNode } from 'react';

function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}

export { cx };

export function Panel({
  children,
  className,
  as: Tag = 'section',
}: {
  children: ReactNode;
  className?: string;
  as?: 'section' | 'div' | 'article' | 'aside';
}) {
  return <Tag className={cx('border border-line bg-paper', className)}>{children}</Tag>;
}

export function PanelHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  eyebrow?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
      <div className="min-w-0">
        {eyebrow ? (
          <p className="mb-1 font-mono text-2xs uppercase tracking-[0.12em] text-ink-faint">
            {eyebrow}
          </p>
        ) : null}
        <h2 className="text-lg font-semibold tracking-tight text-ink">{title}</h2>
        {subtitle ? <p className="mt-1 max-w-prose text-sm text-ink-muted">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </header>
  );
}

export function PanelBody({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx('px-5 py-4', className)}>{children}</div>;
}

export function SectionTitle({
  children,
  hint,
  id,
}: {
  children: ReactNode;
  hint?: ReactNode;
  id?: string;
}) {
  return (
    <div className="mb-3" id={id}>
      <h3 className="font-mono text-2xs font-medium uppercase tracking-[0.14em] text-ink-muted">
        {children}
      </h3>
      {hint ? <p className="mt-1 max-w-prose text-sm text-ink-muted">{hint}</p> : null}
    </div>
  );
}

export function Badge({
  children,
  className,
  title,
}: {
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cx(
        'inline-flex items-center gap-1.5 whitespace-nowrap border px-2 py-0.5 font-mono text-2xs font-medium uppercase tracking-[0.08em]',
        className ?? 'border-line-strong bg-mist text-ink-muted',
      )}
    >
      {children}
    </span>
  );
}

export function Dot({ className }: { className?: string }) {
  return <span className={cx('inline-block h-1.5 w-1.5 rounded-full', className)} aria-hidden />;
}

type ButtonProps = {
  children: ReactNode;
  onClick?: () => void;
  type?: 'button' | 'submit';
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  size?: 'sm' | 'md';
  disabled?: boolean;
  className?: string;
  title?: string;
};

export function Button({
  children,
  onClick,
  type = 'button',
  variant = 'secondary',
  size = 'md',
  disabled,
  className,
  title,
}: ButtonProps) {
  const base =
    'inline-flex items-center justify-center gap-2 border font-medium transition-colors duration-fast disabled:cursor-not-allowed disabled:opacity-50';
  const sizes = { sm: 'px-2.5 py-1 text-xs', md: 'px-3.5 py-2 text-sm' };
  const variants = {
    primary: 'border-ink bg-ink text-paper hover:bg-ink-soft',
    secondary: 'border-line-strong bg-paper text-ink hover:bg-mist',
    ghost: 'border-transparent bg-transparent text-ink-muted hover:bg-mist hover:text-ink',
    danger: 'border-risk/40 bg-risk-soft text-risk hover:bg-risk/10',
  };
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={cx(base, sizes[size], variants[variant], className)}
    >
      {children}
    </button>
  );
}

export function LinkButton({
  href,
  children,
  variant = 'secondary',
  download,
}: {
  href: string;
  children: ReactNode;
  variant?: 'primary' | 'secondary';
  download?: boolean | string;
}) {
  const variants = {
    primary: 'border-ink bg-ink text-paper hover:bg-ink-soft',
    secondary: 'border-line-strong bg-paper text-ink hover:bg-mist',
  };
  return (
    <a
      href={href}
      download={download}
      className={cx(
        'inline-flex items-center justify-center gap-2 border px-3.5 py-2 text-sm font-medium transition-colors duration-fast',
        variants[variant],
      )}
    >
      {children}
    </a>
  );
}

export function TextField({
  label,
  value,
  onChange,
  placeholder,
  hint,
  id,
  maxLength,
  error,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  hint?: ReactNode;
  id: string;
  maxLength?: number;
  error?: string | null;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-ink">
        {label}
      </label>
      {hint ? <p className="mt-0.5 text-xs text-ink-muted">{hint}</p> : null}
      <input
        id={id}
        value={value}
        maxLength={maxLength}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className={cx(
          'mt-1.5 w-full border bg-paper px-3 py-2 text-sm text-ink placeholder:text-ink-faint',
          error ? 'border-risk' : 'border-line-strong',
        )}
      />
      {error ? <p className="mt-1 text-xs text-risk">{error}</p> : null}
    </div>
  );
}

export function TextArea({
  label,
  value,
  onChange,
  placeholder,
  id,
  rows = 3,
  hint,
  maxLength,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  id: string;
  rows?: number;
  hint?: ReactNode;
  maxLength?: number;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-ink">
        {label}
      </label>
      {hint ? <p className="mt-0.5 text-xs text-ink-muted">{hint}</p> : null}
      <textarea
        id={id}
        rows={rows}
        value={value}
        maxLength={maxLength}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1.5 w-full resize-y border border-line-strong bg-paper px-3 py-2 text-sm text-ink placeholder:text-ink-faint"
      />
    </div>
  );
}

export function StatTile({
  label,
  value,
  caption,
  tone = 'default',
}: {
  label: string;
  value: ReactNode;
  caption?: ReactNode;
  tone?: 'default' | 'supported' | 'caution' | 'risk';
}) {
  const tones = {
    default: 'text-ink',
    supported: 'text-supported',
    caution: 'text-caution',
    risk: 'text-risk',
  };
  return (
    <div className="border border-line bg-paper px-4 py-3">
      <p className="font-mono text-2xs uppercase tracking-[0.1em] text-ink-faint">{label}</p>
      <p className={cx('mt-1 text-2xl font-semibold tabular-nums tracking-tight', tones[tone])}>
        {value}
      </p>
      {caption ? <p className="mt-0.5 text-xs text-ink-muted">{caption}</p> : null}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
  tone = 'neutral',
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  tone?: 'neutral' | 'caution';
}) {
  return (
    <div
      className={cx(
        'border border-dashed px-5 py-8 text-center',
        tone === 'caution' ? 'border-caution/40 bg-caution-soft/40' : 'border-line-strong bg-mist',
      )}
    >
      <p className="text-sm font-medium text-ink">{title}</p>
      {description ? (
        <p className="mx-auto mt-1.5 max-w-measure text-sm text-ink-muted">{description}</p>
      ) : null}
      {action ? <div className="mt-4 flex justify-center">{action}</div> : null}
    </div>
  );
}

export function Banner({
  tone,
  title,
  children,
}: {
  tone: 'info' | 'caution' | 'risk' | 'supported';
  title: ReactNode;
  children?: ReactNode;
}) {
  const tones = {
    info: 'border-accent/30 bg-accent-soft text-ink',
    caution: 'border-caution/40 bg-caution-soft text-ink',
    risk: 'border-risk/40 bg-risk-soft text-ink',
    supported: 'border-supported/30 bg-supported-soft text-ink',
  };
  return (
    <div className={cx('border px-4 py-3', tones[tone])}>
      <p className="text-sm font-semibold">{title}</p>
      {children ? <div className="mt-1 max-w-prose text-sm text-ink-soft">{children}</div> : null}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-ink-muted" role="status">
      <span className="h-3 w-3 animate-spin border border-line-strong border-t-accent" aria-hidden />
      {label ?? 'Loading…'}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('animate-pulse bg-mist-deep', className ?? 'h-4 w-full')} />;
}

export function KeyValue({
  entries,
  columns = 2,
}: {
  entries: [string, ReactNode][];
  columns?: 1 | 2 | 3;
}) {
  const cols = { 1: 'sm:grid-cols-1', 2: 'sm:grid-cols-2', 3: 'sm:grid-cols-3' };
  return (
    <dl className={cx('grid grid-cols-1 gap-x-6 gap-y-2.5', cols[columns])}>
      {entries.map(([key, value]) => (
        <div key={key} className="flex items-baseline justify-between gap-3 border-b border-line pb-2">
          <dt className="text-xs text-ink-muted">{key}</dt>
          <dd className="text-right text-sm tabular-nums text-ink">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function BulletList({
  items,
  tone = 'neutral',
  icon,
}: {
  items: string[];
  tone?: 'neutral' | 'caution' | 'supported';
  icon?: string;
}) {
  const tones = {
    neutral: 'text-ink-soft',
    caution: 'text-caution',
    supported: 'text-supported',
  };
  return (
    <ul className="space-y-1.5">
      {items.map((item, i) => (
        <li key={i} className="flex gap-2 text-sm text-ink-soft">
          <span className={cx('select-none font-mono text-xs leading-5', tones[tone])} aria-hidden>
            {icon ?? '—'}
          </span>
          <span className="max-w-prose">{item}</span>
        </li>
      ))}
    </ul>
  );
}
