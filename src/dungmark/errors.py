"""Errors a caller can show to a person or an agent."""


class ConvertError(Exception):
    """The file or URL could not be converted.

    The message is meant to be printed as-is. It names the missing extra when
    a format needs one, and it does not include a traceback.
    """
