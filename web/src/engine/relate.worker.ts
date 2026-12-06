// Module worker that owns the relate engine (one in-memory store).
//
// Page -> worker: {id, type: 'load', url}            load a graph (see loadGraph)
//                 {id, cypher, params}               run one statement
// Worker -> page: {id, loaded: LoadStats}
//                 {id, envelope, elapsedMs}
//                 {id, error, trap?, envelope?}
//
// Vite bundles relate.js into this worker and emits relate_bg.wasm as a hashed
// asset; passing its URL to init() keeps it working under any `base`.
import init, { RelateDb } from '@relate/relate-wasm';
import { isWasmTrap } from '@relate/relate-wasm/trap.js';
import wasmUrl from '@relate/relate-wasm/relate_bg.wasm?url';
import { graphContentText, loadSeed, validateSeed } from './seed.ts';
import type { Envelope, LoadStats, WorkerRequest, WorkerResponse } from './types.ts';

const post = (msg: WorkerResponse) => (self as unknown as Worker).postMessage(msg);

async function sha256Hex(text: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}

let initMs = 0;
const engineReady: Promise<void> = (async () => {
  const t = performance.now();
  await init({ module_or_path: wasmUrl });
  initMs = performance.now() - t;
})();
engineReady.catch(() => undefined); // reported by the load that awaits it

let db: RelateDb | null = null;
let loaded: Promise<unknown> = Promise.resolve();

/** Add the CLI's envelope shape (timings.elapsed_ms, planCache) to the WASM one. */
function normalize(text: string): Envelope {
  const raw = JSON.parse(text) as Envelope;
  raw.timings = {
    elapsed_ms: raw.elapsed_ms ?? 0,
    parse_ms: raw.parse_ms ?? 0,
    plan_ms: raw.plan_ms ?? 0,
    execute_ms: raw.execute_ms ?? 0,
    lex_parse_ms: raw.lex_parse_ms,
    rewrite_ms: raw.rewrite_ms,
    lower_ms: raw.lower_ms,
    result_generation_ms: raw.result_generation_ms,
  };
  if (raw.plan_cache !== undefined) raw.planCache = raw.plan_cache;
  return raw;
}

/**
 * Load the graph at `url` into a fresh in-memory store.
 *
 * The WASM build cannot open a .rl file (it opens only `:memory:` and
 * `opfs://<name>`, whose on-disk layout differs from the .rl container), so the
 * graph ships as a JSON seed exported from the .rl (scripts/generate.py writes it)
 * and is bulk-loaded with UNWIND. Swap this function if relate ever adds a
 * .rl/URL open to the browser build.
 */
async function loadGraph(url: string): Promise<LoadStats> {
  if (/\.rl(\?|#|$)/i.test(url)) {
    throw new Error(
      'the relate WASM build cannot open .rl files; load the JSON seed that scripts/generate.py writes',
    );
  }
  await engineReady;

  let t = performance.now();
  const res = await fetch(url);
  if (!res.ok) throw new Error(`fetching ${url}: ${res.status} ${res.statusText}`);
  const text = await res.text();
  const seed = validateSeed(JSON.parse(text));
  const fetchMs = performance.now() - t;

  t = performance.now();
  const content = graphContentText(text);
  const graphSha256 = content === null ? null : await sha256Hex(content);
  const fingerprintMs = performance.now() - t;

  db?.free();
  db = new RelateDb();
  const store = db;
  t = performance.now();
  const counts = loadSeed((q, p) => store.execute(q, p), seed);
  const loadMs = performance.now() - t;

  const version = normalize(
    store.execute("CALL dbms.components() YIELD name, versions WHERE name = 'Relate' RETURN versions[0] AS v"),
  );
  const stats: LoadStats = {
    url,
    ...counts,
    initMs,
    fetchMs,
    loadMs,
    graphSha256,
    fingerprintMs,
    engineVersion: String(version.rows[0]?.v ?? 'unknown'),
  };
  initMs = 0; // report engine start-up once
  return stats;
}

function errorMessage(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

self.onmessage = async (event: MessageEvent<WorkerRequest>) => {
  const msg = event.data;
  if (msg.type === 'load') {
    const job = loadGraph(msg.url);
    loaded = job.catch(() => undefined);
    try {
      post({ id: msg.id, loaded: await job });
    } catch (err) {
      post({ id: msg.id, error: errorMessage(err), trap: isWasmTrap(err) });
    }
    return;
  }

  try {
    await loaded;
    if (!db) throw new Error('no graph loaded');
    const t = performance.now();
    const text = db.execute(msg.cypher, msg.params ? JSON.stringify(msg.params) : null);
    const envelope = normalize(text);
    const elapsedMs = performance.now() - t;
    if (envelope.error) post({ id: msg.id, error: envelope.error, envelope });
    else post({ id: msg.id, envelope, elapsedMs });
  } catch (err) {
    post({ id: msg.id, error: errorMessage(err), trap: isWasmTrap(err) });
  }
};
