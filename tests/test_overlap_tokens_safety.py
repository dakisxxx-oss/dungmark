"""Chunk overlap, token counts, path roots, and the file size cap."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dungmark.chunk import chunk_markdown
from dungmark.cli import main
from dungmark.convert import convert_path
from dungmark.errors import ConvertError
from dungmark.tokens import count_tokens, estimate_tokens, reset_token_counter


def test_overlap_copies_the_tail_and_stays_inside_the_budget() -> None:
    text = "abcdefghijklmnopqrstuvwxyz" * 20
    chunks = chunk_markdown(text, max_chars=200, by_heading=False, overlap=40)
    assert len(chunks) > 1
    assert all(int(chunk["chars"]) <= 200 for chunk in chunks)
    assert chunks[0]["text"] == text[:200]
    for previous, nxt in zip(chunks, chunks[1:]):
        assert previous["text"][-40:] == nxt["text"][:40]
    assert str(chunks[-1]["text"]).endswith(text[-1])
    assert "tokens_method" in chunks[0]


def test_overlap_must_be_smaller_than_the_chunk(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "note.txt"
    source.write_text("a" * 500, encoding="utf-8")
    with pytest.raises(ConvertError, match="smaller than the chunk size"):
        chunk_markdown("a" * 500, max_chars=200, overlap=200)
    assert main(["convert", str(source), "--chunks", "--chunk-size", "200", "--overlap", "200"]) == 1
    assert "smaller than the chunk size" in capsys.readouterr().err


def test_cli_overlap_is_shared(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "note.txt"
    source.write_text("a" * 500, encoding="utf-8")
    assert main(["convert", str(source), "--chunks", "--chunk-size", "200", "--overlap", "30"]) == 0
    import json

    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert rows[0]["text"][-30:] == rows[1]["text"][:30]
    assert all(len(row["text"]) <= 200 for row in rows)


def test_heading_chunks_without_overlap_are_unchanged() -> None:
    text = "# Alpha\n\nalpha body\n\n## Beta\n\n" + ("beta " * 80)
    chunks = chunk_markdown(text, max_chars=200, by_heading=True, overlap=0)
    assert [chunk["heading"] for chunk in chunks[:2]] == ["Alpha", "Beta"]
    assert all(int(chunk["chars"]) <= 200 for chunk in chunks)


def test_token_count_falls_back_and_uses_a_fake_encoder(monkeypatch: pytest.MonkeyPatch) -> None:
    import dungmark.tokens as tokens

    monkeypatch.setattr(tokens, "_load_encoder", lambda: None)
    assert count_tokens("abcd") == (estimate_tokens("abcd"), "estimate")

    class Encoder:
        def encode(self, text: str) -> list[int]:
            return [1, 2, 3]

    monkeypatch.setattr(tokens, "_load_encoder", lambda: Encoder())
    assert count_tokens("hello") == (3, "tiktoken")

    class Broken:
        def encode(self, text: str) -> list[int]:
            raise RuntimeError("nope")

    monkeypatch.setattr(tokens, "_load_encoder", lambda: Broken())
    assert count_tokens("abcd") == (estimate_tokens("abcd"), "estimate")
    reset_token_counter()


def test_tiktoken_extra_when_installed() -> None:
    pytest.importorskip("tiktoken")
    reset_token_counter()
    count, method = count_tokens("hello world")
    if method != "tiktoken":
        pytest.skip("tiktoken encoding could not be loaded")
    assert count >= 1
    reset_token_counter()


def test_roots_block_escape_and_allow_inside(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    inside = tmp_path / "in"
    outside = tmp_path / "out"
    inside.mkdir()
    outside.mkdir()
    (inside / "a.txt").write_text("yes", encoding="utf-8")
    secret = outside / "secret.txt"
    secret.write_text("hidden", encoding="utf-8")
    monkeypatch.setenv("DUNGMARK_ROOTS", str(inside))
    assert "yes" in convert_path(inside / "a.txt").body
    with pytest.raises(ConvertError) as denied:
        convert_path(secret)
    assert denied.value.code == "path_forbidden"
    link = inside / "link.txt"
    link.symlink_to(secret)
    with pytest.raises(ConvertError) as linked:
        convert_path(link)
    assert linked.value.code == "path_forbidden"
    monkeypatch.setenv("DUNGMARK_ROOTS", os.pathsep.join((str(inside), str(outside))))
    assert "hidden" in convert_path(secret).body


def test_folder_output_must_stay_inside_roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from dungmark.batch import convert_folder

    inside = tmp_path / "in"
    inside.mkdir()
    (inside / "a.txt").write_text("hi", encoding="utf-8")
    monkeypatch.setenv("DUNGMARK_ROOTS", str(inside))
    with pytest.raises(ConvertError) as exc:
        convert_folder(inside, output_dir=tmp_path / "out")
    assert exc.value.code == "path_forbidden"


def test_empty_roots_do_not_restrict(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("open", encoding="utf-8")
    monkeypatch.setenv("DUNGMARK_ROOTS", "   ")
    assert "open" in convert_path(path).body


def test_file_size_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "big.txt"
    path.write_text("abcdef", encoding="utf-8")
    monkeypatch.setenv("DUNGMARK_MAX_BYTES", "4")
    with pytest.raises(ConvertError) as exc:
        convert_path(path)
    assert exc.value.code == "too_large"
    monkeypatch.setenv("DUNGMARK_MAX_BYTES", "nope")
    with pytest.raises(ConvertError) as bad:
        convert_path(path)
    assert bad.value.code == "invalid_argument"
