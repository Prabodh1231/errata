// Graph explorer: start from any node, expand and collapse neighbours, drag, zoom, search.
// Named queries: node (properties), neighbours (expand), search, and per-label context:
// employee_profile + employee_actions, document_impact, case_file.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Empty, Glyph, IdLink, IdList, Pending, StatusBadge } from '../components/Bits.tsx';
import { ForceGraph, type FLink, type FNode } from '../components/ForceGraph.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, runNamed, useExplorer, useNamedQuery, type Run } from '../lib/explorer.ts';
import { list, money, num, plural, propText, when } from '../lib/format.ts';
import { hrefOf } from '../lib/route.ts';
import type { DocumentImpact, NeighbourRow, NodeRow, SearchRow } from '../lib/rows.ts';
import { isApplicationId, LABEL_ORDER, labelStyle, words } from '../lib/vocab.ts';

const LIMIT = 60;
const ALL_LIMIT = 400;
const ROOT = '@root';
const SEARCHED = '@search';

interface GraphState {
  nodes: Map<string, FNode>;
  links: Map<string, FLink>;
  expanded: Set<string>;
  /** Why a node is in the drawing: the expanded nodes (or @root / @search) that brought it in. */
  sources: Map<string, Set<string>>;
  /** Neighbour totals and how many were fetched, for "+N more". */
  totals: Map<string, { total: number; shown: number }>;
}

const EMPTY: GraphState = { nodes: new Map(), links: new Map(), expanded: new Set(), sources: new Map(), totals: new Map() };

function addNode(s: GraphState, n: FNode, source: string) {
  if (!s.nodes.has(n.id)) s.nodes.set(n.id, n);
  const src = s.sources.get(n.id) ?? new Set<string>();
  src.add(source);
  s.sources.set(n.id, src);
}

function clone(s: GraphState): GraphState {
  return {
    nodes: new Map(s.nodes),
    links: new Map(s.links),
    expanded: new Set(s.expanded),
    sources: new Map([...s.sources].map(([k, v]) => [k, new Set(v)])),
    totals: new Map(s.totals),
  };
}

export function Explore({ startId }: { startId: string }) {
  const ex = useExplorer();
  const [state, setState] = useState<GraphState>(EMPTY);
  const [selected, setSelected] = useState<string | null>(startId);
  const [hiddenLabels, setHiddenLabels] = useState<Set<string>>(new Set());
  const [runs, setRuns] = useState<Run<unknown>[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [startState, setStartState] = useState<'loading' | 'ok' | 'missing' | 'error'>('loading');
  const [message, setMessage] = useState<string | null>(null);
  const stateRef = useRef(state);
  useLayoutEffect(() => {
    stateRef.current = state;
  });

  const logRun = useCallback((run: Run<unknown>) => {
    setRuns((rs) => [run, ...rs.filter((r) => r.query.name !== run.query.name)].slice(0, 3));
  }, []);

  const expand = useCallback(
    async (id: string, limit = LIMIT) => {
      setBusy(id);
      const run = await runNamed<NeighbourRow>(ex, 'neighbours', { id, limit });
      setBusy(null);
      logRun(run as Run<unknown>);
      if (run.status !== 'ok') {
        setMessage(`Could not expand ${id}: ${run.error}`);
        return;
      }
      setState((prev) => {
        const s = clone(prev);
        for (const r of run.rows) {
          addNode(s, { id: r.other_id, label: r.other_label, name: r.other_name }, id);
          const [from, to] = r.direction === 'in' ? [r.other_id, id] : [id, r.other_id];
          const key = `${from}|${r.rel_type}|${to}`;
          if (!s.links.has(key)) s.links.set(key, { source: from, target: to, type: r.rel_type });
        }
        s.expanded.add(id);
        const total = run.rows[0]?.total ?? run.rows.length;
        s.totals.set(id, { total, shown: run.rows.length });
        return s;
      });
      const total = run.rows[0]?.total ?? run.rows.length;
      setMessage(
        run.rows.length
          ? `Expanded ${id}: ${plural(run.rows.length, 'neighbour')}${total > run.rows.length ? ` of ${num(total)}` : ''}.`
          : `${id} has no neighbours.`,
      );
    },
    [ex, logRun],
  );

  const collapse = useCallback((id: string) => {
    setState((prev) => {
      const s = clone(prev);
      s.expanded.delete(id);
      s.totals.delete(id);
      const removed = new Set<string>();
      for (const [nid, src] of s.sources) {
        if (!src.has(id)) continue;
        src.delete(id);
        if (src.size === 0 && !s.expanded.has(nid)) removed.add(nid);
      }
      for (const nid of removed) {
        s.nodes.delete(nid);
        s.sources.delete(nid);
        s.expanded.delete(nid);
        s.totals.delete(nid);
      }
      for (const [k, l] of s.links) if (!s.nodes.has(l.source) || !s.nodes.has(l.target)) s.links.delete(k);
      setMessage(`Collapsed ${id}: removed ${plural(removed.size, 'node')} it had brought in.`);
      return s;
    });
  }, []);

  /** Add a node (from search or a link) and expand it. */
  const bring = useCallback(
    async (id: string) => {
      setSelected(id);
      if (stateRef.current.nodes.has(id)) {
        if (!stateRef.current.expanded.has(id)) await expand(id);
        return;
      }
      const run = await runNamed<NodeRow>(ex, 'node', { id });
      logRun(run as Run<unknown>);
      const row = first(run);
      if (!row) {
        setMessage(`No node has the id ${id}.`);
        return;
      }
      setState((prev) => {
        const s = clone(prev);
        addNode(s, { id: row.id, label: row.label, name: row.name }, SEARCHED);
        return s;
      });
      await expand(id);
    },
    [ex, expand, logRun],
  );

  // Start from the route's node.
  useEffect(() => {
    let live = true;
    (async () => {
      const run = await runNamed<NodeRow>(ex, 'node', { id: startId });
      if (!live) return;
      logRun(run as Run<unknown>);
      if (run.status === 'error') {
        setStartState('error');
        setMessage(run.error ?? null);
        return;
      }
      const row = first(run);
      if (!row) {
        setStartState('missing');
        return;
      }
      const s = clone(EMPTY);
      addNode(s, { id: row.id, label: row.label, name: row.name }, ROOT);
      setState(s);
      setStartState('ok');
      await expand(startId);
    })();
    return () => {
      live = false;
    };
  }, [ex, startId, expand, logRun]);

  const nodes = useMemo(
    () => [...state.nodes.values()].filter((n) => !hiddenLabels.has(n.label) || n.id === startId || n.id === selected),
    [state.nodes, hiddenLabels, startId, selected],
  );
  const links = useMemo(() => [...state.links.values()], [state.links]);
  const more = useMemo(() => {
    const m = new Map<string, number>();
    for (const [id, t] of state.totals) if (t.total > t.shown) m.set(id, t.total - t.shown);
    return m;
  }, [state.totals]);
  const labelCounts = useMemo(() => {
    const c = new Map<string, number>();
    for (const n of state.nodes.values()) c.set(n.label, (c.get(n.label) ?? 0) + 1);
    return c;
  }, [state.nodes]);

  const toggleLabel = (l: string) =>
    setHiddenLabels((h) => {
      const next = new Set(h);
      if (next.has(l)) next.delete(l);
      else next.add(l);
      return next;
    });

  if (startState === 'missing') {
    return (
      <div className="screen">
        <section className="panel unknown">
          <h2>No node has the id {startId}</h2>
          <p className="muted">Search for a person, application, document or rule instead:</p>
          <SearchBox onPick={(id) => (location.hash = hrefOf('explore', id))} />
        </section>
      </div>
    );
  }

  const sel = selected ? state.nodes.get(selected) : undefined;

  return (
    <div className="screen explore">
      <div className="explore-grid">
        <Panel
          className="explore-canvas"
          title={
            <>
              Graph explorer <span className="muted title-sub">from {startId}</span>
            </>
          }
          runs={runs}
          note="Click a node for its properties, double-click (or press E) to expand its neighbours. Drag nodes, drag the background to pan, scroll to zoom."
          actions={<SearchBox onPick={(id) => void bring(id)} compact />}
        >
          <div className="explore-bar">
            <ul className="legend toggles" aria-label="Labels in the drawing (click to hide or show)">
              {LABEL_ORDER.filter((l) => labelCounts.has(l)).map((l) => (
                <li key={l}>
                  <button type="button" aria-pressed={!hiddenLabels.has(l)} onClick={() => toggleLabel(l)} title={`Show or hide ${labelStyle(l).plural.toLowerCase()}`}>
                    <Glyph label={l} /> {labelStyle(l).plural} <span className="faint">{labelCounts.get(l)}</span>
                  </button>
                </li>
              ))}
            </ul>
            <span className="explore-count" role="status" aria-live="polite">
              {busy ? `Expanding ${busy}…` : (message ?? `${plural(state.nodes.size, 'node')} · ${plural(state.links.size, 'relationship')}`)}
            </span>
          </div>
          {startState === 'loading' && <div className="drawing-pending tall">Finding {startId}…</div>}
          {startState === 'error' && <p className="error">{message}</p>}
          {startState === 'ok' && (
            <ForceGraph
              nodes={nodes}
              links={links}
              height={660}
              label={`Graph around ${startId}: ${state.nodes.size} nodes`}
              root={startId}
              selected={selected}
              more={more}
              expanded={state.expanded}
              wheel="always"
              onSelect={setSelected}
              onExpand={(id) => void (state.expanded.has(id) ? collapse(id) : expand(id))}
            />
          )}
        </Panel>

        <div className="explore-side">
          {sel ? (
            <Inspector
              node={sel}
              state={state}
              startId={startId}
              busy={busy === sel.id}
              onExpand={(limit) => void expand(sel.id, limit)}
              onCollapse={() => collapse(sel.id)}
              onSelect={(id) => void bring(id)}
            />
          ) : (
            <section className="panel side-empty">
              <h2>Nothing selected</h2>
              <p className="muted">
                Click a node to see its properties and neighbours. The drawing starts from <IdLink id={startId} /> and its
                neighbours.
              </p>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}

function SearchBox({ onPick, compact = false }: { onPick(id: string): void; compact?: boolean }) {
  const [text, setText] = useState('');
  const [debounced, setDebounced] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  useEffect(() => {
    const t = window.setTimeout(() => setDebounced(text.trim()), 220);
    return () => window.clearTimeout(t);
  }, [text]);
  const run = useNamedQuery<SearchRow>('search', { text: debounced }, debounced.length >= 2);
  const rows = run.status === 'ok' ? run.rows : [];

  const pick = (id: string) => {
    onPick(id);
    setOpen(false);
    setText('');
  };

  return (
    <div className={`search${compact ? ' compact' : ''}`}>
      <input
        type="search"
        role="combobox"
        aria-expanded={open && rows.length > 0}
        aria-controls="search-results"
        aria-activedescendant={open && rows.length ? `search-opt-${active}` : undefined}
        aria-label="Search the graph by id or name"
        placeholder="Search: id or name (Anil, DOC-4481…)"
        value={text}
        spellCheck={false}
        autoComplete="off"
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
          setActive(0);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            setActive((a) => Math.min(rows.length - 1, a + 1));
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          } else if (e.key === 'Enter') {
            e.preventDefault();
            if (rows[active]) pick(rows[active].id);
          } else if (e.key === 'Escape') setOpen(false);
        }}
      />
      {open && debounced.length >= 2 && (
        <ul className="search-results" id="search-results" role="listbox" aria-label="Search results">
          {run.status === 'loading' && <li className="search-note">Searching…</li>}
          {run.status === 'error' && <li className="search-note error">{run.error}</li>}
          {run.status === 'ok' && !rows.length && <li className="search-note">Nothing matches “{debounced}”.</li>}
          {rows.map((r, i) => (
            <li
              key={r.id}
              id={`search-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? 'active' : undefined}
              onMouseDown={(e) => e.preventDefault()}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(r.id)}
            >
              <Glyph label={r.label} />
              <code>{r.id}</code>
              <span className="search-name">{r.name}</span>
              <span className="faint small">{labelStyle(r.label).label}</span>
            </li>
          ))}
          {run.status === 'ok' && (
            <li className="search-note faint" aria-hidden="true">
              named query <code>search</code> · {run.envelope?.timings ? `${run.envelope.timings.elapsed_ms.toFixed(2)} ms` : ''}
            </li>
          )}
        </ul>
      )}
    </div>
  );
}

const HIDE_PROPS = new Set(['id', 'name']);

function Inspector({
  node,
  state,
  startId,
  busy,
  onExpand,
  onCollapse,
  onSelect,
}: {
  node: FNode;
  state: GraphState;
  startId: string;
  busy: boolean;
  onExpand(limit?: number): void;
  onCollapse(): void;
  onSelect(id: string): void;
}) {
  const nodeRun = useNamedQuery<NodeRow>('node', { id: node.id });
  const row = first(nodeRun);
  const style = labelStyle(node.label);
  const expanded = state.expanded.has(node.id);
  const totals = state.totals.get(node.id);

  const neighbours = useMemo(() => {
    const groups = new Map<string, { id: string; dir: 'out' | 'in' }[]>();
    for (const l of state.links.values()) {
      let other: string | null = null;
      let dir: 'out' | 'in' = 'out';
      if (l.source === node.id) other = l.target;
      else if (l.target === node.id) {
        other = l.source;
        dir = 'in';
      }
      if (!other) continue;
      const key = `${dir === 'out' ? '→' : '←'} ${l.type}`;
      groups.set(key, [...(groups.get(key) ?? []), { id: other, dir }]);
    }
    return [...groups.entries()].sort((a, b) => a[0].slice(2).localeCompare(b[0].slice(2)));
  }, [state.links, node.id]);

  const props = row ? Object.entries(row.props ?? {}).filter(([k]) => !HIDE_PROPS.has(k)).sort(([a], [b]) => a.localeCompare(b)) : [];

  return (
    <>
      <Panel
        className="inspector"
        runs={[nodeRun as Run<unknown>]}
        title={
          <span className="insp-title">
            <Glyph label={node.label} size={14} /> {style.label}
          </span>
        }
      >
        <p className="insp-id">
          <code>{node.id}</code>
        </p>
        {node.name && <p className="insp-name">{node.name}</p>}
        <div className="insp-actions">
          {expanded ? (
            <button type="button" className="ghost small-btn" onClick={onCollapse}>
              Collapse neighbours
            </button>
          ) : (
            <button type="button" className="primary small-btn" onClick={() => onExpand()} disabled={busy}>
              {busy ? 'Expanding…' : 'Expand neighbours'}
            </button>
          )}
          {node.id !== startId && (
            <a className="ghost small-btn" href={hrefOf('explore', node.id)}>
              Start from here
            </a>
          )}
          {isApplicationId(node.id) && (
            <>
              <a className="ghost small-btn" href={hrefOf('case', node.id)}>
                Case file
              </a>
              <a className="ghost small-btn" href={hrefOf('timeline', node.id)}>
                Timeline
              </a>
              <a className="ghost small-btn" href={hrefOf('workflow', node.id)}>
                Workflow
              </a>
            </>
          )}
        </div>
        {nodeRun.status === 'loading' && <Pending lines={4} />}
        {props.length > 0 && (
          <dl className="props">
            {props.map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd className={v === null ? 'faint' : undefined}>{propText(v)}</dd>
              </div>
            ))}
          </dl>
        )}
      </Panel>

      {node.label === 'Employee' && <EmployeeContext id={node.id} onSelect={onSelect} />}
      {node.label === 'Document' && <DocumentContext id={node.id} />}
      {node.label === 'Case' && <CaseContext id={node.id} />}

      <section className="panel neighbours">
        <header className="panel-head">
          <div className="panel-title">
            <h2>Neighbours in the drawing</h2>
            {totals && (
              <p className="panel-note">
                {totals.total > totals.shown ? (
                  <>
                    Showing {num(totals.shown)} of {num(totals.total)}.{' '}
                    <button type="button" className="link" onClick={() => onExpand(Math.min(ALL_LIMIT, totals.total))}>
                      {totals.total > ALL_LIMIT ? `Show ${ALL_LIMIT}` : `Show all ${num(totals.total)}`}
                    </button>
                  </>
                ) : (
                  `All ${plural(totals.total, 'neighbour')} shown.`
                )}
              </p>
            )}
          </div>
        </header>
        {!neighbours.length && <Empty>{expanded ? 'No neighbours.' : 'Expand the node to list its neighbours.'}</Empty>}
        {neighbours.map(([key, items]) => (
          <div key={key} className="nb-group">
            <h3>
              <code>{key}</code> <span className="faint">{items.length}</span>
            </h3>
            <ul>
              {items.slice(0, 40).map((it) => {
                const n = state.nodes.get(it.id);
                return (
                  <li key={it.id}>
                    <button type="button" className="nb-item" onClick={() => onSelect(it.id)}>
                      <Glyph label={n?.label ?? 'Node'} />
                      <code>{it.id}</code>
                      <span className="nb-name">{n?.name}</span>
                    </button>
                  </li>
                );
              })}
              {items.length > 40 && <li className="faint small">+{items.length - 40} more in the drawing</li>}
            </ul>
          </div>
        ))}
      </section>
    </>
  );
}

interface EmployeeProfile {
  emp_id: string;
  name: string;
  role: string;
  title: string | null;
  dept_id: string;
  department: string;
  manager_id: string | null;
  manager_name: string | null;
  actions: number;
  decisions: number;
  holding_app_ids: string[] | null;
  overdue_app_ids: string[] | null;
  absences: { id: string; kind: string; starts_at: string; ends_at: string; covered_by: string | null }[] | null;
  case_ids: string[] | null;
}

interface EmployeeAction {
  action_id: string;
  at: string;
  kind: string;
  subject_id: string;
  step_code: string | null;
  decision_outcome: string | null;
}

function EmployeeContext({ id, onSelect }: { id: string; onSelect(id: string): void }) {
  const params = useMemo(() => ({ emp_id: id }), [id]);
  const profileRun = useNamedQuery<EmployeeProfile>('employee_profile', params);
  const actionsRun = useNamedQuery<EmployeeAction>('employee_actions', params);
  const p = first(profileRun);
  const recent = [...actionsRun.rows].reverse().slice(0, 8);
  return (
    <Panel title="Employee activity" runs={[profileRun as Run<unknown>, actionsRun as Run<unknown>]} note="What the graph records for this person.">
      {profileRun.status === 'loading' && <Pending lines={4} />}
      {p && (
        <dl className="mini-facts">
          <div>
            <dt>Role</dt>
            <dd>
              {p.title ?? words(p.role)} · {p.department}
            </dd>
          </div>
          {p.manager_id && (
            <div>
              <dt>Reports to</dt>
              <dd>
                <IdLink id={p.manager_id} name={p.manager_name} />
              </dd>
            </div>
          )}
          <div>
            <dt>Recorded</dt>
            <dd>
              {plural(p.actions, 'action')} · {plural(p.decisions, 'decision')}
            </dd>
          </div>
          <div>
            <dt>Holding</dt>
            <dd>
              {list(p.holding_app_ids).length ? <IdList ids={p.holding_app_ids} max={6} /> : <span className="faint">no open files</span>}
            </dd>
          </div>
          {list(p.overdue_app_ids).length > 0 && (
            <div>
              <dt>Overdue</dt>
              <dd>
                <strong className="alarm-text">{list(p.overdue_app_ids).length}</strong> <IdList ids={p.overdue_app_ids} max={6} />
              </dd>
            </div>
          )}
          {list(p.absences).length > 0 && (
            <div>
              <dt>Absences</dt>
              <dd>
                <ul className="plain">
                  {list(p.absences).map((a) => (
                    <li key={a.id}>
                      <button type="button" className="link" onClick={() => onSelect(a.id)}>
                        {a.id}
                      </button>
                      {words(a.kind)}, {when(a.starts_at, false)} – {when(a.ends_at, false)}
                      {a.covered_by ? (
                        <span className="muted"> · cover {a.covered_by}</span>
                      ) : (
                        <span className="alarm-text"> · no cover recorded</span>
                      )}
                    </li>
                  ))}
                </ul>
              </dd>
            </div>
          )}
          {list(p.case_ids).length > 0 && (
            <div>
              <dt>Cases</dt>
              <dd>
                <IdList ids={p.case_ids} />
              </dd>
            </div>
          )}
        </dl>
      )}
      {recent.length > 0 && (
        <>
          <h3 className="sub-h">Latest actions</h3>
          <ul className="act-list">
            {recent.map((a) => (
              <li key={a.action_id}>
                <span className="muted small">{when(a.at, false)}</span> {words(a.kind)}
                {a.step_code && <span className="faint"> · {words(a.step_code)}</span>}
                {a.decision_outcome && <span className={`outcome o-${a.decision_outcome}`}>{words(a.decision_outcome)}</span>} on{' '}
                <IdLink id={a.subject_id} />
              </li>
            ))}
          </ul>
          {actionsRun.rows.length > recent.length && (
            <p className="faint small">{plural(actionsRun.rows.length - recent.length, 'earlier action')} not shown.</p>
          )}
        </>
      )}
    </Panel>
  );
}

function DocumentContext({ id }: { id: string }) {
  const run = useNamedQuery<DocumentImpact>('document_impact', { doc_id: id });
  const rows = run.rows;
  const students = new Set(rows.map((r) => r.student_id));
  const paid = rows.reduce((t, r) => t + (r.disbursed_amount ?? 0), 0);
  return (
    <Panel title="Document impact" runs={[run as Run<unknown>]} note="Every application that uses this file, and what happened to it.">
      {run.status === 'loading' && <Pending lines={4} />}
      {run.status === 'ok' && !rows.length && <Empty>No application uses this document.</Empty>}
      {rows.length > 0 && (
        <>
          <p className="impact-line">
            {plural(rows.length, 'application')} · {plural(students.size, 'student')}
            {paid > 0 && (
              <>
                {' '}
                · <strong>{money(paid)}</strong> paid out
              </>
            )}
          </p>
          <ul className="impact">
            {rows.map((r) => (
              <li key={r.app_id}>
                <div className="impact-head">
                  <IdLink id={r.app_id} />
                  <StatusBadge status={r.status} />
                  {r.amount != null && <span className="muted">{money(r.amount)}</span>}
                </div>
                <div className="small">
                  {r.student_name} <span className="faint">({r.student_id})</span>
                  {r.uploaded_at && <span className="muted"> · uploaded {when(r.uploaded_at, false)}</span>}
                </div>
                <div className="small muted">
                  Verified by {list(r.verified_by_names).join(', ') || '—'}
                  {list(r.decision_outcomes).length > 0 && <> · decided {list(r.decision_outcomes).map((o) => words(o).toLowerCase()).join(', ')}</>}
                  {r.disbursed_amount != null && (
                    <>
                      {' '}
                      · {money(r.disbursed_amount)} paid {when(r.disbursed_at, false)}
                    </>
                  )}
                  {list(r.case_ids).length > 0 && <> · case {list(r.case_ids).join(', ')}</>}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}

interface CaseFileRow {
  case_id: string;
  name: string;
  kind: string;
  status: string;
  opened_at: string;
  closed_at: string | null;
  summary: string | null;
  raised_by_id: string | null;
  raised_by_name: string | null;
  concerns_ids: string[] | null;
  involves_ids: string[] | null;
  involves_names: string[] | null;
  actions: { id: string; at: string; kind: string; by_id: string | null; by_name: string | null; note: string | null }[] | null;
}

function CaseContext({ id }: { id: string }) {
  const run = useNamedQuery<CaseFileRow>('case_file', { case_id: id });
  const c = first(run);
  return (
    <Panel title="Case" runs={[run as Run<unknown>]}>
      {run.status === 'loading' && <Pending lines={4} />}
      {c && (
        <>
          <p>
            <StatusBadge status={c.status} /> {words(c.kind)} opened {when(c.opened_at, false)}
            {c.closed_at && <>, closed {when(c.closed_at, false)}</>}
          </p>
          {c.summary && <p className="case-summary">“{c.summary}”</p>}
          <dl className="mini-facts">
            <div>
              <dt>Raised by</dt>
              <dd>{c.raised_by_id ? <IdLink id={c.raised_by_id} name={c.raised_by_name} /> : '—'}</dd>
            </div>
            <div>
              <dt>Concerns</dt>
              <dd>
                <IdList ids={c.concerns_ids} />
              </dd>
            </div>
            <div>
              <dt>Involves</dt>
              <dd>
                <IdList ids={c.involves_ids} names={new Map(list(c.involves_ids).map((x, i) => [x, list(c.involves_names)[i]]))} />
              </dd>
            </div>
          </dl>
          {list(c.actions).length > 0 && (
            <>
              <h3 className="sub-h">Recorded on the case</h3>
              <ul className="act-list">
                {list(c.actions).map((a) => (
                  <li key={a.id}>
                    <span className="muted small">{when(a.at, false)}</span> {words(a.kind)} by {a.by_name ?? '—'}
                    {a.note && <span className="muted"> · “{a.note}”</span>}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {run.status === 'ok' && !c && <Empty>No case file for {id}.</Empty>}
    </Panel>
  );
}
