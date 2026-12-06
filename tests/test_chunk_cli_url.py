"""Chunking, the CLI, folder batch, and URL fetching."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from dungmark.chunk import chunk_markdown, to_jsonl
from dungmark.cli import main
from dungmark.errors import ConvertError
from dungmark.fetch import download
from dungmark.convert import convert_url


def test_chunks_follow_headings_and_size() -> None:
    text = "# Alpha\n\nalpha body\n\n## Beta\n\n" + ("beta " * 80)
    chunks = chunk_markdown(text, max_chars=200, by_heading=True)
    assert [chunk["heading"] for chunk in chunks[:2]] == ["Alpha", "Beta"]
    assert all(int(chunk["chars"]) <= 200 for chunk in chunks)
    assert all(int(chunk["tokens"]) >= 1 for chunk in chunks)
    jsonl = to_jsonl(chunks)
    first = json.loads(jsonl.splitlines()[0])
    assert first["index"] == 0
    assert "alpha body" in first["text"]


def test_cli_writes_markdown_and_jsonl(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "note.txt"
    source.write_text("# Title\n\nHello from the cli.\n", encoding="utf-8")
    output = tmp_path / "out.md"
    code = main(["convert", str(source), "-o", str(output), "--chunks", "--chunk-size", "500"])
    assert code == 0
    assert "# Title" in output.read_text(encoding="utf-8")
    chunk_path = tmp_path / "out.jsonl"
    assert "Hello from the cli." in chunk_path.read_text(encoding="utf-8")
    err = capsys.readouterr().err
    assert "tokens_estimate:" in err
    assert f"wrote: {output}" in err


def test_cli_stdout_chunks_are_jsonl(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "note.md"
    source.write_text("# One\n\nbody\n", encoding="utf-8")
    assert main(["convert", str(source), "--chunks"]) == 0
    captured = capsys.readouterr()
    row = json.loads(captured.out.splitlines()[0])
    assert row["heading"] == "One"
    assert "tokens_estimate:" in captured.err


def test_folder_batch_summary_and_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "in"
    nested = root / "sub"
    nested.mkdir(parents=True)
    (root / "a.txt").write_text("hello folder", encoding="utf-8")
    (root / "b.csv").write_text("h\nv\n", encoding="utf-8")
    (nested / "c.md").write_text("# Nested\n", encoding="utf-8")
    (root / "skip.xyz").write_text("nope", encoding="utf-8")
    output = tmp_path / "out"
    code = main(["convert", str(root), "-o", str(output), "--chunks"])
    assert code == 0
    assert (output / "a.md").is_file()
    assert (output / "a.jsonl").is_file()
    assert (output / "b.md").is_file()
    assert (output / "sub" / "c.md").is_file()
    assert not (output / "skip.md").exists()
    summary = capsys.readouterr().out
    assert "converted: 3" in summary
    assert "skipped: 1" in summary
    assert "tokens_estimate:" in summary


def test_folder_failure_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "in"
    root.mkdir()
    (root / "ok.txt").write_text("hi", encoding="utf-8")
    (root / "bad.pdf").write_bytes(b"not a pdf")
    assert main(["convert", str(root)]) == 1
    summary = capsys.readouterr().out
    assert "converted: 1" in summary
    assert "failed: 1" in summary
    assert "FAILED:" in summary


def test_private_url_is_refused() -> None:
    with pytest.raises(ConvertError, match="non-public"):
        convert_url("http://127.0.0.1:9/secret")
    with pytest.raises(ConvertError, match="non-public"):
        convert_url("http://10.1.1.1/secret")


def test_url_redirect_and_html(tmp_path: Path) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/go":
                self.send_response(302)
                self.send_header("Location", "/page.html")
                self.end_headers()
                return
            body = b"<html><body><h1>Fetched</h1><p>Body copy</p></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        document = convert_url(f"http://127.0.0.1:{port}/go", allow_private=True)
        assert document.kind == "html"
        assert "# Fetched" in document.body
        assert "Body copy" in document.body
        path, name, content_type = download(f"http://127.0.0.1:{port}/page.html", allow_private=True)
        try:
            assert name.endswith(".html")
            assert "text/html" in content_type
            assert path.is_file()
        finally:
            path.unlink(missing_ok=True)
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
