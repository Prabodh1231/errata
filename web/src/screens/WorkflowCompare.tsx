// Workflow comparison: the steps the workflow expects, beside the actions that were recorded
// (named queries `workflow_comparison` and `application_timeline`). Crossing lines mean
// out of order; a step with no line has no record.
import { useMemo, useState } from 'react';
import { AppHeader, UnknownApp } from '../components/AppHeader.tsx';
import { Empty, IdLink, IdList, Pending, StateBadge } from '../components/Bits.tsx';
import { Graph, type GraphEdge, type GraphNode, type Tone } from '../components/Graph.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, useNamedQuery } from '../lib/explorer.ts';
import { dayMonth, days, flag, list, plural, when } from '../lib/format.ts';
import type { ApplicationSummary, StepComparison, StepState, TimelineEvent } from '../lib/rows.ts';
import { STATE_ORDER, STATE_WORDS, words } from '../lib/vocab.ts';

const STATE_TONE: Record<StepState, Tone> = {
  DONE: 'ok',
  DONE_LATE: 'stale',
  OUT_OF_ORDER: 'order',
  SKIPPED: 'missing',
  WAITING: 'wait',
  OVERDUE: 'fault',
  NOT_REACHED: 'muted',
  NOT_REQUIRED: 'ghost',
};

interface Line {
  tone: 'alert' | 'order' | 'late' | 'wait' | 'idle' | 'ok';
  text: string;
}

const names = (rows: StepComparison[]) => rows.map((r) => r.step_name).join(', ');

/** The one-line verdict, from the states the query returned. */
function summarise(rows: StepComparison[], offWorkflow: TimelineEvent[], open: boolean): Line[] {
  const by = (s: StepState) => rows.filter((r) => r.state === s);
  const out: Line[] = [];
  const skipped = by('SKIPPED');
  if (skipped.length) out.push({ tone: 'alert', text: `${plural(skipped.length, 'required step')} skipped: ${names(skipped)}` });
  for (const r of by('OVERDUE')) {
    out.push({ tone: 'alert', text: `Waiting ${days(r.days)} at ${r.step_name}, SLA ${days(r.sla_days)}` });
  }
  const ooo = by('OUT_OF_ORDER');
  if (ooo.length) out.push({ tone: 'order', text: `${plural(ooo.length, 'step')} recorded out of order: ${names(ooo)}` });
  const late = by('DONE_LATE');
  if (late.length) out.push({ tone: 'late', text: `${plural(late.length, 'step')} recorded after the step SLA: ${names(late)}` });
  for (const r of by('WAITING')) {
    out.push({ tone: 'wait', text: `At ${r.step_name} for ${days(r.days)}, within the SLA of ${days(r.sla_days)}` });
  }
  const notReached = by('NOT_REACHED');
  if (notReached.length && !open) {
    out.push({ tone: 'idle', text: `${plural(notReached.length, 'required step')} not reached before the file closed` });
  }
  if (offWorkflow.length) {
    const kinds = [...new Set(offWorkflow.map((e) => words(e.kind).toLowerCase()))].join(', ');
    out.push({ tone: 'idle', text: `${plural(offWorkflow.length, 'off-workflow action')} (${kinds})` });
  }
  if (!out.some((l) => l.tone !== 'idle')) {
    out.unshift({ tone: 'ok', text: open ? 'Every step so far is recorded, in order and on time' : 'Every required step is recorded, in order and within its SLA' });
  }
  return out;
}

export function WorkflowCompare({ appId }: { appId: string }) {
  const params = useMemo(() => ({ app_id: appId }), [appId]);
  const summaryRun = useNamedQuery<ApplicationSummary>('application_summary', params);
  const compareRun = useNamedQuery<StepComparison>('workflow_comparison', params);
  const timelineRun = useNamedQuery<TimelineEvent>('application_timeline', params);
  const summary = first(summaryRun);
  const [focus, setFocus] = useState<string | null>(null);

  const steps = compareRun.rows;
  const events = timelineRun.rows;
  const offWorkflow = events.filter((e) => flag(e.off_workflow));
  const open = summary ? summary.closed_at == null : false;

  const { nodes, edges } = useMemo(() => {
    const ns: GraphNode[] = [];
    const es: GraphEdge[] = [];
    steps.forEach((r, i) => {
      const state = STATE_WORDS[r.state]?.label ?? words(r.state);
      const timing =
        r.days != null ? `${days(r.days)}${r.sla_days != null ? ` / SLA ${days(r.sla_days, false)}` : ''}` : r.sla_days != null ? `SLA ${days(r.sla_days)}` : '';
      ns.push({
        id: `step:${r.step_id}`,
        col: 0,
        row: i,
        label: `${r.seq}. ${r.step_name}`,
        lines: [`${state}${timing ? ` · ${timing}` : ''}`, `${words(r.role)}${r.department ? ` · ${r.department}` : ''}`],
        tone: STATE_TONE[r.state] ?? 'neutral',
        tooltip: `${r.step_name} (${r.step_code}): ${STATE_WORDS[r.state]?.hint ?? r.state}${r.note ? `. ${r.note}` : ''}`,
      });
    });
    const stepOfAction = new Map<string, string>();
    for (const r of steps) for (const a of list(r.action_ids)) stepOfAction.set(a, r.step_id);
    events.forEach((e, i) => {
      const off = flag(e.off_workflow);
      ns.push({
        id: `act:${e.action_id}`,
        col: 1,
        row: i,
        label: `${words(e.kind)} · ${dayMonth(e.at)}`,
        lines: [
          `${e.actor_name ?? e.actor_id ?? 'no actor'}${e.actor_role ? ` · ${words(e.actor_role)}` : ''}`,
          off ? 'off-workflow' : e.step_name ? `at ${e.step_name}` : '',
        ],
        tone: flag(e.out_of_order) ? 'order' : off ? 'muted' : 'staff',
        tooltip: `${e.action_id}: ${words(e.kind)} on ${when(e.at)} by ${e.actor_name ?? 'unknown'}${e.reason ? `. Reason: ${e.reason}` : ''}`,
      });
      const step = stepOfAction.get(e.action_id);
      if (step) es.push({ from: `step:${step}`, to: `act:${e.action_id}` });
    });
    // Where an open file waits: a placeholder for the action that has not been recorded yet.
    const waiting = steps.find((r) => r.state === 'WAITING' || r.state === 'OVERDUE');
    if (waiting) {
      ns.push({
        id: 'act:@waiting',
        col: 1,
        row: events.length,
        label: 'Nothing recorded yet',
        lines: [`${waiting.state === 'OVERDUE' ? 'Overdue' : 'Waiting'} · ${days(waiting.days)} so far`, waiting.note ?? `at ${waiting.step_name}`],
        tone: waiting.state === 'OVERDUE' ? 'missing' : 'ghost',
        tooltip: `${waiting.step_name} has no recorded action; the file has waited ${days(waiting.days)} (SLA ${days(waiting.sla_days)}).`,
      });
      es.push({ from: `step:${waiting.step_id}`, to: 'act:@waiting', dashed: true });
    }
    return { nodes: ns, edges: es };
  }, [steps, events]);

  if (summaryRun.status === 'ok' && !summary) return <UnknownApp appId={appId} />;

  const lines = steps.length ? summarise(steps, offWorkflow, open) : [];
  const present = STATE_ORDER.filter((s) => steps.some((r) => r.state === s));

  return (
    <div className="screen">
      <AppHeader appId={appId} run={summaryRun} screen="workflow" compact />
      <Panel
        title="Expected steps beside the recorded actions"
        runs={[compareRun, timelineRun]}
        note={
          <>
            Left: the steps of {summary?.workflow ?? 'the workflow'} in order. Right: what was recorded on {appId}, in time
            order. A line joins each step to the action recorded at it; crossing lines mean out of order, a step with no line
            has no record.
          </>
        }
      >
        {(compareRun.status === 'loading' || timelineRun.status === 'loading') && <Pending lines={6} />}
        {compareRun.status === 'ok' && !steps.length && <Empty>{appId} follows no workflow with steps in the graph.</Empty>}
        {compareRun.status === 'ok' && steps.length > 0 && timelineRun.status !== 'loading' && (
          <>
            <ul className="verdict" aria-label="Summary">
              {lines.map((l) => (
                <li key={l.text} className={`v-${l.tone}`}>
                  {l.text}
                </li>
              ))}
            </ul>
            <div className="compare-drawing">
              <Graph
                nodes={nodes}
                edges={edges}
                label={`Workflow steps of ${appId} beside its recorded actions`}
                columns={[
                  { col: 0, label: `Expected · ${summary?.workflow_id ?? ''} ${summary?.workflow ?? ''}` },
                  { col: 1, label: `Recorded on ${appId}` },
                ]}
                nodeWidth={300}
                colGap={150}
                rowGap={12}
                edgeLabels="never"
                focus={focus}
                onHover={setFocus}
              />
            </div>
            <ul className="state-legend" aria-label="Step states">
              {present.map((s) => (
                <li key={s}>
                  <StateBadge state={s} /> <span className="muted small">{STATE_WORDS[s].hint}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </Panel>

      {compareRun.status === 'ok' && steps.length > 0 && (
        <Panel title="Step by step" runs={[compareRun]} note="The same comparison as a table, with the note the query attaches to each step.">
          <div className="table-scroll">
            <table className="data steps-table">
              <thead>
                <tr>
                  <th scope="col">Step</th>
                  <th scope="col">Owner</th>
                  <th scope="col" className="num">
                    SLA
                  </th>
                  <th scope="col">State</th>
                  <th scope="col">Recorded</th>
                  <th scope="col" className="num">
                    Days
                  </th>
                  <th scope="col">Note</th>
                </tr>
              </thead>
              <tbody>
                {steps.map((r) => (
                  <tr
                    key={r.step_id}
                    className={`st-row-${r.state}${focus === `step:${r.step_id}` ? ' current' : ''}`}
                    onMouseEnter={() => setFocus(`step:${r.step_id}`)}
                    onMouseLeave={() => setFocus(null)}
                  >
                    <td>
                      <span className="seq">{r.seq}</span> <strong>{r.step_name}</strong>
                      <div className="faint small">
                        <code>{r.step_id}</code>
                        {r.required === false && ' · optional'}
                      </div>
                    </td>
                    <td>
                      {words(r.role)}
                      <div className="muted small">{r.department ?? r.dept_id ?? '—'}</div>
                    </td>
                    <td className="num">{r.sla_days != null ? days(r.sla_days) : '—'}</td>
                    <td>
                      <StateBadge state={r.state} />
                    </td>
                    <td>
                      {list(r.actor_ids).length ? (
                        <IdList ids={list(r.actor_ids)} names={new Map(list(r.actor_ids).map((id, i) => [id, list(r.actor_names)[i]]))} />
                      ) : (
                        <span className="faint">no record</span>
                      )}
                      {r.first_at && <div className="muted small">{when(r.first_at)}</div>}
                    </td>
                    <td className={`num${r.state === 'OVERDUE' || r.state === 'DONE_LATE' ? ' alarm' : ''}`}>{days(r.days, false)}</td>
                    <td className="note-cell">{r.note ?? ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {offWorkflow.length > 0 && (
            <div className="off-list">
              <h3>Off-workflow actions</h3>
              <ul>
                {offWorkflow.map((e) => (
                  <li key={e.action_id}>
                    <IdLink id={e.action_id} /> {words(e.kind)} · {when(e.at)} by {e.actor_name ?? '—'}
                    {e.reason && <span className="muted"> · {e.reason}</span>}
                    {e.note && <span className="muted"> · “{e.note}”</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <p className="caveat">
            A deviation from the expected workflow is a lead for review, not proof of wrongdoing: a return for a missing
            document is normal, and a missing record can mean the work happened and was not recorded.
          </p>
        </Panel>
      )}
    </div>
  );
}
