"""MCP stdio server. Tools: convert_file, convert_url, convert_folder, convert_archive, chunk_markdown."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from dungmark.batch import convert_folder as convert_directory
from dungmark.chunk import chunk_markdown as split_markdown
from dungmark.chunk import to_jsonl
from dungmark.convert import convert_path
from dungmark.convert import convert_url as convert_remote
from dungmark.errors import ConvertError
from dungmark.fetch import DEFAULT_MAX_BYTES, HARD_MAX_BYTES
from dungmark.tokens import count_tokens, estimate_tokens
from dungmark.version import __version__

INSTRUCTIONS = (
    "dungmark converts local files and public http(s) URLs into Markdown for language models. "
    "Formats: PDF (text layer, ## Page N; empty pages are OCR'd when an OCR engine is installed), "
    "DOCX (headings, lists, tables, hyperlinks), XLSX (cached cell values, formula text when no cache), "
    "PPTX, ODT, RTF, EPUB (spine HTML), HTML (main content, figures, code blocks, tables; nav, footer, and aside dropped), "
    "CSV, TSV, JSON, text, Markdown, email (.eml and Outlook .msg), zip archives of those files, "
    "and images (metadata plus OCR text when an engine is installed). "
    "Use convert_file, convert_url, convert_folder, convert_archive, and chunk_markdown. "
    f"Files and downloads are refused above {DEFAULT_MAX_BYTES} bytes "
    f"unless DUNGMARK_MAX_BYTES sets a lower or higher cap up to {HARD_MAX_BYTES}. "
    "When DUNGMARK_ROOTS is set (path separator between directories), reads and folder output "
    "must stay inside those directories. Symlinks that point outside are refused. "
    "tokens_estimate is about 4 characters per token. tokens uses tiktoken cl100k_base when the "
    "tokens extra is installed and the encoding loads; tokens_method is tiktoken or estimate. "
    "Chunk overlap copies characters from one chunk to the next and must be smaller than the chunk size. "
    "Chunks include a page field when the markdown has Page N or Slide N headings. "
    "Tool failures include a JSON object with error and message. "
    "Private and loopback URLs are refused unless allow_private is true."
)

_READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
_READ_WEB = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=True)
_WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


def build_mcp() -> MCPServer:
    mcp = MCPServer("dungmark", instructions=INSTRUCTIONS, version=__version__)

    @mcp.tool(
        name="convert_file",
        title="Convert a file to Markdown",
        description=(
            "Convert one local file to Markdown. "
            "Supports PDF, DOCX, XLSX, PPTX, ODT, RTF, EPUB, HTML, CSV, TSV, JSON, text, Markdown, "
            "email (.eml, .msg), a .zip of those files, "
            "and PNG, JPEG, GIF, WEBP, BMP, TIFF. "
            "PDF pages with an empty text layer are OCR'd when an OCR engine is installed; "
            "otherwise the result warns that OCR is unavailable. "
            "DOCX hyperlinks become Markdown links. XLSX cells use the cached calculated value "
            "when the file stores one, and the formula text otherwise. "
            "HTML drops nav, footer, and aside, and keeps code fences and tables. "
            f"Files larger than {DEFAULT_MAX_BYTES} bytes are refused "
            "(override with DUNGMARK_MAX_BYTES, max "
            f"{HARD_MAX_BYTES}). "
            "If DUNGMARK_ROOTS is set, the path must resolve inside one of those directories. "
            "pages is a 1-based range such as 1-3,5 for PDF pages, PPTX slides, or XLSX sheets. "
            "max_chars 0 means no cut. chunks=true returns JSON with the markdown and the chunk list. "
            "The front matter includes tokens_estimate and tokens_method (tiktoken or estimate). "
            "Email and ODT add title when the file has one. "
            "A .zip returns the batch summary, not one document per member."
        ),
        annotations=_READ,
        structured_output=False,
    )
    def convert_file_tool(
        path: Annotated[
            str,
            Field(description="File path. Relative paths use the server working directory. Honors DUNGMARK_ROOTS."),
        ],
        max_chars: Annotated[
            int,
            Field(ge=0, description="Maximum characters of the Markdown body. 0 means no limit."),
        ] = 0,
        pages: Annotated[
            str,
            Field(description="1-based PDF pages, PPTX slides, or XLSX sheets, such as 1-3,5. Empty means all."),
        ] = "",
        chunks: Annotated[
            bool,
            Field(description="When true, return JSON with the markdown and the chunk list instead of Markdown."),
        ] = False,
        chunk_size: Annotated[
            int,
            Field(
                ge=1,
                le=200_000,
                description="Maximum characters per chunk. Values under 200 are raised to 200.",
            ),
        ] = 2000,
        overlap: Annotated[
            int,
            Field(
                ge=0,
                le=200_000,
                description="Characters copied onto the next chunk. Must be smaller than chunk_size. 0 disables overlap.",
            ),
        ] = 0,
        by_page: Annotated[
            bool,
            Field(description="When chunks is true, split on Page, Slide, and Sheet headings instead of every heading."),
        ] = False,
    ) -> str:
        try:
            document = convert_path(Path(path).expanduser(), max_chars=max_chars, pages=pages)
            if not chunks:
                return document.markdown
            return _with_chunks(
                document.markdown,
                document.body,
                document.kind,
                document.source,
                chunk_size,
                overlap,
                by_page=by_page,
            )
        except ConvertError as exc:
            raise _tool_error(exc) from exc

    @mcp.tool(
        name="convert_url",
        title="Convert a URL to Markdown",
        description=(
            "Download a public http(s) URL and convert it the same way as convert_file. "
            "Loopback, link-local, and private addresses are refused unless allow_private is true. "
            f"Downloads are capped at {DEFAULT_MAX_BYTES} bytes "
            f"(DUNGMARK_MAX_BYTES can set another cap up to {HARD_MAX_BYTES}). "
            "Redirects are checked one hop at a time so a public URL cannot bounce to a private address."
        ),
        annotations=_READ_WEB,
        structured_output=False,
    )
    def convert_url_tool(
        url: Annotated[str, Field(description="http or https URL. Private and loopback hosts are refused by default.")],
        max_chars: Annotated[
            int,
            Field(ge=0, description="Maximum characters of the Markdown body. 0 means no limit."),
        ] = 0,
        pages: Annotated[
            str,
            Field(description="1-based PDF pages, PPTX slides, or XLSX sheets, such as 1-3,5. Empty means all."),
        ] = "",
        chunks: Annotated[
            bool,
            Field(description="When true, return JSON with the markdown and the chunk list instead of Markdown."),
        ] = False,
        chunk_size: Annotated[
            int,
            Field(ge=1, le=200_000, description="Maximum characters per chunk. Values under 200 are raised to 200."),
        ] = 2000,
        overlap: Annotated[
            int,
            Field(ge=0, le=200_000, description="Characters copied onto the next chunk. 0 disables overlap."),
        ] = 0,
        allow_private: Annotated[
            bool,
            Field(description="Allow URLs that resolve to loopback, link-local, or private addresses."),
        ] = False,
        by_page: Annotated[
            bool,
            Field(description="When chunks is true, split on Page, Slide, and Sheet headings instead of every heading."),
        ] = False,
    ) -> str:
        try:
            document = convert_remote(
                url,
                max_chars=max_chars,
                pages=pages,
                allow_private=allow_private,
            )
            if not chunks:
                return document.markdown
            return _with_chunks(
                document.markdown,
                document.body,
                document.kind,
                document.source,
                chunk_size,
                overlap,
                by_page=by_page,
            )
        except ConvertError as exc:
            raise _tool_error(exc) from exc

    @mcp.tool(
        name="convert_folder",
        title="Convert a folder to Markdown",
        description=(
            "Convert the supported files in a folder. Returns a short summary with a token count "
            "per file, not every document. Set output_dir to write one .md per file. "
            "Unsupported files are skipped. Failures are listed and do not abort the rest. "
            "Both the folder and output_dir must stay inside DUNGMARK_ROOTS when that variable is set. "
            f"Each file is still subject to the {DEFAULT_MAX_BYTES}-byte cap."
        ),
        annotations=_WRITE,
        structured_output=False,
    )
    def convert_folder_tool(
        path: Annotated[str, Field(description="Folder path. Honors DUNGMARK_ROOTS.")],
        output_dir: Annotated[
            str,
            Field(description="Directory for .md files. Empty returns a summary only. Must stay inside DUNGMARK_ROOTS."),
        ] = "",
        recursive: Annotated[bool, Field(description="Walk subfolders. Dot-directories and .git are skipped.")] = True,
        max_chars: Annotated[int, Field(ge=0, description="Maximum characters of each Markdown body. 0 means no limit.")] = 0,
        pages: Annotated[str, Field(description="Page, slide, or sheet range applied to every file.")] = "",
        limit: Annotated[int, Field(ge=1, le=10_000, description="Maximum files to consider. Default 200.")] = 200,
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
            raise _tool_error(exc) from exc
        return text

    @mcp.tool(
        name="convert_archive",
        title="Convert a zip archive to Markdown",
        description=(
            "Convert the supported files inside a .zip. Returns a short summary with a token count "
            "per file, not every document. Set output_dir to write one .md per file. "
            "A zip that is really a DOCX, XLSX, PPTX, ODT, or EPUB is converted as that one document "
            "when you use convert_file; this tool is for a zip of separate files. "
            "Members that would extract outside the archive are refused. Symlinks and encrypted members "
            "are listed as failures. The uncompressed total cannot exceed 100 MiB, and each file still "
            f"has the {DEFAULT_MAX_BYTES}-byte cap. "
            "The zip path and output_dir must stay inside DUNGMARK_ROOTS when that variable is set."
        ),
        annotations=_WRITE,
        structured_output=False,
    )
    def convert_archive_tool(
        path: Annotated[str, Field(description="Path to a .zip of documents. Honors DUNGMARK_ROOTS.")],
        output_dir: Annotated[
            str,
            Field(description="Directory for .md files. Empty returns a summary only. Must stay inside DUNGMARK_ROOTS."),
        ] = "",
        max_chars: Annotated[int, Field(ge=0, description="Maximum characters of each Markdown body. 0 means no limit.")] = 0,
        pages: Annotated[str, Field(description="Page, slide, or sheet range applied to every file in the zip.")] = "",
        limit: Annotated[int, Field(ge=1, le=10_000, description="Maximum files to extract. Default 200.")] = 200,
    ) -> str:
        from dungmark.archive import convert_zip

        try:
            _items, text = convert_zip(
                Path(path).expanduser(),
                output_dir=Path(output_dir).expanduser() if output_dir else None,
                max_chars=max_chars,
                pages=pages,
                limit=limit,
            )
        except ConvertError as exc:
            raise _tool_error(exc) from exc
        return text

    @mcp.tool(
        name="chunk_markdown",
        title="Chunk Markdown for retrieval",
        description=(
            "Split Markdown into JSONL retrieval chunks, one JSON object per line "
            "(index, heading, page, text, chars, tokens, tokens_method). "
            "page is the Page N or Slide N heading in force for that chunk, or null. "
            "By default chunks follow ATX headings and then a character size. "
            "by_page splits only on Page, Slide, and Sheet headings so a subsection stays with its page. "
            "max_chars is at least 200. overlap copies that many characters from the end of "
            "one chunk to the start of the next and must be smaller than max_chars. "
            "tokens uses tiktoken cl100k_base when that package is installed; otherwise it is the "
            "4-character estimate. tokens_method says which."
        ),
        annotations=_READ,
        structured_output=False,
    )
    def chunk_markdown_tool(
        markdown: Annotated[str, Field(description="Markdown text to split. Front matter is included if you pass it.")],
        max_chars: Annotated[
            int,
            Field(ge=1, le=200_000, description="Maximum characters per chunk. Values under 200 are raised to 200."),
        ] = 2000,
        by_heading: Annotated[bool, Field(description="Start a new section at each ATX heading.")] = True,
        overlap: Annotated[
            int,
            Field(ge=0, le=200_000, description="Characters shared with the next chunk. 0 disables overlap."),
        ] = 0,
        by_page: Annotated[
            bool,
            Field(
                description="Split only on Page, Slide, and Sheet headings. Subsections stay in the page chunk."
            ),
        ] = False,
    ) -> str:
        try:
            chunks = split_markdown(
                markdown,
                max_chars=max_chars,
                by_heading=by_heading,
                overlap=overlap,
                by_page=by_page,
            )
        except ConvertError as exc:
            raise _tool_error(exc) from exc
        return to_jsonl(chunks)

    return mcp


def serve() -> None:
    """Block on stdio until the client disconnects. Writes no logs to stdout."""
    build_mcp().run(transport="stdio")


def _tool_error(exc: ConvertError) -> ToolError:
    payload = json.dumps({"error": exc.code, "message": str(exc)}, ensure_ascii=False)
    return ToolError(payload)


def _with_chunks(
    markdown: str,
    body: str,
    kind: str,
    source: str,
    chunk_size: int,
    overlap: int,
    *,
    by_page: bool = False,
) -> str:
    chunks = split_markdown(body, max_chars=chunk_size, overlap=overlap, by_page=by_page)
    tokens, method = count_tokens(body)
    payload = {
        "source": source,
        "kind": kind,
        "chars": len(body),
        "tokens_estimate": estimate_tokens(body),
        "tokens": tokens,
        "tokens_method": method,
        "markdown": markdown,
        "chunks": chunks,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
