"""Image metadata, plus OCR text when an engine is installed."""

from __future__ import annotations

from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.ocr import OcrUnavailable, recognize

_FORMATS = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".gif": "gif",
    ".webp": "webp",
    ".bmp": "bmp",
    ".tif": "tiff",
    ".tiff": "tiff",
}


def convert_image(path: Path) -> tuple[str, list[str]]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConvertError(f"Could not read {path}: {exc.strerror}", code="convert_failed") from exc
    info = _inspect(data, path.suffix.lower())
    lines = ["# Image", ""]
    lines.append(f"- format: {info['format']}")
    lines.append(f"- bytes: {len(data)}")
    if info.get("width") and info.get("height"):
        lines.append(f"- width: {info['width']}")
        lines.append(f"- height: {info['height']}")
    try:
        text, engine = recognize(data)
    except OcrUnavailable as exc:
        lines.append("")
        lines.append(str(exc))
        return "\n".join(lines), [str(exc)]
    if text.strip():
        lines.extend(["", "## Text", "", text.strip(), "", f"OCR engine: {engine}"])
        return "\n".join(lines), []
    lines.extend(["", "OCR ran and found no text."])
    return "\n".join(lines), ["OCR ran and found no text."]


def _inspect(data: bytes, suffix: str) -> dict[str, object]:
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        return {
            "format": "png",
            "width": int.from_bytes(data[16:20], "big"),
            "height": int.from_bytes(data[20:24], "big"),
        }
    if data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 10:
        return {
            "format": "gif",
            "width": int.from_bytes(data[6:8], "little"),
            "height": int.from_bytes(data[8:10], "little"),
        }
    if data.startswith(b"\xff\xd8"):
        width, height = _jpeg_size(data)
        return {"format": "jpeg", "width": width, "height": height}
    if data.startswith(b"RIFF") and len(data) >= 12 and data[8:12] == b"WEBP":
        width, height = _webp_size(data)
        return {"format": "webp", "width": width, "height": height}
    return {"format": _FORMATS.get(suffix, suffix.lstrip(".") or "unknown"), "width": None, "height": None}


def _jpeg_size(data: bytes) -> tuple[int | None, int | None]:
    index = 2
    sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while index + 8 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in sof:
            height = int.from_bytes(data[index + 5 : index + 7], "big")
            width = int.from_bytes(data[index + 7 : index + 9], "big")
            return width, height
        if marker in (0xD8, 0xD9) or marker == 0x01 or 0xD0 <= marker <= 0xD7:
            index += 2
            continue
        if index + 4 > len(data):
            break
        length = int.from_bytes(data[index + 2 : index + 4], "big")
        if length < 2:
            break
        index += 2 + length
    return None, None


def _webp_size(data: bytes) -> tuple[int | None, int | None]:
    # VP8X stores width and height minus one, as 24-bit little-endian values.
    if len(data) >= 30 and data[12:16] == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    return None, None
