# TraceGraph

**Understand the connections. Reconstruct the events. Establish accountability.**

TraceGraph puts an organisation's paperwork into one Relate graph file: who did what, when, under which rule, and what it affected. Ask it why an application is stuck, which approvals are missing, or what else a bad document touched. It answers with the chain of records behind the answer. You can explore it in the browser, from the command line, or by asking Claude through MCP.

**Try it in your browser, no install:** https://prabodh1231.github.io/errata/ (Relate runs as WebAssembly in the page; start with [Rahul's stalled scholarship](https://prabodh1231.github.io/errata/#/case/SCH-1024)).

| Case file: findings, evidence and the graph together | Dashboard: bottlenecks and patterns |
|---|---|
| [![Case file](docs/screenshots/tracegraph-case-file.png)](docs/screenshots/tracegraph-case-file.png) | [![Dashboard](docs/screenshots/tracegraph-dashboard.png)](docs/screenshots/tracegraph-dashboard.png) |

## Use case

Universities, banks, hospitals and government offices run on applications that pass from desk to desk. When one gets stuck, or an approval gets skipped, the facts are spread across the tools each office uses. Reconstructing what happened takes days of asking around, and everyone involved remembers it differently.

Take Rahul's scholarship application, SCH-1024. He applied on 1 July. A clerk checked his documents two days later and passed the file to a department officer. Then nothing. Three months on, the office can't say why. TraceGraph can, in one query: the department review step was never recorded. The officer holding the file went on medical leave the next day, and no cover was assigned. He now holds 12 overdue scholarship files, more than anyone else in the university.

TraceGraph answers questions that need several hops through the records:

- **Registrar:** Why was this application delayed, and who holds it now?
- **Auditor:** Which approvals required by policy have no record? Do the gaps share a person, a step, a week?
- **Head of department:** Where are the bottlenecks, by person, by step, by department?
- **Investigator:** This document turned out to be misused. Which applications, decisions and payments relied on it?
- **Anyone, in plain language:** through Claude Code or Claude Desktop with TraceGraph's read-only MCP tools.

TraceGraph reports what was recorded and what is missing. A deviation from the workflow is a lead for review, never proof of misconduct, and every screen and tool says so.

Which relationships matter:
- **Who did what:** `PERFORMED`, `AFFECTED`, `HANDED_TO`, and the `NEXT_ACTION` chain per application. Actions are nodes, so each one connects to its actor, the file, the step, the evidence, the decision and the action before it.
- **What should have happened:** `FOLLOWS`, `HAS_STEP`, `NEXT_STEP`, `AT_STEP`, `REQUIRED_BY`, `GOVERNED_BY`.
- **Evidence and decisions:** `SUPPORTED_BY`, `HAS_DOCUMENT`, `UPLOADED`, `PRODUCED`, `MADE`, `DECIDES`, `CITES`.
- **People and availability:** `WORKS_IN`, `REPORTS_TO`, `TOOK` (absence), `COVERED_BY`.
- **Complaints and investigations:** `RAISED`, `CONCERNS`, `INVOLVES`.

The data is synthetic: a fictional university with 200 students and 40 staff, rebuilt from seed 42. Five planted stories have known answers. [docs/scenarios.md](docs/scenarios.md) walks through each one.

## How it uses Relate

- **Mode:** single file (`data/kvu_2026.rl`)
- **Why this mode:** an investigation is only as good as the trust in its records. One file can be sealed with a checksum (`data/kvu_2026.sha256`), handed to an auditor or ombudsman, and opened by anyone with the `relate` CLI, `pip install relate-db`, or the browser build. It needs no server, account or access to the organisation's live systems. A `--read-only` open leaves the file byte-for-byte unchanged, so the published checksum keeps holding. For an office without an IT team, an embedded database is also the only kind it can realistically run.
  - Rebuilds are checked by a **graph fingerprint** (`data/kvu_2026.fingerprint`): the SHA-256 of a canonical export of every node and relationship. `.rl` bytes are not reproducible across rebuilds, because part names inside the file are random. `scripts/verify.py` rebuilds from seed and compares fingerprints.
- **What the graph models:** 2,510 nodes and 9,353 relationships (13 labels, 28 relationship types) for one university's applications from June to September 2026.

| Node | What it is |
|---|---|
| `Organization`, `Department`, `Employee`, `Student` | the university, 6 offices, 40 staff with roles, 200 students |
| `Application` | a scholarship, fee refund, hostel allotment, transcript, bonafide certificate or re-evaluation request |
| `Action` | one recorded step: who, when, what, status before and after, reason, who gets the file next |
| `Workflow`, `WorkflowStep`, `Policy` | the prescribed process per application type, with deadlines and the rules that require each step |
| `Document`, `Decision` | evidence, one node per distinct file; approvals and rejections with the policy they cite |
| `Case`, `Absence` | complaints and investigations; staff leave and who covered it |

```text
(Student)-[:SUBMITTED]->(Application)-[:FOLLOWS]->(Workflow)-[:HAS_STEP]->(WorkflowStep)-[:NEXT_STEP]->(WorkflowStep)
(Employee|Student)-[:PERFORMED]->(Action)-[:AFFECTED]->(Application)      (Action)-[:NEXT_ACTION]->(Action)
(Action)-[:AT_STEP]->(WorkflowStep)-[:REQUIRED_BY]->(Policy)              (Action)-[:HANDED_TO]->(Employee)
(Action)-[:SUPPORTED_BY]->(Document)<-[:UPLOADED]-(Student)               (Application)-[:HAS_DOCUMENT]->(Document)
(Action)-[:PRODUCED]->(Decision)<-[:MADE]-(Employee)                      (Decision)-[:DECIDES]->(Application)
(Decision)-[:CITES]->(Policy)                                             (Employee)-[:WORKS_IN]->(Department)
(Employee)-[:TOOK]->(Absence)-[:COVERED_BY]->(Employee)                   (Case)-[:CONCERNS|INVOLVES]->(...)
```

Every Cypher statement lives in [`src/tracegraph/queries.py`](src/tracegraph/queries.py): 21 named queries. The CLI, the MCP server, the tests and the browser explorer run the same strings. `scripts/verify.py` checks that `relate-db` (Python) and `@relate/relate-wasm` (the browser engine, run in Node) return the same rows for all of them. The findings themselves are computed in Cypher, including the sentence each one prints, so every surface shows the same answer.

The five capabilities from the brief, each a real graph query:
1. **Multi-hop traversal:** application → actions → actors → departments, decisions → policies.
2. **Bottleneck detection:** who holds which open files, how long each step really takes against its deadline.
3. **Pattern discovery:** findings grouped by type, with the person who appears in most of them.
4. **Workflow verification:** each application's recorded steps compared with its prescribed workflow, including steps required only above an amount.
5. **Impact analysis:** from one document, every application, decision and payment that relied on it.

Relate capabilities used: single-file `.rl` store, read-only opens, an explicit transaction with `UNWIND` bulk load, uniqueness constraints and indexes, `EXISTS` / `COUNT` / `COLLECT` subqueries, scoped `CALL (x) { … UNION … }` and `OPTIONAL CALL`, temporal arithmetic (`datetime`, `duration.inSeconds`), `percentileCont`, `relate clone` (compaction), `relate serve --mcp`, and the WebAssembly build.

## Setup and run

Prerequisites: Python 3.10+. Optional: the `relate` CLI for raw Cypher against the file, and Node 20+ for the browser explorer and the Python-vs-WASM parity check.

```bash
git clone https://github.com/Prabodh1231/errata.git && cd errata
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"
python scripts/verify.py
```

`verify.py` takes about 30 seconds. It:
- checks the file's SHA-256;
- rebuilds the graph from seed 42 and compares fingerprints;
- checks the counts and every planted answer;
- prints a graph-vs-flat-search comparison;
- runs Python-vs-WASM parity on all 21 queries (if `npm --prefix web install` has run);
- runs pytest (144 tests).

`--quick` skips the rebuild, parity and tests.

First results:

```bash
tracegraph investigate SCH-1024     # stuck at department review with EMP-017 since 3 Jul; uncovered leave; open complaint
tracegraph bottlenecks              # EMP-017 holds 12 overdue files; nobody else holds more than 1
tracegraph patterns                 # skipped second approvals, approve-before-verify, a shared certificate
tracegraph impact DOC-4481          # 4 applications, 3 students, ₹80,000 paid, ₹40,000 pending
tracegraph workflow HST-4410        # approved before verification, then rejected without a reopen
```

The same file with the stock Relate CLI ([install](https://relatedb.ai/docs/get-started/install/)). Always open it with `--read-only`:

```bash
relate --database ./data/kvu_2026.rl --read-only \
  "MATCH (a:Application {id: 'SCH-1024'})<-[:AFFECTED]-(x:Action)-[:HANDED_TO]->(e:Employee) RETURN x.at AS at, x.kind AS kind, e.name AS handed_to ORDER BY at"
```

**Ask Claude (MCP).** `.mcp.json` registers two read-only servers on the same file:
- `tracegraph`: seven bounded tools (`search_entities`, `investigate_application`, `find_bottlenecks`, `detect_patterns`, `trace_document_impact`, `employee_activity`, `case_file`). Each answer separates recorded facts from missing records, cites node ids, and carries the "leads, not proof" caveat.
- `relate`: the stock `relate serve --mcp stdio --read-only`, for free-form Cypher.

The `tracegraph` entry runs `python`, so start Claude Code from a shell where the `.venv` above is activated. Then ask: *"Why was SCH-1024 delayed, and is anything else stuck the same way?"* To run the server by hand: `python -m tracegraph.mcp_server --store ./data/kvu_2026.rl`.

**Browser explorer (no install), live at https://prabodh1231.github.io/errata/.** `web/` loads the same graph into `@relate/relate-wasm` in a Web Worker. It has five screens: dashboard, graph explorer, case file, accountability timeline and workflow comparison. Every panel shows its exact Cypher and engine time. To run it locally: `npm --prefix web install && npm --prefix web run dev`. The WebAssembly build opens `:memory:` and OPFS stores, not `.rl` files, so the page loads a canonical JSON export of the sealed file and checks its fingerprint in the header.

To rebuild the store yourself: `python scripts/generate.py`.

## Where the data lives

- `data/kvu_2026.rl`: the persistent Relate store (single file). Open it read-only.
- `data/kvu_2026.sha256`: integrity seal of those exact bytes.
- `data/kvu_2026.fingerprint`: reproducible hash of the graph's content (rebuild check).
- `web/public/data/kvu_2026.seed.json`: the same graph exported for the browser engine. `queries.json` holds the named queries.

## Repository layout

```text
data/                 sealed store + checksum + fingerprint
scripts/              generate.py (seeded builder), verify.py (judge check)
src/tracegraph/       domain.py, queries.py (all Cypher), store.py, service.py, cli.py, mcp_server.py
tests/                pytest: planted stories, findings, workflow states, CLI, MCP
web/                  React + Vite explorer on @relate/relate-wasm
docs/                 scenarios.md (the five stories), design.md (model and query contract), relate-notes.md
```

## Disclosures

- **Synthetic data.** Kaveri Valley University, its staff, students, policies and records are fictional, generated from seed 42 by `scripts/generate.py`. Any resemblance to real people is coincidental.
- **Libraries.** Relate (`relate-db`, `@relate/relate-wasm`, `relate` CLI), `mcp` (Python MCP SDK), `pytest`, React, Vite, d3-force.
- **AI assistance.** Built with Claude Code (Anthropic), which wrote much of the code and documentation under the author's direction.

License: MIT.
