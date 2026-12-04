"""Every Cypher statement Errata runs: the single source of truth.

The CLI, the MCP server, the tests and the browser explorer all run these
exact strings (the browser gets them through web/public/data/queries.json),
so a result in one surface can be checked against another.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class NamedQuery:
    name: str
    title: str
    description: str
    cypher: str
    params: dict[str, object] = field(default_factory=dict)  # name -> default


# ---------------------------------------------------------------------------
# Liability: the deterministic redress calculation (KVU Ordinance 14)
# ---------------------------------------------------------------------------
# For each dispute, compare the record it challenged with the record that
# resolved it, and prove harm only through superseded versions downstream:
#   GRADE_BAND  the challenged record's CourseGrade was superseded by the grade
#               the resolving record computes
#   SCHOLARSHIP / ADMISSION  the standing those grades fed was superseded, and
#               the entitlement it decided flipped from negative to positive
#   PREREQ      a clearance the old grade unlocked flipped BLOCKED -> CLEARED
# Then every PolicyRule matching the fault party and those harms applies:
# refund the fee if any rule refunds it, plus the single highest compensation tier.
LIABILITY = NamedQuery(
    name="liability",
    title="Redress liability per dispute (recomputed from the graph)",
    description="Re-derives every dispute's harms, governing rules, refund and compensation from "
                "superseded versions and PolicyRule nodes. Pass dispute_id to compute one.",
    params={"dispute_id": None},
    cypher="""
MATCH (d:Dispute)-[:CHALLENGES]->(old:ScoreRecord)
WHERE $dispute_id IS NULL OR d.dispute_id = $dispute_id
MATCH (d)-[:RESOLVED_BY]->(new:ScoreRecord)
OPTIONAL MATCH (old)-[:COMPUTES]->(g0:CourseGrade)<-[:SUPERSEDES]-(g1:CourseGrade)<-[:COMPUTES]-(new)
OPTIONAL MATCH (g0)-[:AGGREGATES_INTO]->(s0:SemesterStanding)<-[:SUPERSEDES]-(s1:SemesterStanding)<-[:AGGREGATES_INTO]-(g1)
WITH d, old, new, g1,
     EXISTS { (s0)-[:DETERMINES]->(:Entitlement {type: 'SCHOLARSHIP', status: 'NOT_AWARDED'})
              <-[:SUPERSEDES]-(:Entitlement {status: 'AWARDED'})<-[:DETERMINES]-(s1) } AS lost_scholarship,
     EXISTS { (s0)-[:DETERMINES]->(:Entitlement {type: 'ADMISSION_OFFER', status: 'NOT_OFFERED'})
              <-[:SUPERSEDES]-(:Entitlement {status: 'OFFERED'})<-[:DETERMINES]-(s1) } AS lost_admission,
     EXISTS { (g0)-[:UNLOCKS]->(:Entitlement {type: 'PREREQ_CLEARANCE', status: 'BLOCKED'})
              <-[:SUPERSEDES]-(:Entitlement {status: 'CLEARED'})<-[:UNLOCKS]-(g1) } AS blocked_prereq,
     EXISTS { (d)-[:ROLLUP_OF]->(:EntryBatch) } AS rollup
WITH d, old, new, rollup,
     [h IN [CASE WHEN g1 IS NOT NULL THEN 'GRADE_BAND' END,
            CASE WHEN blocked_prereq THEN 'PREREQ' END,
            CASE WHEN lost_admission THEN 'ADMISSION' END,
            CASE WHEN lost_scholarship THEN 'SCHOLARSHIP' END] WHERE h IS NOT NULL] AS harms
MATCH (r:PolicyRule)
WHERE r.fault_type = d.fault_party
  AND (r.harm_type = 'ANY' OR r.harm_type IN harms OR (r.harm_type = 'BATCH_ROLLUP' AND rollup))
WITH d, old, new, harms, r ORDER BY r.rule_id
WITH d, old, new, harms, collect(r) AS rules
WITH d, old, new, harms, rules,
     CASE WHEN any(x IN rules WHERE x.refund_fee) THEN d.fee_paid ELSE 0 END AS refund,
     reduce(m = 0, x IN rules | CASE WHEN x.compensation_amount > m THEN x.compensation_amount ELSE m END) AS compensation
RETURN d.dispute_id AS dispute_id, d.student_id AS student_id, d.course_code AS course_code,
       d.origin AS origin, d.fault_party AS fault_party,
       old.marks AS marks_before, new.marks AS marks_after,
       harms, [x IN rules | x.rule_id] AS rule_ids,
       d.fee_paid AS fee_paid, refund, compensation, refund + compensation AS total
ORDER BY dispute_id
""",
)

WRITE_PAYOUTS = """
UNWIND $rows AS row
MATCH (d:Dispute {dispute_id: row.dispute_id})
MATCH (pool:EscrowPool {pool_id: $pool_id})
CREATE (p:EscrowPayout {payout_id: 'PAY-' + row.dispute_id, refund_amount: row.refund,
        compensation_amount: row.compensation, total: row.total, harms: row.harms_text,
        rules: row.rules_text, currency: pool.currency, computed_at: $at})
CREATE (d)-[:GENERATED {at: $at}]->(p)
FOREACH (_ IN CASE WHEN row.total > 0 THEN [1] ELSE [] END | CREATE (p)-[:DRAWN_FROM {at: $at}]->(pool))
WITH d, row
UNWIND row.rule_ids AS rule_id
MATCH (r:PolicyRule {rule_id: rule_id})
CREATE (d)-[:TRIGGERED_BY_RULE]->(r)
"""

# ---------------------------------------------------------------------------
# Workflow 1: blast radius of a faulty batch
# ---------------------------------------------------------------------------
_BLAST_BODY = """
MATCH (b:EntryBatch {batch_id: $batch_id})<-[:IN_BATCH]-(old:ScoreRecord)<-[:HAS_RECORD]-(st:Student)
OPTIONAL MATCH (new:ScoreRecord)-[:SUPERSEDES]->(old)
OPTIONAL MATCH (old)-[:COMPUTES]->(g0:CourseGrade)
OPTIONAL MATCH (g0)<-[:SUPERSEDES]-(g1:CourseGrade)<-[:COMPUTES]-(new)
OPTIONAL MATCH (g0)-[:AGGREGATES_INTO]->(s0:SemesterStanding)<-[:SUPERSEDES]-(s1:SemesterStanding)<-[:AGGREGATES_INTO]-(g1)
WITH b, st, old, new, g0, g1, s0, s1,
     COLLECT { MATCH (s0)-[:DETERMINES]->(e0:Entitlement)<-[:SUPERSEDES]-(e1:Entitlement)<-[:DETERMINES]-(s1)
               RETURN {type: e0.type, title: e0.title, before: e0.status, after: e1.status} } AS standing_flips,
     COLLECT { MATCH (g0)-[:UNLOCKS*1..4]->(e0:Entitlement)<-[:SUPERSEDES]-(e1:Entitlement)
               WHERE EXISTS { (g1)-[:UNLOCKS*1..4]->(e1) }
               RETURN {type: e0.type, title: e0.title, before: e0.status, after: e1.status} } AS prereq_flips,
     COLLECT { MATCH (s0)-[:CERTIFIED_BY]->(c:Certificate) RETURN c.cert_id } AS stale_certificates,
     COLLECT { MATCH (d:Dispute)-[:CHALLENGES]->(old) MATCH (d)-[:GENERATED]->(p:EscrowPayout)
               RETURN {dispute_id: d.dispute_id, origin: d.origin, refund: p.refund_amount,
                       compensation: p.compensation_amount, total: p.total} } AS payouts
"""

BATCH_BLAST_RADIUS = NamedQuery(
    name="batch_blast_radius",
    title="Blast radius of an entry batch, per student",
    description="From one EntryBatch, fan out IN_BATCH -> ScoreRecord -> SUPERSEDES -> CourseGrade -> "
                "SemesterStanding -> Entitlement / Certificate and the escrow payouts, one row per student.",
    params={"batch_id": "BATCH-CS204-B3"},
    cypher=_BLAST_BODY + """
RETURN st.student_id AS student_id, st.name AS name,
       old.record_id AS record_id, old.marks AS marks_before, new.marks AS marks_after,
       g0.letter_grade AS grade_before, coalesce(g1.letter_grade, g0.letter_grade) AS grade_after,
       s0.sgpa AS sgpa_before, s1.sgpa AS sgpa_after,
       standing_flips, prereq_flips, stale_certificates, payouts,
       reduce(t = 0, p IN payouts | t + p.total) AS escrow_total
ORDER BY escrow_total DESC, student_id
""",
)

BATCH_BLAST_SUMMARY = NamedQuery(
    name="batch_blast_summary",
    title="Blast radius of an entry batch, totals",
    description="The same traversal as batch_blast_radius, rolled up into one row of totals.",
    params={"batch_id": "BATCH-CS204-B3"},
    cypher=_BLAST_BODY + """
WITH b, st, old, new, g1, standing_flips, prereq_flips, stale_certificates,
     reduce(t = 0, p IN payouts | t + p.total) AS escrow_total
RETURN b.batch_id AS batch_id, b.course_code AS course_code,
       count(old) AS records, count(new) AS scores_corrected,
       sum(CASE WHEN g1 IS NOT NULL THEN 1 ELSE 0 END) AS grade_changes,
       sum(CASE WHEN any(f IN standing_flips WHERE f.type = 'SCHOLARSHIP') THEN 1 ELSE 0 END) AS scholarship_students,
       sum(CASE WHEN any(f IN standing_flips WHERE f.type = 'ADMISSION_OFFER') THEN 1 ELSE 0 END) AS admission_students,
       sum(CASE WHEN size(prereq_flips) > 0 THEN 1 ELSE 0 END) AS prereq_blocked_students,
       sum(size(prereq_flips)) AS prereq_clearances_flipped,
       sum(size(stale_certificates)) AS stale_certificates,
       sum(escrow_total) AS escrow_total
""",
)

BATCH_ROOT_CAUSE = NamedQuery(
    name="batch_root_cause",
    title="Who entered, verified and posted a batch, and how fast",
    description="Accountability for one EntryBatch: its source document, moderation flag, every staff "
                "touchpoint and the total verification time.",
    params={"batch_id": "BATCH-CS204-B3"},
    cypher="""
MATCH (b:EntryBatch {batch_id: $batch_id})<-[:IN_BATCH]-(r:ScoreRecord)
OPTIONAL MATCH (clerk:Staff)-[:ENTERED]->(r)
OPTIONAL MATCH (ver:Staff)-[v:VERIFIED]->(r)
OPTIONAL MATCH (ev:Staff)-[:EVALUATED]->(r)
OPTIONAL MATCH (post:Staff)-[:POSTED]->(r)
OPTIONAL MATCH (r)<-[:SUPERSEDES]-(:ScoreRecord)-[:IN_BATCH]->(fix:EntryBatch)
RETURN b.batch_id AS batch_id, b.course_code AS course_code, b.kind AS kind, b.uploaded_at AS uploaded_at,
       b.source_doc AS source_doc, b.source_doc_hash AS source_doc_hash, b.moderation_applied AS moderation_applied,
       count(DISTINCT r) AS records,
       collect(DISTINCT clerk.name + ' (' + clerk.staff_id + ')') AS entered_by,
       collect(DISTINCT ver.name + ' (' + ver.staff_id + ')') AS verified_by,
       collect(DISTINCT ev.name + ' (' + ev.staff_id + ')') AS evaluated_by,
       collect(DISTINCT post.name + ' (' + post.staff_id + ')') AS posted_by,
       sum(toInteger(round(v.review_seconds * 10))) / 10.0 AS total_review_seconds,
       collect(DISTINCT fix.batch_id) AS corrected_by_batches
""",
)

# ---------------------------------------------------------------------------
# Systemic pattern: clerk -> verifier pairs
# ---------------------------------------------------------------------------
STAFF_PAIRS = NamedQuery(
    name="staff_pairs",
    title="Clerk-verifier pairs: review speed vs institute-fault disputes",
    description="For each (clerk, verifier) pair over original batches: how fast the verifier reviewed the "
                "clerk's batches and what share of the cycle's institute-fault disputes trace to their records.",
    params={"threshold_s": 15},
    cypher="""
MATCH (d:Dispute {fault_party: 'INSTITUTE'})
WITH count(d) AS institute_disputes
MATCH (clerk:Staff)-[:ENTERED]->(r:ScoreRecord)-[:IN_BATCH]->(b:EntryBatch {kind: 'ORIGINAL'})
MATCH (ver:Staff)-[v:VERIFIED]->(r)
WITH institute_disputes, clerk, ver, b, count(r) AS n,
     sum(toInteger(round(v.review_seconds * 10))) AS batch_tenths  // integer tenths: exact in every engine
WITH institute_disputes, clerk, ver, count(b) AS batches, sum(n) AS records,
     round(avg(batch_tenths) / 10.0, 1) AS avg_batch_review_s, min(batch_tenths) / 10.0 AS fastest_batch_s,
     sum(CASE WHEN batch_tenths < $threshold_s * 10 THEN 1 ELSE 0 END) AS batches_under_threshold
CALL (clerk, ver) {
  MATCH (clerk)-[:ENTERED]->(r:ScoreRecord)<-[:CHALLENGES]-(d:Dispute {fault_party: 'INSTITUTE'})
  WHERE EXISTS { (ver)-[:VERIFIED]->(r) }
  RETURN count(DISTINCT d) AS faults
}
RETURN clerk.name AS clerk, clerk.staff_id AS clerk_id, ver.name AS verifier, ver.staff_id AS verifier_id,
       batches, records, avg_batch_review_s, fastest_batch_s, batches_under_threshold,
       faults AS institute_fault_disputes, institute_disputes AS cycle_institute_disputes,
       round(100.0 * faults / institute_disputes, 1) AS share_pct
ORDER BY institute_fault_disputes DESC, avg_batch_review_s, clerk_id, verifier_id
""",
)

# ---------------------------------------------------------------------------
# Workflow 4 support: one student's full lineage
# ---------------------------------------------------------------------------
STUDENT_PROFILE = NamedQuery(
    name="student_profile",
    title="Student identity",
    description="The Student node.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (st:Student {student_id: $student_id})
RETURN st.student_id AS student_id, st.name AS name, st.program AS program,
       st.admission_batch AS admission_batch, st.category AS category
""",
)

STUDENT_RECORDS = NamedQuery(
    name="student_records",
    title="Every score version with who entered, evaluated, verified and posted it",
    description="Append-only ScoreRecord versions for a student, each with its SUPERSEDES link and staff edges.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (:Student {student_id: $student_id})-[:HAS_RECORD]->(r:ScoreRecord)
OPTIONAL MATCH (r)-[sup:SUPERSEDES]->(prev:ScoreRecord)
OPTIONAL MATCH (r)-[:COMPUTES]->(g:CourseGrade)
OPTIONAL MATCH (clerk:Staff)-[:ENTERED]->(r)
OPTIONAL MATCH (ev:Staff)-[:EVALUATED]->(r)
OPTIONAL MATCH (ver:Staff)-[v:VERIFIED]->(r)
OPTIONAL MATCH (post:Staff)-[:POSTED]->(r)
RETURN r.course_code AS course, r.version AS version, r.record_id AS record_id, r.marks AS marks,
       r.status AS status, r.reason AS reason, r.batch_id AS batch_id, r.timestamp AS at,
       prev.record_id AS supersedes, sup.reason AS correction_reason,
       g.letter_grade AS grade, g.grade_id AS grade_id,
       clerk.name AS entered_by, ev.name AS evaluated_by, ver.name AS verified_by,
       v.review_seconds AS review_seconds, post.name AS posted_by
ORDER BY course, version
""",
)

STUDENT_CHAINS = NamedQuery(
    name="student_chains",
    title="Correction chains (SUPERSEDES*) for a student",
    description="Each full revision chain, newest first, walked with a variable-length SUPERSEDES path.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (:Student {student_id: $student_id})-[:HAS_RECORD]->(latest:ScoreRecord)
WHERE NOT EXISTS { (:ScoreRecord)-[:SUPERSEDES]->(latest) }
MATCH p = (latest)-[:SUPERSEDES*1..20]->(first:ScoreRecord)
WHERE NOT EXISTS { (first)-[:SUPERSEDES]->(:ScoreRecord) }
RETURN latest.course_code AS course, length(p) AS corrections,
       [n IN nodes(p) | {record_id: n.record_id, version: n.version, marks: n.marks}] AS chain,
       [x IN relationships(p) | x.reason] AS reasons
ORDER BY course
""",
)

STUDENT_STANDINGS = NamedQuery(
    name="student_standings",
    title="Semester standing versions",
    description="Every SemesterStanding the student's grades aggregate into, with what it superseded and the "
                "certificates it backs.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (:Student {student_id: $student_id})-[:HAS_RECORD]->(:ScoreRecord)-[:COMPUTES]->(:CourseGrade)
      -[:AGGREGATES_INTO]->(s:SemesterStanding)
WITH DISTINCT s
OPTIONAL MATCH (s)-[:SUPERSEDES]->(prev:SemesterStanding)
RETURN s.standing_id AS standing_id, s.version AS version, s.sgpa AS sgpa, s.cgpa AS cgpa,
       s.merit_rank AS merit_rank, s.computed_at AS computed_at, prev.standing_id AS supersedes,
       NOT EXISTS { (:SemesterStanding)-[:SUPERSEDES]->(s) } AS current,
       COLLECT { MATCH (s)-[:CERTIFIED_BY]->(c:Certificate) RETURN c.cert_id } AS certificates
ORDER BY version
""",
)

STUDENT_ENTITLEMENTS = NamedQuery(
    name="student_entitlements",
    title="Entitlement versions (scholarship, admission, prerequisite clearances)",
    description="Entitlements reached from the student's grades: DETERMINES via standings, and UNLOCKS* "
                "through the prerequisite chain.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (:Student {student_id: $student_id})-[:HAS_RECORD]->(:ScoreRecord)-[:COMPUTES]->(g:CourseGrade)
CALL (g) {
  MATCH (g)-[:AGGREGATES_INTO]->(:SemesterStanding)-[:DETERMINES]->(e:Entitlement) RETURN e
  UNION
  MATCH (g)-[:UNLOCKS*1..4]->(e:Entitlement) RETURN e
}
WITH DISTINCT e
OPTIONAL MATCH (e)-[:SUPERSEDES]->(prev:Entitlement)
RETURN e.entitlement_key AS key, e.type AS type, e.title AS title, e.version AS version, e.status AS status,
       prev.status AS previous_status, e.decided_at AS decided_at,
       NOT EXISTS { (:Entitlement)-[:SUPERSEDES]->(e) } AS current
ORDER BY key, version
""",
)

STUDENT_DISPUTES = NamedQuery(
    name="student_disputes",
    title="Disputes, fault attribution and payouts",
    description="Every dispute filed by or for the student, with the records it challenged and resolved, "
                "who it is attributed to, the rules applied and the payout.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (:Student {student_id: $student_id})-[f:FILED]->(d:Dispute)
MATCH (d)-[:CHALLENGES]->(old:ScoreRecord)
MATCH (d)-[:RESOLVED_BY]->(new:ScoreRecord)
OPTIONAL MATCH (d)-[:GENERATED]->(p:EscrowPayout)
RETURN d.dispute_id AS dispute_id, d.course_code AS course, d.origin AS origin, f.by AS filed_by,
       d.filed_at AS filed_at, d.fee_paid AS fee_paid, d.fault_party AS fault_party,
       d.fault_evidence AS evidence, old.record_id AS challenged, old.marks AS marks_before,
       new.record_id AS resolved_by, new.marks AS marks_after,
       COLLECT { MATCH (d)-[a:ATTRIBUTED_TO]->(x) RETURN x.name + ' [' + a.basis + ']' } AS attributed_to,
       COLLECT { MATCH (d)-[:TRIGGERED_BY_RULE]->(r:PolicyRule) RETURN r.rule_id } AS rules,
       p.harms AS harms, p.refund_amount AS refund, p.compensation_amount AS compensation, p.total AS payout
ORDER BY filed_at
""",
)

# ---------------------------------------------------------------------------
# Workflow 2: one dispute, end to end
# ---------------------------------------------------------------------------
DISPUTE_TRACE = NamedQuery(
    name="dispute_trace",
    title="Fault attribution and redress for one dispute",
    description="The dispute, both score versions with their staff, the attribution edges, the PolicyRules "
                "applied and the EscrowPayout drawn from the pool.",
    params={"dispute_id": "DSP-0142-CS204-1"},
    cypher="""
MATCH (st:Student)-[f:FILED]->(d:Dispute {dispute_id: $dispute_id})
MATCH (d)-[:CHALLENGES]->(old:ScoreRecord)
MATCH (d)-[:RESOLVED_BY]->(new:ScoreRecord)
OPTIONAL MATCH (d)-[:GENERATED]->(p:EscrowPayout)
OPTIONAL MATCH (p)-[:DRAWN_FROM]->(pool:EscrowPool)
OPTIONAL MATCH (d)-[:ROLLUP_OF]->(b:EntryBatch)
RETURN d.dispute_id AS dispute_id, st.student_id AS student_id, st.name AS student_name,
       d.course_code AS course, d.origin AS origin, f.by AS filed_by, d.filed_at AS filed_at,
       d.resolved_at AS resolved_at, d.fee_paid AS fee_paid, d.fault_party AS fault_party,
       d.fault_evidence AS evidence, b.batch_id AS rollup_of_batch,
       old{.record_id, .version, .marks, .batch_id, .reason} AS challenged,
       COLLECT { MATCH (s:Staff)-[x]->(old) RETURN s.name + ' ' + type(x) } AS challenged_staff,
       new{.record_id, .version, .marks, .batch_id, .reason} AS resolved_by,
       COLLECT { MATCH (s:Staff)-[x]->(new) RETURN s.name + ' ' + type(x) } AS resolved_staff,
       COLLECT { MATCH (d)-[a:ATTRIBUTED_TO]->(x) RETURN {party: x.name, id: coalesce(x.staff_id, x.student_id),
                 basis: a.basis} } AS attributed_to,
       COLLECT { MATCH (d)-[:TRIGGERED_BY_RULE]->(r:PolicyRule)
                 RETURN {rule_id: r.rule_id, ref: r.ordinance_ref, title: r.title, refund_fee: r.refund_fee,
                         compensation: r.compensation_amount} } AS rules,
       p{.payout_id, .harms, .refund_amount, .compensation_amount, .total, .currency} AS payout,
       pool.pool_id AS drawn_from
""",
)

# ---------------------------------------------------------------------------
# Workflow 3: certificate verification
# ---------------------------------------------------------------------------
CERTIFICATE_PROVENANCE = NamedQuery(
    name="certificate_provenance",
    title="Certificate provenance and freshness",
    description="Find a Certificate by cert_id, content_hash or verify_slug, walk upstream "
                "CERTIFIED_BY <- AGGREGATES_INTO <- COMPUTES <- SUPERSEDES* and decide VALID or STALE. "
                "The hash check of a presented document happens in the client (Cypher has no hash function).",
    params={"ref": "CERT-2026-0142"},
    cypher="""
MATCH (c:Certificate)
WHERE c.cert_id = $ref OR c.content_hash = $ref OR c.verify_slug = $ref
MATCH (s:SemesterStanding)-[:CERTIFIED_BY]->(c)
OPTIONAL MATCH (newer:SemesterStanding)-[:SUPERSEDES*1..20]->(s)
WITH c, s, newer ORDER BY newer.version DESC
WITH c, s, collect(newer)[0] AS latest
RETURN c.cert_id AS cert_id, c.student_id AS student_id, c.kind AS kind, c.issued_at AS issued_at,
       c.content_hash AS content_hash, c.verify_slug AS verify_slug, c.document AS document,
       s.standing_id AS certified_standing, s.sgpa AS printed_sgpa, s.cgpa AS printed_cgpa,
       latest.standing_id AS current_standing, latest.sgpa AS current_sgpa, latest.cgpa AS current_cgpa,
       CASE WHEN latest IS NULL THEN 'VALID' ELSE 'STALE' END AS verdict,
       COLLECT { MATCH (s)<-[:AGGREGATES_INTO]-(g:CourseGrade)<-[:SUPERSEDES*1..20]-(gl:CourseGrade)
                 WHERE NOT EXISTS { (:CourseGrade)-[:SUPERSEDES]->(gl) }
                 RETURN {course: g.course_code, printed: g.letter_grade, current: gl.letter_grade} } AS changed_grades,
       COLLECT { MATCH p = (c)<-[:CERTIFIED_BY]-(s)<-[:AGGREGATES_INTO]-(g:CourseGrade)<-[:COMPUTES]-(r:ScoreRecord)
                           <-[:SUPERSEDES*1..20]-(rl:ScoreRecord)
                 WHERE NOT EXISTS { (:ScoreRecord)-[:SUPERSEDES]->(rl) }
                 RETURN [n IN nodes(p) | coalesce(n.cert_id, n.standing_id, n.grade_id,
                         n.record_id + ' (' + toString(n.marks) + ')')] } AS correction_paths,
       COUNT { MATCH (s)<-[:AGGREGATES_INTO]-(g:CourseGrade)<-[:COMPUTES]-(:ScoreRecord)<-[:SUPERSEDES]-(:ScoreRecord)
               WHERE NOT EXISTS { (:CourseGrade)-[:SUPERSEDES]->(g) } } AS corrections_without_grade_change,
       COLLECT { MATCH (latest)-[:CERTIFIED_BY]->(c2:Certificate) RETURN c2.cert_id } AS current_certificates
""",
)

STUDENT_CERTIFICATES = NamedQuery(
    name="student_certificates",
    title="Certificates issued to a student",
    description="Certificate ids for a student, oldest first.",
    params={"student_id": "STU-0142"},
    cypher="""
MATCH (:Student {student_id: $student_id})-[:HAS_RECORD]->(:ScoreRecord)-[:COMPUTES]->(:CourseGrade)
      -[:AGGREGATES_INTO]->(:SemesterStanding)-[:CERTIFIED_BY]->(c:Certificate)
WITH DISTINCT c
RETURN c.cert_id AS cert_id, c.issued_at AS issued_at, c.purpose AS purpose
ORDER BY issued_at
""",
)

# ---------------------------------------------------------------------------
# Escrow audit
# ---------------------------------------------------------------------------
ESCROW_SUMMARY = NamedQuery(
    name="escrow_summary",
    title="Escrow pool utilisation",
    description="The year's redress reserve and what has been drawn from it.",
    cypher="""
MATCH (pool:EscrowPool)
OPTIONAL MATCH (p:EscrowPayout)-[:DRAWN_FROM]->(pool)
WITH pool, count(p) AS payouts, sum(p.total) AS drawn, sum(p.refund_amount) AS refunds,
     sum(p.compensation_amount) AS compensation
RETURN pool.pool_id AS pool_id, pool.fiscal_year AS fiscal_year, pool.currency AS currency,
       pool.allocated_amount AS allocated, drawn, refunds, compensation, payouts,
       pool.allocated_amount - drawn AS remaining,
       round(100.0 * drawn / pool.allocated_amount, 1) AS utilisation_pct
""",
)

ESCROW_BREAKDOWN = NamedQuery(
    name="escrow_breakdown",
    title="Payout decisions by fault party and origin",
    description="Every decided dispute, grouped by who was at fault and how it was opened; zero payouts "
                "are counted, which shows the engine does not pay on every dispute.",
    cypher="""
MATCH (d:Dispute)-[:GENERATED]->(p:EscrowPayout)
RETURN d.fault_party AS fault_party, d.origin AS origin, count(d) AS disputes,
       sum(p.refund_amount) AS refunds, sum(p.compensation_amount) AS compensation, sum(p.total) AS total,
       sum(CASE WHEN p.total = 0 THEN 1 ELSE 0 END) AS zero_payouts
ORDER BY total DESC, fault_party, origin
""",
)

ESCROW_BY_ROOT_CAUSE = NamedQuery(
    name="escrow_by_root_cause",
    title="Where the escrow money went, by originating batch and staff",
    description="Payouts grouped by the original batch of the first record in each disputed chain, with the "
                "clerk and verifier of that batch.",
    cypher="""
MATCH (d:Dispute)-[:GENERATED]->(p:EscrowPayout)
WHERE p.total > 0
MATCH (d)-[:CHALLENGES]->(r:ScoreRecord)
MATCH (r)-[:SUPERSEDES*0..20]->(first:ScoreRecord)-[:IN_BATCH]->(b:EntryBatch {kind: 'ORIGINAL'})
MATCH (clerk:Staff)-[:ENTERED]->(first)
MATCH (ver:Staff)-[:VERIFIED]->(first)
RETURN b.batch_id AS batch_id, clerk.name AS clerk, ver.name AS verifier,
       count(DISTINCT d) AS disputes, sum(p.total) AS total
ORDER BY total DESC, batch_id
""",
)

CYCLE_COUNTS = NamedQuery(
    name="cycle_counts",
    title="Node and relationship counts",
    description="How many nodes of each label the cycle holds.",
    cypher="""
MATCH (n)
RETURN labels(n)[0] AS label, count(n) AS nodes
ORDER BY label
""",
)

REL_COUNTS = NamedQuery(
    name="rel_counts",
    title="Relationship counts by type",
    description="How many relationships of each type the cycle holds.",
    cypher="""
MATCH ()-[r]->()
RETURN type(r) AS type, count(r) AS relationships
ORDER BY type
""",
)

# ---------------------------------------------------------------------------
# Baseline: what a flat lookup sees (used by the graph-vs-flat comparison)
# ---------------------------------------------------------------------------
FLAT_CERTIFICATE_ROW = NamedQuery(
    name="flat_certificate_row",
    title="Flat lookup: the certificate row alone",
    description="What a registry table lookup returns: the certificate's own status and hash, no traversal.",
    params={"ref": "CERT-2026-0142"},
    cypher="""
MATCH (c:Certificate)
WHERE c.cert_id = $ref OR c.content_hash = $ref OR c.verify_slug = $ref
RETURN c.cert_id AS cert_id, c.status AS status, c.content_hash AS content_hash
""",
)

# ---------------------------------------------------------------------------
# Escrow audit support: what was actually recorded per dispute
# ---------------------------------------------------------------------------
# The audit recomputes LIABILITY for every dispute and compares it with this:
# the stored EscrowPayout, whether it drew on the pool, and the rule edges.
STORED_PAYOUTS = NamedQuery(
    name="stored_payouts",
    title="Stored payout per dispute (for the liability recompute check)",
    description="Every Dispute with the EscrowPayout it GENERATED, whether that payout is DRAWN_FROM the pool, "
                "and the PolicyRules it was TRIGGERED_BY_RULE. Disputes without a payout come back with nulls.",
    cypher="""
MATCH (d:Dispute)
OPTIONAL MATCH (d)-[:GENERATED]->(p:EscrowPayout)
OPTIONAL MATCH (p)-[:DRAWN_FROM]->(pool:EscrowPool)
RETURN d.dispute_id AS dispute_id, d.fault_party AS fault_party, d.origin AS origin,
       p.payout_id AS payout_id, p.harms AS harms, p.rules AS rules,
       p.refund_amount AS refund, p.compensation_amount AS compensation, p.total AS total,
       pool.pool_id AS drawn_from,
       COLLECT { MATCH (d)-[:TRIGGERED_BY_RULE]->(r:PolicyRule) RETURN r.rule_id ORDER BY r.rule_id } AS rule_ids
ORDER BY dispute_id
""",
)

ALL: list[NamedQuery] = [
    LIABILITY, BATCH_BLAST_RADIUS, BATCH_BLAST_SUMMARY, BATCH_ROOT_CAUSE, STAFF_PAIRS,
    STUDENT_PROFILE, STUDENT_RECORDS, STUDENT_CHAINS, STUDENT_STANDINGS, STUDENT_ENTITLEMENTS,
    STUDENT_DISPUTES, STUDENT_CERTIFICATES, DISPUTE_TRACE, CERTIFICATE_PROVENANCE,
    ESCROW_SUMMARY, ESCROW_BREAKDOWN, ESCROW_BY_ROOT_CAUSE, CYCLE_COUNTS, REL_COUNTS, FLAT_CERTIFICATE_ROW,
    STORED_PAYOUTS,
]
BY_NAME: dict[str, NamedQuery] = {q.name: q for q in ALL}


def as_json() -> list[dict]:
    return [asdict(q) for q in ALL]
