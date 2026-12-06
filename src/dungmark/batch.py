"""Convert every supported file in a folder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dungmark.chunk import chunk_markdown, to_jsonl
from dungmark.convert import _BY_SUFFIX, convert_path
from dungmark.errors import ConvertError
from dungmark.tokens import estimate_tokens

_SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".pytest_cache"}


@dataclass
class BatchItem:
    path: str
    status: str
    kind: str = ""
    tokens: int = 0
    chars: int = 0
    output: str = ""
    error: str = ""


def convert_folder(
    root: Path,
    *,
    output_dir: Path | None = None,
    recursive: bool = True,
    max_chars: int = 0,
    pages: str = "",
    chunks: bool = False,
    chunk_size: int = 2000,
    limit: int = 200,
) -> tuple[list[BatchItem], str]:
    """Convert a directory. Unsupported files are skipped, not failed."""
    if not root.is_dir():
        raise ConvertError(f"Not a folder: {root}")
    if limit < 1:
        raise ConvertError("limit must be at least 1.")
    items: list[BatchItem] = []
    for path in _files(root, recursive):
        if len(items) >= limit:
            items.append(BatchItem(path="", status="stopped", error=f"Stopped at {limit} files."))
            break
        suffix = path.suffix.lower()
        if suffix not in _BY_SUFFIX:
            items.append(BatchItem(path=str(path), status="skipped"))
            continue
        try:
            document = convert_path(path, max_chars=max_chars, pages=pages)
        except ConvertError as exc:
            items.append(BatchItem(path=str(path), status="failed", error=str(exc)))
            continue
        output = ""
        if output_dir is not None:
            dest = output_dir / path.relative_to(root).with_suffix(".md")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(document.markdown, encoding="utf-8")
            output = str(dest)
            if chunks:
                records = chunk_markdown(document.body, max_chars=chunk_size)
                dest.with_suffix(".jsonl").write_text(to_jsonl(records), encoding="utf-8")
        items.append(
            BatchItem(
                path=str(path),
                status="ok",
                kind=document.kind,
                tokens=estimate_tokens(document.body),
                chars=len(document.body),
                output=output,
            )
        )
    return items, summary(root, items)


def summary(root: Path, items: list[BatchItem]) -> str:
    converted = [item for item in items if item.status == "ok"]
    failed = [item for item in items if item.status == "failed"]
    skipped = [item for item in items if item.status == "skipped"]
    tokens = sum(item.tokens for item in converted)
    lines = [
        "# dungmark batch",
        "",
        f"- root: {root}",
        f"- converted: {len(converted)}",
        f"- failed: {len(failed)}",
        f"- skipped: {len(skipped)}",
        f"- tokens_estimate: {tokens}",
        "",
        "## files",
        "",
    ]
    for item in items:
        if item.status == "ok":
            where = f" -> {item.output}" if item.output else ""
            lines.append(f"- {item.path} ({item.kind}, {item.tokens} tokens, {item.chars} chars){where}")
        elif item.status == "failed":
            lines.append(f"- {item.path} FAILED: {item.error}")
        elif item.status == "skipped":
            lines.append(f"- {item.path} skipped (unsupported)")
        elif item.status == "stopped":
            lines.append(f"- {item.error}")
    lines.append("")
    return "\n".join(lines)


def _files(root: Path, recursive: bool) -> list[Path]:
    if not recursive:
        return sorted(path for path in root.iterdir() if path.is_file() and not path.name.startswith("."))
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in _SKIP_DIRS and not name.startswith("."))
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            found.append(Path(dirpath) / name)
    return found
