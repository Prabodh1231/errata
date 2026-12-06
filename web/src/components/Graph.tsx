// A small layered graph in SVG. Callers place nodes on a grid (col, row; both
// may be fractional) built from query rows; this draws them, routes the edges,
// and highlights the path through a node: everything upstream and downstream.
import { useEffect, useMemo, useState } from 'react';

export type Tone =
  | 'neutral'
  | 'fault'
  | 'stale'
  | 'ok'
  | 'muted'
  | 'staff'
  /** Workflow states: out of order, waiting, skipped (no record), not required. */
  | 'order'
  | 'wait'
  | 'missing'
  | 'ghost';

export interface GraphNode {
  id: string;
  col: number;
  row: number;
  label: string;
  lines?: string[];
  tone?: Tone;
  /** Full text for the tooltip (labels are truncated to the node width). */
  tooltip?: string;
}

export interface GraphEdge {
  from: string;
  to: string;
  label?: string;
  dashed?: boolean;
}

interface GraphProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  /** Accessible name of the drawing. */
  label: string;
  columns?: { col: number; label: string }[];
  rowLabels?: { row: number; label: string }[];
  nodeWidth?: number;
  /** Widths of particular columns (integer col -> px); others use nodeWidth. */
  colWidths?: Record<number, number>;
  colGap?: number;
  rowGap?: number;
  /** Left margin for row labels. */
  gutter?: number;
  /** Nodes lit when nothing is hovered, focused or pinned. */
  emphasis?: string[];
  /** A node to trace from, set from outside (e.g. a hovered table row). */
  focus?: string | null;
  edgeLabels?: 'always' | 'active' | 'never';
  onPick?: (id: string | null) => void;
  /** Called with the node under the pointer or keyboard focus. */
  onHover?: (id: string | null) => void;
}

const PAD_X = 9;
const LABEL_H = 15;
const LINE_H = 14;
const PAD_Y = 6;
const HEAD_H = 26;

interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
  cx: number;
  cy: number;
}

const nodeHeight = (n: GraphNode) => PAD_Y * 2 + LABEL_H + (n.lines?.length ?? 0) * LINE_H;

const FONT = '"Atkinson Hyperlegible Next Variable", system-ui, sans-serif';
let measurer: CanvasRenderingContext2D | null | undefined;

/** `text`, cut with an ellipsis to fit `width` px in the given weight and size. */
function clip(text: string, width: number, px: number, weight = 400): string {
  measurer ??= document.createElement('canvas').getContext('2d');
  if (!measurer) {
    const max = Math.floor(width / (px * 0.58));
    return text.length > max ? `${text.slice(0, Math.max(1, max - 1))}…` : text;
  }
  measurer.font = `${weight} ${px}px ${FONT}`;
  if (measurer.measureText(text).width <= width) return text;
  let lo = 0;
  let hi = text.length;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (measurer.measureText(`${text.slice(0, mid)}…`).width <= width) lo = mid;
    else hi = mid - 1;
  }
  return `${text.slice(0, Math.max(1, lo)).trimEnd()}…`;
}

function route(a: Box, b: Box): { d: string; mx: number; my: number; vertical?: boolean } {
  if (Math.abs(a.cx - b.cx) < 2) {
    const down = b.cy > a.cy;
    const y1 = down ? a.y + a.h : a.y;
    const y2 = down ? b.y - 2 : b.y + b.h + 2;
    return { d: `M${a.cx},${y1} L${b.cx},${y2}`, mx: a.cx, my: (y1 + y2) / 2, vertical: true };
  }
  const right = b.cx > a.cx;
  const x1 = right ? a.x + a.w : a.x;
  const x2 = right ? b.x - 2 : b.x + b.w + 2;
  const y1 = a.cy;
  const y2 = b.cy;
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  if (Math.abs(y1 - y2) < 1) return { d: `M${x1},${y1} L${x2},${y2}`, mx, my };
  const k = (x2 - x1) * 0.5;
  return { d: `M${x1},${y1} C${x1 + k},${y1} ${x2 - k},${y2} ${x2},${y2}`, mx, my };
}

function reach(start: string, adj: Map<string, string[]>): Set<string> {
  const seen = new Set<string>([start]);
  const stack = [start];
  while (stack.length) {
    for (const next of adj.get(stack.pop()!) ?? []) {
      if (!seen.has(next)) {
        seen.add(next);
        stack.push(next);
      }
    }
  }
  return seen;
}

export function Graph({
  nodes,
  edges,
  label,
  columns = [],
  rowLabels = [],
  nodeWidth = 150,
  colWidths,
  colGap = 48,
  rowGap = 18,
  gutter = 0,
  emphasis,
  focus = null,
  edgeLabels = 'active',
  onPick,
  onHover,
}: GraphProps) {
  const [hover, setHover] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string | null>(null);
  // Labels are fitted with canvas text metrics: measure again once the web font is in.
  const [fontsReady, setFontsReady] = useState(false);
  useEffect(() => {
    let live = true;
    document.fonts?.ready.then(() => live && setFontsReady(true));
    return () => {
      live = false;
    };
  }, []);

  const layout = useMemo(() => {
    const maxRow = Math.max(0, ...nodes.map((n) => Math.ceil(n.row)), ...rowLabels.map((r) => r.row));
    const rowH = Array.from({ length: maxRow + 1 }, () => LABEL_H + PAD_Y * 2);
    for (const n of nodes) if (Number.isInteger(n.row)) rowH[n.row] = Math.max(rowH[n.row], nodeHeight(n));
    const top: number[] = [];
    let y = columns.length ? HEAD_H : 4;
    for (let r = 0; r <= maxRow; r++) {
      top.push(y);
      y += rowH[r] + rowGap;
    }
    const center = (row: number) => {
      const lo = Math.floor(row);
      const hi = Math.ceil(row);
      const c = (r: number) => top[r] + rowH[r] / 2;
      return lo === hi ? c(lo) : c(lo) + (row - lo) * (c(hi) - c(lo));
    };
    const w = (col: number) => colWidths?.[col] ?? nodeWidth;
    const xInt = (col: number) => {
      let at = gutter;
      for (let k = 0; k < col; k++) at += w(k) + colGap;
      return at;
    };
    const x = (col: number) => {
      const lo = Math.floor(col);
      return lo === col ? xInt(col) : xInt(lo) + (col - lo) * (xInt(lo + 1) - xInt(lo));
    };
    const boxes = new Map<string, Box>();
    let width = 0;
    for (const n of nodes) {
      const h = nodeHeight(n);
      const cy = center(n.row);
      const bw = Number.isInteger(n.col) ? w(n.col) : nodeWidth;
      boxes.set(n.id, { x: x(n.col), y: cy - h / 2, w: bw, h, cx: x(n.col) + bw / 2, cy });
      width = Math.max(width, x(n.col) + bw);
    }
    for (const c of columns) width = Math.max(width, x(c.col) + w(c.col));
    return {
      boxes,
      center,
      x,
      width: Math.ceil(width + 2),
      height: Math.ceil(y - rowGap + 6),
    };
  }, [nodes, columns, rowLabels, nodeWidth, colWidths, colGap, rowGap, gutter]);

  const { out, inn } = useMemo(() => {
    const o = new Map<string, string[]>();
    const i = new Map<string, string[]>();
    for (const e of edges) {
      o.set(e.from, [...(o.get(e.from) ?? []), e.to]);
      i.set(e.to, [...(i.get(e.to) ?? []), e.from]);
    }
    return { out: o, inn: i };
  }, [edges]);

  const active = hover ?? pinned ?? focus;
  const lit = useMemo(() => {
    if (active && layout.boxes.has(active)) return new Set([...reach(active, out), ...reach(active, inn)]);
    if (emphasis?.length) return new Set(emphasis);
    return null;
  }, [active, emphasis, out, inn, layout.boxes]);

  const pick = (id: string | null) => {
    setPinned(id);
    onPick?.(id);
  };

  return (
    <div className="graph-scroll">
      <svg
        className={`graph${lit ? ' has-lit' : ''}`}
        data-fonts={fontsReady ? 'loaded' : 'pending'}
        width={layout.width}
        height={layout.height}
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        role="group"
        aria-label={label}
        onClick={() => pick(null)}
      >
        <defs>
          <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0.5 L7.5,4 L0,7.5 z" className="arrow-head" />
          </marker>
          <marker id="arrow-lit" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0.5 L7.5,4 L0,7.5 z" className="arrow-head lit" />
          </marker>
        </defs>

        {columns.map((c) => (
          <text key={`c${c.col}`} className="g-col" x={layout.x(c.col)} y={14}>
            {clip(c.label, (colWidths?.[c.col] ?? nodeWidth) + colGap - 8, 12, 600)}
          </text>
        ))}
        {gutter > 0 &&
          rowLabels.map((r) => (
            <text key={`r${r.row}`} className="g-row" x={gutter - 14} y={layout.center(r.row)} textAnchor="end" dominantBaseline="middle">
              {clip(r.label, gutter - 18, 12)}
            </text>
          ))}

        {edges.map((e, k) => {
          const a = layout.boxes.get(e.from);
          const b = layout.boxes.get(e.to);
          if (!a || !b) return null;
          const on = lit ? lit.has(e.from) && lit.has(e.to) : false;
          const { d, mx, my, vertical } = route(a, b);
          const showLabel = e.label && edgeLabels !== 'never' && (edgeLabels === 'always' || on);
          return (
            <g key={`e${k}`} className={`g-edge${on ? ' lit' : ''}${e.dashed ? ' dashed' : ''}`}>
              <path d={d} markerEnd={`url(#${on ? 'arrow-lit' : 'arrow'})`} />
              {showLabel && (
                <text
                  x={vertical ? mx + 7 : mx}
                  y={vertical ? my + 4 : my - 5}
                  textAnchor={vertical ? 'start' : 'middle'}
                  className="g-edge-label"
                >
                  {e.label}
                </text>
              )}
            </g>
          );
        })}

        {nodes.map((n) => {
          const b = layout.boxes.get(n.id)!;
          const on = lit?.has(n.id) ?? false;
          const text = [n.label, ...(n.lines ?? [])].join(', ');
          return (
            <g
              key={n.id}
              className={`g-node t-${n.tone ?? 'neutral'}${on ? ' lit' : ''}${pinned === n.id ? ' pinned' : ''}`}
              transform={`translate(${b.x},${b.y})`}
              tabIndex={0}
              role="button"
              aria-pressed={pinned === n.id}
              aria-label={n.tooltip ?? text}
              onMouseEnter={() => {
                setHover(n.id);
                onHover?.(n.id);
              }}
              onMouseLeave={() => {
                setHover(null);
                onHover?.(null);
              }}
              onFocus={() => {
                setHover(n.id);
                onHover?.(n.id);
              }}
              onBlur={() => {
                setHover(null);
                onHover?.(null);
              }}
              onClick={(ev) => {
                ev.stopPropagation();
                pick(pinned === n.id ? null : n.id);
              }}
              onKeyDown={(ev) => {
                if (ev.key === 'Enter' || ev.key === ' ') {
                  ev.preventDefault();
                  pick(pinned === n.id ? null : n.id);
                } else if (ev.key === 'Escape') pick(null);
              }}
            >
              <title>{n.tooltip ?? text}</title>
              <rect className="g-base" width={b.w} height={b.h} rx={6} />
              <rect width={b.w} height={b.h} rx={6} />
              <text x={PAD_X} y={PAD_Y + 12} className="g-label">
                {clip(n.label, b.w - PAD_X * 2, 12.5, 650)}
              </text>
              {n.lines?.map((line, k) => (
                <text key={k} x={PAD_X} y={PAD_Y + 12 + LABEL_H - 1 + k * LINE_H} className="g-line">
                  {clip(line, b.w - PAD_X * 2, 11.5)}
                </text>
              ))}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
