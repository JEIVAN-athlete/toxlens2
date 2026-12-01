import type { ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { useHealth } from '@/hooks/useApi';
import { Dot, cx } from '@/components/ui/primitives';

const NAV = [
  { to: '/', label: 'Overview', end: true },
  { to: '/new', label: 'New assessment' },
  { to: '/analyses', label: 'Assessments' },
  { to: '/models', label: 'Models & data' },
];

function HealthPill() {
  const { data, isError } = useHealth();
  const status = isError ? 'down' : (data?.status ?? 'checking');
  const tone =
    status === 'ok'
      ? 'bg-supported'
      : status === 'degraded'
        ? 'bg-caution'
        : status === 'checking'
          ? 'bg-line-strong'
          : 'bg-risk';
  return (
    <span className="flex items-center gap-2 font-mono text-2xs uppercase tracking-[0.1em] text-ink-faint">
      <Dot className={tone} />
      {status === 'ok' ? 'systems nominal' : status}
    </span>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const location = useLocation();
  return (
    <div className="min-h-screen bg-mist">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:border focus:border-ink focus:bg-paper focus:px-3 focus:py-2 focus:text-sm"
      >
        Skip to content
      </a>
      <header className="sticky top-0 z-30 border-b border-line-dark bg-ink text-paper">
        <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-6 px-5">
          <Link to="/" className="flex items-center gap-2.5">
            <span
              className="flex h-7 w-7 items-center justify-center border border-accent/50 bg-accent/15 font-mono text-xs font-semibold text-accent"
              aria-hidden
            >
              DC
            </span>
            <span className="leading-tight">
              <span className="block text-sm font-semibold tracking-tight">
                ToxLens
              </span>
              <span className="block font-mono text-2xs uppercase tracking-[0.12em] text-paper/55">
                Evidence-based risk assessment
              </span>
            </span>
          </Link>
          <nav className="ml-4 hidden items-center gap-1 md:flex" aria-label="Main">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cx(
                    'px-3 py-1.5 text-sm transition-colors duration-fast',
                    isActive || (item.to !== '/' && location.pathname.startsWith(item.to))
                      ? 'bg-paper/12 text-paper'
                      : 'text-paper/70 hover:bg-paper/8 hover:text-paper',
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4">
            <span className="hidden font-mono text-2xs uppercase tracking-[0.1em] text-paper/45 lg:inline">
              research decision support · not for clinical use
            </span>
            <HealthPill />
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-[1600px] px-5 py-6">
        {children}
      </main>
      <footer className="border-t border-line bg-paper">
        <div className="mx-auto max-w-[1600px] px-5 py-5 text-xs text-ink-muted">
          <p className="max-w-prose">
            This platform supports pharmaceutical R&amp;D decisions. It does not declare a
            combination safe or effective, does not replace laboratory testing, and carries no
            clinical or regulatory approval. Individual-ingredient model predictions are never
            combined into a pair-level risk score.
          </p>
        </div>
      </footer>
    </div>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow ? (
          <p className="font-mono text-2xs uppercase tracking-[0.14em] text-ink-faint">{eyebrow}</p>
        ) : null}
        <h1 className="mt-1 text-3xl font-semibold tracking-tight text-ink">{title}</h1>
        {description ? (
          <p className="mt-2 max-w-prose text-sm text-ink-muted">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}
