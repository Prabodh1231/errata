// Accountability timeline: every recorded action on one application, in order, with the
// time between them drawn to scale (named query `application_timeline`).
import { useMemo } from 'react';
import { AppHeader, UnknownApp } from '../components/AppHeader.tsx';
import { Empty, IdLink, Pending, StateBadge } from '../components/Bits.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, useExplorer, useNamedQuery } from '../lib/explorer.ts';
import { clock, days, flag, list, when } from '../lib/format.ts';
import { hrefOf } from '../lib/route.ts';
import type { ApplicationSummary, StepComparison, TimelineEvent } from '../lib/rows.ts';
import { words } from '../lib/vocab.ts';

/** Pixels per day of gap, and the cap beyond which the gap is drawn broken. */
const PX_PER_DAY = 3.4;
const GAP_MIN = 14;
const GAP_MAX = 300;

const KIND_TONE: Record<string, string> = {
  SUBMIT: 'k-start',
  RESUBMIT: 'k-start',
  APPROVE: 'k-decide',
  REJECT: 'k-decide',
  DISBURSE: 'k-money',
  RETURN: 'k-off',
  NOTE: 'k-off',
  ESCALATE: 'k-off',
  REOPEN: 'k-off',
};

function gapHeight(d: number | null): { h: number; broken: boolean } {
  if (d == null) return { h: GAP_MIN, broken: false };
  const h = GAP_MIN + d * PX_PER_DAY;
  return { h: Math.min(GAP_MAX, h), broken: h > GAP_MAX };
}

export function Timeline({ appId }: { appId: string }) {
  const { asOf } = useExplorer();
  const params = useMemo(() => ({ app_id: appId }), [appId]);
  const summaryRun = useNamedQuery<ApplicationSummary>('application_summary', params);
  const timelineRun = useNamedQuery<TimelineEvent>('application_timeline', params);
  const compareRun = useNamedQuery<StepComparison>('workflow_comparison', params);
  const summary = first(summaryRun);

  const stateOfStep = useMemo(() => new Map(compareRun.rows.map((r) => [r.step_code, r])), [compareRun.rows]);
  const waiting = compareRun.rows.find((r) => r.state === 'WAITING' || r.state === 'OVERDUE');

  if (summaryRun.status === 'ok' && !summary) return <UnknownApp appId={appId} />;

  const events = timelineRun.rows;
  const open = summary ? summary.closed_at == null : false;
  const longest = events.reduce((m, e) => Math.max(m, e.gap_days ?? 0), 0);

  return (
    <div className="screen">
      <AppHeader appId={appId} run={summaryRun} screen="timeline" compact />
      <Panel
        title="Accountability timeline"
        runs={[timelineRun, compareRun]}
        note="Who recorded what, when, at which step, and who held the file next. The space between events is drawn to scale; long waits are labelled. Each event opens in the graph explorer."
      >
        {timelineRun.status === 'loading' && <Pending lines={6} />}
        {timelineRun.status === 'ok' && !events.length && <Empty>No action is recorded on {appId}.</Empty>}
        {events.length > 0 && (
          <>
            <ul className="tl-legend" aria-label="Legend">
              <li>
                <span className="tl-key k-step" /> workflow step
              </li>
              <li>
                <span className="tl-key k-off" /> off-workflow (return, note, escalation, reopen)
              </li>
              <li>
                <span className="tl-key k-decide" /> decision
              </li>
              <li>
                <span className="tl-key k-money" /> disbursement
              </li>
              <li>
                <span className="tl-gapkey" /> time between events, {PX_PER_DAY} px a day
              </li>
            </ul>
            <ol className="tl">
              {events.map((e, i) => {
                const step = e.step_code ? stateOfStep.get(e.step_code) : undefined;
                const late = step?.state === 'DONE_LATE' && step.action_ids?.[0] === e.action_id;
                return (
                  <TimelineItem
                    key={e.action_id}
                    e={e}
                    first={i === 0}
                    late={late}
                    stepSla={step?.sla_days ?? null}
                    isLongest={longest > 0 && e.gap_days === longest}
                  />
                );
              })}
              {open && compareRun.status !== 'loading' && (
                <OpenTail
                  last={events[events.length - 1]}
                  waiting={waiting}
                  asOf={asOf}
                  holder={summary?.holder_name ?? null}
                  holderId={summary?.holder_id ?? null}
                />
              )}
              {!open && summary?.closed_at && (
                <li className="tl-end">
                  <span className="tl-end-dot" aria-hidden="true" />
                  <span>
                    Closed {when(summary.closed_at)} · status recorded as <strong>{words(summary.status)}</strong>
                  </span>
                </li>
              )}
            </ol>
          </>
        )}
      </Panel>
    </div>
  );
}

function TimelineItem({
  e,
  first,
  late,
  stepSla,
  isLongest,
}: {
  e: TimelineEvent;
  first: boolean;
  late: boolean;
  stepSla: number | null;
  isLongest: boolean;
}) {
  const { h, broken } = gapHeight(e.gap_days);
  const off = flag(e.off_workflow);
  const ooo = flag(e.out_of_order);
  const tone = KIND_TONE[e.kind] ?? (off ? 'k-off' : 'k-step');
  const docs = list(e.document_ids);
  return (
    <>
      {!first && (
        <li className={`tl-gap${late ? ' late' : ''}${broken ? ' broken' : ''}`} style={{ height: h }} aria-label={`${days(e.gap_days)} later`}>
          <span className="tl-gap-label">
            {days(e.gap_days)}
            {late && stepSla != null && <span className="tl-gap-note"> · step SLA {days(stepSla)}</span>}
            {isLongest && (e.gap_days ?? 0) >= 7 && !late && <span className="tl-gap-note"> · longest wait</span>}
          </span>
        </li>
      )}
      <li className={`tl-event ${tone}${ooo ? ' ooo' : ''}`}>
        <div className="tl-when">
          <span className="tl-date">{when(e.at, false)}</span>
          <span className="tl-clock">{clock(e.at)}</span>
        </div>
        <span className="tl-dot" aria-hidden="true" />
        <article className="tl-card">
          <header>
            <h3>
              {words(e.kind)}
              {e.step_name && <span className="tl-step"> · {e.step_name}</span>}
              {e.step_seq != null && <span className="faint"> (step {e.step_seq})</span>}
            </h3>
            <span className="tl-badges">
              {ooo && <StateBadge state="OUT_OF_ORDER" title="Recorded before an earlier required step" />}
              {off && <span className="tl-off">off-workflow</span>}
              {late && <StateBadge state="DONE_LATE" />}
              {e.decision_outcome && <span className={`outcome o-${e.decision_outcome}`}>{words(e.decision_outcome)}</span>}
            </span>
          </header>
          <dl className="tl-facts">
            <div>
              <dt>Who</dt>
              <dd>
                {e.actor_id ? <IdLink id={e.actor_id} name={e.actor_name} /> : <span className="faint">no actor recorded</span>}
                <span className="muted">
                  {' '}
                  {words(e.actor_role)}
                  {e.department && ` · ${e.department}`}
                </span>
              </dd>
            </div>
            {(e.from_status || e.to_status) && (
              <div>
                <dt>Status</dt>
                <dd>
                  {e.from_status ? words(e.from_status) : '—'} <span aria-label="to">→</span>{' '}
                  <strong>{e.to_status ? words(e.to_status) : '—'}</strong>
                </dd>
              </div>
            )}
            {e.reason && (
              <div>
                <dt>Reason</dt>
                <dd>{e.reason}</dd>
              </div>
            )}
            {e.note && (
              <div>
                <dt>Note</dt>
                <dd className="tl-note">“{e.note}”</dd>
              </div>
            )}
            {docs.length > 0 && (
              <div>
                <dt>Documents</dt>
                <dd className="chips">
                  {docs.map((d) => (
                    <IdLink key={d} id={d} />
                  ))}
                </dd>
              </div>
            )}
            {e.decision_id && (
              <div>
                <dt>Decision</dt>
                <dd>
                  <IdLink id={e.decision_id} />
                </dd>
              </div>
            )}
            {e.handed_to_id && (
              <div>
                <dt>File to</dt>
                <dd>
                  <IdLink id={e.handed_to_id} name={e.handed_to_name} />
                </dd>
              </div>
            )}
          </dl>
          <a className="tl-open" href={hrefOf('explore', e.action_id)}>
            <code>{e.action_id}</code> in the explorer →
          </a>
        </article>
      </li>
    </>
  );
}

function OpenTail({
  last,
  waiting,
  asOf,
  holder,
  holderId,
}: {
  last: TimelineEvent | undefined;
  waiting: StepComparison | undefined;
  asOf: string | null;
  holder: string | null;
  holderId: string | null;
}) {
  const wait = waiting?.days ?? null;
  const { h, broken } = gapHeight(wait);
  const overdue = waiting?.state === 'OVERDUE';
  return (
    <>
      <li
        className={`tl-gap tail${overdue ? ' overdue' : ''}${broken ? ' broken' : ''}`}
        style={{ height: h }}
        aria-label={`${days(wait)} with no recorded action`}
      >
        <span className="tl-gap-label">
          {wait != null ? (
            <>
              <strong>{days(wait)}</strong> with no recorded action
              {waiting?.sla_days != null && <span className="tl-gap-note"> · step SLA {days(waiting.sla_days)}</span>}
            </>
          ) : (
            'no recorded action since'
          )}
        </span>
      </li>
      <li className={`tl-now${overdue ? ' overdue' : ''}`}>
        <div className="tl-when">
          <span className="tl-date">{asOf ? when(asOf, false) : 'Snapshot'}</span>
          <span className="tl-clock">snapshot</span>
        </div>
        <span className="tl-dot" aria-hidden="true" />
        <div className="tl-now-text">
          {waiting ? (
            <>
              <StateBadge state={waiting.state} /> Waiting at <strong>{waiting.step_name}</strong>
              {holderId && (
                <>
                  {' '}
                  with <IdLink id={holderId} name={holder} />
                </>
              )}
              {last && <span className="muted"> since {when(last.at, false)}</span>}
            </>
          ) : (
            <>Still open at the snapshot; no required step is waiting.</>
          )}
        </div>
      </li>
    </>
  );
}
