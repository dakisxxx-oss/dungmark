"""PPTX slides: text, tables, and speaker notes."""

from __future__ import annotations

from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.pages import PageRange
from dungmark.tables import markdown_table


def convert_pptx(path: Path, pages: PageRange | None) -> tuple[str, list[str]]:
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise ConvertError(
            "Office support is optional. Install it with: pip install 'dungmark[office]'",
            code="missing_extra",
        ) from exc
    try:
        presentation = Presentation(str(path))
    except Exception as exc:
        raise ConvertError(f"Could not read {path.name}: {exc}") from exc
    warnings: list[str] = []
    parts: list[str] = []
    matched = False
    for number, slide in enumerate(presentation.slides, start=1):
        if pages is not None and not pages.includes(number):
            continue
        matched = True
        blocks = [f"## Slide {number}", ""]
        saw = False
        for shape in slide.shapes:
            if getattr(shape, "has_table", False):
                table = _shape_table(shape)
                if table:
                    blocks.append(table)
                    blocks.append("")
                    saw = True
                continue
            if not getattr(shape, "has_text_frame", False):
                continue
            for paragraph in shape.text_frame.paragraphs:
                text = (paragraph.text or "").strip()
                if text:
                    blocks.append(text)
                    saw = True
        notes = _notes(slide)
        if notes:
            blocks.extend(["", "### Notes", "", notes])
            saw = True
        if not saw:
            blocks.append("(empty)")
        parts.append("\n".join(blocks).strip())
    if pages is not None and not matched:
        warnings.append("No slides matched the requested range.")
    return "\n\n".join(parts).strip(), warnings


def _shape_table(shape: object) -> str:
    table = shape.table
    rows: list[list[str]] = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        if any(cells):
            rows.append(cells)
    return markdown_table(rows)


def _notes(slide: object) -> str:
    if not getattr(slide, "has_notes_slide", False):
        return ""
    try:
        frame = slide.notes_slide.notes_text_frame
    except Exception:
        return ""
    return (frame.text or "").strip()
