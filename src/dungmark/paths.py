"""Resolve paths and keep them inside DUNGMARK_ROOTS when that variable is set."""

from __future__ import annotations

import os
from pathlib import Path

from dungmark.errors import ConvertError


def allowed_roots() -> list[Path] | None:
    """Return configured roots, or None when access is not restricted.

    An empty or whitespace-only ``DUNGMARK_ROOTS`` means no restriction.
    Entries are separated by the platform path separator and resolved from
    the process working directory.
    """
    raw = os.environ.get("DUNGMARK_ROOTS", "")
    parts = [part.strip() for part in raw.split(os.pathsep) if part.strip()]
    if not parts:
        return None
    return [Path(part).expanduser().resolve() for part in parts]


def ensure_allowed(path: Path, *, write: bool = False) -> Path:
    """Resolve ``path`` and reject it when it sits outside the configured roots.

    Symlinks are resolved, so a link inside a root that points outside is refused.
    """
    try:
        resolved = path.expanduser().resolve()
    except OSError as exc:
        raise ConvertError(f"Could not resolve {path}: {exc.strerror or exc}", code="invalid_path") from exc
    roots = allowed_roots()
    if roots is None:
        return resolved
    for root in roots:
        if resolved == root or _is_within(resolved, root):
            return resolved
    action = "write" if write else "read"
    raise ConvertError(
        f"Refusing to {action} {resolved}: it is outside DUNGMARK_ROOTS.",
        code="path_forbidden",
    )


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True
