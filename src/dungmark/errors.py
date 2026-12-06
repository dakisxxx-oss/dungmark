"""Errors a caller can show to a person or an agent."""


class ConvertError(Exception):
    """The file or URL could not be converted.

    ``code`` is a stable token for MCP clients. The message is meant to be
    printed as-is. It names the missing extra when a format needs one, and it
    does not include a traceback.
    """

    def __init__(self, message: str, *, code: str = "convert_failed") -> None:
        super().__init__(message)
        self.code = code
