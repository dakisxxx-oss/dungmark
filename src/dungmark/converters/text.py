"""Plain text, Markdown, and JSON."""

from __future__ import annotations

import json
from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.tables import markdown_table


def read_text(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConvertError(f"Could not read {path}: {exc.strerror}") from exc
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def convert_text(path: Path) -> tuple[str, list[str]]:
    return read_text(path).strip(), []


def convert_json(path: Path) -> tuple[str, list[str]]:
    raw = read_text(path)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConvertError(f"{path} is not valid JSON: {exc.msg} (line {exc.lineno})") from exc
    table = _flat_records(data)
    if table is not None:
        return table, []
    pretty = json.dumps(data, indent=2, ensure_ascii=False)
    return f"```json\n{pretty}\n```", []


def _flat_records(data: object) -> str | None:
    if not isinstance(data, list) or not data:
        return None
    if not all(isinstance(item, dict) and item for item in data):
        return None
    if not all(_scalar(value) for item in data for value in item.values()):
        return None
    keys: list[str] = []
    for item in data:
        for key in item:
            if key not in keys:
                keys.append(str(key))
    rows: list[list[object]] = [keys]
    for item in data:
        rows.append([item.get(key, "") for key in keys])
    return markdown_table(rows)


def _scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))
