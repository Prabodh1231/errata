// Promise wrapper around relate.worker.ts.
//
//   const engine = createEngine('./data/kvu_2026.seed.json');
//   const stats = await engine.ready;                  // LoadStats
//   const { envelope, elapsedMs } = await engine.query('MATCH (n) RETURN count(n) AS n');
//   envelope.rows, envelope.timings.elapsed_ms
//
// A statement error rejects with EngineError (envelope attached). A WASM trap
// kills the instance: the client starts a new worker, reloads the graph, and
// rejects the call that trapped with `trap: true`.
import type { Envelope, LoadStats, QueryResult, WorkerRequest, WorkerResponse } from './types.ts';

export type { Envelope, LoadStats, QueryResult } from './types.ts';

export class EngineError extends Error {
  readonly trap: boolean;
  readonly envelope?: Envelope;
  constructor(message: string, trap = false, envelope?: Envelope) {
    super(message);
    this.name = 'EngineError';
    this.trap = trap;
    this.envelope = envelope;
  }
}

export interface Engine {
  /** Resolves when the graph is loaded (and again after a trap restart via `reload`). */
  ready: Promise<LoadStats>;
  query(cypher: string, params?: Record<string, unknown> | null): Promise<QueryResult>;
  /** Load another graph (or the same one again) into a fresh store. */
  reload(url?: string): Promise<LoadStats>;
  terminate(): void;
}

type Pending = { resolve: (value: never) => void; reject: (err: EngineError) => void };
type WithoutId<T> = T extends unknown ? Omit<T, 'id'> : never;

export function createEngine(url: string): Engine {
  // Resolve against the page, not the worker script, so `base: './'` works.
  let graphUrl = new URL(url, document.baseURI).href;
  let worker: Worker;
  let nextId = 1;
  const pending = new Map<number, Pending>();

  const send = <T>(msg: WithoutId<WorkerRequest>): Promise<T> =>
    new Promise<T>((resolve, reject) => {
      const id = nextId++;
      pending.set(id, { resolve: resolve as (v: never) => void, reject });
      worker.postMessage({ ...msg, id });
    });

  const load = (u: string) => send<LoadStats>({ type: 'load', url: u });

  const spawn = () => {
    worker = new Worker(new URL('./relate.worker.ts', import.meta.url), { type: 'module' });
    worker.onmessage = (event: MessageEvent<WorkerResponse>) => {
      const msg = event.data;
      const p = pending.get(msg.id);
      if (!p) return;
      pending.delete(msg.id);
      if ('error' in msg) {
        p.reject(new EngineError(msg.error, msg.trap ?? false, msg.envelope));
        if (msg.trap) restart();
      } else if ('loaded' in msg) {
        p.resolve(msg.loaded as never);
      } else {
        p.resolve({ envelope: msg.envelope, elapsedMs: msg.elapsedMs } as never);
      }
    };
    worker.onerror = (event) => {
      event.preventDefault();
      const err = new EngineError(`relate worker failed: ${event.message || 'script error'}`);
      for (const p of pending.values()) p.reject(err);
      pending.clear();
    };
  };

  const restart = () => {
    worker.terminate();
    for (const p of pending.values()) p.reject(new EngineError('relate engine restarted after a trap', true));
    pending.clear();
    spawn();
    engine.ready = load(graphUrl);
  };

  spawn();
  const engine: Engine = {
    ready: load(graphUrl),
    query: (cypher, params = null) => send<QueryResult>({ cypher, params }),
    reload: (u) => {
      if (u) graphUrl = new URL(u, document.baseURI).href;
      engine.ready = load(graphUrl);
      return engine.ready;
    },
    terminate: () => worker.terminate(),
  };
  return engine;
}
