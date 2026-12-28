"""The weather warnings' configuration: validating ``dwd.yaml`` and storing its applied copy.

Concept sections 4.2, 4.5 and 22.5: the edited file is ``cave/dwd.yaml``, optional; the
applied copy ``cave/.applied/dwd.yaml`` is the only file ``cave_dwd`` reads, and a home
without weather warnings has neither. With ``pollen:`` the file names a region together with
kinds of pollen (rule U21 of section 22.7): the file, its applied copy and the copy that is
validated have mode 0600, as the bins' files (``bins.py``). The validator is
``python -m custom_components.cave_dwd.validate <file>``, run in a one-off Home Assistant
container with ``/config`` as the working directory. This module only runs it through the runner
and never imports it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from . import nofollow
from .bins import left_to_root, tighten
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

VALIDATOR_MODULE = "custom_components.cave_dwd.validate"
STAGED_PREFIX = ".validating-"
# Said of a ``dwd.yaml`` that others may read: it is not for every user of the server.
HOLDS: Final = "may hold private settings"


def validate(ctx: Context, content: bytes, label: str) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``dwd.yaml``.

    They are staged in ``cave/`` under a name of their own for this run and removed afterwards,
    so that the file a person saves meanwhile is not the one judged. Returns the validator's
    result and its messages, with the staged name replaced by ``label``.
    """
    tighten(ctx, ctx.paths.edited("dwd"), HOLDS)
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        name = staging.add(content, STAGED_PREFIX, ".yaml", 0o600)
        container_file = f"{CONTAINER_CONFIG}/cave/{name}"
        result = run_in_homeassistant(
            ctx, ["-m", VALIDATOR_MODULE, container_file], workdir=CONTAINER_CONFIG
        )
    lines = (line.rstrip().replace(container_file, label) for line in result.output.splitlines())
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``dwd.yaml``, for ``update``'s and ``restore``'s check of a release."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(paths.applied("dwd"), paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, content, str(paths.applied("dwd")))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, atomically, or remove the copy for ``None`` (the
    weather warnings were taken out). Returns whether anything changed. Validate first: ``apply``
    does."""
    target = ctx.paths.applied("dwd")
    if content is None:
        return nofollow.remove(target, ctx.paths.data)
    unchanged = nofollow.holds(target, ctx.paths.data, content)
    if unchanged and not left_to_root(ctx, target):
        # One an earlier release wrote, readable for every user of the server.
        tighten(ctx, target, HOLDS)
        return False
    nofollow.replace(target, ctx.paths.data, content, 0o600, ".dwd-", directory_owner=True)
    return not unchanged
