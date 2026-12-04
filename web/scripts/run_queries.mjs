// Run every named query on the relate WASM engine in Node, for the Python-vs-WASM parity check.
//
//   node web/scripts/run_queries.mjs <seed.json> <queries.json> <out.json>
//
// Loads the seed with the same loader the browser worker uses (src/engine/seed.ts),
// runs each query in queries.json with its default params, and writes
//   {"<name>": {"rows": [...], "elapsed_ms": <engine elapsed_ms>}, ...}
// A query that errors is written as {"rows": null, "elapsed_ms": null, "error": "..."}
// and the script exits 1 after writing the file.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import init, { RelateDb } from '@relate/relate-wasm';
import { loadSeed, validateSeed } from '../src/engine/seed.ts';

const [seedPath, queriesPath, outPath] = process.argv.slice(2);
if (!seedPath || !queriesPath || !outPath) {
  console.error('usage: node web/scripts/run_queries.mjs <seed.json> <queries.json> <out.json>');
  process.exit(2);
}

const wasmPath = fileURLToPath(import.meta.resolve('@relate/relate-wasm/relate_bg.wasm'));
let t = performance.now();
await init({ module_or_path: readFileSync(wasmPath) });
const initMs = performance.now() - t;

const seed = validateSeed(JSON.parse(readFileSync(resolve(seedPath), 'utf8')));
const queries = JSON.parse(readFileSync(resolve(queriesPath), 'utf8'));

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
for (const q of queries) {
  const params = q.params && Object.keys(q.params).length > 0 ? JSON.stringify(q.params) : null;
  const env = JSON.parse(db.execute(q.cypher, params));
  if (env.error) {
    failed++;
    out[q.name] = { rows: null, elapsed_ms: null, error: env.error };
    console.error(`  ${q.name}: ERROR ${env.error}`);
  } else {
    const elapsed = env.timings?.elapsed_ms ?? env.elapsed_ms ?? null;
    out[q.name] = { rows: env.rows, elapsed_ms: elapsed };
    console.error(`  ${q.name}: ${env.rows.length} rows, ${elapsed?.toFixed?.(2) ?? '?'} ms`);
  }
}
db.free();

mkdirSync(dirname(resolve(outPath)), { recursive: true });
writeFileSync(resolve(outPath), JSON.stringify(out, null, 1) + '\n');
console.error(`wrote ${outPath} (${queries.length} queries, ${failed} failed)`);
process.exit(failed ? 1 : 0);
