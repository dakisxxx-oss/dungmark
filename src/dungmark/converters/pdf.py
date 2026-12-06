"""PDF text layer, one heading per page. No OCR."""

from __future__ import annotations

from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.pages import PageRange


def convert_pdf(path: Path, pages: PageRange | None) -> tuple[str, list[str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ConvertError("PDF support is optional. Install it with: pip install 'dungmark[pdf]'") from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        message = str(exc).strip() or exc.__class__.__name__
        if "password" in message.lower() or "encrypted" in message.lower():
            raise ConvertError(f"{path.name} is encrypted. Password-protected PDFs are not supported.") from exc
        raise ConvertError(f"Could not read {path.name}: {message}") from exc
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ConvertError(f"{path.name} is encrypted. Password-protected PDFs are not supported.") from exc
    warnings: list[str] = []
    parts: list[str] = []
    saw_text = False
    matched = False
    for number, page in enumerate(reader.pages, start=1):
        if pages is not None and not pages.includes(number):
            continue
        matched = True
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            warnings.append(f"Page {number} could not be read: {exc}")
            text = ""
        text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
        if text:
            saw_text = True
        parts.append(f"## Page {number}\n\n{text}".rstrip())
    if pages is not None and not matched:
        warnings.append("No pages matched the requested range.")
    if matched and not saw_text:
        warnings.append("No text layer found. Scanned pages are not OCR'd in dungmark 0.1.")
    return "\n\n".join(parts).strip(), warnings
