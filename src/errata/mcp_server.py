"""Read-only MCP server (stdio) exposing the five Errata workflows as tools.

    python -m errata.mcp_server [--store data/exam_cycle_2026.rl]
    errata-mcp [--store ...]                       # same, installed script

The store comes from --store, else $ERRATA_STORE, else data/exam_cycle_2026.rl.
It is opened read-only on every call: relate connections are thread-affine and
MCPServer runs sync tools on a worker thread, and a read-only open never
touches the sealed file (its SHA-256 stays valid).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Annotated, Any, Callable

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__, service
from .store import DEFAULT_STORE, open_store

TOOL_NAMES = (
    "explain_student_result",
    "trace_fault_and_redress",
    "batch_blast_radius",
    "verify_certificate",
    "audit_escrow_and_staff",
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

INSTRUCTIONS = """\
Errata answers questions about one sealed, synthetic university exam cycle (Kaveri Valley University,
MAY-2026 session) stored as a Relate graph. Every score is an append-only ScoreRecord version linked
newer-[:SUPERSEDES]->older, with the staff who ENTERED, EVALUATED, VERIFIED and POSTED it; grades feed
SemesterStandings, which decide Entitlements (merit scholarship, honours admission, CS351/CS451
prerequisite clearances) and back Certificates. Disputes are attributed to a fault party and paid from an
escrow pool under KVU Ordinance 14 PolicyRules.

All tools are read-only and deterministic. Ids look like STU-0142, DSP-0142-CS204-1, BATCH-CS204-B3,
CERT-2026-0142. An unknown id returns {"found": false, "message": "<id> not found in cycle graph"}:
report that instead of guessing. Every result lists the named Cypher queries it ran with timings.
Amounts are in INR."""


def resolve_store(store: str | os.PathLike | None = None) -> Path:
    """--store, else $ERRATA_STORE, else the repo's data/exam_cycle_2026.rl."""
    return Path(store or os.environ.get("ERRATA_STORE") or DEFAULT_STORE).expanduser().resolve()


def build_server(store: str | os.PathLike | None = None) -> MCPServer:
    path = resolve_store(store)

    def call(fn: Callable[..., dict], *args: Any) -> dict:
        conn = open_store(path)  # read-only, on the calling (worker) thread
        try:
            return fn(conn, *args)
        finally:
            conn.close()

    server = MCPServer(
        "errata",
        title="Errata exam-cycle provenance (read-only)",
        instructions=INSTRUCTIONS,
        version=__version__,
    )

    @server.tool(
        name="explain_student_result",
        title="Explain a student's result",
        annotations=READ_ONLY,
        description=(
            "Explain one student's semester result end to end from the graph: profile; every ScoreRecord version "
            "with who entered, evaluated, verified (and how many seconds) and posted it; SUPERSEDES correction "
            "chains with reasons (e.g. 58 -> 64 -> 76); semester standing versions (SGPA/CGPA/rank); entitlements "
            "(scholarship, honours admission, CS351/CS451 prerequisite clearances) with every flip flagged; disputes "
            "with fault party, attribution, rules and escrow payout; and each certificate with its VALID / STALE / "
            "INVALID verdict. Use this for 'why did my grade change', 'what did the correction affect', "
            "'what was I paid'."
        ),
    )
    def explain_student_result(
        student_id: Annotated[str, Field(description="Student id, e.g. 'STU-0142'.", examples=["STU-0142"])],
    ) -> dict[str, Any]:
        return call(service.explain_student_result, student_id)

    @server.tool(
        name="trace_fault_and_redress",
        title="Trace fault and redress for a dispute",
        annotations=READ_ONLY,
        description=(
            "Trace one dispute: the challenged and resolving ScoreRecord versions with their staff, the fault party "
            "and evidence, who it is ATTRIBUTED_TO, any batch roll-up, the KVU Ordinance 14 PolicyRules applied and "
            "the EscrowPayout drawn from the pool. Then re-derives the liability from the graph (harms proven via "
            "superseded grades, standings and entitlements; refund if any rule refunds the fee; plus the single "
            "highest compensation tier) and reports recomputed_matches_stored with a field-by-field check."
        ),
    )
    def trace_fault_and_redress(
        dispute_id: Annotated[str, Field(description="Dispute id, e.g. 'DSP-0142-CS204-1' or 'DSP-0062-CS204-AUTO'.",
                                         examples=["DSP-0142-CS204-1"])],
    ) -> dict[str, Any]:
        return call(service.trace_fault_and_redress, dispute_id)

    @server.tool(
        name="batch_blast_radius",
        title="Blast radius of an entry batch",
        annotations=READ_ONLY,
        description=(
            "Everything one mark-entry batch touched. Root cause: source document, whether moderation was applied, "
            "who entered / evaluated / verified / posted it and the total verification seconds, and the correction "
            "batch. Summary: records, scores corrected, grade changes, scholarship and admission flips, students "
            "prerequisite-blocked and clearances flipped, stale certificates and the escrow total. Plus one row per "
            "student with marks, grade and SGPA before/after, entitlement flips, stale certificates and payouts."
        ),
    )
    def batch_blast_radius(
        batch_id: Annotated[str, Field(description="EntryBatch id, e.g. 'BATCH-CS204-B3'.",
                                       examples=["BATCH-CS204-B3"])],
    ) -> dict[str, Any]:
        return call(service.batch_blast_radius, batch_id)

    @server.tool(
        name="verify_certificate",
        title="Verify a certificate",
        annotations=READ_ONLY,
        description=(
            "Verify a certificate by cert_id, content_hash or 12-character verify_slug. Verdict: VALID (hash checks "
            "and the certified standing is still current), STALE (hash checks but grades were corrected upstream "
            "after issue: names the superseding standing, changed grades, the correction path and any replacement "
            "certificate) or INVALID (not in the graph, or a presented document whose canonical SHA-256 does not "
            "match the issued content_hash: lists the fields that differ). Optionally pass the presented document "
            "(JSON object or JSON text) to hash-check it. Also shows what a flat registry lookup would have said."
        ),
    )
    def verify_certificate(
        ref: Annotated[str, Field(description="cert_id (e.g. 'CERT-2026-0142'), full content_hash, or verify_slug.",
                                  examples=["CERT-2026-0142"])],
        document: Annotated[dict[str, Any] | str | None, Field(
            description="Optional presented certificate document (the JSON object printed on the certificate, or "
                        "its JSON text). Hashed as json.dumps(doc, sort_keys=True, separators=(',', ':'), "
                        "ensure_ascii=False) and compared with the issued content_hash.")] = None,
    ) -> dict[str, Any]:
        return call(service.verify_certificate, ref, document)

    @server.tool(
        name="audit_escrow_and_staff",
        title="Audit the escrow pool and clerk-verifier pairs",
        annotations=READ_ONLY,
        description=(
            "Cycle-wide audit: escrow pool utilisation (allocated, drawn, remaining, payouts), decisions by fault "
            "party and origin including zero payouts, where the money went by originating batch and staff, every "
            "clerk -> verifier pair with average/fastest batch review time, batches reviewed faster than "
            "threshold_s, and their share of institute-fault disputes; plus a recompute check of the liability for "
            "every dispute against the stored payouts."
        ),
    )
    def audit_escrow_and_staff(
        threshold_s: Annotated[float, Field(gt=0, description="A batch verified in fewer total seconds than this "
                                                              "counts as rubber-stamped (default 15).")] = 15,
    ) -> dict[str, Any]:
        return call(service.audit_escrow_and_staff, threshold_s)

    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="errata-mcp", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", help=f"sealed cycle store (default: $ERRATA_STORE or {DEFAULT_STORE})")
    args = ap.parse_args(argv)
    path = resolve_store(args.store)
    if not path.exists():
        print(f"errata-mcp: store {path} not found (pass --store or set ERRATA_STORE)", file=sys.stderr)
        return 2
    build_server(path).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
