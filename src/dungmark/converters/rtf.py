"""RTF to Markdown using a small pure-Python reader.

The reader keeps paragraphs, outline headings, bold, italic, Unicode escapes,
simple ``\\cell`` / ``\\row`` tables, and an ``\\info{\\title ...}`` title.
Pictures, fonts, and stylesheets are skipped. No extra dependency.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dungmark.errors import ConvertError
from dungmark.tables import markdown_table

_SKIP_DESTINATIONS = {
    "fonttbl",
    "colortbl",
    "stylesheet",
    "pict",
    "object",
    "objdata",
    "header",
    "footer",
    "headerl",
    "headerr",
    "headerf",
    "footerl",
    "footerr",
    "footerf",
    "footnote",
    "annotation",
    "fldinst",
    "author",
    "subject",
    "operator",
    "company",
    "keywords",
    "doccomm",
    "comment",
    "creatim",
    "revtim",
    "printim",
    "buptim",
    "generator",
    "listtable",
    "listoverridetable",
    "revtbl",
    "rsidtbl",
    "latentstyles",
    "datastore",
    "themedata",
    "colorschememapping",
    "xmlnstbl",
    "filetbl",
    "pntext",
    "listtext",
    "nonshppict",
    "shpinst",
    "shp",
    "background",
    "blipuid",
    "svb",
    "xmlopen",
    "factoidname",
    "wgrffmtfilter",
    "stylesheet",
}

_CODEPAGES = {
    437: "cp437",
    850: "cp850",
    1250: "cp1250",
    1251: "cp1251",
    1252: "cp1252",
    10000: "mac_roman",
    65001: "utf-8",
}


@dataclass
class _State:
    bold: bool = False
    italic: bool = False
    outline: int | None = None
    in_table: bool = False
    listed: bool = False
    skip: bool = False
    dest: str = ""
    uc: int = 1
    codepage: int = 1252


def convert_rtf(path: Path) -> tuple[str, list[str], str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConvertError(f"Could not read {path.name}: {exc.strerror}", code="convert_failed") from exc
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    text = data.decode("latin-1")
    if not text.lstrip().startswith("{\\rtf"):
        raise ConvertError(
            f"{path.name} is not an RTF document. An RTF file starts with {{\\rtf.",
            code="convert_failed",
        )
    body, warnings, title = rtf_to_markdown(text)
    if not body and not title:
        warnings.append("RTF document has no text.")
    return body, warnings, title


def rtf_to_markdown(text: str) -> tuple[str, list[str], str]:
    """Return ``(markdown, warnings, title)``."""
    reader = _Reader(text)
    reader.run()
    return reader.finish()


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.length = len(text)
        self.index = 0
        self.state = _State()
        self.stack: list[_State] = []
        self.runs: list[tuple[str, bool, bool]] = []
        self.blocks: list[str] = []
        self.cells: list[str] = []
        self.rows: list[list[str]] = []
        self.cell_extra: list[str] = []
        self.title_parts: list[str] = []
        self.uc_left = 0
        self.utf8 = bytearray()
        self.warnings: list[str] = []
        self.fresh = True

    def run(self) -> None:
        while self.index < self.length:
            char = self.text[self.index]
            if char == "{":
                self._push()
            elif char == "}":
                self._pop()
            elif char == "\\":
                self._control()
            elif char in "\r\n":
                self.index += 1
            else:
                self._add(char)
                self.index += 1
                self.fresh = False

    def finish(self) -> tuple[str, list[str], str]:
        self._flush_paragraph()
        self._flush_table()
        if self.stack:
            self.warnings.append("RTF ended inside an open group. Text found before that point is kept.")
        title = " ".join("".join(self.title_parts).split())
        body = "\n\n".join(block for block in self.blocks if block.strip())
        return body.strip(), self.warnings, title

    def _push(self) -> None:
        self.index += 1
        self.stack.append(self.state)
        self.state = _State(
            bold=self.state.bold,
            italic=self.state.italic,
            outline=self.state.outline,
            in_table=self.state.in_table,
            listed=self.state.listed,
            skip=self.state.skip,
            dest="",
            uc=self.state.uc,
            codepage=self.state.codepage,
        )
        self.fresh = True

    def _pop(self) -> None:
        self.index += 1
        self._flush_utf8()
        if not self.stack:
            self.warnings.append("RTF has an extra closing brace.")
            return
        self.state = self.stack.pop()
        self.fresh = False

    def _control(self) -> None:
        self.index += 1
        if self.index >= self.length:
            return
        char = self.text[self.index]
        if not char.isalpha() and char != "'":
            self.index += 1
            self._symbol(char)
            return
        if char == "'":
            self.index += 1
            self._hex()
            return
        start = self.index
        while self.index < self.length and self.text[self.index].isalpha():
            self.index += 1
        word = self.text[start : self.index].lower()
        number: int | None = None
        if self.index < self.length and (self.text[self.index] == "-" or self.text[self.index].isdigit()):
            sign = 1
            if self.text[self.index] == "-":
                sign = -1
                self.index += 1
            digits = start_digits = self.index
            while self.index < self.length and self.text[self.index].isdigit():
                self.index += 1
            if self.index > start_digits:
                number = sign * int(self.text[digits : self.index])
            elif sign < 0:
                number = None
        if self.index < self.length and self.text[self.index] == " ":
            self.index += 1
        self._word(word, number)

    def _symbol(self, char: str) -> None:
        if char == "*":
            self._skip_group()
            return
        if char == "\\":
            self._add("\\")
        elif char == "{":
            self._add("{")
        elif char == "}":
            self._add("}")
        elif char == "~":
            self._add("\u00a0")
        elif char == "_":
            self._add("-")
        self.fresh = False

    def _hex(self) -> None:
        if self.index + 2 > self.length:
            return
        token = self.text[self.index : self.index + 2]
        self.index += 2
        try:
            value = int(token, 16)
        except ValueError:
            return
        if self._swallow_fallback():
            return
        self._add(self._decode_byte(value), escaped=True)
        self.fresh = False

    def _word(self, word: str, number: int | None) -> None:
        if word == "bin":
            count = number or 0
            if count > 0:
                self.index = min(self.length, self.index + count)
            self.fresh = False
            return
        if self.fresh and word in _SKIP_DESTINATIONS:
            self._skip_group()
            return
        if word == "title" and self.fresh:
            self.state.dest = "title"
            self.state.skip = False
            self.fresh = False
            return
        self.fresh = False
        if word == "par":
            self._flush_paragraph()
            return
        if word == "line":
            self._add("\n")
            return
        if word == "tab":
            self._add(" ")
            return
        if word == "pard":
            self._flush_paragraph()
            self.state.outline = None
            self.state.in_table = False
            self.state.listed = False
            return
        if word == "plain":
            self.state.bold = False
            self.state.italic = False
            return
        if word == "b":
            self.state.bold = number is None or number != 0
            return
        if word == "i":
            self.state.italic = number is None or number != 0
            return
        if word == "ul":
            return
        if word == "outlinelevel":
            level = 0 if number is None else number
            self.state.outline = min(max(level + 1, 1), 6)
            return
        if word in {"ls", "ilvl"}:
            self.state.listed = True
            return
        if word == "intbl":
            self.state.in_table = True
            return
        if word == "cell":
            self._end_cell()
            return
        if word == "row":
            self._end_row()
            return
        if word == "u" and number is not None:
            code = number + 65536 if number < 0 else number
            if 0 <= code <= 0x10FFFF:
                self._add(chr(code), escaped=True)
            self.uc_left = self.state.uc
            return
        if word == "uc" and number is not None:
            self.state.uc = max(0, number)
            return
        if word == "ansicpg" and number is not None:
            self.state.codepage = number
            return
        if word == "ansi":
            self.state.codepage = 1252
            return
        if word == "mac":
            self.state.codepage = 10000
            return
        if word == "pc":
            self.state.codepage = 437
            return
        if word == "pca":
            self.state.codepage = 850
            return

    def _skip_group(self) -> None:
        """Skip the rest of this group, including nested groups and ``\\bin`` payloads."""
        depth = 1
        while self.index < self.length and depth:
            char = self.text[self.index]
            if char == "{":
                depth += 1
                self.index += 1
                continue
            if char == "}":
                depth -= 1
                self.index += 1
                if depth == 0:
                    if self.stack:
                        self.state = self.stack.pop()
                    self.fresh = False
                    return
                continue
            if char != "\\":
                self.index += 1
                continue
            self.index += 1
            if self.index >= self.length:
                break
            if self.text[self.index] == "'":
                self.index = min(self.length, self.index + 3)
                continue
            if not self.text[self.index].isalpha():
                self.index += 1
                continue
            start = self.index
            while self.index < self.length and self.text[self.index].isalpha():
                self.index += 1
            word = self.text[start : self.index].lower()
            number: int | None = None
            if self.index < self.length and (self.text[self.index] == "-" or self.text[self.index].isdigit()):
                sign = 1
                if self.text[self.index] == "-":
                    sign = -1
                    self.index += 1
                digits = self.index
                while self.index < self.length and self.text[self.index].isdigit():
                    self.index += 1
                if self.index > digits:
                    number = sign * int(self.text[digits : self.index])
            if self.index < self.length and self.text[self.index] == " ":
                self.index += 1
            if word == "bin" and number is not None and number > 0:
                self.index = min(self.length, self.index + number)
        self.fresh = False

    def _swallow_fallback(self) -> bool:
        if self.uc_left <= 0:
            return False
        self.uc_left -= 1
        return True

    def _add(self, text: str, *, escaped: bool = False) -> None:
        if not text:
            return
        if not escaped and self._swallow_fallback():
            return
        if self.state.skip and self.state.dest != "title":
            return
        if self.state.dest == "title":
            self.title_parts.append(text)
            return
        if self.runs and self.runs[-1][1] is self.state.bold and self.runs[-1][2] is self.state.italic:
            previous, bold, italic = self.runs[-1]
            self.runs[-1] = (previous + text, bold, italic)
            return
        self.runs.append((text, self.state.bold, self.state.italic))

    def _decode_byte(self, value: int) -> str:
        if self.state.codepage == 65001:
            self.utf8.append(value)
            try:
                text = bytes(self.utf8).decode("utf-8")
            except UnicodeDecodeError:
                return ""
            self.utf8.clear()
            return text
        codec = _CODEPAGES.get(self.state.codepage, "cp1252")
        return bytes([value]).decode(codec, errors="replace")

    def _flush_utf8(self) -> None:
        if not self.utf8:
            return
        self._add(bytes(self.utf8).decode("utf-8", errors="replace"), escaped=True)
        self.utf8.clear()

    def _render_runs(self) -> str:
        parts: list[str] = []
        for text, bold, italic in self.runs:
            if not text:
                continue
            if bold and italic:
                parts.append(f"***{text}***")
            elif bold:
                parts.append(f"**{text}**")
            elif italic:
                parts.append(f"*{text}*")
            else:
                parts.append(text)
        self.runs.clear()
        return "".join(parts).strip()

    def _flush_paragraph(self) -> None:
        text = self._render_runs()
        extra = " ".join(part for part in self.cell_extra if part).strip()
        self.cell_extra.clear()
        if extra and text:
            text = f"{extra} {text}"
        elif extra:
            text = extra
        if self.state.skip or self.state.dest == "title":
            return
        if self.state.in_table:
            if text:
                self.cell_extra.append(text)
            return
        self._flush_table()
        if not text:
            return
        if self.state.outline:
            self.blocks.append(f"{'#' * self.state.outline} {text}")
        elif self.state.listed:
            self.blocks.append(f"- {text}")
        else:
            self.blocks.append(text)

    def _end_cell(self) -> None:
        text = self._render_runs()
        extra = " ".join(part for part in self.cell_extra if part).strip()
        self.cell_extra.clear()
        combined = " ".join(part for part in (extra, text) if part).strip()
        self.cells.append(combined)

    def _end_row(self) -> None:
        if self.runs or self.cell_extra:
            self._end_cell()
        if any(cell.strip() for cell in self.cells):
            self.rows.append(self.cells)
        self.cells = []

    def _flush_table(self) -> None:
        if self.cells:
            self._end_row()
        if not self.rows:
            return
        rendered = markdown_table(self.rows)
        if rendered:
            self.blocks.append(rendered)
        self.rows = []
        self.cells = []
