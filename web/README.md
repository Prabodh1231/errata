# Errata explorer

A zero-install, static page that loads the sealed exam cycle (`data/exam_cycle_2026.rl`)
into relate, running as WebAssembly in a worker, and explores it with the same named Cypher
queries the CLI and MCP server run. Nothing leaves the browser.

| Tab | What it answers | Named queries |
| --- | --- | --- |
| Batch blast radius & escrow | Who entered and approved a batch, everything downstream of it, which clerk/verifier pair rushes, where the redress money went | `batch_root_cause`, `batch_blast_summary`, `batch_blast_radius`, `staff_pairs`, `escrow_summary`, `escrow_breakdown`, `escrow_by_root_cause` |
| Student explain | Every version of a student's record, the correction chains, disputes and what they paid | `student_profile`, `student_records`, `student_chains`, `student_standings`, `student_entitlements`, `student_disputes`, `student_certificates` |
| Certificate verifier | Is a presented certificate VALID, STALE or INVALID, and the correction path that made it stale | `certificate_provenance` |

Screenshots: [`docs/screenshots/batch.png`](../docs/screenshots/batch.png),
[`student.png`](../docs/screenshots/student.png), [`cert.png`](../docs/screenshots/cert.png).

Every panel has a **Cypher** drawer with the exact query, its parameters and the engine time
(`timings.elapsed_ms`). **Query console** runs free-form, read-only Cypher against the same store.
Deep links: `#/batch/BATCH-CS204-B3`, `#/student/STU-0142`, `#/cert/CERT-2026-0142`.

## Run it

```sh
cd web
npm ci
npm run dev        # http://localhost:5173
npm run build      # type-check + bundle into web/dist
npm run preview    # serve web/dist on http://localhost:4173
npm run lint
```

`predev` and `prebuild` run `npm run sync-data` first (see below), so a stale or mismatched
data folder fails the build instead of shipping.

## Where the data comes from

`python scripts/generate_cycle.py` (repo root) builds the store and writes the browser copies:

- `public/data/exam_cycle_2026.seed.json`: the graph as canonical JSON (`errata-seed/v1`),
  which the worker bulk-loads. The WASM build cannot open `.rl` files, hence the seed.
- `public/data/queries.json`: the named queries exported from `src/errata/queries.py`. The page
  only ever runs these strings; there is no hand-written duplicate Cypher in the UI.

`scripts/sync-data.mjs` copies `data/exam_cycle_2026.fingerprint` and `.sha256` next to the seed
and checks that the seed's graph content hashes to that fingerprint. At runtime the worker
recomputes the same SHA-256 in the browser; the header shows the fingerprint, whether it
matches, and the load time split into engine start, download and graph build.

`scripts/export_seed.py` exports any relate store to the seed format by hand;
`scripts/gen-synthetic-seed.mjs` writes a throwaway benchmark seed (gitignored).

## Parity with Python

```sh
node web/scripts/run_queries.mjs <seed.json> <queries.json> <out.json>
npm run run-queries   # the exam cycle, written to ../.verify/wasm.json
```

Runs every named query with its default parameters in Node against the same WASM engine and
writes `{name: {rows, elapsed_ms}}` (creating the output folder). `scripts/verify.py` compares
that file with the Python results row for row.

## Certificate hashing

The verifier recomputes the certificate's content hash in the browser: canonical JSON identical
to Python's `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`, then
SHA-256 (`src/lib/canonical.ts`). Numbers keep their source text and are re-printed the way
Python would (ints as ints, floats in `repr` form), so an edited document only changes the hash
where its content changed. **Forge it** raises the CGPA by 1.00 to show an INVALID verdict.

## Source layout

```
src/engine/     relate worker, client, seed loader, graph fingerprint
src/lib/        canonical JSON + SHA-256, formatting (₹ in Indian grouping), read-only guard
src/components/ Graph (SVG layered layout with path highlighting), Panel + Cypher drawer,
                Console, Lookup (id box + presets)
src/tabs/       BatchTab, StudentTab, CertificateTab
scripts/        sync-data, run_queries (parity), export_seed, gen-synthetic-seed
```

Fonts are Atkinson Hyperlegible Next and Mono, self-hosted through `@fontsource-variable`
(no font CDN). The only other runtime dependencies are React and `@relate/relate-wasm`.

## Deploying to GitHub Pages

`.github/workflows/pages.yml` runs on pushes to `main` that touch `web/` or `data/` (or by hand):
it lints and builds `web/`, then publishes `web/dist` with `actions/upload-pages-artifact` and
`actions/deploy-pages`. Set the repository's Pages source to **GitHub Actions** once. The build
uses relative asset URLs, so it works under any `/<repo>/` sub-path.

The first visit downloads about 3 MB gzipped, almost all of it the relate engine (7.3 MB,
2.7 MB gzipped); the seed is 2.8 MB (0.2 MB gzipped). Load takes about 1 to 2 s on a laptop,
most of it building the graph.
