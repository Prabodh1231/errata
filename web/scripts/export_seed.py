"""Export a relate store (.rl, directory or anything relate.connect opens) to the
JSON seed the browser worker bulk-loads (web/src/engine/seed.ts).

    python web/scripts/export_seed.py data/exam.rl web/public/data/exam.seed.json

Seed shape ("errata-seed/v1"), the same node/relationship shape as relate's
envelope values and its JSON-codec graph.json:

    {
      "format": "errata-seed/v1",
      "nodes": [{"id": 0, "labels": ["Exam"], "properties": {...}}],
      "relationships": [{"id": 0, "type": "SITS", "start_node": 0, "end_node": 1,
                         "properties": {...}}],
      "schema": ["CREATE INDEX exam_code IF NOT EXISTS FOR (e:Exam) ON (e.code)"]
    }

Property values must be plain JSON. Temporal values are written as ISO 8601
strings (rebuild them in Cypher with date()/datetime() if a query needs them).
"""

from __future__ import annotations

import argparse
import json
import sys

import relate


def _plain(value):
    # Dates, times, durations, points: fall back to their string form.
    return str(value)


def export(store: str, schema: list[str]) -> dict:
    conn = relate.connect(store, read_only=True)
    try:
        nodes = []
        for row in conn.execute("MATCH (n) RETURN n ORDER BY id(n)"):
            n = row.to_dict()["n"]
            nodes.append({"id": n["id"], "labels": n["labels"], "properties": n["properties"]})
        rels = []
        for row in conn.execute("MATCH ()-[r]->() RETURN r ORDER BY id(r)"):
            r = row.to_dict()["r"]
            rels.append(
                {
                    "id": r["id"],
                    "type": r["type"],
                    "start_node": r["start_node"],
                    "end_node": r["end_node"],
                    "properties": r["properties"],
                }
            )
    finally:
        conn.close()
    return {"format": "errata-seed/v1", "nodes": nodes, "relationships": rels, "schema": schema}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("store", help="path to the .rl file (opened read-only)")
    ap.add_argument("out", help="seed JSON to write")
    ap.add_argument(
        "--schema",
        action="append",
        default=[],
        help="Cypher schema statement to replay before loading (repeatable)",
    )
    args = ap.parse_args()
    seed = export(args.store, args.schema)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(seed, fh, ensure_ascii=False, separators=(",", ":"), default=_plain)
    print(f"{args.out}: {len(seed['nodes'])} nodes, {len(seed['relationships'])} relationships", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
