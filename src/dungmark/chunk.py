"""Split Markdown on headings, then on size. Output is one dict per chunk."""

from __future__ import annotations

import json
import re

from dungmark.tokens import estimate_tokens

_HEADING = re.compile(r"^(#{1,6})[ \t]+\S", re.MULTILINE)


def chunk_markdown(text: str, *, max_chars: int = 2000, by_heading: bool = True) -> list[dict[str, object]]:
    """Split ``text`` into retrieval chunks.

    ``max_chars`` is a character budget for each chunk, not a token budget.
    With ``by_heading``, each ATX heading starts a section and is repeated on
    later pieces of that section so a chunk still names its heading.
    """
    if max_chars < 200:
        max_chars = 200
    body = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        return []
    sections = _sections(body) if by_heading else [("", body)]
    pieces: list[str] = []
    for heading, section in sections:
        block = section.strip()
        if not block:
            continue
        if len(block) <= max_chars:
            pieces.append(block)
            continue
        pieces.extend(_split_large(block, max_chars, heading))
    return [_record(index, piece) for index, piece in enumerate(pieces)]


def to_jsonl(chunks: list[dict[str, object]]) -> str:
    """One JSON object per line. Empty input returns an empty string."""
    if not chunks:
        return ""
    return "".join(json.dumps(chunk, ensure_ascii=False) + "\n" for chunk in chunks)


def _sections(text: str) -> list[tuple[str, str]]:
    matches = list(_HEADING.finditer(text))
    if not matches:
        return [("", text)]
    sections: list[tuple[str, str]] = []
    if matches[0].start() > 0:
        preamble = text[: matches[0].start()].strip()
        if preamble:
            sections.append(("", preamble))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        section = text[match.start() : end].strip()
        heading = section.split("\n", 1)[0].strip()
        sections.append((heading, section))
    return sections


def _split_large(text: str, max_chars: int, heading: str) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if heading and paragraphs and paragraphs[0] == heading:
        paragraphs = paragraphs[1:]
    overhead = len(heading) + 2 if heading else 0
    budget = max_chars - overhead if overhead and max_chars - overhead >= 80 else max_chars
    repeat_heading = bool(heading) and budget < max_chars
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    def flush() -> None:
        nonlocal current, current_len
        if not current:
            return
        body = "\n\n".join(current).strip()
        if repeat_heading and not body.startswith(heading):
            body = f"{heading}\n\n{body}"
        chunks.append(body)
        current = []
        current_len = 0

    for paragraph in paragraphs:
        pieces = _hard_split(paragraph, budget) if len(paragraph) > budget else [paragraph]
        for piece in pieces:
            extra = len(piece) + (2 if current else 0)
            if current and current_len + extra > budget:
                flush()
            current.append(piece)
            current_len += len(piece) + (2 if len(current) > 1 else 0)
    flush()
    return chunks


def _hard_split(paragraph: str, max_chars: int) -> list[str]:
    lines = paragraph.split("\n")
    pieces: list[str] = []
    buf: list[str] = []
    size = 0
    for line in lines:
        if len(line) > max_chars:
            if buf:
                pieces.append("\n".join(buf))
                buf, size = [], 0
            for start in range(0, len(line), max_chars):
                pieces.append(line[start : start + max_chars])
            continue
        extra = len(line) + (1 if buf else 0)
        if buf and size + extra > max_chars:
            pieces.append("\n".join(buf))
            buf, size = [line], len(line)
        else:
            buf.append(line)
            size += extra
    if buf:
        pieces.append("\n".join(buf))
    return pieces


def _record(index: int, text: str) -> dict[str, object]:
    heading = ""
    first = text.split("\n", 1)[0].strip()
    if first.startswith("#"):
        heading = first.lstrip("#").strip()
    return {
        "index": index,
        "heading": heading,
        "text": text,
        "chars": len(text),
        "tokens": estimate_tokens(text),
    }
