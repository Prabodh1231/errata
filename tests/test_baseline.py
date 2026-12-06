"""The build itself: counts, background numbers, the 21-query contract, the published
exports, and a graph-vs-flat sanity check (the same answers recomputed from flat rows)."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

import pytest

from tracegraph import queries as Q
from tracegraph.domain import AS_OF, CAVEAT
from tracegraph.store import canonical, export_seed, fingerprint

ROOT = Path(__file__).resolve().parents[1]
WEB_DATA = ROOT / "web" / "public" / "data"

NODES = {"Absence": 15, "Action": 1155, "Application": 260, "Case": 40, "Decision": 213, "Department": 6,
         "Document": 536, "Employee": 40, "Organization": 1, "Policy": 12, "Student": 200, "Workflow": 6,
         "WorkflowStep": 26}
RELS = {"AFFECTED": 1155, "AT_STEP": 1064, "BELONGS_TO": 260, "CITES": 213, "CONCERNS": 44, "COVERED_BY": 13,
        "DECIDES": 213, "FOLLOWS": 260, "GOVERNED_BY": 23, "HANDED_TO": 827, "HAS_DOCUMENT": 581, "HAS_STEP": 26,
        "INVOLVES": 41, "MADE": 213, "NEXT_ACTION": 855, "NEXT_STEP": 20, "OWNED_BY": 20, "PART_OF": 6,
        "PERFORMED": 1155, "PRODUCED": 213, "RAISED": 40, "REPORTS_TO": 39, "REQUIRED_BY": 6, "SUBMITTED": 260,
        "SUPPORTED_BY": 1214, "TOOK": 15, "UPLOADED": 537, "WORKS_IN": 40}
APPS_BY_TYPE = {"SCHOLARSHIP": 70, "FEE_REFUND": 40, "HOSTEL": 50, "TRANSCRIPT": 45, "BONAFIDE": 30,
                "REEVALUATION": 25}

COLUMNS = {
    "dashboard_kpis": "applications open_applications overdue_applications completed_applications "
                      "rejected_applications open_cases cases actions documents employees departments "
                      "median_days_to_close",
    "department_load": "dept_id department employees open_items overdue_items completed_steps avg_step_days late_steps",
    "bottleneck_employees": "emp_id name role dept_id department holding overdue oldest_days app_ids absent_uncovered",
    "bottleneck_steps": "workflow_id workflow step_id step_code step_name dept_id department sla_days completed "
                        "avg_days max_days late waiting_now waiting_overdue",
    "findings": "app_id code severity title detail evidence_ids employee_ids policy_id at",
    "finding_patterns": "code severity title findings app_ids top_employee_id top_employee_name "
                        "top_employee_findings policy_id",
    "application_summary": "app_id name type status amount submitted_at closed_at days_open sla_days overdue "
                           "student_id student_name workflow_id workflow waiting_step_code waiting_step_name "
                           "holder_id holder_name holder_department documents decisions case_ids",
    "application_timeline": "action_id at kind actor_id actor_name actor_role dept_id department step_code step_seq "
                            "step_name from_status to_status reason note handed_to_id handed_to_name document_ids "
                            "decision_id decision_outcome gap_days out_of_order off_workflow",
    "workflow_comparison": "seq step_id step_code step_name role dept_id department sla_days required state "
                           "action_ids first_at actor_ids actor_names days note",
    "application_graph": "from_id from_label from_name rel_type to_id to_label to_name",
    "shared_documents": "doc_id name kind ref_no holder_name students student_ids student_names app_ids "
                        "verified_by_ids verified_by_names",
    "document_impact": "app_id student_id student_name uploaded_at status amount verified_by_ids verified_by_names "
                       "decision_outcomes decided_by_names disbursed_amount disbursed_at case_ids",
    "uncovered_absences": "absence_id emp_id name department kind starts_at ends_at days held held_app_ids",
    "employee_profile": "emp_id name role title dept_id department manager_id manager_name actions decisions "
                        "holding_app_ids overdue_app_ids absences case_ids",
    "employee_actions": "action_id at kind subject_id step_code decision_outcome",
    "case_file": "case_id name kind status opened_at closed_at summary raised_by_id raised_by_name concerns_ids "
                 "involves_ids involves_names actions",
    "node": "id label name props",
    "neighbours": "rel_type direction other_id other_label other_name total",
    "search": "id label name",
    "applications": "app_id name type status submitted_at closed_at student_name amount",
    "employees": "emp_id name role dept_id department",
}
PARAMS = {
    "dashboard_kpis": {"as_of": AS_OF}, "department_load": {"as_of": AS_OF}, "bottleneck_employees": {"as_of": AS_OF},
    "bottleneck_steps": {"as_of": AS_OF}, "findings": {"app_id": None, "as_of": AS_OF},
    "finding_patterns": {"as_of": AS_OF}, "application_summary": {"app_id": "SCH-1024", "as_of": AS_OF},
    "application_timeline": {"app_id": "SCH-1024"}, "workflow_comparison": {"app_id": "SCH-1024", "as_of": AS_OF},
    "application_graph": {"app_id": "SCH-1024"}, "shared_documents": {}, "document_impact": {"doc_id": "DOC-4481"},
    "uncovered_absences": {"as_of": AS_OF}, "employee_profile": {"emp_id": "EMP-017", "as_of": AS_OF},
    "employee_actions": {"emp_id": "EMP-017"}, "case_file": {"case_id": "CASE-0007"}, "node": {"id": "SCH-1024"},
    "neighbours": {"id": "SCH-1024", "limit": 60}, "search": {"text": "rahul", "limit": 20},
    "applications": {"type": None, "status": None, "limit": 300}, "employees": {},
}


# ---------------------------------------------------------------------------
# counts and background numbers
# ---------------------------------------------------------------------------
def test_node_counts(q):
    assert {r["l"]: r["n"] for r in q("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n")} == NODES


def test_relationship_counts(q):
    assert {r["t"]: r["n"] for r in q("MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n")} == RELS
    assert sum(RELS.values()) == 9353


def test_applications_by_type(q):
    assert {r["t"]: r["n"] for r in q("MATCH (a:Application) RETURN a.type AS t, count(*) AS n")} == APPS_BY_TYPE


def test_dashboard_kpis(q):
    assert q("dashboard_kpis")[0] == {
        "applications": 260, "open_applications": 22, "overdue_applications": 19, "completed_applications": 219,
        "rejected_applications": 19, "open_cases": 7, "cases": 40, "actions": 1155, "documents": 536,
        "employees": 40, "departments": 6, "median_days_to_close": 5.6}


def test_refund_finance_approval_runs_slow(q):
    step = {r["step_id"]: r for r in q("bottleneck_steps")}["WF-REF-3"]
    assert step["avg_days"] > step["sla_days"] == 5
    assert (step["completed"], step["late"]) == (38, 12)


def test_most_complaints_resolved_most_absences_covered(q):
    cases = {r["s"]: r["n"] for r in q("MATCH (c:Case) RETURN c.status AS s, count(*) AS n")}
    assert cases["OPEN"] == 7 and sum(cases.values()) == 40
    assert q("MATCH (ab:Absence) WHERE NOT EXISTS { (ab)-[:COVERED_BY]->() } RETURN count(ab) AS n")[0]["n"] == 2


def test_snapshot_on_organization(q):
    assert q("MATCH (o:Organization) RETURN o.snapshot_at AS s")[0]["s"] == AS_OF


def test_timestamps_are_canonical(q):
    bad = q("MATCH (x:Action) WHERE NOT x.at =~ '\\\\d{4}-\\\\d{2}-\\\\d{2}T\\\\d{2}:\\\\d{2}:\\\\d{2}Z' "
            "RETURN count(x) AS n")
    assert bad[0]["n"] == 0
    assert q("MATCH (a:Application) WHERE a.submitted_at < '2026-06-01' OR a.submitted_at > '2026-09-26' "
             "RETURN count(a) AS n")[0]["n"] == 0


# ---------------------------------------------------------------------------
# the query contract
# ---------------------------------------------------------------------------
def test_query_names_and_order():
    assert [q.name for q in Q.ALL] == list(COLUMNS)
    assert len(Q.BY_NAME) == 21


@pytest.mark.parametrize("name", list(COLUMNS))
def test_query_params_and_columns(q, name):
    nq = Q.BY_NAME[name]
    assert nq.params == PARAMS[name]
    assert nq.title and nq.description
    assert not re.search(r"datetime\(\s*\)", nq.cypher), "never use now()"
    rows = q(name)
    assert rows, name
    assert list(rows[0]) == COLUMNS[name].split()


def test_unknown_ids_return_no_rows(q):
    for name, params in [("application_summary", {"app_id": "SCH-0000"}), ("employee_profile", {"emp_id": "EMP-999"}),
                         ("case_file", {"case_id": "CASE-9999"}), ("node", {"id": "NOPE"}),
                         ("document_impact", {"doc_id": "DOC-0000"}), ("workflow_comparison", {"app_id": "X"})]:
        assert q(name, **params) == [], name


def test_neighbours_total_and_limit(q):
    rows = q("neighbours", id="EMP-009", limit=5)
    assert len(rows) == 5 and rows[0]["total"] > 5
    assert {r["direction"] for r in q("neighbours", id="SCH-1024")} == {"in", "out"}


def test_search(q):
    assert q("search", text="SCH-1024")[0]["id"] == "SCH-1024"
    assert {r["id"] for r in q("search", text="RAHUL")} >= {"STU-0042", "SCH-1024"}


def test_applications_filter(q):
    rows = q("applications", type="FEE_REFUND", status="IN_PROGRESS")
    assert [r["app_id"] for r in rows] == ["REF-2257", "REF-2259"]
    assert len(q("applications")) == 260


# ---------------------------------------------------------------------------
# published exports
# ---------------------------------------------------------------------------
def test_queries_json_in_sync():
    published = json.loads((WEB_DATA / "queries.json").read_text(encoding="utf-8"))
    assert published == Q.as_json()


@pytest.fixture(scope="module")
def seed(store_path) -> dict:
    return export_seed(store_path)


def test_fingerprint_of_store_and_seed(seed, store_path):
    published = store_path.with_suffix(".fingerprint").read_text(encoding="utf-8").split()[0]
    assert fingerprint(seed) == published
    web_seed = (WEB_DATA / "kvu_2026.seed.json").read_text(encoding="utf-8")
    assert web_seed == canonical(seed)
    assert seed["format"] == "tracegraph-seed/v1"


def test_caveat_text():
    assert CAVEAT == ("Workflow deviations and graph links are leads for review, not proof of misconduct. "
                      "Facts below are recorded data; missing records are listed separately.")


# ---------------------------------------------------------------------------
# graph vs flat: the same answers recomputed in Python from the flat export
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def flat(seed):
    nodes = {n["id"]: n for n in seed["nodes"]}
    out = defaultdict(list)
    inc = defaultdict(list)
    for r in seed["relationships"]:
        out[(r["start_node"], r["type"])].append(r["end_node"])
        inc[(r["end_node"], r["type"])].append(r["start_node"])
    return nodes, out, inc


def test_flat_shared_documents(flat, q):
    nodes, out, inc = flat
    shared = sorted(d for d, n in nodes.items() if "Document" in n["labels"]
                    and len(set(inc[(d, "UPLOADED")])) > 1)
    assert shared == [r["doc_id"] for r in q("shared_documents")] == ["DOC-4481"]


def test_flat_approver_disbursed(flat, all_findings):
    nodes, out, inc = flat
    step_code = {i: n["properties"]["code"] for i, n in nodes.items() if "WorkflowStep" in n["labels"]}
    hits = []
    for app, n in nodes.items():
        if "Application" not in n["labels"]:
            continue
        approvers, payers = set(), set()
        for act in inc[(app, "AFFECTED")]:
            code = step_code.get((out[(act, "AT_STEP")] or [None])[0])
            who = inc[(act, "PERFORMED")][0]
            if code in ("FINANCE_APPROVAL", "SECOND_APPROVAL", "FINAL_APPROVAL"):
                approvers.add(who)
            if code == "DISBURSE":
                payers.add(who)
        if approvers & payers:
            hits.append(app)
    graph = sorted(f["app_id"] for f in all_findings if f["code"] == "APPROVER_DISBURSED")
    assert sorted(hits) == graph == ["REF-2207", "REF-2213", "REF-2231"]


def test_flat_holders(flat, q):
    nodes, out, inc = flat
    held = defaultdict(list)
    for app, n in nodes.items():
        if "Application" in n["labels"] and n["properties"].get("closed_at") is None:
            acts = sorted(inc[(app, "AFFECTED")], key=lambda a: (nodes[a]["properties"]["at"], a))
            to = out[(acts[-1], "HANDED_TO")]
            if to:
                held[to[0]].append(app)
    graph = {r["emp_id"]: r["holding"] for r in q("bottleneck_employees")}
    assert {e: len(v) for e, v in held.items()} == graph
    assert len(held["EMP-017"]) == 13


def test_flat_row_hides_what_the_graph_shows(flat):
    """A flat record of REF-2207 / HST-4410 looks normal; only the linked actions show the problem."""
    nodes, _, _ = flat
    assert nodes["REF-2207"]["properties"]["status"] == "COMPLETED"
    assert nodes["HST-4410"]["properties"]["status"] == "APPROVED"
    assert not any("SECOND" in str(v) for v in nodes["REF-2207"]["properties"].values())
