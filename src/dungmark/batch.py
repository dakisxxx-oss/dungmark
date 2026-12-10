"""Convert every supported file in a folder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dungmark.chunk import chunk_markdown, to_jsonl
from dungmark.convert import _BY_SUFFIX, _convert_resolved, convert_path
from dungmark.errors import ConvertError
from dungmark.paths import ensure_allowed
from dungmark.tokens import count_tokens

_SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".pytest_cache"}


@dataclass
class BatchItem:
    path: str
    status: str
    kind: str = ""
    tokens: int = 0
    token_method: str = ""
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
    overlap: int = 0,
    by_page: bool = False,
    limit: int = 200,
    trusted_root: bool = False,
    label: str = "",
) -> tuple[list[BatchItem], str]:
    """Convert a directory. Unsupported files are skipped, not failed.

    ``trusted_root`` is for a temp tree extracted from a zip the caller already
    checked. Output paths are still confined to ``DUNGMARK_ROOTS``.
    """
    if trusted_root:
        root = root.resolve()
    else:
        root = ensure_allowed(root)
    if output_dir is not None:
        output_dir = ensure_allowed(output_dir, write=True)
    if not root.is_dir():
        raise ConvertError(f"Not a folder: {root}", code="not_a_folder")
    if limit < 1:
        raise ConvertError("limit must be at least 1.", code="invalid_argument")
    if chunks:
        chunk_markdown("", max_chars=chunk_size, overlap=overlap, by_page=by_page)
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
            if trusted_root:
                document = _convert_resolved(path, source=str(path), max_chars=max_chars, pages=pages)
            else:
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
                records = chunk_markdown(
                    document.body,
                    max_chars=chunk_size,
                    overlap=overlap,
                    by_page=by_page,
                )
                dest.with_suffix(".jsonl").write_text(to_jsonl(records), encoding="utf-8")
        tokens, method = count_tokens(document.body)
        items.append(
            BatchItem(
                path=str(path),
                status="ok",
                kind=document.kind,
                tokens=tokens,
                token_method=method,
                chars=len(document.body),
                output=output,
            )
        )
    shown = Path(label) if label else root
    return items, summary(shown, items)


def summary(root: Path, items: list[BatchItem]) -> str:
    converted = [item for item in items if item.status == "ok"]
    failed = [item for item in items if item.status == "failed"]
    skipped = [item for item in items if item.status == "skipped"]
    tokens = sum(item.tokens for item in converted)
    estimate_total = sum(_estimate_chars(item.chars) for item in converted)
    methods = {item.token_method for item in converted if item.token_method}
    method = methods.pop() if len(methods) == 1 else ("mixed" if methods else "estimate")
    lines = [
        "# dungmark batch",
        "",
        f"- root: {root}",
        f"- converted: {len(converted)}",
        f"- failed: {len(failed)}",
        f"- skipped: {len(skipped)}",
        f"- tokens_estimate: {estimate_total}",
        f"- tokens: {tokens}",
        f"- tokens_method: {method}",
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


def _estimate_chars(chars: int) -> int:
    if chars <= 0:
        return 0
    return max(1, (chars + 3) // 4)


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
