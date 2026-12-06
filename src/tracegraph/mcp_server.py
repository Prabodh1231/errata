"""Read-only MCP server (stdio) exposing TraceGraph's investigations as tools.

    python -m tracegraph.mcp_server [--store data/kvu_2026.rl]
    tracegraph-mcp [--store ...]                       # same, installed script

The store comes from --store, else $TRACEGRAPH_STORE, else data/kvu_2026.rl.
Tools are async, so MCPServer runs them on the event-loop thread; the read-only
connection is opened lazily on the first call and reused (relate connections are
thread-affine, so it is reopened if a call ever arrives on another thread). A
read-only open never touches the sealed file, so its SHA-256 stays valid.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path
from typing import Annotated, Any, Callable

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field

from . import __version__, service
from .store import DEFAULT_STORE, open_store

TOOL_NAMES = (
    "search_entities",
    "investigate_application",
    "find_bottlenecks",
    "detect_patterns",
    "trace_document_impact",
    "employee_activity",
    "case_file",
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

INSTRUCTIONS = """\
TraceGraph answers accountability questions about one synthetic university administration (Kaveri Valley
University, June to September 2026, snapshot 2026-09-30T18:00:00Z) stored as a read-only Relate graph:
students' applications (scholarships SCH-, fee refunds REF-, hostel HST-, transcripts TRN-, bonafide
certificates BON-, revaluation REV-) move through expected workflow steps; every recorded Action links who
PERFORMED it, the step, the documents it relied on, who it HANDED_TO, and any Decision with the Policy it
CITES. Employees (EMP-), absences (ABS-), documents (DOC-), policies (POL-) and complaints / investigations
(CASE-) are nodes too.

Every tool is read-only, bounded and deterministic, and every answer cites node ids. Results keep three
things apart: recorded facts (rows read from the graph), missing_records (required steps with no recorded
action, decisions with no cited policy) and findings / patterns (rule-based leads). Report them that way:
a finding is a lead for review, not proof of misconduct, and every result carries that caveat. An unknown
id returns {"error": "not found in the TraceGraph store", ...}: say so instead of guessing. Amounts are
integer rupees (INR). Each result also lists the named Cypher queries it ran with timings."""


def resolve_store(store: str | os.PathLike | None = None) -> Path:
    """--store, else $TRACEGRAPH_STORE, else the repo's data/kvu_2026.rl."""
    return Path(store or os.environ.get("TRACEGRAPH_STORE") or DEFAULT_STORE).expanduser().resolve()


class LazyConnection:
    """One read-only connection, opened on first use and reopened if the calling thread changes."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._conn = None
        self._thread: int | None = None

    def get(self):
        me = threading.get_ident()
        if self._conn is None or self._thread != me:
            self.close()
            self._conn = open_store(self.path)
            self._thread = me
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # pragma: no cover - closing from another thread may be refused
                pass
            self._conn = None
            self._thread = None


def build_server(store: str | os.PathLike | None = None) -> MCPServer:
    lazy = LazyConnection(resolve_store(store))

    def call(fn: Callable[..., dict], *args: Any) -> dict:
        return fn(lazy.get(), *args)

    server = MCPServer(
        "tracegraph",
        title="TraceGraph administrative accountability (read-only)",
        instructions=INSTRUCTIONS,
        version=__version__,
    )
    server.connection = lazy  # exposed for tests and clean shutdown

    @server.tool(
        name="search_entities",
        title="Search the graph",
        annotations=READ_ONLY,
        description=(
            "Find nodes by id or name (case-insensitive substring): applications, students, employees, documents, "
            "cases, policies, departments, workflows. Returns id, label and name for each match. Use this first "
            "when the user names a person ('Rahul', 'Anil Kumar') or a partial id, then pass the id to the other "
            "tools."
        ),
    )
    async def search_entities(
        text: Annotated[str, Field(min_length=1, max_length=80,
                                   description="Text to look for in node ids and names, e.g. 'rahul' or 'SCH-10'.",
                                   examples=["rahul"])],
        limit: Annotated[int, Field(ge=1, le=50, description="Maximum matches (default 20).")] = 20,
    ) -> dict[str, Any]:
        return call(service.search, text, limit)

    @server.tool(
        name="investigate_application",
        title="Investigate one application",
        annotations=READ_ONLY,
        description=(
            "Everything recorded about one application, kept in separate keys. application: student, workflow, "
            "recorded status, amount, days open, the step it waits at and who holds the file, documents, decisions, "
            "cases. findings: rule-based leads (skipped required step, two-person rule, approver also disbursed, "
            "out-of-order step, conflicting decisions, status conflict, shared document, holder absent with no cover, "
            "overdue at step, returned, open case) each with evidence node ids and the policy. workflow: every "
            "expected step with its state (DONE, DONE_LATE, SKIPPED, OUT_OF_ORDER, NOT_REQUIRED, WAITING, OVERDUE, "
            "NOT_REACHED), days, SLA and who recorded it. timeline: every action in order with gap days and hand-offs. "
            "missing_records: required steps with no recorded action and decisions without a cited policy."
        ),
    )
    async def investigate_application(
        app_id: Annotated[str, Field(description="Application id, e.g. 'SCH-1024', 'REF-2207' or 'HST-4410'.",
                                     examples=["SCH-1024"])],
    ) -> dict[str, Any]:
        return call(service.investigate, app_id)

    @server.tool(
        name="find_bottlenecks",
        title="Find bottlenecks",
        annotations=READ_ONLY,
        description=(
            "Where open files are stuck at the snapshot. employees: everyone holding open applications with how many, "
            "how many are past the step SLA, the oldest wait in days, whether they have an absence with no cover "
            "recorded, and the application ids. steps: every workflow step with completions, average and maximum days, "
            "late completions and files waiting now (and overdue). departments: open and overdue items, completed "
            "steps, average step days and late steps."
        ),
    )
    async def find_bottlenecks() -> dict[str, Any]:
        return call(service.bottlenecks)

    @server.tool(
        name="detect_patterns",
        title="Detect patterns across the organisation",
        annotations=READ_ONLY,
        description=(
            "Organisation-wide patterns. patterns: each finding code with its severity, count, the applications and "
            "the employee most involved (e.g. one finance officer who approved and disbursed the same refunds, one "
            "officer who recorded hostel allotments before document verification). shared_documents: documents "
            "uploaded by more than one student, with the applications and who verified them. uncovered_absences: "
            "absences longer than three days with no cover recorded and the open files the absent person held. "
            "These are leads for review, not proof."
        ),
    )
    async def detect_patterns() -> dict[str, Any]:
        return call(service.patterns)

    @server.tool(
        name="trace_document_impact",
        title="Trace what one document affected",
        annotations=READ_ONLY,
        description=(
            "Follow one document through the graph: the document's properties, every application it is attached to "
            "with the student who uploaded it and when, the recorded status and amount, who verified it, the decisions "
            "and who made them, the amount disbursed and when, and related cases. summary: applications, students, "
            "total disbursed, total approved but not yet disbursed, still in progress, verifier ids and case ids."
        ),
    )
    async def trace_document_impact(
        doc_id: Annotated[str, Field(description="Document id, e.g. 'DOC-4481'.", examples=["DOC-4481"])],
    ) -> dict[str, Any]:
        return call(service.document_impact, doc_id)

    @server.tool(
        name="employee_activity",
        title="One employee's activity",
        annotations=READ_ONLY,
        description=(
            "One employee: profile (role, title, department, manager), counts of recorded actions and decisions, the "
            "open applications they hold and which are overdue, their absences with any cover recorded, related cases, "
            "their most recent actions (up to 25, oldest first) and the rule-based findings that involve them."
        ),
    )
    async def employee_activity(
        emp_id: Annotated[str, Field(description="Employee id, e.g. 'EMP-017'.", examples=["EMP-017"])],
    ) -> dict[str, Any]:
        return call(service.employee, emp_id)

    @server.tool(
        name="case_file",
        title="Open a case file",
        annotations=READ_ONLY,
        description=(
            "One complaint or investigation: kind, status, dates, summary, who raised it, what it concerns "
            "(applications, documents), the employees it involves, its recorded actions, and the rule-based findings "
            "on the applications it concerns."
        ),
    )
    async def case_file(
        case_id: Annotated[str, Field(description="Case id, e.g. 'CASE-0007'.", examples=["CASE-0007"])],
    ) -> dict[str, Any]:
        return call(service.case_file, case_id)

    return server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tracegraph-mcp", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", help=f"sealed store (default: $TRACEGRAPH_STORE or {DEFAULT_STORE})")
    args = ap.parse_args(argv)
    path = resolve_store(args.store)
    if not path.exists():
        print(f"tracegraph-mcp: store {path} not found (pass --store or set TRACEGRAPH_STORE)", file=sys.stderr)
        return 2
    server = build_server(path)
    try:
        server.run("stdio")
    finally:
        server.connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
