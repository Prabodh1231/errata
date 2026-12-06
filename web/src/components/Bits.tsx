// Small shared pieces: badges for severity / step state / status, id chips, label glyphs, copy button.
import { useState, type ReactNode, type SVGProps } from 'react';
import { hrefForId } from '../lib/route.ts';
import type { Severity, StepState } from '../lib/rows.ts';
import {
  labelOfId,
  labelStyle,
  SEVERITY_WORDS,
  STATE_WORDS,
  STATUS_TONE,
  shapeD,
  words,
  type Shape,
} from '../lib/vocab.ts';

const SEVERITY_ICON: Record<Severity, string> = { high: '▲', medium: '◆', info: 'i' };

export function SeverityBadge({ severity }: { severity: Severity }) {
  const w = SEVERITY_WORDS[severity] ?? { label: severity };
  return (
    <span className={`sev sev-${severity}`}>
      <span className="sev-icon" aria-hidden="true">
        {SEVERITY_ICON[severity] ?? '•'}
      </span>
      {w.label}
    </span>
  );
}

const STATE_ICON: Record<StepState, string> = {
  DONE: '✓',
  DONE_LATE: '◷',
  OUT_OF_ORDER: '⇅',
  SKIPPED: '✕',
  WAITING: '…',
  OVERDUE: '!',
  NOT_REACHED: '○',
  NOT_REQUIRED: '–',
};

export function StateBadge({ state, title }: { state: StepState; title?: string }) {
  const w = STATE_WORDS[state] ?? { label: words(state), hint: '' };
  return (
    <span className={`state st-${state}`} title={title ?? w.hint}>
      <span className="state-icon" aria-hidden="true">
        {STATE_ICON[state] ?? '•'}
      </span>
      {w.label}
    </span>
  );
}

export function StatusBadge({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  return <span className={`status-badge tone-${STATUS_TONE[status] ?? 'idle'}`}>{words(status)}</span>;
}

/** A label's shape, as a small inline SVG (legends, chips, lists). */
export function Glyph({ label, size = 12 }: { label: string; size?: number }) {
  const s = labelStyle(label);
  return (
    <svg className="glyph" width={size} height={size} viewBox="-6 -6 12 12" aria-hidden="true">
      <ShapePath shape={s.shape} r={s.shape === 'dot' ? 4 : 5} fill={s.colour} fillOpacity={0.35} stroke={s.colour} strokeWidth={1.4} />
    </svg>
  );
}

export function ShapePath({ shape, r, ...rest }: { shape: Shape; r: number } & SVGProps<SVGPathElement>) {
  return <path d={shapeD(shape, r)} {...rest} />;
}

/** An id as a link chip with its label's glyph; `name` is shown after the id when given. */
export function IdLink({ id, name, to, className = '' }: { id: string; name?: string | null; to?: string; className?: string }) {
  const label = labelOfId(id);
  return (
    <a className={`id-chip ${className}`} href={to ?? hrefForId(id)} title={`${labelStyle(label).label} ${id}${name ? ` · ${name}` : ''}`}>
      <Glyph label={label} size={10} />
      <span className="id-chip-id">{id}</span>
      {name && <span className="id-chip-name">{name}</span>}
    </a>
  );
}

/** A comma-free row of id chips, capped with a "+N" tail. */
export function IdList({ ids, max = 6, names }: { ids: string[] | null | undefined; max?: number; names?: Map<string, string> }) {
  const all = ids ?? [];
  if (!all.length) return <span className="faint">—</span>;
  const shown = all.slice(0, max);
  return (
    <span className="id-list">
      {shown.map((id) => (
        <IdLink key={id} id={id} name={names?.get(id)} />
      ))}
      {all.length > max && (
        <span className="more" title={all.slice(max).join(', ')}>
          +{all.length - max}
        </span>
      )}
    </span>
  );
}

export function CopyButton({ text, label = 'Copy', className = '' }: { text: string; label?: string; className?: string }) {
  const [done, setDone] = useState<'idle' | 'ok' | 'fail'>('idle');
  const copy = async () => {
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(text);
      else {
        const area = document.createElement('textarea');
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        document.execCommand('copy');
        area.remove();
      }
      setDone('ok');
    } catch {
      setDone('fail');
    }
    window.setTimeout(() => setDone('idle'), 1600);
  };
  return (
    <button type="button" className={`copy ${className}`} onClick={() => void copy()} aria-live="polite">
      {done === 'ok' ? 'Copied' : done === 'fail' ? 'Select and copy' : label}
    </button>
  );
}

/** Loading / empty placeholders that keep the panel's height steady. */
export function Pending({ lines = 3 }: { lines?: number }) {
  return (
    <div className="pending" aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} style={{ width: `${92 - i * 17}%` }} />
      ))}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="empty" role="status">
      {children}
    </p>
  );
}
