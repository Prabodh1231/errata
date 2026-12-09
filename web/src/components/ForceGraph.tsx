// An interactive force-directed graph in SVG (d3-force for the physics, React for the drawing).
//
// Drag a node to move it (it stays where you drop it), drag the background to pan,
// scroll to zoom (or Ctrl + scroll where the page itself scrolls), click to select,
// double-click to expand. Keyboard: Tab to a node, Enter selects, E expands.
// Positions survive data changes, so expanding a node grows the drawing around it.
// Captions are placed so they do not overlap: each tries eight spots around its node
// (below first), and one that cannot find room is left out until its node is in focus.
import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from 'd3-force';
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import { labelStyle, shapeD } from '../lib/vocab.ts';


export interface FNode {
  id: string;
  label: string;
  name: string | null;
}

export interface FLink {
  source: string;
  target: string;
  type: string;
}

interface SimNode extends SimulationNodeDatum {
  id: string;
  label: string;
  name: string | null;
  r: number;
  /** Index of the caption spot last used, kept so captions do not jump between frames. */
  cap?: number;
}

interface SimLink extends SimulationLinkDatum<SimNode> {
  source: SimNode;
  target: SimNode;
  type: string;
  key: string;
  /** Offset for parallel edges between the same two nodes (0 = straight). */
  bend: number;
}

export interface Lanes {
  /** Column of a node as a fraction of the drawing width (0..1), or null to float. */
  x(n: FNode): number | null;
  /** Row of a node as a fraction of the height (0..1), or null to float. */
  y?(n: FNode): number | null;
  width: number;
  height: number;
  /** Column headings, drawn above the columns at x (fraction of width). */
  labels?: { x: number; label: string }[];
}

interface ForceGraphProps {
  nodes: FNode[];
  links: FLink[];
  /** Accessible name of the drawing. */
  label: string;
  height: number;
  selected?: string | null;
  /** Nodes to light up (e.g. a finding's evidence); others dim. */
  highlight?: ReadonlySet<string> | null;
  /** The node the drawing is about (double ring). */
  root?: string | null;
  /** Hidden neighbour counts, drawn as "+N" on the node. */
  more?: ReadonlyMap<string, number>;
  expanded?: ReadonlySet<string>;
  lanes?: Lanes;
  /** 'always' zooms on every wheel event; 'modifier' needs Ctrl/⌘ (the page scrolls otherwise). */
  wheel?: 'always' | 'modifier';
  /** Caption text for a node (defaults to its name). */
  caption?(n: FNode): string;
  onSelect?(id: string | null): void;
  onExpand?(id: string): void;
  onHover?(id: string | null): void;
}

interface View {
  k: number;
  x: number;
  y: number;
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const MAX_CAPTION = 26;

function fitView(nodes: SimNode[], w: number, h: number, maxK = 1.5, headroom = 0): View {
  if (!nodes.length || !w || !h) return { k: 1, x: w / 2, y: h / 2 };
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  for (const n of nodes) {
    x0 = Math.min(x0, (n.x ?? 0) - n.r - 40);
    x1 = Math.max(x1, (n.x ?? 0) + n.r + 40);
    y0 = Math.min(y0, (n.y ?? 0) - n.r - 8 - headroom);
    y1 = Math.max(y1, (n.y ?? 0) + n.r + 22);
  }
  const pad = 24;
  const k = clamp(Math.min((w - pad * 2) / (x1 - x0), (h - pad * 2) / (y1 - y0)), 0.15, maxK);
  return { k, x: w / 2 - k * ((x0 + x1) / 2), y: h / 2 - k * ((y0 + y1) / 2) };
}

// ---- caption placement ----

const CAPTION_PX = 10.5;

interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

interface Spot {
  /** Text anchor point and baseline, relative to the node centre. */
  x: number;
  y: number;
  anchor: 'start' | 'middle' | 'end';
}

let measureCtx: CanvasRenderingContext2D | null | undefined;
const captionWidths = new Map<string, number>();

/** Width of a caption at CAPTION_PX, measured once the web font is in (estimated before). */
function captionWidth(text: string, bold: boolean): number {
  const key = `${bold ? 'b' : 'r'}${text}`;
  const known = captionWidths.get(key);
  if (known != null) return known;
  if (measureCtx === undefined) measureCtx = typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d');
  let w = text.length * CAPTION_PX * 0.56;
  if (measureCtx) {
    measureCtx.font = `${bold ? 700 : 500} ${CAPTION_PX}px 'Atkinson Hyperlegible Next Variable', system-ui, sans-serif`;
    w = measureCtx.measureText(text).width;
    if (document.fonts?.status === 'loaded') captionWidths.set(key, w);
  }
  return w;
}

/** The eight spots a caption may take, in order of preference. */
function spots(r: number, fs: number): Spot[] {
  const gap = 3;
  const below = r + gap + fs * 0.8;
  const above = -(r + gap + fs * 0.25);
  const side = r + gap + 1;
  const mid = fs * 0.3;
  return [
    { x: 0, y: below, anchor: 'middle' },
    { x: side, y: mid, anchor: 'start' },
    { x: 0, y: above, anchor: 'middle' },
    { x: -side, y: mid, anchor: 'end' },
    { x: -r, y: below, anchor: 'start' },
    { x: r, y: below, anchor: 'end' },
    { x: -r, y: above, anchor: 'start' },
    { x: r, y: above, anchor: 'end' },
  ];
}

function spotBox(cx: number, cy: number, s: Spot, w: number, fs: number): Box {
  const left = cx + s.x - (s.anchor === 'middle' ? w / 2 : s.anchor === 'end' ? w : 0);
  const base = cy + s.y;
  return { x0: left - 1.5, y0: base - fs * 0.82, x1: left + w + 1.5, y1: base + fs * 0.28 };
}

const area = (b: Box) => Math.max(0, b.x1 - b.x0) * Math.max(0, b.y1 - b.y0);
const overlap = (a: Box, b: Box) =>
  Math.max(0, Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0)) * Math.max(0, Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0));

/** A uniform grid of boxes, so each candidate spot is checked against its neighbours only. */
class BoxGrid {
  private cells = new Map<string, Box[]>();
  private cell: number;
  constructor(cell: number) {
    this.cell = cell;
  }
  private each(b: Box, fn: (key: string) => void) {
    const i0 = Math.floor(b.x0 / this.cell);
    const i1 = Math.floor(b.x1 / this.cell);
    const j0 = Math.floor(b.y0 / this.cell);
    const j1 = Math.floor(b.y1 / this.cell);
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) fn(`${i},${j}`);
  }
  add(b: Box) {
    this.each(b, (k) => {
      const list = this.cells.get(k);
      if (list) list.push(b);
      else this.cells.set(k, [b]);
    });
  }
  /** Total area of `b` covered by boxes already in the grid. */
  covered(b: Box): number {
    const seen = new Set<Box>();
    let sum = 0;
    this.each(b, (k) => {
      for (const o of this.cells.get(k) ?? []) {
        if (seen.has(o)) continue;
        seen.add(o);
        sum += overlap(b, o);
      }
    });
    return sum;
  }
}

interface CaptionItem {
  n: SimNode;
  text: string;
  /** Root, selected or lit: always shown, and placed first. */
  force: boolean;
}

/**
 * Place captions (given in priority order) so they avoid each other, every node, the
 * "+N" badges, the lane headings and the edge of the frame. Returns a spot per node id,
 * or null where no spot is clear enough and the caption is not forced.
 */
function placeCaptions(items: CaptionItem[], all: SimNode[], obstacles: Box[], fs: number, frame: Box | null) {
  const grid = new BoxGrid(Math.max(36, fs * 4));
  for (const n of all) {
    const x = n.x ?? 0;
    const y = n.y ?? 0;
    grid.add({ x0: x - n.r - 2, y0: y - n.r - 2, x1: x + n.r + 2, y1: y + n.r + 2 });
  }
  for (const b of obstacles) grid.add(b);
  const out = new Map<string, Spot | null>();
  for (const { n, text, force } of items) {
    const x = n.x ?? 0;
    const y = n.y ?? 0;
    const options = spots(n.r, fs);
    const w = (captionWidth(text, force) * fs) / CAPTION_PX;
    const offscreen = frame && (x < frame.x0 - 60 || x > frame.x1 + 60 || y < frame.y0 - 30 || y > frame.y1 + 30);
    if (offscreen) {
      out.set(n.id, options[0]);
      continue;
    }
    const all8 = options.map((_, i) => i);
    const order = n.cap != null ? [n.cap, ...all8.filter((i) => i !== n.cap)] : all8;
    let best = -1;
    let bestScore = Infinity;
    let bestBox: Box | null = null;
    for (const i of order) {
      const b = spotBox(x, y, options[i], w, fs);
      const outside = frame ? area(b) - overlap(b, frame) : 0;
      const score = grid.covered(b) + outside * 2;
      if (score < bestScore) {
        best = i;
        bestScore = score;
        bestBox = b;
      }
      if (score < 0.5) break;
    }
    if (!bestBox || (!force && bestScore > area(bestBox) * 0.12)) {
      out.set(n.id, null);
      continue;
    }
    grid.add(bestBox);
    n.cap = best;
    out.set(n.id, options[best]);
  }
  return out;
}

/** Point where a link should end: the target's edge, not its centre. */
function trim(sx: number, sy: number, tx: number, ty: number, r: number) {
  const dx = tx - sx;
  const dy = ty - sy;
  const d = Math.hypot(dx, dy) || 1;
  return { x: tx - (dx / d) * r, y: ty - (dy / d) * r };
}

export function ForceGraph({
  nodes,
  links,
  label,
  height,
  selected = null,
  highlight = null,
  root = null,
  more,
  expanded,
  lanes,
  wheel = 'always',
  caption,
  onSelect,
  onExpand,
  onHover,
}: ForceGraphProps) {
  const wrap = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const sim = useRef<Simulation<SimNode, SimLink> | null>(null);
  const simNodes = useRef(new Map<string, SimNode>());
  // The simulation mutates these objects in place; the arrays are state so render never reads refs.
  const [simList, setSimList] = useState<SimNode[]>([]);
  const [simLinks, setSimLinks] = useState<SimLink[]>([]);
  const [, setFrame] = useState(0);
  const [width, setWidth] = useState(0);
  const [view, setView] = useState<View>({ k: 1, x: 0, y: 0 });
  const [hover, setHover] = useState<string | null>(null);
  const userMoved = useRef(false);
  const fitPending = useRef(true);
  const raf = useRef(0);
  const size = useRef({ w: 0, h: height });
  const lanesRef = useRef(lanes);
  const markerId = useId().replace(/:/g, '');

  useLayoutEffect(() => {
    lanesRef.current = lanes;
    size.current.h = height;
  });

  const maxZoom = () => (lanesRef.current ? 1.25 : 1.35);
  const fitAgainAtEnd = useRef(false);
  const easeTimer = useRef(0);
  const [easing, setEasing] = useState(false);
  const fitNow = (ease = false) => {
    const s = sim.current;
    if (!s || !size.current.w) return;
    fitPending.current = false;
    if (ease) {
      setEasing(true);
      window.clearTimeout(easeTimer.current);
      easeTimer.current = window.setTimeout(() => setEasing(false), 480);
    }
    setView(fitView(s.nodes(), size.current.w, size.current.h, maxZoom(), lanesRef.current?.labels ? 34 : 0));
  };

  // ---- size ----
  useLayoutEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const measure = () => {
      size.current.w = el.clientWidth;
      setWidth(el.clientWidth);
      if (!userMoved.current) fitNow();
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
    // fitNow reads refs only.
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- simulation ----
  useEffect(() => {
    const s = forceSimulation<SimNode, SimLink>([])
      .force('charge', forceManyBody<SimNode>().strength((n) => -190 - n.r * 8).distanceMax(480))
      .force('collide', forceCollide<SimNode>((n) => n.r + 11).strength(0.9))
      .alphaDecay(0.035)
      .velocityDecay(0.38)
      .stop();
    s.on('tick', () => {
      // Fit once the layout has mostly settled after a change, and again when it stops
      // (unless the user moved the view in between).
      if (fitPending.current && s.alpha() < 0.15) {
        fitNow(true);
        fitAgainAtEnd.current = true;
      }
      if (!raf.current) {
        raf.current = requestAnimationFrame(() => {
          raf.current = 0;
          setFrame((f) => f + 1);
        });
      }
    });
    s.on('end', () => {
      if (fitPending.current || (fitAgainAtEnd.current && !userMoved.current)) fitNow(true);
      fitAgainAtEnd.current = false;
    });
    sim.current = s;
    return () => {
      s.stop();
      cancelAnimationFrame(raf.current);
      window.clearTimeout(easeTimer.current);
      raf.current = 0;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const lanesKey = lanes ? `${lanes.width}x${lanes.height}` : '';

  // Sync data into the simulation, keeping positions of nodes already drawn.
  useEffect(() => {
    const s = sim.current;
    const lanes = lanesRef.current;
    if (!s) return;
    const prev = simNodes.current;
    const next = new Map<string, SimNode>();
    const firstLoad = prev.size === 0;
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const neighbourOf = new Map<string, string[]>();
    for (const l of links) {
      if (!byId.has(l.source) || !byId.has(l.target)) continue;
      neighbourOf.set(l.source, [...(neighbourOf.get(l.source) ?? []), l.target]);
      neighbourOf.set(l.target, [...(neighbourOf.get(l.target) ?? []), l.source]);
    }
    let i = 0;
    for (const n of nodes) {
      const style = labelStyle(n.label);
      let sn = prev.get(n.id);
      if (sn) {
        sn.label = n.label;
        sn.name = n.name;
        sn.r = style.r;
      } else {
        const anchorId = (neighbourOf.get(n.id) ?? []).find((id) => prev.has(id));
        const anchor = anchorId ? prev.get(anchorId) : undefined;
        const angle = (i++ * 2.399963) % (Math.PI * 2); // golden angle spreads siblings
        const lx = lanes?.x(n);
        const ly = lanes?.y?.(n);
        const x0 = lx != null && lanes ? lx * lanes.width : anchor ? (anchor.x ?? 0) + Math.cos(angle) * 60 : Math.cos(angle) * 40 * Math.sqrt(i);
        const y0 =
          ly != null && lanes
            ? ly * lanes.height
            : anchor
              ? (anchor.y ?? 0) + Math.sin(angle) * 60
              : (lanes ? lanes.height / 2 : 0) + Math.sin(angle) * 40 * Math.sqrt(i);
        sn = { id: n.id, label: n.label, name: n.name, r: style.r, x: x0, y: y0 };
      }
      next.set(n.id, sn);
    }
    simNodes.current = next;

    // Parallel edges (A->B and B->A, or two types) get bent apart.
    const pairCount = new Map<string, number>();
    const pairSeen = new Map<string, number>();
    const valid = links.filter((l) => next.has(l.source) && next.has(l.target) && l.source !== l.target);
    const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`);
    for (const l of valid) pairCount.set(pairKey(l.source, l.target), (pairCount.get(pairKey(l.source, l.target)) ?? 0) + 1);
    const sl: SimLink[] = valid.map((l) => {
      const pk = pairKey(l.source, l.target);
      const total = pairCount.get(pk) ?? 1;
      const k = pairSeen.get(pk) ?? 0;
      pairSeen.set(pk, k + 1);
      const sign = l.source < l.target ? 1 : -1;
      const bend = total === 1 ? 0 : (k - (total - 1) / 2) * 26 * sign;
      return { source: next.get(l.source)!, target: next.get(l.target)!, type: l.type, key: `${l.source}|${l.type}|${l.target}`, bend };
    });

    const degree = (id: string) => neighbourOf.get(id)?.length ?? 1;
    // Hubs (an organisation with hundreds of applications) pull weakly, leaves strongly.
    const linkStrength = (l: SimLink) => {
      if (lanes) return 0.12;
      const d = Math.min(degree(l.source.id), degree(l.target.id));
      return 0.55 / clamp(Math.sqrt(d), 1, 4);
    };
    const list = [...next.values()];
    s.nodes(list);
    s.force(
      'link',
      forceLink<SimNode, SimLink>(sl)
        // Spokes of a busy hub get longer, so its ring of neighbours has room for their names.
        .distance((l) =>
          lanes
            ? 40 + l.source.r + l.target.r
            : 74 + l.source.r + l.target.r + clamp((Math.max(degree(l.source.id), degree(l.target.id)) - 6) * 6, 0, 120),
        )
        .strength(linkStrength),
    );
    if (lanes) {
      s.force('x', forceX<SimNode>((n) => (lanes.x(n) ?? 0.5) * lanes.width).strength((n) => (lanes.x(n) == null ? 0.02 : 0.9)));
      s.force(
        'y',
        forceY<SimNode>((n) => (lanes.y?.(n) ?? 0.5) * lanes.height).strength((n) => (lanes.y?.(n) == null ? 0.04 : 0.8)),
      );
    } else {
      s.force('x', forceX<SimNode>(0).strength(0.04));
      s.force('y', forceY<SimNode>(0).strength(0.05));
    }
    setSimList(list);
    setSimLinks(sl);

    if (firstLoad || nodes.length === 0) {
      // Settle before the first paint, so the drawing appears calm instead of exploding.
      s.alpha(1);
      for (let t = 0; t < 260; t++) s.tick();
      s.alpha(0);
      fitNow();
    } else {
      if (!userMoved.current) fitPending.current = true;
      s.alpha(0.55).restart();
    }
    // lanesKey stands in for `lanes` (an object literal per render); fitNow reads refs only.
  }, [nodes, links, lanesKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const fit = () => {
    userMoved.current = false;
    fitNow(true);
  };

  const relayout = () => {
    for (const n of simNodes.current.values()) {
      n.fx = null;
      n.fy = null;
    }
    userMoved.current = false;
    fitPending.current = true;
    sim.current?.alpha(0.9).restart();
  };

  const zoomBy = (factor: number, cx = width / 2, cy = height / 2) => {
    userMoved.current = true;
    fitPending.current = false;
    setView((v) => {
      const k = clamp(v.k * factor, 0.15, 4);
      return { k, x: cx - (cx - v.x) * (k / v.k), y: cy - (cy - v.y) * (k / v.k) };
    });
  };

  // Wheel zoom needs a non-passive listener to stop the page scrolling; attach once, read the latest props via a ref.
  const wheelRef = useRef({ wheel, zoomBy });
  useLayoutEffect(() => {
    wheelRef.current = { wheel, zoomBy };
  });
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      const w = wheelRef.current;
      if (w.wheel === 'modifier' && !(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      const rect = el.getBoundingClientRect();
      const factor = Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0018));
      w.zoomBy(factor, e.clientX - rect.left, e.clientY - rect.top);
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  // ---- pointer: pan the background, drag nodes ----
  const drag = useRef<{
    kind: 'pan' | 'node';
    id?: string;
    sx: number;
    sy: number;
    vx: number;
    vy: number;
    moved: boolean;
    pointer: number;
  } | null>(null);

  const toGraph = (clientX: number, clientY: number) => {
    const rect = svg.current!.getBoundingClientRect();
    return { x: (clientX - rect.left - view.x) / view.k, y: (clientY - rect.top - view.y) / view.k };
  };

  const onPointerDown = (e: PointerEvent<SVGSVGElement>) => {
    if (e.button !== 0) return;
    const target = (e.target as Element).closest('[data-node]');
    const id = target?.getAttribute('data-node') ?? undefined;
    drag.current = { kind: id ? 'node' : 'pan', id, sx: e.clientX, sy: e.clientY, vx: view.x, vy: view.y, moved: false, pointer: e.pointerId };
  };

  const onPointerMove = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId) return;
    const dist = Math.hypot(e.clientX - d.sx, e.clientY - d.sy);
    if (!d.moved && dist < 4) return;
    if (!d.moved) {
      // Capture only once it is a drag, so plain clicks and double-clicks reach the node.
      d.moved = true;
      svg.current?.setPointerCapture(e.pointerId);
    }
    // The person is arranging things now: no automatic re-fit until they ask for one.
    fitPending.current = false;
    fitAgainAtEnd.current = false;
    if (d.kind === 'pan') {
      userMoved.current = true;
      setView((v) => ({ ...v, x: d.vx + (e.clientX - d.sx), y: d.vy + (e.clientY - d.sy) }));
    } else if (d.id) {
      const n = simNodes.current.get(d.id);
      if (!n) return;
      const p = toGraph(e.clientX, e.clientY);
      n.fx = p.x;
      n.fy = p.y;
      sim.current?.alphaTarget(0.2).restart();
    }
  };

  const onPointerUp = (e: PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId) return;
    drag.current = null;
    if (svg.current?.hasPointerCapture(e.pointerId)) svg.current.releasePointerCapture(e.pointerId);
    sim.current?.alphaTarget(0);
    if (!d.moved) {
      if (d.kind === 'node' && d.id) onSelect?.(d.id);
      else if (d.kind === 'pan') onSelect?.(null);
    }
  };

  const setHoverBoth = (id: string | null) => {
    setHover(id);
    onHover?.(id);
  };

  // ---- what is lit ----
  const adjacency = useMemo(() => {
    const m = new Map<string, Set<string>>();
    for (const l of simLinks) {
      if (!m.has(l.source.id)) m.set(l.source.id, new Set());
      if (!m.has(l.target.id)) m.set(l.target.id, new Set());
      m.get(l.source.id)!.add(l.target.id);
      m.get(l.target.id)!.add(l.source.id);
    }
    return m;
  }, [simLinks]);

  // Hover (or evidence) lights a neighbourhood and dims the rest; selection only emphasises its own edges.
  const lit: ReadonlySet<string> | null = useMemo(() => {
    if (highlight && highlight.size) return highlight;
    if (hover && adjacency.has(hover)) return new Set([hover, ...adjacency.get(hover)!]);
    return null;
  }, [highlight, hover, adjacency]);

  // Captions: everything in small drawings; in larger ones, actions only when in focus.
  const captionFor = (n: SimNode, focused: boolean) =>
    focused || simList.length <= 28 || view.k > 1.4 || (n.label !== 'Action' && simList.length <= 90);
  /** Text keeps (at least) its on-screen size when the drawing is zoomed out. */
  const textSize = (px: number) => px / (view.k < 1 ? view.k : Math.sqrt(view.k));
  // Relationship names: always for evidence, for the hovered node, and for a selected node with few links.
  const labelLinksOf = hover ?? (selected && (adjacency.get(selected)?.size ?? 0) <= 6 ? selected : null);
  const captionOf = (n: SimNode) => {
    const text = caption ? caption(n) : (n.name ?? n.id);
    return text.length > MAX_CAPTION ? `${text.slice(0, MAX_CAPTION - 1).trimEnd()}…` : text;
  };

  // Where each caption goes: focused nodes first, then the better-connected ones.
  const captionSize = textSize(CAPTION_PX);
  const laneTop = lanes?.labels && simList.length > 0 ? Math.min(...simList.map((n) => (n.y ?? 0) - n.r)) - 26 : 0;
  const placement = (() => {
    const items: (CaptionItem & { rank: number; degree: number })[] = [];
    for (const n of simList) {
      const force = n.id === root || n.id === selected || (lit?.has(n.id) ?? false);
      if (!captionFor(n, force)) continue;
      const rank = n.id === root ? 0 : n.id === selected ? 1 : force ? 2 : n.label === 'Action' ? 4 : 3;
      items.push({ n, text: captionOf(n), force, rank, degree: adjacency.get(n.id)?.size ?? 0 });
    }
    items.sort((a, b) => a.rank - b.rank || b.degree - a.degree || (a.n.id < b.n.id ? -1 : 1));
    const obstacles: Box[] = [];
    for (const n of simList) {
      const hidden = more?.get(n.id) ?? 0;
      if (!hidden) continue;
      const bx = (n.x ?? 0) + n.r + 2;
      const by = (n.y ?? 0) - n.r - 4;
      obstacles.push({ x0: bx, y0: by - 8, x1: bx + 14 + String(hidden).length * 6.4, y1: by + 7 });
    }
    if (lanes?.labels) {
      const fs = textSize(CAPTION_PX);
      for (const l of lanes.labels) {
        const w = (captionWidth(l.label, true) * fs) / CAPTION_PX;
        const cx = l.x * lanes.width;
        obstacles.push({ x0: cx - w / 2 - 2, y0: laneTop - fs, x1: cx + w / 2 + 2, y1: laneTop + fs * 0.3 });
      }
    }
    const frame = width ? { x0: -view.x / view.k, y0: -view.y / view.k, x1: (width - view.x) / view.k, y1: (height - view.y) / view.k } : null;
    return placeCaptions(items, simList, obstacles, captionSize, frame);
  })();

  return (
    <div className="fgraph" ref={wrap}>
      <svg
        ref={svg}
        className={`fgraph-svg${lit ? ' has-lit' : ''}`}
        width={width}
        height={height}
        role="group"
        aria-label={label}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
      >
        <defs>
          <marker id={`${markerId}-a`} viewBox="0 0 8 8" refX="7.5" refY="4" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0,0.8 L7.5,4 L0,7.2 z" className="fg-arrow" />
          </marker>
          <marker id={`${markerId}-l`} viewBox="0 0 8 8" refX="7.5" refY="4" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0,0.8 L7.5,4 L0,7.2 z" className="fg-arrow lit" />
          </marker>
        </defs>
        <rect className="fg-bg" width={width} height={height} />
        <g
          className={easing ? 'fg-view easing' : 'fg-view'}
          style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})` }}
        >
          {lanes?.labels && simList.length > 0 && (
            <g className="fg-lanes" aria-hidden="true">
              {lanes.labels.map((l) => (
                <text
                  key={l.label}
                  x={l.x * lanes.width}
                  y={laneTop}
                  textAnchor="middle"
                  style={{ fontSize: textSize(10.5) }}
                >
                  {l.label}
                </text>
              ))}
            </g>
          )}
          <g className="fg-links">
            {simLinks.map((l) => {
              const s = l.source;
              const t = l.target;
              const on = lit ? lit.has(s.id) && lit.has(t.id) : false;
              const sel = !!selected && (s.id === selected || t.id === selected);
              const sx = s.x ?? 0;
              const sy = s.y ?? 0;
              const tx = t.x ?? 0;
              const ty = t.y ?? 0;
              let d: string;
              let mx: number;
              let my: number;
              if (l.bend) {
                const dx = tx - sx;
                const dy = ty - sy;
                const len = Math.hypot(dx, dy) || 1;
                const cx = (sx + tx) / 2 - (dy / len) * l.bend;
                const cy = (sy + ty) / 2 + (dx / len) * l.bend;
                const end = trim(cx, cy, tx, ty, t.r + 3);
                d = `M${sx},${sy} Q${cx},${cy} ${end.x},${end.y}`;
                mx = (sx + 2 * cx + tx) / 4;
                my = (sy + 2 * cy + ty) / 4;
              } else {
                const end = trim(sx, sy, tx, ty, t.r + 3);
                d = `M${sx},${sy} L${end.x},${end.y}`;
                mx = (sx + tx) / 2;
                my = (sy + ty) / 2;
              }
              const labelled = on && (labelLinksOf === s.id || labelLinksOf === t.id || (highlight?.size ?? 0) > 0);
              return (
                <g key={l.key} className={`fg-link${on ? ' lit' : ''}${sel ? ' sel' : ''}`}>
                  <path d={d} markerEnd={`url(#${markerId}-${on ? 'l' : 'a'})`} />
                  {labelled && (
                    <text x={mx} y={my - 3} className="fg-link-label" textAnchor="middle" style={{ fontSize: textSize(9.5) }}>
                      {l.type}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
          <g className="fg-nodes">
            {simList.map((n) => {
              const style = labelStyle(n.label);
              const on = lit?.has(n.id) ?? false;
              const isSel = selected === n.id;
              const isRoot = root === n.id;
              const hidden = more?.get(n.id) ?? 0;
              const spot = placement.get(n.id);
              const cap = spot ? captionOf(n) : null;
              return (
                <g
                  key={n.id}
                  data-node={n.id}
                  className={`fg-node${on ? ' lit' : ''}${isSel ? ' selected' : ''}${isRoot ? ' root' : ''}${highlight?.has(n.id) ? ' evidence' : ''}${expanded?.has(n.id) ? ' expanded' : ''}`}
                  transform={`translate(${n.x ?? 0},${n.y ?? 0})`}
                  tabIndex={0}
                  role="button"
                  aria-pressed={isSel}
                  aria-label={`${style.label} ${n.id}${n.name ? `, ${n.name}` : ''}${hidden ? `, ${hidden} more neighbours not shown` : ''}`}
                  onMouseEnter={() => setHoverBoth(n.id)}
                  onMouseLeave={() => setHoverBoth(null)}
                  onFocus={() => setHoverBoth(n.id)}
                  onBlur={() => setHoverBoth(null)}
                  onDoubleClick={(e) => {
                    e.stopPropagation();
                    onExpand?.(n.id);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onSelect?.(isSel ? null : n.id);
                    } else if (e.key === 'e' || e.key === 'E' || e.key === '+') {
                      e.preventDefault();
                      onExpand?.(n.id);
                    } else if (e.key === 'Escape') onSelect?.(null);
                  }}
                >
                  <title>{`${style.label} ${n.id}${n.name ? ` · ${n.name}` : ''}`}</title>
                  {(isRoot || highlight?.has(n.id)) && <path className="fg-halo" d={shapeD(style.shape, n.r + 6)} />}
                  <path
                    className="fg-shape"
                    d={shapeD(style.shape, n.r)}
                    style={{ fill: style.colour, stroke: style.colour }}
                  />
                  {cap && spot && (
                    <text className="fg-caption" x={spot.x} y={spot.y} textAnchor={spot.anchor} style={{ fontSize: captionSize }}>
                      {cap}
                    </text>
                  )}
                  {hidden > 0 && (
                    <g className="fg-more" transform={`translate(${n.r + 2},${-n.r - 4})`}>
                      <rect x={0} y={-8} width={8 + String(hidden).length * 6.4 + 6} height={15} rx={7.5} />
                      <text x={4} y={3.2}>
                        +{hidden}
                      </text>
                    </g>
                  )}
                </g>
              );
            })}
          </g>
        </g>
      </svg>
      <div className="fg-tools" role="toolbar" aria-label="Drawing controls">
        <button type="button" onClick={() => zoomBy(1.25)} aria-label="Zoom in" title="Zoom in">
          +
        </button>
        <button type="button" onClick={() => zoomBy(0.8)} aria-label="Zoom out" title="Zoom out">
          −
        </button>
        <button type="button" onClick={fit} title="Fit the drawing to the frame">
          Fit
        </button>
        <button type="button" onClick={relayout} title="Release dragged nodes and lay out again">
          Re-layout
        </button>
      </div>
    </div>
  );
}
