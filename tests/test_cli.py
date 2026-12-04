"""The errata CLI: reports, --json, exit codes, and `python -m errata.cli`."""
from __future__ import annotations

import copy
import json
import subprocess
import sys

import pytest

from errata import cli
from errata import queries as Q


@pytest.fixture
def run(capsys, store_path):
    def _run(*argv):
        code = cli.main([*argv, "--store", str(store_path)])
        out, err = capsys.readouterr()
        return code, out, err
    return _run


def test_explain_report(run):
    code, out, _ = run("explain", "STU-0142")
    assert code == 0
    for needle in ("Zoya Srinivasan", "CS204: 58 -> 64 -> 76", "CS351: BLOCKED -> CLEARED", "FLIPPED",
                   "DSP-0142-CS204-1", "INR 6,000", "CERT-2026-0142  STALE", "CERT-2026-0142-B  VALID",
                   "queries (9,"):
        assert needle in out, needle


def test_blast_radius_report(run):
    code, out, _ = run("blast-radius", "BATCH-CS204-B3")
    assert code == 0
    for needle in ("Rohit Desai (STF-C03)", "Nikhil Verma (STF-V02)", "in 11.0 s", "18 scores corrected",
                   "4 scholarship flips", "2 students prereq-blocked (4 clearances)", "3 stale certificates",
                   "INR 97,000", "CS451 BLOCKED->CLEARED"):
        assert needle in out, needle


def test_trace_report(run):
    code, out, _ = run("trace", "DSP-0119-CS201-1")
    assert code == 0
    assert "recomputed matches stored: YES" in out
    assert "ORD14-2-REFUND" in out and "INR 1,000" in out


def test_audit_report(run):
    code, out, _ = run("audit")
    assert code == 0
    assert "19 of 27 institute-fault disputes (70.4%)" in out
    assert "115,000 of 250,000 INR drawn by 21 payouts" in out
    assert "all match: YES" in out


def test_verify_cert_exit_codes(run, tmp_path, conn):
    assert run("verify-cert", "CERT-2026-0142-B")[0] == 0
    code, out, _ = run("verify-cert", "CERT-2026-0142")
    assert code == 3 and "STALE" in out and "status ISSUED" in out
    code, out, _ = run("verify-cert", "CERT-2026-0000")
    assert code == 4 and "not found in cycle graph" in out

    from errata import service
    doc = copy.deepcopy(service.verify_certificate(conn, "CERT-2026-0142")["stored_document"])
    genuine = tmp_path / "genuine.json"
    genuine.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    assert run("verify-cert", "CERT-2026-0142", "--document", str(genuine))[0] == 3
    doc["cgpa"] = "8.71"
    forged = tmp_path / "forged.json"
    forged.write_text(json.dumps(doc), encoding="utf-8")
    code, out, _ = run("verify-cert", "CERT-2026-0142", "--document", str(forged))
    assert code == 4
    assert "INVALID" in out and "cgpa" in out and "DOES NOT MATCH" in out


def test_json_output(run):
    code, out, _ = run("--json", "explain", "STU-0142")
    assert code == 0
    data = json.loads(out)
    assert data["found"] is True and data["summary"]["escrow_paid"] == 8_000
    code, out, _ = run("trace", "DSP-0142-CS204-1", "--json")
    assert json.loads(out)["recomputed_matches_stored"] is True


def test_not_found_exit_code(run):
    code, out, err = run("explain", "STU-9999")
    assert code == 1 and "STU-9999 not found in cycle graph" in err
    code, out, _ = run("--json", "blast-radius", "BATCH-NOPE")
    assert code == 1 and json.loads(out)["found"] is False


def test_query_and_queries(run):
    code, out, _ = run("query", "liability", "--param", "dispute_id=DSP-0088-CS202-1")
    assert code == 0 and "ORD14-7-STUDENT" in out
    code, out, _ = run("--json", "query", "staff_pairs", "--param", "threshold_s=15")
    rows = json.loads(out)["rows"]
    assert rows[0]["clerk_id"] == "STF-C03" and rows[0]["share_pct"] == 70.4
    code, out, _ = run("query", "cycle_counts")
    assert code == 0 and "ScoreRecord" in out
    code, out, _ = run("queries")
    assert code == 0 and all(q.name in out for q in Q.ALL)
    assert run("query", "nope")[0] == 2
    assert run("query", "escrow_summary", "--param", "x=1")[0] == 2


def test_parse_param():
    assert cli.parse_param("threshold_s=15") == ("threshold_s", 15)
    assert cli.parse_param("dispute_id=null") == ("dispute_id", None)
    assert cli.parse_param("dispute_id=None") == ("dispute_id", None)
    assert cli.parse_param("student_id=STU-0142") == ("student_id", "STU-0142")


def test_missing_store(capsys, tmp_path):
    assert cli.main(["explain", "STU-0142", "--store", str(tmp_path / "missing.rl")]) == 2
    assert "not found" in capsys.readouterr().err


def test_python_dash_m(store_path):
    p = subprocess.run([sys.executable, "-m", "errata.cli", "--store", str(store_path), "trace", "DSP-0088-CS202-1"],
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    assert "STUDENT fault" in p.stdout and "recomputed matches stored: YES" in p.stdout
