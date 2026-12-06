"""HTML to Markdown with the standard library. Script and style are dropped."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from dungmark.converters.text import read_text
from dungmark.tables import markdown_table

_SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head"}
_VOID = {"br", "img", "hr", "meta", "link", "input", "source", "wbr", "col", "area", "base", "embed"}
_BR = "\u2028"


class _Node:
    def __init__(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tag = tag
        self.attrs = {key.lower(): (value or "") for key, value in attrs}
        self.children: list[_Node | str] = []


class _Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("document", [])
        self.stack = [self.root]
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.skip:
            if tag in _SKIP:
                self.skip += 1
            return
        if tag in _SKIP:
            self.skip = 1
            return
        node = _Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP and self.skip:
            self.skip -= 1
            return
        if self.skip or tag in _VOID:
            return
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data: str) -> None:
        if self.skip or not data:
            return
        self.stack[-1].children.append(data)


def convert_html(path: Path) -> tuple[str, list[str]]:
    parser = _Builder()
    parser.feed(read_text(path))
    parser.close()
    body = _blocks(parser.root).strip()
    return body, []


def _blocks(node: _Node) -> str:
    tag = node.tag
    if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(tag[1])
        text = _inline(node.children)
        return f"{'#' * level} {text}" if text else ""
    if tag == "p":
        return _inline(node.children)
    if tag == "pre":
        code = _raw(node).strip("\n")
        return f"```\n{code}\n```" if code else ""
    if tag == "blockquote":
        inner = _blocks_of(node).strip()
        if not inner:
            return ""
        return "\n".join(f"> {line}" if line else ">" for line in inner.splitlines())
    if tag in {"ul", "ol"}:
        return _list(node, ordered=tag == "ol")
    if tag == "table":
        return markdown_table(_table_rows(node))
    if tag == "hr":
        return "---"
    if tag == "li":
        return _inline(node.children)
    return _blocks_of(node)


def _blocks_of(node: _Node) -> str:
    parts: list[str] = []
    for child in node.children:
        if isinstance(child, str):
            text = _inline([child])
            if text:
                parts.append(text)
            continue
        rendered = _blocks(child).strip()
        if rendered:
            parts.append(rendered)
    return "\n\n".join(parts)


def _list(node: _Node, *, ordered: bool) -> str:
    items: list[str] = []
    number = 1
    for child in node.children:
        if not isinstance(child, _Node) or child.tag != "li":
            continue
        text = _blocks(child).strip()
        if not text:
            continue
        prefix = f"{number}. " if ordered else "- "
        number += 1
        lines = text.splitlines()
        items.append(prefix + lines[0])
        pad = " " * len(prefix)
        items.extend(pad + line if line else "" for line in lines[1:])
    return "\n".join(items)


def _table_rows(node: _Node) -> list[list[str]]:
    rows: list[list[str]] = []

    def walk(current: _Node) -> None:
        for child in current.children:
            if not isinstance(child, _Node):
                continue
            if child.tag == "tr":
                cells = [
                    _inline(cell.children)
                    for cell in child.children
                    if isinstance(cell, _Node) and cell.tag in {"td", "th"}
                ]
                if cells:
                    rows.append(cells)
            else:
                walk(child)

    walk(node)
    return rows


def _inline(children: list[_Node | str]) -> str:
    parts: list[str] = []
    for child in children:
        if isinstance(child, str):
            parts.append(child)
        else:
            parts.append(_inline_node(child))
    raw = "".join(parts).replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    raw = raw.replace("\n", " ")
    raw = re.sub(r" {2,}", " ", raw)
    raw = raw.replace(_BR, "\n")
    return raw.strip()


def _inline_node(node: _Node) -> str:
    tag = node.tag
    if tag in {"strong", "b"}:
        text = _inline(node.children)
        return f"**{text}**" if text else ""
    if tag in {"em", "i"}:
        text = _inline(node.children)
        return f"*{text}*" if text else ""
    if tag == "code":
        text = _inline(node.children)
        return f"`{text}`" if text else ""
    if tag == "a":
        label = _inline(node.children)
        href = node.attrs.get("href", "").strip()
        if href and label:
            return f"[{label}]({href})"
        return label or href
    if tag == "br":
        return _BR
    if tag == "img":
        alt = node.attrs.get("alt", "").strip()
        src = node.attrs.get("src", "").strip()
        if src:
            return f"![{alt}]({src})"
        return f"![{alt}]" if alt else ""
    if tag in {"ul", "ol", "table", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "p", "div"}:
        return _blocks(node)
    return _inline(node.children)


def _raw(node: _Node) -> str:
    parts: list[str] = []

    def walk(current: _Node | str) -> None:
        if isinstance(current, str):
            parts.append(current)
            return
        for child in current.children:
            walk(child)

    walk(node)
    return "".join(parts)
