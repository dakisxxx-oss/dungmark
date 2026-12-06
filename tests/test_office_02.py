"""DOCX hyperlinks and XLSX cached formula values."""

from __future__ import annotations

import re
import zipfile
from io import BytesIO
from pathlib import Path

from dungmark.convert import convert_path


def test_docx_hyperlink_and_bold(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "note.docx"
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("See ")
    _add_hyperlink(paragraph, "Example", "https://example.com/a")
    paragraph.add_run(" today")
    bold = document.add_paragraph()
    run = bold.add_run("Bold")
    run.bold = True
    document.save(path)

    result = convert_path(path)
    assert "See [Example](https://example.com/a) today" in result.body
    assert "**Bold**" in result.body


def test_xlsx_uses_cached_value_and_falls_back_to_formula(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "book.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Calc"
    sheet["A1"] = 1
    sheet["B1"] = "=A1+1"
    workbook.save(path)

    uncached = convert_path(path)
    assert "=A1+1" in uncached.body
    assert any("cached value" in warning for warning in uncached.warnings)

    _inject_cached_value(path, "B1", "2")
    cached = convert_path(path)
    assert "| 1 | 2 |" in cached.body
    assert "=A1+1" not in cached.body
    assert not any("cached value" in warning for warning in cached.warnings)


def _add_hyperlink(paragraph: object, text: str, url: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    part = paragraph.part
    rel_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    node = OxmlElement("w:t")
    node.text = text
    run.append(node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _inject_cached_value(path: Path, cell_ref: str, value: str) -> None:
    source = zipfile.ZipFile(path)
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as dest:
        for info in source.infolist():
            blob = source.read(info.filename)
            if info.filename.startswith("xl/worksheets/sheet"):
                text = blob.decode("utf-8")
                pattern = re.compile(rf'(<c r="{cell_ref}"[^>]*>)(.*?)(</c>)', re.DOTALL)
                match = pattern.search(text)
                assert match is not None
                inner = match.group(2)
                if "<v>" in inner:
                    inner = re.sub(r"<v>.*?</v>", f"<v>{value}</v>", inner, count=1)
                else:
                    inner = inner + f"<v>{value}</v>"
                text = text[: match.start()] + match.group(1) + inner + match.group(3) + text[match.end() :]
                blob = text.encode("utf-8")
            dest.writestr(info, blob)
    source.close()
    path.write_bytes(buffer.getvalue())
