# TraceGraph — build spec (branch `tracegraph`)

This is the contract between the Python side (data, queries, CLI, MCP, tests) and the web side (React explorer).
Both build against it in parallel. If something here is wrong or missing, change this file in the same edit as the code and say so in your report.

Product brief: TraceGraph connects employees, departments, applications, actions, documents, decisions, policies and workflows of an organisation in one Relate graph, so an administrator can see *who did what, when, under which rule, and what it affected*, and investigate delays, missing approvals and unusual patterns. Deviations are **leads for review, never proof of misconduct**: every surface says so.

Decisions already made (do not revisit):
- **Python + browser.** `relate-db` (Python) builds and queries the store; the website runs `@relate/relate-wasm` in a Web Worker on a JSON export. No Rust, no server, no PostgreSQL.
- **AI = MCP only.** Claude Code / Claude Desktop use TraceGraph's read-only MCP tools (plus the stock `relate serve --mcp`). No LLM calls from the website, no API keys anywhere.
- **One sealed store** `data/kvu_2026.rl`, opened read-only everywhere, sealed by `data/kvu_2026.sha256`; rebuilds checked by `data/kvu_2026.fingerprint` (SHA-256 of the canonical export). Same mechanism as the previous project (Errata, on `main`: `git show main:src/errata/store.py`, `git show main:scripts/verify.py`, `git show main:scripts/generate_cycle.py` are proven patterns to borrow).
- **All Cypher in one module** `src/tracegraph/queries.py`, exported to `web/public/data/queries.json`. The CLI, MCP server, tests and website run the same strings. Python and WASM must return identical rows.
- Read `docs/relate-notes.md` before writing Cypher: it lists what Relate 1.5 does and does not support (no `sha256()`, no apoc, `round` semantics, datetime `=` pitfalls, thread affinity, MCP 2.x API).

## 1. Files and ownership

| Path | Owner |
|---|---|
| `src/tracegraph/` (`__init__.py`, `domain.py`, `store.py`, `queries.py`, `service.py`, `cli.py`, `mcp_server.py`) | Python |
| `scripts/generate.py`, `scripts/verify.py`, `tests/`, `pyproject.toml`, `.mcp.json` | Python |
| `data/kvu_2026.{rl,sha256,fingerprint}` | Python (generated) |
| `web/public/data/kvu_2026.seed.json`, `web/public/data/queries.json` | Python (generated) |
| `web/scripts/run_queries.mjs` (Node WASM runner for the parity check) | Python |
| everything else under `web/` (`src/`, `index.html`, `package.json`, `scripts/sync-data.mjs`, `vite.config.ts`, `README.md`) | Web |
| `README.md`, `docs/` (except this file's sections you must update), `.github/` | Lead |

Nobody commits; the lead commits. Do not touch files you don't own.

## 2. Conventions

- Every node has `id` (domain id, globally unique, prefix tells the label) and `name` (human caption). A uniqueness constraint on `id` per label.
- Timestamps: ISO-8601 UTC strings in exactly this form `2026-07-03T06:10:00Z`. Never another format (string comparison must stay correct). Convert with `datetime(x)` in Cypher when doing arithmetic.
- Day counts in Cypher: `round(duration.inSeconds(datetime(a), datetime(b)).seconds / 86400.0, 1)` (float, 1 decimal). Check it returns the same in WASM.
- Money: integer rupees.
- **Snapshot time** `as_of = '2026-09-30T18:00:00Z'`. Every query that measures waiting time takes `$as_of` (default that value). Never use `datetime()` (now) — results must be reproducible. The Organization node stores it as `snapshot_at`.
- An application is **open** iff `closed_at IS NULL`.
- Seed: `tracegraph-seed/v1`, the same shape as Errata's (`{"format","nodes":[{"id","labels","properties"}],"relationships":[{"id","type","start_node","end_node","properties"}],"schema":[...]}`), node ids = the domain `id`, canonical JSON (sorted keys, no whitespace) so the browser can recompute the fingerprint (see `web/src/engine/seed.ts` `graphContentText`).
- Generator seed: 42. Deterministic build order.

## 3. Graph model

### Nodes (13 labels)

| Label | id example | Properties (besides `id`, `name`) |
|---|---|---|
| `Organization` | `ORG-KVU` | `snapshot_at` — "Kaveri Valley University" (fictional) |
| `Department` | `DEP-SWO` | `code` |
| `Employee` | `EMP-017` | `role` (CLERK, OFFICER, ACCOUNTANT, HEAD, DEPUTY_REGISTRAR, REGISTRAR), `title`, `dept_id`, `joined_on` |
| `Student` | `STU-0042` | `programme`, `year` |
| `Application` | `SCH-1024` | `type`, `status`, `amount` (int or absent), `submitted_at`, `closed_at` (absent if open), `student_id`, `workflow_id` |
| `Case` | `CASE-0031` | `kind` (COMPLAINT, INVESTIGATION), `status` (OPEN, RESOLVED), `opened_at`, `closed_at`, `summary` |
| `Action` | `ACT-SCH-1024-02` | `kind`, `at`, `subject_id` (app or case id), `from_status`, `to_status`, `reason`, `note`, `amount` (DISBURSE only) |
| `Document` | `DOC-4481` | `kind` (INCOME_CERT, MARKSHEET, BANK_PROOF, ID_PROOF, FEE_RECEIPT, MEDICAL_CERT, ALLOTMENT_LETTER), `sha256`, `ref_no`, `issued_by`, `holder_name` |
| `Decision` | `DEC-0101` | `outcome` (APPROVED, REJECTED), `at`, `amount`, `basis` |
| `Policy` | `POL-FIN-07` | `kind` (SLA, DOCUMENTS, APPROVAL, SEGREGATION, CONDUCT, ELIGIBILITY), `clause` (text), `threshold_amount`, `min_approvers`, `applies_to` (workflow id or `ALL`) |
| `Workflow` | `WF-SCH` | `app_type`, `sla_days` (end-to-end), `version` |
| `WorkflowStep` | `WF-SCH-3` | `code`, `seq`, `role`, `dept_id`, `sla_days`, `required` (bool), `min_amount` (absent, or: step required only when application `amount > min_amount`) |
| `Absence` | `ABS-0005` | `kind` (MEDICAL, EARNED, TRAINING), `starts_at`, `ends_at` |

Application `type` values / id prefixes / workflow: SCHOLARSHIP `SCH-` `WF-SCH`, FEE_REFUND `REF-` `WF-REF`, HOSTEL `HST-` `WF-HST`, TRANSCRIPT `TRN-` `WF-TRN`, BONAFIDE `BON-` `WF-BON`, REEVALUATION `REV-` `WF-REV`.
Application `status` values: SUBMITTED, IN_PROGRESS, RETURNED, APPROVED, REJECTED, COMPLETED, WITHDRAWN. It is the *recorded* status and can disagree with decisions (that is a finding).
Action `kind` values: SUBMIT, VERIFY, REVIEW, APPROVE, REJECT, RETURN, RESUBMIT, DISBURSE, PREPARE, SIGN, DISPATCH, ISSUE, EVALUATE, PUBLISH, NOTE, ESCALATE, REOPEN.
Action `name` example: `"Verify documents · SCH-1024"`. Application `name`: `"Scholarship · Rahul Verma"`.

### Relationships

```text
(Department)-[:PART_OF]->(Organization)
(Employee)-[:WORKS_IN]->(Department)          (Employee)-[:REPORTS_TO]->(Employee)
(Employee)-[:TOOK]->(Absence)-[:COVERED_BY]->(Employee)        // no COVERED_BY = uncovered
(Student)-[:SUBMITTED]->(Application)-[:FOLLOWS]->(Workflow)   (Application)-[:BELONGS_TO]->(Organization)
(Workflow)-[:HAS_STEP]->(WorkflowStep)-[:NEXT_STEP]->(WorkflowStep)
(WorkflowStep)-[:OWNED_BY]->(Department)      (WorkflowStep)-[:REQUIRED_BY]->(Policy)
(Workflow)-[:GOVERNED_BY]->(Policy)
(Student|Employee)-[:PERFORMED]->(Action)-[:AFFECTED]->(Application|Case)
(Action)-[:AT_STEP]->(WorkflowStep)           // absent for off-workflow kinds: RETURN, NOTE, ESCALATE, REOPEN
(Action)-[:NEXT_ACTION]->(Action)             // chronological chain per application / case
(Action)-[:HANDED_TO]->(Employee)             // who holds the file after this action
(Action)-[:SUPPORTED_BY]->(Document)
(Action)-[:PRODUCED]->(Decision)<-[:MADE]-(Employee)
(Decision)-[:DECIDES]->(Application)          (Decision)-[:CITES]->(Policy)
(Student)-[:UPLOADED {at, app_id}]->(Document)<-[:HAS_DOCUMENT]-(Application)   // app_id: the application it was uploaded for
(Case)-[:CONCERNS]->(Application|Document)    (Case)-[:INVOLVES]->(Employee)
(Student|Employee)-[:RAISED]->(Case)
```

Documents are **content-addressed**: one `Document` node per distinct file (by `sha256`). Re-using a file in several applications adds `HAS_DOCUMENT` / `UPLOADED` edges to the same node. That is what makes Story D a graph pattern.

### Workflows (steps: seq code name — role, dept, SLA days)

- `WF-SCH` Scholarship (end-to-end SLA 21): 1 SUBMIT Submission — STUDENT · 2 VERIFY_DOCS Verify documents — CLERK, DEP-SWO, 3 · 3 DEPT_REVIEW Department review — OFFICER, DEP-SWO, 7 · 4 FINANCE_CHECK Finance check — ACCOUNTANT, DEP-FIN, 5 · 5 FINAL_APPROVAL Final approval — REGISTRAR/DEPUTY_REGISTRAR, DEP-REG, 3 · 6 DISBURSE Disbursement — ACCOUNTANT, DEP-FIN, 3
- `WF-REF` Fee refund (SLA 15): 1 SUBMIT · 2 VERIFY_DOCS — CLERK, DEP-FIN, 3 · 3 FINANCE_APPROVAL Finance approval — ACCOUNTANT/HEAD, DEP-FIN, 5 · 4 SECOND_APPROVAL Second approval — REGISTRAR/DEPUTY_REGISTRAR, DEP-REG, 3, `min_amount` 50000, REQUIRED_BY POL-FIN-07 · 5 DISBURSE — ACCOUNTANT, DEP-FIN, 3
- `WF-HST` Hostel allotment (SLA 10): 1 SUBMIT · 2 VERIFY_DOCS — CLERK, DEP-HST, 3 · 3 ALLOT_DECISION Allotment decision — OFFICER/HEAD, DEP-HST, 5
- `WF-TRN` Transcript (SLA 12): 1 SUBMIT · 2 VERIFY_FEE Fee check — CLERK, DEP-FIN, 2 · 3 PREPARE Prepare transcript — CLERK, DEP-EXM, 5 · 4 SIGN Signature — DEPUTY_REGISTRAR, DEP-REG, 2 · 5 DISPATCH Dispatch — CLERK, DEP-REG, 2
- `WF-BON` Bonafide certificate (SLA 5): 1 SUBMIT · 2 VERIFY Verify enrolment — CLERK, DEP-ACD, 2 · 3 ISSUE Issue — OFFICER, DEP-ACD, 2
- `WF-REV` Re-evaluation (SLA 20): 1 SUBMIT · 2 VERIFY_FEE — CLERK, DEP-FIN, 2 · 3 EVALUATE Re-evaluation — OFFICER, DEP-EXM, 10 · 4 PUBLISH Publish result — HEAD, DEP-EXM, 3

Departments: DEP-REG Registry, DEP-SWO Student Welfare Office, DEP-FIN Finance & Accounts, DEP-EXM Examinations, DEP-HST Hostel & Estates, DEP-ACD Academic Section.

Policies (12, ids fixed for the ones named): POL-GEN-01 service-level timelines (SLA), POL-GEN-02 cover must be assigned for any absence over 3 days (CONDUCT), POL-SCH-02 scholarship document checklist (DOCUMENTS), POL-SCH-04 scholarship eligibility (income ≤ ₹2,50,000), POL-FIN-03 refund rules, **POL-FIN-07 refunds above ₹50,000 need two different approvers, the second at Registrar level** (APPROVAL, threshold 50000, min_approvers 2, applies_to WF-REF), **POL-FIN-08 the person who approves a payment must not disburse it** (SEGREGATION), **POL-HST-01 documents must be verified before an allotment decision** (DOCUMENTS, applies_to WF-HST), POL-HST-02 allotment eligibility, POL-TRN-01, POL-EXM-02, POL-ACD-01 (fill in plausibly).

### Scale (approximate; exact numbers come out of the generator and get pinned in tests)

1 organization, 6 departments, 40 employees, 200 students, ~260 applications (SCH 70, REF 40, HST 50, TRN 45, BON 30, REV 25), ~40 cases, ~1,100 actions, ~350 documents, ~210 decisions, 12 policies, 6 workflows, 26 workflow steps (the step lists above), ~15 absences. Applications submitted 2026-06-01 … 2026-09-25.

Background ("noise") must be realistic: most applications complete within SLA; some complete late (Finance's FINANCE_APPROVAL on refunds runs slow, avg above SLA); some are RETURNed for a missing/unreadable document with a recorded `reason` and then RESUBMITted (legitimate deviations, shown as info, never flagged as problems); ~10 % rejected with a REJECT action, a REJECTED Decision and a cited policy; recent ones still open within SLA; most absences have COVERED_BY; most complaints are RESOLVED. Shared handlers across applications are normal (the same clerk verifies many files).

**Noise must NOT accidentally create any planted pattern**: no extra skipped required steps, out-of-order actions, two-person violations, approver-disburser overlaps, conflicting decisions, status conflicts, documents uploaded by more than one student, or uncovered absences overlapping held files; and no employee other than EMP-017 holds more than 4 overdue open files.

## 4. Planted stories (known answers; the tests pin them)

Named people: EMP-001 Dr. Meera Iyer (REGISTRAR, DEP-REG) · EMP-002 Prakash Hegde (DEPUTY_REGISTRAR) · EMP-009 Suresh Pillai (CLERK, DEP-SWO) · EMP-017 Anil Kumar (OFFICER, DEP-SWO) · EMP-018 Kavita Rao (OFFICER, DEP-SWO) · EMP-023 Deepak Menon (ACCOUNTANT, DEP-FIN) · EMP-024 Lakshmi Narayanan (HEAD, DEP-FIN) · EMP-025 (ACCOUNTANT, DEP-FIN) · EMP-031 Ravi Shetty (OFFICER, DEP-HST) · EMP-032 Priya Das (CLERK, DEP-HST) · EMP-033 Mohan Rao (HEAD, DEP-HST) · EMP-040 (CLERK, DEP-ACD). Other names: fictional, plausible Indian names.

**A. Rahul's stalled scholarship — SCH-1024** (blueprint §10). STU-0042 Rahul Verma, amount 40000.
- `2026-07-01T05:00:00Z` SUBMIT by STU-0042 (AT_STEP WF-SCH-1), SUPPORTED_BY his INCOME_CERT, MARKSHEET, BANK_PROOF; HANDED_TO EMP-009.
- `2026-07-03T06:10:00Z` VERIFY by EMP-009 (WF-SCH-2), SUBMITTED→IN_PROGRESS, HANDED_TO EMP-017.
- Nothing after. Status IN_PROGRESS, open.
- ABS for EMP-017, MEDICAL, `2026-07-04T00:00:00Z` → `2026-08-10T23:59:59Z`, **no COVERED_BY** (POL-GEN-02 wanted cover).
- CASE-0031 COMPLAINT "Scholarship not received", RAISED by STU-0042 `2026-09-02T…`, CONCERNS SCH-1024, INVOLVES EMP-017, OPEN; a NOTE action by EMP-018 on 2026-09-05 AFFECTED CASE-0031 ("File still with Anil Kumar, not reviewed").
- Expected answer to "Why was SCH-1024 delayed?": waiting at **Department review** (required, no action) with **Anil Kumar (EMP-017) since 2026-07-03**, ≈ 89.5 days vs 7-day step SLA, ≈ 91.5 days vs 21-day workflow SLA; Anil was on **medical leave 4 Jul–10 Aug with no cover recorded**; he holds **12 overdue open scholarship files**, the largest queue in the university; complaint CASE-0031 is open.

**B. The officer bottleneck — EMP-017.** Exactly **12** open SCH applications held by EMP-017 are overdue at DEPT_REVIEW as of `as_of` (SCH-1024 included; some handed before his leave, some during — files kept being routed to him — and some after). He also reviewed other files late after returning. No other employee holds more than 4 overdue files. WF-SCH DEPT_REVIEW is the worst step by breaches + overdue waits; DEP-SWO has the most overdue items. EMP-018 Kavita Rao reviews in ~3–5 days (contrast).

**C. Refunds without the second signature — EMP-023.** Three refunds over ₹50,000 disbursed with a single approval, by EMP-023 Deepak Menon, who also disbursed them himself:
REF-2207 ₹62,000 (approved 2026-08-11, disbursed 2026-08-12), REF-2213 ₹58,500 (2026-08-14 / 2026-08-14), REF-2231 ₹66,000 (2026-08-19 / 2026-08-20). Total **₹1,86,500**. No SECOND_APPROVAL action. Each breaks POL-FIN-07 and POL-FIN-08. Four other refunds over ₹50,000 (REF-2190 ₹75,000, REF-2219 ₹52,000, REF-2240 ₹90,000, REF-2252 ₹55,000) are done correctly: FINANCE_APPROVAL by EMP-023 or EMP-024, SECOND_APPROVAL by EMP-001 or EMP-002, DISBURSE by EMP-025.

**D. One income certificate, four applications — DOC-4481.** INCOME_CERT `ref_no` INC/2026/44817, `holder_name` "Ramesh Gowda", issued_by "Tahsildar, Kaveri Taluk". Uploaded by three students: STU-0117 Ramesh Gowda (the real holder; SCH-1047 and his re-application SCH-1102), STU-0158 Nikhil Joshi (SCH-1063), STU-0189 Sneha Kulkarni (SCH-1079). EMP-009 verified it every time (VERIFY actions SUPPORTED_BY DOC-4481).
Outcomes: SCH-1047 COMPLETED, ₹40,000 disbursed 2026-07-30 · SCH-1063 COMPLETED, ₹40,000 disbursed 2026-08-21 · SCH-1079 APPROVED (final approval 2026-09-12), not disbursed · SCH-1102 IN_PROGRESS (verified 2026-09-10, put on hold by an ESCALATE action by EMP-001 on 2026-09-16, HANDED_TO EMP-001).
CASE-0007 INVESTIGATION opened 2026-09-15, RAISED by EMP-024 (noticed the repeated certificate number during a disbursement audit), CONCERNS DOC-4481 and the four applications, INVOLVES EMP-009, OPEN.
Expected impact: 4 applications, 3 students, ₹80,000 disbursed, ₹40,000 approved and pending, 1 in progress; one verifier on all four.

**E. Approved before verified — EMP-031, and a contradictory record — HST-4410.** EMP-031 Ravi Shetty recorded the ALLOT_DECISION (APPROVE + APPROVED decision) *before* the VERIFY_DOCS action on four hostel applications: HST-4388 (2026-07-08), HST-4402 (2026-07-11), HST-4410 (2026-07-15), HST-4431 (2026-07-20); EMP-032 Priya Das verified each a few hours later the same day. Breaks POL-HST-01.
HST-4410 (STU-0093 Ananya Krishnan): approved by EMP-031 `2026-07-15T04:00:00Z`, verified by EMP-032 `2026-07-15T10:10:00Z`, then a second Decision **REJECTED** by EMP-033 Mohan Rao on 2026-07-22 ("Income above hostel concession limit", cites POL-HST-02) with **no REOPEN** in between; the recorded status is still **APPROVED** (closed_at = the first decision). CASE-0012 COMPLAINT by STU-0093 on 2026-07-25 ("Received allotment letter, then a rejection"), CONCERNS HST-4410, INVOLVES EMP-031 and EMP-033, OPEN.

**Control (must NOT be flagged as held files):** EMP-040 has an uncovered TRAINING absence (2026-08-03 → 2026-08-07) but held no open file during it.

## 5. Named queries (the contract)

Every query is a `NamedQuery(name, title, description, cypher, params)`; `params` maps name → default. Column names below are exact; the web and MCP layers rely on them. Lists are Cypher lists. Order as stated. `as_of` defaults to `'2026-09-30T18:00:00Z'`.

Definitions used below:
- **required(step, app)**: `step.required AND (step.min_amount IS NULL OR app.amount > step.min_amount)`.
- **holder** of an open app: the `HANDED_TO` target of its latest action (by `at`).
- **waiting step** of an open app: the required step with the lowest `seq` that has no `AT_STEP` action on that app.
- **step wait (completed)**: days from the previous action in the app's `NEXT_ACTION` chain to the action at that step. **step wait (open)**: days from the latest action to `$as_of`.
- **overdue (open app at its waiting step)**: open step wait > step `sla_days`.

1. `dashboard_kpis(as_of)` → 1 row: `applications, open_applications, overdue_applications, completed_applications, rejected_applications, open_cases, cases, actions, documents, employees, departments, median_days_to_close`. (`overdue_applications`: open and days since `submitted_at` > workflow `sla_days`. `completed_applications`: closed with status COMPLETED, or APPROVED for hostel allotments, whose last step is the decision.)
2. `department_load(as_of)` → rows: `dept_id, department, employees, open_items, overdue_items, completed_steps, avg_step_days, late_steps` (open/overdue by holder's department; completed by step's OWNED_BY department). Order `overdue_items DESC, dept_id`.
3. `bottleneck_employees(as_of)` → rows for employees holding ≥ 1 open app: `emp_id, name, role, dept_id, department, holding, overdue, oldest_days, app_ids, absent_uncovered`. Order `overdue DESC, holding DESC, emp_id`.
4. `bottleneck_steps(as_of)` → rows per WorkflowStep (except SUBMIT): `workflow_id, workflow, step_id, step_code, step_name, dept_id, department, sla_days, completed, avg_days, max_days, late, waiting_now, waiting_overdue`. Order `late + waiting_overdue DESC, step_id`.
5. `findings(app_id = null, as_of)` → rows: `app_id, code, severity, title, detail, evidence_ids, employee_ids, policy_id, at`. `$app_id` null = all applications. Order: severity (high, medium, info), `app_id`, `code`. `detail` is a full sentence built in Cypher (e.g. "Waiting at Department review for 89.5 days (SLA 7) with Anil Kumar (EMP-017)."). Codes:
   - `SKIPPED_REQUIRED_STEP` high — a required step has no action but a later-seq step does. policy: the step's REQUIRED_BY policy if any.
   - `OUT_OF_ORDER` medium — the first action at a step happened before the first action at an earlier-seq required step. policy: workflow's DOCUMENTS policy if any (POL-HST-01).
   - `TWO_PERSON_RULE` high — APPROVAL policy applies to the workflow, `amount > threshold_amount`, and fewer than `min_approvers` distinct employees performed approval-kind step actions (FINANCE_APPROVAL, SECOND_APPROVAL), and money was disbursed.
   - `APPROVER_DISBURSED` high — the same employee performed an approval step action and the DISBURSE action (POL-FIN-08).
   - `CONFLICTING_DECISIONS` high — ≥ 2 decisions with different outcomes and no REOPEN action between them.
   - `STATUS_CONFLICT` medium — recorded `status` contradicts the latest decision's outcome (APPROVED/COMPLETED vs REJECTED, or REJECTED vs APPROVED).
   - `SHARED_DOCUMENT` high — the app has a Document UPLOADED by more than one distinct student.
   - `HOLDER_ABSENT_UNCOVERED` high — while the file was with an employee (from the HANDED_TO action until that app's next action, or `as_of`), that employee had an Absence with no COVERED_BY overlapping that period. policy POL-GEN-02.
   - `OVERDUE_AT_STEP` medium — open app overdue at its waiting step.
   - `OPEN_CASE` info — an OPEN case CONCERNS the app.
   - `RETURNED` info — the app was RETURNed with a recorded reason (legitimate deviation).
   Expected planted counts: SKIPPED_REQUIRED_STEP 3 (REF-2207/2213/2231), TWO_PERSON_RULE 3, APPROVER_DISBURSED 3, OUT_OF_ORDER 4 (HST-4388/4402/4410/4431), CONFLICTING_DECISIONS 1 (HST-4410), STATUS_CONFLICT 1 (HST-4410), SHARED_DOCUMENT 4 (SCH-1047/1063/1079/1102); HOLDER_ABSENT_UNCOVERED only on files held by EMP-017; the rest pinned from the build.
6. `finding_patterns(as_of)` → one row per code present: `code, severity, title, findings, app_ids, top_employee_id, top_employee_name, top_employee_findings, policy_id`. (`top_employee_*`: the employee appearing in the most findings of that code.) Order like `findings`. This is the "pattern discovery" view: e.g. "OUT_OF_ORDER: 4 findings, 4 involve Ravi Shetty".
7. `application_summary(app_id, as_of)` → 1 row (0 rows if unknown): `app_id, name, type, status, amount, submitted_at, closed_at, days_open, sla_days, overdue, student_id, student_name, workflow_id, workflow, waiting_step_code, waiting_step_name, holder_id, holder_name, holder_department, documents, decisions, case_ids`. `decisions` = list of maps `{id, outcome, at, by_id, by_name}` ordered by `at`.
8. `application_timeline(app_id)` → rows ordered by `at`: `action_id, at, kind, actor_id, actor_name, actor_role, dept_id, department, step_code, step_seq, step_name, from_status, to_status, reason, note, handed_to_id, handed_to_name, document_ids, decision_id, decision_outcome, gap_days, out_of_order, off_workflow`. (`actor_role` = 'STUDENT' for students; `gap_days` null for the first; `out_of_order` as in finding OUT_OF_ORDER; `off_workflow` = no AT_STEP.)
9. `workflow_comparison(app_id, as_of)` → one row per step of the app's workflow, ordered by `seq`: `seq, step_id, step_code, step_name, role, dept_id, department, sla_days, required, state, action_ids, first_at, actor_ids, actor_names, days, note`. `state`:
   - `NOT_REQUIRED` — not required and not done (e.g. SECOND_APPROVAL for ₹30,000). note "Only above ₹50,000 (POL-FIN-07)".
   - `DONE` / `DONE_LATE` (days > sla) / `OUT_OF_ORDER` (done before an earlier required step's first action; note names that step).
   - `SKIPPED` — required, not done, a later step was done.
   - `WAITING` / `OVERDUE` — the waiting step of an open app (days = open step wait).
   - `NOT_REACHED` — required, not done, nothing later done (closed early, e.g. rejected, or still ahead of the waiting step).
10. `application_graph(app_id)` → edge rows: `from_id, from_label, from_name, rel_type, to_id, to_label, to_name`. The app's neighbourhood for a focused drawing: SUBMITTED, FOLLOWS, AFFECTED (+ the actions), PERFORMED (+ actors), AT_STEP, HANDED_TO, SUPPORTED_BY, HAS_DOCUMENT, UPLOADED (all uploaders of the app's documents — shows other students on a shared file), PRODUCED, MADE, DECIDES, CITES, CONCERNS (cases), TOOK (absences of holders overlapping the holding period), WORKS_IN (departments of employees who acted on or held the file), NEXT_ACTION. Distinct edges, ordered by `rel_type, from_id, to_id`.
11. `shared_documents()` → rows: `doc_id, name, kind, ref_no, holder_name, students, student_ids, student_names, app_ids, verified_by_ids, verified_by_names`. Only docs uploaded by > 1 student. Expected: 1 row, DOC-4481.
12. `document_impact(doc_id)` → one row per application having the doc: `app_id, student_id, student_name, uploaded_at, status, amount, verified_by_ids, verified_by_names, decision_outcomes, decided_by_names, disbursed_amount, disbursed_at, case_ids`. Order `app_id`.
13. `uncovered_absences(as_of)` → rows for absences with no COVERED_BY: `absence_id, emp_id, name, department, kind, starts_at, ends_at, days, held, held_app_ids`. Order `held DESC, absence_id`. Expected: EMP-017's first (held ≥ 8, includes SCH-1024), EMP-040's with held 0.
14. `employee_profile(emp_id, as_of)` → 1 row: `emp_id, name, role, title, dept_id, department, manager_id, manager_name, actions, decisions, holding_app_ids, overdue_app_ids, absences, case_ids`. `absences` = list of maps `{id, kind, starts_at, ends_at, covered_by}`.
15. `employee_actions(emp_id)` → rows: `action_id, at, kind, subject_id, step_code, decision_outcome`, ordered by `at`.
16. `case_file(case_id)` → 1 row: `case_id, name, kind, status, opened_at, closed_at, summary, raised_by_id, raised_by_name, concerns_ids, involves_ids, involves_names, actions` (`actions` = list of maps `{id, at, kind, by_id, by_name, note}` ordered by `at`).
17. `node(id)` → 1 row: `id, label, name, props` (`props` = all properties as a map).
18. `neighbours(id, limit = 60)` → rows: `rel_type, direction, other_id, other_label, other_name, total` (`direction` 'out'/'in' relative to `id`; `total` = full neighbour count, so the UI can show "+N more"). Order `rel_type, other_id`.
19. `search(text, limit = 20)` → rows: `id, label, name`. Case-insensitive match on `id` or `name`; exact id match first, then by label, id.
20. `applications(type = null, status = null, limit = 300)` → rows: `app_id, name, type, status, submitted_at, closed_at, student_name, amount`, ordered by `app_id`.
21. `employees()` → rows: `emp_id, name, role, dept_id, department`, ordered by `emp_id`.

Python and WASM must return identical rows for all of these (the verify parity step runs each with its default/representative params: app SCH-1024, HST-4410, REF-2207; doc DOC-4481; emp EMP-017; case CASE-0007; node/neighbours SCH-1024; search "rahul").

## 6. CLI (`tracegraph`)

`tracegraph [--store PATH] [--json] <command>`: `dashboard`, `investigate <app_id>` (summary + findings + workflow comparison + timeline), `timeline <app_id>`, `workflow <app_id>`, `findings [--app ID]`, `patterns`, `bottlenecks`, `absences`, `impact <doc_id>`, `employee <emp_id>`, `case <case_id>`, `search <text>`, `queries` (list named queries). Plain-text tables by default, `--json` for machine output. Exit 2 with "not found in the TraceGraph store" for unknown ids.

## 7. MCP server (`tracegraph`, read-only, stdio)

`python -m tracegraph.mcp_server --store ./data/kvu_2026.rl`. Tools (bounded, read-only, every answer cites node ids):
- `search_entities(text)` → matches.
- `investigate_application(app_id)` → `{application, findings, workflow, timeline, missing_records, caveat}`; `missing_records` lists required steps with no recorded action and decisions without a cited policy.
- `find_bottlenecks()` → employees + steps + departments.
- `detect_patterns()` → finding patterns + shared documents + uncovered absences.
- `trace_document_impact(doc_id)`.
- `employee_activity(emp_id)` → profile + recent actions + findings involving them.
- `case_file(case_id)`.
Every result carries `caveat`: "Workflow deviations and graph links are leads for review, not proof of misconduct. Facts below are recorded data; missing records are listed separately." Unknown ids → `{"error": "not found in the TraceGraph store", ...}`.
`.mcp.json` registers `tracegraph` and the stock `relate` (`relate serve --mcp stdio --database ./data/kvu_2026.rl --read-only`, env `DO_NOT_TRACK=1`).

## 8. Website (`web/`)

Same engine as before (`web/src/engine/*`: worker + seed loader + fingerprint check). Data stem `./data/kvu_2026`. Loads `queries.json` and runs named queries by name; free Cypher only in the Query console. Every panel shows its Cypher and engine time (existing `Panel` "Cypher drawer" pattern). Hash routes; default `#/case/SCH-1024`.

Screens (blueprint §4):
1. **Dashboard** `#/dashboard` — KPI tiles (`dashboard_kpis`), department load (`department_load`, bar chart), bottleneck employees and steps (`bottleneck_employees`, `bottleneck_steps`), pattern list (`finding_patterns`, `shared_documents`, `uncovered_absences`). Every row links to the relevant screen.
2. **Graph explorer** `#/explore/<id>` — interactive force-directed graph (d3-force, SVG): start from a node, click to select (properties panel via `node`), double-click or "Expand" to add `neighbours`, collapse, drag, zoom/pan, search box (`search`), colour by label with a legend, "+N more" when capped. Real interaction, not decoration.
3. **Case file / investigation workspace** `#/case/<app_id>` — the blueprint's "explanation + graph + evidence together", without an LLM: application header (`application_summary`), findings as plain sentences (`findings` with app_id, grouped by severity, each citing its evidence ids as chips that highlight the node in the drawing), focused drawing (`application_graph`, the existing layered `Graph` component or the force graph), evidence list, and an "Ask Claude (MCP)" panel with copyable questions and how to connect (`.mcp.json`). Label the findings "Rule-based findings from the graph".
4. **Accountability timeline** `#/timeline/<app_id>` — vertical timeline (`application_timeline`): when, who (role, department), what, status change, reason, documents, handoffs; long gaps drawn proportionally and labelled; out-of-order and off-workflow badges; each event links to the explorer at that action.
5. **Workflow comparison** `#/workflow/<app_id>` — expected steps vs what was recorded, side by side (`workflow_comparison` + `application_timeline` for off-workflow actions); state colours; a one-line summary ("1 required step skipped", "waiting 89.5 days at Department review, SLA 7"); a note that a deviation is a lead, not proof.
Plus the Query console overlay, an application picker (`applications`), and a header with graph size, load time, fingerprint match.
Copy: plain, calm, investigative. Never say an employee "committed" anything; say "recorded", "no record of", "flag for review".
