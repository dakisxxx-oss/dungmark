"""DOCX paragraphs, headings, lists, and tables, in document order."""

from __future__ import annotations

from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.tables import markdown_table


def convert_docx(path: Path) -> tuple[str, list[str]]:
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise ConvertError("Office support is optional. Install it with: pip install 'dungmark[office]'") from exc
    try:
        document = Document(str(path))
    except Exception as exc:
        raise ConvertError(f"Could not read {path.name}: {exc}") from exc
    blocks: list[str] = []
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            rendered = _paragraph(Paragraph(child, document))
            if rendered:
                blocks.append(rendered)
        elif child.tag == qn("w:tbl"):
            rendered = _table(Table(child, document))
            if rendered:
                blocks.append(rendered)
    if not blocks:
        return "", ["Document has no text."]
    return "\n\n".join(blocks), []


def _paragraph(paragraph: object) -> str:
    style = ""
    style_obj = getattr(paragraph, "style", None)
    if style_obj is not None and getattr(style_obj, "name", None):
        style = str(style_obj.name)
    text = _runs(paragraph)
    if not text:
        return ""
    if style.startswith("Heading"):
        level = _heading_level(style)
        return f"{'#' * level} {text}"
    if "List" in style:
        return f"- {text}"
    return text


def _runs(paragraph: object) -> str:
    parts: list[str] = []
    for run in getattr(paragraph, "runs", []):
        piece = run.text or ""
        if not piece:
            continue
        if run.bold and run.italic:
            piece = f"***{piece}***"
        elif run.bold:
            piece = f"**{piece}**"
        elif run.italic:
            piece = f"*{piece}*"
        parts.append(piece)
    if parts:
        return "".join(parts).strip()
    return str(getattr(paragraph, "text", "")).strip()


def _heading_level(style: str) -> int:
    tail = style.rsplit(" ", 1)[-1]
    try:
        level = int(tail)
    except ValueError:
        level = 1
    return min(max(level, 1), 6)


def _table(table: object) -> str:
    rows: list[list[str]] = []
    for row in table.rows:
        cells = [" ".join(p.text.strip() for p in cell.paragraphs if p.text.strip()) for cell in row.cells]
        if any(cells):
            rows.append(cells)
    return markdown_table(rows)
