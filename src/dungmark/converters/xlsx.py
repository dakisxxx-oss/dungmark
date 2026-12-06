"""XLSX sheets as Markdown tables.

Cached calculated values are preferred. A formula with no cached value is
written as formula text.
"""

from __future__ import annotations

from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.pages import PageRange
from dungmark.tables import markdown_table


def convert_xlsx(path: Path, pages: PageRange | None) -> tuple[str, list[str]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ConvertError(
            "Office support is optional. Install it with: pip install 'dungmark[office]'",
            code="missing_extra",
        ) from exc
    try:
        formulas = load_workbook(str(path), read_only=True, data_only=False)
        cached = load_workbook(str(path), read_only=True, data_only=True)
    except Exception as exc:
        raise ConvertError(f"Could not read {path.name}: {exc}", code="convert_failed") from exc
    warnings: list[str] = []
    parts: list[str] = []
    matched = False
    used_formula_text = False
    try:
        for number, name in enumerate(formulas.sheetnames, start=1):
            if pages is not None and not pages.includes(number):
                continue
            matched = True
            formula_rows = _rows(formulas[name])
            value_rows = _rows(cached[name]) if name in cached.sheetnames else []
            rows, fell_back = _merge(formula_rows, value_rows)
            used_formula_text = used_formula_text or fell_back
            body = markdown_table(rows) if rows else "(empty)"
            parts.append(f"## Sheet: {name}\n\n{body}")
    finally:
        formulas.close()
        cached.close()
    if pages is not None and not matched:
        warnings.append("No sheets matched the requested range.")
    if used_formula_text:
        warnings.append(
            "Some formula cells have no cached value, so the formula text is shown. "
            "A spreadsheet app stores the calculated value when it saves the file."
        )
    return "\n\n".join(parts).strip(), warnings


def _rows(sheet: object) -> list[list[object]]:
    return [list(row) for row in sheet.iter_rows(values_only=True)]


def _merge(formula_rows: list[list[object]], value_rows: list[list[object]]) -> tuple[list[list[object]], bool]:
    height = max(len(formula_rows), len(value_rows))
    merged: list[list[object]] = []
    fell_back = False
    for index in range(height):
        formulas = formula_rows[index] if index < len(formula_rows) else []
        values = value_rows[index] if index < len(value_rows) else []
        width = max(len(formulas), len(values))
        row: list[object] = []
        for column in range(width):
            formula = formulas[column] if column < len(formulas) else None
            cached = values[column] if column < len(values) else None
            if cached is not None:
                row.append(cached)
            else:
                if _is_formula(formula):
                    fell_back = True
                row.append("" if formula is None else formula)
        if any(str(cell).strip() for cell in row):
            merged.append(row)
    return merged, fell_back


def _is_formula(value: object) -> bool:
    return isinstance(value, str) and value.startswith("=")
