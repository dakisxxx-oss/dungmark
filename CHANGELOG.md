# Changelog

## 0.2.0

- EPUB via the standard-library zip reader and the HTML converter. Spine documents are converted in order. Paths that leave the archive are skipped. DRM is not supported.
- DOCX hyperlinks are Markdown links. Bold and italic runs are unchanged.
- XLSX cells use the cached calculated value when the file stores one (`openpyxl` `data_only`). A formula with no cached value stays as formula text.
- Optional OCR for images and for PDF pages with an empty text layer. The `ocr` extra installs `rapidocr`, `onnxruntime`, `pytesseract`, `pillow`, and `pypdfium2`. `pytesseract` runs only when the `tesseract` program is on `PATH`. `rapidocr-onnxruntime` 1.4.4 requires Python below 3.13, so it is not a dependency; it is used when that package is already installed. With no engine, conversion still returns and the message names `pip install 'dungmark[ocr]'`.
- HTML drops `nav`, `footer`, `aside`, and the matching ARIA roles. A `main` element (or `role=main`) is the only content kept when one exists. Fenced code keeps a `language-*` class. Tables stay tables.
- `chunk_markdown` and `--overlap` copy characters from the end of one chunk to the start of the next. Overlap must be smaller than the chunk size.
- Token counts use `tiktoken` `cl100k_base` when the `tokens` extra is installed and the encoding loads. Otherwise the count is the 4-character estimate. Results include `tokens_method`.
- MCP tool descriptions and JSON Schema say what each argument does. Failures include a JSON object with `error` and `message`. `DUNGMARK_ROOTS` confines file reads and folder output, including symlink targets. `DUNGMARK_MAX_BYTES` overrides the 20 MiB cap up to 100 MiB.
- `server.json` for the MCP registry (`io.github.dakisxxx-oss/dungmark`). A tag workflow builds an sdist and a wheel and runs `twine check`. It does not upload to PyPI.

## 0.1.0

- Convert PDF (text layer), DOCX, XLSX, PPTX, HTML, CSV, TSV, JSON, text, Markdown, and images (metadata only).
- Token estimate (about 4 characters per token), `max_chars`, and page/slide/sheet ranges.
- Chunk Markdown by heading and size to JSONL.
- Convert a folder, or an http(s) URL. Private addresses are refused unless asked for.
- CLI (`dungmark convert`, `dungmark mcp`) and four MCP tools.
- PDF and Office libraries are optional extras.
