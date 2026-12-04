# The four planted stories

Everything in `data/exam_cycle_2026.rl` is synthetic: "Kaveri Valley University", its staff, its students
and its ordinances are made up, and `scripts/generate_cycle.py` (seed 42) rebuilds the same graph every
time. The background cohort is random; these four stories are placed on purpose so each workflow has a
case with a known answer. `scripts/verify.py` checks every number on this page against the graph.

The cycle: 200 students in semester 4 sit six papers in May 2026 (1,200 original score records in 60
entry batches of 18-22). Results are declared on 2026-06-20. Re-evaluation disputes, corrections and
certificate requests follow through October. The redress reserve for FY 2026-27 is ₹2,50,000.

## 1. The cascading batch fault: `BATCH-CS204-B3`

The Board of Examiners moderated CS204 (Probability & Statistics) by +6 marks. Clerk **Rohit Desai
(STF-C03)** uploaded batch 3 from the *raw* evaluator tally instead of the moderated sheet
(`moderation_applied: false` on the batch, its own `source_doc_hash`). Verifier **Nikhil Verma
(STF-V02)** approved all 18 records in **11 seconds**. Every other batch in the cycle took 8 minutes or more to verify.

On 2026-08-24, Gaurav Shetty (STU-0037) noticed his grade looked low against the merit list and paid
the ₹1,000 re-evaluation fee. The audit confirmed a systemic batch fault, so Ordinance 14 s.9 opened
the other 17 records automatically (`origin: AUTO_BATCH`, fee waived) instead of waiting for each
student to file. Moderated marks were re-uploaded as `BATCH-CS204-B3-R1` on 2026-09-15.

| What the traversal finds | Count |
|---|---|
| Scores corrected (v2 `SUPERSEDES` v1) | 18 |
| Letter grades that changed | 12 |
| Students who had wrongly lost the KVU Merit Scholarship (SGPA cutoff 8.50) | 4: STU-0037, STU-0062, STU-0101, STU-0177 |
| Students wrongly blocked from CS351 Machine Learning, and through `UNLOCKS` from CS451 Advanced ML | 2: STU-0077, STU-0196 (4 clearances) |
| Provisional certificates issued before the fix, now stale | 3: CERT-2026-0037, CERT-2026-0077, CERT-2026-0005 |
| Escrow drawn | ₹97,000 (4 × ₹20,000 + 2 × ₹5,000 + 6 × ₹1,000 + Gaurav's ₹1,000 fee) |

Six students' marks rose without crossing a grade boundary (for example 70 → 76, still A). They get no
compensation, and CERT-2026-0046, issued to one of them before the fix, still verifies as VALID. Two
students in the batch asked for certificates after the fix (CERT-2026-0062, CERT-2026-0020); those
certify the corrected standing and are VALID.

**The systemic pattern.** Rohit enters five batches in the cycle. Nikhil verifies all five in 9-14
seconds each, while reviewing other clerks' batches in about 10 minutes. Records from that one pair
account for **19 of the cycle's 27 institute-fault disputes (70.4%)** and ₹1,05,000 of the ₹1,15,000
drawn from escrow. `staff_pairs` surfaces it with no prior knowledge of who to look at.

## 2. The multi-revision paper trail: `STU-0142`

Zoya Srinivasan's CS204 mark, in three append-only versions:

| Version | Marks | Grade | Batch | Entered by | Evaluated by | Verified by |
|---|---|---|---|---|---|---|
| v1 | 58 | B | BATCH-CS204-B7 | Rohit Desai | Dr. Vikram Sethi | Nikhil Verma (0.7 s) |
| v2 | 64 | B+ | REEVAL-CS204-2026-07 | Arjun Rao | Dr. Vikram Sethi | Lata Pillai |
| v3 | 76 | A | AUDIT-CS204-2026-08 | Meera Nair | Dr. Ananya Bose | Prakash Joshi |

- `DSP-0142-CS204-1` (fee paid): the clerk keyed a subtotal from the wrong page, so Q5 was never added.
  v1 → v2 moved the grade B → B+ and cleared the CS351 and CS451 prerequisites. Tier 2 applies: ₹1,000
  refund + ₹5,000 = **₹6,000**, attributed to Rohit Desai (ENTERED) and Nikhil Verma (VERIFIED).
- `DSP-0142-CS204-2` (fee paid again): the re-evaluator re-totalled only Q5 and missed the supplementary
  sheet. v2 → v3 moved B+ → A. Tier 1: ₹1,000 refund + ₹1,000 = **₹2,000**, attributed to
  Dr. Vikram Sethi (EVALUATED).

Nothing was overwritten: v1 and v2 keep their `ENTERED / EVALUATED / VERIFIED / POSTED` edges, and
`student_chains` walks `SUPERSEDES*` to show the whole trail.

## 3. The non-liability controls: `STU-0088` and `STU-0119`

- **STU-0088 (Omkar Kapoor), student fault.** He bubbled roll number 2401880 instead of 2400880 on the
  OMR cover, so no script matched and CS202 was recorded as absent (0, grade F). The script was found
  and re-linked: 0 → 75, F → A. The grade really changed, and the graph records that harm. But the
  dispute is `ATTRIBUTED_TO` the student himself, so Ordinance 14 s.7 applies: **₹0 refund, ₹0
  compensation**.
- **STU-0119 (Omkar Rao), institute fault without harm.** Clerk Meera Nair transposed 73 as 71 in CS201.
  Both are an A. Ordinance 14 s.2 refunds the ₹1,000 fee. No tier applies because no grade,
  entitlement or certificate changed, so the payout is **₹1,000**.

Of the 37 disputes in the cycle, 16 end with a ₹0 payout: 6 where re-evaluation confirmed the marks, 4
student-fault cases, and 6 batch records with no grade change.

## 4. The stale certificate trap: `CERT-2026-0142`

Zoya asked for a provisional transcript on 2026-07-02, before either correction. An employer checks it
in December:

- The printed document hashes to the `content_hash` on file. A registry that only checks the hash, or
  only reads the certificate row (`status: ISSUED`), says it is fine.
- The graph walks upstream: `Certificate ← CERTIFIED_BY ← SemesterStanding v1 ← AGGREGATES_INTO ←
  CourseGrade CS204 v1 ← COMPUTES ← ScoreRecord v1 (58)` and finds `← SUPERSEDES ← v2 (64) ←
  SUPERSEDES ← v3 (76)`. The verdict is **STALE**. The certificate prints CS204 = B, SGPA 8.05 and
  CGPA 7.71, but the current values are A, 8.43 and 7.81. The replacement, **CERT-2026-0142-B**
  (issued 2026-09-05 on standing v3), is **VALID**.
- Edit any field of the document (say the CGPA) and its SHA-256 no longer matches anything on file:
  **INVALID**.

## How the redress amount is decided

The `liability` query re-derives every payout from the graph alone. It proves harm only through
superseded versions downstream of the challenged record:

| Harm | Proven when | Rule | Compensation |
|---|---|---|---|
| GRADE_BAND | the challenged record's CourseGrade was superseded by the grade the resolving record computes | ORD14-3 | ₹1,000 |
| PREREQ | a clearance that grade `UNLOCKS` flipped BLOCKED → CLEARED | ORD14-4 | ₹5,000 |
| ADMISSION | the standing it fed was superseded and the Honours offer flipped NOT_OFFERED → OFFERED | ORD14-5 | ₹10,000 |
| SCHOLARSHIP | same, for the merit scholarship NOT_AWARDED → AWARDED | ORD14-6 | ₹20,000 |

Every `PolicyRule` that matches the dispute's `fault_party` and its harms applies. The fee is refunded
if any matching rule refunds it, and compensation is the single highest tier reached. A student-fault
or no-fault dispute matches only ORD14-7 or ORD14-8, which pay nothing. The generator writes the
payouts by running this query, and `verify.py` reruns it to confirm all 37 stored payouts.
