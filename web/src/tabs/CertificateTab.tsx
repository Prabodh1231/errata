// Workflow 3: is this certificate what the university issued, and is it still true?
// The hash check runs here in the browser (Cypher has no hash function); the
// freshness check is certificate_provenance walking upstream through the graph.
import { useEffect, useMemo, useState } from 'react';
import { Graph, type GraphEdge, type GraphNode, type Tone } from '../components/Graph.tsx';
import { Lookup, type Preset } from '../components/Lookup.tsx';
import { Panel } from '../components/Panel.tsx';
import { canonicalJson, sha256Hex } from '../lib/canonical.ts';
import { first, useExplorer, useNamedQuery } from '../lib/explorer.ts';
import { gpa, when } from '../lib/format.ts';

interface Provenance {
  cert_id: string;
  student_id: string;
  kind: string;
  issued_at: string;
  content_hash: string;
  verify_slug: string;
  document: string;
  certified_standing: string;
  printed_sgpa: number;
  printed_cgpa: number;
  current_standing: string | null;
  current_sgpa: number | null;
  current_cgpa: number | null;
  verdict: 'VALID' | 'STALE';
  changed_grades: { course: string; printed: string; current: string }[];
  correction_paths: string[][];
  corrections_without_grade_change: number;
  current_certificates: string[];
}
interface FlatRow {
  cert_id: string;
  status: string;
  content_hash: string;
}
type Doc = Record<string, unknown> & { grades?: Record<string, unknown> };

const FORGE = 'FORGE';
const FORGE_TARGET = 'CERT-2026-0142-B';

const CERT_PRESETS: Preset[] = [
  { value: 'CERT-2026-0142', label: 'CERT-2026-0142', hint: 'Genuine, but a grade changed', story: true },
  { value: 'CERT-2026-0142-B', label: 'CERT-2026-0142-B', hint: 'Its replacement' },
  { value: 'CERT-2026-0046', label: 'CERT-2026-0046', hint: 'Corrected upstream, same grade', story: true },
  { value: 'CERT-2026-0037', label: 'CERT-2026-0037', hint: 'Stale after batch B3' },
  { value: FORGE, label: 'Forge it', hint: 'Raise the CGPA by 1.00' },
];

const pretty = (doc: string) => JSON.stringify(JSON.parse(doc), null, 2);

function forge(text: string): string {
  const doc = JSON.parse(text) as Doc;
  const cgpa = Number(doc.cgpa);
  const raised = Math.min(10, cgpa + 1);
  doc.cgpa = typeof doc.cgpa === 'number' ? Number(raised.toFixed(2)) : raised.toFixed(2);
  return JSON.stringify(doc, null, 2);
}

function parseDoc(text: string): Doc | null {
  try {
    const v = JSON.parse(text) as unknown;
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as Doc) : null;
  } catch {
    return null;
  }
}

/** Fields of `doc` that differ from `registry`, one level into grades. */
function changedFields(registry: Doc, doc: Doc): { field: string; was: unknown; now: unknown }[] {
  const out: { field: string; was: unknown; now: unknown }[] = [];
  const keys = new Set([...Object.keys(registry), ...Object.keys(doc)]);
  for (const k of [...keys].sort()) {
    const a = registry[k];
    const b = doc[k];
    if (k === 'grades' && a && b && typeof a === 'object' && typeof b === 'object') {
      for (const c of new Set([...Object.keys(a), ...Object.keys(b)])) {
        const x = (a as Record<string, unknown>)[c];
        const y = (b as Record<string, unknown>)[c];
        if (JSON.stringify(x) !== JSON.stringify(y)) out.push({ field: `grades.${c}`, was: x, now: y });
      }
    } else if (JSON.stringify(a) !== JSON.stringify(b)) out.push({ field: k, was: a, now: b });
  }
  return out;
}

const show = (v: unknown) => (v === undefined ? 'absent' : typeof v === 'string' ? v : JSON.stringify(v));

interface HashState {
  text: string;
  canonical?: string;
  hash?: string;
  error?: string;
}

function useDocumentHash(text: string | null): HashState | null {
  const canon = useMemo((): HashState | null => {
    if (text === null) return null;
    try {
      return { text, canonical: canonicalJson(text) };
    } catch (err) {
      return { text, error: `The document is not valid JSON: ${(err as Error).message}` };
    }
  }, [text]);
  const [hashed, setHashed] = useState<{ canonical: string; hash?: string; error?: string } | null>(null);
  useEffect(() => {
    const canonical = canon?.canonical;
    if (canonical === undefined) return;
    let live = true;
    sha256Hex(canonical).then(
      (hash) => live && setHashed({ canonical, hash }),
      (err: Error) => live && setHashed({ canonical, error: err.message }),
    );
    return () => {
      live = false;
    };
  }, [canon]);
  if (!canon || canon.error) return canon;
  return hashed && hashed.canonical === canon.canonical ? { ...canon, ...hashed } : null;
}

export function CertificateTab({ certRef, onLoad }: { certRef: string; onLoad(ref: string): void }) {
  const [edit, setEdit] = useState<{ cert: string; text: string } | null>(null);
  const [forgeFor, setForgeFor] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const params = useMemo(() => ({ ref: certRef }), [certRef]);
  const provRun = useNamedQuery<Provenance>('certificate_provenance', params);
  const flatRun = useNamedQuery<FlatRow>('flat_certificate_row', params);
  const prov = first(provRun);
  const missing = provRun.status === 'ok' && !prov;

  // Apply a pending "Forge it" once its certificate has loaded.
  if (prov && forgeFor === prov.cert_id) {
    setForgeFor(null);
    setEdit({ cert: prov.cert_id, text: forge(pretty(prov.document)) });
    setEditing(true);
  }

  const text = prov ? (edit?.cert === prov.cert_id ? edit.text : pretty(prov.document)) : null;
  const hash = useDocumentHash(text);
  const edited = !!prov && edit?.cert === prov.cert_id && canonicalJsonSafe(edit.text) !== prov.document;

  const load = (value: string) => {
    if (value === FORGE) {
      if (prov) {
        setEdit({ cert: prov.cert_id, text: forge(pretty(prov.document)) });
        setEditing(true);
      } else {
        setForgeFor(FORGE_TARGET);
        onLoad(FORGE_TARGET);
      }
      return;
    }
    setEdit(null);
    onLoad(value);
  };

  const hashOk = hash?.hash !== undefined && prov ? hash.hash === prov.content_hash : null;
  const verdict: 'VALID' | 'STALE' | 'INVALID' | null = !prov || !hash ? null : hash.error || !hashOk ? 'INVALID' : prov.verdict;

  return (
    <div className="tab-body">
      <Lookup
        label="Certificate"
        value={certRef}
        placeholder="Certificate id, content hash or 12-character verify slug"
        presets={CERT_PRESETS}
        active={edited ? FORGE : certRef}
        onLoad={load}
      />
      {missing ? (
        <p className="empty" role="status">
          No certificate matches {certRef}. Enter a certificate id (CERT-2026-0142), its full content hash, or the
          12-character verify slug printed on it.
        </p>
      ) : (
        <>
          <div className="grid-cert">
            <Panel title="Presented document" runs={[provRun]}>
              {prov && text !== null && (
                <>
                  <Paper prov={prov} text={text} verdict={verdict} />
                  <div className="doc-tools">
                    <button type="button" className="ghost" aria-expanded={editing} onClick={() => setEditing(!editing)}>
                      {editing ? 'Hide the JSON' : 'Edit the JSON'}
                    </button>
                    <button type="button" className="ghost" onClick={() => load(FORGE)}>
                      Forge it
                    </button>
                    {edited && (
                      <button type="button" className="ghost" onClick={() => setEdit(null)}>
                        Restore the issued document
                      </button>
                    )}
                  </div>
                  {editing && (
                    <label className="field">
                      <span>Document as presented (any key order or spacing; it is canonicalised before hashing)</span>
                      <textarea
                        className="code"
                        rows={18}
                        spellCheck={false}
                        value={text}
                        onChange={(e) => setEdit({ cert: prov.cert_id, text: e.target.value })}
                      />
                    </label>
                  )}
                </>
              )}
            </Panel>

            <Panel title="Verdict" runs={[provRun]}>
              {prov && <Verdict prov={prov} verdict={verdict} hash={hash} text={text} />}
            </Panel>
          </div>

          <Panel
            title="Provenance"
            runs={[provRun, flatRun]}
            note="From the certificate down: the standing it certifies, the course grades in it, the score records behind them, then every later version of a score (SUPERSEDES). Corrections that changed a printed grade are lit."
          >
            {prov && (
              <div className="prov-grid">
                <ProvenanceGraph prov={prov} />
                <PrintedVsNow prov={prov} flat={first(flatRun)} hash={hash} />
              </div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

function canonicalJsonSafe(text: string): string | null {
  try {
    return canonicalJson(text);
  } catch {
    return null;
  }
}

function Verdict({
  prov,
  verdict,
  hash,
  text,
}: {
  prov: Provenance;
  verdict: 'VALID' | 'STALE' | 'INVALID' | null;
  hash: HashState | null;
  text: string | null;
}) {
  const { go } = useExplorer();
  const registry = JSON.parse(prov.document) as Doc;
  const doc = text ? parseDoc(text) : null;
  const changes = doc ? changedFields(registry, doc) : [];

  return (
    <div className="verdict">
      <p className={`verdict-word ${verdict?.toLowerCase() ?? 'pending'}`} role="status">
        {verdict ?? 'Checking'}
      </p>
      {verdict === 'INVALID' && (
        <p className="verdict-text">
          Not what the university issued. {hash?.error ?? 'The SHA-256 of the presented document does not match the content hash in the registry.'}
          {changes.length > 0 && (
            <>
              {' '}
              Changed from the issued copy:{' '}
              {changes.map((c, i) => (
                <span key={c.field}>
                  {i > 0 && '; '}
                  <strong>{c.field}</strong> {show(c.was)} → {show(c.now)}
                </span>
              ))}
              .
            </>
          )}
        </p>
      )}
      {verdict === 'STALE' && (
        <p className="verdict-text">
          Genuine, but out of date. The document hashes to the registry’s content hash, yet the standing it certifies (
          {prov.certified_standing}) has been superseded by {prov.current_standing}.{' '}
          {prov.changed_grades.map((g) => `${g.course} was printed ${g.printed}, it is now ${g.current}. `)}
          SGPA {gpa(prov.printed_sgpa)} → {gpa(prov.current_sgpa)}, CGPA {gpa(prov.printed_cgpa)} → {gpa(prov.current_cgpa)}.
        </p>
      )}
      {verdict === 'VALID' && (
        <p className="verdict-text">
          Genuine and current. The document hashes to the registry’s content hash, and the standing it certifies (
          {prov.certified_standing}) has not been superseded.
          {prov.corrections_without_grade_change > 0 &&
            ` ${prov.corrections_without_grade_change} upstream score ${prov.corrections_without_grade_change === 1 ? 'was' : 'were'} corrected after issue without changing any printed grade; its path is drawn under Provenance.`}
        </p>
      )}
      {prov.current_certificates.length > 0 && (
        <p className="verdict-text">
          Current certificate:{' '}
          {prov.current_certificates.map((c) => (
            <button key={c} type="button" className="link" onClick={() => go('cert', c)}>
              {c}
            </button>
          ))}
        </p>
      )}

      <dl className="hashes">
        <div>
          <dt>SHA-256 of the presented document, computed in your browser</dt>
          <dd>
            <code className={hash?.hash ? (hash.hash === prov.content_hash ? 'match' : 'mismatch') : undefined}>
              {hash?.hash ?? (hash?.error ? 'cannot hash: not valid JSON' : 'computing')}
            </code>
          </dd>
        </div>
        <div>
          <dt>content_hash in the registry</dt>
          <dd>
            <code>{prov.content_hash}</code>
          </dd>
        </div>
        <div>
          <dt>Verify slug</dt>
          <dd>
            <code>{prov.verify_slug}</code>
          </dd>
        </div>
      </dl>

    </div>
  );
}

function PrintedVsNow({ prov, flat, hash }: { prov: Provenance; flat: FlatRow | undefined; hash: HashState | null }) {
  const v = (s: string | null) => s?.replace(/^.*-v(\d+)$/, 'v$1') ?? '—';
  return (
    <div className="prov-aside">
      <h3 className="aside-title">Printed, and true now</h3>
      <table className="data compare">
        <thead>
          <tr>
            <th />
            <th>Printed ({v(prov.certified_standing)})</th>
            <th>Now ({v(prov.current_standing ?? prov.certified_standing)})</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">SGPA</th>
            <td>{gpa(prov.printed_sgpa)}</td>
            <td className={prov.current_sgpa !== null ? 'changed' : undefined}>{gpa(prov.current_sgpa ?? prov.printed_sgpa)}</td>
          </tr>
          <tr>
            <th scope="row">CGPA</th>
            <td>{gpa(prov.printed_cgpa)}</td>
            <td className={prov.current_cgpa !== null ? 'changed' : undefined}>{gpa(prov.current_cgpa ?? prov.printed_cgpa)}</td>
          </tr>
          {prov.changed_grades.map((g) => (
            <tr key={g.course}>
              <th scope="row">{g.course}</th>
              <td>{g.printed}</td>
              <td className="changed">{g.current}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {flat && (
        <div className="flat">
          <h3>What a flat registry lookup sees</h3>
          <p>
            One row: {flat.cert_id}, status <strong>{flat.status}</strong>, a content hash that{' '}
            {hash?.hash === flat.content_hash ? 'matches' : 'does not match'} the document. It cannot see the
            standing, grades or score versions behind the certificate, so it would call this one{' '}
            {hash?.hash === flat.content_hash ? 'valid' : 'invalid'}.
          </p>
        </div>
      )}
    </div>
  );
}

const KIND_WORDS: Record<string, string> = { PROVISIONAL_TRANSCRIPT: 'Provisional transcript' };

function Paper({ prov, text, verdict }: { prov: Provenance; text: string; verdict: string | null }) {
  const registry = JSON.parse(prov.document) as Doc;
  const doc = parseDoc(text);
  if (!doc) {
    return (
      <div className="paper broken">
        <p>The presented document is not valid JSON, so it cannot be read as a transcript.</p>
      </div>
    );
  }
  const changed = new Set(changedFields(registry, doc).map((c) => c.field));
  const nowGrade = new Map(prov.changed_grades.map((g) => [g.course, g.current]));
  const grades = (doc.grades && typeof doc.grades === 'object' ? doc.grades : {}) as Record<string, unknown>;
  const field = (key: string, value: unknown, now?: string | null) => (
    <span className={changed.has(key) ? 'forged' : undefined} title={changed.has(key) ? `issued: ${show(registry[key])}` : undefined}>
      {show(value)}
      {now && <span className="margin-note">now {now}</span>}
    </span>
  );
  return (
    <div className="paper" aria-label="The presented document, as a transcript">
      {verdict && <span className={`stamp ${verdict.toLowerCase()}`}>{verdict}</span>}
      <p className="paper-inst">{show(doc.institution)}</p>
      <p className="paper-kind">
        {KIND_WORDS[String(doc.kind)] ?? show(doc.kind)}, semester {show(doc.semester)}, {show(doc.exam_session)}
      </p>
      <dl className="paper-who">
        <div>
          <dt>Name</dt>
          <dd>{field('student_name', doc.student_name)}</dd>
        </div>
        <div>
          <dt>Student</dt>
          <dd>{field('student_id', doc.student_id)}</dd>
        </div>
        <div>
          <dt>Programme</dt>
          <dd>{field('program', doc.program)}</dd>
        </div>
      </dl>
      <table className="paper-grades">
        <tbody>
          {Object.keys(grades)
            .sort()
            .map((c) => (
              <tr key={c}>
                <th scope="row">{c}</th>
                <td>{field(`grades.${c}`, grades[c], nowGrade.get(c))}</td>
              </tr>
            ))}
        </tbody>
      </table>
      <p className="paper-gpa">
        <span>SGPA {field('sgpa', doc.sgpa, prov.current_sgpa !== null ? gpa(prov.current_sgpa) : null)}</span>
        <span>CGPA {field('cgpa', doc.cgpa, prov.current_cgpa !== null ? gpa(prov.current_cgpa) : null)}</span>
      </p>
      <p className="paper-foot">
        {field('cert_id', doc.cert_id)}, issued {when(String(doc.issued_at), false)}. Verify with slug {prov.verify_slug}.
      </p>
    </div>
  );
}

function ProvenanceGraph({ prov }: { prov: Provenance }) {
  const { nodes, edges, emphasis, columns, rowLabels } = useMemo(() => {
    const registry = JSON.parse(prov.document) as Doc;
    const printed = (registry.grades ?? {}) as Record<string, string>;
    const changedCourses = new Set(prov.changed_grades.map((g) => g.course));
    const paths = prov.correction_paths.length ? prov.correction_paths : [[prov.cert_id, prov.certified_standing]];
    const lanes = new Map<string, number[]>();
    const toneOf = new Map<string, Tone>();
    const emphasis: string[] = [];
    const edges: GraphEdge[] = [];
    const edgeKeys = new Set<string>();
    const addEdge = (from: string, to: string, label: string, dashed = false) => {
      if (edgeKeys.has(`${from}>${to}`)) return;
      edgeKeys.add(`${from}>${to}`);
      edges.push({ from, to, label, dashed });
    };
    const course = (id: string) => /-(CS\d{3}|HS\d{3})-/.exec(id)?.[1] ?? '';
    const certTone: Tone = prov.verdict === 'STALE' ? 'stale' : 'ok';
    let maxLen = 2;

    paths.forEach((path, lane) => {
      maxLen = Math.max(maxLen, path.length);
      const hot = changedCourses.has(course(path[2] ?? ''));
      path.forEach((id, i) => {
        lanes.set(id, [...(lanes.get(id) ?? []), lane]);
        if (hot) emphasis.push(id);
        if (!toneOf.has(id) || hot) toneOf.set(id, i === 0 ? certTone : i === 1 ? certTone : hot ? 'stale' : 'neutral');
        if (i === 1) addEdge(id, path[0], 'CERTIFIED_BY');
        if (i === 2) addEdge(id, path[1], 'AGGREGATES_INTO');
        if (i === 3) addEdge(id, path[2], 'COMPUTES');
        if (i >= 4) addEdge(id, path[i - 1], 'SUPERSEDES');
      });
      const last = path[path.length - 1];
      if (path.length > 3) toneOf.set(last, hot ? 'ok' : 'neutral');
    });

    const describe = (id: string, i: number): { label: string; lines: string[] } => {
      if (i === 0) return { label: id, lines: [`issued ${when(prov.issued_at, false)}`] };
      if (i === 1) return { label: `Standing ${id.replace(/^.*-(v\d+)$/, '$1')}`, lines: [`SGPA ${gpa(prov.printed_sgpa)}, CGPA ${gpa(prov.printed_cgpa)}`] };
      if (i === 2) return { label: `${course(id)} grade ${id.replace(/^.*-(v\d+)$/, '$1')}`, lines: [`printed ${printed[course(id)] ?? '—'}`] };
      const m = /^(.*-v(\d+)) \((\d+)\)$/.exec(id);
      return { label: `${course(id)} score v${m?.[2] ?? '?'}`, lines: [`${m?.[3] ?? '?'} marks`] };
    };

    const nodes: GraphNode[] = [];
    const seen = new Set<string>();
    paths.forEach((path) =>
      path.forEach((id, i) => {
        if (seen.has(id)) return;
        seen.add(id);
        const ls = lanes.get(id)!;
        const { label, lines } = describe(id, i);
        nodes.push({ id, col: ls.reduce((a, b) => a + b, 0) / ls.length, row: i, label, lines, tone: toneOf.get(id), tooltip: id });
      }),
    );

    if (prov.current_standing) {
      const lane = paths.length;
      nodes.push({
        id: prov.current_standing,
        col: lane,
        row: 1,
        label: `Standing ${prov.current_standing.replace(/^.*-(v\d+)$/, '$1')}, current`,
        lines: [`SGPA ${gpa(prov.current_sgpa)}, CGPA ${gpa(prov.current_cgpa)}`],
        tone: 'ok',
        tooltip: prov.current_standing,
      });
      addEdge(prov.current_standing, prov.certified_standing, 'SUPERSEDES*', true);
      emphasis.push(prov.current_standing);
      prov.current_certificates.forEach((c, k) => {
        nodes.push({ id: c, col: lane + k, row: 0, label: c, lines: ['current certificate'], tone: 'ok' });
        addEdge(prov.current_standing!, c, 'CERTIFIED_BY');
        emphasis.push(c);
      });
    }

    const rowLabels = [
      { row: 0, label: 'Certificate' },
      { row: 1, label: 'Semester standing' },
      { row: 2, label: 'Course grade' },
      { row: 3, label: 'Score as printed' },
      ...Array.from({ length: Math.max(0, maxLen - 4) }, (_, k) => ({ row: 4 + k, label: `Correction ${k + 1}` })),
    ].filter((r) => r.row < maxLen);
    const columns = [{ col: 0, label: 'As certified' }];
    if (prov.current_standing) columns.push({ col: paths.length, label: 'Now' });
    return {
      nodes,
      edges,
      emphasis: prov.changed_grades.length ? emphasis : [],
      columns,
      rowLabels,
    };
  }, [prov]);

  return (
    <div>
      <Graph
        label={`Provenance of ${prov.cert_id}`}
        nodes={nodes}
        edges={edges}
        columns={columns}
        rowLabels={rowLabels}
        emphasis={emphasis}
        edgeLabels="always"
        gutter={136}
        nodeWidth={176}
        colGap={100}
        rowGap={26}
      />
      {prov.correction_paths.length === 0 && (
        <p className="caption">No score behind this certificate has been corrected since it was issued.</p>
      )}
    </div>
  );
}
