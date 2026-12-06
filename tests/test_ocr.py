"""OCR is optional and degrades with a clear message."""

from __future__ import annotations

from pathlib import Path

import pytest

from dungmark.convert import convert_path
from dungmark.ocr import ABSENT_MESSAGE, OcrUnavailable, recognize
from tests.pdfutil import make_pdf


def test_image_ocr_text_is_included(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("dungmark.converters.image.recognize", lambda _data: ("Hello scan", "fake"))
    path = tmp_path / "dot.png"
    path.write_bytes(_png())
    result = convert_path(path)
    assert "## Text" in result.body
    assert "Hello scan" in result.body
    assert "OCR engine: fake" in result.body


def test_blank_pdf_reports_missing_ocr(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("dungmark.converters.pdf._Renderer.page", lambda self, number: b"png")

    def unavailable(_data: bytes) -> tuple[str, str]:
        raise OcrUnavailable(ABSENT_MESSAGE)

    monkeypatch.setattr("dungmark.converters.pdf.recognize", unavailable)
    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf([""]))
    result = convert_path(path)
    assert "## Page 1" in result.body
    assert any("dungmark[ocr]" in warning for warning in result.warnings)


def test_blank_pdf_uses_ocr_text(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("dungmark.converters.pdf._Renderer.page", lambda self, number: b"png")
    monkeypatch.setattr("dungmark.converters.pdf.recognize", lambda _data: ("Invoice 42", "fake"))
    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf([""]))
    result = convert_path(path)
    assert "Invoice 42" in result.body
    assert not any("dungmark[ocr]" in warning for warning in result.warnings)


def test_blank_pdf_without_image_explains(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("dungmark.converters.pdf._Renderer.page", lambda self, number: None)
    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf([""]))
    result = convert_path(path)
    assert any("no page image" in warning for warning in result.warnings)


def test_pytesseract_without_the_binary(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("pytesseract")
    import dungmark.ocr as ocr

    monkeypatch.setattr(ocr, "_rapid_checked", True)
    monkeypatch.setattr(ocr, "_rapid", None)
    monkeypatch.setattr(ocr, "_rapid_name", "")
    monkeypatch.setattr(ocr, "_rapid_error", "")
    monkeypatch.setattr(ocr.shutil, "which", lambda _name: None)
    with pytest.raises(OcrUnavailable, match="tesseract program is not on PATH"):
        recognize(b"not an image")


def test_recognize_without_engines(monkeypatch: pytest.MonkeyPatch) -> None:
    import dungmark.ocr as ocr

    monkeypatch.setattr(ocr, "_rapid_checked", True)
    monkeypatch.setattr(ocr, "_rapid", None)
    monkeypatch.setattr(ocr, "_rapid_error", "")
    monkeypatch.setattr(ocr, "_try_tesseract", lambda _data, failures: None)
    with pytest.raises(OcrUnavailable, match=r"dungmark\[ocr\]"):
        recognize(b"png")


def test_renderer_png_when_pypdfium_installed(tmp_path: Path) -> None:
    pytest.importorskip("pypdfium2")
    from dungmark.converters.pdf import _Renderer

    path = tmp_path / "page.pdf"
    path.write_bytes(make_pdf(["Hello"]))
    renderer = _Renderer(path)
    try:
        blob = renderer.page(1)
    finally:
        renderer.close()
    assert blob is not None
    assert blob.startswith(b"\x89PNG")


def _png() -> bytes:
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 2, 1, 8, 0, 0, 0, 0)
    raw = b"\x00" + bytes([200, 200])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
