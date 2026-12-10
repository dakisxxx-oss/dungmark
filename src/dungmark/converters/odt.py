"""ODT (OpenDocument Text) to Markdown with the standard library.

Reads ``content.xml`` and ``meta.xml`` from the zip. Headings, paragraphs,
lists, links, and tables are kept. Pictures are not extracted.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree import ElementTree

from dungmark.errors import ConvertError
from dungmark.fetch import max_bytes
from dungmark.tables import markdown_table

_XLINK = "{http://www.w3.org/1999/xlink}href"


def convert_odt(path: Path) -> tuple[str, list[str], str]:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ConvertError(f"{path.name} is not a valid ODT package.", code="convert_failed") from exc
    warnings: list[str] = []
    try:
        names = set(archive.namelist())
        if "content.xml" not in names:
            raise ConvertError(f"{path.name} has no content.xml. It is not an ODT text document.", code="convert_failed")
        _guard_size(archive.getinfo("content.xml"), "content.xml")
        try:
            root = ElementTree.fromstring(archive.read("content.xml"))
        except ElementTree.ParseError as exc:
            raise ConvertError(f"{path.name} content.xml is not valid XML.", code="convert_failed") from exc
        title = _title(archive, names)
    finally:
        archive.close()
    body_node = _find(root, "text")
    blocks = _blocks(body_node) if body_node is not None else []
    if title and not (blocks and blocks[0].lstrip("#").strip() == title):
        blocks.insert(0, f"# {title}")
    if not blocks:
        warnings.append("ODT document has no text.")
    return "\n\n".join(blocks).strip(), warnings, title


def _guard_size(info: zipfile.ZipInfo, label: str) -> None:
    limit = max_bytes()
    if info.file_size > limit:
        raise ConvertError(f"ODT {label} is larger than {limit} bytes.", code="too_large")


def _title(archive: zipfile.ZipFile, names: set[str]) -> str:
    if "meta.xml" not in names:
        return ""
    info = archive.getinfo("meta.xml")
    if info.file_size > max_bytes():
        return ""
    try:
        root = ElementTree.fromstring(archive.read("meta.xml"))
    except ElementTree.ParseError:
        return ""
    for element in root.iter():
        if _local(element.tag) == "title" and (element.text or "").strip():
            return " ".join((element.text or "").split())
    return ""


def _find(node: ElementTree.Element, name: str) -> ElementTree.Element | None:
    for element in node.iter():
        if _local(element.tag) == name:
            return element
    return None


def _blocks(node: ElementTree.Element) -> list[str]:
    blocks: list[str] = []
    for child in list(node):
        name = _local(child.tag)
        if name == "h":
            level = _outline(child)
            text = _inline(child)
            if text:
                blocks.append(f"{'#' * level} {text}")
        elif name == "p":
            text = _inline(child)
            if text:
                blocks.append(text)
        elif name == "list":
            rendered = _list(child)
            if rendered:
                blocks.append(rendered)
        elif name == "table":
            rendered = _table(child)
            if rendered:
                blocks.append(rendered)
        elif name in {"section", "text-box", "span"}:
            blocks.extend(_blocks(child))
    return blocks


def _list(node: ElementTree.Element, depth: int = 0) -> str:
    items: list[str] = []
    for child in list(node):
        if _local(child.tag) != "list-item":
            continue
        pieces: list[str] = []
        nested = ""
        for part in list(child):
            name = _local(part.tag)
            if name == "list":
                nested = _list(part, depth + 1)
            elif name in {"p", "h"}:
                text = _inline(part)
                if text:
                    pieces.append(text)
        text = " ".join(pieces).strip()
        if not text and not nested:
            continue
        pad = "  " * depth
        if text:
            items.append(f"{pad}- {text}")
        if nested:
            items.append(nested)
    return "\n".join(items)


def _table(node: ElementTree.Element) -> str:
    rows: list[list[str]] = []
    for child in list(node):
        if _local(child.tag) not in {"table-row", "table-header-rows"}:
            continue
        row_nodes = [child] if _local(child.tag) == "table-row" else list(child)
        for row_node in row_nodes:
            if _local(row_node.tag) != "table-row":
                continue
            cells: list[str] = []
            for cell in list(row_node):
                cell_name = _local(cell.tag)
                if cell_name == "covered-table-cell":
                    continue
                if cell_name != "table-cell":
                    continue
                parts = [_inline(paragraph) for paragraph in list(cell) if _local(paragraph.tag) in {"p", "h"}]
                if not parts:
                    parts = [_inline(cell)]
                value = " ".join(part for part in parts if part).strip()
                cells.extend([value] * _span(cell))
            if any(cells):
                rows.append(cells)
    return markdown_table(rows)


def _inline(node: ElementTree.Element) -> str:
    parts: list[str] = []
    if node.text:
        parts.append(node.text)
    for child in list(node):
        name = _local(child.tag)
        if name == "line-break":
            parts.append("\n")
        elif name == "tab":
            parts.append(" ")
        elif name == "s":
            try:
                count = int(child.attrib.get(_attr(child, "c"), "1"))
            except ValueError:
                count = 1
            parts.append(" " * max(1, min(count, 40)))
        elif name == "a":
            label = _inline(child)
            href = child.attrib.get(_XLINK, "").strip()
            if href and label:
                parts.append(f"[{label}]({href})")
            else:
                parts.append(label or href)
        elif name == "span":
            parts.append(_inline(child))
        else:
            parts.append(_inline(child))
        if child.tail:
            parts.append(child.tail)
    return " ".join("".join(parts).replace("\n", " ").split())


def _outline(node: ElementTree.Element) -> int:
    raw = node.attrib.get(_attr(node, "outline-level"), "1")
    try:
        level = int(raw)
    except ValueError:
        level = 1
    return min(max(level, 1), 6)


def _span(node: ElementTree.Element) -> int:
    raw = node.attrib.get(_attr(node, "number-columns-spanned"), "1")
    try:
        value = int(raw)
    except ValueError:
        return 1
    return min(max(value, 1), 20)


def _attr(node: ElementTree.Element, local: str) -> str:
    for key in node.attrib:
        if key == local or key.endswith("}" + local):
            return key
    return local


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
