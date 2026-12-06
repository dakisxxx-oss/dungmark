"""EPUB and the HTML main-content extractor."""

from __future__ import annotations

import zipfile
from pathlib import Path

from dungmark.convert import convert_path


def test_html_keeps_main_code_and_table_and_drops_chrome(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        """
        <html><body>
          <nav>Menu home</nav>
          <div role="navigation">Also a menu</div>
          <aside>Sidebar promo</aside>
          <p>Outside the main element</p>
          <main>
            <h1>Title</h1>
            <p>Keep me</p>
            <pre><code class="language-python">def f():
    return 1</code></pre>
            <table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>
          </main>
          <footer>Copyright secret footer</footer>
        </body></html>
        """,
        encoding="utf-8",
    )
    document = convert_path(path)
    assert "# Title" in document.body
    assert "Keep me" in document.body
    assert "```python\n" in document.body
    assert "return 1" in document.body
    assert "| A | B |" in document.body
    assert "Menu home" not in document.body
    assert "Also a menu" not in document.body
    assert "Sidebar promo" not in document.body
    assert "secret footer" not in document.body
    assert "Outside the main element" not in document.body


def test_html_role_main_is_the_only_content(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        '<div role="navigation">nav</div><div role="main"><h1>Main</h1><p>Yes</p></div><footer>no</footer>',
        encoding="utf-8",
    )
    document = convert_path(path)
    assert "# Main" in document.body
    assert "Yes" in document.body
    assert "nav" not in document.body
    assert "no" not in document.body


def test_html_without_main_still_drops_nav_footer_aside(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        "<body><nav>skip me</nav><h1>Post</h1><p>body</p><footer>foot</footer></body>",
        encoding="utf-8",
    )
    document = convert_path(path)
    assert "# Post" in document.body
    assert "body" in document.body
    assert "skip me" not in document.body
    assert "foot" not in document.body


def test_epub_spine_html_and_title(tmp_path: Path) -> None:
    path = tmp_path / "book.epub"
    _write_epub(
        path,
        "Sample Book",
        [
            (
                "chap.xhtml",
                """<?xml version="1.0" encoding="utf-8"?>
                <html xmlns="http://www.w3.org/1999/xhtml"><body>
                  <nav>Contents</nav>
                  <h1>Chapter</h1>
                  <p>Body text</p>
                  <pre><code class="language-python">print(1)</code></pre>
                </body></html>""",
            )
        ],
    )
    document = convert_path(path)
    assert document.kind == "epub"
    assert "# Sample Book" in document.body
    assert "# Chapter" in document.body
    assert "Body text" in document.body
    assert "```python" in document.body
    assert "print(1)" in document.body
    assert "Contents" not in document.body


def test_epub_rejects_path_escape(tmp_path: Path) -> None:
    path = tmp_path / "bad.epub"
    _write_epub(path, "Esc", [("ok.xhtml", "<html><body><p>Safe</p></body></html>")])
    _replace_in_opf(path, 'href="ok.xhtml"', 'href="../../etc/passwd"')
    document = convert_path(path)
    assert "Safe" not in document.body
    assert any("Skipped EPUB path" in warning for warning in document.warnings)


def test_zip_sniff_detects_epub(tmp_path: Path) -> None:
    path = tmp_path / "book.bin"
    _write_epub(path, "Sniffed", [("c.xhtml", "<html><body><p>From sniff</p></body></html>")])
    document = convert_path(path)
    assert document.kind == "epub"
    assert "From sniff" in document.body


def _replace_in_opf(path: Path, old: str, new: str) -> None:
    from io import BytesIO

    source = zipfile.ZipFile(path)
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as dest:
        for info in source.infolist():
            blob = source.read(info.filename)
            if info.filename.endswith("content.opf"):
                blob = blob.replace(old.encode(), new.encode())
            compress = zipfile.ZIP_STORED if info.filename == "mimetype" else zipfile.ZIP_DEFLATED
            dest.writestr(info.filename, blob, compress_type=compress)
    source.close()
    path.write_bytes(buffer.getvalue())


def _write_epub(path: Path, title: str, chapters: list[tuple[str, str]]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0"?>
            <container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
              <rootfiles>
                <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
              </rootfiles>
            </container>""",
        )
        items: list[str] = []
        spine: list[str] = []
        for index, (name, html) in enumerate(chapters, start=1):
            if html:
                archive.writestr(f"OEBPS/{name}", html)
            items.append(f'<item id="c{index}" href="{name}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{index}"/>')
        archive.writestr(
            "OEBPS/content.opf",
            f"""<?xml version="1.0"?>
            <package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
              <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                <dc:identifier id="uid">urn:test</dc:identifier>
                <dc:title>{title}</dc:title>
                <dc:language>en</dc:language>
              </metadata>
              <manifest>{"".join(items)}</manifest>
              <spine>{"".join(spine)}</spine>
            </package>""",
        )
