"""The MCP server: exactly seven read-only tools, callable in-process and over real stdio."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters  # noqa: E402

from tracegraph import mcp_server  # noqa: E402
from tracegraph.domain import CAVEAT  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"search_entities", "investigate_application", "find_bottlenecks", "detect_patterns",
            "trace_document_impact", "employee_activity", "case_file"}
CALLS = [
    ("search_entities", {"text": "rahul"}, lambda d: {m["id"] for m in d["matches"]} >= {"STU-0042", "SCH-1024"}),
    ("investigate_application", {"app_id": "SCH-1024"},
     lambda d: d["application"]["holder_id"] == "EMP-017"
     and [f["code"] for f in d["findings"]] == ["HOLDER_ABSENT_UNCOVERED", "OVERDUE_AT_STEP", "OPEN_CASE"]
     and d["missing_records"][0]["kind"] == "REQUIRED_STEP_NOT_YET_RECORDED"),
    ("investigate_application", {"app_id": "REF-2207"},
     lambda d: [m["kind"] for m in d["missing_records"]] == ["REQUIRED_STEP_SKIPPED"]),
    ("find_bottlenecks", {}, lambda d: d["employees"][0]["emp_id"] == "EMP-017" and d["employees"][0]["overdue"] == 12
     and d["steps"][0]["step_id"] == "WF-SCH-3" and d["departments"][0]["dept_id"] == "DEP-SWO"),
    ("detect_patterns", {}, lambda d: [s["doc_id"] for s in d["shared_documents"]] == ["DOC-4481"]
     and {p["code"]: p["top_employee_id"] for p in d["patterns"]}["TWO_PERSON_RULE"] == "EMP-023"
     and [a["held"] for a in d["uncovered_absences"]] == [10, 0]),
    ("trace_document_impact", {"doc_id": "DOC-4481"}, lambda d: d["summary"]["disbursed_total"] == 80000
     and d["summary"]["students"] == 3),
    ("employee_activity", {"emp_id": "EMP-023"},
     lambda d: {f["code"] for f in d["findings"]} == {"APPROVER_DISBURSED", "SKIPPED_REQUIRED_STEP",
                                                     "TWO_PERSON_RULE"} and len(d["recent_actions"]) <= 25),
    ("case_file", {"case_id": "CASE-0012"}, lambda d: d["case"]["involves_ids"] == ["EMP-031", "EMP-033"]
     and "CONFLICTING_DECISIONS" in {f["code"] for f in d["findings_on_concerned_applications"]}),
]


async def _exercise(target) -> dict:
    out: dict = {"results": []}
    async with Client(target) as client:
        out["tools"] = {t.name: t for t in (await client.list_tools()).tools}
        for name, args, _ in CALLS:
            r = await client.call_tool(name, args)
            assert not r.is_error, (name, r.content)
            assert json.loads(r.content[0].text) == r.structured_content  # text mirror for older clients
            out["results"].append(r.structured_content)
        out["missing"] = [(await client.call_tool(n, a)).structured_content for n, a in [
            ("investigate_application", {"app_id": "SCH-9999"}), ("trace_document_impact", {"doc_id": "SCH-1024"}),
            ("employee_activity", {"emp_id": "EMP-999"}), ("case_file", {"case_id": "CASE-9999"})]]
        out["bad_limit"] = (await client.call_tool("search_entities", {"text": "a", "limit": 500})).is_error
    return out


def _check(out: dict) -> None:
    assert set(out["tools"]) == EXPECTED
    for name, tool in out["tools"].items():
        assert len(tool.description) > 150, name
        assert tool.annotations.read_only_hint is True, name
        assert tool.annotations.destructive_hint is False, name
    schemas = {n: t.input_schema for n, t in out["tools"].items()}
    assert schemas["investigate_application"]["required"] == ["app_id"]
    assert schemas["trace_document_impact"]["required"] == ["doc_id"]
    assert schemas["employee_activity"]["required"] == ["emp_id"]
    assert schemas["case_file"]["required"] == ["case_id"]
    assert schemas["search_entities"]["required"] == ["text"]
    assert schemas["find_bottlenecks"].get("required", []) == []
    assert schemas["detect_patterns"].get("required", []) == []
    for (name, _, ok), result in zip(CALLS, out["results"]):
        assert result["caveat"] == CAVEAT, name
        assert result["queries"] and all("ms" in e for e in result["queries"]), name
        assert ok(result), name
    for miss in out["missing"]:
        assert miss["error"] == "not found in the TraceGraph store" and miss["caveat"] == CAVEAT
    assert out["bad_limit"] is True


def test_tools_in_process(store_path):
    server = mcp_server.build_server(store_path)
    try:
        _check(asyncio.run(_exercise(server)))
    finally:
        server.connection.close()


def test_tools_over_stdio(store_path):
    params = StdioServerParameters(command=sys.executable,
                                   args=["-m", "tracegraph.mcp_server", "--store", str(store_path)],
                                   cwd=str(ROOT), env={"DO_NOT_TRACK": "1"})
    _check(asyncio.run(asyncio.wait_for(_exercise(params), timeout=120)))


def test_store_resolution(monkeypatch, tmp_path, store_path):
    monkeypatch.setenv("TRACEGRAPH_STORE", str(tmp_path / "x.rl"))
    assert mcp_server.resolve_store(None) == (tmp_path / "x.rl").resolve()
    assert mcp_server.resolve_store(store_path) == store_path.resolve()
    monkeypatch.delenv("TRACEGRAPH_STORE")
    assert mcp_server.resolve_store(None) == store_path.resolve()
    assert mcp_server.main(["--store", str(tmp_path / "missing.rl")]) == 2


def test_mcp_json_registers_both_servers():
    cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert set(cfg) == {"tracegraph", "relate"}
    assert cfg["tracegraph"]["args"] == ["-m", "tracegraph.mcp_server", "--store", "./data/kvu_2026.rl"]
    assert cfg["relate"]["command"] == "relate"
    assert cfg["relate"]["args"] == ["serve", "--mcp", "stdio", "--database", "./data/kvu_2026.rl", "--read-only"]
    assert cfg["relate"]["env"]["DO_NOT_TRACK"] == "1"
