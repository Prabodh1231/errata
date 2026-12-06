"""TraceGraph's investigations as plain functions over a read-only connection.

Every function takes an open (read-only) relate connection, runs only named
queries from `tracegraph.queries`, and returns a JSON-serialisable dict that
cites node ids and carries the caveat. The CLI and the MCP server are thin
shells around these functions. Nothing is invented: an id the graph does not
hold comes back as {"error": "not found in the TraceGraph store", ...}.

Recorded facts (rows of named queries), missing records (required steps with
no recorded action, decisions with no cited policy) and patterns (rule-based
findings) are kept in separate keys so a reader, or a model, cannot mix them up.
"""
from __future__ import annotations

import datetime as _dt
import time
from typing import Any

import relate

from . import queries as Q
from .domain import AS_OF, CAVEAT
from .queries import NamedQuery

NOT_FOUND = "not found in the TraceGraph store"
SEVERITY_ORDER = ("high", "medium", "info")


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (_dt.datetime, _dt.date, _dt.time)):
        return value.isoformat()
    if isinstance(value, relate.Node):
        return {"labels": list(value.labels), "properties": _plain(dict(value.properties))}
    return str(value)


class QueryLog:
    """Runs named queries on one connection and records what ran (name, params, rows, ms)."""

    def __init__(self, conn: relate.Connection) -> None:
        self.conn = conn
        self.entries: list[dict] = []

    def run(self, query: NamedQuery | str, **params: Any) -> list[dict]:
        q = Q.BY_NAME[query] if isinstance(query, str) else query
        unknown = set(params) - set(q.params)
        if unknown:
            raise ValueError(f"query {q.name} has no parameter(s) {sorted(unknown)}; expects {sorted(q.params)}")
        effective = {**q.params, **params}
        t0 = time.perf_counter()
        rows = [_plain(dict(r)) for r in self.conn.execute(q.cypher, effective).fetchall()]
        ms = (time.perf_counter() - t0) * 1000
        self.entries.append({"name": q.name, "params": _plain(effective), "rows": len(rows), "ms": round(ms, 2)})
        return rows


def _clean(ident: Any) -> str:
    return str(ident if ident is not None else "").strip()


def _not_found(ident: str, kind: str, log: QueryLog) -> dict:
    return {"error": NOT_FOUND, "id": ident, "kind": kind, "caveat": CAVEAT, "queries": log.entries}


def _done(result: dict, log: QueryLog) -> dict:
    result["caveat"] = CAVEAT
    result["queries"] = log.entries
    return result


def _label_of(log: QueryLog, ident: str) -> str | None:
    rows = log.run("node", id=ident)
    return rows[0]["label"] if rows else None


# ---------------------------------------------------------------------------
# missing records: what the graph does NOT hold for an application
# ---------------------------------------------------------------------------
def missing_records(workflow: list[dict], graph_edges: list[dict]) -> list[dict]:
    """Required steps with no recorded action (skipped, or still waiting / overdue) and decisions with no
    CITES edge to a policy. Built from the workflow_comparison and application_graph rows."""
    out = []
    for step in workflow:
        if step["state"] == "SKIPPED":
            out.append({"kind": "REQUIRED_STEP_SKIPPED", "step_id": step["step_id"], "step": step["step_name"],
                        "detail": f"{step['step_name']} is required for this application and has no recorded "
                                  f"action, but a later step was recorded ({step['note']})."})
        elif step["state"] in ("WAITING", "OVERDUE"):
            out.append({"kind": "REQUIRED_STEP_NOT_YET_RECORDED", "step_id": step["step_id"],
                        "step": step["step_name"], "state": step["state"], "days_waiting": step["days"],
                        "sla_days": step["sla_days"],
                        "detail": f"No action recorded at {step['step_name']} yet: waiting {step['days']} days "
                                  f"(SLA {step['sla_days']}). {step['note']}."})
    decisions = sorted({e["from_id"] for e in graph_edges if e["rel_type"] == "DECIDES"})
    cited = {e["from_id"] for e in graph_edges if e["rel_type"] == "CITES"}
    for d in decisions:
        if d not in cited:
            out.append({"kind": "DECISION_WITHOUT_POLICY", "decision_id": d,
                        "detail": f"Decision {d} cites no policy."})
    return out


# ---------------------------------------------------------------------------
# investigations
# ---------------------------------------------------------------------------
def search(conn, text: str, limit: int = 20) -> dict:
    log = QueryLog(conn)
    text = _clean(text)
    matches = log.run("search", text=text, limit=int(limit)) if text else []
    return _done({"text": text, "matches": matches}, log)


def investigate(conn, app_id: str, as_of: str = AS_OF) -> dict:
    """Summary + findings + workflow comparison + timeline + missing records for one application."""
    log = QueryLog(conn)
    app_id = _clean(app_id).upper()
    summary = log.run("application_summary", app_id=app_id, as_of=as_of)
    if not summary:
        return _not_found(app_id, "application", log)
    workflow = log.run("workflow_comparison", app_id=app_id, as_of=as_of)
    graph = log.run("application_graph", app_id=app_id)
    return _done({
        "application": summary[0],
        "findings": log.run("findings", app_id=app_id, as_of=as_of),
        "workflow": workflow,
        "timeline": log.run("application_timeline", app_id=app_id),
        "missing_records": missing_records(workflow, graph),
    }, log)


def timeline(conn, app_id: str) -> dict:
    log = QueryLog(conn)
    app_id = _clean(app_id).upper()
    summary = log.run("application_summary", app_id=app_id)
    if not summary:
        return _not_found(app_id, "application", log)
    return _done({"application": summary[0], "timeline": log.run("application_timeline", app_id=app_id)}, log)


def workflow(conn, app_id: str, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    app_id = _clean(app_id).upper()
    summary = log.run("application_summary", app_id=app_id, as_of=as_of)
    if not summary:
        return _not_found(app_id, "application", log)
    steps = log.run("workflow_comparison", app_id=app_id, as_of=as_of)
    off = [t for t in log.run("application_timeline", app_id=app_id) if t["off_workflow"]]
    return _done({"application": summary[0], "workflow": steps, "off_workflow_actions": off,
                  "summary": workflow_summary(summary[0], steps)}, log)


def workflow_summary(app: dict, steps: list[dict]) -> str:
    """One line: what deviates from the expected workflow (e.g. '1 required step skipped')."""
    parts = []
    skipped = [s for s in steps if s["state"] == "SKIPPED"]
    if skipped:
        parts.append(f"{len(skipped)} required step{'s' if len(skipped) > 1 else ''} skipped "
                     f"({', '.join(s['step_name'] for s in skipped)})")
    ooo = [s for s in steps if s["state"] == "OUT_OF_ORDER"]
    if ooo:
        parts.append(f"{len(ooo)} step{'s' if len(ooo) > 1 else ''} recorded out of order "
                     f"({', '.join(s['step_name'] for s in ooo)})")
    late = [s for s in steps if s["state"] == "DONE_LATE"]
    if late:
        parts.append(f"{len(late)} step{'s' if len(late) > 1 else ''} completed late")
    for s in steps:
        if s["state"] in ("WAITING", "OVERDUE"):
            parts.append(f"{'waiting' if s['state'] == 'WAITING' else 'overdue:'} {s['days']} days at "
                         f"{s['step_name']}, SLA {s['sla_days']}")
    if not parts:
        parts.append("all required steps recorded in order" if app["closed_at"] else "on track")
    return "; ".join(parts)


def findings(conn, app_id: str | None = None, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    if app_id:
        app_id = _clean(app_id).upper()
        if not log.run("application_summary", app_id=app_id, as_of=as_of):
            return _not_found(app_id, "application", log)
    rows = log.run("findings", app_id=app_id or None, as_of=as_of)
    counts = {sev: sum(1 for r in rows if r["severity"] == sev) for sev in SEVERITY_ORDER}
    return _done({"app_id": app_id or None, "counts": counts, "findings": rows}, log)


def patterns(conn, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    return _done({
        "patterns": log.run("finding_patterns", as_of=as_of),
        "shared_documents": log.run("shared_documents"),
        "uncovered_absences": log.run("uncovered_absences", as_of=as_of),
    }, log)


def bottlenecks(conn, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    return _done({
        "employees": log.run("bottleneck_employees", as_of=as_of),
        "steps": log.run("bottleneck_steps", as_of=as_of),
        "departments": log.run("department_load", as_of=as_of),
    }, log)


def absences(conn, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    return _done({"uncovered_absences": log.run("uncovered_absences", as_of=as_of)}, log)


def dashboard(conn, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    return _done({
        "kpis": log.run("dashboard_kpis", as_of=as_of)[0],
        "departments": log.run("department_load", as_of=as_of),
        "bottleneck_employees": log.run("bottleneck_employees", as_of=as_of),
        "bottleneck_steps": log.run("bottleneck_steps", as_of=as_of),
        "patterns": log.run("finding_patterns", as_of=as_of),
    }, log)


def document_impact(conn, doc_id: str) -> dict:
    log = QueryLog(conn)
    doc_id = _clean(doc_id).upper()
    node = log.run("node", id=doc_id)
    if not node or node[0]["label"] != "Document":
        return _not_found(doc_id, "document", log)
    apps = log.run("document_impact", doc_id=doc_id)
    pending = [a for a in apps if a["status"] == "APPROVED" and a["disbursed_amount"] is None]
    summary = {
        "applications": len(apps),
        "students": len({a["student_id"] for a in apps}),
        "disbursed_total": sum(a["disbursed_amount"] or 0 for a in apps),
        "approved_not_disbursed_total": sum(a["amount"] or 0 for a in pending),
        "in_progress": sum(1 for a in apps if a["status"] in ("SUBMITTED", "IN_PROGRESS", "RETURNED")),
        "verifier_ids": sorted({v for a in apps for v in a["verified_by_ids"]}),
        "case_ids": sorted({c for a in apps for c in a["case_ids"]}),
    }
    shared = [d for d in log.run("shared_documents") if d["doc_id"] == doc_id]
    return _done({"document": node[0], "uploaded_by_more_than_one_student": bool(shared),
                  "applications": apps, "summary": summary}, log)


def employee(conn, emp_id: str, as_of: str = AS_OF, recent: int = 25) -> dict:
    log = QueryLog(conn)
    emp_id = _clean(emp_id).upper()
    profile = log.run("employee_profile", emp_id=emp_id, as_of=as_of)
    if not profile:
        return _not_found(emp_id, "employee", log)
    actions = log.run("employee_actions", emp_id=emp_id)
    involved = [f for f in log.run("findings", app_id=None, as_of=as_of) if emp_id in f["employee_ids"]]
    return _done({"profile": profile[0], "actions_total": len(actions), "recent_actions": actions[-recent:],
                  "findings": involved}, log)


def case_file(conn, case_id: str, as_of: str = AS_OF) -> dict:
    log = QueryLog(conn)
    case_id = _clean(case_id).upper()
    rows = log.run("case_file", case_id=case_id)
    if not rows:
        return _not_found(case_id, "case", log)
    case = rows[0]
    related = []
    for ident in case["concerns_ids"]:
        if _label_of(log, ident) == "Application":
            related += log.run("findings", app_id=ident, as_of=as_of)
    return _done({"case": case, "findings_on_concerned_applications": related}, log)


def query(conn, name: str, **params: Any) -> dict:
    log = QueryLog(conn)
    if name not in Q.BY_NAME:
        raise KeyError(name)
    rows = log.run(name, **params)
    return _done({"name": name, "rows": rows}, log)
