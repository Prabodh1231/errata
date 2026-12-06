// Shared explorer state: the engine, the named queries from queries.json, and
// a hook that runs one named query with params and tracks its envelope.
import { createContext, useContext, useEffect, useState } from 'react';
import type { Engine, Envelope } from '../engine/client.ts';
import type { Row } from '../engine/types.ts';

/** One entry of public/data/queries.json (exported from src/tracegraph/queries.py). */
export interface NamedQuery {
  name: string;
  title: string;
  description: string;
  cypher: string;
  params: Record<string, unknown>;
}

export interface Explorer {
  engine: Engine;
  queries: Map<string, NamedQuery>;
  /** The snapshot time every waiting-time query measures against (queries' default `as_of`). */
  asOf: string | null;
  /** Open the free-form console with this statement and params. */
  openConsole(cypher: string, params?: Record<string, unknown>): void;
}

export const ExplorerContext = createContext<Explorer | null>(null);

export function useExplorer(): Explorer {
  const ctx = useContext(ExplorerContext);
  if (!ctx) throw new Error('useExplorer outside ExplorerContext');
  return ctx;
}

export interface Run<R = Row> {
  query: NamedQuery;
  /** The params sent: the query's declared defaults overridden by the caller's. */
  params: Record<string, unknown>;
  status: 'loading' | 'ok' | 'error' | 'skipped';
  rows: R[];
  envelope?: Envelope;
  /** Worker round trip (execute + JSON parse). The engine's own time is envelope.timings.elapsed_ms. */
  elapsedMs?: number;
  error?: string;
}

const MISSING = (name: string): NamedQuery => ({
  name,
  title: name,
  description: 'This query is not in queries.json.',
  cypher: `// queries.json has no query named ${name}`,
  params: {},
});

/**
 * Run the named query `name` exactly as exported, with `params` merged over its
 * defaults. Re-runs when the params change. `enabled = false` skips the run
 * (e.g. while an id it needs is still unknown).
 */
export function useNamedQuery<R = Row>(name: string, params: Record<string, unknown> = {}, enabled = true): Run<R> {
  const { engine, queries } = useExplorer();
  const query = queries.get(name);
  const merged = { ...(query?.params ?? {}), ...params };
  const key = JSON.stringify(merged);
  const [state, setState] = useState<{ key: string; run: Run<R> } | null>(null);

  useEffect(() => {
    if (!query || !enabled) return;
    let live = true;
    const sent = JSON.parse(key) as Record<string, unknown>;
    engine.query(query.cypher, Object.keys(sent).length ? sent : null).then(
      ({ envelope, elapsedMs }) => {
        if (live) setState({ key, run: { query, params: sent, status: 'ok', rows: envelope.rows as R[], envelope, elapsedMs } });
      },
      (err: Error & { envelope?: Envelope }) => {
        if (live) {
          setState({
            key,
            run: { query, params: sent, status: 'error', rows: [], envelope: err.envelope, error: err.message },
          });
        }
      },
    );
    return () => {
      live = false;
    };
  }, [engine, query, key, enabled]);

  if (!query) {
    return { query: MISSING(name), params: merged, status: 'error', rows: [], error: `queries.json has no query named ${name}` };
  }
  if (!enabled) return { query, params: merged, status: 'skipped', rows: [] };
  if (state && state.key === key) return state.run;
  return { query, params: merged, status: 'loading', rows: [] };
}

/** The first row of a run, once it has loaded. */
export const first = <R>(run: Run<R>): R | undefined => (run.status === 'ok' ? run.rows[0] : undefined);

/** Run a named query once, outside React (the graph explorer's expand/collapse). */
export async function runNamed<R = Row>(
  ex: Pick<Explorer, 'engine' | 'queries'>,
  name: string,
  params: Record<string, unknown> = {},
): Promise<Run<R>> {
  const query = ex.queries.get(name) ?? MISSING(name);
  const sent = { ...query.params, ...params };
  if (!ex.queries.has(name)) return { query, params: sent, status: 'error', rows: [], error: `queries.json has no query named ${name}` };
  try {
    const { envelope, elapsedMs } = await ex.engine.query(query.cypher, Object.keys(sent).length ? sent : null);
    return { query, params: sent, status: 'ok', rows: envelope.rows as R[], envelope, elapsedMs };
  } catch (err) {
    const e = err as Error & { envelope?: Envelope };
    return { query, params: sent, status: 'error', rows: [], envelope: e.envelope, error: e.message };
  }
}
