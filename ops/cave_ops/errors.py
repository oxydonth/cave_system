"""Exceptions shared by every module."""

from __future__ import annotations

from .texts import Text


class CaveError(Exception):
    """An expected failure. ``cli.main`` prints the message and exits with status 1.

    Raise it with a message that tells the user what to do, not with a traceback in mind.
    """


def worded(error: BaseException) -> str:
    """What an exception says, for a message: the ``Text`` it was raised with, which keeps its
    translation, else its words as they are (the system's, git's)."""
    first = error.args[0] if error.args else None
    return first if isinstance(first, Text) else str(error)
