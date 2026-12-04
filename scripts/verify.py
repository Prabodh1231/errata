#!/usr/bin/env python3
"""One-command judge verification for Errata.

    python scripts/verify.py          # everything
    python scripts/verify.py --quick  # skip the rebuild, pytest and WASM parity

Checks, in order:
  1. integrity   data/exam_cycle_2026.rl matches its published SHA-256
  2. rebuild     a fresh build from seed 42 has the committed graph fingerprint
  3. counts      node and relationship counts of the committed store
  4. stories     the four planted scenarios, number by number
  5. escrow      every stored payout equals the liability Cypher recomputed now
  6. flat        what a flat search over the same data misses (graph vs flat)
  7. parity      relate-db (Python) and @relate/relate-wasm (Node) return the same rows
  8. pytest      the test suite
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from errata import queries as Q  # noqa: E402
from errata.store import DEFAULT_STORE, export_seed, file_sha256, fingerprint, open_store  # noqa: E402

WORK = ROOT / ".verify"
EXPECTED_NODES = {
    "Certificate": 171, "CourseGrade": 1221, "Dispute": 37, "Entitlement": 815, "EntryBatch": 67,
    "EscrowPayout": 37, "EscrowPool": 1, "PolicyRule": 8, "ScoreRecord": 1231, "SemesterStanding": 221,
    "Staff": 12, "Student": 200,
}
EXPECTED_RELS = 11380

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail else ""))
    return ok


def skip(name: str, why: str) -> None:
    results.append((name, True, f"skipped: {why}"))
    print(f"  [SKIP] {name}  ({why})")


def run(conn, name: str, **params) -> list[dict]:
    q = Q.BY_NAME[name]
    p = dict(q.params)
    p.update(params)
    return [dict(r) for r in conn.execute(q.cypher, p)]


def section(title: str) -> None:
    print(f"\n{title}")


# ---------------------------------------------------------------------------
def step_integrity(store: Path) -> None:
    section("1. Integrity of the sealed store")
    published = (store.with_suffix(".sha256")).read_text(encoding="utf-8").split()[0]
    actual = file_sha256(store)
    check("SHA-256 of the .rl matches data/exam_cycle_2026.sha256", actual == published, actual[:16] + "...")


def step_rebuild(store: Path) -> None:
    section("2. Reproducible rebuild from seed 42")
    published = store.with_suffix(".fingerprint").read_text(encoding="utf-8").split()[0]
    committed_fp = fingerprint(export_seed(store))
    check("committed store's graph fingerprint matches the published one", committed_fp == published,
          committed_fp[:16] + "...")
    WORK.mkdir(exist_ok=True)
    out = WORK / "rebuild.rl"
    for p in (out, out.with_suffix(".sha256")):
        if p.exists():
            p.unlink()
    t = time.perf_counter()
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_cycle.py"), "--out", str(out),
                    "--no-seed-export"], check=True, stdout=subprocess.DEVNULL,
                   env={**__import__("os").environ, "DO_NOT_TRACK": "1"})
    rebuilt_fp = fingerprint(export_seed(out))
    check("fresh rebuild has the same graph fingerprint", rebuilt_fp == published,
          f"rebuilt in {time.perf_counter() - t:.1f}s")


def step_counts(conn) -> None:
    section("3. Node and relationship counts")
    nodes = {r["label"]: r["nodes"] for r in run(conn, "cycle_counts")}
    check("node counts per label", nodes == EXPECTED_NODES, f"{sum(nodes.values())} nodes")
    rels = sum(r["relationships"] for r in run(conn, "rel_counts"))
    check("relationship count", rels == EXPECTED_RELS, f"{rels} relationships")


def step_stories(conn) -> None:
    section("4. Planted stories")
    s = run(conn, "batch_blast_summary", batch_id="BATCH-CS204-B3")[0]
    check("hero batch: 18 scores corrected, 12 grade changes",
          (s["scores_corrected"], s["grade_changes"]) == (18, 12))
    check("hero batch: 4 lost scholarships, 2 students prereq-blocked (4 clearances)",
          (s["scholarship_students"], s["prereq_blocked_students"], s["prereq_clearances_flipped"]) == (4, 2, 4))
    check("hero batch: 3 stale certificates, Rs 97,000 escrow", (s["stale_certificates"], s["escrow_total"]) == (3, 97000))
    rc = run(conn, "batch_root_cause", batch_id="BATCH-CS204-B3")[0]
    check("hero batch: raw upload by STF-C03, verified by STF-V02 in 11 s",
          rc["moderation_applied"] is False and rc["total_review_seconds"] == 11.0
          and rc["entered_by"] == ["Rohit Desai (STF-C03)"] and rc["verified_by"] == ["Nikhil Verma (STF-V02)"])
    top = run(conn, "staff_pairs")[0]
    check("systemic pattern: that pair causes 19/27 institute-fault disputes (70.4%)",
          (top["clerk_id"], top["verifier_id"], top["institute_fault_disputes"], top["share_pct"])
          == ("STF-C03", "STF-V02", 19, 70.4), f"avg review {top['avg_batch_review_s']} s per batch")
    chain = run(conn, "student_chains", student_id="STU-0142")[0]
    check("STU-0142: CS204 chain 76 <- 64 <- 58", [n["marks"] for n in chain["chain"]] == [76, 64, 58])
    d142 = {r["dispute_id"]: r["payout"] for r in run(conn, "student_disputes", student_id="STU-0142")}
    check("STU-0142: payouts Rs 6,000 and Rs 2,000", d142 == {"DSP-0142-CS204-1": 6000, "DSP-0142-CS204-2": 2000})
    d88 = run(conn, "student_disputes", student_id="STU-0088")[0]
    check("STU-0088: student fault pays Rs 0 even though the grade changed",
          (d88["fault_party"], d88["payout"]) == ("STUDENT", 0))
    d119 = run(conn, "student_disputes", student_id="STU-0119")[0]
    check("STU-0119: institute fault, 71 -> 73, no grade change, fee refund only",
          (d119["marks_before"], d119["marks_after"], d119["refund"], d119["compensation"]) == (71, 73, 1000, 0))
    c = run(conn, "certificate_provenance", ref="CERT-2026-0142")[0]
    check("CERT-2026-0142: STALE through a 3-hop path to a 2-step SUPERSEDES chain",
          c["verdict"] == "STALE" and c["correction_paths"] and c["correction_paths"][0][-1].endswith("(76)"))
    c2 = run(conn, "certificate_provenance", ref="CERT-2026-0142-B")[0]
    check("CERT-2026-0142-B (re-issued on the corrected standing) is VALID", c2["verdict"] == "VALID")


def step_escrow(conn) -> None:
    section("5. Escrow: stored payouts vs liability recomputed from PolicyRules")
    calc = {r["dispute_id"]: (r["refund"], r["compensation"], r["total"]) for r in run(conn, "liability")}
    stored = {r["d"]: (r["refund"], r["comp"], r["total"]) for r in conn.execute(
        "MATCH (d:Dispute)-[:GENERATED]->(p:EscrowPayout) "
        "RETURN d.dispute_id AS d, p.refund_amount AS refund, p.compensation_amount AS comp, p.total AS total")}
    check("all 37 payouts recompute exactly", calc == stored and len(calc) == 37, f"{len(calc)} disputes")
    e = run(conn, "escrow_summary")[0]
    check("pool: Rs 2,50,000 allocated, Rs 1,15,000 drawn by 21 payouts",
          (e["allocated"], e["drawn"], e["payouts"]) == (250000, 115000, 21), f"{e['utilisation_pct']}% used")


def step_flat(conn, seed: dict) -> None:
    section("6. Graph vs flat search (same data, no traversal)")
    term = "BATCH-CS204-B3"
    hits = [n for n in seed["nodes"] if term in json.dumps(n["properties"])]
    hit_ids = {n["id"] for n in hits}
    by_label: dict[str, int] = {}
    for n in hits:
        by_label[n["labels"][0]] = by_label.get(n["labels"][0], 0) + 1
    ents = [r["id"] for r in conn.execute(
        "MATCH (:EntryBatch {batch_id: $b})<-[:IN_BATCH]-(:ScoreRecord)-[:COMPUTES]->(:CourseGrade)"
        "-[:AGGREGATES_INTO|DETERMINES|UNLOCKS*1..4]->(e:Entitlement) "
        "WHERE EXISTS { (:Entitlement)-[:SUPERSEDES]->(e) } RETURN DISTINCT e.entitlement_id AS id", {"b": term})]
    certs = [r["id"] for r in conn.execute(
        "MATCH (:EntryBatch {batch_id: $b})<-[:IN_BATCH]-(:ScoreRecord)-[:COMPUTES]->(:CourseGrade)"
        "-[:AGGREGATES_INTO]->(s:SemesterStanding)-[:CERTIFIED_BY]->(c:Certificate) "
        "WHERE EXISTS { (:SemesterStanding)-[:SUPERSEDES]->(s) } RETURN DISTINCT c.cert_id AS id", {"b": term})]
    flat_ents = [e for e in ents if e in hit_ids]
    flat_certs = [c for c in certs if c in hit_ids]
    print(f"     flat text search for '{term}' finds {len(hits)} nodes: {by_label}")
    print(f"     graph traversal finds {len(ents)} flipped entitlements and {len(certs)} stale certificates;"
          f" the flat search sees {len(flat_ents)} and {len(flat_certs)}")
    check("flat search misses every flipped entitlement and stale certificate the graph finds",
          len(ents) == 8 and len(certs) == 3 and not flat_ents and not flat_certs)
    row = run(conn, "flat_certificate_row", ref="CERT-2026-0142")[0]
    graph = run(conn, "certificate_provenance", ref="CERT-2026-0142")[0]
    print(f"     CERT-2026-0142: flat row says status={row['status']}, hash on file; graph says {graph['verdict']}")
    check("flat certificate lookup would accept CERT-2026-0142; the graph flags it STALE",
          row["status"] == "ISSUED" and graph["verdict"] == "STALE")


def _normalise(value):
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {k: _normalise(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        items = [_normalise(v) for v in value]
        return sorted(items, key=lambda x: json.dumps(x, sort_keys=True))
    return value


def step_parity(conn) -> None:
    section("7. Python (relate-db) vs browser engine (@relate/relate-wasm) parity")
    node = shutil.which("node")
    script = ROOT / "web" / "scripts" / "run_queries.mjs"
    if not node or not script.exists() or not (ROOT / "web" / "node_modules").exists():
        skip("parity", "needs node and `npm --prefix web install`")
        return
    WORK.mkdir(exist_ok=True)
    out = WORK / "wasm.json"
    data = ROOT / "web" / "public" / "data"
    subprocess.run([node, str(script), str(data / "exam_cycle_2026.seed.json"), str(data / "queries.json"),
                    str(out)], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    wasm = json.loads(out.read_text(encoding="utf-8"))
    mismatched = []
    for q in Q.ALL:
        py_rows = _normalise([dict(r) for r in conn.execute(q.cypher, dict(q.params))])
        w = wasm.get(q.name)
        if w is None or _normalise(w["rows"]) != py_rows:
            mismatched.append(q.name)
    check(f"all {len(Q.ALL)} named queries return the same rows in both engines", not mismatched,
          ", ".join(mismatched) if mismatched else "")


def step_pytest() -> None:
    section("8. Test suite")
    try:
        import pytest  # noqa: F401
    except ImportError:
        skip("pytest", "pip install pytest (or the .venv from the README)")
        return
    if not (ROOT / "tests").exists():
        skip("pytest", "no tests/ folder")
        return
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", str(ROOT / "tests")], cwd=ROOT,
                          capture_output=True, text=True)
    tail = (proc.stdout.strip().splitlines() or [""])[-1]
    check("pytest", proc.returncode == 0, tail)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", type=Path, default=DEFAULT_STORE)
    ap.add_argument("--quick", action="store_true", help="skip the rebuild, WASM parity and pytest")
    args = ap.parse_args(argv)
    t0 = time.perf_counter()
    print(f"Errata verification: {args.store}")
    step_integrity(args.store)
    if not args.quick:
        step_rebuild(args.store)
    seed = export_seed(args.store)
    conn = open_store(args.store)
    try:
        step_counts(conn)
        step_stories(conn)
        step_escrow(conn)
        step_flat(conn, seed)
        if not args.quick:
            step_parity(conn)
    finally:
        conn.close()
    if not args.quick:
        step_pytest()
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed in {time.perf_counter() - t0:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
