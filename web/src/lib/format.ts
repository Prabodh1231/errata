// Display formatting. Money is INR with Indian digit grouping (₹2,50,000).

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

export function seconds(n: unknown): string {
  if (typeof n !== 'number') return '—';
  if (n >= 120) return `${(n / 60).toFixed(1)} min`;
  return `${Number.isInteger(n) ? n : n.toFixed(1)} s`;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2026-06-07T10:50:00" -> "7 Jun 2026, 10:50" (local wall time as stored; no zone shift). */
export function when(iso: unknown, withTime = true): string {
  if (typeof iso !== 'string') return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(iso);
  if (!m) return iso;
  const date = `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
  return withTime && m[4] ? `${date}, ${m[4]}:${m[5]}` : date;
}

export const gpa = (n: unknown): string => (typeof n === 'number' ? n.toFixed(2) : '—');

export const plural = (n: number, one: string, many = `${one}s`) => `${num(n)} ${n === 1 ? one : many}`;

/** "Rohit Desai (STF-C03)" -> {name: "Rohit Desai", id: "STF-C03"} */
export function staffRef(s: string): { name: string; id: string | null } {
  const m = /^(.*) \(([^)]+)\)$/.exec(s);
  return m ? { name: m[1], id: m[2] } : { name: s, id: null };
}

export const STATUS_WORDS: Record<string, string> = {
  AWARDED: 'awarded',
  NOT_AWARDED: 'not awarded',
  OFFERED: 'offered',
  NOT_OFFERED: 'not offered',
  CLEARED: 'cleared',
  BLOCKED: 'blocked',
};
export const statusWord = (s: unknown) => (typeof s === 'string' ? (STATUS_WORDS[s] ?? s.toLowerCase()) : '—');

export const FAULT_WORDS: Record<string, string> = {
  INSTITUTE: 'Institute fault',
  STUDENT: 'Student fault',
  NONE: 'No fault found',
};
export const ORIGIN_WORDS: Record<string, string> = {
  STUDENT: 'Filed by the student',
  AUTO_BATCH: 'Opened by the batch rollup',
};

export const short = (hash: unknown, n = 12) => (typeof hash === 'string' ? `${hash.slice(0, n)}…` : '—');
