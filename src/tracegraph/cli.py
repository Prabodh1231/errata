"""tracegraph: terminal reports over the sealed TraceGraph store (read-only).

    tracegraph investigate SCH-1024       summary + findings + workflow comparison + timeline
    tracegraph timeline SCH-1024
    tracegraph workflow REF-2207
    tracegraph findings [--app HST-4410]
    tracegraph patterns | bottlenecks | absences | dashboard
    tracegraph impact DOC-4481
    tracegraph employee EMP-017
    tracegraph case CASE-0007
    tracegraph search rahul
    tracegraph queries                      list the named queries

Every command takes --store (default: data/kvu_2026.rl, or $TRACEGRAPH_STORE) and --json
(print the service result as JSON instead of the report), before or after the command.

Exit codes: 0 ok; 2 unknown id ("not found in the TraceGraph store") or bad usage; 3 store missing.
Deviations are leads for review, not proof of misconduct.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

from . import queries as Q
from . import service
from .domain import AS_OF, CAVEAT
from .store import DEFAULT_STORE, open_store

EXIT_OK, EXIT_NOT_FOUND, EXIT_STORE = 0, 2, 3


# ---------------------------------------------------------------------------
# formatting helpers (plain text, no dependencies)
# ---------------------------------------------------------------------------
def inr(n: Any) -> str:
    if n is None:
        return "-"
    s = str(int(n))
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


def when(ts: str | None, minutes: bool = True) -> str:
    if not ts:
        return "-"
    return ts[:16].replace("T", " ") if minutes else ts[:10]


def cell(v: Any, width: int = 48) -> str:
    if v is None:
        s = "-"
    elif isinstance(v, bool):
        s = "yes" if v else "no"
    elif isinstance(v, list):
        s = ", ".join(cell(x, 10_000) for x in v) if v else "-"
    elif isinstance(v, dict):
        s = " ".join(f"{k}={cell(x, 10_000)}" for k, x in v.items())
    else:
        s = str(v)
    s = s.replace("\n", " ")
    return s if len(s) <= width else s[: width - 3] + "..."


def table(rows: list[dict], cols: list[tuple[str, str]] | None = None, width: int = 48, indent: str = "  ") -> str:
    if not rows:
        return indent + "(none)"
    cols = cols or [(k, k) for k in rows[0]]
    body = [[cell(r.get(k), width) for k, _ in cols] for r in rows]
    widths = [max(len(h), *(len(b[i]) for b in body)) for i, (_, h) in enumerate(cols)]
    def is_num(v: Any) -> bool:
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    numeric = [any(r.get(k) is not None for r in rows)
               and all(is_num(r.get(k)) for r in rows if r.get(k) is not None) for k, _ in cols]

    def line(values: list[str]) -> str:
        return indent + "  ".join(v.rjust(w) if num else v.ljust(w)
                                  for v, w, num in zip(values, widths, numeric)).rstrip()

    out = [line([h for _, h in cols]), indent + "  ".join("-" * w for w in widths)]
    out += [line(b) for b in body]
    return "\n".join(out)


def wrap(text: str, width: int = 100, indent: str = "") -> str:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    if cur:
        lines.append(cur)
    return "\n".join(indent + ln for ln in lines)


def bullet(text: str, width: int = 96) -> str:
    body = wrap(text, width, "    ")
    return "  - " + body[4:]


def caveat() -> str:
    return "\n" + wrap("Note: " + CAVEAT, 100)


def section(title: str) -> str:
    return f"\n{title}\n{'-' * len(title)}"


# ---------------------------------------------------------------------------
# reports
# ---------------------------------------------------------------------------
def render_summary(a: dict) -> list[str]:
    out = [f"{a['app_id']}  {a['name']}",
           f"  Student      {a['student_name']} ({a['student_id']})",
           f"  Workflow     {a['workflow']} ({a['workflow_id']}), end-to-end SLA {a['sla_days']} days",
           f"  Status       {a['status']} (recorded)" + (f", amount {inr(a['amount'])}" if a["amount"] else "")]
    if a["closed_at"]:
        out.append(f"  Timeline     submitted {when(a['submitted_at'])} UTC, closed {when(a['closed_at'])} UTC "
                   f"({a['days_open']} days)")
    else:
        flag = f", over the {a['sla_days']}-day SLA" if a["overdue"] else ""
        out.append(f"  Timeline     submitted {when(a['submitted_at'])} UTC, open {a['days_open']} days{flag}")
        holder = (f"{a['holder_name']} ({a['holder_id']}, {a['holder_department']})" if a["holder_id"]
                  else "no holder recorded")
        out.append(f"  Waiting at   {a['waiting_step_name'] or '-'}, file with {holder}")
    out.append(f"  Documents    {cell(a['documents'], 200)}")
    decs = [f"{d['id']} {d['outcome']} {when(d['at'], False)} by {d['by_name']} ({d['by_id']})" for d in a["decisions"]]
    out.append(f"  Decisions    {'; '.join(decs) if decs else 'none recorded'}")
    out.append(f"  Cases        {cell(a['case_ids'], 200)}")
    return out


def render_findings(rows: list[dict], with_app: bool = False) -> list[str]:
    if not rows:
        return ["  (no findings)"]
    out = []
    for f in rows:
        head = f"  {f['severity'].upper():<6}  {f['code']}" + (f"  {f['app_id']}" if with_app else "")
        out.append(head)
        out.append(wrap(f["detail"], 96, "          "))
        cite = f"evidence {', '.join(f['evidence_ids'])}"
        if f["policy_id"]:
            cite += f"; policy {f['policy_id']}"
        out.append(wrap(cite, 96, "          "))
    return out


WORKFLOW_COLS = [("seq", "#"), ("step_name", "step"), ("state", "state"), ("days", "days"), ("sla_days", "sla"),
                 ("actor_ids", "recorded by"), ("note", "note")]
TIMELINE_COLS = [("at", "at (UTC)"), ("gap_days", "gap"), ("kind", "kind"), ("who", "who"), ("step_name", "step"),
                 ("status", "status"), ("handed_to_id", "handed to"), ("flags", "flags"), ("text", "reason / note")]


def timeline_rows(rows: list[dict]) -> list[dict]:
    out = []
    for t in rows:
        flags = [f for f, on in (("OUT_OF_ORDER", t["out_of_order"]), ("off-workflow", t["off_workflow"])) if on]
        status = f"{t['from_status'] or ''}->{t['to_status']}" if t["to_status"] else ""
        out.append({**t, "at": when(t["at"]), "who": f"{t['actor_id']} {t['actor_role']}",
                    "status": status or None, "flags": flags, "text": t["reason"] or t["note"]})
    return out


def report_investigate(d: dict) -> str:
    out = render_summary(d["application"])
    out.append(caveat())
    out.append(section("Rule-based findings from the graph (leads for review, not proof)"))
    out += render_findings(d["findings"])
    out.append(section("Workflow: expected vs recorded"))
    out.append(table(d["workflow"], WORKFLOW_COLS, width=60))
    out.append(section("Timeline"))
    out.append(table(timeline_rows(d["timeline"]), TIMELINE_COLS, width=60))
    out.append(section("Missing records"))
    out += [bullet(m["detail"]) for m in d["missing_records"]] or ["  (none)"]
    return "\n".join(out)


def report_timeline(d: dict) -> str:
    out = render_summary(d["application"])
    out.append(section("Timeline"))
    out.append(table(timeline_rows(d["timeline"]), TIMELINE_COLS, width=60))
    return "\n".join(out)


def report_workflow(d: dict) -> str:
    out = render_summary(d["application"])
    out.append(section("Workflow: expected vs recorded"))
    out.append(f"  {d['summary']}")
    out.append(table(d["workflow"], WORKFLOW_COLS, width=60))
    if d["off_workflow_actions"]:
        out.append(section("Off-workflow actions"))
        out.append(table(timeline_rows(d["off_workflow_actions"]),
                         [("at", "at (UTC)"), ("kind", "kind"), ("who", "who"), ("text", "reason / note")], width=80))
    out.append("")
    out.append("A deviation from the workflow is a lead for review, not proof of misconduct.")
    return "\n".join(out)


def report_findings(d: dict) -> str:
    scope = d["app_id"] or "all applications"
    c = d["counts"]
    out = [f"Rule-based findings for {scope}: {c['high']} high, {c['medium']} medium, {c['info']} info",
           caveat(), ""]
    out += render_findings(d["findings"], with_app=d["app_id"] is None)
    return "\n".join(out)


def report_patterns(d: dict) -> str:
    out = [caveat().lstrip("\n"), section("Finding patterns")]
    rows = [{**p, "top": f"{p['top_employee_name']} ({p['top_employee_id']}) in {p['top_employee_findings']}"
             if p["top_employee_id"] else None} for p in d["patterns"]]
    out.append(table(rows, [("severity", "sev"), ("code", "code"), ("findings", "n"), ("top", "most involved"),
                            ("policy_id", "policy"), ("app_ids", "applications")], width=70))
    out.append(section("Documents uploaded by more than one student"))
    out.append(table(d["shared_documents"], [("doc_id", "doc"), ("kind", "kind"), ("ref_no", "ref"),
                                             ("holder_name", "holder"), ("student_ids", "students"),
                                             ("app_ids", "applications"), ("verified_by_ids", "verified by")]))
    out.append(section("Absences with no cover recorded"))
    out.append(table(d["uncovered_absences"], [("absence_id", "absence"), ("emp_id", "emp"), ("name", "name"),
                                               ("kind", "kind"), ("starts_at", "from"), ("ends_at", "to"),
                                               ("days", "days"), ("held", "held"), ("held_app_ids", "files held")],
                     width=70))
    return "\n".join(out)


def report_bottlenecks(d: dict) -> str:
    out = [section("Who holds the open files").lstrip("\n")]
    out.append(table(d["employees"], [("emp_id", "emp"), ("name", "name"), ("role", "role"), ("dept_id", "dept"),
                                      ("holding", "holding"), ("overdue", "overdue"), ("oldest_days", "oldest"),
                                      ("absent_uncovered", "uncovered absence"), ("app_ids", "applications")],
                     width=60))
    out.append(section("Where files wait (by step)"))
    out.append(table(d["steps"], [("step_id", "step"), ("step_name", "name"), ("sla_days", "sla"),
                                  ("completed", "done"), ("avg_days", "avg"), ("max_days", "max"), ("late", "late"),
                                  ("waiting_now", "waiting"), ("waiting_overdue", "overdue")]))
    out.append(section("Departments"))
    out.append(table(d["departments"], [("dept_id", "dept"), ("department", "name"), ("employees", "staff"),
                                        ("open_items", "open"), ("overdue_items", "overdue"),
                                        ("completed_steps", "steps done"), ("avg_step_days", "avg days"),
                                        ("late_steps", "late")]))
    return "\n".join(out)


def report_absences(d: dict) -> str:
    out = ["Absences with no cover recorded (POL-GEN-02 asks for cover over 3 days)"]
    out.append(table(d["uncovered_absences"], [("absence_id", "absence"), ("emp_id", "emp"), ("name", "name"),
                                               ("department", "department"), ("kind", "kind"),
                                               ("starts_at", "from"), ("ends_at", "to"), ("days", "days"),
                                               ("held", "held"), ("held_app_ids", "files held")], width=80))
    return "\n".join(out)


def report_dashboard(d: dict) -> str:
    k = d["kpis"]
    out = ["Kaveri Valley University (synthetic) at " + AS_OF,
           f"  {k['applications']} applications: {k['open_applications']} open ({k['overdue_applications']} over "
           f"their workflow SLA), {k['completed_applications']} completed, {k['rejected_applications']} rejected; "
           f"median {k['median_days_to_close']} days to close",
           f"  {k['cases']} cases ({k['open_cases']} open), {k['actions']} actions, {k['documents']} documents, "
           f"{k['employees']} employees in {k['departments']} departments"]
    out.append("")
    out.append(report_bottlenecks({"employees": d["bottleneck_employees"][:8], "steps": d["bottleneck_steps"][:6],
                                   "departments": d["departments"]}))
    out.append(section("Finding patterns"))
    out.append(table(d["patterns"], [("severity", "sev"), ("code", "code"), ("findings", "n"),
                                     ("top_employee_id", "most involved"), ("top_employee_findings", "in"),
                                     ("policy_id", "policy")]))
    return "\n".join(out)


def report_impact(d: dict) -> str:
    doc, s = d["document"], d["summary"]
    p = doc["props"]
    out = [f"{doc['id']}  {doc['name']}",
           f"  {p.get('kind')} ref {p.get('ref_no')}, holder {p.get('holder_name')}, issued by {p.get('issued_by')}",
           f"  Attached to {s['applications']} application(s) from {s['students']} student(s); "
           f"{inr(s['disbursed_total'])} disbursed, {inr(s['approved_not_disbursed_total'])} approved and not "
           f"disbursed, {s['in_progress']} in progress; verified by {cell(s['verifier_ids'], 200)}; "
           f"cases {cell(s['case_ids'], 200)}", caveat()]
    out.append(section("Applications"))
    rows = [{**a, "amount": inr(a["amount"]), "disbursed_amount": inr(a["disbursed_amount"]),
             "uploaded_at": when(a["uploaded_at"], False), "disbursed_at": when(a["disbursed_at"], False)}
            for a in d["applications"]]
    out.append(table(rows, [("app_id", "app"), ("student_id", "student"), ("student_name", "name"),
                            ("uploaded_at", "uploaded"), ("status", "status"), ("amount", "amount"),
                            ("verified_by_ids", "verified by"), ("decision_outcomes", "decisions"),
                            ("disbursed_amount", "disbursed"), ("disbursed_at", "on"), ("case_ids", "cases")]))
    return "\n".join(out)


def report_employee(d: dict) -> str:
    p = d["profile"]
    out = [f"{p['emp_id']}  {p['name']}, {p['title']} ({p['role']}), {p['department']}",
           f"  Reports to   {p['manager_name']} ({p['manager_id']})" if p["manager_id"] else "  Reports to   -",
           f"  Recorded     {p['actions']} actions, {p['decisions']} decisions",
           f"  Holding      {len(p['holding_app_ids'])} open files, {len(p['overdue_app_ids'])} overdue: "
           f"{cell(p['overdue_app_ids'], 400)}",
           f"  Cases        {cell(p['case_ids'], 200)}", caveat()]
    out.append(section("Absences"))
    out.append(table(p["absences"], [("id", "absence"), ("kind", "kind"), ("starts_at", "from"), ("ends_at", "to"),
                                     ("covered_by", "covered by")]))
    out.append(section(f"Recent actions (last {len(d['recent_actions'])} of {d['actions_total']})"))
    out.append(table(d["recent_actions"]))
    out.append(section("Findings that involve this employee"))
    out += render_findings(d["findings"], with_app=True)
    return "\n".join(out)


def report_case(d: dict) -> str:
    c = d["case"]
    raised = f"{c['raised_by_name']} ({c['raised_by_id']})" if c["raised_by_id"] else "-"
    out = [f"{c['case_id']}  {c['name']}",
           f"  {c['kind']}, {c['status']}, opened {when(c['opened_at'])}" + (f", closed {when(c['closed_at'])}"
                                                                           if c["closed_at"] else ""),
           f"  Raised by    {raised}",
           f"  Concerns     {cell(c['concerns_ids'], 200)}",
           f"  Involves     {', '.join(f'{n} ({i})' for i, n in zip(c['involves_ids'], c['involves_names'])) or '-'}",
           wrap(c["summary"] or "", 96, "  "), caveat()]
    out.append(section("Recorded actions"))
    out.append(table([{**a, "at": when(a["at"])} for a in c["actions"]],
                     [("at", "at (UTC)"), ("kind", "kind"), ("by_id", "by"), ("by_name", "name"), ("note", "note")],
                     width=80))
    if d["findings_on_concerned_applications"]:
        out.append(section("Findings on the applications it concerns"))
        out += render_findings(d["findings_on_concerned_applications"], with_app=True)
    return "\n".join(out)


def report_search(d: dict) -> str:
    return f"Matches for '{d['text']}'\n" + table(d["matches"])


# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------
def resolve_store(store: str | os.PathLike | None) -> Path:
    return Path(store or os.environ.get("TRACEGRAPH_STORE") or DEFAULT_STORE)


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--store", default=argparse.SUPPRESS,
                        help=f"sealed store (default: $TRACEGRAPH_STORE or {DEFAULT_STORE.name} in data/)")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="print the result as JSON instead of the report")
    ap = argparse.ArgumentParser(prog="tracegraph", description=__doc__, parents=[common],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True, metavar="<command>")

    def cmd(name: str, help_text: str, *args: tuple[str, str]) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_text, parents=[common])
        for arg, h in args:
            p.add_argument(arg, help=h)
        return p

    cmd("dashboard", "organisation at a glance")
    cmd("investigate", "summary + findings + workflow comparison + timeline", ("app_id", "e.g. SCH-1024"))
    cmd("timeline", "accountability timeline of one application", ("app_id", "e.g. SCH-1024"))
    cmd("workflow", "expected workflow vs what was recorded", ("app_id", "e.g. REF-2207"))
    f = cmd("findings", "rule-based findings (all, or one application)")
    f.add_argument("--app", help="only this application, e.g. HST-4410")
    cmd("patterns", "finding patterns, shared documents, uncovered absences")
    cmd("bottlenecks", "who holds the open files and where they wait")
    cmd("absences", "absences with no cover recorded")
    cmd("impact", "what one document affected", ("doc_id", "e.g. DOC-4481"))
    cmd("employee", "one employee's profile, actions and findings", ("emp_id", "e.g. EMP-017"))
    cmd("case", "one complaint or investigation", ("case_id", "e.g. CASE-0007"))
    cmd("search", "search nodes by id or name", ("text", "e.g. rahul"))
    cmd("queries", "list the named Cypher queries")
    return ap


COMMANDS: dict[str, tuple[Callable[..., dict], Callable[[dict], str], str | None]] = {
    "dashboard": (service.dashboard, report_dashboard, None),
    "investigate": (service.investigate, report_investigate, "app_id"),
    "timeline": (service.timeline, report_timeline, "app_id"),
    "workflow": (service.workflow, report_workflow, "app_id"),
    "patterns": (service.patterns, report_patterns, None),
    "bottlenecks": (service.bottlenecks, report_bottlenecks, None),
    "absences": (service.absences, report_absences, None),
    "impact": (service.document_impact, report_impact, "doc_id"),
    "employee": (service.employee, report_employee, "emp_id"),
    "case": (service.case_file, report_case, "case_id"),
    "search": (service.search, report_search, "text"),
}


def _utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_stdout()
    args = build_parser().parse_args(argv)
    as_json = getattr(args, "json", False)
    if args.command == "queries":
        if as_json:
            print(json.dumps(Q.as_json(), indent=2, ensure_ascii=False))
        else:
            for q in Q.ALL:
                params = ", ".join(f"{k}={v!r}" for k, v in q.params.items())
                print(f"{q.name}({params})\n  {q.title}: {q.description}\n")
        return EXIT_OK
    path = resolve_store(getattr(args, "store", None))
    try:
        conn = open_store(path)
    except FileNotFoundError as e:
        print(f"tracegraph: {e}", file=sys.stderr)
        return EXIT_STORE
    try:
        if args.command == "findings":
            result, render = service.findings(conn, args.app), report_findings
        else:
            fn, render, arg = COMMANDS[args.command]
            result = fn(conn, getattr(args, arg)) if arg else fn(conn)
    finally:
        conn.close()
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif "error" in result:
        print(f"tracegraph: {result['id']} {result['error']}", file=sys.stderr)
    else:
        print(render(result))
    return EXIT_NOT_FOUND if "error" in result else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
