"""Rough token estimate. Not a model tokenizer."""


def estimate_tokens(text: str) -> int:
    """About four characters per token, rounded up.

    This matches the usual English rule of thumb. It is not tiktoken and it
    is not exact for any particular model.
    """
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)
