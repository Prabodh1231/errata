"""Expected workflow vs what was recorded, the accountability timeline, and the application graph."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

import pytest

from tracegraph import service

STATES = {"NOT_REQUIRED", "DONE", "DONE_LATE", "OUT_OF_ORDER", "SKIPPED", "WAITING", "OVERDUE", "NOT_REACHED"}


def states(conn, app_id: str) -> dict[str, str]:
    return {s["step_code"]: s["state"] for s in service.workflow(conn, app_id)["workflow"]}


def test_sch1024_states(conn):
    assert states(conn, "SCH-1024") == {"SUBMIT": "DONE", "VERIFY_DOCS": "DONE", "DEPT_REVIEW": "OVERDUE",
                                        "FINANCE_CHECK": "NOT_REACHED", "FINAL_APPROVAL": "NOT_REACHED",
                                        "DISBURSE": "NOT_REACHED"}


def test_ref2207_skipped_and_late(conn):
    d = service.workflow(conn, "REF-2207")
    steps = {s["step_code"]: s for s in d["workflow"]}
    assert {k: s["state"] for k, s in steps.items()} == {
        "SUBMIT": "DONE", "VERIFY_DOCS": "DONE", "FINANCE_APPROVAL": "DONE_LATE", "SECOND_APPROVAL": "SKIPPED",
        "DISBURSE": "DONE"}
    assert steps["SECOND_APPROVAL"]["required"] is True
    assert steps["SECOND_APPROVAL"]["note"] == "No action recorded, but Disbursement was recorded on 2026-08-12"
    assert (steps["FINANCE_APPROVAL"]["days"], steps["FINANCE_APPROVAL"]["note"]) == (6.1, "Took 6.1 days (SLA 5)")
    assert d["summary"] == "1 required step skipped (Second approval); 1 step completed late"


def test_hst4410_out_of_order(conn):
    steps = {s["step_code"]: s for s in service.workflow(conn, "HST-4410")["workflow"]}
    assert {k: s["state"] for k, s in steps.items()} == {"SUBMIT": "DONE", "VERIFY_DOCS": "DONE",
                                                         "ALLOT_DECISION": "OUT_OF_ORDER"}
    assert steps["ALLOT_DECISION"]["note"] == "Recorded before Verify documents (2026-07-15 10:10)"
    assert steps["ALLOT_DECISION"]["actor_ids"] == ["EMP-031", "EMP-033"]


def test_normal_completed_application(conn, all_findings):
    d = service.workflow(conn, "SCH-1002")
    assert d["application"]["status"] == "COMPLETED"
    assert {s["state"] for s in d["workflow"]} == {"DONE"}
    assert all(s["action_ids"] and s["actor_ids"] for s in d["workflow"])
    assert d["summary"] == "all required steps recorded in order"
    assert d["off_workflow_actions"] == []
    assert not [f for f in all_findings if f["app_id"] == "SCH-1002"]


def test_small_refund_second_approval_not_required(conn):
    d = service.workflow(conn, "REF-2201")
    assert d["application"]["amount"] == 30000
    steps = {s["step_code"]: s for s in d["workflow"]}
    assert steps["SECOND_APPROVAL"]["state"] == "NOT_REQUIRED"
    assert steps["SECOND_APPROVAL"]["required"] is False
    assert steps["SECOND_APPROVAL"]["note"] == "Only above ₹50,000 (POL-FIN-07)"
    assert {k: s["state"] for k, s in steps.items() if k != "SECOND_APPROVAL"} == {
        "SUBMIT": "DONE", "VERIFY_DOCS": "DONE", "FINANCE_APPROVAL": "DONE", "DISBURSE": "DONE"}
    assert service.findings(conn, "REF-2201")["findings"] == []


def test_waiting_within_sla(conn):
    d = service.workflow(conn, "SCH-1118")
    waiting = [s for s in d["workflow"] if s["state"] == "WAITING"]
    assert len(waiting) == 1 and waiting[0]["days"] <= waiting[0]["sla_days"]
    assert waiting[0]["note"].startswith("With ") and " since 2026-09-" in waiting[0]["note"]


def test_rejected_application_not_reached(conn, q):
    app = q("MATCH (a:Application {status: 'REJECTED'}) RETURN a.id AS id ORDER BY id LIMIT 1")[0]["id"]
    d = service.workflow(conn, app)
    tail = [s for s in d["workflow"] if s["state"] == "NOT_REACHED"]
    assert tail and all(s["note"].startswith("Closed as REJECTED on 2026-") for s in tail)


def test_states_over_every_application(conn, q):
    ids = [r["id"] for r in q("MATCH (a:Application) RETURN a.id AS id, a.closed_at IS NULL AS open ORDER BY id")]
    open_ids = {r["id"] for r in q("MATCH (a:Application) WHERE a.closed_at IS NULL RETURN a.id AS id")}
    counts = Counter()
    for app in ids:
        rows = q("workflow_comparison", app_id=app)
        assert [s["seq"] for s in rows] == list(range(1, len(rows) + 1))
        st = [s["state"] for s in rows]
        assert set(st) <= STATES
        waiting = [s for s in st if s in ("WAITING", "OVERDUE")]
        assert len(waiting) == (1 if app in open_ids else 0), app
        counts.update(st)
    assert counts["SKIPPED"] == 3 and counts["OUT_OF_ORDER"] == 4
    assert (counts["OVERDUE"], counts["WAITING"]) == (20, 2)
    assert counts["NOT_REQUIRED"] == 33


# ---------------------------------------------------------------------------
# timeline
# ---------------------------------------------------------------------------
def _days(a: str, b: str) -> float:
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return (datetime.strptime(b, fmt) - datetime.strptime(a, fmt)).total_seconds() / 86400


@pytest.mark.parametrize("app_id", ["SCH-1024", "HST-4410", "REF-2207", "SCH-1102", "SCH-1047"])
def test_timeline_order_and_gaps(conn, app_id):
    t = service.timeline(conn, app_id)["timeline"]
    assert [x["at"] for x in t] == sorted(x["at"] for x in t)
    assert t[0]["gap_days"] is None and t[0]["kind"] == "SUBMIT" and t[0]["actor_role"] == "STUDENT"
    for prev, x in zip(t, t[1:]):
        assert x["gap_days"] == round(_days(prev["at"], x["at"]) + 1e-9, 1), (app_id, x["action_id"])


def test_timeline_flags(conn):
    t = service.timeline(conn, "HST-4410")["timeline"]
    assert [x["out_of_order"] for x in t] == [False, True, False, False]
    assert [x["gap_days"] for x in t] == [None, 2.9, 0.3, 6.8]
    assert [x["decision_outcome"] for x in t] == [None, "APPROVED", None, "REJECTED"]
    t = service.timeline(conn, "SCH-1102")["timeline"]
    assert [x["kind"] for x in t if x["off_workflow"]] == ["ESCALATE"]


def test_timeline_hand_offs(conn):
    t = service.timeline(conn, "REF-2207")["timeline"]
    assert [(x["actor_id"], x["handed_to_id"]) for x in t] == [
        ("STU-0154", "EMP-027"), ("EMP-027", "EMP-023"), ("EMP-023", "EMP-023"), ("EMP-023", None)]


# ---------------------------------------------------------------------------
# application graph (the focused drawing)
# ---------------------------------------------------------------------------
def test_application_graph_sch1024(q):
    edges = q("application_graph", app_id="SCH-1024")
    keys = {(e["from_id"], e["rel_type"], e["to_id"]) for e in edges}
    assert len(keys) == len(edges)
    assert ("STU-0042", "SUBMITTED", "SCH-1024") in keys
    assert ("ACT-SCH-1024-02", "HANDED_TO", "EMP-017") in keys
    assert ("EMP-017", "TOOK", "ABS-0005") in keys
    assert ("EMP-017", "WORKS_IN", "DEP-SWO") in keys
    assert ("CASE-0031", "CONCERNS", "SCH-1024") in keys
    assert [(e["rel_type"], e["from_id"], e["to_id"]) for e in edges] == sorted(
        (e["rel_type"], e["from_id"], e["to_id"]) for e in edges)


def test_application_graph_shows_other_uploaders(q):
    edges = q("application_graph", app_id="SCH-1063")
    uploaders = {e["from_id"] for e in edges if e["rel_type"] == "UPLOADED" and e["to_id"] == "DOC-4481"}
    assert uploaders == {"STU-0117", "STU-0158", "STU-0189"}


def test_decisions_cite_policies(conn):
    for app in ("REF-2207", "HST-4410", "SCH-1047"):
        missing = service.investigate(conn, app)["missing_records"]
        assert not [m for m in missing if m["kind"] == "DECISION_WITHOUT_POLICY"]
