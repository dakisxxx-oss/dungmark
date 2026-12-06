# Changelog

## 0.1.0

- Convert PDF (text layer), DOCX, XLSX, PPTX, HTML, CSV, TSV, JSON, text, Markdown, and images (metadata only).
- Token estimate (about 4 characters per token), `max_chars`, and page/slide/sheet ranges.
- Chunk Markdown by heading and size to JSONL.
- Convert a folder, or an http(s) URL. Private addresses are refused unless asked for.
- CLI (`dungmark convert`, `dungmark mcp`) and four MCP tools.
- PDF and Office libraries are optional extras.
