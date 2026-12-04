"""Service contract: not-found responses, JSON-serialisable results, query logs, query parity."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from errata import queries as Q
from errata import service as S

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_QUERY_NAMES = [
    "liability", "batch_blast_radius", "batch_blast_summary", "batch_root_cause", "staff_pairs",
    "student_profile", "student_records", "student_chains", "student_standings", "student_entitlements",
    "student_disputes", "student_certificates", "dispute_trace", "certificate_provenance",
    "escrow_summary", "escrow_breakdown", "escrow_by_root_cause", "cycle_counts", "rel_counts",
    "flat_certificate_row",
]

CALLS = [
    (S.explain_student_result, ("STU-0142",)),
    (S.trace_fault_and_redress, ("DSP-0142-CS204-1",)),
    (S.batch_blast_radius, ("BATCH-CS204-B3",)),
    (S.verify_certificate, ("CERT-2026-0142",)),
    (S.audit_escrow_and_staff, (15,)),
]


@pytest.mark.parametrize("fn,args", CALLS, ids=[f.__name__ for f, _ in CALLS])
def test_results_are_json_and_log_their_queries(conn, fn, args):
    r = fn(conn, *args)
    assert r["found"] is True
    assert json.loads(json.dumps(r, allow_nan=False)) == r
    assert r["queries"], fn.__name__
    for entry in r["queries"]:
        assert entry["name"] in Q.BY_NAME
        assert isinstance(entry["ms"], float) and entry["ms"] >= 0
        assert set(entry["params"]) == set(Q.BY_NAME[entry["name"]].params)


@pytest.mark.parametrize("fn,ident", [
    (S.explain_student_result, "STU-9999"),
    (S.trace_fault_and_redress, "DSP-9999-CS204-1"),
    (S.batch_blast_radius, "BATCH-XX999-B1"),
    (S.verify_certificate, "CERT-2026-9999"),
    (S.explain_student_result, "DSP-0142-CS204-1"),  # an id of the wrong kind is not found either
])
def test_unknown_ids_are_not_found(conn, fn, ident):
    r = fn(conn, ident)
    assert r["found"] is False
    assert r["message"] == f"{ident} not found in cycle graph"
    assert len(r["queries"]) == 1 and r["queries"][0]["rows"] == 0
    json.dumps(r)


def test_ids_are_trimmed(conn):
    assert S.explain_student_result(conn, "  STU-0142 ")["student_id"] == "STU-0142"


def test_explain_includes_lineage_with_staff(conn):
    r = S.explain_student_result(conn, "STU-0142")
    assert r["profile"]["name"]
    assert len(r["records"]) == 8
    v1 = next(x for x in r["records"] if x["record_id"] == "SR-STU-0142-CS204-v1")
    assert (v1["entered_by"], v1["verified_by"], v1["status"]) == ("Rohit Desai", "Nikhil Verma", "SUPERSEDED")
    assert [s["current"] for s in r["standings"]] == [False, False, True]
    assert sum(e["flipped"] for e in r["entitlements"]) == 2


def test_trace_rollup_dispute(conn):
    r = S.trace_fault_and_redress(conn, "DSP-0062-CS204-AUTO")
    t = r["dispute_trace"]
    assert t["rollup_of_batch"] == "BATCH-CS204-B3"
    assert t["origin"] == "AUTO_BATCH"
    assert r["liability"]["total"] == 20_000
    assert r["recomputed_matches_stored"] is True
    assert "DSP-0062-CS204-AUTO -[:ROLLUP_OF]-> BATCH-CS204-B3" in r["paths"]


def test_trace_zero_payout_is_not_drawn(conn):
    r = S.trace_fault_and_redress(conn, "DSP-0088-CS202-1")
    assert r["stored_payout"]["total"] == 0
    assert r["dispute_trace"]["drawn_from"] is None
    assert r["recomputed_matches_stored"] is True


def test_every_dispute_traces_and_matches(conn, q):
    ids = [r["id"] for r in q("MATCH (d:Dispute) RETURN d.dispute_id AS id ORDER BY id")]
    assert len(ids) == 37
    assert all(S.trace_fault_and_redress(conn, d)["recomputed_matches_stored"] for d in ids)


def test_audit_threshold_changes_flags(conn):
    assert S.audit_escrow_and_staff(conn, 1)["flagged_pairs"] == []
    assert len(S.audit_escrow_and_staff(conn, 10_000)["flagged_pairs"]) == 10


def test_run_query_and_unknown_parameter(conn):
    r = S.run_query(conn, "liability", {"dispute_id": "DSP-0119-CS201-1"})
    assert [row["total"] for row in r["rows"]] == [1_000]
    with pytest.raises(KeyError):
        S.run_query(conn, "no_such_query")
    with pytest.raises(ValueError):
        S.run_query(conn, "escrow_summary", {"x": 1})


def test_named_queries_are_append_only():
    names = [q.name for q in Q.ALL]
    assert names[: len(ORIGINAL_QUERY_NAMES)] == ORIGINAL_QUERY_NAMES
    assert len(set(names)) == len(names)
    assert Q.BY_NAME["stored_payouts"] is Q.ALL[-1]


def test_browser_queries_match_python_text():
    """Whatever web/public/data/queries.json carries must be byte-identical to queries.py."""
    path = ROOT / "web" / "public" / "data" / "queries.json"
    if not path.exists():
        pytest.skip("web query export not generated")
    exported = json.loads(path.read_text(encoding="utf-8"))
    for entry in exported:
        q = Q.BY_NAME[entry["name"]]
        assert entry["cypher"] == q.cypher, entry["name"]
        assert entry["params"] == q.params, entry["name"]
