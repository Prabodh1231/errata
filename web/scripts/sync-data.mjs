// Copy the sealed store's fingerprint files next to the seed the explorer loads,
// and check that the seed is the same graph. Runs before `dev` and `build`.
//
//   node web/scripts/sync-data.mjs
//
// data/exam_cycle_2026.fingerprint  "<sha256>  graph content of exam_cycle_2026.rl"
// data/exam_cycle_2026.sha256       "<sha256>  exam_cycle_2026.rl"
// web/public/data/exam_cycle_2026.seed.json  canonical export of the same store
//
// All three come from `python scripts/generate_cycle.py`. If the seed's graph
// content does not hash to the fingerprint, they are from different runs: fail.
import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { graphContentText } from '../src/engine/seed.ts';

const STEM = 'exam_cycle_2026';
const dataDir = fileURLToPath(new URL('../../data/', import.meta.url));
const publicDir = fileURLToPath(new URL('../public/data/', import.meta.url));

const fail = (msg) => {
  console.error(`sync-data: ${msg}`);
  process.exit(1);
};

for (const ext of ['fingerprint', 'sha256']) {
  const src = `${dataDir}${STEM}.${ext}`;
  if (!existsSync(src)) fail(`missing ${src}; run \`python scripts/generate_cycle.py\` from the repo root`);
  copyFileSync(src, `${publicDir}${STEM}.${ext}`);
}

const seedPath = `${publicDir}${STEM}.seed.json`;
if (!existsSync(seedPath)) fail(`missing ${seedPath}; run \`python scripts/generate_cycle.py\``);
const expected = readFileSync(`${dataDir}${STEM}.fingerprint`, 'utf8').trim().split(/\s+/)[0];
const content = graphContentText(readFileSync(seedPath, 'utf8'));
if (content === null) fail(`${seedPath} is not a canonical errata-seed/v1 export`);
const actual = createHash('sha256').update(content, 'utf8').digest('hex');
if (actual !== expected) {
  fail(`${STEM}.seed.json hashes to ${actual.slice(0, 12)}…, the fingerprint says ${expected.slice(0, 12)}…; ` +
    'regenerate both with `python scripts/generate_cycle.py`');
}
console.log(`sync-data: ${STEM} fingerprint ${expected.slice(0, 12)}… matches the seed`);
