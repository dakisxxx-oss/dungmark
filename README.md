# dungmark

[![dungmark MCP server](https://mcprush.com/badge/dungmark-mcp/card.svg)](https://mcprush.com/to/dungmark-mcp?ref=badge)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-dakisxxx-oss-dungmark-977939ae/badge.svg)](https://www.tensorblock.co/mcp/servers/github-dakisxxx-oss-dungmark-977939ae)

Convert PDF, Office, ODT, RTF, EPUB, HTML, CSV, email, and text files to Markdown for LLMs. Sibling of [DungScraper](https://github.com/dakisxxx-oss/DungScraper). MIT.

<!-- mcp-name: io.github.dakisxxx-oss/dungmark -->

The base install is the `mcp` package plus the Python standard library. PDF, Office, OCR, and tiktoken are extras. Every result carries a character-based token estimate and, when the `tokens` extra can load `cl100k_base`, a tiktoken count. You can cut a result to a character budget, keep page markers, and emit JSONL chunks for retrieval.

The PyPI name is `dungmark`. The official MCP registry name is `io.github.dakisxxx-oss/dungmark` ([`server.json`](server.json)).

## Install

```bash
pip install "dungmark[all]"
# or, for one command without a virtualenv:
uvx --from "dungmark[all]" dungmark convert report.pdf -o report.md --chunks
```

From a checkout of this repo, before or instead of the PyPI upload:

```bash
pip install -e ".[all]"
```

| Extra | What it adds |
|---|---|
| *(base)* | Text, Markdown, HTML, CSV, TSV, JSON, EPUB, ODT, RTF, `.eml`, `.msg`, zip archives, image metadata. MCP server. |
| `pdf` | `pypdf`. Text layer and `## Page N`. |
| `office` | `python-docx`, `openpyxl`, `python-pptx`. |
| `ocr` | `rapidocr`, `onnxruntime`, `pytesseract`, `pillow`, `pypdfium2`. |
| `tokens` | `tiktoken` (`cl100k_base`). |
| `all` | The four extras above. |

`pytesseract` only runs when the `tesseract` program is on `PATH`. `rapidocr-onnxruntime` 1.4.4 does not install on Python 3.13 (`Requires-Python: <3.13`), so it is not in the extra. If you installed that package yourself on 3.11 or 3.12, dungmark will use it.

## Quick start

```bash
dungmark convert report.pdf -o report.md --chunks
dungmark convert ./inbox -o ./out
dungmark convert ./inbox.zip -o ./out
dungmark convert https://example.com/notes.html -o notes.md
```

`tokens_estimate` and `tokens_method` are printed on stderr. `--chunks` writes `report.jsonl` next to `report.md`. A folder path batches every supported file. A `.zip` of files does the same, and refuses members that would extract outside the archive. A `.zip` that is a DOCX, XLSX, PPTX, ODT, or EPUB is still one document. An `http://` or `https://` URL is downloaded first (20 MiB cap). Private and loopback hosts are refused unless you pass `--allow-private`.

`--by-page` chunks on `Page N`, `Slide N`, and `Sheet:` headings, so a subsection stays with that page. Every chunk also has a `page` field (or JSON `null`) when you ask for chunks.

```bash
dungmark convert chapter.md --chunks --chunk-size 2000 --overlap 200
```

`--overlap` copies that many characters from the end of one chunk to the start of the next. It must be smaller than `--chunk-size`. Values of `--chunk-size` under 200 are raised to 200.

```python
from dungmark import convert

doc = convert("report.pdf", pages="1-3", max_chars=8000)
print(doc.markdown)
```

## MCP

Claude Desktop, Cursor, or any stdio client, after `pip install "dungmark[all]"`:

```json
{
  "mcpServers": {
    "dungmark": {
      "command": "dungmark",
      "args": ["mcp"]
    }
  }
}
```

Without a local install, the same client can use `uvx`:

```json
{
  "mcpServers": {
    "dungmark": {
      "command": "uvx",
      "args": ["--from", "dungmark[all]", "dungmark", "mcp"]
    }
  }
}
```

The server speaks MCP on stdin/stdout and does not log there. Tool failures include a JSON object `{"error": "<code>", "message": "<text>"}`. The MCP library also prefixes that text with `Error executing tool <name>: `. Codes include `not_found`, `unsupported_type`, `too_large`, `path_forbidden`, `missing_extra`, `invalid_argument`, `download_failed`, `private_url`, `encrypted`, and `convert_failed`.

Set `DUNGMARK_ROOTS` to a path-separator list of directories (colon on Linux and macOS, semicolon on Windows) when the server should refuse paths that resolve outside those directories. Symlinks are resolved, so a link inside a root that points outside is refused. Leave the variable unset to allow any path the process can read. `DUNGMARK_MAX_BYTES` overrides the 20 MiB file and download cap. The value must be an integer from 1 through 104857600 (100 MiB).

| Tool | What it returns |
|---|---|
| `convert_file` | Markdown for one path. `pages` is `1-3,5` (PDF pages, PPTX slides, or XLSX sheets). `max_chars` 0 means no cut. `chunks=true` returns JSON with the markdown and the chunk list. `overlap` is the shared character count between chunks. |
| `convert_url` | Same for an http(s) URL. `allow_private` defaults to false. Downloads stop at the byte cap. |
| `convert_folder` | A summary (counts and token fields per file). Set `output_dir` to write the files. Unsupported files are skipped. `output_dir` must stay inside `DUNGMARK_ROOTS` when that variable is set. |
| `convert_archive` | The same summary for a `.zip` of files. Zip-slip paths are refused. Symlinks and encrypted members are failures, not extracted. |
| `chunk_markdown` | JSONL. One object per line: `index`, `heading`, `page`, `text`, `chars`, `tokens`, `tokens_method`. `page` is the `Page N` or `Slide N` in force, or `null`. `by_page` keeps subsections with that page. |

## What you get

| Input | Output |
|---|---|
| PDF | Text layer, with `## Page N`. A page whose text layer is empty is rendered with `pypdfium2` when that package is installed (it is in the `ocr` extra) and passed to OCR. Without a renderer, embedded page images are used. With no OCR engine, the result says how to install `dungmark[ocr]`. Pages that already have text are not OCR'd. Password-protected PDFs are refused. |
| DOCX | Headings, paragraphs, lists, tables, and hyperlinks, in document order. |
| XLSX | `## Sheet: name` and a Markdown table. A cell uses the cached calculated value when the workbook stores one. Otherwise a formula is kept as formula text, and the result warns about that. |
| PPTX | `## Slide N`, shape text, tables, and speaker notes. |
| ODT | Headings, paragraphs, lists, links, and tables from `content.xml`. `meta.xml` supplies `title` in the front matter. Pictures are not extracted. |
| RTF | Paragraphs, outline headings, bold, italic, Unicode escapes, a simple `\cell` / `\row` table, and the info title. Pictures and stylesheets are skipped. |
| EPUB | The package title, then each spine HTML or XHTML document through the HTML converter. CSS is not applied. A spine path that normalizes outside the zip is skipped. An EPUB with `META-INF/encryption.xml` warns that DRM is not supported. |
| HTML | Headings, paragraphs, lists, links, tables, figures, and fenced `pre`. A block image keeps its `alt` (or `title`). A `figcaption` is italic text under the image. A `language-*` or `lang-*` class on the `pre` or its `code` child becomes the fence info string. `colspan` and `rowspan` repeat the cell so the Markdown table stays rectangular. `script`, `style`, `head`, `nav`, `footer`, and `aside` are dropped, as are `role` values `navigation`, `contentinfo`, and `complementary`. If a `main` element or `role=main` exists, only that content is kept. |
| CSV / TSV | One Markdown table. The first row is the header. A quoted newline stays in that cell. |
| Email | `.eml` (stdlib) and Outlook `.msg` (compound-file property streams). Headers, then the plain body, or the HTML body when there is no plain part. Attachments are listed by name, type, and size. The subject is the front-matter `title`. |
| JSON | A table when the file is a list of flat objects. Otherwise a fenced `json` block. |
| Text / Markdown | The text, with front matter added. |
| Zip | Each supported member, with the same summary as a folder. A member whose name escapes the archive fails the zip. |
| PNG, JPEG, GIF, WEBP, BMP, TIFF | Format, byte size, and dimensions when the header has them. OCR text is appended when an engine runs. |

Front matter on a single file:

```yaml
---
source: notes.odt
title: "Garden Notes"
kind: odt
chars: 1200
tokens_estimate: 300
tokens: 280
tokens_method: tiktoken
---
```

`title` is present for ODT (the `dc:title`), RTF (`\title`), and email (the subject). Other formats omit it. `tokens_estimate` is always `(chars + 3) // 4` for a non-empty body (0 for an empty body). `tokens` is the tiktoken count when `tokens_method` is `tiktoken`, and the same estimate otherwise. The front matter is a few dozen tokens on top of the body count. `dungmark convert notes.md --max-chars 4000` keeps the body inside that budget, including the truncation note.

## Compared with markitdown

Checked against markitdown 0.1.10 on PyPI on 6 December 2026: the `requires_dist` list and the PyPI project description (the description is the short page that points at the GitHub README; it does not contain the words token, chunk, EPUB, or OCR). This is not a quality claim, and it does not say what the GitHub README documents beyond that PyPI page.

| | dungmark 0.3.0 | markitdown 0.1.10 |
|---|---|---|
| Base install | `mcp` and the standard library for text, HTML, CSV, JSON, EPUB, ODT, RTF, `.eml`, `.msg`, and zip | `beautifulsoup4`, `markdownify`, `requests`, `magika`, `certifi`, `charset-normalizer`, `defusedxml` (no extra marker) |
| PDF | Extra: `pypdf` | Extra `pdf`: `pdfminer-six` and `pdfplumber` |
| DOCX / XLSX / PPTX | Extra: `python-docx`, `openpyxl`, `python-pptx`. The xlsx extra does not depend on pandas | Extra `docx`: `mammoth`. Extra `xlsx`: `openpyxl` and `pandas`. Extra `pptx`: `python-pptx` |
| EPUB in this repo | Spine HTML, standard library | Not named in the PyPI description |
| Token estimate, optional tiktoken, heading/size JSONL chunks, overlap, `max_chars`, page range, folder batch | Yes, in the CLI and the MCP tools | Not named in the PyPI description |
| ODT, RTF, `.eml`, zip of files, `page` on chunks | Yes, in the base install (stdlib) | Not named in the PyPI description checked on 6 December 2026 |
| Audio transcription, YouTube transcripts, legacy `.xls`, Azure Document Intelligence | No extra and no converter for these | Yes, as extras (`audio-transcription`, `youtube-transcription`, `xls`, `az-doc-intel`) |
| Outlook `.msg` | Yes, in the base install. Unicode subject, sender, body, and attachment names from the compound file. No RTF-compressed body and no attachment bytes | Yes, as the `outlook` extra |

Where dungmark is the weaker reader: legacy `.doc` and `.xls`, password-protected PDFs, audio, and HTML that depends on CSS or JavaScript. The HTML converter is a small parser. OCR runs only for images and for PDF pages that have no text layer, and only after the `ocr` extra (or a compatible engine) is installed. XLSX calculated values appear only when the file already stores them.

## License

MIT. Copyright 2026 Darius Ražauskas.
