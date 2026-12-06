// A titled section with a Cypher drawer: the exact named queries behind it, their
// params and the engine's own execution time (envelope.timings.elapsed_ms).
import { useId, useState, type ReactNode } from 'react';
import { ms } from '../lib/format.ts';
import { useExplorer, type Run } from '../lib/explorer.ts';

interface PanelProps {
  title: ReactNode;
  runs: Run<unknown>[];
  children: ReactNode;
  className?: string;
  /** One line under the title saying what the panel shows. */
  note?: ReactNode;
  /** Extra controls in the header, left of the Cypher toggle. */
  actions?: ReactNode;
  /** Heading level (2 by default). */
  level?: 2 | 3;
}

const engineMs = (run: Run<unknown>) => run.envelope?.timings?.elapsed_ms;

export function Panel({ title, runs, children, className = '', note, actions, level = 2 }: PanelProps) {
  const [open, setOpen] = useState(false);
  const drawerId = useId();
  const shown = runs.filter((r) => r.status !== 'skipped');
  const total = shown.reduce((t, r) => t + (engineMs(r) ?? 0), 0);
  const loading = shown.some((r) => r.status === 'loading');
  const failed = shown.filter((r) => r.status === 'error');
  const H = level === 2 ? 'h2' : 'h3';

  return (
    <section className={`panel ${className}`} aria-busy={loading}>
      <header className="panel-head">
        <div className="panel-title">
          <H>{title}</H>
          {note && <p className="panel-note">{note}</p>}
        </div>
        <div className="panel-actions">
          {actions}
          {shown.length > 0 && (
            <button
              type="button"
              className="cypher-toggle"
              aria-expanded={open}
              aria-controls={drawerId}
              onClick={() => setOpen(!open)}
              title="Show the named Cypher queries behind this panel"
            >
              <span>Cypher</span>
              <span className="cypher-ms">{loading ? 'running' : ms(total)}</span>
            </button>
          )}
        </div>
      </header>
      {open && (
        <div className="drawer" id={drawerId}>
          {shown.map((run, i) => (
            <QueryCard key={`${run.query.name}-${i}`} run={run} />
          ))}
        </div>
      )}
      {failed.map((run, i) => (
        <p key={`${run.query.name}-${i}`} className="error" role="alert">
          <code>{run.query.name}</code> failed: {run.error}
        </p>
      ))}
      {children}
    </section>
  );
}

function QueryCard({ run }: { run: Run<unknown> }) {
  const { openConsole } = useExplorer();
  const t = run.envelope?.timings;
  const params = Object.keys(run.params).length ? JSON.stringify(run.params, null, 1).replace(/\n\s*/g, ' ') : 'none';
  return (
    <article className="query-card">
      <div className="query-card-head">
        <div>
          <code className="query-name">{run.query.name}</code>
          {run.query.title && run.query.title !== run.query.name && <span className="query-title">{run.query.title}</span>}
          <p>{run.query.description}</p>
        </div>
        <button type="button" className="ghost small-btn" onClick={() => openConsole(run.query.cypher.trim(), run.params)}>
          Open in console
        </button>
      </div>
      <pre className="cypher">{run.query.cypher.trim()}</pre>
      <dl className="query-facts">
        <div>
          <dt>Params</dt>
          <dd>
            <code>{params}</code>
          </dd>
        </div>
        <div>
          <dt>Engine time</dt>
          <dd>
            {t ? (
              <>
                <strong>{ms(t.elapsed_ms)}</strong> (parse {ms(t.parse_ms)}, plan {ms(t.plan_ms)}, execute{' '}
                {ms(t.execute_ms)})
              </>
            ) : run.status === 'loading' ? (
              'running'
            ) : (
              '—'
            )}
          </dd>
        </div>
        <div>
          <dt>Rows</dt>
          <dd>{run.status === 'ok' ? run.rows.length : '—'}</dd>
        </div>
        <div>
          <dt>Worker round trip</dt>
          <dd>{ms(run.elapsedMs)}</dd>
        </div>
        {run.envelope?.planCache && (
          <div>
            <dt>Plan cache</dt>
            <dd>{run.envelope.planCache}</dd>
          </div>
        )}
      </dl>
    </article>
  );
}
