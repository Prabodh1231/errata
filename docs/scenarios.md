# The five planted stories

The data is a fictional university, Kaveri Valley University, rebuilt from seed 42 by `scripts/generate.py`. Most of its applications are ordinary: done on time, done a little late, sent back for a missing document and resubmitted, rejected under a cited rule. Five stories are planted on purpose, each with a known answer, so you can check that the graph finds them without being told where to look. `python scripts/verify.py` and the tests check every number below.

All waiting times are measured at the snapshot time stored in the graph, 30 September 2026, 18:00 UTC, so the answers never drift.

A note on wording: TraceGraph reports what was recorded and what is missing. A skipped step or an unusual sequence is a lead for someone to review, not proof that anyone did anything wrong.

## A. Rahul's scholarship is stuck (SCH-1024)

**Question:** "Why was scholarship application SCH-1024 delayed?"

Rahul Verma (STU-0042) applied for a ₹40,000 scholarship on 1 July. The clerk, Suresh Pillai (EMP-009), verified his documents on 3 July and passed the file to the department officer, Anil Kumar (EMP-017). Nothing has been recorded since.

What the graph shows:
- The required **Department review** step has no recorded action. The file has waited there about 89.5 days, against a 7-day limit for that step and 21 days for the whole process.
- Anil Kumar went on medical leave the next day, 4 July to 10 August. **No cover was recorded**, which the absence policy (POL-GEN-02) asks for.
- He now holds 12 open scholarship files that are past their deadline, the largest queue in the university (story B).
- Rahul's complaint, CASE-0031, is still open.

Try it: `tracegraph investigate SCH-1024`, the website's case file at `#/case/SCH-1024`, or ask Claude *"Why was SCH-1024 delayed?"* with the MCP tools.

## B. One officer is the bottleneck (EMP-017)

**Question:** "Are there recurring bottlenecks in a department?"

Without being told where to look, the bottleneck queries rank Anil Kumar first by a wide margin: **12 overdue open files** out of 13 he holds. Nobody else holds more than 1 overdue file. Some of his files arrived before his leave, some during it (files kept being routed to someone who wasn't there), and some after. Department review in the scholarship process is the slowest step in the university, and the Student Welfare Office has the most overdue items. His colleague Kavita Rao (EMP-018) reviews files in 3 to 5 days, for contrast.

Try it: `tracegraph bottlenecks`, `tracegraph absences`, the dashboard at `#/dashboard`.

## C. Three refunds without the second signature (EMP-023)

**Question:** "Which approvals are missing?"

The refund rule (POL-FIN-07) says a refund above ₹50,000 needs two different approvers, the second at Registrar level. A second rule (POL-FIN-08) says whoever approves a payment must not also pay it out.

Three refunds broke both rules. Each was approved and paid out by the same accountant, Deepak Menon (EMP-023), and the Registrar's second approval step has no record:

| Application | Amount | Approved | Paid out |
|---|---:|---|---|
| REF-2207 | ₹62,000 | 11 Aug | 12 Aug |
| REF-2213 | ₹58,500 | 14 Aug | 14 Aug |
| REF-2231 | ₹66,000 | 19 Aug | 20 Aug |
| **Total** | **₹1,86,500** | | |

Four other refunds above ₹50,000 (REF-2190, REF-2219, REF-2240, REF-2252) followed the process correctly. That makes the three stand out as a pattern: same person, same missing step, same nine days.

Try it: `tracegraph patterns`, `tracegraph workflow REF-2207`, `#/workflow/REF-2207`.

## D. One income certificate, four applications (DOC-4481)

**Question:** "Which other applications were affected by this issue?"

Documents are stored once per file, so the same file used twice is the same node in the graph. Income certificate INC/2026/44817 belongs to Ramesh Gowda (STU-0117). He used it for his own scholarship and his re-application, which is normal. But two other students, Nikhil Joshi (STU-0158) and Sneha Kulkarni (STU-0189), uploaded the same file for theirs. The same clerk, Suresh Pillai (EMP-009), verified it all four times.

What following the links shows:

| Application | Student | Outcome |
|---|---|---|
| SCH-1047 | Ramesh Gowda | completed, ₹40,000 paid 30 Jul |
| SCH-1063 | Nikhil Joshi | completed, ₹40,000 paid 21 Aug |
| SCH-1079 | Sneha Kulkarni | approved 12 Sep, not yet paid (₹40,000) |
| SCH-1102 | Ramesh Gowda | on hold since 16 Sep |

So: 4 applications, 3 students, ₹80,000 already paid, ₹40,000 approved and waiting. The Head of Finance opened investigation CASE-0007 on 15 September after noticing the repeated certificate number.

Try it: `tracegraph impact DOC-4481`, `#/explore/DOC-4481`.

## E. Approved before it was checked, then rejected (EMP-031, HST-4410)

**Question:** "Are there unusual approval sequences or conflicting records?"

The hostel rule (POL-HST-01) says documents are verified before a room is allotted. On four applications (HST-4388, HST-4402, HST-4410 and HST-4431), hostel officer Ravi Shetty (EMP-031) recorded the allotment a few hours *before* clerk Priya Das (EMP-032) recorded the document check.

HST-4410, Ananya Krishnan's application (STU-0093), goes further:
- approved on 15 July at 04:00, documents verified at 10:10 the same day;
- **rejected** by the Head of Hostel, Mohan Rao (EMP-033), on 22 July, with no record of the case being reopened in between;
- the recorded status still says **APPROVED**.

Ananya's complaint, CASE-0012, is open: she received an allotment letter and then a rejection.

Try it: `tracegraph investigate HST-4410`, `#/timeline/HST-4410`.

## The control

Staff member EMP-040 also had an absence with no cover recorded (a training course, 3 to 7 August). But no open file was with them at the time, so TraceGraph lists the absence and does not flag any application. This checks that the queries flag real impact, not just a missing record.
