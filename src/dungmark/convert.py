"""Pick a converter from the filename, bytes, or content type."""

from __future__ import annotations

import zipfile
from io import BytesIO
from pathlib import Path

from dungmark.converters.csvdata import convert_csv
from dungmark.converters.docx import convert_docx
from dungmark.converters.epub import convert_epub
from dungmark.converters.html import convert_html
from dungmark.converters.image import convert_image
from dungmark.converters.pdf import convert_pdf
from dungmark.converters.pptx import convert_pptx
from dungmark.converters.text import convert_json, convert_text
from dungmark.converters.xlsx import convert_xlsx
from dungmark.errors import ConvertError
from dungmark.fetch import download, max_bytes
from dungmark.pages import PageRange, parse_pages
from dungmark.paths import ensure_allowed
from dungmark.result import Document, limit_body

_BY_SUFFIX = {
    ".txt": "text",
    ".md": "markdown",
    ".markdown": "markdown",
    ".log": "text",
    ".json": "json",
    ".jsonl": "text",
    ".csv": "csv",
    ".tsv": "csv",
    ".html": "html",
    ".htm": "html",
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".pptx": "pptx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".webp": "image",
    ".bmp": "image",
    ".tif": "image",
    ".tiff": "image",
    ".epub": "epub",
}

_PAGED = {"pdf", "pptx", "xlsx"}


def convert(
    target: str | Path,
    *,
    max_chars: int = 0,
    pages: str = "",
    allow_private: bool = False,
) -> Document:
    """Convert a local path or an http(s) URL."""
    text = str(target)
    if text.startswith(("http://", "https://")):
        return convert_url(text, max_chars=max_chars, pages=pages, allow_private=allow_private)
    return convert_path(Path(text), max_chars=max_chars, pages=pages)


def convert_path(path: Path, *, max_chars: int = 0, pages: str = "") -> Document:
    resolved = ensure_allowed(path)
    if not resolved.exists():
        raise ConvertError(f"No such file: {path}", code="not_found")
    if not resolved.is_file():
        raise ConvertError(f"Not a file: {path}", code="not_a_file")
    _check_size(resolved)
    kind = _BY_SUFFIX.get(resolved.suffix.lower())
    if kind is None:
        kind = _sniff_path(resolved)
    if kind is None:
        raise ConvertError(
            f"Unsupported file type {resolved.suffix or '(no extension)'}: {resolved.name}. "
            "Supported: pdf, docx, xlsx, pptx, epub, html, csv, tsv, json, txt, md, png, jpg, gif, webp.",
            code="unsupported_type",
        )
    return _finish(resolved, kind, source=str(path), max_chars=max_chars, pages=parse_pages(pages))


def convert_url(
    url: str,
    *,
    max_chars: int = 0,
    pages: str = "",
    allow_private: bool = False,
) -> Document:
    path, filename, content_type = download(url, allow_private=allow_private)
    try:
        _check_size(path)
        kind = _BY_SUFFIX.get(Path(filename).suffix.lower())
        if kind is None:
            kind = _sniff_path(path, content_type=content_type)
        if kind is None:
            raise ConvertError(
                f"Could not tell what {url} is. Give it a known extension or content type.",
                code="unsupported_type",
            )
        # Converters key off the suffix. Rename when sniffing disagreed with the URL.
        wanted = _suffix_for(kind, Path(filename).suffix.lower())
        if path.suffix.lower() != wanted:
            renamed = path.with_suffix(wanted)
            path.replace(renamed)
            path = renamed
        return _finish(path, kind, source=url, max_chars=max_chars, pages=parse_pages(pages))
    finally:
        path.unlink(missing_ok=True)


def _finish(path: Path, kind: str, *, source: str, max_chars: int, pages: PageRange | None) -> Document:
    body, warnings = _run(path, kind, pages)
    if pages is not None and kind not in _PAGED:
        warnings.append("pages applies to PDF pages, PPTX slides, and XLSX sheets only.")
    body, truncated = limit_body(body, max_chars)
    return Document(source=source, kind=kind, body=body, warnings=warnings, truncated=truncated)


def _run(path: Path, kind: str, pages: PageRange | None) -> tuple[str, list[str]]:
    if kind in {"text", "markdown"}:
        return convert_text(path)
    if kind == "json":
        return convert_json(path)
    if kind == "csv":
        return convert_csv(path)
    if kind == "html":
        return convert_html(path)
    if kind == "image":
        return convert_image(path)
    if kind == "pdf":
        return convert_pdf(path, pages)
    if kind == "docx":
        return convert_docx(path)
    if kind == "xlsx":
        return convert_xlsx(path, pages)
    if kind == "pptx":
        return convert_pptx(path, pages)
    if kind == "epub":
        return convert_epub(path)
    raise ConvertError(f"No converter for {kind}.", code="unsupported_type")


def _check_size(path: Path) -> None:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ConvertError(f"Could not read {path}: {exc.strerror}", code="convert_failed") from exc
    limit = max_bytes()
    if size > limit:
        raise ConvertError(f"{path.name} is larger than {limit} bytes.", code="too_large")


def _sniff_path(path: Path, content_type: str = "") -> str | None:
    typed = content_type.split(";", 1)[0].strip().lower()
    from_type = {
        "application/pdf": "pdf",
        "text/html": "html",
        "application/xhtml+xml": "html",
        "text/csv": "csv",
        "application/json": "json",
        "text/plain": "text",
        "text/markdown": "markdown",
        "image/png": "image",
        "image/jpeg": "image",
        "image/gif": "image",
        "image/webp": "image",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
        "application/epub+zip": "epub",
    }.get(typed)
    if from_type:
        return from_type
    data = path.read_bytes()[:8192]
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\xff\xd8") or data.startswith((b"GIF87a", b"GIF89a")):
        return "image"
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WEBP":
        return "image"
    if data.startswith(b"PK\x03\x04"):
        return _zip_kind(path.read_bytes())
    head = data.lstrip()[:400].lower()
    if head.startswith((b"<!doctype html", b"<html", b"<head", b"<body")):
        return "html"
    return None


def _zip_kind(data: bytes) -> str | None:
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile:
        return None
    names = archive.namelist()
    if "mimetype" in names:
        try:
            if archive.read("mimetype").strip() == b"application/epub+zip":
                return "epub"
        except KeyError:
            pass
    if "META-INF/container.xml" in names:
        return "epub"
    if any(name.startswith("word/") for name in names):
        return "docx"
    if any(name.startswith("xl/") for name in names):
        return "xlsx"
    if any(name.startswith("ppt/") for name in names):
        return "pptx"
    return None


def _suffix_for(kind: str, current: str) -> str:
    if current in _BY_SUFFIX and _BY_SUFFIX[current] == kind:
        return current
    return {
        "text": ".txt",
        "markdown": ".md",
        "json": ".json",
        "csv": ".csv",
        "html": ".html",
        "pdf": ".pdf",
        "docx": ".docx",
        "xlsx": ".xlsx",
        "pptx": ".pptx",
        "epub": ".epub",
        "image": ".png",
    }.get(kind, current or ".bin")
