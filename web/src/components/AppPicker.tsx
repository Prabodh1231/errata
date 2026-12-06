// The application picker: a button that opens a searchable list of every application
// (named query `applications`), with the planted examples first.
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useNamedQuery } from '../lib/explorer.ts';
import { dayMonth } from '../lib/format.ts';
import type { ApplicationRow } from '../lib/rows.ts';
import { TYPE_WORDS, words } from '../lib/vocab.ts';
import { StatusBadge } from './Bits.tsx';

/** Worked examples from docs/scenarios.md, offered first. */
const EXAMPLES: { id: string; hint: string }[] = [
  { id: 'SCH-1024', hint: 'Scholarship waiting since 3 Jul' },
  { id: 'REF-2207', hint: 'Refund above ₹50,000, one approver' },
  { id: 'HST-4410', hint: 'Two decisions on record' },
  { id: 'SCH-1079', hint: 'Income certificate used by others' },
];

const TYPES = ['SCHOLARSHIP', 'FEE_REFUND', 'HOSTEL', 'TRANSCRIPT', 'BONAFIDE', 'REEVALUATION'];

interface Option {
  row: ApplicationRow;
  hint?: string;
}

export function AppPicker({ value, onPick, labelledBy }: { value: string; onPick(id: string): void; labelledBy: string }) {
  const run = useNamedQuery<ApplicationRow>('applications');
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [type, setType] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const button = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const listId = useId();

  const current = run.rows.find((r) => r.app_id === value);

  const options = useMemo<Option[]>(() => {
    const q = text.trim().toLowerCase();
    const byId = new Map(run.rows.map((r) => [r.app_id, r]));
    const matches = (r: ApplicationRow) =>
      (!type || r.type === type) &&
      (!q ||
        r.app_id.toLowerCase().includes(q) ||
        (r.name ?? '').toLowerCase().includes(q) ||
        (r.student_name ?? '').toLowerCase().includes(q) ||
        words(r.status).toLowerCase().includes(q));
    const examples: Option[] =
      !q && !type
        ? EXAMPLES.filter((e) => byId.has(e.id)).map((e) => ({ row: byId.get(e.id)!, hint: e.hint }))
        : [];
    const shown = new Set(examples.map((e) => e.row.app_id));
    return [...examples, ...run.rows.filter((r) => !shown.has(r.app_id) && matches(r)).map((row) => ({ row }))];
  }, [run.rows, text, type]);

  useEffect(() => {
    if (!open) return;
    input.current?.focus();
    const onDown = (e: MouseEvent) => {
      if (!pop.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  useEffect(() => {
    document.getElementById(`${listId}-opt-${active}`)?.scrollIntoView({ block: 'nearest' });
  }, [active, listId]);

  const close = () => {
    setOpen(false);
    button.current?.focus();
  };
  const pick = (id: string) => {
    setOpen(false);
    setText('');
    onPick(id);
    button.current?.focus();
  };

  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((a) => Math.min(options.length - 1, a + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => Math.max(0, a - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const o = options[active];
      if (o) pick(o.row.app_id);
      else if (/^[A-Z]{3}-\d+$/i.test(text.trim())) pick(text.trim().toUpperCase());
    } else if (e.key === 'Escape') {
      e.preventDefault();
      close();
    }
  };

  const nExamples = options.filter((o) => o.hint).length;

  return (
    <div className="picker">
      <button
        ref={button}
        type="button"
        className="picker-button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-labelledby={`${labelledBy} ${listId}-current`}
        onClick={() => setOpen(!open)}
      >
        <span id={`${listId}-current`}>
          <span className="picker-id">{value}</span>
          {current && <span className="picker-name">{current.name}</span>}
        </span>
        <span className="picker-caret" aria-hidden="true">
          ▾
        </span>
      </button>
      {open && (
        <div className="picker-pop" ref={pop} role="dialog" aria-label="Choose an application">
          <input
            ref={input}
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={options.length ? `${listId}-opt-${active}` : undefined}
            aria-autocomplete="list"
            placeholder="Id, student or status (e.g. REF-2213, Ananya, returned)"
            value={text}
            spellCheck={false}
            autoComplete="off"
            onChange={(e) => {
              setText(e.target.value);
              setActive(0);
            }}
            onKeyDown={onKey}
          />
          <div className="picker-types" role="group" aria-label="Filter by type">
            <button type="button" aria-pressed={type === null} onClick={() => setType(null)}>
              All
            </button>
            {TYPES.map((t) => (
              <button
                key={t}
                type="button"
                aria-pressed={type === t}
                onClick={() => {
                  setType(type === t ? null : t);
                  setActive(0);
                }}
              >
                {TYPE_WORDS[t]}
              </button>
            ))}
          </div>
          {run.status === 'loading' && <p className="picker-note">Loading applications…</p>}
          {run.status === 'error' && <p className="picker-note error">{run.error}</p>}
          {run.status === 'ok' && !options.length && (
            <p className="picker-note">No application matches “{text}”. Ids look like SCH-1024 or REF-2207.</p>
          )}
          <ul className="picker-list" id={listId} role="listbox" aria-label="Applications">
            {options.map((o, i) => (
              <li
                key={o.row.app_id}
                id={`${listId}-opt-${i}`}
                role="option"
                aria-selected={i === active}
                className={`${i === active ? 'active' : ''}${o.row.app_id === value ? ' current' : ''}${o.hint ? ' example' : ''}${i === nExamples - 1 ? ' last-example' : ''}`}
                onMouseEnter={() => setActive(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(o.row.app_id)}
              >
                <span className="po-id">{o.row.app_id}</span>
                <span className="po-name">
                  {o.row.name}
                  {o.hint && <span className="po-hint">{o.hint}</span>}
                </span>
                <span className="po-date">{dayMonth(o.row.submitted_at)}</span>
                <StatusBadge status={o.row.status} />
              </li>
            ))}
          </ul>
          <p className="picker-foot">
            {run.status === 'ok' ? `${run.rows.length} applications` : ''} · named query <code>applications</code> · ↑ ↓ to
            move, Enter to open, Esc to close
          </p>
        </div>
      )}
    </div>
  );
}
