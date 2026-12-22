"""The bins' configuration and calendar: ``bins.yaml``, its applied copy, and the dates taken
from ``bins.ics`` (concept sections 4.2, 4.5 and 21).

The edited file is ``cave/bins.yaml``, optional; the applied copy is ``cave/.applied/bins.yaml``
and, beside it, ``bins-dates.json`` with bin ids and dates only. The calendar ``cave/bins.ics``
holds the home's address: only ``store_applied`` reads it (``./cave apply``, and ``demo``'s own),
never ``update`` or ``restore``. It hands it to the validator on standard input, so that no
address is in a process's arguments, and prints only what the validator says about it, which
quotes nothing of an entry (rule T7). The validator is
``python -m custom_components.cave_bins.validate``, run in a one-off Home Assistant container; this
module never imports it.
"""

from __future__ import annotations

import base64
import json
import os
import stat
from typing import TYPE_CHECKING, Any, Final

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG
from .runner import Result

if TYPE_CHECKING:
    from .context import Context

VALIDATOR_MODULE = "custom_components.cave_bins.validate"
STAGED_PREFIX = ".validating-"
# One byte more than the validator takes, so that it can say that a calendar is too large.
READ_AT_MOST: Final = 2 * 1024 * 1024 + 1
AGAIN: Final = "a changed `match` or a new bin needs the calendar again"


def validate(ctx: Context, content: bytes, label: str) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``bins.yaml`` (``parcels.validate``'s way). The calendar
    is not looked at."""
    try:
        staging = nofollow.Staging(ctx.paths.ha_config / "cave", ctx.paths.data)
    except NotRegularFile as error:
        return refused(error)
    with staging:
        name = staging.add(content, STAGED_PREFIX, ".yaml", 0o644)
        container_file = f"{CONTAINER_CONFIG}/cave/{name}"
        result = run_in_homeassistant(
            ctx, ["-m", VALIDATOR_MODULE, container_file], workdir=CONTAINER_CONFIG
        )
    lines = (line.rstrip().replace(container_file, label) for line in result.output.splitlines())
    return result, tuple(line for line in lines if line.strip())


def validation_result(ctx: Context) -> tuple[Result, tuple[str, ...]]:
    """The applied ``bins.yaml``, for ``update``'s and ``restore``'s check of a release."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(paths.bins_applied, paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, content, str(paths.bins_applied))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy and take the calendar's dates, or remove both for
    ``None``. Returns whether anything changed. Validate first: ``apply`` does."""
    paths = ctx.paths
    if content is None:
        dates = nofollow.remove(paths.bins_dates, paths.data)
        return nofollow.remove(paths.bins_applied, paths.data) or dates
    changed = not nofollow.holds(paths.bins_applied, paths.data, content)
    if changed:
        nofollow.replace(paths.bins_applied, paths.data, content, 0o644, ".bins-")
    return _take_calendar(ctx, changed) or changed


def _read_calendar(ctx: Context) -> bytes:
    """The calendar, never through a link, with its mode tightened to 0600 (T7)."""
    path = ctx.paths.bins_calendar
    fd = nofollow.open_file(path, ctx.paths.data)
    with os.fdopen(fd, "rb") as handle:
        mode = stat.S_IMODE(os.fstat(handle.fileno()).st_mode)
        if mode & 0o177:
            try:
                os.fchmod(handle.fileno(), 0o600)
            except OSError as error:
                ctx.warn(
                    f"{path} holds the home's address and others may read it, but its mode could "
                    f"not be changed ({error.strerror}). Run `chmod 600` on it as its owner."
                )
            else:
                ctx.say(f"{path} holds the home's address: its mode is now 0600.")
        return handle.read(READ_AT_MOST)


def _answer(result: Result) -> dict[str, Any] | None:
    for line in reversed(result.stdout.splitlines()):
        if line.startswith("{"):
            try:
                found = json.loads(line)
            except ValueError:
                return None
            return found if isinstance(found, dict) else None
    return None


def _take_calendar(ctx: Context, config_changed: bool) -> bool:
    """Take the dates of ``cave/bins.ics`` (rule T5); whether the dates file changed. A calendar
    that cannot be taken is a warning and leaves the dates as they were."""
    paths = ctx.paths
    name = "cave/bins.ics"
    if not os.path.lexists(paths.bins_calendar):
        if config_changed:
            ctx.say(f"There is no {name}: {AGAIN}.")
        return False
    try:
        calendar = _read_calendar(ctx)
    except OSError as error:
        ctx.warn(
            f"{name} is not taken: it is a link or cannot be read ({error.strerror}). The dates "
            "stay as they were."
        )
        return False
    dates = f"{CONTAINER_CONFIG}/cave/.applied/bins-dates.json"
    applied = f"{CONTAINER_CONFIG}/cave/.applied/bins.yaml"
    result = run_in_homeassistant(
        ctx,
        ["-m", VALIDATOR_MODULE, applied, "--calendar", "--dates", dates],
        workdir=CONTAINER_CONFIG,
        input_text=base64.b64encode(calendar).decode("ascii"),
    )
    answer = _answer(result) if result.ok else None
    if answer is None:
        ctx.warn(
            f"{name} could not be read (exit status {result.returncode}). The dates stay as they "
            "were; run `./cave apply` again."
        )
        return False
    lines = [str(line) for line in answer.get("lines", [])]
    if not answer.get("taken"):
        for line in lines:
            ctx.warn(line)
        ctx.warn(f"The dates stay as they were: {name} was not taken.")
        return False
    for line in lines:
        ctx.say(line)
    content = str(answer["dates"]).encode("utf-8")
    if nofollow.holds(paths.bins_dates, paths.data, content):
        return False
    nofollow.replace(paths.bins_dates, paths.data, content, 0o644, ".bins-")
    return True


def note(ctx: Context) -> str | None:
    """What ``status`` adds to the file's line: until when the dates reach, from the entity."""
    try:
        client = ctx.ha()
        state = None if client is None else client.get_state("sensor.cave_bins")
    except Exception:  # a note of the status, never the status itself
        state = None
    if state is None:
        return None
    last = state.get("attributes", {}).get("last_date")
    if state.get("state") == "unavailable":
        # While Home Assistant starts, also with dates that are sound.
        return "Home Assistant is not ready to say until when the dates reach"
    if state.get("state") == "unknown":
        return "no dates left: put a new calendar there as cave/bins.ics and run `./cave apply`"
    return f"the dates reach until {last}"
