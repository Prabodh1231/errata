# Errata

One sealed Relate graph file per exam cycle that traces any mark correction to every scholarship, prerequisite, certificate and rupee of redress it touches, verifiable offline by anyone who has the file.

**Try it in your browser, no install:** https://prabodh1231.github.io/errata/ (Relate runs as WebAssembly in the page; start with [the 11-second batch](https://prabodh1231.github.io/errata/#/batch/BATCH-CS204-B3) or [the stale certificate](https://prabodh1231.github.io/errata/#/cert/CERT-2026-0142)).

| Batch blast radius & escrow | Certificate verifier |
|---|---|
| [![Batch blast radius](docs/screenshots/batch.png)](docs/screenshots/batch.png) | [![Certificate verifier](docs/screenshots/cert.png)](docs/screenshots/cert.png) |

## Use case

A wrong mark at a university rarely stays a wrong mark. A clerk uploads the raw tally instead of the moderated sheet, a verifier approves the batch in 11 seconds, and the error spreads. Letter grades shift, so the SGPA drops under the merit-scholarship cutoff. A prerequisite clearance flips to BLOCKED, and the course it unlocks is blocked too. Provisional transcripts already sent to employers now print the wrong CGPA. When students complain, the clerk, the evaluator, the verifier and the controller's office each point at someone else, and refunds are negotiated case by case.

Errata answers the questions that need several hops through the graph:

- **Registrar / auditor:** Which students, scholarships, prerequisite clearances, certificates and escrow payouts does batch `BATCH-CS204-B3` affect, and which approval pattern caused it?
- **Ombudsman:** For dispute `DSP-0142-CS204-1`, whose fault was it, which ordinance applies, and is the payout on file the one the rules produce?
- **Employer:** The hash on this certificate checks out. Is what it prints still true?
- **Student:** Who touched my marks, and in what order? (Asked in plain language through a read-only MCP assistant.)

Which relationships matter:
- **Provenance**: `ENTERED`, `EVALUATED`, `VERIFIED`, `POSTED` and `IN_BATCH` on every score record.
- **Append-only history**: `SUPERSEDES` from each new version to the one it replaces.
- **Academic consequences**: `COMPUTES` → `AGGREGATES_INTO` → `DETERMINES`, plus `UNLOCKS` chains for prerequisites.
- **Credentials**: `CERTIFIED_BY`.
- **Redress**: `CHALLENGES`, `ATTRIBUTED_TO`, `TRIGGERED_BY_RULE`, `GENERATED`, `DRAWN_FROM`.

The data is synthetic: a fictional university and 200 students, rebuilt from seed 42. It includes four planted stories with known answers; [docs/scenarios.md](docs/scenarios.md) walks through each one.

## How it uses Relate

- **Mode:** single file (`data/exam_cycle_2026.rl`)
- **Why this mode:** an exam cycle is a record that gets *sealed and published*, not a live database. One file per cycle is one artefact. You can checksum it (`data/exam_cycle_2026.sha256`), attach it to a results notice, mirror it, and hand it to an ombudsman or a student. Anyone can open it with the `relate` CLI or `pip install relate-db`, with no server, account or API key, and without trusting the university's live systems. A `--read-only` open leaves the file byte-for-byte unchanged (verified), so the published SHA-256 keeps holding. Corrections are appended as new versions linked by `SUPERSEDES`, and next year's cycle gets a new file, so a past cycle is never edited in place.
  - One honest caveat: `.rl` bytes are not reproducible across rebuilds, because part names inside the file are random. Rebuilds are checked by a **graph fingerprint** instead (`data/exam_cycle_2026.fingerprint`): the SHA-256 of a canonical export of every node and relationship. `scripts/verify.py` rebuilds from seed and compares it.
- **What the graph models:** 4,021 nodes and 11,380 relationships for one exam cycle.

| Node | What it is |
|---|---|
| `Student`, `Staff` | 200 students; 12 staff with roles CLERK, EVALUATOR, VERIFIER, CONTROLLER |
| `EntryBatch` | a marks upload: source document hash, `moderation_applied`, kind ORIGINAL / REEVAL / AUDIT / CORRECTION |
| `ScoreRecord` | one append-only version of one mark (1,231 = 1,200 originals + 31 corrections) |
| `CourseGrade`, `SemesterStanding` | the letter grade a record computes; the SGPA/CGPA the grades aggregate into (re-versioned only when their value changes) |
| `Entitlement` | merit scholarship, Honours admission offer, CS351 → CS451 prerequisite clearances |
| `Certificate` | an issued provisional transcript: canonical document, SHA-256 `content_hash`, `verify_slug` |
| `Dispute`, `PolicyRule` | a challenge with its `fault_party`; the ordinance clauses that decide redress |
| `EscrowPool`, `EscrowPayout` | the year's ₹2,50,000 reserve; each decided refund + compensation |

```text
(Staff)-[:ENTERED|EVALUATED|VERIFIED|POSTED]->(ScoreRecord)-[:IN_BATCH]->(EntryBatch)
(Student)-[:HAS_RECORD]->(ScoreRecord)-[:SUPERSEDES]->(ScoreRecord)            // newer -> older
(ScoreRecord)-[:COMPUTES]->(CourseGrade)-[:AGGREGATES_INTO]->(SemesterStanding)
(SemesterStanding)-[:DETERMINES]->(Entitlement)                                // scholarship, admission
(CourseGrade)-[:UNLOCKS]->(Entitlement)-[:UNLOCKS]->(Entitlement)               // CS204 -> CS351 -> CS451
(SemesterStanding)-[:CERTIFIED_BY]->(Certificate)
(Student)-[:FILED]->(Dispute)-[:CHALLENGES|RESOLVED_BY]->(ScoreRecord)
(Dispute)-[:ATTRIBUTED_TO]->(Staff|Student)   (Dispute)-[:ROLLUP_OF]->(EntryBatch)
(Dispute)-[:TRIGGERED_BY_RULE]->(PolicyRule)
(Dispute)-[:GENERATED]->(EscrowPayout)-[:DRAWN_FROM]->(EscrowPool)
```

Every Cypher statement lives in [`src/errata/queries.py`](src/errata/queries.py). The CLI, the MCP server, the tests and the browser explorer all run those same strings. `scripts/verify.py` checks that `relate-db` (Python) and `@relate/relate-wasm` (browser engine, run in Node) return the same rows for all 20 of them. The money is computed by Cypher, not Python. The `liability` query proves harm only through superseded versions downstream of the challenged record, matches `PolicyRule` nodes, and returns refund + the highest compensation tier. The generator writes payouts by running it, and the verifier reruns it.

Relate capabilities used: single-file `.rl` store, read-only opens, explicit transactions and `UNWIND` bulk load, uniqueness constraints and indexes, variable-length paths (`SUPERSEDES*`, `UNLOCKS*1..4`, mixed `AGGREGATES_INTO|DETERMINES|UNLOCKS*`), `EXISTS` / `COUNT` / `COLLECT` subqueries, `CALL (x) { … UNION … }`, map projections, `relate clone` (compaction), `relate serve --mcp`, and the WebAssembly build.

## Setup and run

Prerequisites: Python 3.10+. Optional: the `relate` CLI for raw Cypher against the file, and Node 20+ for the browser explorer and the Python-vs-WASM parity check.

```bash
git clone https://github.com/Prabodh1231/errata.git && cd errata
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"
python scripts/verify.py
```

`verify.py` takes about 10 seconds. It checks the file's SHA-256, rebuilds the graph from seed 42 and compares fingerprints, checks counts, every planted number and all 37 payouts, prints the graph-vs-flat-search comparison, runs WASM parity (if `npm --prefix web install` has run), and runs pytest.

First results:

```bash
errata blast-radius BATCH-CS204-B3     # 18 students, 4 lost scholarships, 2 blocked from CS351/CS451, 3 stale certs, ₹97,000
errata explain STU-0142                # 58 -> 64 -> 76 with every staff touchpoint and both payouts
errata verify-cert CERT-2026-0142      # hash valid, verdict STALE, and the exact upstream path
errata trace DSP-0088-CS202-1          # student fault: grade changed, ₹0
errata audit                           # escrow utilisation and the 11-second verifier pattern
```

The same file with the stock Relate CLI ([install](https://relatedb.ai/docs/get-started/install/)). Always open it with `--read-only`:

```bash
relate --database ./data/exam_cycle_2026.rl --read-only \
  "MATCH p = (:ScoreRecord {record_id: 'SR-STU-0142-CS204-v3'})-[:SUPERSEDES*]->() RETURN [n IN nodes(p) | n.marks] AS marks ORDER BY length(p) DESC LIMIT 1"
```

**Ask it from Claude Code / Claude Desktop / Cursor (MCP).** `.mcp.json` registers two read-only servers on the same file:
- `errata`: five bounded tools (`explain_student_result`, `trace_fault_and_redress`, `batch_blast_radius`, `verify_certificate`, `audit_escrow_and_staff`). Each returns graph ids and paths, or `not found in cycle graph`.
- `relate`: the stock `relate serve --mcp stdio --read-only`, for free-form Cypher.

The `errata` entry runs `python`, so start Claude Code from a shell where the `.venv` above is activated (that is where the `mcp` package is installed). Alternatively, run `pip install -e ".[mcp]"` into whichever Python is first on your PATH. Then open the repo and ask: *"Why did STU-0142's CS204 mark change twice, and who pays?"* To run the server by hand: `python -m errata.mcp_server --store ./data/exam_cycle_2026.rl`.

`errata verify-cert` exits `0` for VALID, `3` for STALE and `4` for INVALID, so it can gate a script. Pass `--document cert.json` to check a presented document against the hash on file.

**Browser explorer (no install), live at https://prabodh1231.github.io/errata/.** `web/` loads the same graph into `@relate/relate-wasm` in a Web Worker. It shows three tabs (batch blast radius & escrow, student explain, certificate verifier), and every panel displays the exact Cypher and its engine time. Locally: `npm --prefix web install && npm --prefix web run dev`. The WebAssembly build opens `:memory:` and OPFS stores, not `.rl` files, so the page loads a canonical JSON export of the sealed file. Its fingerprint is shown in the header.

To rebuild the store yourself: `python scripts/generate_cycle.py`. It writes the `.rl`, `.sha256`, `.fingerprint` and the web export.

## Where the data lives

- `data/exam_cycle_2026.rl`: the persistent Relate store (single file, ~380 KB). Open it read-only.
- `data/exam_cycle_2026.sha256`: integrity seal of those exact bytes.
- `data/exam_cycle_2026.fingerprint`: reproducible hash of the graph's content (rebuild check).
- `web/public/data/exam_cycle_2026.seed.json`: the same graph exported for the browser engine; `queries.json` holds the named queries.

## Repository layout

```text
data/                 sealed store + checksum + fingerprint
scripts/              generate_cycle.py (seeded builder), verify.py (judge check)
src/errata/           domain.py, queries.py (all Cypher), store.py, service.py, cli.py, mcp_server.py
tests/                pytest: stories, escrow edge cases, provenance, certificates, MCP, graph vs flat
web/                  React + Vite explorer on @relate/relate-wasm
docs/                 scenarios.md (the four stories), relate-notes.md (verified Relate behaviour)
```

## Disclosures

- **Synthetic data.** Kaveri Valley University, its ordinances, staff and students are fictional. `scripts/generate_cycle.py` generates them from seed 42. The redress rules are modelled on the general shape of published re-evaluation ordinances, not copied from any real institution.
- **Libraries.** Relate (`relate-db`, `@relate/relate-wasm`, `relate` CLI), `mcp` (Python MCP SDK), `pytest`, React, Vite.
- **AI assistance.** Built with Claude Code (Anthropic), which wrote much of the code and documentation under the author's direction.

License: MIT.
