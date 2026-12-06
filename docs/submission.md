# Devpost submission kit

## Project description (paste into Devpost)

**TraceGraph** puts an organisation's paperwork into one Relate graph file: who did what, when, under which rule, and what it affected. An administrator can ask why an application is stuck, which approvals are missing, or what else a misused document touched. Each answer comes with the chain of records behind it, in the browser, on the command line, or from Claude through MCP.

**The problem.** Applications pass from desk to desk, and when one stalls or an approval gets skipped, the facts are spread across the tools each office uses. In our planted case, Rahul applies for a scholarship on 1 July. A clerk checks his documents two days later and passes the file to an officer. Then nothing. Three months later nobody can say why. TraceGraph answers in one query:
- the department review step was never recorded;
- the officer holding the file went on medical leave the next day, and no cover was assigned;
- he now holds 12 overdue files, while nobody else holds more than one.

**What connects to what.** 13 node labels and 28 relationship types:
- Actions are nodes. Each one connects to its actor (`PERFORMED`), the file (`AFFECTED`), the prescribed step (`AT_STEP`), the next holder (`HANDED_TO`), its evidence (`SUPPORTED_BY`), its decision (`PRODUCED`) and the action before it (`NEXT_ACTION`).
- Workflows are graphs too: steps with deadlines (`HAS_STEP`, `NEXT_STEP`), owned by departments, required by policies.
- Documents are stored once per file, so a file reused by different students is one node with several uploaders.
- Absences (`TOOK`) and cover (`COVERED_BY`) explain why a file sat still.

**What it does.**
1. **Case file:** for any application, rule-based findings written as sentences, each citing the nodes it rests on, beside a focused drawing of the records and the evidence list.
2. **Accountability timeline and workflow comparison:** recorded steps beside the prescribed ones, with long gaps drawn to scale. A step can be skipped, recorded out of order, done late or overdue, or required only above an amount.
3. **Bottlenecks and patterns, found without being told where to look:**
   - one officer's queue;
   - three refunds over ₹50,000 approved and paid out by the same accountant with no second signature (₹1,86,500);
   - four hostel allotments recorded before their documents were checked, all by one officer.
4. **Impact analysis:** one income certificate turned up on four applications from three students. From that one document node, the graph reaches every application, decision and payment that relied on it: ₹80,000 paid, ₹40,000 pending.
5. **Ask Claude:** seven read-only MCP tools answer in plain language with node ids. Each answer separates recorded facts from missing records, and every answer says deviations are leads for review, not proof of misconduct.

**Why Relate, in single-file mode.** An investigation is only as good as the trust in its records. One `.rl` file can be sealed with a checksum, handed to an auditor, and opened read-only by anyone with the `relate` CLI, `pip install relate-db` or the browser's WebAssembly build. There is no server, no account, and no access needed to the organisation's systems. All 21 queries live in one module. They return identical rows in Python and in the browser, and the findings, including their sentences, are computed in Cypher.

**Try it in under a minute:** `pip install -e ".[dev]" && python scripts/verify.py`, then `tracegraph investigate SCH-1024`.

**Disclosures.**
- All data is synthetic: a fictional university, seeded and reproducible.
- Third-party libraries: `mcp` (Python SDK), `pytest`, React, Vite, d3-force.
- Built with the help of Claude Code (Anthropic) as an AI coding assistant.

## Demo video script (target 100 s, screen capture)

| t | Screen | Voice-over |
|---|---|---|
| 0-10 | README hero line, then `data/kvu_2026.rl` in the file tree | "This is a university's paperwork for one term: every application, action, document, decision and rule, in one Relate file." |
| 10-35 | Browser, `#/case/SCH-1024`. Hover the high finding so its evidence lights up in the drawing | "Rahul's scholarship has been stuck for three months. The graph says why: the review step was never recorded, and the officer holding the file went on leave the next day with no cover. These are rule-based findings, each pointing at the records it rests on." |
| 35-50 | Timeline tab: the 89-day gap drawn to scale; then Workflow tab | "Here is the same file as a timeline and against its prescribed workflow: two steps done, one overdue by 82 days." |
| 50-70 | Dashboard: patterns list, then "who is holding open files" | "Nobody told it where to look. The same officer holds 12 overdue files. Three large refunds were approved and paid out by one accountant with no second signature. Four hostel rooms were allotted before the documents were checked." |
| 70-82 | Explorer at `#/explore/DOC-4481`, expand the certificate | "One income certificate, uploaded by three students on four applications. ₹80,000 is already paid out." |
| 82-94 | Claude Code: ask "Why was SCH-1024 delayed, and is anything else stuck the same way?" and show the MCP tool call | "Ask in plain language. The read-only MCP tools answer with node ids, and separate what was recorded from what is missing." |
| 94-100 | Terminal: `python scripts/verify.py` ending at "24/24 checks passed" | "Judges can rebuild it from seed and check every answer with one command. TraceGraph, on Relate." |

## Before submitting

- [ ] Push the `tracegraph` branch and merge it into `main` (GitHub Pages deploys from `main`).
- [ ] Check the live site after the Pages run, and on a fresh clone: `pip install -e ".[dev]"`, `npm --prefix web install`, `python scripts/verify.py`.
- [ ] Record the video (1-2 min), upload it publicly, and link it on Devpost.
- [ ] Update the Devpost entry: name, description above, repo link, live link.
