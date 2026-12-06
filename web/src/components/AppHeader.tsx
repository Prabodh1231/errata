// The application header shared by the case file, timeline and workflow screens
// (named query `application_summary`).
import type { ReactNode } from 'react';
import { first, type Run } from '../lib/explorer.ts';
import { days, flag, list, money, when } from '../lib/format.ts';
import { hrefOf, type Screen } from '../lib/route.ts';
import type { ApplicationSummary } from '../lib/rows.ts';
import { words } from '../lib/vocab.ts';
import { IdLink, Pending, StatusBadge } from './Bits.tsx';
import { Panel } from './Panel.tsx';

const SCREEN_LINKS: { id: Screen; label: string }[] = [
  { id: 'case', label: 'Case file' },
  { id: 'timeline', label: 'Timeline' },
  { id: 'workflow', label: 'Workflow' },
  { id: 'explore', label: 'Explore in graph' },
];

export function AppHeader({
  appId,
  run,
  screen,
  extraRuns = [],
  compact = false,
  children,
}: {
  appId: string;
  run: Run<ApplicationSummary>;
  screen: Screen;
  extraRuns?: Run<unknown>[];
  /** Leave out documents, decisions and cases (the timeline and workflow screens show them). */
  compact?: boolean;
  children?: ReactNode;
}) {
  const s = first(run);
  const open = s ? s.closed_at == null : false;
  const overdue = s ? flag(s.overdue) : false;

  return (
    <Panel
      className="app-header"
      runs={[run as Run<unknown>, ...extraRuns]}
      title={
        <>
          <span className="ah-id">{appId}</span>
          {s && <span className="ah-name">{s.name}</span>}
        </>
      }
      actions={
        <nav className="ah-links" aria-label={`Views of ${appId}`}>
          {SCREEN_LINKS.map((l) => (
            <a key={l.id} href={hrefOf(l.id, appId)} aria-current={l.id === screen ? 'page' : undefined}>
              {l.label}
            </a>
          ))}
        </nav>
      }
    >
      {run.status === 'loading' && <Pending lines={2} />}
      {s && (
        <div className="ah-body">
          <div className="ah-status">
            <StatusBadge status={s.status} />
            <span className={`ah-clock${open ? (overdue ? ' overdue' : ' open') : ''}`}>
              {open ? (
                <>
                  Open <strong>{days(s.days_open)}</strong>
                  {s.sla_days != null && <> · workflow SLA {days(s.sla_days)}</>}
                  {overdue && <span className="ah-flag">past SLA</span>}
                </>
              ) : (
                <>
                  Closed {when(s.closed_at, false)} after <strong>{days(s.days_open)}</strong>
                  {s.sla_days != null && <> · SLA {days(s.sla_days)}</>}
                </>
              )}
            </span>
          </div>
          <dl className="ah-facts">
            <div>
              <dt>Student</dt>
              <dd>{s.student_id ? <IdLink id={s.student_id} name={s.student_name} /> : '—'}</dd>
            </div>
            <div>
              <dt>Type · amount</dt>
              <dd>
                {words(s.type)}
                {s.amount != null && <> · {money(s.amount)}</>}
              </dd>
            </div>
            <div>
              <dt>Submitted</dt>
              <dd>{when(s.submitted_at)}</dd>
            </div>
            <div>
              <dt>Workflow</dt>
              <dd>{s.workflow_id ? <IdLink id={s.workflow_id} name={s.workflow} /> : '—'}</dd>
            </div>
            {open && (
              <div className="ah-wide">
                <dt>Waiting at</dt>
                <dd>
                  {s.waiting_step_name ? <strong>{s.waiting_step_name}</strong> : <span className="faint">no required step left</span>}
                  {s.holder_id && (
                    <>
                      {' '}
                      with <IdLink id={s.holder_id} name={s.holder_name} />
                      {s.holder_department && <span className="muted"> · {s.holder_department}</span>}
                    </>
                  )}
                </dd>
              </div>
            )}
            {!compact && (
              <>
                <div>
                  <dt>Documents</dt>
                  <dd className="chips">
                    {list(s.documents).length ? list(s.documents).map((d) => <IdLink key={d} id={d} />) : <span className="faint">none recorded</span>}
                  </dd>
                </div>
                <div>
                  <dt>Decisions</dt>
                  <dd>
                    {list(s.decisions).length ? (
                      <ul className="ah-decisions">
                        {list(s.decisions).map((d) => (
                          <li key={d.id}>
                            <span className={`outcome o-${d.outcome}`}>{words(d.outcome)}</span> {when(d.at, false)}
                            {d.by_name && <span className="muted"> by {d.by_name}</span>}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <span className="faint">none recorded</span>
                    )}
                  </dd>
                </div>
                <div>
                  <dt>Cases</dt>
                  <dd className="chips">
                    {list(s.case_ids).length ? list(s.case_ids).map((c) => <IdLink key={c} id={c} />) : <span className="faint">none</span>}
                  </dd>
                </div>
              </>
            )}
          </dl>
          {children}
        </div>
      )}
    </Panel>
  );
}

/** Shown instead of a screen when `application_summary` returns no row. */
export function UnknownApp({ appId }: { appId: string }) {
  return (
    <section className="panel unknown">
      <h2>No application has the id {appId}</h2>
      <p className="muted">
        Application ids look like <code>SCH-1024</code>, <code>REF-2207</code> or <code>HST-4410</code>. Use the Application
        picker above, or search for a person or document in the <a href={hrefOf('explore', 'SCH-1024')}>graph explorer</a>.
      </p>
    </section>
  );
}
