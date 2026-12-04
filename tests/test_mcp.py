"""The MCP server: exactly five read-only tools, callable in-process and over real stdio."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters  # noqa: E402

from errata import mcp_server  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {"explain_student_result", "trace_fault_and_redress", "batch_blast_radius",
            "verify_certificate", "audit_escrow_and_staff"}
CALLS = [
    ("explain_student_result", {"student_id": "STU-0142"}, lambda d: d["summary"]["escrow_paid"] == 8_000),
    ("trace_fault_and_redress", {"dispute_id": "DSP-0142-CS204-1"}, lambda d: d["recomputed_matches_stored"]),
    ("batch_blast_radius", {"batch_id": "BATCH-CS204-B3"}, lambda d: d["summary"]["escrow_total"] == 97_000),
    ("verify_certificate", {"ref": "CERT-2026-0142"}, lambda d: d["verdict"] == "STALE"),
    ("audit_escrow_and_staff", {"threshold_s": 15}, lambda d: d["recompute"]["all_match"]),
]


async def _exercise(target) -> dict:
    out: dict = {}
    async with Client(target) as client:
        out["tools"] = {t.name: t for t in (await client.list_tools()).tools}
        for name, args, _ in CALLS:
            r = await client.call_tool(name, args)
            assert not r.is_error, (name, r.content)
            out[name] = r.structured_content
            assert json.loads(r.content[0].text) == r.structured_content  # text mirror for older clients
        r = await client.call_tool("explain_student_result", {"student_id": "STU-9999"})
        out["missing"] = r.structured_content
        forged = dict(out["verify_certificate"]["stored_document"], cgpa="9.99")
        r = await client.call_tool("verify_certificate", {"ref": "CERT-2026-0142", "document": forged})
        out["forged"] = r.structured_content
        r = await client.call_tool("audit_escrow_and_staff", {"threshold_s": -1})
        out["bad_threshold"] = r.is_error
    return out


def _check(out: dict) -> None:
    assert set(out["tools"]) == EXPECTED
    for name, tool in out["tools"].items():
        assert len(tool.description) > 200, name
        assert tool.annotations.read_only_hint is True, name
        assert tool.annotations.destructive_hint is False, name
    schemas = {n: t.input_schema for n, t in out["tools"].items()}
    assert schemas["explain_student_result"]["required"] == ["student_id"]
    assert schemas["verify_certificate"]["required"] == ["ref"]
    assert "document" in schemas["verify_certificate"]["properties"]
    assert schemas["audit_escrow_and_staff"].get("required", []) == []
    for name, _, ok in CALLS:
        assert out[name]["found"] is True, name
        assert ok(out[name]), name
    assert out["missing"] == {"found": False, "message": "STU-9999 not found in cycle graph",
                              "student_id": "STU-9999", "queries": out["missing"]["queries"]}
    assert out["forged"]["verdict"] == "INVALID"
    assert [d["field"] for d in out["forged"]["hash_check"]["differing_fields"]] == ["cgpa"]
    assert out["bad_threshold"] is True


def test_tools_in_process(store_path):
    _check(asyncio.run(_exercise(mcp_server.build_server(store_path))))


def test_tools_over_stdio(store_path):
    params = StdioServerParameters(command=sys.executable, args=["-m", "errata.mcp_server", "--store", str(store_path)],
                                   cwd=str(ROOT))
    _check(asyncio.run(asyncio.wait_for(_exercise(params), timeout=120)))


def test_store_resolution(monkeypatch, tmp_path, store_path):
    monkeypatch.setenv("ERRATA_STORE", str(tmp_path / "x.rl"))
    assert mcp_server.resolve_store(None) == (tmp_path / "x.rl").resolve()
    assert mcp_server.resolve_store(store_path) == store_path.resolve()
    monkeypatch.delenv("ERRATA_STORE")
    assert mcp_server.resolve_store(None) == store_path.resolve()
    assert mcp_server.main(["--store", str(tmp_path / "missing.rl")]) == 2


def test_mcp_json_registers_both_servers():
    cfg = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert cfg["errata"]["command"] == "python"
    assert cfg["errata"]["args"] == ["-m", "errata.mcp_server", "--store", "./data/exam_cycle_2026.rl"]
    assert cfg["relate"]["command"] == "relate"
    assert cfg["relate"]["args"] == ["serve", "--mcp", "stdio", "--database", "./data/exam_cycle_2026.rl",
                                     "--read-only"]
    assert cfg["relate"]["env"]["DO_NOT_TRACK"] == "1"
