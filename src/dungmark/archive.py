"""Convert a zip of documents. Office, EPUB, and ODT packages stay single documents."""

from __future__ import annotations

import stat
import zipfile
from pathlib import Path, PurePosixPath

from dungmark.batch import BatchItem, convert_folder, summary
from dungmark.errors import ConvertError
from dungmark.fetch import HARD_MAX_BYTES, max_bytes
from dungmark.paths import ensure_allowed
from dungmark.result import Document

_MEMBER_CAP = 2000


def is_batch_zip(path: Path) -> bool:
    """True when ``path`` is a ``.zip`` of files rather than one document package."""
    from dungmark.convert import document_zip_kind

    if path.suffix.lower() != ".zip" or not path.is_file():
        return False
    try:
        if path.stat().st_size > max_bytes():
            return False
        data = path.read_bytes()
    except OSError:
        return False
    if not data.startswith(b"PK"):
        return False
    return document_zip_kind(data) is None


def convert_zip(
    path: Path,
    *,
    output_dir: Path | None = None,
    recursive: bool = True,
    max_chars: int = 0,
    pages: str = "",
    chunks: bool = False,
    chunk_size: int = 2000,
    overlap: int = 0,
    by_page: bool = False,
    limit: int = 200,
    trusted: bool = False,
    display: str = "",
) -> tuple[list[BatchItem], str]:
    """Extract a zip safely and convert the members like a folder.

    ``trusted`` skips the root check. The single-file and URL paths use it
    after they have already accepted the zip. Output directories are still
    confined to ``DUNGMARK_ROOTS``.
    """
    archive_path = path.resolve() if trusted else ensure_allowed(path)
    if not archive_path.is_file():
        raise ConvertError(f"Not a file: {path}", code="not_a_file")
    if limit < 1:
        raise ConvertError("limit must be at least 1.", code="invalid_argument")
    try:
        archive = zipfile.ZipFile(archive_path)
    except zipfile.BadZipFile as exc:
        raise ConvertError(
            f"{archive_path.name} is not a valid zip archive.",
            code="convert_failed",
        ) from exc
    import tempfile

    temp = Path(tempfile.mkdtemp(prefix="dungmark-zip-"))
    failures: list[BatchItem] = []
    try:
        _extract(archive, temp, limit=limit, failures=failures)
        items, _text = convert_folder(
            temp,
            output_dir=output_dir,
            recursive=recursive,
            max_chars=max_chars,
            pages=pages,
            chunks=chunks,
            chunk_size=chunk_size,
            overlap=overlap,
            by_page=by_page,
            limit=limit,
            trusted_root=True,
            label=display or str(path),
        )
    finally:
        archive.close()
        import shutil

        shutil.rmtree(temp, ignore_errors=True)
    if failures:
        items.extend(failures)
    return items, summary(Path(display or str(path)), items)


def zip_to_document(path: Path, *, source: str, max_chars: int, pages: str) -> Document:
    """Convert a zip for the single-file API. The body is the batch summary."""
    _items, text = convert_zip(path, max_chars=max_chars, pages=pages, trusted=True, display=source)
    warnings: list[str] = []
    if " FAILED:" in text:
        warnings.append("One or more files in the archive failed. The summary lists them.")
    return Document(source=source, kind="zip", body=text.strip(), warnings=warnings)


def _extract(archive: zipfile.ZipFile, dest: Path, *, limit: int, failures: list[BatchItem]) -> None:
    limit_bytes = max_bytes()
    total = 0
    written = 0
    capped = False
    for info in archive.infolist():
        name = info.filename
        if not name or name.endswith("/"):
            continue
        relative = _safe_name(name)
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            failures.append(BatchItem(path=name, status="failed", error="Skipped a symlink inside the zip."))
            continue
        if info.flag_bits & 0x1:
            failures.append(
                BatchItem(
                    path=name,
                    status="failed",
                    error="Password-protected zip members are not supported.",
                )
            )
            continue
        if written >= limit or written >= _MEMBER_CAP:
            capped = True
            break
        if info.file_size > limit_bytes:
            failures.append(
                BatchItem(path=name, status="failed", error=f"{name} is larger than {limit_bytes} bytes.")
            )
            continue
        if total + info.file_size > HARD_MAX_BYTES:
            raise ConvertError(
                f"Uncompressed zip contents exceed {HARD_MAX_BYTES} bytes.",
                code="too_large",
            )
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with archive.open(info, "r") as source, target.open("wb") as sink:
                remaining = limit_bytes + 1
                while remaining > 0:
                    block = source.read(min(65536, remaining))
                    if not block:
                        break
                    remaining -= len(block)
                    if remaining < 0:
                        break
                    sink.write(block)
                    total += len(block)
        except RuntimeError as exc:
            failures.append(BatchItem(path=name, status="failed", error=f"Could not extract {name}: {exc}"))
            target.unlink(missing_ok=True)
            continue
        if target.stat().st_size > limit_bytes:
            target.unlink(missing_ok=True)
            failures.append(
                BatchItem(path=name, status="failed", error=f"{name} is larger than {limit_bytes} bytes.")
            )
            continue
        if total > HARD_MAX_BYTES:
            target.unlink(missing_ok=True)
            raise ConvertError(
                f"Uncompressed zip contents exceed {HARD_MAX_BYTES} bytes.",
                code="too_large",
            )
        written += 1
    if capped:
        failures.append(BatchItem(path="", status="stopped", error=f"Stopped extracting at {written} files."))


def _safe_name(name: str) -> Path:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or _has_drive_prefix(normalized):
        raise ConvertError(
            f"Zip member {name!r} has an absolute path. Refusing to extract it.",
            code="invalid_argument",
        )
    pure = PurePosixPath(normalized)
    if any(part == ".." for part in pure.parts):
        raise ConvertError(
            f"Zip member {name!r} escapes the archive. Refusing to extract it.",
            code="invalid_argument",
        )
    parts = [part for part in pure.parts if part not in {"", "."}]
    if not parts:
        raise ConvertError(f"Zip member {name!r} is not a file.", code="invalid_argument")
    return Path(*parts)


def _has_drive_prefix(name: str) -> bool:
    return len(name) >= 2 and name[0].isalpha() and name[1] == ":"
