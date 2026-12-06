"""Every Cypher statement TraceGraph runs: the single source of truth.

The CLI, the MCP server, the tests and the browser explorer all run these
exact strings (the browser gets them through web/public/data/queries.json),
so a result in one surface can be checked against another. All logic lives in
Cypher: nothing is post-processed in Python, because the browser runs the same
text on @relate/relate-wasm and must return the same rows.

Shared definitions (docs/design.md §5), written once below as Cypher fragments
and inlined into the queries that need them:
  required(step, app)  step.required AND (step.min_amount IS NULL OR app.amount > step.min_amount)
  holder               HANDED_TO target of the app's latest action (the one with no NEXT_ACTION)
  waiting step         lowest-seq required step with no AT_STEP action on the app
  step wait            days from the previous action in the NEXT_ACTION chain to the step's first action;
                       for an open app, days from its latest action to $as_of
  overdue              open app whose waiting time exceeds the waiting step's sla_days
Day counts are round(seconds / 86400.0, 1).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .domain import AS_OF


@dataclass(frozen=True)
class NamedQuery:
    name: str
    title: str
    description: str
    cypher: str
    params: dict[str, object] = field(default_factory=dict)  # name -> default


def _q(name: str, title: str, description: str, cypher: str, **params) -> NamedQuery:
    return NamedQuery(name=name, title=title, description=description, cypher=cypher.strip() + "\n", params=params)


# ---------------------------------------------------------------------------
# Fragments
# ---------------------------------------------------------------------------
def _days(a: str, b: str) -> str:
    return f"round(duration.inSeconds(datetime({a}), datetime({b})).seconds / 86400.0, 1)"


def _req(s: str = "s", a: str = "a") -> str:
    return f"({s}.required AND ({s}.min_amount IS NULL OR coalesce({a}.amount, 0) > {s}.min_amount))"


def _inr(x: str) -> str:
    """Indian-format rupees for a non-negative integer below one crore: 62000 -> ₹62,000; 186500 -> ₹1,86,500."""
    return (f"('₹' + CASE WHEN {x} >= 100000 THEN toString({x} / 100000) + ',' "
            f"+ right('0' + toString(({x} % 100000) / 1000), 2) + ',' + right('00' + toString({x} % 1000), 3) "
            f"WHEN {x} >= 1000 THEN toString({x} / 1000) + ',' + right('00' + toString({x} % 1000), 3) "
            f"ELSE toString({x}) END)")


def _who(e: str) -> str:
    return f"{e}.name + ' (' + {e}.id + ')'"


def _day(x: str) -> str:
    return f"substring({x}, 0, 10)"


def _minute(x: str) -> str:
    return f"replace(substring({x}, 0, 16), 'T', ' ')"


def _join(lst: str) -> str:
    return f"reduce(s = '', x IN {lst} | s + CASE WHEN s = '' THEN '' ELSE ', ' END + x)"


# The open-file state of application `a`: its latest action, the holder, the waiting step,
# days waited since the latest action, and whether that breaches the waiting step's SLA.
OPEN_STATE = f"""
CALL (a) {{
  MATCH (a)<-[:AFFECTED]-(last:Action)
  WHERE NOT EXISTS {{ (last)-[:NEXT_ACTION]->() }}
  OPTIONAL MATCH (last)-[:HANDED_TO]->(holder:Employee)
  RETURN last, holder
}}
OPTIONAL CALL (a) {{
  MATCH (a)-[:FOLLOWS]->(:Workflow)-[:HAS_STEP]->(s:WorkflowStep)
  WHERE {_req()} AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(:Action)-[:AT_STEP]->(s) }}
  RETURN s AS ws ORDER BY s.seq LIMIT 1
}}
WITH *, {_days('last.at', '$as_of')} AS wait_days
WITH *, (a.closed_at IS NULL AND ws IS NOT NULL AND wait_days > ws.sla_days) AS overdue
""".strip()

APP_FILTER = "($app_id IS NULL OR a.id = $app_id)"

# One branch per finding code. Each returns the same columns:
# app_id, code, severity, title, detail, evidence_ids, employee_ids, policy_id, at
FINDING_BRANCHES: list[str] = [
    # SKIPPED_REQUIRED_STEP: a required step has no action but a later-seq step does
    f"""
  MATCH (a:Application)-[:FOLLOWS]->(:Workflow)-[:HAS_STEP]->(s:WorkflowStep)
  WHERE {APP_FILTER} AND {_req()}
    AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(:Action)-[:AT_STEP]->(s) }}
  MATCH (a)<-[:AFFECTED]-(x:Action)-[:AT_STEP]->(t:WorkflowStep)
  WHERE t.seq > s.seq
    AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(x2:Action)-[:AT_STEP]->(t2:WorkflowStep)
                     WHERE t2.seq > s.seq AND x2.at < x.at }}
  MATCH (e)-[:PERFORMED]->(x)
  OPTIONAL MATCH (s)-[:REQUIRED_BY]->(p:Policy)
  RETURN a.id AS app_id, 'SKIPPED_REQUIRED_STEP' AS code, 'high' AS severity, 'Required step skipped' AS title,
         s.name + CASE WHEN s.min_amount IS NULL THEN '' ELSE ' (required above ' + {_inr('s.min_amount')}
           + CASE WHEN p IS NULL THEN '' ELSE ' by ' + p.id END + ')' END
           + ' has no recorded action, but ' + t.name + ' was recorded on ' + {_day('x.at')} + ' by ' + {_who('e')}
           + '.' AS detail,
         [s.id, x.id] AS evidence_ids, [e.id] AS employee_ids, p.id AS policy_id, x.at AS at""",
    # OUT_OF_ORDER: the first action at a step came before the first action at an earlier required step.
    # First-action times per step are computed once (firsts); s is the lowest-seq earlier required step
    # whose first action came after t's.
    f"""
  MATCH (a:Application)-[:FOLLOWS]->(w:Workflow)
  WHERE {APP_FILTER}
  MATCH (a)<-[:AFFECTED]-(x0:Action)-[:AT_STEP]->(st:WorkflowStep)
  WITH a, w, st, min(x0.at) AS first_at
  WITH a, w, collect({{step: st, at: first_at}}) AS firsts
  UNWIND firsts AS ft
  WITH a, w, ft.step AS t, ft.at AS t_at,
       [f IN firsts WHERE f.step.seq < ft.step.seq AND f.at > ft.at AND {_req('f.step')}] AS later
  WHERE size(later) > 0
  WITH a, w, t, t_at, reduce(m = head(later), f IN later | CASE WHEN f.step.seq < m.step.seq THEN f ELSE m END) AS sf
  WITH a, w, t, t_at, sf.step AS s, sf.at AS s_at
  MATCH (a)<-[:AFFECTED]-(x:Action)-[:AT_STEP]->(t)
  WHERE x.at = t_at
  MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(s)
  WHERE y.at = s_at
  MATCH (ex)-[:PERFORMED]->(x)
  MATCH (ey)-[:PERFORMED]->(y)
  OPTIONAL MATCH (w)-[:GOVERNED_BY]->(p:Policy {{kind: 'DOCUMENTS'}})
  RETURN a.id AS app_id, 'OUT_OF_ORDER' AS code, 'medium' AS severity, 'Step recorded out of order' AS title,
         t.name + ' was recorded on ' + {_minute('x.at')} + ' by ' + {_who('ex')} + ', before ' + s.name
           + ' (' + {_minute('y.at')} + ', ' + {_who('ey')} + ').' AS detail,
         [x.id, y.id] AS evidence_ids, [ex.id] AS employee_ids, p.id AS policy_id, x.at AS at""",
    # TWO_PERSON_RULE: an APPROVAL policy applies, amount above threshold, too few distinct approvers, money paid
    f"""
  MATCH (a:Application)-[:FOLLOWS]->(w:Workflow)-[:GOVERNED_BY]->(p:Policy {{kind: 'APPROVAL'}})
  WHERE {APP_FILTER} AND a.amount > p.threshold_amount
  MATCH (a)<-[:AFFECTED]-(dx:Action {{kind: 'DISBURSE'}})
  WHERE NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(d2:Action {{kind: 'DISBURSE'}}) WHERE d2.at < dx.at }}
  WITH a, w, p, dx,
       COLLECT {{ MATCH (a)<-[:AFFECTED]-(x:Action)-[:AT_STEP]->(s:WorkflowStep)
                 WHERE s.code IN ['FINANCE_APPROVAL', 'SECOND_APPROVAL']
                 MATCH (e:Employee)-[:PERFORMED]->(x)
                 RETURN DISTINCT e.id AS id ORDER BY id }} AS approver_ids,
       COLLECT {{ MATCH (a)<-[:AFFECTED]-(x:Action)-[:AT_STEP]->(s:WorkflowStep)
                 WHERE s.code IN ['FINANCE_APPROVAL', 'SECOND_APPROVAL']
                 RETURN x.id AS id ORDER BY id }} AS approval_ids
  WHERE size(approver_ids) < p.min_approvers
  WITH a, w, p, dx, approver_ids, approval_ids,
       COLLECT {{ MATCH (a)<-[:AFFECTED]-(x:Action)-[:AT_STEP]->(s:WorkflowStep)
                 WHERE s.code IN ['FINANCE_APPROVAL', 'SECOND_APPROVAL']
                 MATCH (e:Employee)-[:PERFORMED]->(x)
                 WITH DISTINCT e ORDER BY e.id
                 RETURN {_who('e')} AS n }} AS approver_names
  RETURN a.id AS app_id, 'TWO_PERSON_RULE' AS code, 'high' AS severity,
         'Fewer approvers than the rule requires' AS title,
         w.name + ' of ' + {_inr('a.amount')} + ' (above ' + {_inr('p.threshold_amount')} + ') was approved by '
           + toString(size(approver_ids)) + CASE size(approver_ids) WHEN 1 THEN ' person' ELSE ' people' END
           + CASE WHEN size(approver_ids) = 0 THEN '' ELSE ' (' + {_join('approver_names')} + ')' END
           + ' and disbursed on ' + {_day('dx.at')} + '; ' + p.id + ' requires ' + toString(p.min_approvers)
           + ' different approvers.' AS detail,
         approval_ids + [dx.id] AS evidence_ids, approver_ids AS employee_ids, p.id AS policy_id, dx.at AS at""",
    # APPROVER_DISBURSED: the same employee approved the payment and disbursed it
    f"""
  MATCH (a:Application)<-[:AFFECTED]-(dx:Action {{kind: 'DISBURSE'}})<-[:PERFORMED]-(e:Employee)
  WHERE {APP_FILTER}
  MATCH (e)-[:PERFORMED]->(x:Action)-[:AFFECTED]->(a)
  MATCH (x)-[:AT_STEP]->(s:WorkflowStep)
  WHERE s.code IN ['FINANCE_APPROVAL', 'SECOND_APPROVAL', 'FINAL_APPROVAL']
  MATCH (a)-[:FOLLOWS]->(w:Workflow)
  OPTIONAL MATCH (w)-[:GOVERNED_BY]->(p:Policy {{kind: 'SEGREGATION'}})
  RETURN a.id AS app_id, 'APPROVER_DISBURSED' AS code, 'high' AS severity, 'Approver also disbursed' AS title,
         {_who('e')} + ' recorded the ' + toLower(s.name) + ' on ' + {_day('x.at')}
           + ' and the disbursement of ' + {_inr('dx.amount')} + ' on ' + {_day('dx.at')} + '.' AS detail,
         [x.id, dx.id] AS evidence_ids, [e.id] AS employee_ids, p.id AS policy_id, dx.at AS at""",
    # CONFLICTING_DECISIONS: two decisions with different outcomes and no REOPEN between them
    f"""
  MATCH (a:Application)<-[:DECIDES]-(d1:Decision), (a)<-[:DECIDES]-(d2:Decision)
  WHERE {APP_FILTER} AND d1.at < d2.at AND d1.outcome <> d2.outcome
    AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(r:Action {{kind: 'REOPEN'}}) WHERE r.at > d1.at AND r.at < d2.at }}
  MATCH (e1:Employee)-[:MADE]->(d1)
  MATCH (e2:Employee)-[:MADE]->(d2)
  OPTIONAL MATCH (d2)-[:CITES]->(p:Policy)
  RETURN a.id AS app_id, 'CONFLICTING_DECISIONS' AS code, 'high' AS severity, 'Conflicting decisions' AS title,
         'Decision ' + d1.outcome + ' on ' + {_day('d1.at')} + ' (' + d1.id + ', ' + {_who('e1')} + ') was followed by '
           + d2.outcome + ' on ' + {_day('d2.at')} + ' (' + d2.id + ', ' + {_who('e2')}
           + '), with no reopening recorded in between.' AS detail,
         [d1.id, d2.id] AS evidence_ids, [e1.id, e2.id] AS employee_ids, p.id AS policy_id, d2.at AS at""",
    # STATUS_CONFLICT: the recorded status contradicts the latest decision
    f"""
  MATCH (a:Application)<-[:DECIDES]-(d:Decision)<-[:MADE]-(e:Employee)
  WHERE {APP_FILTER}
    AND NOT EXISTS {{ MATCH (a)<-[:DECIDES]-(d2:Decision) WHERE d2.at > d.at }}
    AND ((d.outcome = 'REJECTED' AND a.status IN ['APPROVED', 'COMPLETED'])
         OR (d.outcome = 'APPROVED' AND a.status = 'REJECTED'))
  RETURN a.id AS app_id, 'STATUS_CONFLICT' AS code, 'medium' AS severity,
         'Recorded status contradicts the latest decision' AS title,
         'The recorded status is ' + a.status + ', but the latest decision (' + d.id + ', ' + {_day('d.at')} + ', '
           + {_who('e')} + ') is ' + d.outcome + '.' AS detail,
         [a.id, d.id] AS evidence_ids, [e.id] AS employee_ids, null AS policy_id, d.at AS at""",
    # SHARED_DOCUMENT: a document of the app was uploaded by more than one student
    f"""
  MATCH (a:Application)-[:HAS_DOCUMENT]->(doc:Document)
  WHERE {APP_FILTER}
  WITH a, doc, COLLECT {{ MATCH (st:Student)-[:UPLOADED]->(doc) RETURN DISTINCT st.id AS id ORDER BY id }} AS students
  WHERE size(students) > 1
  MATCH (a)-[:FOLLOWS]->(w:Workflow)
  OPTIONAL MATCH (w)-[:GOVERNED_BY]->(p:Policy {{kind: 'DOCUMENTS'}})
  WITH a, doc, students, p,
       COLLECT {{ MATCH (o:Application)-[:HAS_DOCUMENT]->(doc) RETURN o.id AS id ORDER BY id }} AS apps,
       COLLECT {{ MATCH (a)<-[:AFFECTED]-(v:Action {{kind: 'VERIFY'}})-[:SUPPORTED_BY]->(doc)
                 MATCH (e:Employee)-[:PERFORMED]->(v)
                 RETURN DISTINCT e.id AS id ORDER BY id }} AS verifiers,
       COLLECT {{ MATCH (:Student)-[u:UPLOADED]->(doc) WHERE u.app_id = a.id RETURN u.at AS t ORDER BY t }} AS uploads
  RETURN a.id AS app_id, 'SHARED_DOCUMENT' AS code, 'high' AS severity, 'Document shared across students' AS title,
         split(doc.name, ' · ')[0] + ' ' + doc.id + ' (ref ' + doc.ref_no + ', holder ' + doc.holder_name
           + ') is attached to ' + toString(size(apps)) + ' applications from ' + toString(size(students))
           + ' students: ' + {_join('apps')} + '.' AS detail,
         [doc.id] + [x IN apps WHERE x <> a.id] AS evidence_ids, verifiers AS employee_ids, p.id AS policy_id,
         coalesce(head(uploads), a.submitted_at) AS at""",
    # HOLDER_ABSENT_UNCOVERED: the file sat with someone during their absence that had no cover
    f"""
  MATCH (a:Application)<-[:AFFECTED]-(h:Action)-[:HANDED_TO]->(e:Employee)-[:TOOK]->(ab:Absence)
  WHERE {APP_FILTER} AND NOT EXISTS {{ (ab)-[:COVERED_BY]->() }}
  OPTIONAL MATCH (h)-[:NEXT_ACTION]->(nx:Action)
  WITH a, h, e, ab, nx, coalesce(nx.at, $as_of) AS until
  WHERE ab.starts_at < until AND ab.ends_at > h.at
  MATCH (a)-[:FOLLOWS]->(w:Workflow)
  OPTIONAL MATCH (w)-[:GOVERNED_BY]->(p:Policy {{kind: 'CONDUCT'}})
  RETURN a.id AS app_id, 'HOLDER_ABSENT_UNCOVERED' AS code, 'high' AS severity,
         'File held during an uncovered absence' AS title,
         'The file was with ' + {_who('e')} + ' from ' + {_day('h.at')}
           + CASE WHEN nx IS NULL THEN ' and still is' ELSE ' to ' + {_day('nx.at')} END + '; ' + e.name + ' was on '
           + toLower(split(ab.name, ' · ')[0]) + ' from ' + {_day('ab.starts_at')} + ' to ' + {_day('ab.ends_at')}
           + ' (' + ab.id + ') with no cover recorded.' AS detail,
         [h.id, ab.id] AS evidence_ids, [e.id] AS employee_ids, p.id AS policy_id, h.at AS at""",
    # OVERDUE_AT_STEP: open app waiting longer than its waiting step's SLA
    f"""
  MATCH (a:Application)
  WHERE {APP_FILTER} AND a.closed_at IS NULL
  {OPEN_STATE}
  WITH a, last, holder, ws, wait_days WHERE overdue
  MATCH (a)-[:FOLLOWS]->(w:Workflow)
  OPTIONAL MATCH (w)-[:GOVERNED_BY]->(p:Policy {{kind: 'SLA'}})
  RETURN a.id AS app_id, 'OVERDUE_AT_STEP' AS code, 'medium' AS severity, 'Overdue at a workflow step' AS title,
         'Waiting at ' + ws.name + ' for ' + toString(wait_days) + ' days (SLA ' + toString(ws.sla_days) + ')'
           + CASE WHEN holder IS NULL THEN ', no holder recorded.' ELSE ' with ' + {_who('holder')} + '.' END AS detail,
         [ws.id, last.id] AS evidence_ids, CASE WHEN holder IS NULL THEN [] ELSE [holder.id] END AS employee_ids,
         p.id AS policy_id, last.at AS at""",
    # OPEN_CASE: an open complaint or investigation concerns the app
    f"""
  MATCH (c:Case {{status: 'OPEN'}})-[:CONCERNS]->(a:Application)
  WHERE {APP_FILTER}
  RETURN a.id AS app_id, 'OPEN_CASE' AS code, 'info' AS severity, 'Open case on this application' AS title,
         CASE c.kind WHEN 'COMPLAINT' THEN 'Complaint ' ELSE 'Investigation ' END + c.id + ' "' + c.name
           + '" has been open since ' + {_day('c.opened_at')} + '.' AS detail,
         [c.id] AS evidence_ids,
         COLLECT {{ MATCH (c)-[:INVOLVES]->(e:Employee) RETURN e.id AS id ORDER BY id }} AS employee_ids,
         null AS policy_id, c.opened_at AS at""",
    # RETURNED: sent back to the student with a recorded reason (a legitimate deviation)
    f"""
  MATCH (a:Application)<-[:AFFECTED]-(r:Action {{kind: 'RETURN'}})<-[:PERFORMED]-(e:Employee)
  WHERE {APP_FILTER} AND r.reason IS NOT NULL
  OPTIONAL MATCH (r)-[:NEXT_ACTION]->(rs:Action {{kind: 'RESUBMIT'}})
  RETURN a.id AS app_id, 'RETURNED' AS code, 'info' AS severity, 'Returned to the student with a reason' AS title,
         'Returned to the student on ' + {_day('r.at')} + ' by ' + {_who('e')} + ': ' + r.reason
           + CASE WHEN rs IS NULL THEN ' No resubmission recorded yet.'
                  ELSE ' Resubmitted on ' + {_day('rs.at')} + '.' END AS detail,
         CASE WHEN rs IS NULL THEN [r.id] ELSE [r.id, rs.id] END AS evidence_ids, [e.id] AS employee_ids,
         null AS policy_id, r.at AS at""",
]

FINDINGS_CALL = "CALL {" + "\n  UNION ALL".join(FINDING_BRANCHES) + "\n}"
# the same branches over every application, for queries that take no $app_id
FINDINGS_CALL_ALL = FINDINGS_CALL.replace(APP_FILTER, "true")
SEVERITY_RANK = "CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END"

# ---------------------------------------------------------------------------
# 1. Dashboard
# ---------------------------------------------------------------------------
DASHBOARD_KPIS = _q(
    "dashboard_kpis", "Organisation at a glance",
    "Applications (open, overdue, completed, rejected), cases, actions, documents, people and the median days "
    "from submission to closure. Overdue = open longer than the workflow's end-to-end SLA at $as_of.",
    f"""
MATCH (a:Application)-[:FOLLOWS]->(w:Workflow)
WITH count(a) AS applications,
     sum(CASE WHEN a.closed_at IS NULL THEN 1 ELSE 0 END) AS open_applications,
     sum(CASE WHEN a.closed_at IS NULL AND {_days('a.submitted_at', '$as_of')} > w.sla_days THEN 1 ELSE 0 END)
       AS overdue_applications,
     sum(CASE WHEN a.closed_at IS NOT NULL AND a.status IN ['COMPLETED', 'APPROVED'] THEN 1 ELSE 0 END)
       AS completed_applications,
     sum(CASE WHEN a.status = 'REJECTED' THEN 1 ELSE 0 END) AS rejected_applications
CALL () {{
  MATCH (c:Application) WHERE c.closed_at IS NOT NULL
  RETURN round(percentileCont(duration.inSeconds(datetime(c.submitted_at), datetime(c.closed_at)).seconds / 86400.0,
                              0.5), 1) AS median_days_to_close
}}
RETURN applications, open_applications, overdue_applications, completed_applications, rejected_applications,
       COUNT {{ MATCH (c:Case) WHERE c.status = 'OPEN' }} AS open_cases,
       COUNT {{ MATCH (c:Case) }} AS cases,
       COUNT {{ MATCH (x:Action) }} AS actions,
       COUNT {{ MATCH (d:Document) }} AS documents,
       COUNT {{ MATCH (e:Employee) }} AS employees,
       COUNT {{ MATCH (d:Department) }} AS departments,
       median_days_to_close
""",
    as_of=AS_OF,
)

DEPARTMENT_LOAD = _q(
    "department_load", "Load per department",
    "Per department: staff, open files held by its people and how many are overdue at their waiting step, plus "
    "workflow steps it completed (owned steps), their average wait and how many breached the step SLA.",
    f"""
MATCH (d:Department)
CALL (d) {{
  MATCH (a:Application) WHERE a.closed_at IS NULL
  {OPEN_STATE}
  WITH a, holder, overdue WHERE EXISTS {{ (holder)-[:WORKS_IN]->(d) }}
  RETURN count(a) AS open_items, sum(CASE WHEN overdue THEN 1 ELSE 0 END) AS overdue_items
}}
CALL (d) {{
  MATCH (d)<-[:OWNED_BY]-(s:WorkflowStep)<-[:AT_STEP]-(x:Action)-[:AFFECTED]->(a:Application)
  WHERE NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(s) WHERE y.at < x.at }}
  MATCH (p:Action)-[:NEXT_ACTION]->(x)
  WITH s.sla_days AS sla, {_days('p.at', 'x.at')} AS days
  RETURN count(days) AS completed_steps, round(avg(days), 1) AS avg_step_days,
         sum(CASE WHEN days > sla THEN 1 ELSE 0 END) AS late_steps
}}
RETURN d.id AS dept_id, d.name AS department, COUNT {{ (d)<-[:WORKS_IN]-(:Employee) }} AS employees,
       open_items, overdue_items, completed_steps, avg_step_days, late_steps
ORDER BY overdue_items DESC, dept_id
""",
    as_of=AS_OF,
)

BOTTLENECK_EMPLOYEES = _q(
    "bottleneck_employees", "Who holds the open files",
    "Employees holding at least one open application (the HANDED_TO target of its latest action): how many, how "
    "many are overdue at their waiting step, the longest wait, the app ids, and whether an absence with no cover "
    "overlapped the time they have held them.",
    f"""
MATCH (a:Application) WHERE a.closed_at IS NULL
{OPEN_STATE}
WITH a, last, holder, wait_days, overdue WHERE holder IS NOT NULL
MATCH (holder)-[:WORKS_IN]->(d:Department)
WITH a, holder, d, wait_days, overdue,
     EXISTS {{ MATCH (holder)-[:TOOK]->(ab:Absence)
              WHERE NOT EXISTS {{ (ab)-[:COVERED_BY]->() }} AND ab.starts_at < $as_of AND ab.ends_at > last.at }}
       AS absent
ORDER BY a.id
WITH holder, d, count(a) AS holding, sum(CASE WHEN overdue THEN 1 ELSE 0 END) AS overdue,
     max(wait_days) AS oldest_days, collect(a.id) AS app_ids, sum(CASE WHEN absent THEN 1 ELSE 0 END) > 0 AS absent_uncovered
RETURN holder.id AS emp_id, holder.name AS name, holder.role AS role, d.id AS dept_id, d.name AS department,
       holding, overdue, oldest_days, app_ids, absent_uncovered
ORDER BY overdue DESC, holding DESC, emp_id
""",
    as_of=AS_OF,
)

BOTTLENECK_STEPS = _q(
    "bottleneck_steps", "Where files wait",
    "Per workflow step (except submission): completed passes with average and longest wait and SLA breaches, "
    "plus open files waiting there now and how many of those are overdue.",
    f"""
MATCH (w:Workflow)-[:HAS_STEP]->(s:WorkflowStep)-[:OWNED_BY]->(d:Department)
CALL (s) {{
  MATCH (s)<-[:AT_STEP]-(x:Action)-[:AFFECTED]->(a:Application)
  WHERE NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(s) WHERE y.at < x.at }}
  MATCH (p:Action)-[:NEXT_ACTION]->(x)
  WITH s.sla_days AS sla, {_days('p.at', 'x.at')} AS days
  RETURN count(days) AS completed, round(avg(days), 1) AS avg_days, max(days) AS max_days,
         sum(CASE WHEN days > sla THEN 1 ELSE 0 END) AS late
}}
CALL (s) {{
  MATCH (a:Application)-[:FOLLOWS]->(:Workflow)-[:HAS_STEP]->(s) WHERE a.closed_at IS NULL
  {OPEN_STATE}
  WITH a, ws, overdue WHERE ws.id = s.id
  RETURN count(a) AS waiting_now, sum(CASE WHEN overdue THEN 1 ELSE 0 END) AS waiting_overdue
}}
RETURN w.id AS workflow_id, w.name AS workflow, s.id AS step_id, s.code AS step_code, s.name AS step_name,
       d.id AS dept_id, d.name AS department, s.sla_days AS sla_days, completed, avg_days, max_days, late,
       waiting_now, waiting_overdue
ORDER BY late + waiting_overdue DESC, step_id
""",
    as_of=AS_OF,
)

# ---------------------------------------------------------------------------
# 5-6. Findings and patterns
# ---------------------------------------------------------------------------
FINDINGS = _q(
    "findings", "Rule-based findings from the graph",
    "Deviations found by rules over the graph, for one application ($app_id) or all (null): skipped required "
    "steps, out-of-order steps, two-person rule, approver who also disbursed, conflicting decisions, status that "
    "contradicts the latest decision, a document shared across students, files held during an uncovered "
    "absence, overdue waits, open cases, and returns with a reason. Each is a lead for review, not proof.",
    f"""
{FINDINGS_CALL}
WITH app_id, code, severity, title, detail, evidence_ids, employee_ids, policy_id, at
ORDER BY {SEVERITY_RANK}, app_id, code, at, detail
RETURN app_id, code, severity, title, detail, evidence_ids, employee_ids, policy_id, at
""",
    app_id=None, as_of=AS_OF,
)

FINDING_PATTERNS = _q(
    "finding_patterns", "Patterns across findings",
    "One row per finding code present: how many findings, which applications, the policy involved, and the "
    "employee who appears in the most findings of that code (ties go to the lower id).",
    f"""
{FINDINGS_CALL_ALL}
WITH app_id, code, severity, title, employee_ids, policy_id
ORDER BY app_id
WITH code, severity, title, count(*) AS findings, collect(DISTINCT app_id) AS app_ids,
     collect(employee_ids) AS employee_lists, min(policy_id) AS policy_id
OPTIONAL CALL (employee_lists) {{
  UNWIND employee_lists AS ids
  UNWIND ids AS eid
  WITH eid, count(*) AS n
  ORDER BY n DESC, eid
  LIMIT 1
  MATCH (e:Employee {{id: eid}})
  RETURN e.id AS top_employee_id, e.name AS top_employee_name, n AS top_employee_findings
}}
RETURN code, severity, title, findings, app_ids, top_employee_id, top_employee_name, top_employee_findings,
       policy_id
ORDER BY {SEVERITY_RANK}, code
""",
    as_of=AS_OF,
)

# ---------------------------------------------------------------------------
# 7-10. One application
# ---------------------------------------------------------------------------
APPLICATION_SUMMARY = _q(
    "application_summary", "Application summary",
    "Header facts for one application: status, amount, days open against the workflow SLA, the student, the "
    "waiting step and who holds the file (open applications only), documents, decisions and cases.",
    f"""
MATCH (st:Student)-[:SUBMITTED]->(a:Application {{id: $app_id}})-[:FOLLOWS]->(w:Workflow)
{OPEN_STATE}
OPTIONAL MATCH (holder)-[:WORKS_IN]->(hd:Department)
WITH a, st, w, ws, holder, hd, {_days('a.submitted_at', 'coalesce(a.closed_at, $as_of)')} AS days_open
RETURN a.id AS app_id, a.name AS name, a.type AS type, a.status AS status, a.amount AS amount,
       a.submitted_at AS submitted_at, a.closed_at AS closed_at, days_open, w.sla_days AS sla_days,
       (a.closed_at IS NULL AND days_open > w.sla_days) AS overdue,
       st.id AS student_id, st.name AS student_name, w.id AS workflow_id, w.name AS workflow,
       CASE WHEN a.closed_at IS NULL THEN ws.code END AS waiting_step_code,
       CASE WHEN a.closed_at IS NULL THEN ws.name END AS waiting_step_name,
       CASE WHEN a.closed_at IS NULL THEN holder.id END AS holder_id,
       CASE WHEN a.closed_at IS NULL THEN holder.name END AS holder_name,
       CASE WHEN a.closed_at IS NULL THEN hd.name END AS holder_department,
       COLLECT {{ MATCH (a)-[:HAS_DOCUMENT]->(doc:Document) RETURN doc.id AS id ORDER BY id }} AS documents,
       COLLECT {{ MATCH (a)<-[:DECIDES]-(dec:Decision)<-[:MADE]-(e:Employee)
                 RETURN {{id: dec.id, outcome: dec.outcome, at: dec.at, by_id: e.id, by_name: e.name}} AS m
                 ORDER BY dec.at, dec.id }} AS decisions,
       COLLECT {{ MATCH (c:Case)-[:CONCERNS]->(a) RETURN c.id AS id ORDER BY id }} AS case_ids
""",
    app_id="SCH-1024", as_of=AS_OF,
)

# x is out of order: the first action at its step, and some earlier required step that was done
# has its first action after x.
_OUT_OF_ORDER_X = f"""(s IS NOT NULL
        AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(x2:Action)-[:AT_STEP]->(s) WHERE x2.at < x.at }}
        AND EXISTS {{ MATCH (a)-[:FOLLOWS]->(:Workflow)-[:HAS_STEP]->(s0:WorkflowStep)
                     WHERE s0.seq < s.seq AND {_req('s0')}
                       AND EXISTS {{ MATCH (a)<-[:AFFECTED]-(:Action)-[:AT_STEP]->(s0) }}
                       AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(s0) WHERE y.at <= x.at }} }})"""

APPLICATION_TIMELINE = _q(
    "application_timeline", "Accountability timeline",
    "Every recorded action on one application in time order: who (role, department), what, at which workflow "
    "step, status change, reason, note, who held the file next, documents, decision, days since the previous "
    "action, and whether it was out of order or off the workflow.",
    f"""
MATCH (a:Application {{id: $app_id}})<-[:AFFECTED]-(x:Action)<-[:PERFORMED]-(actor)
OPTIONAL MATCH (actor)-[:WORKS_IN]->(d:Department)
OPTIONAL MATCH (x)-[:AT_STEP]->(s:WorkflowStep)
OPTIONAL MATCH (x)-[:HANDED_TO]->(h:Employee)
OPTIONAL MATCH (x)-[:PRODUCED]->(dec:Decision)
OPTIONAL MATCH (prev:Action)-[:NEXT_ACTION]->(x)
RETURN x.id AS action_id, x.at AS at, x.kind AS kind, actor.id AS actor_id, actor.name AS actor_name,
       CASE WHEN 'Student' IN labels(actor) THEN 'STUDENT' ELSE actor.role END AS actor_role,
       d.id AS dept_id, d.name AS department, s.code AS step_code, s.seq AS step_seq, s.name AS step_name,
       x.from_status AS from_status, x.to_status AS to_status, x.reason AS reason, x.note AS note,
       h.id AS handed_to_id, h.name AS handed_to_name,
       COLLECT {{ MATCH (x)-[:SUPPORTED_BY]->(doc:Document) RETURN doc.id AS id ORDER BY id }} AS document_ids,
       dec.id AS decision_id, dec.outcome AS decision_outcome,
       CASE WHEN prev IS NULL THEN null ELSE {_days('prev.at', 'x.at')} END AS gap_days,
       {_OUT_OF_ORDER_X} AS out_of_order,
       s IS NULL AS off_workflow
ORDER BY at, action_id
""",
    app_id="SCH-1024",
)

WORKFLOW_COMPARISON = _q(
    "workflow_comparison", "Expected workflow vs what was recorded",
    "One row per step of the application's workflow, in order, with its state: DONE, DONE_LATE, OUT_OF_ORDER, "
    "SKIPPED, WAITING, OVERDUE, NOT_REACHED or NOT_REQUIRED, the actions recorded there, who did them, the days "
    "the step took (or has been waiting) and a short note.",
    f"""
MATCH (a:Application {{id: $app_id}})-[:FOLLOWS]->(w:Workflow)
{OPEN_STATE}
MATCH (w)-[:HAS_STEP]->(s:WorkflowStep)
OPTIONAL MATCH (s)-[:OWNED_BY]->(d:Department)
OPTIONAL MATCH (s)-[:REQUIRED_BY]->(rp:Policy)
WITH a, last, holder, ws, wait_days, overdue, s, d, rp, {_req()} AS req,
     COLLECT {{ MATCH (a)<-[:AFFECTED]-(x:Action)-[:AT_STEP]->(s) RETURN x ORDER BY x.at, x.id }} AS acts
WITH a, last, holder, ws, wait_days, overdue, s, d, rp, req, acts, head(acts) AS x1
OPTIONAL MATCH (p:Action)-[:NEXT_ACTION]->(x1)
WITH a, last, holder, ws, wait_days, overdue, s, d, rp, req, acts, x1,
     CASE WHEN p IS NULL THEN null ELSE {_days('p.at', 'x1.at')} END AS done_days,
     head(COLLECT {{ MATCH (a)-[:FOLLOWS]->(:Workflow)-[:HAS_STEP]->(s0:WorkflowStep)
                    WHERE x1 IS NOT NULL AND s0.seq < s.seq AND {_req('s0')}
                      AND EXISTS {{ MATCH (a)<-[:AFFECTED]-(:Action)-[:AT_STEP]->(s0) }}
                      AND NOT EXISTS {{ MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(s0) WHERE y.at <= x1.at }}
                    RETURN s0 ORDER BY s0.seq }}) AS before_step,
     head(COLLECT {{ MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(t:WorkflowStep)
                    WHERE t.seq > s.seq
                    RETURN {{at: y.at, step: t.name}} AS m ORDER BY y.at }}) AS later
WITH a, last, holder, ws, wait_days, overdue, s, d, rp, req, acts, x1, done_days, before_step, later,
     CASE
       WHEN x1 IS NULL AND NOT req THEN 'NOT_REQUIRED'
       WHEN x1 IS NOT NULL AND before_step IS NOT NULL THEN 'OUT_OF_ORDER'
       WHEN x1 IS NOT NULL AND done_days > s.sla_days THEN 'DONE_LATE'
       WHEN x1 IS NOT NULL THEN 'DONE'
       WHEN later IS NOT NULL THEN 'SKIPPED'
       WHEN a.closed_at IS NULL AND ws IS NOT NULL AND ws.id = s.id
         THEN CASE WHEN overdue THEN 'OVERDUE' ELSE 'WAITING' END
       ELSE 'NOT_REACHED'
     END AS state
WITH a, last, holder, s, d, rp, req, acts, x1, before_step, later, state,
     CASE WHEN state IN ['WAITING', 'OVERDUE'] THEN wait_days ELSE done_days END AS days,
     head(COLLECT {{ MATCH (a)<-[:AFFECTED]-(y:Action)-[:AT_STEP]->(before_step) RETURN y.at AS t ORDER BY t }})
       AS before_at,
     [x IN acts | [(e)-[:PERFORMED]->(x) | e][0]] AS actors
RETURN s.seq AS seq, s.id AS step_id, s.code AS step_code, s.name AS step_name, s.role AS role,
       d.id AS dept_id, d.name AS department, s.sla_days AS sla_days, req AS required, state,
       [x IN acts | x.id] AS action_ids, x1.at AS first_at,
       reduce(r = [], e IN actors | CASE WHEN e.id IN r THEN r ELSE r + e.id END) AS actor_ids,
       reduce(r = [], e IN actors | CASE WHEN e.name IN r THEN r ELSE r + e.name END) AS actor_names,
       days,
       CASE state
         WHEN 'NOT_REQUIRED' THEN CASE WHEN s.min_amount IS NULL THEN 'Not required for this application'
              ELSE 'Only above ' + {_inr('s.min_amount')} + CASE WHEN rp IS NULL THEN '' ELSE ' (' + rp.id + ')' END END
         WHEN 'OUT_OF_ORDER' THEN 'Recorded before ' + before_step.name + ' (' + {_minute('before_at')} + ')'
         WHEN 'DONE_LATE' THEN 'Took ' + toString(days) + ' days (SLA ' + toString(s.sla_days) + ')'
         WHEN 'SKIPPED' THEN 'No action recorded, but ' + later.step + ' was recorded on ' + {_day('later.at')}
         WHEN 'WAITING' THEN CASE WHEN holder IS NULL THEN 'No holder recorded' ELSE 'With ' + {_who('holder')} END
              + ' since ' + {_day('last.at')}
         WHEN 'OVERDUE' THEN CASE WHEN holder IS NULL THEN 'No holder recorded' ELSE 'With ' + {_who('holder')} END
              + ' since ' + {_day('last.at')} + ', SLA ' + toString(s.sla_days) + ' days'
         WHEN 'NOT_REACHED' THEN CASE WHEN a.closed_at IS NULL THEN null
              ELSE 'Closed as ' + a.status + ' on ' + {_day('a.closed_at')} END
       END AS note
ORDER BY seq
""",
    app_id="SCH-1024", as_of=AS_OF,
)

APPLICATION_GRAPH = _q(
    "application_graph", "The application's neighbourhood",
    "Edges around one application for a focused drawing: student, workflow, actions with their actors, steps, "
    "handoffs, documents (and every student who uploaded them), decisions with makers and cited policies, cases, "
    "absences of holders that overlap the time they held the file, departments of the employees who acted on or "
    "held it, and the NEXT_ACTION chain. Distinct edges, ordered by type, from, to.",
    """
MATCH (a:Application {id: $app_id})
CALL (a) {
  MATCH (f:Student)-[r:SUBMITTED]->(a) RETURN f, type(r) AS t, a AS g
  UNION ALL
  MATCH (a)-[r:FOLLOWS]->(g:Workflow) RETURN a AS f, type(r) AS t, g
  UNION ALL
  MATCH (f:Action)-[r:AFFECTED]->(a) RETURN f, type(r) AS t, a AS g
  UNION ALL
  MATCH (f)-[r:PERFORMED]->(g:Action)-[:AFFECTED]->(a) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (f:Action)-[:AFFECTED]->(a)
  MATCH (f)-[r:AT_STEP|HANDED_TO|SUPPORTED_BY|PRODUCED]->(g) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (a)-[r:HAS_DOCUMENT]->(g:Document) RETURN a AS f, type(r) AS t, g
  UNION ALL
  MATCH (a)-[:HAS_DOCUMENT]->(g:Document)<-[r:UPLOADED]-(f:Student) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (a)<-[:DECIDES]-(g:Decision)<-[r:MADE]-(f:Employee) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (f:Decision)-[r:DECIDES]->(a) RETURN f, type(r) AS t, a AS g
  UNION ALL
  MATCH (a)<-[:DECIDES]-(f:Decision)-[r:CITES]->(g:Policy) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (f:Case)-[r:CONCERNS]->(a) RETURN f, type(r) AS t, a AS g
  UNION ALL
  MATCH (a)<-[:AFFECTED]-(h:Action)-[:HANDED_TO]->(f:Employee)-[r:TOOK]->(g:Absence)
  OPTIONAL MATCH (h)-[:NEXT_ACTION]->(nx:Action)
  WITH f, r, g, h, nx WHERE g.ends_at > h.at AND (nx IS NULL OR g.starts_at < nx.at)
  RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (a)<-[:AFFECTED]-(:Action)<-[:PERFORMED]-(f:Employee)-[r:WORKS_IN]->(g:Department) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (a)<-[:AFFECTED]-(:Action)-[:HANDED_TO]->(f:Employee)-[r:WORKS_IN]->(g:Department) RETURN f, type(r) AS t, g
  UNION ALL
  MATCH (a)<-[:AFFECTED]-(f:Action)-[r:NEXT_ACTION]->(g:Action) RETURN f, type(r) AS t, g
}
RETURN DISTINCT f.id AS from_id, labels(f)[0] AS from_label, f.name AS from_name, t AS rel_type,
       g.id AS to_id, labels(g)[0] AS to_label, g.name AS to_name
ORDER BY rel_type, from_id, to_id
""",
    app_id="SCH-1024",
)

# ---------------------------------------------------------------------------
# 11-13. Documents and absences
# ---------------------------------------------------------------------------
SHARED_DOCUMENTS = _q(
    "shared_documents", "Documents uploaded by more than one student",
    "Content-addressed documents (one node per file) that more than one student uploaded, with the applications "
    "they are attached to and who verified them.",
    """
MATCH (doc:Document)
WITH doc, COLLECT { MATCH (st:Student)-[:UPLOADED]->(doc) RETURN DISTINCT st.id AS id ORDER BY id } AS student_ids
WHERE size(student_ids) > 1
WITH doc, student_ids,
     COLLECT { MATCH (v:Action {kind: 'VERIFY'})-[:SUPPORTED_BY]->(doc) MATCH (e:Employee)-[:PERFORMED]->(v)
               RETURN DISTINCT e.id AS id ORDER BY id } AS verified_by_ids
RETURN doc.id AS doc_id, doc.name AS name, doc.kind AS kind, doc.ref_no AS ref_no, doc.holder_name AS holder_name,
       size(student_ids) AS students, student_ids,
       COLLECT { MATCH (st:Student)-[:UPLOADED]->(doc) WITH DISTINCT st ORDER BY st.id RETURN st.name AS n }
         AS student_names,
       COLLECT { MATCH (a:Application)-[:HAS_DOCUMENT]->(doc) RETURN a.id AS id ORDER BY id } AS app_ids,
       verified_by_ids,
       COLLECT { MATCH (v:Action {kind: 'VERIFY'})-[:SUPPORTED_BY]->(doc) MATCH (e:Employee)-[:PERFORMED]->(v)
                 WITH DISTINCT e ORDER BY e.id RETURN e.name AS n } AS verified_by_names
ORDER BY doc_id
""",
)

DOCUMENT_IMPACT = _q(
    "document_impact", "What one document affected",
    "Every application a document is attached to: the student, when it was uploaded for that application, the "
    "recorded status and amount, who verified the document there, decisions and their makers, money disbursed "
    "and cases.",
    """
MATCH (doc:Document {id: $doc_id})<-[:HAS_DOCUMENT]-(a:Application)<-[:SUBMITTED]-(st:Student)
WITH doc, a, st,
     COLLECT { MATCH (a)<-[:AFFECTED]-(v:Action {kind: 'VERIFY'})-[:SUPPORTED_BY]->(doc)
               MATCH (e:Employee)-[:PERFORMED]->(v)
               RETURN DISTINCT e.id AS id ORDER BY id } AS verified_by_ids,
     COLLECT { MATCH (a)<-[:AFFECTED]-(x:Action {kind: 'DISBURSE'}) RETURN x ORDER BY x.at } AS paid
RETURN a.id AS app_id, st.id AS student_id, st.name AS student_name,
       head(COLLECT { MATCH (:Student)-[u:UPLOADED]->(doc) WHERE u.app_id = a.id RETURN u.at AS t ORDER BY t })
         AS uploaded_at,
       a.status AS status, a.amount AS amount, verified_by_ids,
       COLLECT { MATCH (a)<-[:AFFECTED]-(v:Action {kind: 'VERIFY'})-[:SUPPORTED_BY]->(doc)
                 MATCH (e:Employee)-[:PERFORMED]->(v)
                 WITH DISTINCT e ORDER BY e.id RETURN e.name AS n } AS verified_by_names,
       COLLECT { MATCH (a)<-[:DECIDES]-(dec:Decision) RETURN dec.outcome AS o ORDER BY dec.at, dec.id }
         AS decision_outcomes,
       COLLECT { MATCH (a)<-[:DECIDES]-(dec:Decision)<-[:MADE]-(e:Employee) RETURN e.name AS n ORDER BY dec.at, dec.id }
         AS decided_by_names,
       CASE WHEN size(paid) = 0 THEN null ELSE reduce(t = 0, x IN paid | t + x.amount) END AS disbursed_amount,
       head([x IN paid | x.at]) AS disbursed_at,
       COLLECT { MATCH (c:Case)-[:CONCERNS]->(a) RETURN c.id AS id ORDER BY id } AS case_ids
ORDER BY app_id
""",
    doc_id="DOC-4481",
)

UNCOVERED_ABSENCES = _q(
    "uncovered_absences", "Absences with no cover recorded",
    "Every absence with no COVERED_BY, with the applications the absent employee held during it (handed to them "
    "before or during the absence and not acted on until after it started).",
    """
MATCH (e:Employee)-[:TOOK]->(ab:Absence)
WHERE NOT EXISTS { (ab)-[:COVERED_BY]->() }
MATCH (e)-[:WORKS_IN]->(d:Department)
WITH e, d, ab,
     COLLECT { MATCH (h:Action)-[:HANDED_TO]->(e)
               MATCH (h)-[:AFFECTED]->(a:Application)
               OPTIONAL MATCH (h)-[:NEXT_ACTION]->(nx:Action)
               WITH a, h, coalesce(nx.at, $as_of) AS until
               WHERE ab.starts_at < until AND ab.ends_at > h.at
               RETURN DISTINCT a.id AS id ORDER BY id } AS held_app_ids
RETURN ab.id AS absence_id, e.id AS emp_id, e.name AS name, d.name AS department, ab.kind AS kind,
       ab.starts_at AS starts_at, ab.ends_at AS ends_at,
       round(duration.inSeconds(datetime(ab.starts_at), datetime(ab.ends_at)).seconds / 86400.0, 1) AS days,
       size(held_app_ids) AS held, held_app_ids
ORDER BY held DESC, absence_id
""",
    as_of=AS_OF,
)

# ---------------------------------------------------------------------------
# 14-16. People and cases
# ---------------------------------------------------------------------------
EMPLOYEE_PROFILE = _q(
    "employee_profile", "Employee profile",
    "One employee: role, department, manager, how many actions and decisions they recorded, open applications "
    "they hold and which are overdue, their absences with cover, and cases that involve them or that they raised.",
    f"""
MATCH (e:Employee {{id: $emp_id}})-[:WORKS_IN]->(dep:Department)
OPTIONAL MATCH (e)-[:REPORTS_TO]->(m:Employee)
CALL (e) {{
  MATCH (a:Application) WHERE a.closed_at IS NULL
  {OPEN_STATE}
  WITH a, holder, overdue WHERE holder.id = e.id
  WITH a, overdue ORDER BY a.id
  RETURN collect(a.id) AS holding_app_ids, [x IN collect({{id: a.id, overdue: overdue}}) WHERE x.overdue | x.id]
           AS overdue_app_ids
}}
RETURN e.id AS emp_id, e.name AS name, e.role AS role, e.title AS title, dep.id AS dept_id, dep.name AS department,
       m.id AS manager_id, m.name AS manager_name,
       COUNT {{ (e)-[:PERFORMED]->(:Action) }} AS actions,
       COUNT {{ (e)-[:MADE]->(:Decision) }} AS decisions,
       holding_app_ids, overdue_app_ids,
       COLLECT {{ MATCH (e)-[:TOOK]->(ab:Absence)
                 OPTIONAL MATCH (ab)-[:COVERED_BY]->(c:Employee)
                 RETURN {{id: ab.id, kind: ab.kind, starts_at: ab.starts_at, ends_at: ab.ends_at, covered_by: c.id}}
                   AS item ORDER BY ab.starts_at }} AS absences,
       COLLECT {{ MATCH (c:Case) WHERE EXISTS {{ (c)-[:INVOLVES]->(e) }} OR EXISTS {{ (e)-[:RAISED]->(c) }}
                 RETURN c.id AS id ORDER BY id }} AS case_ids
""",
    emp_id="EMP-017", as_of=AS_OF,
)

EMPLOYEE_ACTIONS = _q(
    "employee_actions", "Everything one employee recorded",
    "Every action the employee performed, in time order, with the application or case it affected, the workflow "
    "step and the outcome of any decision it produced.",
    """
MATCH (e:Employee {id: $emp_id})-[:PERFORMED]->(x:Action)
OPTIONAL MATCH (x)-[:AT_STEP]->(s:WorkflowStep)
OPTIONAL MATCH (x)-[:PRODUCED]->(d:Decision)
RETURN x.id AS action_id, x.at AS at, x.kind AS kind, x.subject_id AS subject_id, s.code AS step_code,
       d.outcome AS decision_outcome
ORDER BY at, action_id
""",
    emp_id="EMP-017",
)

CASE_FILE = _q(
    "case_file", "Case file",
    "One complaint or investigation: who raised it, what it concerns, who it involves, and its recorded actions.",
    """
MATCH (c:Case {id: $case_id})
OPTIONAL MATCH (r)-[:RAISED]->(c)
RETURN c.id AS case_id, c.name AS name, c.kind AS kind, c.status AS status, c.opened_at AS opened_at,
       c.closed_at AS closed_at, c.summary AS summary, r.id AS raised_by_id, r.name AS raised_by_name,
       COLLECT { MATCH (c)-[:CONCERNS]->(x) RETURN x.id AS id ORDER BY id } AS concerns_ids,
       COLLECT { MATCH (c)-[:INVOLVES]->(e:Employee) RETURN e.id AS id ORDER BY id } AS involves_ids,
       COLLECT { MATCH (c)-[:INVOLVES]->(e:Employee) RETURN e.name AS n ORDER BY e.id } AS involves_names,
       COLLECT { MATCH (x:Action)-[:AFFECTED]->(c) MATCH (p)-[:PERFORMED]->(x)
                 RETURN {id: x.id, at: x.at, kind: x.kind, by_id: p.id, by_name: p.name, note: x.note} AS m
                 ORDER BY x.at, x.id } AS actions
""",
    case_id="CASE-0007",
)

# ---------------------------------------------------------------------------
# 17-21. Explorer plumbing
# ---------------------------------------------------------------------------
NODE = _q(
    "node", "One node and all its properties",
    "Looks up any node by its domain id (every node has one) and returns its label, caption and properties.",
    """
MATCH (n {id: $id})
RETURN n.id AS id, labels(n)[0] AS label, n.name AS name, properties(n) AS props
""",
    id="SCH-1024",
)

NEIGHBOURS = _q(
    "neighbours", "Neighbours of a node",
    "Distinct (relationship type, direction, neighbour) rows around one node, ordered by type and neighbour id, "
    "capped at $limit; `total` is the full count so a drawing can show '+N more'.",
    """
MATCH (n {id: $id})-[r]-(m)
WITH DISTINCT n, type(r) AS rel_type, CASE WHEN startNode(r) = n THEN 'out' ELSE 'in' END AS direction, m
WITH collect({rel_type: rel_type, direction: direction, m: m}) AS rows
UNWIND rows AS row
WITH row, size(rows) AS total
ORDER BY row.rel_type, row.m.id, row.direction
LIMIT $limit
RETURN row.rel_type AS rel_type, row.direction AS direction, row.m.id AS other_id, labels(row.m)[0] AS other_label,
       row.m.name AS other_name, total
""",
    id="SCH-1024", limit=60,
)

SEARCH = _q(
    "search", "Search nodes by id or name",
    "Case-insensitive match on id or name across every label. An exact id match comes first, then by label and id.",
    """
MATCH (n)
WHERE toLower(n.id) CONTAINS toLower($text) OR toLower(n.name) CONTAINS toLower($text)
RETURN n.id AS id, labels(n)[0] AS label, n.name AS name
ORDER BY CASE WHEN toLower(n.id) = toLower($text) THEN 0 ELSE 1 END, label, id
LIMIT $limit
""",
    text="rahul", limit=20,
)

APPLICATIONS = _q(
    "applications", "Applications",
    "All applications, optionally filtered by type and recorded status, ordered by id.",
    """
MATCH (s:Student)-[:SUBMITTED]->(a:Application)
WHERE ($type IS NULL OR a.type = $type) AND ($status IS NULL OR a.status = $status)
RETURN a.id AS app_id, a.name AS name, a.type AS type, a.status AS status, a.submitted_at AS submitted_at,
       a.closed_at AS closed_at, s.name AS student_name, a.amount AS amount
ORDER BY app_id
LIMIT $limit
""",
    type=None, status=None, limit=300,
)

EMPLOYEES = _q(
    "employees", "Employees",
    "Every employee with role and department, ordered by id.",
    """
MATCH (e:Employee)-[:WORKS_IN]->(d:Department)
RETURN e.id AS emp_id, e.name AS name, e.role AS role, d.id AS dept_id, d.name AS department
ORDER BY emp_id
""",
)

ALL: list[NamedQuery] = [
    DASHBOARD_KPIS, DEPARTMENT_LOAD, BOTTLENECK_EMPLOYEES, BOTTLENECK_STEPS, FINDINGS, FINDING_PATTERNS,
    APPLICATION_SUMMARY, APPLICATION_TIMELINE, WORKFLOW_COMPARISON, APPLICATION_GRAPH, SHARED_DOCUMENTS,
    DOCUMENT_IMPACT, UNCOVERED_ABSENCES, EMPLOYEE_PROFILE, EMPLOYEE_ACTIONS, CASE_FILE, NODE, NEIGHBOURS, SEARCH,
    APPLICATIONS, EMPLOYEES,
]
BY_NAME: dict[str, NamedQuery] = {q.name: q for q in ALL}
assert len(BY_NAME) == 21


def as_json() -> list[dict]:
    return [asdict(q) for q in ALL]
