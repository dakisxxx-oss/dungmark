"""CSV and TSV to a Markdown table."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from dungmark.converters.text import read_text
from dungmark.tables import markdown_table


def convert_csv(path: Path) -> tuple[str, list[str]]:
    raw = read_text(path)
    if not raw.strip():
        return "", ["File is empty."]
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    # StringIO keeps quoted newlines inside one cell. splitlines() would break them.
    rows = [row for row in csv.reader(io.StringIO(raw), delimiter=delimiter)]
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return "", ["File is empty."]
    return markdown_table(rows), []
