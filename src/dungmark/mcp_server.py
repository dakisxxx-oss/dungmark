"""MCP stdio server. Four tools: convert_file, convert_url, convert_folder, chunk_markdown."""

from __future__ import annotations

import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from dungmark.batch import convert_folder as convert_directory
from dungmark.chunk import chunk_markdown as split_markdown
from dungmark.chunk import to_jsonl
from dungmark.convert import convert_path
from dungmark.convert import convert_url as convert_remote
from dungmark.errors import ConvertError
from dungmark.tokens import estimate_tokens
from dungmark.version import __version__

INSTRUCTIONS = (
    "dungmark converts local files and public http(s) URLs into Markdown for language models. "
    "Use convert_file for a path, convert_url for a public URL, convert_folder for a directory summary, "
    "and chunk_markdown to split Markdown into JSONL retrieval chunks. "
    "tokens_estimate is about 4 characters per token, not a model tokenizer. "
    "PDF output has a heading per page, spreadsheets per sheet, and slides per slide. "
    "PDF is the text layer only. Images return metadata, not OCR. "
    "Private and loopback URLs are refused unless allow_private is true."
)


def build_mcp() -> MCPServer:
    mcp = MCPServer("dungmark", instructions=INSTRUCTIONS, version=__version__)

    @mcp.tool(
        name="convert_file",
        description=(
            "Convert a local file to Markdown. Supports PDF (text layer, ## Page N), "
            "DOCX, XLSX, PPTX, HTML, CSV, TSV, JSON, text, Markdown, and images (metadata only). "
            "pages is a 1-based range such as 1-3,5 for PDF pages, PPTX slides, or XLSX sheets. "
            "max_chars 0 means no limit. chunks=true returns JSON with the markdown and the chunk list; "
            "otherwise the result is Markdown with a tokens_estimate in the front matter."
        ),
    )
    def convert_file_tool(
        path: str,
        max_chars: int = 0,
        pages: str = "",
        chunks: bool = False,
        chunk_size: int = 2000,
    ) -> str:
        try:
            document = convert_path(Path(path).expanduser(), max_chars=max_chars, pages=pages)
        except ConvertError as exc:
            raise ToolError(str(exc)) from exc
        if not chunks:
            return document.markdown
        return _with_chunks(document.markdown, document.body, document.kind, document.source, chunk_size)

    @mcp.tool(
        name="convert_url",
        description=(
            "Download a public http(s) URL and convert it the same way as convert_file. "
            "Loopback, link-local, and private addresses are refused unless allow_private is true. "
            "Downloads are capped at 20 MB."
        ),
    )
    def convert_url_tool(
        url: str,
        max_chars: int = 0,
        pages: str = "",
        chunks: bool = False,
        chunk_size: int = 2000,
        allow_private: bool = False,
    ) -> str:
        try:
            document = convert_remote(
                url,
                max_chars=max_chars,
                pages=pages,
                allow_private=allow_private,
            )
        except ConvertError as exc:
            raise ToolError(str(exc)) from exc
        if not chunks:
            return document.markdown
        return _with_chunks(document.markdown, document.body, document.kind, document.source, chunk_size)

    @mcp.tool(
        name="convert_folder",
        description=(
            "Convert the supported files in a folder. Returns a short summary with a token estimate "
            "per file, not every document. Set output_dir to write one .md per file. "
            "Unsupported files are skipped. Failures are listed and do not abort the rest."
        ),
    )
    def convert_folder_tool(
        path: str,
        output_dir: str = "",
        recursive: bool = True,
        max_chars: int = 0,
        pages: str = "",
        limit: int = 200,
    ) -> str:
        try:
            _items, text = convert_directory(
                Path(path).expanduser(),
                output_dir=Path(output_dir).expanduser() if output_dir else None,
                recursive=recursive,
                max_chars=max_chars,
                pages=pages,
                chunks=False,
                limit=limit,
            )
        except ConvertError as exc:
            raise ToolError(str(exc)) from exc
        return text

    @mcp.tool(
        name="chunk_markdown",
        description=(
            "Split Markdown into JSONL retrieval chunks, one JSON object per line "
            "(index, heading, text, chars, tokens). By default chunks follow ATX headings "
            "and then a character size. max_chars is at least 200."
        ),
    )
    def chunk_markdown_tool(markdown: str, max_chars: int = 2000, by_heading: bool = True) -> str:
        try:
            chunks = split_markdown(markdown, max_chars=max_chars, by_heading=by_heading)
        except ConvertError as exc:
            raise ToolError(str(exc)) from exc
        return to_jsonl(chunks)

    return mcp


def serve() -> None:
    """Block on stdio until the client disconnects. Writes no logs to stdout."""
    build_mcp().run(transport="stdio")


def _with_chunks(markdown: str, body: str, kind: str, source: str, chunk_size: int) -> str:
    chunks = split_markdown(body, max_chars=chunk_size)
    payload = {
        "source": source,
        "kind": kind,
        "chars": len(body),
        "tokens_estimate": estimate_tokens(body),
        "markdown": markdown,
        "chunks": chunks,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
