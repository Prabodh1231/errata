"""Provenance invariants of the append-only graph."""
from __future__ import annotations

import pytest

from errata import queries as Q

STAFF_EDGES = ("ENTERED", "EVALUATED", "VERIFIED", "POSTED")


def test_every_score_record_has_one_of_each_staff_edge(q):
    rows = q("""
        MATCH (r:ScoreRecord)
        RETURN r.record_id AS id,
               COUNT { (:Staff)-[:ENTERED]->(r) } AS entered,
               COUNT { (:Staff)-[:EVALUATED]->(r) } AS evaluated,
               COUNT { (:Staff)-[:VERIFIED]->(r) } AS verified,
               COUNT { (:Staff)-[:POSTED]->(r) } AS posted
    """)
    assert len(rows) == 1231
    bad = [r for r in rows if (r["entered"], r["evaluated"], r["verified"], r["posted"]) != (1, 1, 1, 1)]
    assert bad == []


def test_record_status_matches_incoming_supersedes(q):
    rows = q("""
        MATCH (r:ScoreRecord)
        RETURN r.record_id AS id, r.status AS status,
               EXISTS { (:ScoreRecord)-[:SUPERSEDES]->(r) } AS superseded
    """)
    bad = [r for r in rows if r["status"] != ("SUPERSEDED" if r["superseded"] else "ACTIVE")]
    assert bad == []
    assert sum(r["superseded"] for r in rows) == 1231 - 1200  # one per correction over 1,200 (student, course) pairs


@pytest.mark.parametrize("label,key", [("ScoreRecord", "record_id"), ("CourseGrade", "grade_id"),
                                       ("SemesterStanding", "standing_id"), ("Entitlement", "entitlement_id")])
def test_supersedes_links_consecutive_versions_of_the_same_thing(q, label, key):
    rows = q(f"""
        MATCH (n:{label})-[s:SUPERSEDES]->(o)
        RETURN n.{key} AS n, labels(o)[0] AS olabel, n.key AS nkey, o.key AS okey,
               n.version AS nv, o.version AS ov, s.reason AS reason
    """)
    assert rows, label
    for r in rows:
        assert r["olabel"] == label, r
        assert r["nkey"] == r["okey"], r
        assert r["nv"] == r["ov"] + 1, r
        assert r["reason"], r


def test_supersedes_chains_are_linear_and_reach_version_one(q):
    branching = q("""
        MATCH (n:ScoreRecord)
        WHERE COUNT { (n)-[:SUPERSEDES]->() } > 1 OR COUNT { ()-[:SUPERSEDES]->(n) } > 1
        RETURN n.record_id AS id
    """)
    assert branching == []
    chains = q("""
        MATCH (latest:ScoreRecord) WHERE NOT EXISTS { (:ScoreRecord)-[:SUPERSEDES]->(latest) }
        MATCH p = (latest)-[:SUPERSEDES*0..20]->(first:ScoreRecord)
        WHERE NOT EXISTS { (first)-[:SUPERSEDES]->() }
        RETURN latest.record_id AS latest, latest.version AS version, length(p) AS hops, first.version AS first
    """)
    assert len(chains) == 1200  # one chain per (student, course)
    for c in chains:
        assert c["first"] == 1, c
        assert c["hops"] == c["version"] - 1, c


def test_every_record_is_in_its_batch_and_computes_a_grade(q):
    rows = q("""
        MATCH (r:ScoreRecord)
        RETURN r.record_id AS id, r.batch_id AS batch_prop,
               COLLECT { MATCH (r)-[:IN_BATCH]->(b:EntryBatch) RETURN b.batch_id } AS batches,
               COUNT { (r)-[:COMPUTES]->(:CourseGrade) } AS grades,
               COUNT { (:Student)-[:HAS_RECORD]->(r) } AS owners
    """)
    for r in rows:
        assert r["batches"] == [r["batch_prop"]], r
        assert r["grades"] == 1, r
        assert r["owners"] == 1, r


def test_student_chain_query_walks_the_revisions(q):
    (row,) = q(Q.STUDENT_CHAINS, student_id="STU-0142")
    assert row["corrections"] == 2
    assert [n["record_id"] for n in row["chain"]] == [
        "SR-STU-0142-CS204-v3", "SR-STU-0142-CS204-v2", "SR-STU-0142-CS204-v1"]
    assert all(row["reasons"])


def test_store_is_opened_read_only(store_path):
    import relate

    from errata.store import open_store
    c = open_store(store_path)
    try:
        with pytest.raises(relate.Error):
            c.execute("CREATE (:Probe {x: 1})")
    finally:
        c.close()
