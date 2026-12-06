"""The server registers four tools, and a stdio process lists them."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from dungmark.mcp_server import build_mcp

EXPECTED = {"convert_file", "convert_url", "convert_folder", "chunk_markdown"}


def test_tools_are_registered() -> None:
    tools = asyncio.run(build_mcp().list_tools())
    assert {tool.name for tool in tools} == EXPECTED
    described = {tool.name: (tool.description or "") for tool in tools}
    assert "tokens_estimate" in described["convert_file"]
    assert "JSONL" in described["chunk_markdown"]
    assert "private" in described["convert_url"].lower()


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
