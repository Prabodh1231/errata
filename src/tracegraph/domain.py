"""Domain constants for the synthetic organisation TraceGraph ships with.

Everything here is fictional: "Kaveri Valley University", its departments,
employees, students, policies and workflows are generated for the demo.
The fixed parts (departments, named employees, policies, workflows and their
steps) live here; the generator (scripts/generate.py) adds the people, the
applications and their action trails from seed 42.
"""
from __future__ import annotations

from datetime import datetime, timezone

ORG_ID = "ORG-KVU"
ORG_NAME = "Kaveri Valley University"
AS_OF = "2026-09-30T18:00:00Z"  # snapshot time: every waiting-time measure is taken at this instant
CAVEAT = ("Workflow deviations and graph links are leads for review, not proof of misconduct. "
          "Facts below are recorded data; missing records are listed separately.")

LABELS = ("Organization", "Department", "Employee", "Student", "Application", "Case", "Action", "Document",
          "Decision", "Policy", "Workflow", "WorkflowStep", "Absence")


def iso(dt: datetime) -> str:
    """The one timestamp format the graph uses: 2026-07-03T06:10:00Z (UTC)."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")


AS_OF_DT = parse(AS_OF)

# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------
DEPARTMENTS: list[dict] = [
    {"id": "DEP-REG", "name": "Registry", "code": "REG"},
    {"id": "DEP-SWO", "name": "Student Welfare Office", "code": "SWO"},
    {"id": "DEP-FIN", "name": "Finance & Accounts", "code": "FIN"},
    {"id": "DEP-EXM", "name": "Examinations", "code": "EXM"},
    {"id": "DEP-HST", "name": "Hostel & Estates", "code": "HST"},
    {"id": "DEP-ACD", "name": "Academic Section", "code": "ACD"},
]
DEPT_NAME = {d["id"]: d["name"] for d in DEPARTMENTS}

# ---------------------------------------------------------------------------
# Employees: (id, name, role, title, dept, joined_on)
# ---------------------------------------------------------------------------
EMPLOYEES: list[tuple[str, str, str, str, str, str]] = [
    ("EMP-001", "Dr. Meera Iyer", "REGISTRAR", "Registrar", "DEP-REG", "2012-08-01"),
    ("EMP-002", "Prakash Hegde", "DEPUTY_REGISTRAR", "Deputy Registrar", "DEP-REG", "2015-06-15"),
    ("EMP-003", "Sunita Bhat", "OFFICER", "Assistant Registrar", "DEP-REG", "2017-01-09"),
    ("EMP-004", "Venkatesh Murthy", "CLERK", "Senior Assistant", "DEP-REG", "2009-03-02"),
    ("EMP-005", "Farida Begum", "CLERK", "Assistant", "DEP-REG", "2019-07-22"),
    ("EMP-006", "Rajesh Nair", "CLERK", "Dispatch Assistant", "DEP-REG", "2016-11-14"),
    ("EMP-007", "Shobha Reddy", "OFFICER", "Section Officer", "DEP-REG", "2013-04-01"),
    ("EMP-008", "Manjunath Swamy", "CLERK", "Record Keeper", "DEP-REG", "2021-02-01"),
    ("EMP-009", "Suresh Pillai", "CLERK", "Senior Assistant", "DEP-SWO", "2011-06-20"),
    ("EMP-010", "Dr. Asha Varghese", "HEAD", "Dean of Student Welfare", "DEP-SWO", "2014-08-18"),
    ("EMP-011", "Naveen Shenoy", "CLERK", "Assistant", "DEP-SWO", "2018-09-03"),
    ("EMP-012", "Rekha Bhandari", "CLERK", "Assistant", "DEP-SWO", "2020-01-06"),
    ("EMP-013", "Imran Sheikh", "OFFICER", "Section Officer", "DEP-SWO", "2016-07-11"),
    ("EMP-014", "Geetha Srinivas", "CLERK", "Assistant", "DEP-SWO", "2022-03-14"),
    ("EMP-015", "Vinod Patil", "CLERK", "Data Entry Operator", "DEP-SWO", "2023-06-01"),
    ("EMP-016", "Usha Kamath", "OFFICER", "Welfare Officer", "DEP-SWO", "2015-10-05"),
    ("EMP-017", "Anil Kumar", "OFFICER", "Section Officer (Scholarships)", "DEP-SWO", "2010-02-15"),
    ("EMP-018", "Kavita Rao", "OFFICER", "Section Officer (Scholarships)", "DEP-SWO", "2018-12-03"),
    ("EMP-019", "Dr. Sanjay Deshpande", "HEAD", "Controller of Examinations", "DEP-EXM", "2013-05-20"),
    ("EMP-020", "Pooja Iyengar", "OFFICER", "Assistant Controller", "DEP-EXM", "2017-08-28"),
    ("EMP-021", "Ganesh Hebbar", "CLERK", "Assistant", "DEP-EXM", "2014-01-13"),
    ("EMP-022", "Lata Prabhu", "CLERK", "Assistant", "DEP-EXM", "2019-04-08"),
    ("EMP-023", "Deepak Menon", "ACCOUNTANT", "Accounts Officer", "DEP-FIN", "2012-09-10"),
    ("EMP-024", "Lakshmi Narayanan", "HEAD", "Finance Officer", "DEP-FIN", "2011-03-21"),
    ("EMP-025", "Arun Mathew", "ACCOUNTANT", "Accountant", "DEP-FIN", "2016-02-29"),
    ("EMP-026", "Sowmya Rangan", "ACCOUNTANT", "Accountant", "DEP-FIN", "2019-08-12"),
    ("EMP-027", "Kiran Poojary", "CLERK", "Accounts Assistant", "DEP-FIN", "2020-10-19"),
    ("EMP-028", "Nandini Acharya", "CLERK", "Accounts Assistant", "DEP-FIN", "2021-07-05"),
    ("EMP-029", "Mahesh Bangera", "CLERK", "Accounts Assistant", "DEP-FIN", "2017-12-11"),
    ("EMP-030", "Zainab Ali", "ACCOUNTANT", "Cashier", "DEP-FIN", "2022-01-17"),
    ("EMP-031", "Ravi Shetty", "OFFICER", "Hostel Officer", "DEP-HST", "2015-05-04"),
    ("EMP-032", "Priya Das", "CLERK", "Hostel Assistant", "DEP-HST", "2020-06-22"),
    ("EMP-033", "Mohan Rao", "HEAD", "Chief Warden", "DEP-HST", "2010-07-01"),
    ("EMP-034", "Salma Khan", "CLERK", "Hostel Assistant", "DEP-HST", "2021-09-13"),
    ("EMP-035", "Dinesh Kotian", "OFFICER", "Assistant Warden", "DEP-HST", "2018-03-26"),
    ("EMP-036", "Jyothi Pai", "CLERK", "Hostel Assistant", "DEP-HST", "2023-01-02"),
    ("EMP-037", "Dr. Ramya Subramanian", "HEAD", "Head, Academic Section", "DEP-ACD", "2014-11-24"),
    ("EMP-038", "Sudhir Naik", "OFFICER", "Section Officer", "DEP-ACD", "2016-06-06"),
    ("EMP-039", "Anitha Fernandes", "CLERK", "Assistant", "DEP-ACD", "2019-02-18"),
    ("EMP-040", "Vikram Salian", "CLERK", "Assistant", "DEP-ACD", "2022-08-08"),
]


def manager_of(emp_id: str) -> str | None:
    """REPORTS_TO: staff report to their department head; heads and the Deputy Registrar to the Registrar."""
    role = {e[0]: e[2] for e in EMPLOYEES}
    dept = {e[0]: e[4] for e in EMPLOYEES}
    if role[emp_id] == "REGISTRAR":
        return None
    if role[emp_id] in ("HEAD", "DEPUTY_REGISTRAR"):
        return "EMP-001"
    if dept[emp_id] == "DEP-REG":
        return "EMP-002"
    heads = [e[0] for e in EMPLOYEES if e[4] == dept[emp_id] and e[2] == "HEAD"]
    return heads[0]


# ---------------------------------------------------------------------------
# Policies
# ---------------------------------------------------------------------------
POLICIES: list[dict] = [
    {"id": "POL-GEN-01", "name": "Service-level timelines", "kind": "SLA", "applies_to": "ALL",
     "clause": "Every workflow step must be completed within the service-level days set for it, and every "
               "application within its workflow's end-to-end timeline."},
    {"id": "POL-GEN-02", "name": "Cover during absence", "kind": "CONDUCT", "applies_to": "ALL",
     "clause": "Cover must be assigned for any absence over 3 days: a named colleague takes over the files "
               "the absent employee holds."},
    {"id": "POL-SCH-02", "name": "Scholarship document checklist", "kind": "DOCUMENTS", "applies_to": "WF-SCH",
     "clause": "A scholarship application must carry an income certificate, the latest marksheet and bank proof, "
               "verified by the Student Welfare Office before department review."},
    {"id": "POL-SCH-04", "name": "Scholarship eligibility", "kind": "ELIGIBILITY", "applies_to": "WF-SCH",
     "clause": "Merit-cum-means scholarships are open to students whose annual family income is at most "
               "₹2,50,000, as shown on a current income certificate."},
    {"id": "POL-FIN-03", "name": "Fee refund rules", "kind": "ELIGIBILITY", "applies_to": "WF-REF",
     "clause": "Fees are refunded on withdrawal within the first 30 days of term, or for excess or duplicate "
               "payments, against the original fee receipt."},
    {"id": "POL-FIN-07", "name": "Two approvers for large refunds", "kind": "APPROVAL", "applies_to": "WF-REF",
     "threshold_amount": 50000, "min_approvers": 2,
     "clause": "Refunds above ₹50,000 need two different approvers, the second at Registrar level "
               "(Registrar or Deputy Registrar)."},
    {"id": "POL-FIN-08", "name": "Segregation of payment duties", "kind": "SEGREGATION", "applies_to": "ALL",
     "clause": "The person who approves a payment must not disburse it."},
    {"id": "POL-HST-01", "name": "Verify before allotment", "kind": "DOCUMENTS", "applies_to": "WF-HST",
     "clause": "Documents must be verified by the Hostel Office before an allotment decision is recorded."},
    {"id": "POL-HST-02", "name": "Hostel allotment eligibility", "kind": "ELIGIBILITY", "applies_to": "WF-HST",
     "clause": "Concessional hostel seats go to students with annual family income up to ₹4,00,000; "
               "outstation and first-year students have priority."},
    {"id": "POL-TRN-01", "name": "Transcript issue", "kind": "DOCUMENTS", "applies_to": "WF-TRN",
     "clause": "A transcript is prepared only after fee clearance is verified, and is signed by a Deputy "
               "Registrar before dispatch."},
    {"id": "POL-EXM-02", "name": "Re-evaluation", "kind": "ELIGIBILITY", "applies_to": "WF-REV",
     "clause": "Re-evaluation may be requested within 15 days of the result with a fee of ₹1,000 per paper; "
               "the result is published by the Controller of Examinations."},
    {"id": "POL-ACD-01", "name": "Bonafide certificates", "kind": "DOCUMENTS", "applies_to": "WF-BON",
     "clause": "A bonafide certificate is issued only against verified enrolment and a valid university ID."},
]

# ---------------------------------------------------------------------------
# Workflows and their steps
# ---------------------------------------------------------------------------
# step tuple: (code, name, role, dept, sla_days, min_amount, required_by policy)
WORKFLOWS: dict[str, dict] = {
    "WF-SCH": {"name": "Scholarship", "app_type": "SCHOLARSHIP", "prefix": "SCH", "sla_days": 21,
               "policies": ["POL-GEN-01", "POL-GEN-02", "POL-SCH-02", "POL-SCH-04", "POL-FIN-08"],
               "steps": [
                   ("SUBMIT", "Submission", "STUDENT", None, None, None, None),
                   ("VERIFY_DOCS", "Verify documents", "CLERK", "DEP-SWO", 3, None, "POL-SCH-02"),
                   ("DEPT_REVIEW", "Department review", "OFFICER", "DEP-SWO", 7, None, None),
                   ("FINANCE_CHECK", "Finance check", "ACCOUNTANT", "DEP-FIN", 5, None, None),
                   ("FINAL_APPROVAL", "Final approval", "REGISTRAR/DEPUTY_REGISTRAR", "DEP-REG", 3, None, None),
                   ("DISBURSE", "Disbursement", "ACCOUNTANT", "DEP-FIN", 3, None, None),
               ]},
    "WF-REF": {"name": "Fee refund", "app_type": "FEE_REFUND", "prefix": "REF", "sla_days": 15,
               "policies": ["POL-GEN-01", "POL-GEN-02", "POL-FIN-03", "POL-FIN-07", "POL-FIN-08"],
               "steps": [
                   ("SUBMIT", "Submission", "STUDENT", None, None, None, None),
                   ("VERIFY_DOCS", "Verify documents", "CLERK", "DEP-FIN", 3, None, None),
                   ("FINANCE_APPROVAL", "Finance approval", "ACCOUNTANT/HEAD", "DEP-FIN", 5, None, None),
                   ("SECOND_APPROVAL", "Second approval", "REGISTRAR/DEPUTY_REGISTRAR", "DEP-REG", 3, 50000,
                    "POL-FIN-07"),
                   ("DISBURSE", "Disbursement", "ACCOUNTANT", "DEP-FIN", 3, None, None),
               ]},
    "WF-HST": {"name": "Hostel allotment", "app_type": "HOSTEL", "prefix": "HST", "sla_days": 10,
               "policies": ["POL-GEN-01", "POL-GEN-02", "POL-HST-01", "POL-HST-02"],
               "steps": [
                   ("SUBMIT", "Submission", "STUDENT", None, None, None, None),
                   ("VERIFY_DOCS", "Verify documents", "CLERK", "DEP-HST", 3, None, "POL-HST-01"),
                   ("ALLOT_DECISION", "Allotment decision", "OFFICER/HEAD", "DEP-HST", 5, None, None),
               ]},
    "WF-TRN": {"name": "Transcript", "app_type": "TRANSCRIPT", "prefix": "TRN", "sla_days": 12,
               "policies": ["POL-GEN-01", "POL-GEN-02", "POL-TRN-01"],
               "steps": [
                   ("SUBMIT", "Submission", "STUDENT", None, None, None, None),
                   ("VERIFY_FEE", "Fee check", "CLERK", "DEP-FIN", 2, None, "POL-TRN-01"),
                   ("PREPARE", "Prepare transcript", "CLERK", "DEP-EXM", 5, None, None),
                   ("SIGN", "Signature", "DEPUTY_REGISTRAR", "DEP-REG", 2, None, None),
                   ("DISPATCH", "Dispatch", "CLERK", "DEP-REG", 2, None, None),
               ]},
    "WF-BON": {"name": "Bonafide certificate", "app_type": "BONAFIDE", "prefix": "BON", "sla_days": 5,
               "policies": ["POL-GEN-01", "POL-GEN-02", "POL-ACD-01"],
               "steps": [
                   ("SUBMIT", "Submission", "STUDENT", None, None, None, None),
                   ("VERIFY", "Verify enrolment", "CLERK", "DEP-ACD", 2, None, "POL-ACD-01"),
                   ("ISSUE", "Issue", "OFFICER", "DEP-ACD", 2, None, None),
               ]},
    "WF-REV": {"name": "Re-evaluation", "app_type": "REEVALUATION", "prefix": "REV", "sla_days": 20,
               "policies": ["POL-GEN-01", "POL-GEN-02", "POL-EXM-02"],
               "steps": [
                   ("SUBMIT", "Submission", "STUDENT", None, None, None, None),
                   ("VERIFY_FEE", "Fee check", "CLERK", "DEP-FIN", 2, None, "POL-EXM-02"),
                   ("EVALUATE", "Re-evaluation", "OFFICER", "DEP-EXM", 10, None, None),
                   ("PUBLISH", "Publish result", "HEAD", "DEP-EXM", 3, None, None),
               ]},
}

APP_TYPE_TITLE = {"SCHOLARSHIP": "Scholarship", "FEE_REFUND": "Fee refund", "HOSTEL": "Hostel allotment",
                  "TRANSCRIPT": "Transcript", "BONAFIDE": "Bonafide certificate", "REEVALUATION": "Re-evaluation"}
WORKFLOW_OF_TYPE = {wf["app_type"]: wid for wid, wf in WORKFLOWS.items()}

# step code -> action kind recorded when the step is done
STEP_KIND = {
    "SUBMIT": "SUBMIT", "VERIFY_DOCS": "VERIFY", "VERIFY_FEE": "VERIFY", "VERIFY": "VERIFY",
    "DEPT_REVIEW": "REVIEW", "FINANCE_CHECK": "REVIEW", "FINAL_APPROVAL": "APPROVE",
    "FINANCE_APPROVAL": "APPROVE", "SECOND_APPROVAL": "APPROVE", "ALLOT_DECISION": "APPROVE",
    "DISBURSE": "DISBURSE", "PREPARE": "PREPARE", "SIGN": "SIGN", "DISPATCH": "DISPATCH", "ISSUE": "ISSUE",
    "EVALUATE": "EVALUATE", "PUBLISH": "PUBLISH",
}
OFF_WORKFLOW_KINDS = ("RETURN", "NOTE", "ESCALATE", "REOPEN")
# Step codes whose actions approve a payment (TWO_PERSON_RULE counts the first two; APPROVER_DISBURSED all three).
APPROVAL_STEPS = ("FINANCE_APPROVAL", "SECOND_APPROVAL", "FINAL_APPROVAL")

KIND_TITLE = {
    "RETURN": "Returned to student", "RESUBMIT": "Resubmission", "NOTE": "Note", "ESCALATE": "Escalation",
    "REOPEN": "Reopened", "REJECT": "Rejection",
}

DOC_KIND_TITLE = {
    "INCOME_CERT": "Income certificate", "MARKSHEET": "Marksheet", "BANK_PROOF": "Bank proof",
    "ID_PROOF": "University ID", "FEE_RECEIPT": "Fee receipt", "MEDICAL_CERT": "Medical certificate",
    "ALLOTMENT_LETTER": "Allotment letter",
}

# ---------------------------------------------------------------------------
# Named students in the planted stories
# ---------------------------------------------------------------------------
NAMED_STUDENTS: dict[str, tuple[str, str, int]] = {
    "STU-0042": ("Rahul Verma", "B.Tech Computer Science", 2),
    "STU-0093": ("Ananya Krishnan", "B.Sc Physics", 1),
    "STU-0117": ("Ramesh Gowda", "B.Com", 3),
    "STU-0158": ("Nikhil Joshi", "B.Tech Electronics", 2),
    "STU-0189": ("Sneha Kulkarni", "BA Economics", 2),
}

PROGRAMMES: list[tuple[str, int]] = [  # (programme, years)
    ("B.Tech Computer Science", 4), ("B.Tech Electronics", 4), ("B.Tech Civil", 4), ("B.Sc Physics", 3),
    ("B.Sc Chemistry", 3), ("B.Com", 3), ("BA Economics", 3), ("BBA", 3), ("M.Sc Mathematics", 2), ("MBA", 2),
]
