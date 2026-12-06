"""The five planted stories (docs/design.md section 4), number by number, plus the EMP-040 control."""
from __future__ import annotations

import pytest

from tracegraph import service


def codes(findings: list[dict]) -> set[str]:
    return {f["code"] for f in findings}


# ---------------------------------------------------------------------------
# A. Rahul's stalled scholarship: SCH-1024
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def sch1024(conn):
    return service.investigate(conn, "SCH-1024")


def test_a_summary(sch1024):
    a = sch1024["application"]
    assert (a["student_id"], a["student_name"], a["amount"], a["status"]) == ("STU-0042", "Rahul Verma", 40000,
                                                                             "IN_PROGRESS")
    assert a["closed_at"] is None and a["overdue"] is True
    assert (a["days_open"], a["sla_days"]) == (91.5, 21)
    assert (a["waiting_step_code"], a["waiting_step_name"]) == ("DEPT_REVIEW", "Department review")
    assert (a["holder_id"], a["holder_name"], a["holder_department"]) == ("EMP-017", "Anil Kumar",
                                                                          "Student Welfare Office")
    assert a["decisions"] == [] and a["case_ids"] == ["CASE-0031"]


def test_a_timeline(sch1024):
    t = sch1024["timeline"]
    assert [(x["at"], x["kind"], x["actor_id"], x["step_code"], x["handed_to_id"]) for x in t] == [
        ("2026-07-01T05:00:00Z", "SUBMIT", "STU-0042", "SUBMIT", "EMP-009"),
        ("2026-07-03T06:10:00Z", "VERIFY", "EMP-009", "VERIFY_DOCS", "EMP-017"),
    ]
    assert (t[1]["from_status"], t[1]["to_status"]) == ("SUBMITTED", "IN_PROGRESS")
    assert t[0]["gap_days"] is None and t[1]["gap_days"] == 2.0
    assert len(t[0]["document_ids"]) == 3


def test_a_documents(q):
    kinds = sorted(r["kind"] for r in q("MATCH (:Student {id: 'STU-0042'})-[:UPLOADED {app_id: 'SCH-1024'}]->(d) "
                                        "RETURN d.kind AS kind"))
    assert kinds == ["BANK_PROOF", "INCOME_CERT", "MARKSHEET"]


def test_a_workflow_and_missing_records(sch1024):
    steps = {s["step_code"]: s for s in sch1024["workflow"]}
    assert steps["DEPT_REVIEW"]["state"] == "OVERDUE"
    assert (steps["DEPT_REVIEW"]["days"], steps["DEPT_REVIEW"]["sla_days"]) == (89.5, 7)
    assert steps["DEPT_REVIEW"]["note"] == "With Anil Kumar (EMP-017) since 2026-07-03, SLA 7 days"
    assert [m["kind"] for m in sch1024["missing_records"]] == ["REQUIRED_STEP_NOT_YET_RECORDED"]
    assert sch1024["missing_records"][0]["step_id"] == "WF-SCH-3"


def test_a_findings(sch1024):
    assert [f["code"] for f in sch1024["findings"]] == ["HOLDER_ABSENT_UNCOVERED", "OVERDUE_AT_STEP", "OPEN_CASE"]
    absent = sch1024["findings"][0]
    assert "ABS-0005" in absent["evidence_ids"] and absent["policy_id"] == "POL-GEN-02"
    assert absent["employee_ids"] == ["EMP-017"]
    assert sch1024["findings"][1]["detail"] == ("Waiting at Department review for 89.5 days (SLA 7) with "
                                               "Anil Kumar (EMP-017).")


def test_a_absence_and_case(q):
    ab = q("MATCH (:Employee {id: 'EMP-017'})-[:TOOK]->(ab:Absence) "
           "RETURN ab.id AS id, ab.kind AS kind, ab.starts_at AS s, ab.ends_at AS e, "
           "EXISTS { (ab)-[:COVERED_BY]->() } AS covered")
    assert ab == [{"id": "ABS-0005", "kind": "MEDICAL", "s": "2026-07-04T00:00:00Z", "e": "2026-08-10T23:59:59Z",
                   "covered": False}]
    case = q("case_file", case_id="CASE-0031")[0]
    assert (case["kind"], case["status"], case["name"]) == ("COMPLAINT", "OPEN", "Scholarship not received")
    assert case["raised_by_id"] == "STU-0042" and case["opened_at"].startswith("2026-09-02T")
    assert case["concerns_ids"] == ["SCH-1024"] and case["involves_ids"] == ["EMP-017"]
    note = [a for a in case["actions"] if a["by_id"] == "EMP-018"]
    assert len(note) == 1 and note[0]["kind"] == "NOTE" and note[0]["at"].startswith("2026-09-05")


# ---------------------------------------------------------------------------
# B. The officer bottleneck: EMP-017
# ---------------------------------------------------------------------------
def test_b_emp017_queue(q):
    rows = q("bottleneck_employees")
    top = rows[0]
    assert (top["emp_id"], top["holding"], top["overdue"], top["absent_uncovered"]) == ("EMP-017", 13, 12, True)
    assert "SCH-1024" in top["app_ids"] and all(a.startswith("SCH-") for a in top["app_ids"])
    assert max(r["overdue"] for r in rows[1:]) <= 4


def test_b_profile(q):
    p = q("employee_profile", emp_id="EMP-017")[0]
    assert len(p["overdue_app_ids"]) == 12 and len(p["holding_app_ids"]) == 13
    assert "SCH-1024" in p["overdue_app_ids"]
    assert p["case_ids"] == ["CASE-0031"]


def test_b_worst_step_and_department(q):
    step = q("bottleneck_steps")[0]
    assert (step["step_id"], step["late"], step["waiting_overdue"]) == ("WF-SCH-3", 7, 13)
    assert q("department_load")[0]["dept_id"] == "DEP-SWO"


def test_b_contrast_emp018(q):
    rows = q("""
        MATCH (:Employee {id: $e})-[:PERFORMED]->(x:Action)-[:AT_STEP]->(:WorkflowStep {code: 'DEPT_REVIEW'})
        MATCH (p:Action)-[:NEXT_ACTION]->(x)
        RETURN avg(duration.inSeconds(datetime(p.at), datetime(x.at)).seconds / 86400.0) AS avg_days,
               count(x) AS n""", e="EMP-018")[0]
    assert rows["n"] > 10 and 2.5 <= rows["avg_days"] <= 5.5


# ---------------------------------------------------------------------------
# C. Refunds without the second signature: EMP-023
# ---------------------------------------------------------------------------
BAD_REFUNDS = {"REF-2207": (62000, "2026-08-11", "2026-08-12"), "REF-2213": (58500, "2026-08-14", "2026-08-14"),
               "REF-2231": (66000, "2026-08-19", "2026-08-20")}
GOOD_REFUNDS = {"REF-2190": 75000, "REF-2219": 52000, "REF-2240": 90000, "REF-2252": 55000}


@pytest.mark.parametrize("app_id", sorted(BAD_REFUNDS))
def test_c_bad_refund(conn, app_id):
    amount, approved, disbursed = BAD_REFUNDS[app_id]
    d = service.investigate(conn, app_id)
    assert d["application"]["amount"] == amount and d["application"]["status"] == "COMPLETED"
    steps = {s["step_code"]: s for s in d["workflow"]}
    assert steps["SECOND_APPROVAL"]["state"] == "SKIPPED" and steps["SECOND_APPROVAL"]["action_ids"] == []
    assert steps["FINANCE_APPROVAL"]["actor_ids"] == ["EMP-023"] and steps["FINANCE_APPROVAL"]["first_at"][:10] == approved
    assert steps["DISBURSE"]["actor_ids"] == ["EMP-023"] and steps["DISBURSE"]["first_at"][:10] == disbursed
    by_code = {f["code"]: f for f in d["findings"]}
    assert {"SKIPPED_REQUIRED_STEP", "TWO_PERSON_RULE", "APPROVER_DISBURSED"} <= set(by_code)
    assert by_code["SKIPPED_REQUIRED_STEP"]["policy_id"] == "POL-FIN-07"
    assert by_code["TWO_PERSON_RULE"]["policy_id"] == "POL-FIN-07"
    assert by_code["APPROVER_DISBURSED"]["policy_id"] == "POL-FIN-08"
    assert by_code["APPROVER_DISBURSED"]["employee_ids"] == ["EMP-023"]
    assert [m["kind"] for m in d["missing_records"]] == ["REQUIRED_STEP_SKIPPED"]


def test_c_total(q):
    total = q("MATCH (a:Application) WHERE a.id IN $ids RETURN sum(a.amount) AS t", ids=sorted(BAD_REFUNDS))[0]["t"]
    assert total == 186500


@pytest.mark.parametrize("app_id", sorted(GOOD_REFUNDS))
def test_c_good_refunds_are_clean(conn, app_id):
    d = service.investigate(conn, app_id)
    assert d["application"]["amount"] == GOOD_REFUNDS[app_id]
    steps = {s["step_code"]: s for s in d["workflow"]}
    assert steps["FINANCE_APPROVAL"]["actor_ids"][0] in ("EMP-023", "EMP-024")
    assert steps["SECOND_APPROVAL"]["state"] in ("DONE", "DONE_LATE")
    assert steps["SECOND_APPROVAL"]["actor_ids"][0] in ("EMP-001", "EMP-002")
    assert steps["DISBURSE"]["actor_ids"] == ["EMP-025"]
    assert not codes(d["findings"]) & {"SKIPPED_REQUIRED_STEP", "TWO_PERSON_RULE", "APPROVER_DISBURSED"}


# ---------------------------------------------------------------------------
# D. One income certificate, four applications: DOC-4481
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def doc4481(conn):
    return service.document_impact(conn, "DOC-4481")


def test_d_document(doc4481):
    p = doc4481["document"]["props"]
    assert (p["kind"], p["ref_no"], p["holder_name"], p["issued_by"]) == (
        "INCOME_CERT", "INC/2026/44817", "Ramesh Gowda", "Tahsildar, Kaveri Taluk")
    assert doc4481["uploaded_by_more_than_one_student"] is True


def test_d_impact(doc4481):
    rows = {a["app_id"]: a for a in doc4481["applications"]}
    assert {k: (v["student_id"], v["status"]) for k, v in rows.items()} == {
        "SCH-1047": ("STU-0117", "COMPLETED"), "SCH-1063": ("STU-0158", "COMPLETED"),
        "SCH-1079": ("STU-0189", "APPROVED"), "SCH-1102": ("STU-0117", "IN_PROGRESS")}
    assert (rows["SCH-1047"]["disbursed_amount"], rows["SCH-1047"]["disbursed_at"][:10]) == (40000, "2026-07-30")
    assert (rows["SCH-1063"]["disbursed_amount"], rows["SCH-1063"]["disbursed_at"][:10]) == (40000, "2026-08-21")
    assert rows["SCH-1079"]["disbursed_amount"] is None and rows["SCH-1102"]["disbursed_amount"] is None
    assert all(a["verified_by_ids"] == ["EMP-009"] for a in rows.values())
    assert doc4481["summary"] == {"applications": 4, "students": 3, "disbursed_total": 80000,
                                  "approved_not_disbursed_total": 40000, "in_progress": 1,
                                  "verifier_ids": ["EMP-009"], "case_ids": ["CASE-0007"]}


def test_d_sch1079_final_approval_and_sch1102_hold(conn):
    w = {s["step_code"]: s for s in service.workflow(conn, "SCH-1079")["workflow"]}
    assert w["FINAL_APPROVAL"]["first_at"][:10] == "2026-09-12"
    t = service.timeline(conn, "SCH-1102")["timeline"]
    esc = [x for x in t if x["kind"] == "ESCALATE"]
    assert len(esc) == 1 and esc[0]["actor_id"] == "EMP-001" and esc[0]["at"][:10] == "2026-09-16"
    assert esc[0]["handed_to_id"] == "EMP-001"
    verify = [x for x in t if x["kind"] == "VERIFY"]
    assert verify[0]["at"][:10] == "2026-09-10" and verify[0]["actor_id"] == "EMP-009"
    assert "DOC-4481" in verify[0]["document_ids"]


def test_d_shared_documents_and_case(q):
    rows = q("shared_documents")
    assert [r["doc_id"] for r in rows] == ["DOC-4481"]
    r = rows[0]
    assert r["student_ids"] == ["STU-0117", "STU-0158", "STU-0189"] and r["students"] == 3
    assert r["app_ids"] == ["SCH-1047", "SCH-1063", "SCH-1079", "SCH-1102"]
    assert r["verified_by_ids"] == ["EMP-009"]
    case = q("case_file", case_id="CASE-0007")[0]
    assert (case["kind"], case["status"], case["raised_by_id"]) == ("INVESTIGATION", "OPEN", "EMP-024")
    assert case["opened_at"][:10] == "2026-09-15"
    assert case["concerns_ids"] == ["DOC-4481", "SCH-1047", "SCH-1063", "SCH-1079", "SCH-1102"]
    assert case["involves_ids"] == ["EMP-009"]


# ---------------------------------------------------------------------------
# E. Approved before verified (EMP-031) and the contradictory record (HST-4410)
# ---------------------------------------------------------------------------
EARLY = {"HST-4388": "2026-07-08", "HST-4402": "2026-07-11", "HST-4410": "2026-07-15", "HST-4431": "2026-07-20"}


@pytest.mark.parametrize("app_id", sorted(EARLY))
def test_e_out_of_order(conn, app_id):
    w = {s["step_code"]: s for s in service.workflow(conn, app_id)["workflow"]}
    allot, verify = w["ALLOT_DECISION"], w["VERIFY_DOCS"]
    assert allot["state"] == "OUT_OF_ORDER" and allot["actor_ids"][0] == "EMP-031"
    assert allot["first_at"][:10] == EARLY[app_id]
    assert verify["actor_ids"] == ["EMP-032"] and verify["first_at"][:10] == EARLY[app_id]
    assert allot["first_at"] < verify["first_at"]
    assert allot["note"].startswith("Recorded before Verify documents (")


def test_e_hst4410(conn):
    d = service.investigate(conn, "HST-4410")
    a = d["application"]
    assert (a["student_id"], a["student_name"], a["status"]) == ("STU-0093", "Ananya Krishnan", "APPROVED")
    assert [(x["outcome"], x["by_id"], x["at"]) for x in a["decisions"]] == [
        ("APPROVED", "EMP-031", "2026-07-15T04:00:00Z"), ("REJECTED", "EMP-033", "2026-07-22T06:00:00Z")]
    assert a["closed_at"] == "2026-07-15T04:00:00Z"
    assert [x["kind"] for x in d["timeline"]] == ["SUBMIT", "APPROVE", "VERIFY", "REJECT"]
    assert "REOPEN" not in {x["kind"] for x in d["timeline"]}
    reject = d["timeline"][-1]
    assert reject["reason"] == "Income above hostel concession limit"
    assert codes(d["findings"]) == {"CONFLICTING_DECISIONS", "STATUS_CONFLICT", "OUT_OF_ORDER", "OPEN_CASE"}
    assert d["missing_records"] == []


def test_e_reject_cites_policy(q):
    rows = q("MATCH (:Application {id: 'HST-4410'})<-[:DECIDES]-(d:Decision)-[:CITES]->(p:Policy) "
             "RETURN d.outcome AS o, p.id AS p ORDER BY d.at")
    assert rows[-1] == {"o": "REJECTED", "p": "POL-HST-02"}


def test_e_case_0012(q):
    case = q("case_file", case_id="CASE-0012")[0]
    assert (case["kind"], case["status"], case["raised_by_id"]) == ("COMPLAINT", "OPEN", "STU-0093")
    assert case["opened_at"][:10] == "2026-07-25"
    assert case["name"] == "Received allotment letter, then a rejection"
    assert case["concerns_ids"] == ["HST-4410"] and case["involves_ids"] == ["EMP-031", "EMP-033"]


# ---------------------------------------------------------------------------
# Control: EMP-040's uncovered absence held no file
# ---------------------------------------------------------------------------
def test_control_emp040(q):
    rows = q("uncovered_absences")
    assert [(r["absence_id"], r["emp_id"]) for r in rows] == [("ABS-0005", "EMP-017"), ("ABS-0009", "EMP-040")]
    emp017, emp040 = rows
    assert emp017["held"] == 10 and "SCH-1024" in emp017["held_app_ids"]
    assert (emp040["kind"], emp040["starts_at"], emp040["ends_at"]) == ("TRAINING", "2026-08-03T00:00:00Z",
                                                                        "2026-08-07T23:59:59Z")
    assert emp040["held"] == 0 and emp040["held_app_ids"] == []
