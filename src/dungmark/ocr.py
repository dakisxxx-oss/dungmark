"""Optional OCR for images and scanned PDF pages.

The ``ocr`` extra installs rapidocr, onnxruntime, pytesseract, pillow, and
pypdfium2. rapidocr-onnxruntime 1.4.4 requires Python below 3.13, so it is
not a dependency. It is used when that package is already installed.
"""

from __future__ import annotations

import importlib
import shutil
from io import BytesIO
from typing import Any

ABSENT_MESSAGE = (
    "No OCR engine is available. Install it with: pip install 'dungmark[ocr]' "
    "(rapidocr with onnxruntime, or pytesseract when the tesseract program is on PATH)."
)

_rapid: Any = None
_rapid_name: str = ""
_rapid_checked = False
_rapid_error = ""


class OcrUnavailable(Exception):
    """No engine is installed, or every installed engine failed."""


def recognize(data: bytes) -> tuple[str, str]:
    """Return ``(text, engine)``.

    ``engine`` is ``rapidocr``, ``rapidocr_onnxruntime``, or ``tesseract``.
    An empty string means the engine ran and found no text.
    """
    if not data:
        raise OcrUnavailable("OCR received an empty image.")
    failures: list[str] = []
    if _rapid_error:
        failures.append(_rapid_error)
    rapid = _try_rapid(data, failures)
    if rapid is not None:
        return rapid
    tesseract = _try_tesseract(data, failures)
    if tesseract is not None:
        return tesseract
    if failures:
        raise OcrUnavailable("OCR failed. " + " ".join(failures))
    raise OcrUnavailable(ABSENT_MESSAGE)


def reset_ocr() -> None:
    """Drop the cached RapidOCR instance. Tests use this."""
    global _rapid, _rapid_name, _rapid_checked, _rapid_error
    _rapid = None
    _rapid_name = ""
    _rapid_checked = False
    _rapid_error = ""


def _try_rapid(data: bytes, failures: list[str]) -> tuple[str, str] | None:
    engine, name = _rapid_engine(failures)
    if engine is None:
        return None
    try:
        result = engine(data)
    except Exception as exc:
        failures.append(f"{name} failed: {exc}")
        return None
    return _rapid_text(result), name


def _rapid_engine(failures: list[str]) -> tuple[Any, str]:
    global _rapid, _rapid_name, _rapid_checked, _rapid_error
    if _rapid_checked:
        return _rapid, _rapid_name
    _rapid_checked = True
    for module_name in ("rapidocr_onnxruntime", "rapidocr"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        factory = getattr(module, "RapidOCR", None)
        if factory is None:
            continue
        try:
            _rapid = factory()
            _rapid_name = module_name
            return _rapid, _rapid_name
        except Exception as exc:
            _rapid_error = f"{module_name} could not start: {exc}"
            failures.append(_rapid_error)
    return None, ""


def _rapid_text(result: object) -> str:
    texts = getattr(result, "txts", None)
    if texts:
        return "\n".join(str(item) for item in texts if item)
    rows: object = result
    if isinstance(result, tuple) and result:
        rows = result[0]
    if isinstance(rows, list):
        parts: list[str] = []
        for row in rows:
            if isinstance(row, (list, tuple)) and len(row) >= 2 and row[1]:
                parts.append(str(row[1]))
        return "\n".join(parts)
    return ""


def _try_tesseract(data: bytes, failures: list[str]) -> tuple[str, str] | None:
    try:
        import pytesseract
    except ImportError:
        return None
    if shutil.which("tesseract") is None:
        failures.append("pytesseract is installed but the tesseract program is not on PATH.")
        return None
    try:
        from PIL import Image
    except ImportError:
        failures.append("pytesseract needs pillow to read image bytes.")
        return None
    try:
        image = Image.open(BytesIO(data))
        text = pytesseract.image_to_string(image) or ""
    except Exception as exc:
        failures.append(f"pytesseract failed: {exc}")
        return None
    return text, "tesseract"
