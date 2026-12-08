// Case file: the application, the rule-based findings with the evidence they rest on,
// the focused drawing of its neighbourhood, and what to ask Claude through MCP.
import { useMemo, useState } from 'react';
import { AppHeader, UnknownApp } from '../components/AppHeader.tsx';
import { CopyButton, Empty, Glyph, IdLink, Pending, SeverityBadge } from '../components/Bits.tsx';
import { ForceGraph, type FLink, type FNode, type Lanes } from '../components/ForceGraph.tsx';
import { Panel } from '../components/Panel.tsx';
import { first, useNamedQuery } from '../lib/explorer.ts';
import { list, plural, when } from '../lib/format.ts';
import { hrefForId, hrefOf } from '../lib/route.ts';
import type { ApplicationSummary, Finding, GraphEdgeRow } from '../lib/rows.ts';
import { LABEL_ORDER, labelOfId, labelStyle, SEVERITY_ORDER, SEVERITY_WORDS } from '../lib/vocab.ts';

/** Columns of the focused drawing, left to right: who, what happened, the file, what it rests on, the rules. */
const LANE_X: Record<string, number> = {
  Department: 0,
  Absence: 0,
  Student: 0.2,
  Employee: 0.2,
  Action: 0.42,
  Application: 0.63,
  Case: 0.63,
  Organization: 0.63,
  Document: 0.82,
  Decision: 0.82,
  WorkflowStep: 1,
  Workflow: 1,
  Policy: 1,
};

const LANE_LABELS = [
  { x: 0.1, label: 'Who' },
  { x: 0.42, label: 'Actions, in order' },
  { x: 0.63, label: 'File and cases' },
  { x: 0.82, label: 'Evidence' },
  { x: 1, label: 'Steps and rules' },
];

const findingIds = (f: Finding) => [...list(f.evidence_ids), ...list(f.employee_ids), ...(f.policy_id ? [f.policy_id] : [])];
const uniq = <T,>(xs: T[]) => [...new Set(xs)];

export function CaseFile({ appId }: { appId: string }) {
  const params = useMemo(() => ({ app_id: appId }), [appId]);
  const summaryRun = useNamedQuery<ApplicationSummary>('application_summary', params);
  const findingsRun = useNamedQuery<Finding>('findings', params);
  const graphRun = useNamedQuery<GraphEdgeRow>('application_graph', params);
  const summary = first(summaryRun);

  const [activeFinding, setActiveFinding] = useState<number | null>(null);
  const [hoverIds, setHoverIds] = useState<string[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  // Nodes and links of the drawing, from the edge rows.
  const { nodes, links, names, actionOrder } = useMemo(() => {
    const byId = new Map<string, FNode>();
    const ls: FLink[] = [];
    const seen = new Set<string>();
    for (const r of graphRun.rows) {
      if (!byId.has(r.from_id)) byId.set(r.from_id, { id: r.from_id, label: r.from_label, name: r.from_name });
      if (!byId.has(r.to_id)) byId.set(r.to_id, { id: r.to_id, label: r.to_label, name: r.to_name });
      const key = `${r.from_id}|${r.rel_type}|${r.to_id}`;
      if (!seen.has(key)) {
        seen.add(key);
        ls.push({ source: r.from_id, target: r.to_id, type: r.rel_type });
      }
    }
    // Actions top to bottom in the order of their NEXT_ACTION chain.
    const next = new Map<string, string>();
    const hasPrev = new Set<string>();
    for (const l of ls) {
      if (l.type === 'NEXT_ACTION') {
        next.set(l.source, l.target);
        hasPrev.add(l.target);
      }
    }
    const actions = [...byId.values()].filter((n) => n.label === 'Action').map((n) => n.id).sort();
    const order: string[] = [];
    for (const start of actions.filter((a) => !hasPrev.has(a))) {
      for (let a: string | undefined = start; a && !order.includes(a); a = next.get(a)) order.push(a);
    }
    for (const a of actions) if (!order.includes(a)) order.push(a);
    const nm = new Map<string, string>();
    for (const n of byId.values()) if (n.name) nm.set(n.id, n.name);
    return { nodes: [...byId.values()], links: ls, names: nm, actionOrder: order };
  }, [graphRun.rows]);

  const inDrawing = useMemo(() => new Set(nodes.map((n) => n.id)), [nodes]);

  // Lanes: a column per kind of node; actions top to bottom in order, steps by seq, and every
  // other node slotted in its column by the average height of what it links to (fewer crossings).
  const lanes = useMemo<Lanes>(() => {
    const seqOf = (id: string) => Number(/-(\d+)$/.exec(id)?.[1] ?? 0);
    const steps = nodes.filter((n) => n.label === 'WorkflowStep');
    const maxSeq = Math.max(1, ...steps.map((n) => seqOf(n.id)));
    const fixed = new Map<string, number>();
    actionOrder.forEach((id, i) => fixed.set(id, (i + 0.5) / Math.max(1, actionOrder.length)));
    for (const n of steps) fixed.set(n.id, (seqOf(n.id) - 0.5) / maxSeq);
    fixed.set(appId, 0.5);
    const adj = new Map<string, string[]>();
    for (const l of links) {
      adj.set(l.source, [...(adj.get(l.source) ?? []), l.target]);
      adj.set(l.target, [...(adj.get(l.target) ?? []), l.source]);
    }
    const centre = (id: string) => {
      const ys = (adj.get(id) ?? []).map((o) => fixed.get(o)).filter((y): y is number => y != null);
      return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0.5;
    };
    const byLane = new Map<number, FNode[]>();
    for (const n of nodes) {
      if (fixed.has(n.id)) continue;
      const x = LANE_X[n.label] ?? 0.5;
      byLane.set(x, [...(byLane.get(x) ?? []), n]);
    }
    const slot = new Map<string, number>();
    for (const [x, group] of byLane) {
      const sorted = [...group].sort((a, b) => centre(a.id) - centre(b.id) || a.id.localeCompare(b.id));
      // The application's own column keeps its middle free for the application.
      const shareApp = x === LANE_X.Application;
      sorted.forEach((n, i) => {
        const y = (i + 0.5) / sorted.length;
        slot.set(n.id, shareApp ? (y < 0.5 ? y * 0.7 : 0.65 + (y - 0.5) * 0.7) : y);
      });
    }
    const tallest = Math.max(actionOrder.length, maxSeq, ...[...byLane.values()].map((g) => g.length));
    return {
      width: 740,
      height: Math.min(1200, Math.max(600, tallest * 60)),
      labels: LANE_LABELS,
      x: (n) => LANE_X[n.label] ?? null,
      y: (n) => fixed.get(n.id) ?? slot.get(n.id) ?? null,
    };
  }, [nodes, links, actionOrder, appId]);

  const findings = findingsRun.rows;
  const citedBy = useMemo(() => {
    const m = new Map<string, Finding[]>();
    for (const f of findings) for (const id of uniq(findingIds(f))) m.set(id, [...(m.get(id) ?? []), f]);
    return m;
  }, [findings]);

  const highlight = useMemo(() => {
    const ids = hoverIds ?? (activeFinding != null && findings[activeFinding] ? findingIds(findings[activeFinding]) : null);
    if (!ids) return null;
    const lit = ids.filter((id) => inDrawing.has(id));
    return lit.length ? new Set(lit) : null;
  }, [hoverIds, activeFinding, findings, inDrawing]);

  const caption = (n: FNode) => {
    if (n.label === 'Application') return n.id;
    const text = (n.name ?? n.id).replace(` · ${appId}`, '');
    return text;
  };

  if (summaryRun.status === 'ok' && !summary) return <UnknownApp appId={appId} />;

  const selectedNode = selected ? nodes.find((n) => n.id === selected) : undefined;
  const legendLabels = LABEL_ORDER.filter((l) => nodes.some((n) => n.label === l));

  return (
    <div className="screen case-screen">
      <AppHeader appId={appId} run={summaryRun} screen="case" />

      <div className="case-grid">
        <Panel
          className="findings-panel"
          title="Rule-based findings from the graph"
          runs={[findingsRun]}
          note="Each finding is a rule the findings query checks against recorded actions, decisions and policies. They are leads for review, not proof of misconduct. Hover or select one to see its evidence in the drawing."
        >
          {findingsRun.status === 'loading' && <Pending lines={5} />}
          {findingsRun.status === 'ok' && !findings.length && (
            <Empty>No rule flagged {appId}. Its recorded actions follow the workflow, in order and on time.</Empty>
          )}
          {findingsRun.status === 'ok' && findings.length > 0 && (
            <>
              <p className="finding-counts">
                {SEVERITY_ORDER.map((sev) => {
                  const n = findings.filter((f) => f.severity === sev).length;
                  return n ? (
                    <span key={sev} className={`count sev-text-${sev}`}>
                      {n} {SEVERITY_WORDS[sev].label.toLowerCase()}
                    </span>
                  ) : null;
                })}
              </p>
              {SEVERITY_ORDER.map((sev) => {
                const group = findings.map((f, i) => ({ f, i })).filter(({ f }) => f.severity === sev);
                if (!group.length) return null;
                return (
                  <section key={sev} className={`finding-group g-${sev}`} aria-label={SEVERITY_WORDS[sev].heading}>
                    <h3>
                      {SEVERITY_WORDS[sev].heading}
                      <span className="muted"> · {SEVERITY_WORDS[sev].hint}</span>
                    </h3>
                    <ol className="findings">
                      {group.map(({ f, i }) => (
                        <FindingCard
                          key={`${f.code}-${i}`}
                          finding={f}
                          active={activeFinding === i}
                          names={names}
                          inDrawing={inDrawing}
                          onToggle={() => setActiveFinding(activeFinding === i ? null : i)}
                          onHoverIds={setHoverIds}
                          onPick={(id) => {
                            setSelected(id);
                            setActiveFinding(i);
                          }}
                        />
                      ))}
                    </ol>
                  </section>
                );
              })}
            </>
          )}
        </Panel>

        <Panel
          className="drawing-panel"
          title="Focused drawing"
          runs={[graphRun]}
          note={
            <>
              {appId}'s neighbourhood: who acted, what they recorded, the documents, decisions, rules and cases around it.
              Drag to rearrange, Ctrl + scroll to zoom, click a node for details.
            </>
          }
          actions={
            <a className="ghost small-btn" href={hrefOf('explore', appId)}>
              Open in explorer
            </a>
          }
        >
          {graphRun.status === 'loading' && <div className="drawing-pending">Drawing the neighbourhood…</div>}
          {graphRun.status === 'ok' && !nodes.length && <Empty>The graph has no neighbourhood for {appId}.</Empty>}
          {graphRun.status === 'ok' && nodes.length > 0 && (
            <>
              <ForceGraph
                nodes={nodes}
                links={links}
                height={540}
                label={`Neighbourhood of ${appId}: ${nodes.length} nodes, ${links.length} relationships`}
                lanes={lanes}
                wheel="modifier"
                root={appId}
                selected={selected}
                highlight={highlight}
                caption={caption}
                onSelect={setSelected}
              />
              <div className="drawing-foot">
                <ul className="legend" aria-label="Legend">
                  {legendLabels.map((l) => (
                    <li key={l}>
                      <Glyph label={l} /> {labelStyle(l).label}
                    </li>
                  ))}
                  <li className="legend-evidence">
                    <span className="halo-key" aria-hidden="true" /> evidence of the selected finding
                  </li>
                </ul>
                {selectedNode ? (
                  <div className="node-card" aria-live="polite">
                    <div>
                      <Glyph label={selectedNode.label} size={14} />{' '}
                      <strong>{labelStyle(selectedNode.label).label}</strong> <code>{selectedNode.id}</code>
                      {selectedNode.name && <span className="muted"> · {selectedNode.name}</span>}
                    </div>
                    <div className="node-card-links">
                      {citedBy.get(selectedNode.id)?.length ? (
                        <span className="muted small">
                          Cited by {uniq(citedBy.get(selectedNode.id)!.map((f) => f.title)).join(', ')}.
                        </span>
                      ) : (
                        <span className="muted small">Not cited by a finding.</span>
                      )}
                      <a href={hrefForId(selectedNode.id)}>
                        {labelOfId(selectedNode.id) === 'Application' && selectedNode.id !== appId ? 'Open its case file' : 'Open in explorer'} →
                      </a>
                    </div>
                  </div>
                ) : (
                  <p className="muted small">
                    {nodes.length} nodes and {links.length} relationships from <code>application_graph</code>.
                  </p>
                )}
              </div>
            </>
          )}
        </Panel>
      </div>

      <div className="grid-2">
        <Panel
          title="Evidence"
          runs={[graphRun, findingsRun]}
          note="Every node in the drawing, grouped by kind. Cited nodes are the ones a finding rests on."
        >
          {graphRun.status === 'loading' && <Pending lines={6} />}
          {graphRun.status === 'ok' && (
            <EvidenceList nodes={nodes} citedBy={citedBy} appId={appId} onHover={(id) => setHoverIds(id ? [id] : null)} />
          )}
        </Panel>
        <AskClaude appId={appId} summary={summary} findings={findings} />
      </div>
    </div>
  );
}

function FindingCard({
  finding: f,
  active,
  names,
  inDrawing,
  onToggle,
  onHoverIds,
  onPick,
}: {
  finding: Finding;
  active: boolean;
  names: Map<string, string>;
  inDrawing: Set<string>;
  onToggle(): void;
  onHoverIds(ids: string[] | null): void;
  onPick(id: string): void;
}) {
  const evidence = uniq(list(f.evidence_ids));
  const people = uniq(list(f.employee_ids)).filter((id) => !evidence.includes(id));
  const all = findingIds(f);
  return (
    <li
      className={`finding sev-${f.severity}${active ? ' active' : ''}`}
      onMouseEnter={() => onHoverIds(all)}
      onMouseLeave={() => onHoverIds(null)}
    >
      <button type="button" className="finding-head" aria-pressed={active} onClick={onToggle}>
        <SeverityBadge severity={f.severity} />
        <span className="finding-title">{f.title}</span>
        {f.at && <span className="finding-at">{when(f.at, false)}</span>}
      </button>
      <p className="finding-detail">{f.detail}</p>
      <div className="evidence-chips" aria-label="Evidence">
        {[...evidence, ...people].map((id) => (
          <EvidenceChip key={id} id={id} name={names.get(id)} drawn={inDrawing.has(id)} onHover={onHoverIds} onPick={onPick} />
        ))}
        {f.policy_id && !evidence.includes(f.policy_id) && (
          <EvidenceChip id={f.policy_id} name={names.get(f.policy_id)} drawn={inDrawing.has(f.policy_id)} onHover={onHoverIds} onPick={onPick} />
        )}
      </div>
      <p className="finding-code">
        <code>{f.code}</code>
      </p>
    </li>
  );
}

function EvidenceChip({
  id,
  name,
  drawn,
  onHover,
  onPick,
}: {
  id: string;
  name?: string;
  drawn: boolean;
  onHover(ids: string[] | null): void;
  onPick(id: string): void;
}) {
  const label = labelOfId(id);
  const title = `${labelStyle(label).label} ${id}${name ? ` · ${name}` : ''}`;
  if (!drawn) {
    return (
      <a className="ev-chip off" href={hrefForId(id)} title={`${title} (not in the drawing; opens the explorer)`}>
        <Glyph label={label} size={10} />
        <span className="ev-id">{id}</span>
        {name && <span className="ev-name">{name}</span>}
      </a>
    );
  }
  return (
    <button
      type="button"
      className="ev-chip"
      title={`${title}: highlight in the drawing`}
      onMouseEnter={(e) => {
        e.stopPropagation();
        onHover([id]);
      }}
      onMouseLeave={() => onHover(null)}
      onFocus={() => onHover([id])}
      onBlur={() => onHover(null)}
      onClick={() => onPick(id)}
    >
      <Glyph label={label} size={10} />
      <span className="ev-id">{id}</span>
      {name && <span className="ev-name">{name}</span>}
    </button>
  );
}

function EvidenceList({
  nodes,
  citedBy,
  appId,
  onHover,
}: {
  nodes: FNode[];
  citedBy: Map<string, Finding[]>;
  appId: string;
  onHover(id: string | null): void;
}) {
  const groups = LABEL_ORDER.map((l) => ({
    label: l,
    items: nodes
      .filter((n) => n.label === l)
      .sort((a, b) => (citedBy.get(b.id)?.length ?? 0) - (citedBy.get(a.id)?.length ?? 0) || a.id.localeCompare(b.id)),
  })).filter((g) => g.items.length);
  if (!groups.length) return <Empty>No evidence nodes.</Empty>;
  return (
    <div className="evidence-list">
      {groups.map((g) => (
        <section key={g.label}>
          <h3>
            <Glyph label={g.label} /> {labelStyle(g.label).plural} <span className="faint">{g.items.length}</span>
          </h3>
          <ul>
            {g.items.map((n) => {
              const cites = citedBy.get(n.id) ?? [];
              return (
                <li key={n.id} onMouseEnter={() => onHover(n.id)} onMouseLeave={() => onHover(null)}>
                  <IdLink id={n.id} to={n.id === appId ? hrefOf('explore', n.id) : undefined} />
                  <span className="ev-row-name">{(n.name ?? '').replace(` · ${appId}`, '')}</span>
                  {cites.length > 0 && (
                    <span className="cited" title={uniq(cites.map((f) => f.title)).join(', ')}>
                      cited by {plural(uniq(cites.map((f) => f.code)).length, 'finding')}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}

const TOOLS = [
  'investigate_application',
  'find_bottlenecks',
  'detect_patterns',
  'trace_document_impact',
  'employee_activity',
  'case_file',
  'search_entities',
];

const MCP_CONFIG = `{
  "mcpServers": {
    "tracegraph": {
      "command": "python",
      "args": ["-m", "tracegraph.mcp_server", "--store", "./data/kvu_2026.rl"]
    }
  }
}`;

function AskClaude({ appId, summary, findings }: { appId: string; summary?: ApplicationSummary; findings: Finding[] }) {
  const codes = new Set(findings.map((f) => f.code));
  const doc = findings
    .filter((f) => f.code === 'SHARED_DOCUMENT')
    .flatMap((f) => list(f.evidence_ids))
    .find((id) => id.startsWith('DOC-'));
  const open = summary ? summary.closed_at == null : false;
  const questions = [
    open
      ? `Why is ${appId} delayed? Cite the node ids for each fact.`
      : `Investigate ${appId}: what was recorded, what has no record, and which rules does it not meet?`,
    summary?.holder_id && summary.holder_name
      ? `What else is ${summary.holder_name} (${summary.holder_id}) holding, and was cover recorded during their absences?`
      : null,
    list(summary?.case_ids)[0] ? `Summarise ${list(summary?.case_ids)[0]}: who raised it, what it concerns, and what has been recorded since.` : null,
    doc ? `Trace the impact of ${doc}: which applications and students used it, who verified it, and how much was paid?` : null,
    codes.has('TWO_PERSON_RULE') || codes.has('APPROVER_DISBURSED')
      ? 'Which refunds above ₹50,000 were approved and paid out by the same person, and what was the total?'
      : null,
    codes.has('OUT_OF_ORDER') || codes.has('CONFLICTING_DECISIONS')
      ? 'Are there other applications where the decision was recorded before the documents were verified?'
      : null,
    'Which employees hold the most overdue files, and is there a pattern behind it?',
  ].filter((q): q is string => !!q);

  return (
    <section className="panel ask-claude">
      <header className="panel-head">
        <div className="panel-title">
          <h2>Ask Claude (MCP)</h2>
          <p className="panel-note">
            This page has no chat box and calls no AI. To ask in plain language, use Claude Code or Claude Desktop with
            TraceGraph's read-only MCP server: Claude runs the same named queries on the same sealed store and cites node
            ids you can open here.
          </p>
        </div>
      </header>
      <ol className="questions">
        {questions.map((q) => (
          <li key={q}>
            <span className="q-text">{q}</span>
            <CopyButton text={q} />
          </li>
        ))}
      </ol>
      <details className="connect">
        <summary>How to connect</summary>
        <ol className="connect-steps">
          <li>
            <strong>Claude Code:</strong> open the repository folder. Its <code>.mcp.json</code> registers the{' '}
            <code>tracegraph</code> server and the stock <code>relate serve --mcp</code> server, both read-only.
          </li>
          <li>
            <strong>Claude Desktop:</strong> add this to its config, run from the repository folder:
            <div className="code-block">
              <pre>{MCP_CONFIG}</pre>
              <CopyButton text={MCP_CONFIG} label="Copy config" />
            </div>
          </li>
          <li>
            Tools: {TOOLS.map((t, i) => (
              <span key={t}>
                <code>{t}</code>
                {i < TOOLS.length - 1 ? ', ' : '.'}
              </span>
            ))}{' '}
            Every answer carries the caveat that deviations are leads for review, not proof.
          </li>
        </ol>
      </details>
    </section>
  );
}
