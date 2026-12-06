// Copy the sealed store's fingerprint files next to the seed the explorer loads,
// and check that the seed is the same graph. Runs before `dev` and `build`.
//
//   node web/scripts/sync-data.mjs
//
// data/kvu_2026.fingerprint             "<sha256>  graph content of kvu_2026.rl"
// data/kvu_2026.sha256                  "<sha256>  kvu_2026.rl"
// web/public/data/kvu_2026.seed.json    canonical export of the same store (tracegraph-seed/v1)
// web/public/data/queries.json          the named queries from src/tracegraph/queries.py
//
// All of them come from `python scripts/generate.py`. If the seed's graph content does not
// hash to the fingerprint, they are from different runs: fail rather than ship a mismatch.
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { graphContentText } from '../src/engine/seed.ts';

const STEM = 'kvu_2026';
const FORMAT = 'tracegraph-seed/v1';
const dataDir = fileURLToPath(new URL('../../data/', import.meta.url));
const publicDir = fileURLToPath(new URL('../public/data/', import.meta.url));
const regenerate = 'run `python scripts/generate.py` from the repo root';

const fail = (msg) => {
  console.error(`sync-data: ${msg}`);
  process.exit(1);
};

mkdirSync(publicDir, { recursive: true });
for (const ext of ['fingerprint', 'sha256']) {
  const src = `${dataDir}${STEM}.${ext}`;
  if (!existsSync(src)) fail(`missing ${src}; ${regenerate}`);
  copyFileSync(src, `${publicDir}${STEM}.${ext}`);
}

const seedPath = `${publicDir}${STEM}.seed.json`;
if (!existsSync(seedPath)) fail(`missing ${seedPath}; ${regenerate}`);
const queriesPath = `${publicDir}queries.json`;
if (!existsSync(queriesPath)) fail(`missing ${queriesPath}; ${regenerate}`);

const seedText = readFileSync(seedPath, 'utf8');
const format = /^\{"format":"([^"]*)"/.exec(seedText)?.[1];
if (format !== FORMAT) fail(`${seedPath} has format ${JSON.stringify(format ?? null)}, expected ${FORMAT}; ${regenerate}`);

const expected = readFileSync(`${dataDir}${STEM}.fingerprint`, 'utf8').trim().split(/\s+/)[0];
const content = graphContentText(seedText);
if (content === null) fail(`${seedPath} is not a canonical ${FORMAT} export`);
const actual = createHash('sha256').update(content, 'utf8').digest('hex');
if (actual !== expected) {
  fail(
    `${STEM}.seed.json hashes to ${actual.slice(0, 12)}…, the fingerprint says ${expected.slice(0, 12)}…; ` +
      `regenerate both: ${regenerate}`,
  );
}

let queries;
try {
  queries = JSON.parse(readFileSync(queriesPath, 'utf8'));
} catch (err) {
  fail(`${queriesPath} is not valid JSON: ${err.message}`);
}
if (!Array.isArray(queries) || queries.some((q) => typeof q?.name !== 'string' || typeof q?.cypher !== 'string')) {
  fail(`${queriesPath} must be a list of {name, title, description, cypher, params}`);
}

// The website runs these by name; warn (don't fail) if one it uses is missing.
const used = [
  'dashboard_kpis',
  'department_load',
  'bottleneck_employees',
  'bottleneck_steps',
  'findings',
  'finding_patterns',
  'application_summary',
  'application_timeline',
  'workflow_comparison',
  'application_graph',
  'shared_documents',
  'document_impact',
  'uncovered_absences',
  'employee_profile',
  'employee_actions',
  'case_file',
  'node',
  'neighbours',
  'search',
  'applications',
];
const names = new Set(queries.map((q) => q.name));
const missing = used.filter((n) => !names.has(n));
if (missing.length) console.warn(`sync-data: warning: queries.json has no ${missing.join(', ')}; those panels will show an error`);

console.log(`sync-data: ${STEM} fingerprint ${expected.slice(0, 12)}… matches the seed; ${queries.length} named queries`);
