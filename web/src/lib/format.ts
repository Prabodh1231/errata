// Display formatting. Money is INR with Indian digit grouping (₹2,50,000).
// Timestamps are ISO-8601 UTC ("2026-07-03T06:10:00Z") and are shown in UTC, as stored.

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const count = new Intl.NumberFormat('en-IN');

export const money = (n: unknown): string => (typeof n === 'number' ? inr.format(n) : '—');
export const num = (n: unknown): string => (typeof n === 'number' ? count.format(n) : '—');

export function ms(n: number | undefined | null): string {
  if (n === undefined || n === null) return '—';
  if (n >= 1000) return `${(n / 1000).toFixed(2)} s`;
  if (n >= 100) return `${n.toFixed(0)} ms`;
  if (n >= 10) return `${n.toFixed(1)} ms`;
  return `${n.toFixed(2)} ms`;
}

/** Day counts come from Cypher with one decimal: 89.5 -> "89.5 days", 1 -> "1 day". */
export function days(n: unknown, unit = true): string {
  if (typeof n !== 'number' || Number.isNaN(n)) return '—';
  const text = Number.isInteger(n) ? String(n) : n.toFixed(1);
  if (!unit) return text;
  return `${text} ${n === 1 ? 'day' : 'days'}`;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2026-07-03T06:10:00Z" -> "3 Jul 2026, 06:10" (UTC, as stored; no zone shift). */
export function when(iso: unknown, withTime = true): string {
  if (typeof iso !== 'string') return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(iso);
  if (!m) return iso;
  const date = `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
  return withTime && m[4] ? `${date}, ${m[4]}:${m[5]}` : date;
}

/** "2026-07-03T06:10:00Z" -> "3 Jul" (short, for dense lists). */
export function dayMonth(iso: unknown): string {
  if (typeof iso !== 'string') return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}` : iso;
}

/** "2026-07-03T06:10:00Z" -> "06:10 UTC". */
export function clock(iso: unknown): string {
  if (typeof iso !== 'string') return '';
  const m = /T(\d{2}):(\d{2})/.exec(iso);
  return m ? `${m[1]}:${m[2]} UTC` : '';
}

export const plural = (n: number, one: string, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;

export const short = (hash: unknown, n = 12) => (typeof hash === 'string' ? `${hash.slice(0, n)}…` : '—');

/** Lists from Cypher may be null; give an array. */
export const list = <T>(v: T[] | null | undefined): T[] => (Array.isArray(v) ? v : []);

/** Truthy flags from Cypher (true, 1, "true"). */
export const flag = (v: unknown): boolean => v === true || v === 1 || v === 'true';

/** A property value as text for the properties panel. */
export function propText(v: unknown): string {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'string') return v;
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  return JSON.stringify(v);
}
