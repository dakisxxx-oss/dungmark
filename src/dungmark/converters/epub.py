"""EPUB to Markdown. Spine HTML documents, converted with the HTML reader."""

from __future__ import annotations

import posixpath
import zipfile
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

from dungmark.converters.html import html_to_markdown
from dungmark.errors import ConvertError

_HTML_SUFFIXES = {".html", ".xhtml", ".htm", ".xml"}


def convert_epub(path: Path) -> tuple[str, list[str]]:
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ConvertError(f"{path.name} is not a valid EPUB.", code="convert_failed") from exc
    warnings: list[str] = []
    names = set(archive.namelist())
    if "META-INF/encryption.xml" in names:
        warnings.append("This EPUB has encryption metadata. DRM-protected files are not supported.")
    try:
        opf_path = _opf_path(archive)
    except ConvertError:
        archive.close()
        raise
    opf_dir = posixpath.dirname(opf_path)
    try:
        opf = ElementTree.fromstring(archive.read(opf_path))
    except (KeyError, ElementTree.ParseError) as exc:
        archive.close()
        raise ConvertError(f"{path.name} has no readable package document.", code="convert_failed") from exc
    title = _title(opf)
    manifest = _manifest(opf)
    parts: list[str] = []
    if title:
        parts.append(f"# {title}")
    saw_body = False
    try:
        for idref in _spine(opf):
            href = manifest.get(idref, "")
            if not href:
                warnings.append(f"Spine item {idref} is not in the manifest.")
                continue
            member = _safe_member(opf_dir, href)
            if member is None:
                warnings.append(f"Skipped EPUB path {href}.")
                continue
            suffix = posixpath.splitext(member)[1].lower()
            if suffix not in _HTML_SUFFIXES:
                continue
            try:
                raw = archive.read(member)
            except KeyError:
                warnings.append(f"Missing EPUB item {href}.")
                continue
            body = html_to_markdown(raw.decode("utf-8", errors="replace")).strip()
            if not body:
                continue
            saw_body = True
            parts.append(body)
    finally:
        archive.close()
    if title and not saw_body:
        warnings.append("EPUB has no readable text in the spine.")
    if not title and not saw_body:
        warnings.append("EPUB has no readable text in the spine.")
        return "", warnings
    return "\n\n".join(parts).strip(), warnings


def _opf_path(archive: zipfile.ZipFile) -> str:
    try:
        raw = archive.read("META-INF/container.xml")
    except KeyError as exc:
        raise ConvertError("EPUB is missing META-INF/container.xml.", code="convert_failed") from exc
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise ConvertError("EPUB container.xml is not valid XML.", code="convert_failed") from exc
    for element in root.iter():
        if element.tag.endswith("rootfile"):
            full = element.attrib.get("full-path", "").strip()
            if full and _safe_member("", full):
                return full
    raise ConvertError("EPUB container.xml does not name a package document.", code="convert_failed")


def _manifest(opf: ElementTree.Element) -> dict[str, str]:
    found: dict[str, str] = {}
    for element in opf.iter():
        if element.tag.endswith("item") and element.attrib.get("id"):
            found[element.attrib["id"]] = element.attrib.get("href", "")
    return found


def _spine(opf: ElementTree.Element) -> list[str]:
    refs: list[str] = []
    for element in opf.iter():
        if element.tag.endswith("itemref"):
            idref = element.attrib.get("idref", "").strip()
            if idref:
                refs.append(idref)
    return refs


def _title(opf: ElementTree.Element) -> str:
    for element in opf.iter():
        if element.tag.endswith("title") and (element.text or "").strip():
            return " ".join(element.text.split())
    return ""


def _safe_member(base: str, href: str) -> str | None:
    """Join an EPUB href onto the package directory and reject paths that leave the zip."""
    cleaned = unquote(href.split("#", 1)[0].strip())
    if not cleaned or cleaned.startswith(("/", "\\")):
        return None
    parts = posixpath.normpath(posixpath.join(base, cleaned)).split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return None
    return "/".join(parts)
