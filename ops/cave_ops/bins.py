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

With the field ``form``, ``bins.yaml`` holds the address too (rule T12): the file, its applied copy
and the copy that is validated have mode 0600, and the dates file holds a change mark, a random
value made anew when what the city is asked changes (rule T8).
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import shlex
import stat
from typing import TYPE_CHECKING, Any, Final

from . import nofollow
from .container import run_in_homeassistant
from .heating import refused
from .nofollow import NotRegularFile
from .paths import CONTAINER_CONFIG
from .runner import Result

if TYPE_CHECKING:
    from pathlib import Path

    from .context import Context

VALIDATOR_MODULE = "custom_components.cave_bins.validate"
STAGED_PREFIX = ".validating-"
# One byte more than the validator takes, so that it can say that a calendar is too large.
READ_AT_MOST: Final = 2 * 1024 * 1024 + 1
AGAIN: Final = "a changed `match` or a new bin needs the calendar again"
FROM_FORM: Final = "the server fetches the dates from the city's form by itself"


def _stranger_to_its_directory(ctx: Context, path: Path, fd: int) -> tuple[int, int] | None:
    """The owner of ``path``'s directory when the opened file ``fd`` is another user's."""
    directory = nofollow.open_directory(path.parent, ctx.paths.data)
    try:
        owner = os.fstat(directory)
    finally:
        os.close(directory)
    return None if os.fstat(fd).st_uid == owner.st_uid else (owner.st_uid, owner.st_gid)


def left_to_root(ctx: Context, path: Path) -> bool:
    """Whether this command runs as root and ``path`` is a file of another user than its
    directory: what an earlier release left there after ``sudo ./cave apply``."""
    if os.geteuid() != 0:
        return False
    try:
        fd = nofollow.open_file(path, ctx.paths.data)
    except OSError:
        return False
    try:
        return _stranger_to_its_directory(ctx, path, fd) is not None
    finally:
        os.close(fd)


def tighten(ctx: Context, path: Path, holds: str) -> None:
    """Take from others a file that ``holds`` what is not theirs: mode 0600, never through a
    link. A file of another user than its directory keeps its mode: at 0600 the service user
    could not read it, and no ``apply`` would run. Its owner is never changed; the ``chown`` to
    run is named, also when the mode is 0600 already. A file that is not there or cannot be
    opened is left to whoever reads it."""
    try:
        fd = nofollow.open_file(path, ctx.paths.data)
    except OSError:
        return
    try:
        others = stat.S_IMODE(os.fstat(fd).st_mode) & 0o177
        owner = _stranger_to_its_directory(ctx, path, fd)
        if owner is not None:
            ctx.warn(
                (
                    f"{path} {holds} and others may read it. Its mode stays, because it belongs "
                    "to another user than its directory. "
                    if others
                    else f"{path} {holds} and belongs to another user than its directory, so the "
                    "directory's owner may not be able to read it. "
                )
                + f"Run `sudo chown {owner[0]}:{owner[1]} {shlex.quote(str(path))}`, then "
                "`./cave apply`."
            )
            return
        if not others:
            return
        try:
            os.fchmod(fd, 0o600)
        except OSError as error:
            ctx.warn(
                f"{path} {holds} and others may read it, but its mode could not be changed "
                f"({error.strerror}). Run `chmod 600` on it as its owner."
            )
        else:
            ctx.say(f"{path} {holds}: its mode is now 0600.")
    finally:
        os.close(fd)


def validate(ctx: Context, content: bytes, label: str) -> tuple[Result, tuple[str, ...]]:
    """Validate exactly these bytes of ``bins.yaml`` (``parcels.validate``'s way). The calendar
    is not looked at."""
    tighten(ctx, ctx.paths.edited("bins"), "may hold the home's address")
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
    """The applied ``bins.yaml``, for ``update``'s and ``restore``'s check of a release."""
    paths = ctx.paths
    try:
        content = nofollow.read_bytes(paths.applied("bins"), paths.data)
    except NotRegularFile as error:
        return refused(error)
    return validate(ctx, content, str(paths.applied("bins")))


def store_applied(ctx: Context, content: bytes | None) -> bool:
    """Store ``content`` as the applied copy, set the change mark and take the calendar's dates,
    or remove both files for ``None``. Returns whether anything changed. Validate first:
    ``apply`` does."""
    paths = ctx.paths
    if content is None:
        dates = nofollow.remove(paths.bins_dates, paths.data)
        return nofollow.remove(paths.applied("bins"), paths.data) or dates
    changed = not nofollow.holds(paths.applied("bins"), paths.data, content)
    marked = False
    if changed:
        # Before the copy is replaced: after a stop in between, the next run sees the difference
        # again.
        marked = _set_mark(ctx, content)
    if changed or left_to_root(ctx, paths.applied("bins")):
        nofollow.replace(
            paths.applied("bins"), paths.data, content, 0o600, ".bins-", directory_owner=True
        )
    else:
        tighten(ctx, paths.applied("bins"), "may hold the home's address")
    return _take_calendar(ctx, changed) or marked or changed


def _read_calendar(ctx: Context) -> bytes:
    """The calendar, never through a link, with its mode tightened to 0600 (T7)."""
    path = ctx.paths.bins_calendar
    fd = nofollow.open_file(path, ctx.paths.data)
    with os.fdopen(fd, "rb") as handle:
        tighten(ctx, path, "holds the home's address")
        return handle.read(READ_AT_MOST)


def _dates_file(ctx: Context) -> dict[str, Any]:
    """The dates file as it is, or an empty one."""
    try:
        found = json.loads(nofollow.read_bytes(ctx.paths.bins_dates, ctx.paths.data))
    except (OSError, ValueError, RecursionError):
        found = None
    if not isinstance(found, dict) or not isinstance(found.get("bins"), dict):
        return {"bins": {}, "version": 1}
    return found


def _store_dates(ctx: Context, data: dict[str, Any]) -> bool:
    """Written as the integration's ``dates.dumps`` writes it; whether it changed."""
    paths = ctx.paths
    content = (json.dumps(data, indent=1, sort_keys=True) + "\n").encode("utf-8")
    if nofollow.holds(paths.bins_dates, paths.data, content):
        return False
    nofollow.replace(paths.bins_dates, paths.data, content, 0o644, ".bins-")
    return True


def _set_mark(ctx: Context, content: bytes) -> bool:
    """The change mark for a new ``content`` (rule T8): with ``form``, a new one when what the
    city is asked changed; without, none. Whether the dates file changed."""
    paths = ctx.paths
    try:
        with nofollow.Staging(paths.ha_config / "cave", paths.data) as staging:
            name = staging.add(content, STAGED_PREFIX, ".yaml", 0o600)
            result = run_in_homeassistant(
                ctx,
                [
                    "-m",
                    VALIDATOR_MODULE,
                    f"{CONTAINER_CONFIG}/cave/{name}",
                    "--changes",
                    f"{CONTAINER_CONFIG}/cave/.applied/bins.yaml",
                ],
                workdir=CONTAINER_CONFIG,
            )
    except NotRegularFile:
        result = None
    answer = _answer(result) if result is not None and result.ok else None
    if answer is None:
        # Not told: a new mark at worst asks the city once more; a home without form ignores it.
        answer = {"form": b"form" in content, "changed": True}
    data = _dates_file(ctx)
    if not answer.get("form"):
        if data.pop("mark", None) is None:
            return False
    elif answer.get("changed") or not isinstance(data.get("mark"), str):
        data["mark"] = secrets.token_hex(16)
    else:
        return False
    return _store_dates(ctx, data)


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
    mark = _dates_file(ctx).get("mark")
    if not os.path.lexists(paths.bins_calendar):
        if config_changed:
            ctx.say(f"There is no {name}: {FROM_FORM if mark else AGAIN}.")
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
    data = json.loads(str(answer["dates"]))
    if mark:
        data["mark"] = mark
    return _store_dates(ctx, data)


# The words of rule T11, as ``status`` says them.
PROBLEMS: Final = {
    "unreachable": "it could not be reached",
    "refused": "it refused to answer",
    "form_changed": "it is not as expected",
    "street_unknown": "the street is not in its list",
    "not_a_calendar": "it gave out no calendar",
    "bin_missing": "its calendar lacks a bin",
    "ends_earlier": "a calendar ends earlier than the dates before it, not taken",
}


def note(ctx: Context) -> str | None:
    """What ``status`` adds to the file's line: until when the dates reach, from the entity."""
    try:
        client = ctx.ha()
        state = None if client is None else client.get_state("sensor.cave_bins")
    except Exception:  # a note of the status, never the status itself
        state = None
    if state is None:
        return None
    attributes = state.get("attributes", {})
    last = attributes.get("last_date")
    form = ""
    if problem := attributes.get("problem"):
        form += f"; the city's form: {PROBLEMS.get(problem, 'failed')}"
    if unknown := attributes.get("unknown_entries"):
        form += f"; entries ahead that fit no bin: {int(unknown)}"
    if state.get("state") == "unavailable":
        # While Home Assistant starts, also with dates that are sound.
        return "Home Assistant is not ready to say until when the dates reach"
    if state.get("state") == "unknown":
        return (
            "no dates left: put a new calendar there as cave/bins.ics and run `./cave apply`" + form
        )
    return f"the dates reach until {last}{form}"
