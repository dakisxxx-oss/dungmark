"""Page, slide, and sheet ranges. Numbers are 1-based."""

from __future__ import annotations

from dataclasses import dataclass

from dungmark.errors import ConvertError


@dataclass(frozen=True)
class PageRange:
    """Inclusive intervals. An open end means 'through the last page'."""

    intervals: tuple[tuple[int, int | None], ...]

    def includes(self, number: int) -> bool:
        for start, end in self.intervals:
            if number < start:
                continue
            if end is None or number <= end:
                return True
        return False


def parse_pages(spec: str) -> PageRange | None:
    """Parse ``1-3,5`` or ``2-``. Empty means every page."""
    text = spec.strip()
    if not text:
        return None
    intervals: list[tuple[int, int | None]] = []
    for part in text.split(","):
        piece = part.strip()
        if not piece:
            continue
        if "-" in piece:
            left, right = piece.split("-", 1)
            try:
                start = int(left) if left.strip() else 1
                end = int(right) if right.strip() else None
            except ValueError as exc:
                raise ConvertError(
                    f"Invalid page range {spec!r}. Use 1-3,5 or 2-.",
                    code="invalid_argument",
                ) from exc
        else:
            try:
                start = end = int(piece)
            except ValueError as exc:
                raise ConvertError(
                    f"Invalid page range {spec!r}. Use 1-3,5 or 2-.",
                    code="invalid_argument",
                ) from exc
        if start < 1 or (end is not None and end < start):
            raise ConvertError(f"Invalid page range {spec!r}. Pages start at 1.", code="invalid_argument")
        intervals.append((start, end))
    if not intervals:
        raise ConvertError(f"Invalid page range {spec!r}. Use 1-3,5 or 2-.", code="invalid_argument")
    return PageRange(tuple(intervals))
