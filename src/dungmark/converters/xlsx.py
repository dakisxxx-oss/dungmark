"""XLSX sheets as Markdown tables. Formulas are left as formula text."""

from __future__ import annotations

from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.pages import PageRange
from dungmark.tables import markdown_table


def convert_xlsx(path: Path, pages: PageRange | None) -> tuple[str, list[str]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ConvertError("Office support is optional. Install it with: pip install 'dungmark[office]'") from exc
    try:
        workbook = load_workbook(str(path), read_only=True, data_only=False)
    except Exception as exc:
        raise ConvertError(f"Could not read {path.name}: {exc}") from exc
    warnings: list[str] = []
    parts: list[str] = []
    matched = False
    try:
        for number, name in enumerate(workbook.sheetnames, start=1):
            if pages is not None and not pages.includes(number):
                continue
            matched = True
            sheet = workbook[name]
            rows: list[list[object]] = []
            for row in sheet.iter_rows(values_only=True):
                values = ["" if cell is None else cell for cell in row]
                if any(str(cell).strip() for cell in values):
                    rows.append(values)
            body = markdown_table(rows) if rows else "(empty)"
            parts.append(f"## Sheet: {name}\n\n{body}")
    finally:
        workbook.close()
    if pages is not None and not matched:
        warnings.append("No sheets matched the requested range.")
    return "\n\n".join(parts).strip(), warnings
