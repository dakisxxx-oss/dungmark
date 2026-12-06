"""Convert documents to Markdown for language models."""

from dungmark.convert import convert, convert_path, convert_url
from dungmark.result import Document
from dungmark.version import __version__

__all__ = ["Document", "__version__", "convert", "convert_path", "convert_url"]
