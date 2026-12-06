# dungmark

Convert PDF, Office, HTML, CSV, and text files to Markdown for LLMs. Sibling of [DungScraper](https://github.com/dakisxxx-oss/DungScraper). MIT.

It is a smaller converter than [markitdown](https://github.com/microsoft/markitdown): text, HTML, CSV, and JSON stay in the standard library, and PDF or Office are extras. Every result carries a token estimate. You can cut it to a character budget, keep page markers, and emit JSONL chunks for retrieval.

Not on PyPI yet. Install from this repo.

## Quick start

```bash
uvx --from "dungmark[all] @ git+https://github.com/dakisxxx-oss/dungmark.git" dungmark convert report.pdf -o report.md --chunks
```

From a checkout:

```bash
pip install -e ".[all]"
dungmark convert report.pdf -o report.md --chunks
```

`tokens_estimate` is printed on stderr (about 4 characters per token). `--chunks` writes `report.jsonl` next to `report.md`. A folder path batches every supported file. An `http://` or `https://` URL is downloaded first (20 MB cap). Private and loopback hosts are refused unless you pass `--allow-private`.

Text, HTML, CSV, TSV, JSON, Markdown, and image metadata work with the base install. PDF needs `pip install "dungmark[pdf]"`. DOCX, XLSX, and PPTX need `pip install "dungmark[office]"`. `dungmark[all]` is both.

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

Without a local install:

```json
{
  "mcpServers": {
    "dungmark": {
      "command": "uvx",
      "args": ["--from", "dungmark[all] @ git+https://github.com/dakisxxx-oss/dungmark.git", "dungmark", "mcp"]
    }
  }
}
```

Tools:

| Tool | What it returns |
|---|---|
| `convert_file` | Markdown for one path. `pages` is `1-3,5` (PDF pages, PPTX slides, or XLSX sheets). `max_chars` 0 means no cut. `chunks=true` returns JSON with the markdown and the chunk list. |
| `convert_url` | Same for a public URL. `allow_private` defaults to false. |
| `convert_folder` | A summary (counts, token estimate per file). Set `output_dir` to write the files. Unsupported files are skipped. |
| `chunk_markdown` | JSONL. One object per line: `index`, `heading`, `text`, `chars`, `tokens`. |

The server speaks MCP on stdin/stdout and does not log there.

## What you get

| Input | Output |
|---|---|
| PDF | Text layer only. `## Page N` for each page. |
| DOCX | Headings, paragraphs, lists, tables, in document order. |
| XLSX | `## Sheet: name` and a Markdown table. Formula cells stay as the formula text. |
| PPTX | `## Slide N`, shape text, tables, and speaker notes. |
| HTML | Headings, paragraphs, lists, links, tables, fenced pre. `script`, `style`, and `head` are dropped. |
| CSV / TSV | One Markdown table. The first row is the header. |
| JSON | A table when the file is a list of flat objects. Otherwise a fenced `json` block. |
| Text / Markdown | The text, with front matter added. |
| PNG, JPEG, GIF, WEBP | Format, byte size, and dimensions when the header has them. No OCR. |

Front matter on a single file:

```yaml
---
source: report.pdf
kind: pdf
chars: 1200
tokens_estimate: 300
---
```

`tokens_estimate` counts the body. The front matter is a few dozen tokens on top. `dungmark convert notes.md --max-chars 4000` keeps the body inside that budget, including the truncation note.

```python
from dungmark import convert

doc = convert("report.pdf", pages="1-3", max_chars=8000)
print(doc.markdown)
```

## Compared with markitdown

Checked against markitdown 0.1.10 on PyPI (6 Dec 2026). This is what the two packages install and what this repo implements. It is not a quality claim.

| | dungmark 0.1 | markitdown 0.1.10 |
|---|---|---|
| Text, HTML, CSV, JSON | Standard library, plus the `mcp` package so the server runs | Core install always includes `beautifulsoup4`, `markdownify`, `requests`, `magika`, and others |
| PDF | Extra: `pypdf`. Text layer, `## Page N` | Extra: `pdfminer.six` and `pdfplumber` |
| DOCX / XLSX / PPTX | Extra: `python-docx`, `openpyxl`, `python-pptx`. Tables stay Markdown tables. XLSX does not pull pandas | Extras. The xlsx extra also depends on pandas |
| Token estimate, heading/size JSONL chunks, `max_chars`, page range, folder batch | Yes, in the CLI and the MCP tools | Not in the 0.1.10 PyPI readme |
| Audio, YouTube transcripts, Outlook `.msg`, legacy `.xls`, Azure Document Intelligence | No | Yes, as extras |

dungmark is the weaker reader for scanned PDFs (no OCR), old `.doc` / `.xls`, calculation results inside spreadsheets, and messy HTML. The HTML converter is a small parser, not markdownify.

## v0.2

- OCR for scanned PDFs and images, behind an extra that does not bloat the base install
- Cached formula values in XLSX
- EPUB, legacy `.doc` / `.xls`, and docx hyperlinks
- Chunk overlap, and a real tokenizer instead of the 4-character estimate
- Publish to PyPI

## License

MIT. Copyright 2026 Darius Ražauskas.
