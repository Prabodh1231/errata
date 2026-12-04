# Devpost submission kit

## Project description (paste into Devpost)

**Errata** seals each university exam cycle into one Relate graph file (`exam_cycle_2026.rl`). With that file, a registrar, auditor, ombudsman, employer or student can trace any mark correction end to end, offline. The trace covers who entered, evaluated, verified and posted each mark; which scholarships, prerequisite clearances and issued certificates the correction changed; and the refund and compensation the ordinance owes.

**The problem.** A single bad upload cascades. In our planted case, a clerk uploads raw marks instead of the moderated sheet, and a verifier approves the batch in 11 seconds. The result: 18 marks wrong, 4 students below the merit-scholarship cutoff, 2 students blocked from Machine Learning and the Advanced ML course it unlocks, and 3 transcripts already in employers' hands now printing the wrong grades. Today each office blames another, and refunds are negotiated one by one.

**What connects to what.** The model has 12 node labels and 20 relationship types:
- Staff `ENTERED / EVALUATED / VERIFIED / POSTED` each append-only `ScoreRecord`.
- Corrections add a new version that `SUPERSEDES` the old one, so nothing is overwritten.
- Records `COMPUTE` grades, grades `AGGREGATE_INTO` a semester standing, standings `DETERMINE` entitlements and are `CERTIFIED_BY` certificates, and grades `UNLOCK` prerequisite chains.
- Disputes `CHALLENGE` a record, are `ATTRIBUTED_TO` a staff member or the student, are `TRIGGERED_BY_RULE` ordinance clauses, and `GENERATE` payouts `DRAWN_FROM` the year's escrow pool.

**What it does.**
1. **Blast radius.** From one batch, a single Cypher traversal returns every affected student and the totals: flipped scholarships, blocked prerequisites (through `UNLOCKS*`), stale certificates and the escrow draw. A second query finds the clerk-verifier pair behind 70% of the cycle's institute-fault disputes, without being told who to look at.
2. **Deterministic redress.** The money is decided in Cypher, not Python. Harm counts only when it is proven through superseded versions downstream of the challenged record, and `PolicyRule` nodes set the amounts. Four edge cases are covered: institute fault with material harm, institute fault without a grade change (fee refund only), student fault (₹0 even though the grade changed), and a batch rollup that opens every record in a faulty batch automatically. The auditor re-runs the query, and it matches all 37 stored payouts.
3. **Certificate verification that looks upstream.** A transcript whose SHA-256 still matches is reported STALE when a score three hops upstream was later corrected. The answer includes the exact correction path and the replacement certificate. Edit any field of the document and the verdict is INVALID.
4. **A read-only MCP assistant.** Five bounded tools answer "why did my mark change?" from Claude Code, Claude Desktop or Cursor, with node ids and paths, or "not found in cycle graph".

**Why Relate, in single-file mode.** An exam cycle is a record you publish, not a service you run. One `.rl` file can be checksummed, mirrored and handed to anyone. The `relate` CLI, `pip install relate-db` or the browser's WebAssembly build open it with no server and no account. A read-only open never changes a byte, so the published SHA-256 keeps holding. Because the WASM build opens only in-memory and OPFS stores, the browser explorer loads a canonical export of the same file. Its fingerprint matches a fresh rebuild, and every named query returns the same rows in Python and in WASM.

**Try it in under a minute:** `pip install -e ".[dev]" && python scripts/verify.py`, then `errata blast-radius BATCH-CS204-B3`.

**Disclosures.** All data is synthetic (fictional university, seeded and reproducible). Relate capabilities used: single-file store, read-only opens, transactions and bulk `UNWIND`, constraints and indexes, variable-length paths, `EXISTS`/`COUNT`/`COLLECT` subqueries, `relate clone`, `relate serve --mcp`, the WebAssembly build. Third-party libraries: `mcp` (Python SDK), `pytest`, React, Vite. Built with the help of Claude Code (Anthropic) as an AI coding assistant.

## Demo video script (target 100 s, screen capture, no music needed)

| t | Screen | Voice-over |
|---|---|---|
| 0-10 | README hero line, then `data/exam_cycle_2026.rl` in the file tree | "This is one exam cycle at a university, sealed into one Relate file. Anyone can check it, offline." |
| 10-35 | Browser explorer, Batch tab, preset **BATCH-CS204-B3** with the graph and the Cypher drawer open | "A clerk uploaded raw marks, and the verifier approved them in 11 seconds. One traversal shows the damage: 18 marks, 4 lost scholarships, 2 students blocked from ML and Advanced ML, 3 stale transcripts, and ₹97,000 owed from escrow. The query ran in milliseconds, right here in the browser." |
| 35-45 | Staff-pairs table | "Without being told where to look, the graph finds that this one pair causes 70% of the institute's faults." |
| 45-65 | Certificate tab: **CERT-2026-0142**, hash ✓, verdict STALE, correction path highlighted; then "Forge it" → INVALID | "An employer checks a transcript. The hash is fine, but three hops upstream the mark was corrected twice: 58, then 64, then 76. STALE, and here is the re-issued certificate. Change one digit and it's INVALID." |
| 65-85 | Claude Code terminal: ask *"Why did STU-0142's CS204 mark change twice, and who pays?"* and show the MCP tool call | "Students ask in plain language. The read-only MCP tools answer with graph paths: who touched each version, which ordinance applies, ₹6,000 and ₹2,000." |
| 85-100 | Terminal: `python scripts/verify.py` scrolling to "22/22 checks passed" | "Judges can rebuild it from seed, check the fingerprint and recompute every payout with one command. Errata, on Relate." |

## Before submitting

- [x] Create the public GitHub repo and push.
- [x] Add topics `relate` and `relate-neo4j-hackathon` (gear icon next to *About*).
- [x] Enable GitHub Pages (Settings → Pages → Source: GitHub Actions) and put the live URL in the README: https://prabodh1231.github.io/errata/
- [x] Replace `<this repo>` in the README's clone command.
- [ ] Record the video (1-2 min), upload it publicly, and link it on Devpost.
- [ ] On a fresh clone: `pip install -e ".[dev]"`, `npm --prefix web install`, then `python scripts/verify.py`. It should report all checks passed.
