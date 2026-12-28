"""The floor plan's configuration, ``plan.yaml``: what it needs beside ``optional_file.py``.

Concept sections 4.2, 4.4, 4.5 and 6 (work package 68). The rooms, lamps, machines and cameras the
plan places must be those of the files it is applied with.

``--edited`` marks the file as a person edits it: an old version of the format is then refused.
The check of an *applied* copy (``validation_result``) leaves it out, so that a home whose applied
copy is version 1 still updates and restores (work package 70).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from . import nofollow, optional_file
from .optional_file import store_applied, validation_result

if TYPE_CHECKING:
    from .context import Context
    from .integrations import Integration, Others, Verdict

__all__ = ["note", "store_applied", "validate", "validation_result"]


def validate(
    ctx: Context, row: Integration, content: bytes, label: str, heating: bytes, others: Others
) -> Verdict:
    """As ``optional_file.validate``, for the file as a person edits it."""
    return optional_file.validate(ctx, row, content, label, heating, others, ["--edited"])


VERSION_ONE = re.compile(rb"^version:[ \t]*1[ \t]*(#.*)?\r?$", re.MULTILINE)


def note(ctx: Context) -> str | None:
    """What ``cave status`` adds to the plan's line: an applied copy of the old format, which
    ``cave update`` let through and the dashboard does not draw."""
    try:
        applied = nofollow.read_bytes(ctx.paths.applied("plan"), ctx.paths.data)
    except OSError:
        return None
    if VERSION_ONE.search(applied) is None:
        return None
    return (
        "the applied copy is version 1, which is not drawn: rewrite cave/plan.yaml as version 2 "
        "(docs/dashboard-and-notifications.md), then `./cave apply`"
    )
