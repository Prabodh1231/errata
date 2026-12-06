// Dashboard: the whole organisation at the snapshot. KPIs, where work piles up, and the
// patterns the findings rules see across all applications. Every row links onward.
import { useState } from 'react';
import { Empty, Glyph, IdLink, IdList, Pending, SeverityBadge } from '../components/Bits.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, useExplorer, useNamedQuery } from '../lib/explorer.ts';
import { days, flag, list, num, plural, when } from '../lib/format.ts';
import { hrefForId, hrefOf } from '../lib/route.ts';
import type {
  BottleneckEmployee,
  BottleneckStep,
  DepartmentLoad,
  FindingPattern,
  Kpis,
  SharedDocument,
  UncoveredAbsence,
} from '../lib/rows.ts';
import { words } from '../lib/vocab.ts';

export function Dashboard() {
  const { asOf } = useExplorer();
  const kpiRun = useNamedQuery<Kpis>('dashboard_kpis');
  const patternRun = useNamedQuery<FindingPattern>('finding_patterns');
  const deptRun = useNamedQuery<DepartmentLoad>('department_load');
  const empRun = useNamedQuery<BottleneckEmployee>('bottleneck_employees');
  const stepRun = useNamedQuery<BottleneckStep>('bottleneck_steps');
  const docRun = useNamedQuery<SharedDocument>('shared_documents');
  const absRun = useNamedQuery<UncoveredAbsence>('uncovered_absences');
  const k = first(kpiRun);

  return (
    <div className="screen dashboard">
      <div className="screen-intro">
        <h1>Kaveri Valley University at a glance</h1>
        <p className="muted">
          Snapshot {asOf ? `${when(asOf)} UTC` : ''}. Waiting times are measured at this moment, so every number here is
          reproducible. Patterns are leads for review, not proof of misconduct.
        </p>
      </div>

      <Panel title="Key figures" runs={[kpiRun]} className="kpi-panel">
        {kpiRun.status === 'loading' && <Pending lines={2} />}
        {k && <KpiTiles k={k} />}
      </Panel>

      <div className="grid-dash">
        <Panel
          title="Patterns across applications"
          runs={[patternRun]}
          note="Each row is one rule from the findings query, run over every application. The person named appears in the most findings of that kind."
        >
          {patternRun.status === 'loading' && <Pending lines={6} />}
          {patternRun.status === 'ok' && !patternRun.rows.length && <Empty>No rule flagged any application.</Empty>}
          {patternRun.status === 'ok' && patternRun.rows.length > 0 && <Patterns rows={patternRun.rows} />}
        </Panel>

        <div className="dash-side">
          <Panel
            title="Department load"
            runs={[deptRun]}
            note="Open files by the department of the person holding them; late steps by the department that owns the step."
          >
            {deptRun.status === 'loading' && <Pending lines={6} />}
            {deptRun.status === 'ok' && <DepartmentChart rows={deptRun.rows} />}
          </Panel>
          <Panel
            title="Documents shared between students"
            runs={[docRun]}
            note="Documents are stored once per file, so one file uploaded by several students is one node with several uploaders."
          >
            {docRun.status === 'loading' && <Pending lines={3} />}
            {docRun.status === 'ok' && !docRun.rows.length && <Empty>No document was uploaded by more than one student.</Empty>}
            {docRun.status === 'ok' && docRun.rows.length > 0 && <SharedDocs rows={docRun.rows} />}
          </Panel>
          <Panel
            title="Absences with no cover recorded"
            runs={[absRun]}
            note="POL-GEN-02 asks for cover on any absence over 3 days. Held: open files that sat with the person during the absence."
          >
            {absRun.status === 'loading' && <Pending lines={3} />}
            {absRun.status === 'ok' && !absRun.rows.length && <Empty>Every absence has cover recorded.</Empty>}
            {absRun.status === 'ok' && absRun.rows.length > 0 && <Absences rows={absRun.rows} />}
          </Panel>
        </div>
      </div>

      <Panel
        title="Who is holding open files"
        runs={[empRun]}
        note="Employees holding at least one open application (the person the latest action handed it to). Overdue: past the SLA of the step it waits at."
      >
        {empRun.status === 'loading' && <Pending lines={6} />}
        {empRun.status === 'ok' && <Employees rows={empRun.rows} />}
      </Panel>

      <Panel
        title="Slowest workflow steps"
        runs={[stepRun]}
        note="Per workflow step: how long completed steps took, how many ran past the step SLA, and how many files wait there now."
      >
        {stepRun.status === 'loading' && <Pending lines={6} />}
        {stepRun.status === 'ok' && <Steps rows={stepRun.rows} />}
      </Panel>
    </div>
  );
}

function KpiTiles({ k }: { k: Kpis }) {
  const tiles: { label: string; value: string; sub?: string; tone?: string; href?: string }[] = [
    { label: 'Applications', value: num(k.applications), sub: `${num(k.completed_applications)} completed · ${num(k.rejected_applications)} rejected` },
    { label: 'Open', value: num(k.open_applications), sub: 'not closed at the snapshot' },
    {
      label: 'Open past workflow SLA',
      value: num(k.overdue_applications),
      sub: k.open_applications ? `${Math.round((k.overdue_applications / k.open_applications) * 100)}% of open files` : undefined,
      tone: k.overdue_applications ? 'alert' : undefined,
    },
    { label: 'Median days to close', value: k.median_days_to_close == null ? '—' : days(k.median_days_to_close, false), sub: 'closed applications' },
    { label: 'Open cases', value: num(k.open_cases), sub: `of ${plural(k.cases, 'complaint or investigation', 'complaints and investigations')}`, tone: k.open_cases ? 'warn' : undefined },
    { label: 'Recorded actions', value: num(k.actions), sub: `${num(k.documents)} documents` },
    { label: 'People', value: num(k.employees), sub: `employees in ${plural(k.departments, 'department')}` },
  ];
  return (
    <ul className="kpis">
      {tiles.map((t) => (
        <li key={t.label} className={`kpi${t.tone ? ` tone-${t.tone}` : ''}`}>
          <span className="kpi-label">{t.label}</span>
          <span className="kpi-value">{t.value}</span>
          {t.sub && <span className="kpi-sub">{t.sub}</span>}
        </li>
      ))}
    </ul>
  );
}

function Patterns({ rows }: { rows: FindingPattern[] }) {
  return (
    <ol className="patterns">
      {rows.map((p) => (
        <li key={p.code} className={`pattern sev-${p.severity}`}>
          <div className="pattern-head">
            <SeverityBadge severity={p.severity} />
            <span className="pattern-title">{p.title}</span>
            <span className="pattern-count">{plural(p.findings, 'finding')}</span>
          </div>
          <p className="pattern-line">
            {p.top_employee_id && p.top_employee_findings ? (
              <>
                {p.findings === 1
                  ? 'Involves'
                  : p.top_employee_findings === p.findings
                    ? `All ${num(p.findings)} involve`
                    : `${num(p.top_employee_findings)} of ${num(p.findings)} involve`}{' '}
                <IdLink id={p.top_employee_id} name={p.top_employee_name} />
              </>
            ) : (
              <span className="muted">No single employee stands out.</span>
            )}
            {p.policy_id && (
              <>
                <span className="sep" aria-hidden="true">
                  ·
                </span>
                rule <IdLink id={p.policy_id} />
              </>
            )}
          </p>
          <div className="pattern-apps">
            <IdList ids={list(p.app_ids)} max={8} />
          </div>
          <p className="finding-code">
            <code>{p.code}</code>
          </p>
        </li>
      ))}
    </ol>
  );
}

function DepartmentChart({ rows }: { rows: DepartmentLoad[] }) {
  const [hover, setHover] = useState<string | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.open_items));
  if (!rows.length) return <Empty>No departments.</Empty>;
  return (
    <>
      <ul className="legend chart-legend" aria-hidden="true">
        <li>
          <span className="key k-overdue" /> overdue open files
        </li>
        <li>
          <span className="key k-open" /> open, within SLA
        </li>
      </ul>
      <table className="data dept-table">
        <caption className="sr-only">Open and overdue files by department</caption>
        <thead>
          <tr>
            <th scope="col">Department</th>
            <th scope="col">Open files</th>
            <th scope="col" className="num">
              Late steps
            </th>
            <th scope="col" className="num">
              Avg step
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const overdue = Math.min(r.overdue_items, r.open_items);
            const within = r.open_items - overdue;
            return (
              <tr
                key={r.dept_id}
                className={hover === r.dept_id ? 'current' : undefined}
                onMouseEnter={() => setHover(r.dept_id)}
                onMouseLeave={() => setHover(null)}
              >
                <td>
                  <a href={hrefOf('explore', r.dept_id)} className="row-link">
                    {r.department}
                  </a>
                  <div className="faint small">
                    {r.dept_id} · {plural(r.employees, 'employee')}
                  </div>
                </td>
                <td className="bar-td">
                  <div
                    className="hbar"
                    role="img"
                    aria-label={`${r.open_items} open, ${r.overdue_items} overdue`}
                    title={`${r.department}: ${r.open_items} open files, ${r.overdue_items} past their step SLA`}
                  >
                    <span className="hbar-seg overdue" style={{ width: `${(overdue / max) * 100}%` }} />
                    <span className="hbar-seg open" style={{ width: `${(within / max) * 100}%` }} />
                  </div>
                  <span className="hbar-value">
                    <strong>{num(r.open_items)}</strong>
                    {r.overdue_items > 0 && <span className="alarm-text"> · {num(r.overdue_items)} overdue</span>}
                  </span>
                </td>
                <td className="num">
                  {num(r.late_steps)}
                  <div className="faint small">of {num(r.completed_steps)}</div>
                </td>
                <td className="num">{r.avg_step_days == null ? '—' : days(r.avg_step_days)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}

function Employees({ rows }: { rows: BottleneckEmployee[] }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return <Empty>No employee holds an open file.</Empty>;
  const shown = all ? rows : rows.slice(0, 8);
  const max = Math.max(1, ...rows.map((r) => r.holding));
  return (
    <>
      <div className="table-scroll">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Employee</th>
              <th scope="col">Department</th>
              <th scope="col">Holding</th>
              <th scope="col" className="num">
                Oldest wait
              </th>
              <th scope="col">Absent, no cover</th>
              <th scope="col">Files</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={r.emp_id} className={i === 0 && r.overdue > 0 ? 'lead-row' : undefined}>
                <td>
                  <a className="row-link" href={hrefOf('explore', r.emp_id)}>
                    {r.name}
                  </a>
                  <div className="faint small">
                    {r.emp_id} · {words(r.role)}
                  </div>
                </td>
                <td>{r.department}</td>
                <td className="bar-td">
                  <div className="hbar small" role="img" aria-label={`${r.holding} held, ${r.overdue} overdue`}>
                    <span className="hbar-seg overdue" style={{ width: `${(Math.min(r.overdue, r.holding) / max) * 100}%` }} />
                    <span className="hbar-seg open" style={{ width: `${((r.holding - Math.min(r.overdue, r.holding)) / max) * 100}%` }} />
                  </div>
                  <span className="hbar-value">
                    <strong>{num(r.holding)}</strong>
                    {r.overdue > 0 && <span className="alarm-text"> · {num(r.overdue)} overdue</span>}
                  </span>
                </td>
                <td className="num">{days(r.oldest_days)}</td>
                <td>{flag(r.absent_uncovered) ? <span className="flag-yes">yes</span> : <span className="faint">no</span>}</td>
                <td>
                  <IdList ids={list(r.app_ids)} max={4} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 8 && (
        <button type="button" className="ghost show-more" onClick={() => setAll(!all)} aria-expanded={all}>
          {all ? 'Show the top 8' : `Show all ${rows.length}`}
        </button>
      )}
    </>
  );
}

function Steps({ rows }: { rows: BottleneckStep[] }) {
  const [all, setAll] = useState(false);
  if (!rows.length) return <Empty>No workflow steps.</Empty>;
  const shown = all ? rows : rows.slice(0, 8);
  return (
    <>
      <div className="table-scroll">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Step</th>
              <th scope="col">Owner</th>
              <th scope="col" className="num">
                SLA
              </th>
              <th scope="col" className="num">
                Done
              </th>
              <th scope="col" className="num">
                Avg
              </th>
              <th scope="col" className="num">
                Max
              </th>
              <th scope="col" className="num">
                Late
              </th>
              <th scope="col" className="num">
                Waiting now
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r, i) => (
              <tr key={r.step_id} className={i === 0 && r.late + r.waiting_overdue > 0 ? 'lead-row' : undefined}>
                <td>
                  <a className="row-link" href={hrefOf('explore', r.step_id)}>
                    {r.step_name}
                  </a>
                  <div className="faint small">
                    {r.workflow} · <code>{r.step_id}</code>
                  </div>
                </td>
                <td>{r.department ?? '—'}</td>
                <td className="num">{days(r.sla_days)}</td>
                <td className="num">{num(r.completed)}</td>
                <td className={`num${r.avg_days != null && r.avg_days > r.sla_days ? ' alarm' : ''}`}>{days(r.avg_days, false)}</td>
                <td className="num">{days(r.max_days, false)}</td>
                <td className="num">{num(r.late)}</td>
                <td className="num">
                  {num(r.waiting_now)}
                  {r.waiting_overdue > 0 && <div className="alarm-text small">{num(r.waiting_overdue)} overdue</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 8 && (
        <button type="button" className="ghost show-more" onClick={() => setAll(!all)} aria-expanded={all}>
          {all ? 'Show the top 8' : `Show all ${rows.length}`}
        </button>
      )}
    </>
  );
}

function SharedDocs({ rows }: { rows: SharedDocument[] }) {
  return (
    <ul className="shared-docs">
      {rows.map((d) => (
        <li key={d.doc_id}>
          <div className="sd-head">
            <a href={hrefForId(d.doc_id)} className="row-link">
              <Glyph label="Document" /> {d.doc_id}
            </a>
            <span>{words(d.kind)}</span>
            {d.ref_no && <code className="muted">{d.ref_no}</code>}
          </div>
          <p>
            Issued to <strong>{d.holder_name ?? '—'}</strong>; uploaded by {plural(d.students, 'student')} for{' '}
            {plural(list(d.app_ids).length, 'application')}.
          </p>
          <dl className="mini-facts">
            <div>
              <dt>Students</dt>
              <dd>
                <IdList ids={d.student_ids} names={new Map(list(d.student_ids).map((id, i) => [id, list(d.student_names)[i]]))} />
              </dd>
            </div>
            <div>
              <dt>Applications</dt>
              <dd>
                <IdList ids={d.app_ids} />
              </dd>
            </div>
            <div>
              <dt>Verified by</dt>
              <dd>
                <IdList ids={d.verified_by_ids} names={new Map(list(d.verified_by_ids).map((id, i) => [id, list(d.verified_by_names)[i]]))} />
              </dd>
            </div>
          </dl>
          <a className="ghost small-btn" href={hrefOf('explore', d.doc_id)}>
            Trace its impact in the explorer
          </a>
        </li>
      ))}
    </ul>
  );
}

function Absences({ rows }: { rows: UncoveredAbsence[] }) {
  return (
    <div className="table-scroll">
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Employee</th>
            <th scope="col">Absence</th>
            <th scope="col" className="num">
              Days
            </th>
            <th scope="col">Files held</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.absence_id} className={r.held ? undefined : 'quiet'}>
              <td>
                <a className="row-link" href={hrefOf('explore', r.emp_id)}>
                  {r.name}
                </a>
                <div className="faint small">
                  {r.emp_id} · {r.department ?? '—'}
                </div>
              </td>
              <td>
                {words(r.kind)}
                <div className="muted small">
                  {when(r.starts_at, false)} – {when(r.ends_at, false)}
                </div>
              </td>
              <td className="num">{days(r.days, false)}</td>
              <td>
                {r.held ? (
                  <>
                    <strong className="alarm-text">{num(r.held)}</strong> <IdList ids={list(r.held_app_ids)} max={3} />
                  </>
                ) : (
                  <span className="faint">none</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
