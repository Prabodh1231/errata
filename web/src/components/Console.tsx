// Free-form, read-only Cypher against the loaded TraceGraph store, in a side sheet.
import { useEffect, useRef, useState } from 'react';
import type { QueryResult } from '../engine/client.ts';
import { ms } from '../lib/format.ts';
import { useExplorer } from '../lib/explorer.ts';
import { writeClause, wroteSomething } from '../lib/readonly.ts';

interface ConsoleProps {
  initialCypher: string;
  initialParams: Record<string, unknown>;
  onClose(): void;
}

const MAX_ROWS = 500;

function cell(v: unknown): string {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'string') return v;
  return JSON.stringify(v);
}

export function Console({ initialCypher, initialParams, onClose }: ConsoleProps) {
  const { engine, queries } = useExplorer();
  const [cypher, setCypher] = useState(initialCypher);
  const [paramsText, setParamsText] = useState(
    Object.keys(initialParams).length ? JSON.stringify(initialParams, null, 2) : '',
  );
  const [result, setResult] = useState<QueryResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    box.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const run = async () => {
    setError(null);
    const write = writeClause(cypher);
    if (write) {
      setResult(null);
      setError(`The console is read-only: ${write} would change the graph. Remove it and run again.`);
      return;
    }
    let params: Record<string, unknown> | null = null;
    if (paramsText.trim()) {
      try {
        params = JSON.parse(paramsText) as Record<string, unknown>;
      } catch (err) {
        setError(`Params must be a JSON object: ${(err as Error).message}`);
        return;
      }
    }
    setBusy(true);
    try {
      const res = await engine.query(cypher, params);
      if (wroteSomething(res.envelope.stats)) {
        await engine.reload();
        setError('That statement wrote to the graph, so the graph was reloaded from the seed. The console is read-only.');
        setResult(null);
      } else {
        setResult(res);
      }
    } catch (err) {
      setResult(null);
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const env = result?.envelope;
  const t = env?.timings;
  return (
    <aside className="console" role="dialog" aria-modal="false" aria-labelledby="console-title">
      <div className="console-inner">
      <header className="console-head">
        <h2 id="console-title">Query console</h2>
        <button type="button" className="ghost" onClick={onClose}>
          Close
        </button>
      </header>
      <p className="console-note">
        Read-only Cypher on the in-browser Relate engine, against the same graph every panel reads. Start from any
        named query, change it, run it. Statements that would write are refused.
      </p>
      <label className="field">
        <span>Start from a named query</span>
        <select
          value=""
          onChange={(e) => {
            const q = queries.get(e.target.value);
            if (!q) return;
            setCypher(q.cypher.trim());
            setParamsText(Object.keys(q.params).length ? JSON.stringify(q.params, null, 2) : '');
            setResult(null);
            setError(null);
          }}
        >
          <option value="">Choose…</option>
          {[...queries.values()].map((q) => (
            <option key={q.name} value={q.name}>
              {q.name}: {q.title}
            </option>
          ))}
        </select>
      </label>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <label className="field">
          <span>Cypher</span>
          <textarea
            ref={box}
            className="code"
            value={cypher}
            rows={10}
            spellCheck={false}
            onChange={(e) => setCypher(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void run();
              }
            }}
          />
        </label>
        <label className="field">
          <span>Params (JSON object)</span>
          <textarea
            className="code"
            value={paramsText}
            rows={3}
            spellCheck={false}
            placeholder='{"app_id": "SCH-1024"}'
            onChange={(e) => setParamsText(e.target.value)}
          />
        </label>
        <div className="console-actions">
          <button type="submit" className="primary" disabled={busy || !cypher.trim()}>
            {busy ? 'Running' : 'Run query'}
          </button>
          <span className="hint">Ctrl + Enter runs it</span>
        </div>
      </form>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {env && t && (
        <div className="console-result">
          <p className="result-meta" role="status">
            {env.rows.length} {env.rows.length === 1 ? 'row' : 'rows'} in <strong>{ms(t.elapsed_ms)}</strong> engine
            time (parse {ms(t.parse_ms)}, plan {ms(t.plan_ms)}, execute {ms(t.execute_ms)}); worker round trip{' '}
            {ms(result.elapsedMs)}
            {env.rows.length > MAX_ROWS ? `; showing the first ${MAX_ROWS}` : ''}
          </p>
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  {env.columns.map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {env.rows.slice(0, MAX_ROWS).map((row, i) => (
                  <tr key={i}>
                    {env.columns.map((c) => (
                      <td key={c} className={row[c] === null ? 'null' : undefined}>
                        {cell(row[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      </div>
    </aside>
  );
}
