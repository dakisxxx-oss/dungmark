"""Token counts. tiktoken when the extra is installed, otherwise a character estimate."""

from __future__ import annotations

from typing import Protocol

_encoder_cache: tuple[object | None] | None = None


class _Encoder(Protocol):
    def encode(self, text: str) -> list[int]: ...


def estimate_tokens(text: str) -> int:
    """About four characters per token, rounded up.

    This matches the usual English rule of thumb. It is not a model tokenizer.
    """
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def count_tokens(text: str) -> tuple[int, str]:
    """Return ``(count, method)``.

    ``method`` is ``tiktoken`` when the ``tokens`` extra is installed and the
    ``cl100k_base`` encoding loads. Otherwise ``method`` is ``estimate`` and
    the count is :func:`estimate_tokens`.
    """
    if not text:
        return 0, "estimate" if _load_encoder() is None else "tiktoken"
    encoder = _load_encoder()
    if encoder is None:
        return estimate_tokens(text), "estimate"
    try:
        return len(encoder.encode(text)), "tiktoken"
    except Exception:
        return estimate_tokens(text), "estimate"


def reset_token_counter() -> None:
    """Drop the cached encoder. Tests use this to swap tiktoken in and out."""
    global _encoder_cache
    _encoder_cache = None


def _load_encoder() -> _Encoder | None:
    global _encoder_cache
    if _encoder_cache is not None:
        return _encoder_cache[0]  # type: ignore[return-value]
    try:
        import tiktoken
    except ImportError:
        _encoder_cache = (None,)
        return None
    try:
        encoder = tiktoken.get_encoding("cl100k_base")
    except Exception:
        _encoder_cache = (None,)
        return None
    _encoder_cache = (encoder,)
    return encoder
