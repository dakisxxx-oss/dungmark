"""One conversion, rendered with a small YAML front matter block."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from dungmark.tokens import count_tokens, estimate_tokens

_PLAIN = re.compile(r"[A-Za-z0-9_./:@+-]+")


@dataclass
class Document:
    source: str
    kind: str
    body: str
    warnings: list[str] = field(default_factory=list)
    truncated: bool = False
    title: str = ""

    @property
    def markdown(self) -> str:
        tokens, method = count_tokens(self.body)
        lines = [
            "---",
            f"source: {_yaml(self.source)}",
        ]
        if self.title:
            lines.append(f"title: {_yaml(self.title)}")
        lines.extend(
            [
                f"kind: {self.kind}",
                f"chars: {len(self.body)}",
                f"tokens_estimate: {estimate_tokens(self.body)}",
                f"tokens: {tokens}",
                f"tokens_method: {method}",
            ]
        )
        if self.truncated:
            lines.append("truncated: true")
        if self.warnings:
            lines.append("warnings:")
            for warning in self.warnings:
                lines.append(f"  - {_yaml(warning)}")
        lines.append("---")
        lines.append("")
        lines.append(self.body.rstrip())
        lines.append("")
        return "\n".join(lines)


def limit_body(body: str, max_chars: int) -> tuple[str, bool]:
    """Cut ``body`` so the returned string is at most ``max_chars`` long.

    ``max_chars`` of 0 means no limit. The truncation note is inside the budget.
    """
    if max_chars <= 0 or len(body) <= max_chars:
        return body, False
    note = f"\n\n[truncated at {max_chars} characters]"
    if max_chars <= len(note):
        return note[-max_chars:], True
    keep = body[: max_chars - len(note)].rstrip()
    return keep + note, True


def _yaml(value: str) -> str:
    if _PLAIN.fullmatch(value) and not value.startswith(("+", "-")):
        return value
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'
