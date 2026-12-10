"""The server registers four tools, and a stdio process lists them."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from dungmark.mcp_server import build_mcp

EXPECTED = {"convert_file", "convert_url", "convert_folder", "convert_archive", "chunk_markdown"}


def test_tools_are_registered() -> None:
    tools = asyncio.run(build_mcp().list_tools())
    assert {tool.name for tool in tools} == EXPECTED
    described = {tool.name: (tool.description or "") for tool in tools}
    assert "tokens_estimate" in described["convert_file"]
    assert "DUNGMARK_ROOTS" in described["convert_file"]
    assert "EPUB" in described["convert_file"]
    assert "JSONL" in described["chunk_markdown"]
    assert "overlap" in described["chunk_markdown"]
    assert "private" in described["convert_url"].lower()
    file_tool = next(tool for tool in tools if tool.name == "convert_file")
    schema = file_tool.input_schema
    assert schema["properties"]["path"]["description"]
    assert "overlap" in schema["properties"]
    assert schema["properties"]["max_chars"]["minimum"] == 0
    chunk_tool = next(tool for tool in tools if tool.name == "chunk_markdown")
    assert "tokens_method" in (chunk_tool.description or "")


def test_tool_error_is_json(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("nope", encoding="utf-8")
    monkeypatch.setenv("DUNGMARK_ROOTS", str(allowed))
    with pytest.raises(ToolError) as exc:
        asyncio.run(build_mcp().call_tool("convert_file", {"path": str(secret)}))
    payload = json.loads(str(exc.value)[str(exc.value).index("{") :])
    assert payload["error"] == "path_forbidden"
    assert "DUNGMARK_ROOTS" in payload["message"]


def test_tool_rejects_bad_overlap() -> None:
    with pytest.raises(ToolError) as exc:
        asyncio.run(build_mcp().call_tool("chunk_markdown", {"markdown": "hello", "max_chars": 200, "overlap": 200}))
    payload = json.loads(str(exc.value)[str(exc.value).index("{") :])
    assert payload["error"] == "invalid_argument"


def test_stdio_server_lists_tools_and_converts(tmp_path: Path) -> None:
    note = tmp_path / "note.txt"
    note.write_text("mcp file body", encoding="utf-8")
    names, text = asyncio.run(_over_stdio(note))
    assert set(names) == EXPECTED
    assert "mcp file body" in text
    assert "tokens_estimate:" in text


async def _over_stdio(note: Path) -> tuple[list[str], str]:
    params = StdioServerParameters(command=sys.executable, args=["-m", "dungmark", "mcp"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = [tool.name for tool in listed.tools]
            result = await session.call_tool("convert_file", {"path": str(note)})
            text = _tool_text(result)
            return names, text


def _tool_text(result: object) -> str:
    chunks = getattr(result, "content", None) or []
    parts: list[str] = []
    for block in chunks:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts)
