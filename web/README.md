# TraceGraph explorer

A zero-install, static page that loads the sealed TraceGraph store (`data/kvu_2026.rl`, Kaveri Valley
University, synthetic) into Relate, running as WebAssembly in a Web Worker, and explores it with the same
named Cypher queries the CLI and the MCP server run. Nothing leaves the browser, and no AI runs on the page.

| Screen | Route | What it answers | Named queries |
| --- | --- | --- | --- |
| Dashboard | `#/dashboard` | Where work piles up, who holds overdue files, which patterns recur across applications | `dashboard_kpis`, `finding_patterns`, `department_load`, `bottleneck_employees`, `bottleneck_steps`, `shared_documents`, `uncovered_absences` |
| Graph explorer | `#/explore/<id>` | Start from any node; expand, collapse, drag, zoom, search; properties and context for the selected node | `node`, `neighbours`, `search`, plus `employee_profile` + `employee_actions` (employees), `document_impact` (documents), `case_file` (cases) |
| Case file | `#/case/<app_id>` | The application, rule-based findings with their evidence highlighted in a focused drawing, the evidence list, and questions to ask Claude over MCP | `application_summary`, `findings`, `application_graph` |
| Timeline | `#/timeline/<app_id>` | Who recorded what and when, status changes, handoffs, documents; gaps drawn to scale | `application_summary`, `application_timeline`, `workflow_comparison` |
| Workflow | `#/workflow/<app_id>` | Expected steps beside what was recorded: done, late, out of order, skipped, waiting, overdue | `application_summary`, `workflow_comparison`, `application_timeline` |

The default route is `#/case/SCH-1024`. The **Application** picker in the navigation (named query
`applications`) switches the application the case file, timeline and workflow screens look at.

Every panel has a **Cypher** drawer with the exact named query, its parameters, the row count and the
engine's own time (`timings.elapsed_ms`). **Query console** (top right) runs free-form, read-only Cypher
against the same store; any named query can be opened in it and edited.

Findings and patterns are rule-based leads for review, not proof of misconduct. The page says what was
recorded and what has no record; it never decides who is at fault.

## Run it

```sh
cd web
npm ci
npm run dev        # http://localhost:5173
npm run build      # type-check + bundle into web/dist
npm run preview    # serve web/dist on http://localhost:4173
npm run lint
```

`predev` and `prebuild` run `npm run sync-data` first (see below), so a stale or mismatched data folder
fails the build instead of shipping.

## Where the data comes from

`python scripts/generate.py` (repo root) builds the store and writes the browser copies:

- `public/data/kvu_2026.seed.json`: the graph as canonical JSON (`tracegraph-seed/v1`), which the worker
  bulk-loads with batched `UNWIND`. The WASM build cannot open `.rl` files, hence the seed.
- `public/data/queries.json`: the named queries exported from `src/tracegraph/queries.py`. The page only
  runs these strings by name; there is no hand-written Cypher in the screens.

`scripts/sync-data.mjs` copies `data/kvu_2026.fingerprint` and `.sha256` next to the seed, checks that the
seed's graph content hashes to that fingerprint, and that `queries.json` has every query the screens use.
At runtime the worker recomputes the same SHA-256 in the browser; the header shows the graph size, the
load time (engine start, download, graph build), the fingerprint and whether it matches the sealed store,
and the snapshot time every waiting time is measured at (30 Sep 2026, 18:00 UTC).

## Parity with Python

```sh
npm run run-queries   # every named query on the WASM engine in Node -> ../.verify/wasm.json
```

`scripts/run_queries.mjs` loads the seed with the same loader the browser worker uses and runs each
named query with its default parameters; `scripts/verify.py` compares the rows with Python's.

## Source layout

```
src/engine/      Relate worker, client, seed loader, graph fingerprint
src/lib/         explorer context + useNamedQuery, hash routes, row types (the query contract),
                 visual vocabulary (label colours and shapes, severities, step states), formatting
src/components/  Panel + Cypher drawer, Console, ForceGraph (d3-force + SVG), Graph (layered SVG),
                 AppHeader, AppPicker, badges and chips
src/screens/     Dashboard, Explore, CaseFile, Timeline, WorkflowCompare
scripts/         sync-data, run_queries (parity)
```

The graph explorer and the case-file drawing use `d3-force` for the physics and React for the SVG. Node
colours are a categorical palette checked for colour-vision separation on this background; every label
also has its own shape, and every status colour comes with a word, so nothing is told by colour alone.
Fonts are Atkinson Hyperlegible Next and Mono, self-hosted through `@fontsource-variable` (no font CDN).

## Keyboard

- Tab through nodes in either drawing; **Enter** selects, **E** expands (explorer), **Esc** clears.
- Application picker: type to filter, **↑ ↓** to move, **Enter** to open, **Esc** to close.
- Query console: **Ctrl + Enter** runs, **Esc** closes.

## Deploying to GitHub Pages

`.github/workflows/pages.yml` lints and builds `web/`, then publishes `web/dist`. The build uses relative
asset URLs, so it works under any `/<repo>/` sub-path.
