"""The planted stories, checked number by number through the service layer."""
from __future__ import annotations

import pytest

from errata import domain as D
from errata import service as S
from errata.store import file_sha256


def test_store_matches_published_seal(store_path):
    published = store_path.with_suffix(".sha256").read_text(encoding="utf-8").split()[0]
    assert file_sha256(store_path) == published


# --------------------------------------------------------------- BATCH-CS204-B3
@pytest.fixture(scope="module")
def blast(conn):
    return S.batch_blast_radius(conn, D.HERO_BATCH)


def test_hero_batch_summary(blast):
    s = blast["summary"]
    assert blast["found"] is True
    assert s["records"] == 18
    assert s["scores_corrected"] == 18
    assert s["grade_changes"] == 12  # 4 scholarship + 2 prereq + 6 band-only
    assert s["scholarship_students"] == 4
    assert s["admission_students"] == 0
    assert s["prereq_blocked_students"] == 2
    assert s["prereq_clearances_flipped"] == 4
    assert s["stale_certificates"] == 3
    assert s["escrow_total"] == 97_000


def test_hero_batch_rows_add_up(blast):
    rows = blast["students"]
    assert len(rows) == 18
    assert all(r["marks_after"] - r["marks_before"] == D.HERO_MODERATION for r in rows)
    assert sum(r["escrow_total"] for r in rows) == 97_000
    assert sum(1 for r in rows if r["prereq_flips"]) == 2
    assert sum(len(r["prereq_flips"]) for r in rows) == 4
    assert len(blast["stale_certificates"]) == 3
    assert len({p["dispute_id"] for r in rows for p in r["payouts"]}) == 18


def test_hero_batch_root_cause(blast):
    rc = blast["root_cause"]
    assert rc["moderation_applied"] is False
    assert rc["entered_by"] == ["Rohit Desai (STF-C03)"]
    assert rc["verified_by"] == ["Nikhil Verma (STF-V02)"]
    assert rc["total_review_seconds"] == pytest.approx(11.0)
    assert rc["corrected_by_batches"] == [f"{D.HERO_BATCH}-R1"]


def test_hero_pair_owns_most_institute_faults(conn):
    audit = S.audit_escrow_and_staff(conn, 15)
    top = audit["staff_pairs"][0]
    assert (top["clerk_id"], top["verifier_id"]) == (D.HERO_CLERK, D.HERO_VERIFIER)
    assert top["clerk"] == "Rohit Desai" and top["verifier"] == "Nikhil Verma"
    assert top["institute_fault_disputes"] == 19
    assert top["cycle_institute_disputes"] == 27
    assert top["share_pct"] == pytest.approx(70.4)
    assert top["batches_under_threshold"] == top["batches"]  # every batch they share is rubber-stamped
    assert top["avg_batch_review_s"] < 15
    assert [(p["clerk_id"], p["verifier_id"]) for p in audit["flagged_pairs"]] == [(D.HERO_CLERK, D.HERO_VERIFIER)]
    assert audit["escrow_by_root_cause"][0]["batch_id"] == D.HERO_BATCH
    assert audit["escrow_by_root_cause"][0]["total"] == 97_000


# --------------------------------------------------------------- STU-0142
def test_multi_revision_student(conn):
    r = S.explain_student_result(conn, D.STORY_MULTI_REVISION)
    assert r["found"] is True
    (chain,) = [c for c in r["chains"] if c["course"] == "CS204"]
    assert [n["marks"] for n in reversed(chain["chain"])] == [58, 64, 76]
    assert chain["marks_path"] == "58 -> 64 -> 76"
    disputes = {d["dispute_id"]: d for d in r["disputes"]}
    assert set(disputes) == {"DSP-0142-CS204-1", "DSP-0142-CS204-2"}
    assert disputes["DSP-0142-CS204-1"]["payout"] == 6_000
    assert disputes["DSP-0142-CS204-2"]["payout"] == 2_000
    assert r["summary"]["escrow_paid"] == 8_000
    flipped = {f["key"]: (f["from"], f["to"]) for f in r["flipped_entitlements"]}
    assert flipped == {"CS351": ("BLOCKED", "CLEARED"), "CS451": ("BLOCKED", "CLEARED")}
    assert r["summary"]["certificates"] == {"CERT-2026-0142": "STALE", "CERT-2026-0142-B": "VALID"}


# --------------------------------------------------------------- STU-0088 / STU-0119
def test_student_fault_pays_nothing(conn):
    r = S.explain_student_result(conn, D.STORY_STUDENT_FAULT)
    (d,) = r["disputes"]
    assert d["dispute_id"] == "DSP-0088-CS202-1"
    assert d["fault_party"] == "STUDENT"
    assert d["payout"] == 0 and d["refund"] == 0 and d["compensation"] == 0
    assert d["rules"] == ["ORD14-7-STUDENT"]


def test_minor_institute_fault_refund_only(conn):
    r = S.explain_student_result(conn, D.STORY_MINOR_FAULT)
    (d,) = r["disputes"]
    assert d["dispute_id"] == "DSP-0119-CS201-1"
    assert d["fault_party"] == "INSTITUTE"
    assert (d["refund"], d["compensation"], d["payout"]) == (1_000, 0, 1_000)
    assert d["harms"] == "NONE"
    cs201 = [x for x in r["records"] if x["course"] == "CS201"]
    assert [x["marks"] for x in cs201] == [71, 73]
    assert len({x["grade_id"] for x in cs201}) == 1  # the correction did not change the grade
    assert r["flipped_entitlements"] == []


# --------------------------------------------------------------- certificates
def test_stale_certificate_and_its_replacement(conn):
    old = S.verify_certificate(conn, D.STORY_STALE_CERT)
    new = S.verify_certificate(conn, "CERT-2026-0142-B")
    assert old["verdict"] == "STALE"
    assert old["hash_check"]["stored_document_matches"] is True  # the hash is still valid
    assert old["provenance"]["current_certificates"] == ["CERT-2026-0142-B"]
    assert new["verdict"] == "VALID"


def test_valid_certificate_with_silent_upstream_correction(conn):
    r = S.verify_certificate(conn, "CERT-2026-0046")
    assert r["verdict"] == "VALID"
    assert r["provenance"]["corrections_without_grade_change"] >= 1
    assert r["provenance"]["changed_grades"] == []
    assert any(p[-1].startswith("SR-STU-0046-CS204-v2") for p in r["provenance"]["correction_paths"])
    assert any("did not change any printed grade" in x for x in r["reasons"])


# --------------------------------------------------------------- escrow
def test_escrow_pool(conn):
    a = S.audit_escrow_and_staff(conn)
    e = a["escrow_summary"]
    assert e["pool_id"] == D.ESCROW_POOL["pool_id"]
    assert e["allocated"] == 250_000
    assert e["drawn"] == 115_000
    assert e["payouts"] == 21
    assert e["remaining"] == 135_000
    assert sum(b["disputes"] for b in a["escrow_breakdown"]) == 37
    assert a["recompute"]["disputes"] == 37
    assert a["recompute"]["all_match"] is True
