"""Tiny text PDFs for tests. No reportlab."""

from __future__ import annotations


def make_pdf(page_texts: list[str]) -> bytes:
    objects: dict[int, bytes] = {}
    kids: list[str] = []
    for index, text in enumerate(page_texts):
        page_id = 4 + 2 * index
        content_id = page_id + 1
        kids.append(f"{page_id} 0 R")
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        objects[content_id] = f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream"
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode("latin-1")
    count = 3 + 2 * len(page_texts)
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objects[2] = f"<< /Type /Pages /Count {len(page_texts)} /Kids [{' '.join(kids)}] >>".encode("latin-1")
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0] * (count + 1)
    for number in range(1, count + 1):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode("latin-1")
        out += objects[number]
        out += b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {count + 1}\n".encode("latin-1")
    out += b"0000000000 65535 f \n"
    for number in range(1, count + 1):
        out += f"{offsets[number]:010d} 00000 n \n".encode("latin-1")
    out += f"trailer\n<< /Size {count + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("latin-1")
    return bytes(out)
