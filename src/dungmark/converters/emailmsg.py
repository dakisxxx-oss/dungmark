"""Email to Markdown. ``.eml`` uses the standard library. ``.msg`` uses the CFB reader."""

from __future__ import annotations

from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

from dungmark.cfb import CfbError, is_compound, read_streams
from dungmark.converters.html import html_to_markdown
from dungmark.errors import ConvertError

_PROP = "__substg1.0_"


def convert_eml(path: Path) -> tuple[str, list[str], str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConvertError(f"Could not read {path.name}: {exc.strerror}", code="convert_failed") from exc
    if not data.strip():
        raise ConvertError(f"{path.name} is empty.", code="convert_failed")
    try:
        message = BytesParser(policy=policy.default).parsebytes(data)
    except Exception as exc:
        raise ConvertError(f"{path.name} is not a readable email: {exc}", code="convert_failed") from exc
    if not isinstance(message, EmailMessage):
        raise ConvertError(f"{path.name} is not a readable email.", code="convert_failed")
    return _from_email(message, path.name)


def convert_msg(path: Path) -> tuple[str, list[str], str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConvertError(f"Could not read {path.name}: {exc.strerror}", code="convert_failed") from exc
    if not is_compound(data):
        raise ConvertError(
            f"{path.name} is not an Outlook .msg file. A .msg file is a compound document "
            "and starts with the compound-file header.",
            code="convert_failed",
        )
    try:
        streams = read_streams(data)
    except CfbError as exc:
        raise ConvertError(f"{path.name} could not be read as an Outlook .msg file: {exc}", code="convert_failed") from exc
    props = _root_properties(streams)
    subject = _text_prop(props, "0037")
    sender = _address(props, "0C1A", "0C1F")
    recipient = _text_prop(props, "0E04")
    copy = _text_prop(props, "0E03")
    submitted = _filetime(props.get("00390040", b""))
    plain = _text_prop(props, "1000")
    html = _html_prop(props)
    headers = _text_prop(props, "007D")
    warnings: list[str] = []
    if not plain and not html and headers:
        warnings.append("No Outlook body stream was stored. The transport headers are included instead.")
    attachments = _attachments(streams)
    body, body_warnings = _body(plain, html, fallback=headers)
    warnings.extend(body_warnings)
    lines = _header_block(
        {
            "From": sender,
            "To": recipient,
            "Cc": copy,
            "Date": submitted,
            "Subject": subject,
        }
    )
    if body:
        lines.extend(["", body])
    if attachments:
        lines.extend(["", "## Attachments", ""])
        lines.extend(attachments)
    if not any((subject, sender, recipient, plain, html)):
        warnings.append("Outlook message has no subject or body.")
    return "\n".join(lines).strip(), warnings, subject


def _from_email(message: EmailMessage, name: str) -> tuple[str, list[str], str]:
    subject = _header(message, "Subject")
    plain_parts: list[str] = []
    html_parts: list[str] = []
    attachments: list[str] = []
    warnings: list[str] = []
    if message.is_multipart():
        for part in message.walk():
            if part.get_content_maintype() == "multipart":
                continue
            disposition = part.get_content_disposition()
            filename = part.get_filename()
            if disposition == "attachment" or (filename and disposition != "inline"):
                payload = part.get_payload(decode=True) or b""
                label = filename or "(unnamed)"
                content_type = part.get_content_type()
                attachments.append(f"- {label} ({content_type}, {len(payload)} bytes)")
                continue
            content_type = part.get_content_type()
            try:
                text = part.get_content()
            except Exception as exc:
                warnings.append(f"Skipped a {content_type} part in {name}: {exc}")
                continue
            if not isinstance(text, str):
                continue
            if content_type == "text/plain" and text.strip():
                plain_parts.append(text.strip())
            elif content_type == "text/html" and text.strip():
                html_parts.append(text)
    else:
        content_type = message.get_content_type()
        try:
            text = message.get_content()
        except Exception as exc:
            raise ConvertError(f"{name} body could not be decoded: {exc}", code="convert_failed") from exc
        if isinstance(text, str) and content_type == "text/html":
            html_parts.append(text)
        elif isinstance(text, str) and text.strip():
            plain_parts.append(text.strip())
    body, body_warnings = _body("\n\n".join(plain_parts), "\n".join(html_parts))
    warnings.extend(body_warnings)
    lines = _header_block(
        {
            "From": _header(message, "From"),
            "To": _header(message, "To"),
            "Cc": _header(message, "Cc"),
            "Date": _header(message, "Date"),
            "Subject": subject,
        }
    )
    if body:
        lines.extend(["", body])
    if attachments:
        lines.extend(["", "## Attachments", ""])
        lines.extend(attachments)
    if not lines:
        warnings.append("Email has no headers or body.")
    return "\n".join(lines).strip(), warnings, subject


def _body(plain: str, html: str, *, fallback: str = "") -> tuple[str, list[str]]:
    if plain.strip():
        return plain.strip(), []
    if html.strip():
        rendered = html_to_markdown(html).strip()
        if rendered:
            return rendered, []
        return "", ["HTML body produced no text."]
    if fallback.strip():
        return f"```\n{fallback.strip()}\n```", []
    return "", ["Email has no plain or HTML body."]


def _header_block(fields: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for key, value in fields.items():
        if value:
            lines.append(f"- {key}: {value}")
    if not lines:
        return []
    return ["# Email", "", *lines]


def _header(message: EmailMessage, name: str) -> str:
    value = message.get(name)
    if value is None:
        return ""
    return " ".join(str(value).split())


def _root_properties(streams: dict[str, bytes]) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for path, blob in streams.items():
        # Message properties sit directly under the root. Attachment properties are deeper.
        if path.count("/") != 1:
            continue
        name = path.rsplit("/", 1)[-1]
        if not name.startswith(_PROP):
            continue
        found[name[len(_PROP) :].upper()] = blob
    return found


def _text_prop(props: dict[str, bytes], prop_id: str) -> str:
    unicode_blob = props.get(f"{prop_id}001F", b"")
    if unicode_blob:
        return _utf16(unicode_blob)
    ansi = props.get(f"{prop_id}001E", b"")
    if ansi:
        return ansi.decode("cp1252", errors="replace").replace("\x00", "").strip()
    return ""


def _html_prop(props: dict[str, bytes]) -> str:
    text = _text_prop(props, "1013")
    if text:
        return text
    binary = props.get("10130102", b"")
    if not binary:
        return ""
    if binary.startswith(b"\xff\xfe") or binary.startswith(b"\xfe\xff"):
        return binary.decode("utf-16", errors="replace").strip()
    return binary.decode("utf-8", errors="replace").strip()


def _address(props: dict[str, bytes], name_id: str, email_id: str) -> str:
    name = _text_prop(props, name_id)
    email = _text_prop(props, email_id)
    if name and email:
        return f"{name} <{email}>"
    return name or email


def _filetime(blob: bytes) -> str:
    if len(blob) < 8:
        return ""
    ticks = int.from_bytes(blob[:8], "little")
    if ticks <= 0:
        return ""
    unix = ticks / 10_000_000 - 11644473600
    if unix < 0 or unix > 4_102_444_800:
        return ""
    from datetime import datetime, timezone

    try:
        return datetime.fromtimestamp(unix, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (OverflowError, OSError, ValueError):
        return ""


def _attachments(streams: dict[str, bytes]) -> list[str]:
    grouped: dict[str, dict[str, bytes]] = {}
    for path, blob in streams.items():
        parts = path.split("/")
        if len(parts) < 3 or not parts[1].startswith("__attach_version1.0"):
            continue
        name = parts[-1]
        if not name.startswith(_PROP):
            continue
        grouped.setdefault(parts[1], {})[name[len(_PROP) :].upper()] = blob
    lines: list[str] = []
    for storage in sorted(grouped):
        props = grouped[storage]
        label = _text_prop(props, "3704") or _text_prop(props, "3707") or _text_prop(props, "3001") or "(unnamed)"
        content_type = _text_prop(props, "370E") or "application/octet-stream"
        size = len(props.get("37010102", b""))
        lines.append(f"- {label} ({content_type}, {size} bytes)")
    return lines


def _utf16(blob: bytes) -> str:
    if blob.startswith(b"\xff\xfe"):
        blob = blob[2:]
    text = blob.decode("utf-16le", errors="replace")
    return text.replace("\x00", "").strip()
