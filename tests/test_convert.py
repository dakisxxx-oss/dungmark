"""One test module per concern would be longer than these fixtures. Each converter has a test."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from dungmark.convert import convert, convert_path
from dungmark.errors import ConvertError
from dungmark.tokens import estimate_tokens
from tests.pdfutil import make_pdf


def test_text_and_markdown(tmp_path: Path) -> None:
    path = tmp_path / "note.md"
    path.write_text("# Hello\n\nplain text\n", encoding="utf-8")
    document = convert_path(path)
    assert document.kind == "markdown"
    assert "# Hello" in document.body
    assert "tokens_estimate:" in document.markdown
    assert f"tokens_estimate: {estimate_tokens(document.body)}" in document.markdown


def test_json_records_become_a_table(tmp_path: Path) -> None:
    path = tmp_path / "rows.json"
    path.write_text(json.dumps([{"name": "ada", "n": 1}, {"name": "bev", "n": 2}]), encoding="utf-8")
    document = convert_path(path)
    assert document.kind == "json"
    assert "| name | n |" in document.body
    assert "| ada | 1 |" in document.body


def test_nested_json_stays_fenced(tmp_path: Path) -> None:
    path = tmp_path / "obj.json"
    path.write_text('{"user": {"name": "ada"}}', encoding="utf-8")
    document = convert_path(path)
    assert document.body.startswith("```json")
    assert '"name": "ada"' in document.body


def test_csv_escapes_pipes(tmp_path: Path) -> None:
    path = tmp_path / "sheet.csv"
    path.write_text('item,note\npen,"a|b"\n', encoding="utf-8")
    document = convert_path(path)
    assert "| item | note |" in document.body
    assert "a\\|b" in document.body


def test_tsv(tmp_path: Path) -> None:
    path = tmp_path / "sheet.tsv"
    path.write_text("a\tb\n1\t2\n", encoding="utf-8")
    document = convert_path(path)
    assert "| a | b |" in document.body
    assert "| 1 | 2 |" in document.body


def test_html_drops_script_and_keeps_table(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        """
        <html><head><title>Ignored</title><style>p{color:red}</style></head>
        <body>
          <h1>Hello</h1>
          <p>A <a href="https://example.com">link</a> and <strong>bold</strong>.</p>
          <ul><li>one</li><li>two</li></ul>
          <table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>
          <script>secret()</script>
        </body></html>
        """,
        encoding="utf-8",
    )
    document = convert_path(path)
    assert "# Hello" in document.body
    assert "[link](https://example.com)" in document.body
    assert "**bold**" in document.body
    assert "- one" in document.body
    assert "| A | B |" in document.body
    assert "| 1 | 2 |" in document.body
    assert "secret" not in document.body
    assert "color:red" not in document.body
    assert "Ignored" not in document.body


def test_pdf_page_markers_and_range(tmp_path: Path) -> None:
    path = tmp_path / "doc.pdf"
    path.write_bytes(make_pdf(["Alpha page", "Beta page"]))
    document = convert_path(path)
    assert "## Page 1" in document.body
    assert "Alpha page" in document.body
    assert "## Page 2" in document.body
    assert "Beta page" in document.body
    only_second = convert_path(path, pages="2")
    assert "Alpha page" not in only_second.body
    assert "Beta page" in only_second.body
    assert "## Page 2" in only_second.body


def test_docx_heading_paragraph_and_table(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "note.docx"
    document = Document()
    document.add_heading("Title", level=1)
    document.add_paragraph("Hello world")
    table = document.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "A"
    table.rows[0].cells[1].text = "B"
    table.rows[1].cells[0].text = "1"
    table.rows[1].cells[1].text = "a|b"
    document.save(path)
    result = convert_path(path)
    assert result.body.index("# Title") < result.body.index("Hello world")
    assert result.body.index("Hello world") < result.body.index("| A | B |")
    assert "a\\|b" in result.body


def test_xlsx_sheets_and_range(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "book.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Sales"
    sheet.append(["Item", "Qty"])
    sheet.append(["Pen", 2])
    workbook.create_sheet("Empty")
    workbook.save(path)
    result = convert_path(path)
    assert "## Sheet: Sales" in result.body
    assert "| Item | Qty |" in result.body
    assert "| Pen | 2 |" in result.body
    assert "## Sheet: Empty" in result.body
    assert "(empty)" in result.body
    first = convert_path(path, pages="1")
    assert "Sales" in first.body
    assert "Empty" not in first.body


def test_pptx_slide_notes_and_table(tmp_path: Path) -> None:
    from pptx import Presentation
    from pptx.util import Inches

    path = tmp_path / "deck.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Hello"
    slide.placeholders[1].text = "Body text"
    slide.notes_slide.notes_text_frame.text = "Speaker note"
    blank = presentation.slides.add_slide(presentation.slide_layouts[6])
    table_shape = blank.shapes.add_table(2, 2, Inches(0.5), Inches(0.5), Inches(4), Inches(1))
    table = table_shape.table
    table.cell(0, 0).text = "H"
    table.cell(0, 1).text = "I"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "2"
    presentation.save(path)
    result = convert_path(path)
    assert "## Slide 1" in result.body
    assert "Hello" in result.body
    assert "Body text" in result.body
    assert "### Notes" in result.body
    assert "Speaker note" in result.body
    assert "## Slide 2" in result.body
    assert "| H | I |" in result.body
    second = convert_path(path, pages="2")
    assert "Speaker note" not in second.body
    assert "| H | I |" in second.body


def test_jpeg_size_from_sof_marker() -> None:
    from dungmark.converters.image import _inspect

    data = b"\xff\xd8\xff\xc0" + (11).to_bytes(2, "big") + b"\x08" + (3).to_bytes(2, "big") + (4).to_bytes(2, "big") + b"\x01\x11\x00"
    info = _inspect(data, ".jpg")
    assert info["format"] == "jpeg"
    assert info["width"] == 4
    assert info["height"] == 3


def test_image_metadata_without_ocr(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from dungmark.ocr import OcrUnavailable

    def unavailable(_data: bytes) -> tuple[str, str]:
        raise OcrUnavailable("No OCR engine is available. Install it with: pip install 'dungmark[ocr]'.")

    monkeypatch.setattr("dungmark.converters.image.recognize", unavailable)
    path = tmp_path / "dot.png"
    path.write_bytes(_png(width=2, height=1))
    result = convert_path(path)
    assert result.kind == "image"
    assert "- format: png" in result.body
    assert "- width: 2" in result.body
    assert "- height: 1" in result.body
    assert "dungmark[ocr]" in result.body
    assert "OCR is not part of dungmark 0.1" not in result.body


def test_max_chars_stays_inside_the_budget(tmp_path: Path) -> None:
    path = tmp_path / "long.txt"
    path.write_text("abcdef" * 50, encoding="utf-8")
    result = convert_path(path, max_chars=40)
    assert result.truncated
    assert len(result.body) <= 40
    assert "truncated at 40 characters" in result.body
    assert "truncated: true" in result.markdown


def test_pages_warns_on_text(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("hello", encoding="utf-8")
    result = convert_path(path, pages="1-2")
    assert any("pages applies" in warning for warning in result.warnings)


def test_missing_pdf_extra(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import builtins

    path = tmp_path / "x.pdf"
    path.write_bytes(b"%PDF-1.4\n")
    real_import = builtins.__import__

    def blocked(name: str, *args: object, **kwargs: object) -> object:
        if name == "pypdf" or name.startswith("pypdf."):
            raise ImportError("blocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked)
    monkeypatch.delitem(__import__("sys").modules, "pypdf", raising=False)
    with pytest.raises(ConvertError, match=r"dungmark\[pdf\]"):
        convert_path(path)


def test_unsupported_type(tmp_path: Path) -> None:
    path = tmp_path / "data.bin"
    path.write_bytes(b"\x00\x01not a document")
    with pytest.raises(ConvertError, match="Unsupported"):
        convert(path)


def _png(width: int, height: int) -> bytes:
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes([200]) * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
