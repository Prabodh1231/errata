"""Redress liability (KVU Ordinance 14): the four kinds of dispute, plus an
independent Python oracle built from domain.POLICY_RULES for all 37."""
from __future__ import annotations

import pytest

from errata import domain as D
from errata import queries as Q
from errata import service as S


@pytest.fixture(scope="module")
def liability(conn):
    rows = [dict(r) for r in conn.execute(Q.LIABILITY.cypher, {"dispute_id": None}).fetchall()]
    return {r["dispute_id"]: r for r in rows}


@pytest.fixture(scope="module")
def rollups(conn):
    rows = conn.execute("MATCH (d:Dispute)-[:ROLLUP_OF]->(b:EntryBatch) RETURN d.dispute_id AS d, b.batch_id AS b")
    return {r["d"]: r["b"] for r in rows.fetchall()}


def oracle(row: dict, rollup: bool) -> tuple[list[str], int, int]:
    """Rules, refund and compensation as Ordinance 14 states them, from the domain constants."""
    rules = [r for r in D.POLICY_RULES
             if r["fault_type"] == row["fault_party"]
             and (r["harm_type"] == "ANY" or r["harm_type"] in row["harms"]
                  or (r["harm_type"] == "BATCH_ROLLUP" and rollup))]
    refund = row["fee_paid"] if any(r["refund_fee"] for r in rules) else 0
    compensation = max((r["compensation_amount"] for r in rules), default=0)
    return sorted(r["rule_id"] for r in rules), refund, compensation


def test_every_dispute_matches_the_ordinance(liability, rollups):
    assert len(liability) == 37
    for did, row in liability.items():
        rules, refund, compensation = oracle(row, did in rollups)
        assert sorted(row["rule_ids"]) == rules, did
        assert (row["refund"], row["compensation"]) == (refund, compensation), did
        assert row["total"] == refund + compensation, did


def test_grade_band_harm_iff_letter_grade_changed(liability):
    for did, row in liability.items():
        changed = D.grade_for(row["marks_before"])[0] != D.grade_for(row["marks_after"])[0]
        assert ("GRADE_BAND" in row["harms"]) == changed, did


def test_single_dispute_param_matches_full_run(conn, liability):
    for did in ("DSP-0142-CS204-1", "DSP-0088-CS202-1", "DSP-0119-CS201-1", "DSP-0062-CS204-AUTO"):
        one = [dict(r) for r in conn.execute(Q.LIABILITY.cypher, {"dispute_id": did}).fetchall()]
        assert one == [liability[did]]


# 1. institute fault with material harm ------------------------------------------------
def test_institute_fault_material_harm_takes_highest_tier_not_sum(liability):
    r = liability["DSP-0142-CS204-1"]
    assert r["fault_party"] == "INSTITUTE"
    assert set(r["harms"]) == {"GRADE_BAND", "PREREQ"}
    assert r["rule_ids"] == ["ORD14-2-REFUND", "ORD14-3-GRADE", "ORD14-4-PREREQ"]
    assert r["refund"] == 1_000
    assert r["compensation"] == 5_000  # tier 2 only, not 1,000 + 5,000
    assert r["total"] == 6_000


def test_scholarship_harm_pays_tier_four(liability):
    hits = [r for r in liability.values() if r["fault_party"] == "INSTITUTE" and "SCHOLARSHIP" in r["harms"]]
    assert len(hits) == 4
    assert all(r["compensation"] == 20_000 for r in hits)


# 2. institute fault, no grade change ----------------------------------------------------
def test_institute_minor_fault_refunds_fee_only(liability):
    r = liability["DSP-0119-CS201-1"]
    assert r["fault_party"] == "INSTITUTE"
    assert (r["marks_before"], r["marks_after"]) == (71, 73)
    assert r["harms"] == []
    assert r["rule_ids"] == ["ORD14-2-REFUND"]
    assert (r["refund"], r["compensation"], r["total"]) == (1_000, 0, 1_000)


# 3. student fault -----------------------------------------------------------------------
def test_student_fault_pays_nothing_even_with_harm(liability):
    r = liability["DSP-0088-CS202-1"]
    assert r["fault_party"] == "STUDENT"
    assert r["harms"] == ["GRADE_BAND"]  # the grade did change...
    assert r["rule_ids"] == ["ORD14-7-STUDENT"]
    assert r["total"] == 0  # ...but the error was the student's own
    student = [x for x in liability.values() if x["fault_party"] == "STUDENT"]
    assert len(student) == 4
    assert all(x["total"] == 0 and x["rule_ids"] == ["ORD14-7-STUDENT"] for x in student)
    assert max(len(x["harms"]) for x in student) >= 3


def test_no_fault_retains_fee(liability):
    none = [x for x in liability.values() if x["fault_party"] == "NONE"]
    assert len(none) == 6
    for x in none:
        assert x["marks_before"] == x["marks_after"]
        assert x["rule_ids"] == ["ORD14-8-NOFAULT"]
        assert x["total"] == 0


# 4. batch roll-up -----------------------------------------------------------------------
def test_batch_rollup(liability, rollups):
    assert len(rollups) == 18 and set(rollups.values()) == {D.HERO_BATCH}
    rolled = [liability[d] for d in rollups]
    assert all("ORD14-9-BATCH" in r["rule_ids"] for r in rolled)
    assert not any("ORD14-9-BATCH" in r["rule_ids"] for d, r in liability.items() if d not in rollups)
    auto = [r for r in rolled if r["origin"] == "AUTO_BATCH"]
    assert len(auto) == 17
    assert all(r["fee_paid"] == 0 and r["refund"] == 0 for r in auto)  # nothing paid, nothing refunded
    (filed,) = [r for r in rolled if r["origin"] == "STUDENT"]
    assert filed["refund"] == 1_000
    assert all(r["total"] == 0 for r in rolled if not r["harms"])  # re-opened, no harm, no money
    assert sum(r["total"] for r in rolled) == 97_000


def test_stored_payouts_match_recompute(conn):
    a = S.audit_escrow_and_staff(conn)
    assert a["recompute"]["matches"] == 37
    assert a["recompute"]["mismatches"] == []
    assert a["recompute"]["recomputed_total"] == a["recompute"]["stored_total"] == 115_000
    assert a["recompute"]["pool_drawn_matches_payouts"] is True
    for did in ("DSP-0142-CS204-1", "DSP-0088-CS202-1", "DSP-0119-CS201-1", "DSP-0062-CS204-AUTO"):
        t = S.trace_fault_and_redress(conn, did)
        assert t["recomputed_matches_stored"] is True, did
