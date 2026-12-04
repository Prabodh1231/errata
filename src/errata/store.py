"""Open, write and export the sealed exam-cycle store.

A sealed cycle is only ever opened read-only: a writable open of a `.rl`
file rewrites it on close, which would break its published SHA-256.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STORE = ROOT / "data" / "exam_cycle_2026.rl"
SEED_FORMAT = "errata-seed/v1"

# label -> its id property
KEYS: dict[str, str] = {
    "Student": "student_id",
    "Staff": "staff_id",
    "EntryBatch": "batch_id",
    "ScoreRecord": "record_id",
    "CourseGrade": "grade_id",
    "SemesterStanding": "standing_id",
    "Entitlement": "entitlement_id",
    "Certificate": "cert_id",
    "Dispute": "dispute_id",
    "PolicyRule": "rule_id",
    "EscrowPool": "pool_id",
    "EscrowPayout": "payout_id",
}

SCHEMA: list[str] = [
    f"CREATE CONSTRAINT {label.lower()}_{key} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
    for label, key in KEYS.items()
] + [
    "CREATE INDEX certificate_hash IF NOT EXISTS FOR (c:Certificate) ON (c.content_hash)",
    "CREATE INDEX certificate_slug IF NOT EXISTS FOR (c:Certificate) ON (c.verify_slug)",
    "CREATE INDEX dispute_fault IF NOT EXISTS FOR (d:Dispute) ON (d.fault_party)",
    "CREATE INDEX record_student IF NOT EXISTS FOR (r:ScoreRecord) ON (r.student_id)",
]

CHUNK = 2000


def relate_cli() -> str | None:
    """The relate CLI, if installed (PATH, or the Windows installer's folder)."""
    found = shutil.which("relate")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        exe = Path(local) / "Programs" / "relate" / "relate.exe"
        if exe.exists():
            return str(exe)
    home = Path.home() / ".local" / "bin" / "relate"
    return str(home) if home.exists() else None


def open_store(path: str | Path = DEFAULT_STORE) -> relate.Connection:
    """Open a sealed cycle read-only. Raises FileNotFoundError with a hint if it is missing."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: build it with `python scripts/generate_cycle.py`")
    return relate.connect(str(path), read_only=True)


def _chunks(rows: list, size: int = CHUNK):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


def write_store(graph, out: str | Path, finalize=None) -> dict:
    """Write a GraphBuilder into a fresh .rl store at `out`.

    `finalize(conn)` runs inside the same writable session after the bulk load
    commits (the generator uses it to compute escrow payouts with Cypher).
    The result is compacted with `relate clone` when the CLI is installed.
    """
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".building.rl")
    if tmp.exists():
        tmp.unlink()
    conn = relate.connect(str(tmp))
    try:
        for stmt in SCHEMA:
            conn.execute(stmt)
        conn.autocommit = False
        for label, key in KEYS.items():
            for rows in _chunks(graph.nodes[label]):
                conn.execute(f"UNWIND $rows AS r CREATE (n:{label}) SET n = r", {"rows": rows})
        groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
        for rtype, start, end, props in graph.rels:
            groups[(rtype, graph.label_of[start], graph.label_of[end])].append({"a": start, "b": end, "p": props})
        for (rtype, la, lb), rows in groups.items():
            stmt = (f"UNWIND $rows AS r MATCH (a:{la} {{{KEYS[la]}: r.a}}) MATCH (b:{lb} {{{KEYS[lb]}: r.b}}) "
                    f"CREATE (a)-[x:{rtype}]->(b) SET x = r.p")
            for chunk in _chunks(rows):
                conn.execute(stmt, {"rows": chunk})
        conn.commit()
        extra = finalize(conn) if finalize else None
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    if out.exists():
        out.unlink()  # fails loudly if another process still holds the sealed file
    cli = relate_cli()
    if cli:
        env = dict(os.environ, DO_NOT_TRACK="1")
        subprocess.run([cli, "clone", str(tmp), str(out)], check=True, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        tmp.unlink()
        compacted = True
    else:
        tmp.rename(out)
        compacted = False
    return {"store": str(out), "compacted": compacted, "finalize": extra}


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def export_seed(path: str | Path = DEFAULT_STORE) -> dict:
    """Canonical export of a store: nodes and relationships keyed by domain ids,
    in a fixed order, in the seed format the browser worker loads.

    The SHA-256 of this export is the graph fingerprint: it is the same for every
    rebuild from the same seed, while the .rl bytes are not (see docs).
    """
    conn = open_store(path)
    try:
        key_of: dict[int, str] = {}
        nodes = []
        for row in conn.execute("MATCH (n) RETURN id(n) AS i, labels(n) AS l, properties(n) AS p"):
            label = row["l"][0]
            key = row["p"][KEYS[label]]
            key_of[row["i"]] = key
            nodes.append({"id": key, "labels": [label], "properties": row["p"]})
        rels = []
        for row in conn.execute("MATCH (a)-[r]->(b) RETURN id(a) AS a, type(r) AS t, id(b) AS b, properties(r) AS p"):
            rels.append({"type": row["t"], "start_node": key_of[row["a"]], "end_node": key_of[row["b"]],
                         "properties": row["p"]})
    finally:
        conn.close()
    nodes.sort(key=lambda n: (n["labels"][0], n["id"]))
    rels.sort(key=lambda r: (r["type"], r["start_node"], r["end_node"],
                             json.dumps(r["properties"], sort_keys=True)))
    for i, r in enumerate(rels):
        r["id"] = i
    return {"format": SEED_FORMAT, "nodes": nodes, "relationships": rels, "schema": SCHEMA}


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(seed: dict) -> str:
    return hashlib.sha256(canonical({"nodes": seed["nodes"], "relationships": seed["relationships"]})
                          .encode("utf-8")).hexdigest()
