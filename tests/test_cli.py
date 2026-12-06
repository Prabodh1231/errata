"""The tracegraph CLI: reports, --json, option placement, exit codes, and `python -m tracegraph.cli`."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from tracegraph import cli
from tracegraph.domain import CAVEAT


@pytest.fixture
def run(capsys, store_path):
    def _run(*argv, store=True):
        args = [*argv, "--store", str(store_path)] if store else list(argv)
        code = cli.main(args)
        out, err = capsys.readouterr()
        return code, out, err
    return _run


def test_investigate_report(run):
    code, out, _ = run("investigate", "SCH-1024")
    assert code == 0
    for needle in ("SCH-1024  Scholarship · Rahul Verma", "open 91.5 days, over the 21-day SLA",
                   "Waiting at   Department review, file with Anil Kumar (EMP-017, Student Welfare Office)",
                   "HOLDER_ABSENT_UNCOVERED", "ABS-0005", "POL-GEN-02", "OVERDUE", "89.5", "NOT_REACHED",
                   "2026-07-03 06:10", "Missing records", "No action recorded at Department review yet",
                   "leads for review, not proof of misconduct", "CASE-0031"):
        assert needle in out, needle


def test_workflow_report(run):
    code, out, _ = run("workflow", "REF-2207")
    assert code == 0
    assert "1 required step skipped (Second approval)" in out and "SKIPPED" in out and "DONE_LATE" in out
    code, out, _ = run("workflow", "REF-2201")
    assert code == 0 and "NOT_REQUIRED" in out and "Only above ₹50,000 (POL-FIN-07)" in out


def test_findings_and_patterns(run):
    code, out, _ = run("findings", "--app", "HST-4410")
    assert code == 0
    assert "1 high, 2 medium, 1 info" in out and "CONFLICTING_DECISIONS" in out and "DEC-0096" in out
    code, out, _ = run("findings")
    assert code == 0 and "24 high, 25 medium, 25 info" in out
    code, out, _ = run("patterns")
    assert code == 0
    for needle in ("Deepak Menon (EMP-023) in 3", "Ravi Shetty (EMP-031) in 4", "DOC-4481", "INC/2026/44817",
                   "ABS-0009", "Vikram Salian"):
        assert needle in out, needle


def test_other_reports(run):
    expectations = {
        ("dashboard",): ["260 applications: 22 open (19 over their workflow SLA)", "EMP-017", "WF-SCH-3"],
        ("timeline", "HST-4410"): ["OUT_OF_ORDER", "Income above hostel concession limit"],
        ("bottlenecks",): ["Anil Kumar", "Department review", "DEP-SWO"],
        ("absences",): ["ABS-0005", "ABS-0009", "38.0"],
        ("impact", "DOC-4481"): ["₹80,000 disbursed, ₹40,000 approved and not disbursed, 1 in progress",
                                 "SCH-1102", "CASE-0007"],
        ("employee", "EMP-017"): ["Anil Kumar", "13 open files, 12 overdue", "ABS-0005"],
        ("case", "CASE-0007"): ["INVESTIGATION, OPEN", "Lakshmi Narayanan (EMP-024)", "Suresh Pillai (EMP-009)"],
        ("search", "rahul"): ["STU-0042", "SCH-1024"],
    }
    for argv, needles in expectations.items():
        code, out, _ = run(*argv)
        assert code == 0, argv
        for needle in needles:
            assert needle in out, (argv, needle)


def test_json_output_and_option_placement(run, store_path):
    code, out, _ = run("investigate", "sch-1024", "--json")
    assert code == 0
    d = json.loads(out)
    assert d["application"]["app_id"] == "SCH-1024" and d["caveat"] == CAVEAT
    assert set(d) >= {"application", "findings", "workflow", "timeline", "missing_records", "queries"}
    code, out, _ = run("--json", "--store", str(store_path), "impact", "DOC-4481", store=False)
    assert code == 0 and json.loads(out)["summary"]["disbursed_total"] == 80000


@pytest.mark.parametrize("argv", [("investigate", "SCH-9999"), ("timeline", "NOPE"), ("workflow", "REF-0001"),
                                  ("findings", "--app", "HST-0001"), ("impact", "DOC-0000"),
                                  ("impact", "SCH-1024"), ("employee", "EMP-999"), ("case", "CASE-9999")])
def test_unknown_ids_exit_2(run, argv):
    code, out, err = run(*argv)
    assert code == 2 and out == ""
    assert "not found in the TraceGraph store" in err


def test_unknown_id_json(run):
    code, out, _ = run("employee", "EMP-999", "--json")
    d = json.loads(out)
    assert code == 2 and d["error"] == "not found in the TraceGraph store" and d["id"] == "EMP-999"
    assert d["caveat"] == CAVEAT


def test_missing_store_exit_3(run, tmp_path):
    code, _, err = run("dashboard", "--store", str(tmp_path / "missing.rl"), store=False)
    assert code == 3 and "generate.py" in err


def test_bad_usage_exit_2(run):
    with pytest.raises(SystemExit) as e:
        run("frobnicate")
    assert e.value.code == 2


def test_queries_list(run):
    code, out, _ = run("queries")
    assert code == 0 and out.count("\n  ") == 21
    code, out, _ = run("queries", "--json")
    assert [q["name"] for q in json.loads(out)][:2] == ["dashboard_kpis", "department_load"]


def test_store_from_environment(monkeypatch, capsys, store_path):
    monkeypatch.setenv("TRACEGRAPH_STORE", str(store_path))
    assert cli.main(["search", "EMP-017"]) == 0
    assert "Anil Kumar" in capsys.readouterr().out


def test_python_dash_m(store_path):
    env = {**os.environ, "DO_NOT_TRACK": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run([sys.executable, "-m", "tracegraph.cli", "--store", str(store_path), "workflow",
                           "REF-2207"], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "SKIPPED" in proc.stdout
    proc = subprocess.run([sys.executable, "-m", "tracegraph.cli", "--store", str(store_path), "case", "CASE-0000"],
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    assert proc.returncode == 2 and "not found in the TraceGraph store" in proc.stderr
