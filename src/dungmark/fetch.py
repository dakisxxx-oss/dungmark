"""Download a URL to a temp file. Private and loopback hosts are refused."""

from __future__ import annotations

import ipaddress
import os
import socket
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from dungmark.errors import ConvertError
from dungmark.version import __version__

DEFAULT_MAX_BYTES = 20 * 1024 * 1024
HARD_MAX_BYTES = 100 * 1024 * 1024
# Kept for callers that imported the default cap. The live limit is max_bytes().
MAX_BYTES = DEFAULT_MAX_BYTES
_USER_AGENT = f"dungmark/{__version__} (+https://github.com/dakisxxx-oss/dungmark)"


def max_bytes() -> int:
    """Byte cap for a local file or a download.

    ``DUNGMARK_MAX_BYTES`` overrides the default of 20 MiB. The value must be
    an integer from 1 through 100 MiB.
    """
    raw = os.environ.get("DUNGMARK_MAX_BYTES", "").strip()
    if not raw:
        return DEFAULT_MAX_BYTES
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConvertError(
            "DUNGMARK_MAX_BYTES must be a positive integer.",
            code="invalid_argument",
        ) from exc
    if value < 1 or value > HARD_MAX_BYTES:
        raise ConvertError(
            f"DUNGMARK_MAX_BYTES must be between 1 and {HARD_MAX_BYTES}.",
            code="invalid_argument",
        )
    return value


class _NoRedirect(Exception):
    def __init__(self, location: str) -> None:
        self.location = location


def download(url: str, *, allow_private: bool = False, timeout: float = 30) -> tuple[Path, str, str]:
    """Return ``(temp path, filename, content type)``.

    The caller deletes the temp file. Redirects are checked one hop at a time
    so a public URL cannot bounce to a loopback address.
    """
    current = url
    content_type = ""
    payload = b""
    final_name = "download"
    for _ in range(5):
        parts = urlsplit(current)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ConvertError("Only http and https URLs are supported.", code="invalid_argument")
        _check_host(parts.hostname, allow_private=allow_private)
        request = Request(current, headers={"User-Agent": _USER_AGENT, "Accept": "*/*"})
        try:
            payload, content_type, location = _read(request, timeout)
        except _NoRedirect as redirect:
            current = urljoin(current, redirect.location)
            continue
        final_name = _filename(current, content_type)
        break
    else:
        raise ConvertError("Too many redirects.", code="download_failed")
    suffix = Path(final_name).suffix.lower()
    if len(suffix) > 10 or any(char not in "abcdefghijklmnopqrstuvwxyz0123456789." for char in suffix):
        suffix = ""
    handle = NamedTemporaryFile(prefix="dungmark-", suffix=suffix or ".bin", delete=False)
    try:
        handle.write(payload)
    finally:
        handle.close()
    return Path(handle.name), final_name, content_type


class _StopRedirect(HTTPRedirectHandler):
    """Let the caller inspect each hop. urllib would otherwise follow it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def _read(request: Request, timeout: float) -> tuple[bytes, str, str]:
    opener = build_opener(_StopRedirect)
    try:
        response = opener.open(request, timeout=timeout)
    except HTTPError as exc:
        if exc.code in {301, 302, 303, 307, 308}:
            location = exc.headers.get("Location")
            if not location:
                raise ConvertError(
                    f"Redirect from {request.full_url} had no Location.",
                    code="download_failed",
                ) from exc
            raise _NoRedirect(location) from exc
        raise ConvertError(
            f"Download failed: HTTP {exc.code} for {request.full_url}",
            code="download_failed",
        ) from exc
    except URLError as exc:
        raise ConvertError(f"Download failed for {request.full_url}: {exc.reason}", code="download_failed") from exc
    except TimeoutError as exc:
        raise ConvertError(f"Download timed out for {request.full_url}", code="download_failed") from exc
    with response:
        content_type = response.headers.get("Content-Type", "")
        chunks: list[bytes] = []
        total = 0
        limit = max_bytes()
        while True:
            block = response.read(64 * 1024)
            if not block:
                break
            total += len(block)
            if total > limit:
                raise ConvertError(f"Download is larger than {limit} bytes.", code="too_large")
            chunks.append(block)
    return b"".join(chunks), content_type, ""


def _check_host(hostname: str, *, allow_private: bool) -> None:
    if allow_private:
        return
    host = hostname.strip("[]")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ConvertError(f"Could not resolve {hostname}.", code="download_failed") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise ConvertError(
                f"Refusing {hostname}: it resolves to a non-public address. "
                "Pass allow_private only for a host you mean to fetch.",
                code="private_url",
            )


def _filename(url: str, content_type: str) -> str:
    path = unquote(urlsplit(url).path)
    name = Path(path).name
    if name and "." in name:
        return name
    suffix = _suffix_for_type(content_type)
    stem = name or "download"
    return stem + suffix if suffix and not stem.endswith(suffix) else stem


def _suffix_for_type(content_type: str) -> str:
    kind = content_type.split(";", 1)[0].strip().lower()
    return {
        "application/pdf": ".pdf",
        "text/html": ".html",
        "application/xhtml+xml": ".html",
        "text/csv": ".csv",
        "application/json": ".json",
        "text/plain": ".txt",
        "text/markdown": ".md",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "application/epub+zip": ".epub",
    }.get(kind, "")
