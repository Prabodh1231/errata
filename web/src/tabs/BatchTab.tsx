// Workflow 1: one faulty entry batch, everything it touched, and what it cost the escrow.
import { useMemo, useState } from 'react';
import { Graph, type GraphEdge, type GraphNode } from '../components/Graph.tsx';
import { Lookup, type Preset } from '../components/Lookup.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, useExplorer, useNamedQuery } from '../lib/explorer.ts';
import { FAULT_WORDS, gpa, money, num, ORIGIN_WORDS, plural, seconds, short, staffRef, statusWord, when } from '../lib/format.ts';

interface RootCause {
  batch_id: string;
  course_code: string;
  kind: string;
  uploaded_at: string;
  source_doc: string;
  source_doc_hash: string;
  moderation_applied: boolean;
  records: number;
  entered_by: string[];
  verified_by: string[];
  evaluated_by: string[];
  posted_by: string[];
  total_review_seconds: number;
  corrected_by_batches: string[];
}
interface BlastSummary {
  batch_id: string;
  course_code: string;
  records: number;
  scores_corrected: number;
  grade_changes: number;
  scholarship_students: number;
  admission_students: number;
  prereq_blocked_students: number;
  prereq_clearances_flipped: number;
  stale_certificates: number;
  escrow_total: number;
}
interface Flip {
  type: string;
  title: string;
  before: string;
  after: string;
}
interface Payout {
  dispute_id: string;
  origin: string;
  refund: number;
  compensation: number;
  total: number;
}
interface BlastRow {
  student_id: string;
  name: string;
  record_id: string;
  marks_before: number;
  marks_after: number | null;
  grade_before: string;
  grade_after: string;
  sgpa_before: number | null;
  sgpa_after: number | null;
  standing_flips: Flip[];
  prereq_flips: Flip[];
  stale_certificates: string[];
  payouts: Payout[];
  escrow_total: number;
}
interface StaffPair {
  clerk: string;
  clerk_id: string;
  verifier: string;
  verifier_id: string;
  batches: number;
  records: number;
  avg_batch_review_s: number;
  fastest_batch_s: number;
  batches_under_threshold: number;
  institute_fault_disputes: number;
  cycle_institute_disputes: number;
  share_pct: number;
}
interface EscrowSummary {
  pool_id: string;
  fiscal_year: string;
  allocated: number;
  drawn: number;
  refunds: number;
  compensation: number;
  payouts: number;
  remaining: number;
  utilisation_pct: number;
}
interface EscrowBreakdown {
  fault_party: string;
  origin: string;
  disputes: number;
  refunds: number;
  compensation: number;
  total: number;
  zero_payouts: number;
}
interface RootCauseMoney {
  batch_id: string;
  clerk: string;
  verifier: string;
  disputes: number;
  total: number;
}

const BATCH_PRESETS: Preset[] = [
  { value: 'BATCH-CS204-B3', label: 'BATCH-CS204-B3', hint: 'Raw marks approved in 11 s', story: true },
  { value: 'BATCH-CS204-B7', label: 'BATCH-CS204-B7', hint: 'Same pair, moderated sheet' },
  { value: 'BATCH-CS203-B1', label: 'BATCH-CS203-B1', hint: 'One slip, another pair' },
  { value: 'BATCH-CS201-B2', label: 'BATCH-CS201-B2', hint: 'Nothing corrected' },
];

const THRESHOLD_S = 15;

const flipLabel = (f: Flip) =>
  f.type === 'SCHOLARSHIP'
    ? 'Scholarship'
    : f.type === 'ADMISSION_OFFER'
      ? 'Honours offer'
      : (/CS\d{3}/.exec(f.title)?.[0] ?? f.title);

export function BatchTab({ batchId, onLoad }: { batchId: string; onLoad(id: string): void }) {
  const params = useMemo(() => ({ batch_id: batchId }), [batchId]);
  const rootRun = useNamedQuery<RootCause>('batch_root_cause', params);
  const summaryRun = useNamedQuery<BlastSummary>('batch_blast_summary', params);
  const blastRun = useNamedQuery<BlastRow>('batch_blast_radius', params);
  const pairsRun = useNamedQuery<StaffPair>('staff_pairs', { threshold_s: THRESHOLD_S });
  const escrowRun = useNamedQuery<EscrowSummary>('escrow_summary');
  const byRootRun = useNamedQuery<RootCauseMoney>('escrow_by_root_cause');
  const breakdownRun = useNamedQuery<EscrowBreakdown>('escrow_breakdown');
  const [focus, setFocus] = useState<string | null>(null);

  const root = first(rootRun);
  const summary = first(summaryRun);
  const missing = rootRun.status === 'ok' && !root;
  const clerkIds = new Set(root?.entered_by.map((s) => staffRef(s).id) ?? []);
  const verifierIds = new Set(root?.verified_by.map((s) => staffRef(s).id) ?? []);

  return (
    <div className="tab-body">
      <Lookup
        label="Entry batch"
        value={batchId}
        placeholder="BATCH-CS204-B3"
        presets={BATCH_PRESETS}
        active={batchId}
        onLoad={onLoad}
      />

      {missing ? (
        <p className="empty" role="status">
          No entry batch has the id {batchId}. Batch ids look like BATCH-CS204-B3; try one of the examples above.
        </p>
      ) : (
        <>
          <div className="grid-story">
            <Panel title="Who put it there" runs={[rootRun]} className="story">
              {root && <RootCauseStory root={root} />}
            </Panel>
            <Panel title="What it set off" runs={[summaryRun]}>
              {summary && <Ledger s={summary} />}
            </Panel>
          </div>

          <Panel
            title="Blast radius"
            runs={[blastRun, rootRun]}
            note="One lane per corrected record, followed downstream to grades, standings, entitlements, certificates and the dispute payout. Hover or tap a node to trace its path."
          >
            {blastRun.status === 'ok' && root && (
              <BlastGraph root={root} rows={blastRun.rows} focus={focus} />
            )}
          </Panel>

          <Panel title="Students in this batch" runs={[blastRun]}>
            {blastRun.status === 'ok' && <BlastTable rows={blastRun.rows} onFocus={setFocus} />}
          </Panel>
        </>
      )}

      <Panel
        title="Clerk and verifier pairs"
        runs={[pairsRun]}
        note={`Original batches only. A batch counts as rushed when its total review took under ${THRESHOLD_S} s.`}
      >
        {pairsRun.status === 'ok' && <StaffPairs rows={pairsRun.rows} clerkIds={clerkIds} verifierIds={verifierIds} />}
      </Panel>

      <Panel title="Redress escrow" runs={[escrowRun, byRootRun, breakdownRun]}>
        {escrowRun.status === 'ok' && byRootRun.status === 'ok' && breakdownRun.status === 'ok' && first(escrowRun) && (
          <Escrow
            pool={first(escrowRun)!}
            byRoot={byRootRun.rows}
            breakdown={breakdownRun.rows}
            batchId={batchId}
            onLoad={onLoad}
          />
        )}
      </Panel>
    </div>
  );
}

function RootCauseStory({ root }: { root: RootCause }) {
  const clerks = root.entered_by.map(staffRef);
  const verifiers = root.verified_by.map(staffRef);
  const perRecord = root.records ? root.total_review_seconds / root.records : 0;
  const names = (xs: { name: string; id: string | null }[]) =>
    xs.map((x, i) => (
      <span key={i}>
        {i > 0 && ', '}
        <strong>{x.name}</strong> ({x.id})
      </span>
    ));
  return (
    <>
      <p className="headline">
        {num(root.records)} {root.moderation_applied ? 'moderated' : 'raw, un-moderated'} {root.course_code} marks,
        verified in {seconds(root.total_review_seconds)}
      </p>
      <p className="story-text">
        {names(clerks)} uploaded them from “{root.source_doc}” on {when(root.uploaded_at)}. {names(verifiers)} approved
        all {num(root.records)} in {seconds(root.total_review_seconds)}, {perRecord.toFixed(1)} s a record.{' '}
        {root.moderation_applied
          ? 'The Board of Examiners’ moderation had been applied to the sheet.'
          : 'The Board of Examiners’ moderation was never applied to the sheet.'}
      </p>
      <dl className="facts">
        <div>
          <dt>Evaluated by</dt>
          <dd>{root.evaluated_by.map((s) => staffRef(s).name).join(', ') || '—'}</dd>
        </div>
        <div>
          <dt>Posted by</dt>
          <dd>{root.posted_by.map((s) => staffRef(s).name).join(', ') || '—'}</dd>
        </div>
        <div>
          <dt>Batch kind</dt>
          <dd>{root.kind.toLowerCase()}</dd>
        </div>
        <div>
          <dt>Corrected by</dt>
          <dd>{root.corrected_by_batches.join(', ') || 'no later batch'}</dd>
        </div>
        <div>
          <dt>Source document hash</dt>
          <dd title={root.source_doc_hash}>
            <code>{short(root.source_doc_hash, 16)}</code>
          </dd>
        </div>
      </dl>
    </>
  );
}

function Ledger({ s }: { s: BlastSummary }) {
  const n = (x: number, one: string, many: string) => (x === 1 ? one : many);
  const lines: [string, string, boolean][] = [
    [num(s.scores_corrected), `of ${num(s.records)} ${n(s.records, 'score', 'scores')} corrected`, false],
    [num(s.grade_changes), n(s.grade_changes, 'letter grade changed', 'letter grades changed'), false],
    [num(s.scholarship_students), n(s.scholarship_students, 'student lost a merit scholarship', 'students lost a merit scholarship'), true],
    [num(s.admission_students), n(s.admission_students, 'student lost an Honours (AI) offer', 'students lost an Honours (AI) offer'), true],
    [
      num(s.prereq_blocked_students),
      `${n(s.prereq_blocked_students, 'student', 'students')} wrongly blocked from CS351 → CS451 (${plural(s.prereq_clearances_flipped, 'clearance')})`,
      true,
    ],
    [num(s.stale_certificates), n(s.stale_certificates, 'provisional certificate now stale', 'provisional certificates now stale'), false],
    [money(s.escrow_total), 'drawn from the redress escrow', true],
  ];
  return (
    <table className="ledger">
      <tbody>
        {lines.map(([n, what, harm]) => (
          <tr key={what} className={n === '0' || n === '₹0' ? 'zero' : harm ? 'harm' : undefined}>
            <th scope="row">{n}</th>
            <td>{what}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function BlastGraph({ root, rows, focus }: { root: RootCause; rows: BlastRow[]; focus: string | null }) {
  const { nodes, edges, rowLabels } = useMemo(() => {
    const corrected = rows.filter((r) => r.marks_after !== null);
    const untouched = rows.length - corrected.length;
    const lanes = corrected.length + (untouched ? 1 : 0);
    const mid = Math.max(0, (lanes - 1) / 2);
    const clerk = root.entered_by.map((s) => staffRef(s).name).join(', ');
    const verifier = root.verified_by.map((s) => staffRef(s).name).join(', ');
    const nodes: GraphNode[] = [
      {
        id: 'batch',
        col: 0,
        row: mid,
        label: root.batch_id,
        lines: [`entered: ${clerk}`, `verified: ${verifier}`, `review: ${seconds(root.total_review_seconds)} in all`],
        tone: corrected.length ? 'fault' : 'neutral',
        tooltip: `${root.batch_id}, ${root.records} records, entered by ${clerk}, verified by ${verifier} in ${seconds(root.total_review_seconds)}`,
      },
    ];
    const edges: GraphEdge[] = [];
    let escrowTotal = 0;
    corrected.forEach((r, row) => {
      const sid = r.student_id;
      const rec = `r:${sid}`;
      nodes.push({
        id: rec,
        col: 1,
        row,
        label: `${sid}  ${r.marks_before} → ${r.marks_after}`,
        tone: 'stale',
        tooltip: `${r.name} (${sid}): ${r.record_id}, ${r.marks_before} → ${r.marks_after} marks`,
      });
      edges.push({ from: 'batch', to: rec, label: 'IN_BATCH' });
      let grade: string | null = null;
      if (r.grade_after !== r.grade_before) {
        grade = `g:${sid}`;
        nodes.push({ id: grade, col: 2, row, label: `${r.grade_before} → ${r.grade_after}`, tone: 'stale', tooltip: `CS grade superseded: ${r.grade_before} → ${r.grade_after}` });
        edges.push({ from: rec, to: grade });
      }
      let standing: string | null = null;
      if (grade && r.sgpa_before !== null && r.sgpa_after !== null) {
        standing = `s:${sid}`;
        nodes.push({ id: standing, col: 3, row, label: `${gpa(r.sgpa_before)} → ${gpa(r.sgpa_after)}`, tone: 'stale', tooltip: `Semester standing superseded: SGPA ${gpa(r.sgpa_before)} → ${gpa(r.sgpa_after)}` });
        edges.push({ from: grade, to: standing });
      }
      const flips = [...r.standing_flips, ...r.prereq_flips];
      if (flips.length) {
        const id = `e:${sid}`;
        nodes.push({
          id,
          col: 4,
          row,
          label: [...new Set(flips.map(flipLabel))].join(' + '),
          tone: 'fault',
          tooltip: flips.map((f) => `${f.title}: ${statusWord(f.before)} → ${statusWord(f.after)}`).join('; '),
        });
        if (standing && r.standing_flips.length) edges.push({ from: standing, to: id });
        if (grade && r.prereq_flips.length) edges.push({ from: grade, to: id });
      }
      if (standing && r.stale_certificates.length) {
        const id = `c:${sid}`;
        nodes.push({
          id,
          col: 5,
          row,
          label: r.stale_certificates.length === 1 ? r.stale_certificates[0] : `${r.stale_certificates.length} certificates`,
          tone: 'stale',
          tooltip: `Certifies the superseded standing: ${r.stale_certificates.join(', ')}`,
        });
        edges.push({ from: standing, to: id });
      }
      if (r.payouts.length) {
        const id = `p:${sid}`;
        const total = r.escrow_total;
        escrowTotal += total;
        nodes.push({
          id,
          col: 6,
          row,
          label: money(total),
          tone: total > 0 ? 'fault' : 'muted',
          tooltip: r.payouts
            .map((p) => `${p.dispute_id} (${ORIGIN_WORDS[p.origin] ?? p.origin}): refund ${money(p.refund)} + compensation ${money(p.compensation)}`)
            .join('; '),
        });
        edges.push({ from: rec, to: id });
        if (total > 0) edges.push({ from: id, to: 'escrow' });
      }
    });
    if (untouched) {
      nodes.push({
        id: 'untouched',
        col: 1,
        row: corrected.length,
        label: `${untouched} records, not corrected`,
        tone: 'muted',
      });
      edges.push({ from: 'batch', to: 'untouched' });
    }
    if (escrowTotal > 0) {
      nodes.push({
        id: 'escrow',
        col: 7,
        row: mid,
        label: 'Escrow pool',
        lines: [`${money(escrowTotal)} paid`, 'for this batch'],
        tone: 'fault',
      });
    }
    return { nodes, edges, rowLabels: [] };
  }, [root, rows]);

  return (
    <Graph
      label={`Blast radius of ${root.batch_id}`}
      nodes={nodes}
      edges={edges}
      rowLabels={rowLabels}
      nodeWidth={124}
      colWidths={{ 0: 168, 1: 150, 2: 84, 3: 108, 4: 124, 5: 128, 6: 88, 7: 116 }}
      colGap={22}
      rowGap={5}
      focus={focus}
      edgeLabels="never"
      columns={[
        { col: 0, label: 'Entry batch' },
        { col: 1, label: 'Score record, marks' },
        { col: 2, label: 'Grade' },
        { col: 3, label: 'SGPA' },
        { col: 4, label: 'Entitlement denied' },
        { col: 5, label: 'Certificate now stale' },
        { col: 6, label: 'Payout' },
        { col: 7, label: 'Escrow' },
      ]}
    />
  );
}

function BlastTable({ rows, onFocus }: { rows: BlastRow[]; onFocus(id: string | null): void }) {
  const { go } = useExplorer();
  return (
    <div className="table-scroll">
      <table className="data">
        <thead>
          <tr>
            <th>Student</th>
            <th className="num">Marks</th>
            <th>Grade</th>
            <th className="num">SGPA</th>
            <th>Denied, then restored</th>
            <th>Stale certificates</th>
            <th className="num">Payout</th>
          </tr>
        </thead>
        <tbody onMouseLeave={() => onFocus(null)}>
          {rows.map((r) => {
            const flips = [...r.standing_flips, ...r.prereq_flips];
            const corrected = r.marks_after !== null;
            return (
              <tr
                key={r.record_id}
                className={corrected ? undefined : 'quiet'}
                onMouseEnter={() => onFocus(corrected ? `r:${r.student_id}` : 'untouched')}
              >
                <td className="nowrap">
                  <button type="button" className="link" onClick={() => go('student', r.student_id)}>
                    {r.student_id}
                  </button>{' '}
                  <span className="muted">{r.name}</span>
                </td>
                <td className="num">
                  {corrected ? (
                    <>
                      {r.marks_before} → <strong>{r.marks_after}</strong>
                    </>
                  ) : (
                    r.marks_before
                  )}
                </td>
                <td className="nowrap">{r.grade_before === r.grade_after ? r.grade_after : `${r.grade_before} → ${r.grade_after}`}</td>
                <td className="num">
                  {r.sgpa_before !== null && r.sgpa_after !== null ? `${gpa(r.sgpa_before)} → ${gpa(r.sgpa_after)}` : '—'}
                </td>
                <td>
                  {flips.length
                    ? flips.map((f, i) => (
                        <span key={i} className="chip harm" title={`${statusWord(f.before)} → ${statusWord(f.after)}`}>
                          {f.title}
                        </span>
                      ))
                    : '—'}
                </td>
                <td>
                  {r.stale_certificates.length
                    ? r.stale_certificates.map((c) => (
                        <button key={c} type="button" className="link" onClick={() => go('cert', c)}>
                          {c}
                        </button>
                      ))
                    : '—'}
                </td>
                <td className="num">{r.payouts.length ? money(r.escrow_total) : '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function StaffPairs({ rows, clerkIds, verifierIds }: { rows: StaffPair[]; clerkIds: Set<string | null>; verifierIds: Set<string | null> }) {
  if (!rows.length) return <p className="empty">No original batches.</p>;
  const top = rows[0];
  const others = rows.slice(1).map((r) => r.avg_batch_review_s);
  const maxReview = Math.max(...rows.map((r) => r.avg_batch_review_s));
  const maxShare = Math.max(...rows.map((r) => r.share_pct), 1);
  return (
    <>
      <p className="lede">
        <strong>
          {top.clerk} and {top.verifier}
        </strong>{' '}
        account for {top.institute_fault_disputes} of the cycle’s {top.cycle_institute_disputes} institute-fault disputes (
        {top.share_pct}%). Their batches got {seconds(top.avg_batch_review_s)} of review on average
        {others.length > 0 && (
          <>
            ; every other pair took {seconds(Math.min(...others))} to {seconds(Math.max(...others))}
          </>
        )}
        .
      </p>
      <div className="table-scroll">
        <table className="data pairs">
          <thead>
            <tr>
              <th>Clerk entered, verifier approved</th>
              <th className="num">Batches</th>
              <th>Average review per batch</th>
              <th className="num">Fastest</th>
              <th className="num">Under {THRESHOLD_S} s</th>
              <th>Institute-fault disputes</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const current = clerkIds.has(r.clerk_id) && verifierIds.has(r.verifier_id);
              return (
                <tr key={`${r.clerk_id}-${r.verifier_id}`} className={current ? 'current' : undefined}>
                  <td>
                    {r.clerk} → {r.verifier}
                    {current && <span className="tag">this batch</span>}
                  </td>
                  <td className="num">{r.batches}</td>
                  <td>
                    <span className="bar-cell">
                      <span className="bar-track">
                        <span className="bar review" style={{ width: `${(100 * r.avg_batch_review_s) / maxReview}%` }} />
                      </span>
                      <span className="bar-value">{seconds(r.avg_batch_review_s)}</span>
                    </span>
                  </td>
                  <td className="num">{seconds(r.fastest_batch_s)}</td>
                  <td className="num">{r.batches_under_threshold}</td>
                  <td>
                    <span className="bar-cell">
                      <span className="bar-track">
                        <span className="bar share" style={{ width: `${(100 * r.share_pct) / maxShare}%` }} />
                      </span>
                      <span className="bar-value">
                        {r.institute_fault_disputes} of {r.cycle_institute_disputes} ({r.share_pct}%)
                      </span>
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Escrow({
  pool,
  byRoot,
  breakdown,
  batchId,
  onLoad,
}: {
  pool: EscrowSummary;
  byRoot: RootCauseMoney[];
  breakdown: EscrowBreakdown[];
  batchId: string;
  onLoad(id: string): void;
}) {
  const thisBatch = byRoot.find((r) => r.batch_id === batchId)?.total ?? 0;
  const pct = (n: number) => `${(100 * n) / pool.allocated}%`;
  return (
    <div className="escrow">
      <div>
        <p className="lede">
          {money(pool.drawn)} of the {money(pool.allocated)} reserve for FY {pool.fiscal_year} has been paid out in{' '}
          {pool.payouts} payouts ({pool.utilisation_pct}%); {money(pool.remaining)} remains.
          {thisBatch > 0 && (
            <>
              {' '}
              {batchId} alone accounts for <strong>{money(thisBatch)}</strong>.
            </>
          )}
        </p>
        <div className="pool-bar" role="img" aria-label={`${money(thisBatch)} for this batch, ${money(pool.drawn - thisBatch)} for others, ${money(pool.remaining)} remaining of ${money(pool.allocated)}`}>
          <span className="seg this" style={{ width: pct(thisBatch) }} />
          <span className="seg other" style={{ width: pct(pool.drawn - thisBatch) }} />
        </div>
        <ul className="legend">
          <li>
            <span className="key this" /> {batchId}: {money(thisBatch)}
          </li>
          <li>
            <span className="key other" /> other batches: {money(pool.drawn - thisBatch)}
          </li>
          <li>
            <span className="key rest" /> remaining: {money(pool.remaining)}
          </li>
        </ul>
        <p className="small muted">
          Paid so far: {money(pool.refunds)} in fee refunds and {money(pool.compensation)} in compensation, from pool{' '}
          {pool.pool_id}.
        </p>
      </div>

      <div>
        <h3>Where the money went, by original batch</h3>
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Batch</th>
                <th>Entered, approved</th>
                <th className="num">Disputes</th>
                <th className="num">Paid</th>
              </tr>
            </thead>
            <tbody>
              {byRoot.map((r) => (
                <tr key={r.batch_id} className={r.batch_id === batchId ? 'current' : undefined}>
                  <td>
                    <button type="button" className="link" onClick={() => onLoad(r.batch_id)}>
                      {r.batch_id}
                    </button>
                  </td>
                  <td>
                    {r.clerk}, {r.verifier}
                  </td>
                  <td className="num">{r.disputes}</td>
                  <td className="num">{money(r.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <h3>Every decided dispute, by fault</h3>
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Fault</th>
                <th>Opened</th>
                <th className="num">Disputes</th>
                <th className="num">Refunds</th>
                <th className="num">Compensation</th>
                <th className="num">Paid nothing</th>
              </tr>
            </thead>
            <tbody>
              {breakdown.map((r) => (
                <tr key={`${r.fault_party}-${r.origin}`}>
                  <td>{FAULT_WORDS[r.fault_party] ?? r.fault_party}</td>
                  <td>{r.origin === 'AUTO_BATCH' ? 'Batch rollup' : 'By the student'}</td>
                  <td className="num">{r.disputes}</td>
                  <td className="num">{money(r.refunds)}</td>
                  <td className="num">{money(r.compensation)}</td>
                  <td className="num">{r.zero_payouts}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
