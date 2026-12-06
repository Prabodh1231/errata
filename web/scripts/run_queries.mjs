// Run TraceGraph's named queries on the relate WASM engine in Node, for the Python-vs-WASM parity check.
//
//   node web/scripts/run_queries.mjs <seed.json> <queries.json> <out.json> [cases.json]
//
// Loads the seed with the same loader the browser worker uses (src/engine/seed.ts) and runs
// either every query in queries.json with its default params, or the cases listed in
// cases.json: [{"key": "workflow_comparison@HST-4410", "name": "workflow_comparison",
// "params": {"app_id": "HST-4410"}}, ...] (params are merged over the query's defaults).
// Writes {"<key>": {"rows": [...], "elapsed_ms": <engine elapsed_ms>}, ...}.
// A case that errors is written as {"rows": null, "elapsed_ms": null, "error": "..."}
// and the script exits 1 after writing the file.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import init, { RelateDb } from '@relate/relate-wasm';
import { loadSeed, validateSeed } from '../src/engine/seed.ts';

const [seedPath, queriesPath, outPath, casesPath] = process.argv.slice(2);
if (!seedPath || !queriesPath || !outPath) {
  console.error('usage: node web/scripts/run_queries.mjs <seed.json> <queries.json> <out.json> [cases.json]');
  process.exit(2);
}

const wasmPath = fileURLToPath(import.meta.resolve('@relate/relate-wasm/relate_bg.wasm'));
let t = performance.now();
await init({ module_or_path: readFileSync(wasmPath) });
const initMs = performance.now() - t;

const seed = validateSeed(JSON.parse(readFileSync(resolve(seedPath), 'utf8')));
const queries = JSON.parse(readFileSync(resolve(queriesPath), 'utf8'));
const byName = new Map(queries.map((q) => [q.name, q]));
const cases = casesPath
  ? JSON.parse(readFileSync(resolve(casesPath), 'utf8'))
  : queries.map((q) => ({ key: q.name, name: q.name, params: {} }));

const db = new RelateDb();
t = performance.now();
const counts = loadSeed((q, p) => db.execute(q, p), seed);
const loadMs = performance.now() - t;
console.error(
  `loaded ${counts.nodes} nodes, ${counts.relationships} relationships ` +
    `(engine init ${initMs.toFixed(0)} ms, seed load ${loadMs.toFixed(0)} ms)`,
);

const out = {};
let failed = 0;
for (const c of cases) {
  const q = byName.get(c.name);
  if (!q) {
    failed++;
    out[c.key] = { rows: null, elapsed_ms: null, error: `unknown query ${c.name}` };
    continue;
  }
  const params = { ...(q.params ?? {}), ...(c.params ?? {}) };
  const env = JSON.parse(db.execute(q.cypher, Object.keys(params).length ? JSON.stringify(params) : null));
  if (env.error) {
    failed++;
    out[c.key] = { rows: null, elapsed_ms: null, error: env.error };
    console.error(`  ${c.key}: ERROR ${env.error}`);
  } else {
    const elapsed = env.timings?.elapsed_ms ?? env.elapsed_ms ?? null;
    out[c.key] = { rows: env.rows, elapsed_ms: elapsed };
    console.error(`  ${c.key}: ${env.rows.length} rows, ${elapsed?.toFixed?.(2) ?? '?'} ms`);
  }
}
db.free();

mkdirSync(dirname(resolve(outPath)), { recursive: true });
writeFileSync(resolve(outPath), JSON.stringify(out, null, 1) + '\n');
console.error(`wrote ${outPath} (${cases.length} cases, ${failed} failed)`);
process.exit(failed ? 1 : 0);
