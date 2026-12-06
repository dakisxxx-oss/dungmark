"""PDF text layer, one heading per page. Empty pages can be OCR'd."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.ocr import OcrUnavailable, recognize
from dungmark.pages import PageRange


def convert_pdf(path: Path, pages: PageRange | None) -> tuple[str, list[str]]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ConvertError(
            "PDF support is optional. Install it with: pip install 'dungmark[pdf]'",
            code="missing_extra",
        ) from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        message = str(exc).strip() or exc.__class__.__name__
        if "password" in message.lower() or "encrypted" in message.lower():
            raise ConvertError(
                f"{path.name} is encrypted. Password-protected PDFs are not supported.",
                code="encrypted",
            ) from exc
        raise ConvertError(f"Could not read {path.name}: {message}", code="convert_failed") from exc
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:
            raise ConvertError(
                f"{path.name} is encrypted. Password-protected PDFs are not supported.",
                code="encrypted",
            ) from exc
    warnings: list[str] = []
    parts: list[str] = []
    saw_text = False
    matched = False
    missing_engine: str | None = None
    renderer = _Renderer(path)
    try:
        for number, page in enumerate(reader.pages, start=1):
            if pages is not None and not pages.includes(number):
                continue
            matched = True
            try:
                text = page.extract_text() or ""
            except Exception as exc:
                warnings.append(f"Page {number} could not be read: {exc}")
                text = ""
            text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
            if text:
                saw_text = True
            else:
                images = _page_images(renderer, page, number)
                if not images:
                    warnings.append(f"Page {number} has no text layer and no page image to OCR.")
                else:
                    try:
                        ocr_text = _ocr_images(images)
                    except OcrUnavailable as exc:
                        missing_engine = str(exc)
                        ocr_text = ""
                    if ocr_text:
                        text = ocr_text
                        saw_text = True
                    elif missing_engine is None:
                        warnings.append(f"Page {number} has no text layer and OCR found no text.")
            parts.append(f"## Page {number}\n\n{text}".rstrip())
    finally:
        renderer.close()
    if pages is not None and not matched:
        warnings.append("No pages matched the requested range.")
    if missing_engine and not saw_text:
        warnings.append(missing_engine)
    elif missing_engine:
        warnings.append(f"Some pages had no text layer. {missing_engine}")
    return "\n\n".join(parts).strip(), warnings


def _ocr_images(images: list[bytes]) -> str:
    parts: list[str] = []
    for blob in images:
        text, _engine = recognize(blob)
        if text.strip():
            parts.append(text.strip())
    return "\n\n".join(parts)


def _page_images(renderer: _Renderer, page: object, number: int) -> list[bytes]:
    rendered = renderer.page(number)
    if rendered:
        return [rendered]
    return _embedded_images(page)


def _embedded_images(page: object) -> list[bytes]:
    blobs: list[bytes] = []
    try:
        images = page.images
    except Exception:
        return []
    for image in images:
        data = getattr(image, "data", None)
        if data:
            blobs.append(bytes(data))
    return blobs


class _Renderer:
    """Rasterise a page with pypdfium2 when that package is installed."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._doc: object | None = None
        self._unavailable = False

    def page(self, number: int) -> bytes | None:
        if self._unavailable:
            return None
        if self._doc is None:
            try:
                import pypdfium2 as pdfium
            except ImportError:
                self._unavailable = True
                return None
            try:
                self._doc = pdfium.PdfDocument(str(self.path))
            except Exception:
                self._unavailable = True
                return None
        document = self._doc
        try:
            if number < 1 or number > len(document):
                return None
            pdf_page = document[number - 1]
            bitmap = pdf_page.render(scale=2)
            image = bitmap.to_pil()
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            _close(bitmap)
            _close(pdf_page)
            return buffer.getvalue()
        except Exception:
            return None

    def close(self) -> None:
        _close(self._doc)
        self._doc = None


def _close(obj: object) -> None:
    close = getattr(obj, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:
        return
