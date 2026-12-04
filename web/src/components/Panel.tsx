// A titled section with a Cypher drawer: the exact statements behind it, their
// params and the engine's own execution time (envelope.timings.elapsed_ms).
import { useId, useState, type ReactNode } from 'react';
import { ms } from '../lib/format.ts';
import { useExplorer, type Run } from '../lib/explorer.ts';

interface PanelProps {
  title: string;
  runs: Run<unknown>[];
  children: ReactNode;
  className?: string;
  /** One line under the title saying what the panel shows. */
  note?: ReactNode;
}

const engineMs = (run: Run<unknown>) => run.envelope?.timings?.elapsed_ms;

export function Panel({ title, runs, children, className = '', note }: PanelProps) {
  const [open, setOpen] = useState(false);
  const drawerId = useId();
  const total = runs.reduce((t, r) => t + (engineMs(r) ?? 0), 0);
  const loading = runs.some((r) => r.status === 'loading');
  const failed = runs.filter((r) => r.status === 'error');

  return (
    <section className={`panel ${className}`} aria-busy={loading}>
      <header className="panel-head">
        <div>
          <h2>{title}</h2>
          {note && <p className="panel-note">{note}</p>}
        </div>
        <button
          type="button"
          className="cypher-toggle"
          aria-expanded={open}
          aria-controls={drawerId}
          onClick={() => setOpen(!open)}
          title="Show the Cypher behind this panel"
        >
          <span>Cypher</span>
          <span className="cypher-ms">{loading ? 'running' : ms(total)}</span>
        </button>
      </header>
      {open && (
        <div className="drawer" id={drawerId}>
          {runs.map((run) => (
            <QueryCard key={run.query.name} run={run} />
          ))}
        </div>
      )}
      {failed.map((run) => (
        <p key={run.query.name} className="error" role="alert">
          {run.query.name} failed: {run.error}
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
          <p>{run.query.description}</p>
        </div>
        <button type="button" className="ghost" onClick={() => openConsole(run.query.cypher.trim(), run.params)}>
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
