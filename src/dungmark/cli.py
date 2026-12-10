"""``dungmark convert`` and ``dungmark mcp``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dungmark.archive import convert_zip, is_batch_zip
from dungmark.batch import convert_folder
from dungmark.chunk import chunk_markdown, to_jsonl
from dungmark.convert import convert
from dungmark.errors import ConvertError
from dungmark.tokens import count_tokens, estimate_tokens
from dungmark.version import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="dungmark",
        description="Convert files and URLs to Markdown for language models.",
    )
    parser.add_argument("--version", action="version", version=f"dungmark {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    convert_cmd = commands.add_parser("convert", help="Convert a file, folder, or http(s) URL")
    convert_cmd.add_argument("target", help="Path or http(s) URL")
    convert_cmd.add_argument("-o", "--output", help="Markdown file, or a directory when the target is a folder")
    convert_cmd.add_argument("--chunks", action="store_true", help="Also write JSONL chunks for retrieval")
    convert_cmd.add_argument(
        "--chunk-size",
        type=int,
        default=2000,
        help="Max characters per chunk (default 2000, values under 200 are raised to 200)",
    )
    convert_cmd.add_argument(
        "--no-by-heading",
        action="store_true",
        help="Chunk by size only, ignoring headings",
    )
    convert_cmd.add_argument(
        "--by-page",
        action="store_true",
        help="Chunk on Page, Slide, and Sheet headings so a subsection stays with its page",
    )
    convert_cmd.add_argument(
        "--overlap",
        type=int,
        default=0,
        help="Characters copied from the end of one chunk to the start of the next (default 0)",
    )
    convert_cmd.add_argument("--max-chars", type=int, default=0, help="Cut the Markdown body to this many characters")
    convert_cmd.add_argument("--pages", default="", help="PDF pages, PPTX slides, or XLSX sheets, e.g. 1-3,5")
    convert_cmd.add_argument(
        "--allow-private",
        action="store_true",
        help="Allow URLs that resolve to loopback or private addresses",
    )
    convert_cmd.add_argument("--no-recursive", action="store_true", help="Folder mode: do not walk subfolders")
    convert_cmd.add_argument("--limit", type=int, default=200, help="Folder mode: max files to consider")

    commands.add_parser("mcp", help="Run the MCP server on stdio")

    args = parser.parse_args(argv)
    try:
        if args.command == "mcp":
            from dungmark.mcp_server import serve

            serve()
            return 0
        return _convert(args)
    except ConvertError as exc:
        print(f"dungmark: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


def _convert(args: argparse.Namespace) -> int:
    target = args.target
    if target.startswith(("http://", "https://")):
        document = convert(
            target,
            max_chars=args.max_chars,
            pages=args.pages,
            allow_private=args.allow_private,
        )
        _emit(document.markdown, document.body, args, source=target)
        return 0
    path = Path(target)
    batch_zip = path.is_file() and is_batch_zip(path)
    if path.is_dir() or batch_zip:
        output = Path(args.output) if args.output else None
        if output is not None and output.exists() and not output.is_dir():
            raise ConvertError(f"-o must be a directory when converting a folder or zip, not {output}")
        converter = convert_zip if batch_zip else convert_folder
        _items, text = converter(
            path,
            output_dir=output,
            recursive=not args.no_recursive,
            max_chars=args.max_chars,
            pages=args.pages,
            chunks=args.chunks,
            chunk_size=args.chunk_size,
            overlap=args.overlap,
            by_page=args.by_page,
            limit=args.limit,
        )
        print(text, end="")
        return 1 if " FAILED:" in text else 0
    document = convert(path, max_chars=args.max_chars, pages=args.pages)
    _emit(document.markdown, document.body, args, source=str(path))
    return 0


def _emit(markdown: str, body: str, args: argparse.Namespace, *, source: str) -> None:
    chunks = (
        chunk_markdown(
            body,
            max_chars=args.chunk_size,
            by_heading=not args.no_by_heading,
            overlap=args.overlap,
            by_page=args.by_page,
        )
        if args.chunks
        else []
    )
    tokens, method = count_tokens(body)
    print(f"source: {source}", file=sys.stderr)
    print(f"chars: {len(body)}", file=sys.stderr)
    print(f"tokens_estimate: {estimate_tokens(body)}", file=sys.stderr)
    print(f"tokens: {tokens}", file=sys.stderr)
    print(f"tokens_method: {method}", file=sys.stderr)
    if args.chunks and not args.output:
        print(f"chunks: {len(chunks)}", file=sys.stderr)
        sys.stdout.write(to_jsonl(chunks))
        return
    if args.output:
        dest = Path(args.output)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(markdown, encoding="utf-8")
        print(f"wrote: {dest}", file=sys.stderr)
        if args.chunks:
            chunk_path = dest.with_suffix(".jsonl")
            chunk_path.write_text(to_jsonl(chunks), encoding="utf-8")
            print(f"chunks: {len(chunks)} wrote: {chunk_path}", file=sys.stderr)
        return
    sys.stdout.write(markdown)
