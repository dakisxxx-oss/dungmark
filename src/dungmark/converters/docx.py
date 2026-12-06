"""DOCX paragraphs, headings, lists, tables, and hyperlinks, in document order."""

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
        raise ConvertError(
            "Office support is optional. Install it with: pip install 'dungmark[office]'",
            code="missing_extra",
        ) from exc
    try:
        document = Document(str(path))
    except Exception as exc:
        raise ConvertError(f"Could not read {path.name}: {exc}", code="convert_failed") from exc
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
    text = _markup(paragraph)
    if not text:
        return ""
    if style.startswith("Heading"):
        level = _heading_level(style)
        return f"{'#' * level} {text}"
    if "List" in style:
        return f"- {text}"
    return text


def _markup(paragraph: object) -> str:
    from docx.oxml.ns import qn

    element = paragraph._p
    parts: list[str] = []
    for child in element.iterchildren():
        if child.tag == qn("w:r"):
            parts.append(_format_run(child))
        elif child.tag == qn("w:hyperlink"):
            parts.append(_format_hyperlink(child, paragraph))
        elif child.tag == qn("w:ins"):
            for sub in child.iterchildren():
                if sub.tag == qn("w:r"):
                    parts.append(_format_run(sub))
                elif sub.tag == qn("w:hyperlink"):
                    parts.append(_format_hyperlink(sub, paragraph))
    text = "".join(parts).strip()
    if text:
        return text
    return str(getattr(paragraph, "text", "") or "").strip()


def _format_hyperlink(node: object, paragraph: object) -> str:
    from docx.oxml.ns import qn

    label = "".join(_format_run(child) for child in node.iterchildren() if child.tag == qn("w:r")).strip()
    url = ""
    rid = node.get(qn("r:id"))
    if rid:
        try:
            url = str(paragraph.part.rels[rid].target_ref)
        except KeyError:
            url = ""
    if not url:
        anchor = node.get(qn("w:anchor"))
        if anchor:
            url = f"#{anchor}"
    if url and label:
        return _markdown_link(label, url)
    return label


def _format_run(run: object) -> str:
    from docx.oxml.ns import qn

    texts: list[str] = []
    for node in run.iter():
        if node.tag == qn("w:t") and node.text:
            texts.append(node.text)
        elif node.tag == qn("w:tab"):
            texts.append(" ")
        elif node.tag == qn("w:br"):
            texts.append(" ")
    piece = "".join(texts)
    if not piece:
        return ""
    bold, italic = _run_marks(run)
    if bold and italic:
        return f"***{piece}***"
    if bold:
        return f"**{piece}**"
    if italic:
        return f"*{piece}*"
    return piece


def _run_marks(run: object) -> tuple[bool, bool]:
    from docx.oxml.ns import qn

    props = run.find(qn("w:rPr"))
    if props is None:
        return False, False
    return _flag(props.find(qn("w:b"))), _flag(props.find(qn("w:i")))


def _flag(element: object) -> bool:
    from docx.oxml.ns import qn

    if element is None:
        return False
    value = element.get(qn("w:val"))
    if value is None:
        return True
    return str(value).lower() not in {"0", "false", "off", "none"}


def _markdown_link(label: str, url: str) -> str:
    safe_label = " ".join(label.replace("[", "\\[").replace("]", "\\]").split())
    safe_url = url.replace(" ", "%20").replace(")", "%29")
    return f"[{safe_label}]({safe_url})"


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
        cells = [_cell_text(cell) for cell in row.cells]
        if any(cells):
            rows.append(cells)
    return markdown_table(rows)


def _cell_text(cell: object) -> str:
    parts = [_markup(paragraph) for paragraph in cell.paragraphs]
    return " ".join(part for part in parts if part)
