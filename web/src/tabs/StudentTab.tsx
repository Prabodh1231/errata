// Workflow 4: one student's full lineage, every version and who touched it.
import { useMemo } from 'react';
import { Graph, type GraphEdge, type GraphNode, type Tone } from '../components/Graph.tsx';
import { Lookup, type Preset } from '../components/Lookup.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, useExplorer, useNamedQuery } from '../lib/explorer.ts';
import { FAULT_WORDS, gpa, money, ORIGIN_WORDS, plural, seconds, statusWord, when } from '../lib/format.ts';

interface Profile {
  student_id: string;
  name: string;
  program: string;
  admission_batch: string;
  category: string;
}
interface RecordRow {
  course: string;
  version: number;
  record_id: string;
  marks: number;
  status: string;
  reason: string;
  batch_id: string;
  at: string;
  supersedes: string | null;
  correction_reason: string | null;
  grade: string;
  grade_id: string;
  entered_by: string | null;
  evaluated_by: string | null;
  verified_by: string | null;
  review_seconds: number | null;
  posted_by: string | null;
}
interface Chain {
  course: string;
  corrections: number;
  chain: { record_id: string; version: number; marks: number }[];
  reasons: string[];
}
interface Standing {
  standing_id: string;
  version: number;
  sgpa: number;
  cgpa: number;
  merit_rank: number;
  computed_at: string;
  supersedes: string | null;
  current: boolean;
  certificates: string[];
}
interface Ent {
  key: string;
  type: string;
  title: string;
  version: number;
  status: string;
  previous_status: string | null;
  decided_at: string;
  current: boolean;
}
interface Dispute {
  dispute_id: string;
  course: string;
  origin: string;
  filed_by: string;
  filed_at: string;
  fee_paid: number;
  fault_party: string;
  evidence: string;
  challenged: string;
  marks_before: number;
  resolved_by: string;
  marks_after: number;
  attributed_to: string[];
  rules: string[];
  harms: string | null;
  refund: number | null;
  compensation: number | null;
  payout: number | null;
}
interface CertRow {
  cert_id: string;
  issued_at: string;
  purpose: string;
}

const STUDENT_PRESETS: Preset[] = [
  { value: 'STU-0142', label: 'STU-0142', hint: 'CS204: 58 → 64 → 76', story: true },
  { value: 'STU-0088', label: 'STU-0088', hint: 'Own mistake: ₹0', story: true },
  { value: 'STU-0119', label: 'STU-0119', hint: 'Clerical fix: ₹1,000 refund', story: true },
  { value: 'STU-0037', label: 'STU-0037', hint: 'Scholarship lost in B3' },
  { value: 'STU-0046', label: 'STU-0046', hint: 'Corrected, same grade' },
  { value: 'STU-0003', label: 'STU-0003', hint: 'Re-check upheld marks' },
];

const POSITIVE = new Set(['AWARDED', 'OFFERED', 'CLEARED']);
const entLane = (e: Ent) =>
  e.type === 'SCHOLARSHIP' ? 'Merit scholarship' : e.type === 'ADMISSION_OFFER' ? 'Honours (AI) offer' : `${e.key} clearance`;
/** "Nikhil Verma [VERIFIED]" -> "Nikhil Verma (verified)" */
const attribution = (s: string) => s.replace(/ \[([A-Z_]+)\]$/, (_, b: string) => ` (${b.toLowerCase().replace(/_/g, ' ')})`);
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const times = (n: number) => (n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`);

function momentName(batchId: string | undefined): string {
  if (!batchId) return 'Recomputed';
  if (batchId.startsWith('REEVAL')) return 'Re-evaluation';
  if (batchId.startsWith('AUDIT')) return 'Controller’s audit';
  if (/-R\d+$/.test(batchId)) return 'Correction batch';
  return 'Correction';
}

export function StudentTab({ studentId, onLoad }: { studentId: string; onLoad(id: string): void }) {
  const params = useMemo(() => ({ student_id: studentId }), [studentId]);
  const profileRun = useNamedQuery<Profile>('student_profile', params);
  const recordsRun = useNamedQuery<RecordRow>('student_records', params);
  const chainsRun = useNamedQuery<Chain>('student_chains', params);
  const standingsRun = useNamedQuery<Standing>('student_standings', params);
  const entsRun = useNamedQuery<Ent>('student_entitlements', params);
  const disputesRun = useNamedQuery<Dispute>('student_disputes', params);
  const certsRun = useNamedQuery<CertRow>('student_certificates', params);

  const profile = first(profileRun);
  const missing = profileRun.status === 'ok' && !profile;
  const graphRuns = [recordsRun, standingsRun, entsRun, disputesRun];
  const graphReady = graphRuns.every((r) => r.status === 'ok');

  return (
    <div className="tab-body">
      <Lookup
        label="Student"
        value={studentId}
        placeholder="STU-0142"
        presets={STUDENT_PRESETS}
        active={studentId}
        onLoad={onLoad}
      />
      {missing ? (
        <p className="empty" role="status">
          No student has the id {studentId}. Student ids run from STU-0001 to STU-0200.
        </p>
      ) : (
        <>
          <Panel title="Student" runs={[profileRun, chainsRun, disputesRun, entsRun, standingsRun]} className="story">
            {profile && (
              <StudentSummary
                profile={profile}
                chains={chainsRun.rows}
                disputes={disputesRun.rows}
                ents={entsRun.rows}
                standings={standingsRun.rows}
              />
            )}
          </Panel>

          <Panel
            title="Version history"
            runs={graphRuns}
            note="Every version of what was corrected, left to right in time, with the staff behind each score. Arrows point from a version to the one it supersedes. Hover or tap a node to trace it."
          >
            {graphReady && (
              <HistoryGraph
                records={recordsRun.rows}
                standings={standingsRun.rows}
                ents={entsRun.rows}
                disputes={disputesRun.rows}
              />
            )}
          </Panel>

          <div className="grid-2">
            <Panel title="Correction chains" runs={[chainsRun]}>
              {chainsRun.status === 'ok' && <Chains chains={chainsRun.rows} />}
            </Panel>
            <Panel title="Disputes and redress" runs={[disputesRun]}>
              {disputesRun.status === 'ok' && <Disputes disputes={disputesRun.rows} />}
            </Panel>
          </div>

          <Panel title="Score records" runs={[recordsRun]} note="Append-only: a correction adds a version, it never edits one.">
            {recordsRun.status === 'ok' && <Records rows={recordsRun.rows} />}
          </Panel>

          <div className="grid-3">
            <Panel title="Semester standing" runs={[standingsRun]}>
              {standingsRun.status === 'ok' && <Standings rows={standingsRun.rows} />}
            </Panel>
            <Panel title="Entitlements" runs={[entsRun]}>
              {entsRun.status === 'ok' && <Entitlements rows={entsRun.rows} />}
            </Panel>
            <Panel title="Certificates" runs={[certsRun, standingsRun]}>
              {certsRun.status === 'ok' && standingsRun.status === 'ok' && (
                <Certificates rows={certsRun.rows} standings={standingsRun.rows} />
              )}
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}

function StudentSummary({
  profile,
  chains,
  disputes,
  ents,
  standings,
}: {
  profile: Profile;
  chains: Chain[];
  disputes: Dispute[];
  ents: Ent[];
  standings: Standing[];
}) {
  const facts: string[] = [];
  for (const c of chains) {
    const marks = [...c.chain].reverse().map((n) => n.marks).join(' → ');
    facts.push(`${c.course} was corrected ${times(c.corrections)}: ${marks}.`);
  }
  if (!chains.length) facts.push('No score was ever corrected: every record is version 1.');
  if (disputes.length) {
    const paid = disputes.reduce((t, d) => t + (d.payout ?? 0), 0);
    const refunds = disputes.reduce((t, d) => t + (d.refund ?? 0), 0);
    const comp = disputes.reduce((t, d) => t + (d.compensation ?? 0), 0);
    const faults = [...new Set(disputes.map((d) => FAULT_WORDS[d.fault_party]?.toLowerCase() ?? d.fault_party))];
    const fees = disputes.reduce((t, d) => t + d.fee_paid, 0);
    const why = paid
      ? comp
        ? `: ${money(refunds)} in fee refunds and ${money(comp)} in compensation`
        : ': the fee refunded, no compensation because no harm beyond the marks was proven'
      : disputes.every((d) => d.fault_party === 'STUDENT')
        ? `: the error was the student’s own, so the ${money(fees)} fee was kept`
        : disputes.every((d) => d.fault_party === 'NONE')
          ? `: re-evaluation confirmed the marks, so the ${money(fees)} fee was kept`
          : fees
            ? ''
            : ': no fee was charged and no harm was proven';
    facts.push(`${plural(disputes.length, 'dispute')} (${faults.join(', ')}), ${money(paid)} paid${why}.`);
  }
  const flips = ents.filter((e) => e.previous_status !== null);
  if (flips.length) {
    facts.push(
      flips.map((e) => `${e.title} went from ${statusWord(e.previous_status)} to ${statusWord(e.status)}`).join('; ') + '.',
    );
  }
  const current = standings.find((s) => s.current);
  const stale = standings.filter((s) => !s.current).flatMap((s) => s.certificates);
  if (stale.length) {
    facts.push(
      `${stale.join(', ')} ${stale.length === 1 ? 'certifies' : 'certify'} a superseded standing` +
        (current?.certificates.length ? `; ${current.certificates.join(', ')} is current.` : '.'),
    );
  }
  return (
    <>
      <p className="headline">{profile.name}</p>
      <dl className="facts inline">
        <div>
          <dt>Student id</dt>
          <dd>{profile.student_id}</dd>
        </div>
        <div>
          <dt>Programme</dt>
          <dd>{profile.program}</dd>
        </div>
        <div>
          <dt>Admitted</dt>
          <dd>{profile.admission_batch}</dd>
        </div>
        <div>
          <dt>Category</dt>
          <dd>{profile.category}</dd>
        </div>
        {current && (
          <div>
            <dt>Current SGPA, CGPA</dt>
            <dd>
              {gpa(current.sgpa)}, {gpa(current.cgpa)}
            </dd>
          </div>
        )}
      </dl>
      <ul className="summary">
        {facts.map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>
    </>
  );
}

function HistoryGraph({
  records,
  standings,
  ents,
  disputes,
}: {
  records: RecordRow[];
  standings: Standing[];
  ents: Ent[];
  disputes: Dispute[];
}) {
  const graph = useMemo(() => {
    const touched = new Set([
      ...records.filter((r) => r.version > 1).map((r) => r.course),
      ...disputes.map((d) => d.course),
    ]);
    const courses = [...touched].sort();
    const stamps = new Set<string>();
    for (const r of records) if (r.version > 1 && touched.has(r.course)) stamps.add(r.at);
    for (const s of standings) if (s.version > 1) stamps.add(s.computed_at);
    for (const e of ents) if (e.version > 1) stamps.add(e.decided_at);
    const moments = [...stamps].sort();
    const colOf = (version: number, at: string) => (version === 1 ? 0 : 1 + moments.indexOf(at));

    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];
    const rowLabels: { row: number; label: string }[] = [];
    const recordCol = new Map<string, number>();
    const faultRecords = new Set(disputes.filter((d) => d.fault_party === 'INSTITUTE').map((d) => d.challenged));
    let row = 0;

    for (const course of courses) {
      const versions = records.filter((r) => r.course === course).sort((a, b) => a.version - b.version);
      rowLabels.push({ row, label: `${course} staff` }, { row: row + 1, label: `${course} score` }, { row: row + 2, label: `${course} grade` });
      const placedGrades = new Set<string>();
      let prevGrade: string | null = null;
      for (const r of versions) {
        const col = colOf(r.version, r.at);
        recordCol.set(r.record_id, col);
        const staffId = `staff:${r.record_id}`;
        nodes.push({
          id: staffId,
          col,
          row,
          label: r.batch_id,
          lines: [
            `entered: ${r.entered_by ?? '—'}`,
            `evaluated: ${r.evaluated_by ?? '—'}`,
            `verified: ${r.verified_by ?? '—'}, ${seconds(r.review_seconds)}`,
          ],
          tone: faultRecords.has(r.record_id) ? 'fault' : 'staff',
          tooltip: `${r.batch_id}: entered by ${r.entered_by}, evaluated by ${r.evaluated_by}, verified by ${r.verified_by} in ${seconds(r.review_seconds)}, posted by ${r.posted_by}`,
        });
        nodes.push({
          id: r.record_id,
          col,
          row: row + 1,
          label: `${r.marks} marks`,
          lines: [`v${r.version}, ${r.status === 'ACTIVE' ? 'current' : 'superseded'}`],
          tone: r.status === 'ACTIVE' ? 'ok' : 'stale',
          tooltip: `${r.record_id}: ${r.marks} marks. ${r.reason}`,
        });
        edges.push({ from: staffId, to: r.record_id });
        if (r.supersedes) edges.push({ from: r.record_id, to: r.supersedes, label: 'SUPERSEDES' });
        if (!placedGrades.has(r.grade_id)) {
          placedGrades.add(r.grade_id);
          const latest = versions[versions.length - 1].grade_id === r.grade_id;
          nodes.push({
            id: r.grade_id,
            col,
            row: row + 2,
            label: `Grade ${r.grade}`,
            lines: [r.grade_id.replace(/^CG-STU-\d+-/, '')],
            tone: latest ? 'ok' : 'stale',
            tooltip: r.grade_id,
          });
          if (prevGrade) edges.push({ from: r.grade_id, to: prevGrade, label: 'SUPERSEDES' });
          prevGrade = r.grade_id;
        }
        edges.push({ from: r.record_id, to: r.grade_id, label: 'COMPUTES' });
      }
      row += 3;
    }

    if (disputes.length) {
      rowLabels.push({ row, label: 'Disputes' });
      for (const d of disputes) {
        const a = recordCol.get(d.challenged) ?? 0;
        const b = recordCol.get(d.resolved_by) ?? a;
        const tone: Tone = d.fault_party === 'INSTITUTE' ? 'fault' : 'muted';
        nodes.push({
          id: d.dispute_id,
          col: a === b ? a : (a + b) / 2,
          row,
          label: d.dispute_id,
          lines: [`${FAULT_WORDS[d.fault_party] ?? d.fault_party}, ${money(d.payout ?? 0)}`],
          tone,
          tooltip: `${d.dispute_id}: ${d.evidence}`,
        });
        edges.push({ from: d.dispute_id, to: d.challenged, label: 'CHALLENGES' });
        if (d.resolved_by !== d.challenged) edges.push({ from: d.dispute_id, to: d.resolved_by, label: 'RESOLVED_BY' });
      }
      row += 1;
    }

    rowLabels.push({ row, label: 'Semester standing' });
    const standingRow = row;
    const certRow = row + 1;
    let certRows = 0;
    for (const s of standings) {
      const col = colOf(s.version, s.computed_at);
      nodes.push({
        id: s.standing_id,
        col,
        row: standingRow,
        label: `SGPA ${gpa(s.sgpa)}`,
        lines: [`CGPA ${gpa(s.cgpa)}, rank ${s.merit_rank}`],
        tone: s.current ? 'ok' : 'stale',
        tooltip: `${s.standing_id}, computed ${when(s.computed_at)}`,
      });
      if (s.supersedes) edges.push({ from: s.standing_id, to: s.supersedes, label: 'SUPERSEDES' });
      s.certificates.forEach((c, k) => {
        certRows = Math.max(certRows, k + 1);
        nodes.push({
          id: c,
          col,
          row: certRow + k,
          label: c,
          lines: [s.current ? 'certifies the current standing' : 'certifies a superseded one'],
          tone: s.current ? 'ok' : 'stale',
        });
        edges.push({ from: s.standing_id, to: c, label: 'CERTIFIED_BY' });
      });
    }
    if (certRows) rowLabels.push({ row: certRow, label: 'Certificates' });
    row = certRow + certRows;

    const keys = [...new Set(ents.map((e) => e.key))];
    for (const key of keys) {
      const versions = ents.filter((e) => e.key === key).sort((a, b) => a.version - b.version);
      rowLabels.push({ row, label: entLane(versions[0]) });
      let prev: string | null = null;
      for (const e of versions) {
        const id = `${e.key}:v${e.version}`;
        nodes.push({
          id,
          col: colOf(e.version, e.decided_at),
          row,
          label: capital(statusWord(e.status)),
          lines: [`v${e.version}, ${when(e.decided_at, false)}`],
          tone: !e.current ? 'stale' : POSITIVE.has(e.status) ? 'ok' : 'muted',
          tooltip: `${e.title}: ${statusWord(e.status)} (v${e.version}, decided ${when(e.decided_at)})`,
        });
        if (prev) edges.push({ from: id, to: prev, label: 'SUPERSEDES' });
        prev = id;
      }
      row += 1;
    }

    const columns = [
      { col: 0, label: 'As published' },
      ...moments.map((t, k) => ({
        col: k + 1,
        label: `${momentName(records.find((r) => r.at === t && r.version > 1)?.batch_id)}, ${when(t, false)}`,
      })),
    ];
    const single = [...new Set(records.map((r) => r.course))].filter((c) => !touched.has(c));
    return { nodes, edges, rowLabels, columns, single, corrected: courses.length > 0 };
  }, [records, standings, ents, disputes]);

  return (
    <>
      <Graph
        label="Version history"
        nodes={graph.nodes}
        edges={graph.edges}
        rowLabels={graph.rowLabels}
        columns={graph.columns}
        gutter={150}
        nodeWidth={172}
        colGap={72}
        rowGap={14}
      />
      <p className="caption">
        {graph.corrected
          ? `${graph.single.join(', ')} ${graph.single.length === 1 ? 'has' : 'have'} a single version each; see the score records below.`
          : 'Nothing about this student was ever corrected, so every node is version 1.'}
      </p>
    </>
  );
}

function Chains({ chains }: { chains: Chain[] }) {
  if (!chains.length) return <p className="empty">No correction chains: every score is the one first entered.</p>;
  return (
    <div className="chains">
      {chains.map((c) => {
        const steps = [...c.chain].reverse();
        const reasons = [...c.reasons].reverse();
        return (
          <div key={c.course} className="chain">
            <p className="chain-marks">
              <span className="chain-course">{c.course}</span>
              {steps.map((s, i) => (
                <span key={s.record_id}>
                  {i > 0 && <span className="arrow"> → </span>}
                  <span className={i === steps.length - 1 ? 'now' : 'was'}>{s.marks}</span>
                </span>
              ))}
            </p>
            <ol className="chain-steps">
              <li>
                <strong>v1, {steps[0].marks} marks</strong>: original entry
              </li>
              {steps.slice(1).map((s, i) => (
                <li key={s.record_id}>
                  <strong>
                    v{s.version}, {s.marks} marks
                  </strong>
                  : {reasons[i]}
                </li>
              ))}
            </ol>
          </div>
        );
      })}
    </div>
  );
}

function Disputes({ disputes }: { disputes: Dispute[] }) {
  if (!disputes.length) return <p className="empty">No disputes were filed by or for this student.</p>;
  return (
    <div className="disputes">
      {disputes.map((d) => (
        <article key={d.dispute_id} className={`dispute fault-${d.fault_party.toLowerCase()}`}>
          <header>
            <h3>{d.dispute_id}</h3>
            <span className={`badge fault-${d.fault_party.toLowerCase()}`}>{FAULT_WORDS[d.fault_party] ?? d.fault_party}</span>
          </header>
          <p className="evidence">{d.evidence}</p>
          <dl className="facts">
            <div>
              <dt>{d.course} marks</dt>
              <dd>
                {d.marks_before} → {d.marks_after}
              </dd>
            </div>
            <div>
              <dt>Filed</dt>
              <dd>
                {when(d.filed_at, false)}, {(ORIGIN_WORDS[d.origin] ?? d.origin).toLowerCase()}
              </dd>
            </div>
            <div>
              <dt>Attributed to</dt>
              <dd>{d.attributed_to.length ? d.attributed_to.map(attribution).join(', ') : 'nobody'}</dd>
            </div>
            <div>
              <dt>Rules applied</dt>
              <dd>{d.rules.join(', ') || '—'}</dd>
            </div>
            <div>
              <dt>Harms proven</dt>
              <dd>{d.harms && d.harms !== 'NONE' ? d.harms.split(',').join(', ') : 'none'}</dd>
            </div>
          </dl>
          <p className="payout">
            <span>
              Fee {money(d.fee_paid)} paid, {money(d.refund ?? 0)} refunded, {money(d.compensation ?? 0)} compensation
            </span>
            <strong>{money(d.payout ?? 0)}</strong>
          </p>
        </article>
      ))}
    </div>
  );
}

function Records({ rows }: { rows: RecordRow[] }) {
  const posters = [...new Set(rows.map((r) => r.posted_by))];
  const onePoster = posters.length === 1 ? posters[0] : null;
  return (
    <>
      <div className="table-scroll">
        <table className="data records">
          <thead>
            <tr>
              <th>Course</th>
              <th className="num">Ver.</th>
              <th className="num">Marks</th>
              <th>Grade</th>
              <th>Batch</th>
              <th>Entered</th>
              <th>Evaluated</th>
              <th>Verified</th>
              <th className="num">Review</th>
              {!onePoster && <th>Posted</th>}
              <th>Why this version</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.record_id} className={r.status === 'ACTIVE' ? undefined : 'superseded'}>
                <td>{r.course}</td>
                <td className="num">v{r.version}</td>
                <td className="num">{r.marks}</td>
                <td>{r.grade}</td>
                <td className="nowrap">{r.batch_id}</td>
                <td className="nowrap">{r.entered_by}</td>
                <td className="nowrap">{r.evaluated_by}</td>
                <td className="nowrap">{r.verified_by}</td>
                <td className={`num${(r.review_seconds ?? 99) < 5 ? ' alarm' : ''}`}>{seconds(r.review_seconds)}</td>
                {!onePoster && <td className="nowrap">{r.posted_by}</td>}
                <td className="reason">{r.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {onePoster && <p className="caption">Every version was posted by {onePoster}. Reviews under 5 s are marked.</p>}
    </>
  );
}

function Standings({ rows }: { rows: Standing[] }) {
  return (
    <ol className="versions">
      {rows.map((s) => (
        <li key={s.standing_id} className={s.current ? 'current' : 'old'}>
          <p>
            <strong>v{s.version}</strong> SGPA {gpa(s.sgpa)}, CGPA {gpa(s.cgpa)}, rank {s.merit_rank}
            {s.current && <span className="tag ok">current</span>}
          </p>
          <p className="small muted">
            {when(s.computed_at)}
            {s.certificates.length ? `; backs ${s.certificates.join(', ')}` : ''}
          </p>
        </li>
      ))}
    </ol>
  );
}

function Entitlements({ rows }: { rows: Ent[] }) {
  const keys = [...new Set(rows.map((r) => r.key))];
  if (!keys.length) return <p className="empty">No entitlements reached from these grades.</p>;
  return (
    <ul className="entitlements">
      {keys.map((key) => {
        const versions = rows.filter((r) => r.key === key);
        const now = versions.find((v) => v.current) ?? versions[versions.length - 1];
        return (
          <li key={key}>
            <p className="ent-title">{now.title}</p>
            <p>
              {versions.map((v, i) => (
                <span key={v.version}>
                  {i > 0 && ' → '}
                  <span className={`status ${v.current ? (POSITIVE.has(v.status) ? 'ok' : 'neg') : 'was'}`}>
                    {statusWord(v.status)}
                  </span>
                  <span className="small muted"> ({when(v.decided_at, false)})</span>
                </span>
              ))}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

function Certificates({ rows, standings }: { rows: CertRow[]; standings: Standing[] }) {
  const { go } = useExplorer();
  if (!rows.length) return <p className="empty">No certificates issued.</p>;
  const current = new Set(standings.filter((s) => s.current).flatMap((s) => s.certificates));
  return (
    <ul className="certs">
      {rows.map((c) => (
        <li key={c.cert_id}>
          <div>
            <p>
              <strong>{c.cert_id}</strong>
              <span className={`tag ${current.has(c.cert_id) ? 'ok' : 'stale'}`}>
                {current.has(c.cert_id) ? 'current standing' : 'superseded standing'}
              </span>
            </p>
            <p className="small muted">
              {when(c.issued_at, false)}, for {c.purpose.toLowerCase()}
            </p>
          </div>
          <button type="button" className="ghost" onClick={() => go('cert', c.cert_id)}>
            Verify
          </button>
        </li>
      ))}
    </ul>
  );
}
