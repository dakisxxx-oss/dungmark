"""ODT, RTF, email, zip archives, HTML captions, and page-aware chunks."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from dungmark.chunk import chunk_markdown
from dungmark.cli import main
from dungmark.convert import convert_path
from dungmark.errors import ConvertError


def test_rtf_heading_styles_unicode_title_and_table(tmp_path: Path) -> None:
    path = tmp_path / "note.rtf"
    path.write_bytes(
        (
            r"{\rtf1\ansi\ansicpg1252\uc1"
            r"{\fonttbl{\f0 Arial;}}"
            r"{\info{\title My Note}{\author Ada}}"
            r"\pard\outlinelevel0 Title\par"
            r"\pard Caf\'e9 and \u9731?\par"
            r"\pard \b bold\b0  and \i italic\i0.\par"
            r"\trowd\cellx1000\cellx2000\pard\intbl One\cell\pard\intbl Two\cell\row"
            r"\pard\intbl 1\cell\pard\intbl 2\cell\row"
            r"\pard After\par}"
        ).encode("latin-1")
    )
    document = convert_path(path)
    assert document.kind == "rtf"
    assert document.title == "My Note"
    assert 'title: "My Note"' in document.markdown
    assert "# Title" in document.body
    assert "Café" in document.body
    assert "\u2603" in document.body
    assert "**bold** and *italic*." in document.body
    assert "| One | Two |" in document.body
    assert "| 1 | 2 |" in document.body
    assert "After" in document.body
    assert "Arial" not in document.body
    assert "HYPERLINK" not in document.body


def test_rtf_rejects_a_file_that_is_not_rtf(tmp_path: Path) -> None:
    path = tmp_path / "note.rtf"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(ConvertError, match="not an RTF") as exc:
        convert_path(path)
    assert exc.value.code == "convert_failed"


def test_rtf_without_extension_is_sniffed(tmp_path: Path) -> None:
    path = tmp_path / "note.bin"
    path.write_text(r"{\rtf1\ansi\pard Sniffed paragraph\par}", encoding="ascii")
    document = convert_path(path)
    assert document.kind == "rtf"
    assert "Sniffed paragraph" in document.body


def test_odt_structure_link_table_and_title(tmp_path: Path) -> None:
    path = tmp_path / "note.odt"
    _write_odt(path)
    document = convert_path(path)
    assert document.kind == "odt"
    assert document.title == "Garden Notes"
    assert 'title: "Garden Notes"' in document.markdown
    assert document.body.startswith("# Garden Notes")
    assert "## Beds" in document.body
    assert "[docs](https://example.com/odt)" in document.body
    assert "- Basil" in document.body
    assert "| Crop | Days |" in document.body
    assert "| Bean | 60 |" in document.body


def test_eml_prefers_plain_lists_attachments_and_decodes_subject(tmp_path: Path) -> None:
    path = tmp_path / "note.eml"
    path.write_bytes(
        b"Subject: =?utf-8?q?Caf=C3=A9?=\r\n"
        b"From: Ada <ada@example.com>\r\n"
        b"To: Bo <bo@example.com>\r\n"
        b"Date: Tue, 1 Dec 2026 12:00:00 +0000\r\n"
        b"MIME-Version: 1.0\r\n"
        b'Content-Type: multipart/mixed; boundary="b"\r\n'
        b"\r\n"
        b"--b\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n"
        b"\r\n"
        b"Plain body wins.\r\n"
        b"--b\r\n"
        b"Content-Type: text/html; charset=utf-8\r\n"
        b"\r\n"
        b"<p>HTML should not replace the plain part.</p>\r\n"
        b"--b\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n"
        b"Content-Disposition: attachment; filename=notes.txt\r\n"
        b"\r\n"
        b"secret attachment bytes\r\n"
        b"--b--\r\n"
    )
    document = convert_path(path)
    assert document.kind == "eml"
    assert document.title == "Café"
    assert "Plain body wins." in document.body
    assert "HTML should not replace" not in document.body
    assert "secret attachment bytes" not in document.body
    assert "Ada <ada@example.com>" in document.body
    assert "notes.txt" in document.body
    assert "title:" in document.markdown


def test_eml_html_only_uses_the_html_converter(tmp_path: Path) -> None:
    path = tmp_path / "page.eml"
    path.write_text(
        "Subject: Page\nFrom: Ada <ada@example.com>\n"
        "Content-Type: text/html; charset=utf-8\n\n"
        "<html><body><nav>skip</nav><h1>Posted</h1><p>Body</p></body></html>\n",
        encoding="utf-8",
    )
    document = convert_path(path)
    assert "# Posted" in document.body
    assert "Body" in document.body
    assert "skip" not in document.body


def test_msg_reads_unicode_properties(tmp_path: Path) -> None:
    path = tmp_path / "note.msg"
    path.write_bytes(_compound_message(subject="Hello", body="From Outlook"))
    document = convert_path(path)
    assert document.kind == "msg"
    assert document.title == "Hello"
    assert "From Outlook" in document.body
    assert "- Subject: Hello" in document.body


def test_msg_rejects_a_file_without_the_compound_header(tmp_path: Path) -> None:
    path = tmp_path / "note.msg"
    path.write_bytes(b"not a compound file")
    with pytest.raises(ConvertError, match="compound-file header") as exc:
        convert_path(path)
    assert exc.value.code == "convert_failed"


def test_html_figure_caption_block_image_and_spans(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        """
        <body>
          <img alt="Logo" src="logo.png">
          <figure>
            <img alt="A cat" src="cat.png">
            <figcaption>The cat</figcaption>
          </figure>
          <table>
            <tr><th colspan="2">Pair</th><th>C</th></tr>
            <tr><td rowspan="2">A</td><td>B</td><td>C</td></tr>
            <tr><td>D</td><td>E</td></tr>
          </table>
        </body>
        """,
        encoding="utf-8",
    )
    document = convert_path(path)
    assert "![Logo](logo.png)" in document.body
    assert "![A cat](cat.png)" in document.body
    assert "*The cat*" in document.body
    assert "| Pair | Pair | C |" in document.body
    assert "| A | B | C |" in document.body
    assert "| A | D | E |" in document.body


def test_csv_keeps_a_quoted_newline_in_one_cell(tmp_path: Path) -> None:
    path = tmp_path / "rows.csv"
    path.write_text('name,note\nada,"line one\nline two"\n', encoding="utf-8")
    document = convert_path(path)
    assert "| ada | line one line two |" in document.body
    assert document.body.count("\n") == 2


def test_chunks_carry_the_page_and_by_page_keeps_subsections() -> None:
    text = "## Page 1\n\nintro\n\n### Detail\n\nstay here\n\n## Page 2\n\nend\n"
    chunks = chunk_markdown(text, max_chars=500)
    assert [chunk["heading"] for chunk in chunks] == ["Page 1", "Detail", "Page 2"]
    assert [chunk["page"] for chunk in chunks] == [1, 1, 2]
    paged = chunk_markdown(text, max_chars=500, by_page=True)
    assert len(paged) == 2
    assert paged[0]["page"] == 1
    assert "Detail" in str(paged[0]["text"])
    assert "stay here" in str(paged[0]["text"])
    assert paged[1]["page"] == 2
    row = json.loads(json.dumps(paged[1]))
    assert row["page"] == 2


def test_zip_batch_writes_files_and_refuses_zip_slip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    archive = tmp_path / "inbox.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("a.txt", "hello zip")
        bundle.writestr("sub/c.md", "# Nested\n")
    output = tmp_path / "out"
    assert main(["convert", str(archive), "-o", str(output)]) == 0
    assert "hello zip" in (output / "a.md").read_text(encoding="utf-8")
    assert (output / "sub" / "c.md").is_file()
    summary = capsys.readouterr().out
    assert "converted: 2" in summary
    assert str(archive) in summary

    slipped = tmp_path / "bad.zip"
    with zipfile.ZipFile(slipped, "w") as bundle:
        bundle.writestr("../evil.txt", "nope")
    with pytest.raises(ConvertError, match="escapes the archive") as exc:
        convert_path(slipped)
    assert exc.value.code == "invalid_argument"
    assert not (tmp_path / "evil.txt").exists()


def test_docx_named_zip_stays_a_document(tmp_path: Path) -> None:
    from docx import Document

    real = tmp_path / "note.docx"
    document = Document()
    document.add_paragraph("Inside the package")
    document.save(real)
    renamed = tmp_path / "note.zip"
    renamed.write_bytes(real.read_bytes())
    converted = convert_path(renamed)
    assert converted.kind == "docx"
    assert "Inside the package" in converted.body


def _write_odt(path: Path) -> None:
    content = """<?xml version="1.0" encoding="UTF-8"?>
    <office:document-content
      xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
      xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
      xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
      xmlns:xlink="http://www.w3.org/1999/xlink">
      <office:body>
        <office:text>
          <text:h text:outline-level="2">Beds</text:h>
          <text:p>See <text:a xlink:href="https://example.com/odt">docs</text:a> today.</text:p>
          <text:list>
            <text:list-item><text:p>Basil</text:p></text:list-item>
          </text:list>
          <table:table>
            <table:table-row>
              <table:table-cell><text:p>Crop</text:p></table:table-cell>
              <table:table-cell><text:p>Days</text:p></table:table-cell>
            </table:table-row>
            <table:table-row>
              <table:table-cell table:number-columns-spanned="1"><text:p>Bean</text:p></table:table-cell>
              <table:table-cell><text:p>60</text:p></table:table-cell>
            </table:table-row>
          </table:table>
        </office:text>
      </office:body>
    </office:document-content>
    """
    meta = """<?xml version="1.0" encoding="UTF-8"?>
    <office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
      xmlns:dc="http://purl.org/dc/elements/1.1/">
      <office:meta><dc:title>Garden Notes</dc:title></office:meta>
    </office:document-meta>
    """
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", content)
        archive.writestr("meta.xml", meta)


def _compound_message(*, subject: str, body: str) -> bytes:
    """A tiny MS-CFB v3 file with two Outlook unicode property streams."""
    sector = 512
    subject_bytes = subject.encode("utf-16le")
    body_bytes = body.encode("utf-16le")
    mini = bytearray(128)
    mini[: len(subject_bytes)] = subject_bytes
    mini[64 : 64 + len(body_bytes)] = body_bytes

    fat = bytearray(sector)
    for index in range(sector // 4):
        _put32(fat, index * 4, 0xFFFFFFFF)
    _put32(fat, 0, 0xFFFFFFFD)  # FAT sector
    _put32(fat, 4, 0xFFFFFFFE)  # directory
    _put32(fat, 8, 0xFFFFFFFE)  # mini FAT
    _put32(fat, 12, 0xFFFFFFFE)  # mini stream

    mini_fat = bytearray(sector)
    for index in range(sector // 4):
        _put32(mini_fat, index * 4, 0xFFFFFFFF)
    _put32(mini_fat, 0, 0xFFFFFFFE)
    _put32(mini_fat, 4, 0xFFFFFFFE)

    directory = bytearray(sector)
    _dir(directory, 0, "Root Entry", obj_type=5, child=1, start=3, size=len(mini))
    _dir(
        directory,
        1,
        "__substg1.0_0037001F",
        obj_type=2,
        right=2,
        start=0,
        size=len(subject_bytes),
    )
    _dir(directory, 2, "__substg1.0_1000001F", obj_type=2, start=1, size=len(body_bytes))

    header = bytearray(sector)
    header[:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    _put16(header, 0x18, 0x003E)
    _put16(header, 0x1A, 0x0003)
    _put16(header, 0x1C, 0xFFFE)
    _put16(header, 0x1E, 9)
    _put16(header, 0x20, 6)
    _put32(header, 0x2C, 1)  # FAT sector count
    _put32(header, 0x30, 1)  # first directory sector
    _put32(header, 0x38, 4096)
    _put32(header, 0x3C, 2)  # first mini FAT sector
    _put32(header, 0x40, 1)
    _put32(header, 0x44, 0xFFFFFFFE)
    _put32(header, 0x4C, 0)  # DIFAT points at the FAT sector
    mini_sector = bytearray(sector)
    mini_sector[: len(mini)] = mini
    return bytes(header + fat + directory + mini_fat + mini_sector)


def _dir(
    blob: bytearray,
    index: int,
    name: str,
    *,
    obj_type: int,
    left: int = 0xFFFFFFFF,
    right: int = 0xFFFFFFFF,
    child: int = 0xFFFFFFFF,
    start: int = 0,
    size: int = 0,
) -> None:
    entry = bytearray(128)
    encoded = name.encode("utf-16le")
    entry[: len(encoded)] = encoded
    _put16(entry, 64, len(encoded) + 2)
    entry[66] = obj_type
    entry[67] = 1
    _put32(entry, 68, left)
    _put32(entry, 72, right)
    _put32(entry, 76, child)
    _put32(entry, 116, start)
    _put32(entry, 120, size)
    blob[index * 128 : (index + 1) * 128] = entry


def _put16(blob: bytearray, offset: int, value: int) -> None:
    blob[offset : offset + 2] = value.to_bytes(2, "little")


def _put32(blob: bytearray, offset: int, value: int) -> None:
    blob[offset : offset + 4] = value.to_bytes(4, "little")
