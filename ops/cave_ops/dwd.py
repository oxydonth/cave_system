"""The weather warnings' configuration, ``dwd.yaml``: what it needs beside ``optional_file.py``.

Concept sections 4.2, 4.5 and 22.5. With ``pollen:`` the file names a region together with kinds
of pollen (rule U21 of section 22.7): the file, its applied copy and the copy that is validated
have mode 0600, as the bins' files (``bins.py``), also a file or a copy that is there already.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from . import nofollow, optional_file
from .bins import left_to_root, tighten

if TYPE_CHECKING:
    from .context import Context
    from .integrations import Integration, Others, Verdict

# Said of a ``dwd.yaml`` that others may read: it is not for every user of the server.
HOLDS: Final = "may hold private settings"


def validate(
    ctx: Context, row: Integration, content: bytes, label: str, heating: bytes, others: Others
) -> Verdict:
    """As ``optional_file.validate``, after taking the edited file from others."""
    tighten(ctx, row.edited(ctx.paths), HOLDS)
    return optional_file.validate(ctx, row, content, label, heating, others)


def validation_result(ctx: Context, row: Integration) -> Verdict:
    """As ``optional_file.validation_result``; it takes the edited file from others too."""
    return optional_file.validation_result(ctx, row, validate)


def store_applied(ctx: Context, row: Integration, content: bytes | None) -> bool:
    """As ``optional_file.store_applied``, and a copy that an earlier release wrote, readable for
    every user of the server or left to root, is put right."""
    target = row.applied(ctx.paths)
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    unchanged = nofollow.holds(target, ctx.paths.data, content)
    if unchanged and not left_to_root(ctx, target):
        # One an earlier release wrote, readable for every user of the server.
        tighten(ctx, target, HOLDS)
        return False
    nofollow.replace(
        target, ctx.paths.data, content, row.mode, f".{row.key}-", directory_owner=True
    )
    return not unchanged
