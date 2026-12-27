"""The values of the update record, a snapshot's manifest and the restore marker that root passes
on as they are.

These files are in ``CAVE_DATA/.cave/ops/``, and root writes nothing into them but values it made
itself: commits as ``git rev-parse --verify`` printed them, the name of a snapshot as
``_update_state.take_snapshot`` makes it, state entries as ``_server.state_entries`` lists them,
and the names ``restore`` gives the directory and the copies of ``.env`` and
``compose.override.yaml`` that keep the state from before. Root later passes a commit to Git and
joins a name to its directory, to read, rename or remove what it names. So a value of any other form
means a damaged file, which is then read as one that could not be read
(``… could not be read (<place> is not …)``): no such value reaches Git or becomes a path.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from ..texts import msg

COMMIT = re.compile(r"[0-9a-f]{40}")
"""A commit as ``git rev-parse --verify`` writes it into the record."""
SNAPSHOT = re.compile(r"\d{4}-[A-Za-z0-9._-]{1,80}")
"""A snapshot's name as ``take_snapshot`` makes it: its number, then its label with every other
character replaced. One plain name: never ``.`` or ``..``, never with a ``/``."""
ASIDE = re.compile(r"before-restore-\d{8}T\d{6}Z(?:-\d+)?")
"""The directory in ``CAVE_DATA/.cave/ops/`` that holds the state from before a restore."""
STATE_ENTRY = re.compile(r"(?:\.cave/)?(?!\.{1,2}(?:\Z|/))[^/\x00]+")
"""A state entry as ``_server.state_entries`` names it, relative to ``CAVE_DATA``, since work
package 8: one name from the listing of ``CAVE_DATA`` (never ``.cave`` itself) or
``.cave/<one name>``; never empty, ``.`` or ``..``, never another ``/``, and never one of the
commands' own records in ``.cave`` (``_server.is_record``: ``.cave/ops``, ``.cave/lock``, …). It
is in a snapshot's manifest (``entries``, ``copied``) and in the restore marker
(``original_entries``)."""
ENV_BACKUP = re.compile(r"\.env\.before-restore-\d{8}T\d{6}Z(?:-\d+)?")
"""The copy of ``.env`` from before a restore, next to ``.env``."""
OVERRIDE_BACKUP = re.compile(r"compose\.override\.yaml\.before-restore-\d{8}T\d{6}Z(?:-\d+)?")
"""The copy of ``compose.override.yaml`` from before a restore, next to it."""


def matches(pattern: re.Pattern[str], value: Any) -> bool:
    """Whether ``value`` is a string of exactly the form ``pattern``."""
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def entries_problem(value: Any, place: str, is_record: Callable[[str], bool]) -> str | None:
    """What makes a list of state entries unreadable, by its place (``copied[2] is not …``), or
    ``None``. ``is_record`` tells a name in ``.cave`` that is one of the commands' own records
    (``_server.is_record``)."""
    if not isinstance(value, list):
        return msg("record.not_list", place=place)
    for index, entry in enumerate(value):
        if (
            entry == ".cave"
            or not matches(STATE_ENTRY, entry)
            or (entry.startswith(".cave/") and is_record(entry.removeprefix(".cave/")))
        ):
            return msg("record.not_entry", place=f"{place}[{index}]")
    return None


def switch_problem(switch: dict[str, Any], place: str) -> str | None:
    """What makes an update in flight unreadable, by its place (``switch.snapshot is not …``), or
    ``None``. ``place`` is where it is: ``switch`` in the record, ``superseded_update`` in a
    restore marker."""
    for name in ("from_commit", "to_commit"):
        if not matches(COMMIT, switch.get(name)):
            return f"{place}.{name} is not a full commit hash"
    for name in ("snapshot", "put_back"):
        snapshot = switch.get(name)
        if snapshot is not None and not matches(SNAPSHOT, snapshot):
            return f"{place}.{name} is not the name of a snapshot"
    return None


def marker_problem(series: dict[str, Any], is_record: Callable[[str], bool]) -> str | None:
    """What makes a restore marker unreadable, by its place, or ``None``. A marker without
    ``aside`` is one of an earlier version, which ``restore`` tells apart itself."""
    aside = series.get("aside")
    if aside is not None and not matches(ASIDE, aside):
        return "aside is not the name of a before-restore directory"
    backup = series.get("env_backup")
    if backup is not None and not matches(ENV_BACKUP, backup):
        return "env_backup is not the name of a copy of .env from before a restore"
    override = series.get("override_backup")
    if override is not None and not matches(OVERRIDE_BACKUP, override):
        return (
            "override_backup is not the name of a copy of compose.override.yaml from before a "
            "restore"
        )
    if "original_entries" in series:
        bad = entries_problem(series["original_entries"], "original_entries", is_record)
        if bad is not None:
            return bad
    superseded = series.get("superseded_update")
    if superseded is None:
        return None
    if not isinstance(superseded, dict):
        return "superseded_update is not an update in flight"
    return switch_problem(superseded, "superseded_update")
