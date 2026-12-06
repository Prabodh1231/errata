#!/usr/bin/env python3
"""One-command verification for TraceGraph.

    python scripts/verify.py          # everything
    python scripts/verify.py --quick  # skip the rebuild, WASM parity and pytest

Checks, in order:
  1. integrity   data/kvu_2026.rl matches its published SHA-256
  2. rebuild     the committed store, the web seed and a fresh seed-42 build share one graph
                 fingerprint; web/public/data/queries.json is the current query set
  3. counts      node and relationship counts of the committed store
  4. stories     the five planted stories and the control, number by number
  5. flat        what a flat search over the same records misses (graph vs flat)
  6. parity      relate-db (Python) and @relate/relate-wasm (Node) return the same rows, in the same order
  7. pytest      the test suite (started first, in the background)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("DO_NOT_TRACK", "1")

from tracegraph import queries as Q  # noqa: E402
from tracegraph import service  # noqa: E402
from tracegraph.store import DEFAULT_STORE, canonical, export_seed, file_sha256, fingerprint, open_store  # noqa: E402

WORK = ROOT / ".verify"
WEB_DATA = ROOT / "web" / "public" / "data"
EXPECTED_NODES = {
    "Absence": 15, "Action": 1155, "Application": 260, "Case": 40, "Decision": 213, "Department": 6,
    "Document": 536, "Employee": 40, "Organization": 1, "Policy": 12, "Student": 200, "Workflow": 6,
    "WorkflowStep": 26,
}
EXPECTED_RELS = 9353
# representative parameters for the parity run, on top of every query's defaults
PARITY_CASES = [
    (name, {"app_id": app}) for app in ("HST-4410", "REF-2207")
    for name in ("application_summary", "application_timeline", "workflow_comparison", "application_graph", "findings")
] + [("findings", {"app_id": "SCH-1024"}), ("document_impact", {"doc_id": "DOC-4481"}),
     ("employee_profile", {"emp_id": "EMP-017"}), ("employee_actions", {"emp_id": "EMP-017"}),
     ("case_file", {"case_id": "CASE-0007"}), ("node", {"id": "SCH-1024"}), ("neighbours", {"id": "SCH-1024"}),
     ("search", {"text": "rahul"}), ("applications", {"type": "FEE_REFUND"})]

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


def skip(name: str, why: str) -> None:
    results.append((name, True, f"skipped: {why}"))
    print(f"  [SKIP] {name}  ({why})")


def section(title: str) -> None:
    print(f"\n{title}")


def inr(n: int) -> str:
    s = str(n)
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + groups + [tail])


# ---------------------------------------------------------------------------
def step_integrity(store: Path) -> None:
    section("1. Integrity of the sealed store")
    published = store.with_suffix(".sha256").read_text(encoding="utf-8").split()[0]
    actual = file_sha256(store)
    check(f"SHA-256 of {store.name} matches {store.with_suffix('.sha256').name}", actual == published,
          actual[:16] + "...")


def start_rebuild() -> tuple[subprocess.Popen, Path, float]:
    WORK.mkdir(exist_ok=True)
    out = WORK / "rebuild.rl"
    for p in (out, out.with_suffix(".sha256")):
        if p.exists():
            p.unlink()
    proc = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "generate.py"), "--out", str(out),
                             "--no-seed-export"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            text=True)
    return proc, out, time.perf_counter()


def step_rebuild(store: Path, seed: dict, rebuild) -> None:
    section("2. One graph: committed store, web seed, fresh rebuild")
    published = store.with_suffix(".fingerprint").read_text(encoding="utf-8").split()[0]
    committed = fingerprint(seed)
    check("committed store's graph fingerprint matches kvu_2026.fingerprint", committed == published,
          committed[:16] + "...")
    web_seed = WEB_DATA / f"{store.stem}.seed.json"
    check(f"{web_seed.relative_to(ROOT).as_posix()} is the canonical export of the committed store",
          web_seed.exists() and web_seed.read_text(encoding="utf-8") == canonical(seed))
    queries_json = WEB_DATA / "queries.json"
    check(f"{queries_json.relative_to(ROOT).as_posix()} holds the current {len(Q.ALL)} named queries",
          queries_json.exists() and json.loads(queries_json.read_text(encoding="utf-8")) == Q.as_json())
    if rebuild is None:
        skip("fresh rebuild from seed 42", "--quick")
        return
    proc, out, t0 = rebuild
    _, err = proc.communicate()
    if proc.returncode != 0:
        check("fresh rebuild from seed 42", False, ((err or "").strip().splitlines() or ["generate.py failed"])[-1])
        return
    rebuilt = fingerprint(export_seed(out))
    check("a fresh build from seed 42 has the same graph fingerprint", rebuilt == published,
          f"rebuilt in {time.perf_counter() - t0:.1f}s")


def step_counts(conn) -> None:
    section("3. Node and relationship counts")
    nodes = {r["l"]: r["n"] for r in conn.execute("MATCH (n) RETURN labels(n)[0] AS l, count(*) AS n")}
    check("node counts per label", nodes == EXPECTED_NODES,
          f"{sum(nodes.values())} nodes: " + ", ".join(f"{k} {v}" for k, v in sorted(nodes.items())))
    rels = conn.execute("MATCH ()-[r]->() RETURN count(r) AS n").fetchall()[0]["n"]
    types = conn.execute("MATCH ()-[r]->() RETURN count(DISTINCT type(r)) AS n").fetchall()[0]["n"]
    check("relationship count", rels == EXPECTED_RELS, f"{rels} relationships of {types} types")


def step_stories(conn) -> None:
    section("4. Planted stories")
    # A
    d = service.investigate(conn, "SCH-1024")
    a = d["application"]
    wf = {s["step_code"]: s for s in d["workflow"]}
    check("A. SCH-1024 (Rahul Verma) waits at Department review with Anil Kumar (EMP-017) since 2026-07-03",
          (a["waiting_step_code"], a["holder_id"], wf["DEPT_REVIEW"]["state"]) == ("DEPT_REVIEW", "EMP-017", "OVERDUE")
          and "since 2026-07-03" in wf["DEPT_REVIEW"]["note"])
    check("A. 89.5 days at a 7-day step, 91.5 days open against a 21-day workflow SLA",
          (wf["DEPT_REVIEW"]["days"], a["days_open"], a["sla_days"]) == (89.5, 91.5, 21))
    codes = [f["code"] for f in d["findings"]]
    absent = d["findings"][0] if codes else {}
    check("A. medical leave 4 Jul-10 Aug with no cover (ABS-0005), complaint CASE-0031 open",
          codes == ["HOLDER_ABSENT_UNCOVERED", "OVERDUE_AT_STEP", "OPEN_CASE"]
          and "ABS-0005" in absent.get("evidence_ids", []) and a["case_ids"] == ["CASE-0031"])
    # B
    b = service.bottlenecks(conn)
    top = b["employees"][0]
    others = max(r["overdue"] for r in b["employees"][1:])
    check("B. EMP-017 holds 12 overdue open files, the largest queue; nobody else holds more than 4",
          (top["emp_id"], top["overdue"]) == ("EMP-017", 12) and others <= 4,
          f"holding {top['holding']}, next largest overdue {others}")
    check("B. worst step WF-SCH-3 Department review, most overdue department DEP-SWO",
          b["steps"][0]["step_id"] == "WF-SCH-3" and b["departments"][0]["dept_id"] == "DEP-SWO")
    # C
    allf = service.findings(conn)["findings"]
    by = {}
    for f in allf:
        by.setdefault(f["code"], []).append(f["app_id"])
    bad = ["REF-2207", "REF-2213", "REF-2231"]
    total = sum(service.investigate(conn, x)["application"]["amount"] for x in bad)
    check("C. REF-2207/2213/2231 paid on one approval and disbursed by the approver (EMP-023)",
          all(sorted(by.get(c, [])) == bad for c in ("SKIPPED_REQUIRED_STEP", "TWO_PERSON_RULE",
                                                     "APPROVER_DISBURSED"))
          and total == 186500, f"{inr(total)} in total")
    good = ["REF-2190", "REF-2219", "REF-2240", "REF-2252"]
    check("C. the four other refunds over ₹50,000 carry a second approval and no finding",
          all({s["step_code"]: s["state"] for s in service.workflow(conn, x)["workflow"]}["SECOND_APPROVAL"]
              in ("DONE", "DONE_LATE") for x in good) and not {f["app_id"] for f in allf} & set(good))
    small = {s["step_code"]: s for s in service.workflow(conn, "REF-2201")["workflow"]}["SECOND_APPROVAL"]
    check("C. a ₹30,000 refund needs no second approval", small["state"] == "NOT_REQUIRED", small["note"])
    # D
    imp = service.document_impact(conn, "DOC-4481")["summary"]
    check("D. DOC-4481 on 4 applications from 3 students: ₹80,000 disbursed, ₹40,000 pending, 1 in progress",
          (imp["applications"], imp["students"], imp["disbursed_total"], imp["approved_not_disbursed_total"],
           imp["in_progress"], imp["verifier_ids"]) == (4, 3, 80000, 40000, 1, ["EMP-009"]),
          "one verifier, EMP-009")
    # E
    check("E. four hostel allotments recorded before verification, all by EMP-031",
          sorted(by.get("OUT_OF_ORDER", [])) == ["HST-4388", "HST-4402", "HST-4410", "HST-4431"]
          and {p["code"]: p["top_employee_id"] for p in service.patterns(conn)["patterns"]}["OUT_OF_ORDER"]
          == "EMP-031")
    check("E. HST-4410: APPROVED then REJECTED with no reopening, status still APPROVED",
          by.get("CONFLICTING_DECISIONS") == ["HST-4410"] and by.get("STATUS_CONFLICT") == ["HST-4410"])
    # control
    ua = service.absences(conn)["uncovered_absences"]
    held = {r["emp_id"]: r["held"] for r in ua}
    check("control: EMP-040's uncovered absence held 0 files; ABS-0005 held 10 (SCH-1024 among them)",
          held == {"EMP-017": 10, "EMP-040": 0} and "SCH-1024" in ua[0]["held_app_ids"])
    counts = {c: len(v) for c, v in sorted(by.items())}
    check("finding counts by code", counts == {
        "APPROVER_DISBURSED": 3, "CONFLICTING_DECISIONS": 1, "HOLDER_ABSENT_UNCOVERED": 10, "OPEN_CASE": 10,
        "OUT_OF_ORDER": 4, "OVERDUE_AT_STEP": 20, "RETURNED": 15, "SHARED_DOCUMENT": 4, "SKIPPED_REQUIRED_STEP": 3,
        "STATUS_CONFLICT": 1, "TWO_PERSON_RULE": 3}, f"{len(allf)} findings")


def step_flat(conn, seed: dict) -> None:
    section("5. Graph vs flat search (same records, no traversal)")
    term = "INC/2026/44817"
    hits = [n for n in seed["nodes"] if term in json.dumps(n["properties"], ensure_ascii=False)]
    labels = sorted({n["labels"][0] for n in hits})
    impact = service.document_impact(conn, "DOC-4481")
    apps = {a["app_id"] for a in impact["applications"]}
    students = {a["student_id"] for a in impact["applications"]}
    hit_ids = {n["id"] for n in hits}
    print(f"     flat text search for '{term}' finds {len(hits)} records ({', '.join(labels)}): "
          f"{', '.join(sorted(hit_ids))}")
    print(f"     graph traversal from DOC-4481 finds {len(apps)} applications, {len(students)} students, "
          f"{inr(impact['summary']['disbursed_total'])} disbursed")
    check("flat search finds none of the applications or students the certificate touched",
          not (hit_ids & (apps | students)) and len(apps) == 4 and len(students) == 3)
    nodes = {n["id"]: n["properties"] for n in seed["nodes"]}
    rows = {x: nodes[x]["status"] for x in ("REF-2207", "REF-2213", "REF-2231", "HST-4410")}
    print(f"     flat rows: {', '.join(f'{k} {v}' for k, v in rows.items())}")
    graph = {f["app_id"] for f in service.findings(conn)["findings"]
             if f["code"] in ("TWO_PERSON_RULE", "CONFLICTING_DECISIONS")}
    check("flat status rows look normal; the linked actions and decisions show the deviations",
          set(rows.values()) == {"COMPLETED", "APPROVED"} and graph == set(rows))


def _norm(v):
    if isinstance(v, bool) or v is None or isinstance(v, (int, str)):
        return v
    if isinstance(v, float):
        return int(v) if v.is_integer() else round(v, 9)
    if isinstance(v, dict):
        return {k: _norm(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_norm(x) for x in v]
    return str(v)


def step_parity(conn) -> None:
    section("6. Python (relate-db) vs browser engine (@relate/relate-wasm) parity")
    node = shutil.which("node")
    script = ROOT / "web" / "scripts" / "run_queries.mjs"
    if not node or not script.exists() or not (ROOT / "web" / "node_modules" / "@relate" / "relate-wasm").exists():
        skip("parity", "needs node and `npm --prefix web install`")
        return
    cases = [{"key": q.name, "name": q.name, "params": {}} for q in Q.ALL]
    cases += [{"key": f"{n}@{list(p.values())[0]}", "name": n, "params": p} for n, p in PARITY_CASES]
    WORK.mkdir(exist_ok=True)
    (WORK / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    out = WORK / "wasm.json"
    t0 = time.perf_counter()
    proc = subprocess.run([node, str(script), str(WEB_DATA / "kvu_2026.seed.json"), str(WEB_DATA / "queries.json"),
                           str(out), str(WORK / "cases.json")], cwd=ROOT, capture_output=True, text=True)
    wasm_s = time.perf_counter() - t0
    if not out.exists():
        check("WASM runner", False, (proc.stderr or "").strip()[-300:])
        return
    wasm = json.loads(out.read_text(encoding="utf-8"))
    mismatched, rows_total = [], 0
    for c in cases:
        q = Q.BY_NAME[c["name"]]
        py = [service._plain(dict(r)) for r in conn.execute(q.cypher, {**q.params, **c["params"]}).fetchall()]
        rows_total += len(py)
        w = wasm.get(c["key"]) or {}
        same = w.get("rows") is not None and _norm(py) == _norm(w["rows"]) and all(
            list(a) == list(b) for a, b in zip(py, w["rows"]))
        if not same:
            mismatched.append(c["key"])
    check(f"all {len(Q.ALL)} named queries and {len(PARITY_CASES)} more cases return identical rows, same order",
          not mismatched and proc.returncode == 0,
          ", ".join(mismatched) if mismatched else f"{len(cases)} cases, {rows_total} rows; WASM run {wasm_s:.1f}s")


def start_pytest() -> subprocess.Popen | None:
    try:
        import pytest  # noqa: F401
    except ImportError:
        return None
    if not (ROOT / "tests").exists():
        return None
    return subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(ROOT / "tests")],
                            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace")


def step_pytest(proc: subprocess.Popen | None) -> None:
    section("7. Test suite")
    if proc is None:
        skip("pytest", "pip install -e \".[dev]\" and keep tests/")
        return
    out, _ = proc.communicate()
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    tail = lines[-1] if lines else ""
    if proc.returncode != 0:
        print("\n".join("     " + ln for ln in lines[-30:]))
    check("pytest", proc.returncode == 0, tail.strip("= "))


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, default=DEFAULT_STORE)
    ap.add_argument("--quick", action="store_true", help="skip the rebuild, WASM parity and pytest")
    args = ap.parse_args(argv)
    t0 = time.perf_counter()
    print(f"TraceGraph verification: {args.store}")
    if not args.store.exists():
        print(f"  {args.store} not found: build it with `python scripts/generate.py`")
        return 1
    # the slow, independent parts run in the background while the checks below run
    tests = None if args.quick else start_pytest()
    rebuild = None if args.quick else start_rebuild()
    step_integrity(args.store)
    seed = export_seed(args.store)
    step_rebuild(args.store, seed, rebuild)
    conn = open_store(args.store)
    try:
        step_counts(conn)
        step_stories(conn)
        step_flat(conn, seed)
        if not args.quick:
            step_parity(conn)
    finally:
        conn.close()
    if not args.quick:
        step_pytest(tests)
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed in {time.perf_counter() - t0:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
