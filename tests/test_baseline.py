"""Graph vs flat baseline: what a row lookup sees, and what it misses."""
from __future__ import annotations

import json

from errata import domain as D
from errata import queries as Q
from errata import service as S

# A flat score table: the rows themselves, no relationships followed.
FLAT_SCORE_ROWS = """
MATCH (r:ScoreRecord)
WHERE r.student_id = $student_id AND r.course_code = 'CS204' AND r.batch_id = $batch_id
RETURN properties(r) AS row
"""


def test_flat_certificate_lookup_says_fine_graph_says_stale(q, conn):
    (row,) = q(Q.FLAT_CERTIFICATE_ROW, ref=D.STORY_STALE_CERT)
    assert row["status"] == "ISSUED"
    (doc,) = q("MATCH (c:Certificate {cert_id: $id}) RETURN c.document AS d", id=D.STORY_STALE_CERT)
    assert S.document_hash(json.loads(doc["d"])) == row["content_hash"]  # flat check: issued, hash matches

    graph = S.verify_certificate(conn, D.STORY_STALE_CERT)
    assert graph["verdict"] == "STALE"
    assert graph["flat_lookup"]["status"] == "ISSUED"  # the service shows both views side by side


def test_flat_rows_cannot_see_the_two_hop_clearance(q, conn):
    blast = S.batch_blast_radius(conn, D.HERO_BATCH)
    blocked = [s for s in blast["students"] if s["prereq_flips"]]
    assert len(blocked) == 2
    for s in blocked:
        flat = q(FLAT_SCORE_ROWS, student_id=s["student_id"], batch_id=D.HERO_BATCH)
        assert len(flat) == 1
        assert "CS451" not in json.dumps(flat)  # the row knows marks, not what they unlock

        titles = {f["title"]: (f["before"], f["after"]) for f in s["prereq_flips"]}
        assert titles["Clearance for CS451 Advanced Machine Learning"] == ("BLOCKED", "CLEARED")

        (hop,) = q("""
            MATCH (:ScoreRecord {record_id: $rid})-[:COMPUTES]->(g:CourseGrade)
            MATCH p = (g)-[:UNLOCKS*]->(e:Entitlement {entitlement_key: 'CS451'})
            RETURN min(length(p)) AS hops
        """, rid=s["record_id"])
        assert hop["hops"] == 2  # CourseGrade -UNLOCKS-> CS351 -UNLOCKS-> CS451
