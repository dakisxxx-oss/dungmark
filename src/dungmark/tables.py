"""Markdown tables. Pipes and newlines in cells are escaped."""

from __future__ import annotations


def markdown_table(rows: list[list[object]]) -> str:
    """Render rows as a GitHub-flavored table. The first row is the header."""
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    normalized = [_pad(row, width) for row in rows]
    header = normalized[0]
    body = normalized[1:] or [[""] * width]
    lines = [
        "| " + " | ".join(_cell(value) for value in header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in body:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return "\n".join(lines)


def _pad(row: list[object], width: int) -> list[object]:
    if len(row) >= width:
        return list(row[:width])
    return list(row) + [""] * (width - len(row))


def _cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    return text.replace("|", "\\|").strip()
