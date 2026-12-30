"""The two files the server writes, the request Home Assistant writes, and what the entry shows.

Pure Python without Home Assistant, so that every rule here is tested on its own
(``tests/cave_update/test_model.py``). The formats are those of concept section 4.6:

``release.json``
    What is installed and what an Install would install, the releases that failed, the notes,
    whether updates are automatic, whether the server can take a request (``button``) and the
    run under way (``run``). A file that is not one JSON object of format 1 with every key in its
    type makes the entity unavailable; a file that does not exist means that the server's units
    were never installed.
``last-request.json``
    What became of the last request the server took. One that cannot be read counts as none.
``request.json``
    One JSON object with exactly ``format``, ``kind``, ``release``, ``id``, ``requested_at`` and
    ``user``, written under a temporary name and renamed into place, so that the server only ever
    sees a whole request.
"""

from __future__ import annotations

import json
import math
import os
import re
import stat
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

from .shown import cleaned, cut, markdown_stranger

FORMAT: Final = 1
TAG: Final = re.compile(r"v[0-9]{4}\.[0-9]{2}\.[0-9]{2}\.[1-9][0-9]*")
HEX32: Final = re.compile(r"[0-9a-f]{32}")

BUTTON_STATES: Final = (
    "ready",
    "missing",
    "disabled",
    "failed",
    "outdated",
    "directories",
    "no-systemd",
)
RUN_KINDS: Final = ("nightly", "request", "recover", "manual")
STAGE_PERCENT: Final = {
    "checking": 10,
    "preparing": 30,
    "switching": 60,
    "starting": 80,
    "rolling-back": 90,
}
"""The stages of a run, in order, with the rough percentage the entry shows when the run does not
say how far it is (``Progress``; concept 4.6)."""
PERCENT_MAX: Final = 99
"""A run under way is never shown as finished."""
STEADY: Final = 0.8
"""The part of a step that the bar covers steadily in the step's usual time; it slows down
towards the rest, so that it still moves in a step that takes longer."""
WAITING: Final = "waiting"
"""The stage of an install request that waits to be taken or for the lock: 0 percent."""
CHECKING: Final = "checking"
CHECK_FINAL: Final = ("checked", "busy", "failed", "refused", "interrupted")

STALE: Final = timedelta(hours=5)
"""A run, an accepted install or a check that has not changed for longer has ended without a
word: the longest a run can last under its unit's timeouts."""
CHECK_SPACING: Final = timedelta(minutes=1)
"""At most one check a minute, counted from the end of the last one, as the server counts."""
REQUEST_MAX_AGE: Final = timedelta(minutes=10)
"""A request older than this is refused by the server; one found at setup is removed."""
FILE_OLD: Final = timedelta(days=1)
LAST_REQUEST_SHOWN: Final = timedelta(days=1)
SUMMARY_LIMIT: Final = 255
NOTE_LIMIT: Final = 120
SET_UP_COMMAND: Final = "sudo /opt/cave/scripts/provision-host.sh"
REQUEST_READ_LIMIT: Final = 1025
"""Bytes of a waiting request read for its id: the server refuses more than 1 KiB anyway."""


class FileProblem(Exception):
    """The release file is not one JSON object of a known format, or it is incomplete."""


# ---------------------------------------------------------------------------------- the files
@dataclass(frozen=True)
class Progress:
    """The step a run is at: where the bar stands at its beginning and at its end, in percent,
    when it began and how many seconds it usually takes."""

    start: float
    end: float
    since: datetime
    seconds: float

    def percent(self, now: datetime) -> int:
        """Where the bar stands ``now``: between the two, slower the longer the step takes."""
        usual = max((now - self.since).total_seconds(), 0.0) / self.seconds
        done = usual
        if usual > STEADY:
            done = 1 - (1 - STEADY) * math.exp(-(usual - STEADY) / (1 - STEADY))
        return min(int(self.start + (self.end - self.start) * done), PERCENT_MAX)


@dataclass(frozen=True)
class Run:
    """An update run under way, as the server wrote it."""

    kind: str
    id: str | None
    stage: str
    since: datetime
    progress: Progress | None = None
    """``None`` when the run does not say it: an earlier release's, or one that rolls back."""


@dataclass(frozen=True)
class Release:
    """The release file."""

    written: datetime
    checked: datetime | None
    installed: str | None
    latest: str | None
    failed: tuple[str, ...]
    notes: tuple[str, ...]
    notes_url: str
    auto_update: bool
    button: str
    concerned: tuple[str, ...]
    run: Run | None
    restarts: tuple[str, ...] | None = None
    """The services that installing ``latest`` restarts, as far as the server can tell before
    the install; ``None`` when it cannot, or the file is older than the key."""


@dataclass(frozen=True)
class LastRequest:
    """The last request file."""

    id: str | None
    kind: str | None
    release: str | None
    taken: datetime
    waiting: str | None
    outcome: str
    message: str
    newer: bool | None
    ended: datetime | None


def _time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("a time that is not a string")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("a time without its offset from UTC")
    return parsed


def _optional_time(value: object) -> datetime | None:
    return None if value is None else _time(value)


def _tag(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not TAG.fullmatch(value):
        raise ValueError("a release that is not a release tag")
    return value


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("a list that is not one of strings")
    return tuple(value)


def _progress(value: object) -> Progress | None:
    """The optional key ``progress`` of a run. One that is not as it should be counts as none:
    the bar then shows the stage, and nothing else depends on it."""
    if not isinstance(value, dict):
        return None
    numbers = [value.get(key) for key in ("from", "to", "seconds")]
    if not all(type(number) in (int, float) for number in numbers):
        return None
    try:
        start, end, seconds = (float(number) for number in numbers if number is not None)
        since = _time(value.get("since"))
    except ValueError, OverflowError:
        return None
    if not (0 <= start <= end <= 100 and 0 < seconds < math.inf):
        return None
    return Progress(start, end, since, seconds)


def _run(value: object) -> Run | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("a run that is not an object")
    kind, stage, ident = value.get("kind"), value.get("stage"), value.get("id")
    if kind not in RUN_KINDS or stage not in STAGE_PERCENT:
        raise ValueError("a run of an unknown kind or stage")
    if ident is not None and not (isinstance(ident, str) and HEX32.fullmatch(ident)):
        raise ValueError("a run whose id is not one")
    since, progress = _time(value.get("since")), _progress(value.get("progress"))
    return Run(str(kind), ident, str(stage), since, progress)


RELEASE_KEYS: Final = (
    "format",
    "written",
    "checked",
    "installed",
    "latest",
    "failed",
    "notes",
    "notes_url",
    "auto_update",
    "button",
    "run",
)


def _restarts(value: object) -> tuple[str, ...] | None:
    """The optional key ``restarts``: a list of service names, or unknown."""
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    return None


def parse_release(raw: bytes) -> Release:
    """The release file, or ``FileProblem`` saying what is wrong with it."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except UnicodeDecodeError, ValueError, RecursionError:
        raise FileProblem("not JSON") from None
    if not isinstance(data, dict):
        raise FileProblem("not one JSON object")
    if type(data.get("format")) is not int or data["format"] != FORMAT:
        raise FileProblem("of an unknown format")
    missing = [key for key in RELEASE_KEYS if key not in data]
    if missing:
        raise FileProblem(f"incomplete: no {', '.join(missing)}")
    try:
        failed = data["failed"]
        if not isinstance(failed, list) or not all(
            isinstance(item, dict) and isinstance(item.get("release"), str) for item in failed
        ):
            raise ValueError("failed is not a list of releases")
        button = data["button"]
        if not isinstance(button, dict) or button.get("state") not in BUTTON_STATES:
            raise ValueError("a button of an unknown state")
        if not isinstance(data["notes_url"], str):
            raise ValueError("notes_url is not a string")
        if not isinstance(data["auto_update"], bool):
            raise ValueError("auto_update is not true or false")
        return Release(
            written=_time(data["written"]),
            checked=_optional_time(data["checked"]),
            installed=_tag(data["installed"]),
            latest=_tag(data["latest"]),
            failed=tuple(_tag(item["release"]) or "" for item in failed),
            notes=_strings(data["notes"]),
            notes_url=data["notes_url"],
            auto_update=data["auto_update"],
            button=str(button["state"]),
            concerned=_strings(button.get("concerned", [])),
            run=_run(data["run"]),
            restarts=_restarts(data.get("restarts")),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise FileProblem(f"incomplete: {error}") from None


def parse_last_request(raw: bytes) -> LastRequest | None:
    """The last request file, or ``None`` when it cannot be read as one."""
    try:
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return None
        ident, kind, outcome = data.get("id"), data.get("kind"), data.get("outcome")
        if ident is not None and not (isinstance(ident, str) and HEX32.fullmatch(ident)):
            return None
        if kind not in ("install", "check", None) or not isinstance(outcome, str):
            return None
        release, waiting = data.get("release"), data.get("waiting")
        message, newer = data.get("message"), data.get("newer")
        return LastRequest(
            id=ident,
            kind=kind,
            release=release if isinstance(release, str) else None,
            taken=_time(data.get("taken")),
            waiting=waiting if isinstance(waiting, str) else None,
            outcome=outcome,
            message=message if isinstance(message, str) else "",
            newer=newer if isinstance(newer, bool) else None,
            ended=_optional_time(data.get("ended")),
        )
    except UnicodeDecodeError, ValueError, RecursionError, TypeError:
        return None


@dataclass(frozen=True)
class Files:
    """What the server's files say at one moment."""

    release: Release | None = None
    problem: str | None = None
    """Why the release file cannot be used; ``None`` when it can, or when it does not exist."""
    last: LastRequest | None = None
    waiting_id: str | None = None
    """The id of the request that waits to be taken; ``""`` when one waits whose id cannot be
    read; ``None`` when none waits."""


def read_files(status_dir: Path, request_dir: Path) -> Files:
    """Read the release file, the last request and whether a request waits. Blocking."""
    release: Release | None = None
    problem: str | None = None
    try:
        release = parse_release((status_dir / "release.json").read_bytes())
    except FileNotFoundError:
        pass
    except OSError as error:
        problem = f"cannot be read: {error.strerror or error}"
    except FileProblem as error:
        problem = str(error)
    try:
        last = parse_last_request((status_dir / "last-request.json").read_bytes())
    except OSError:
        last = None
    return Files(release, problem, last, waiting_request(request_dir))


def waiting_request(request_dir: Path) -> str | None:
    """The id of the request that waits to be taken; ``""`` if its id cannot be read; ``None``
    when none waits.

    Whatever lies there, this neither follows a link nor waits: only a regular file is opened,
    without following a link and without blocking, and at most ``REQUEST_READ_LIMIT`` bytes are
    read. A FIFO someone put there instead would otherwise hold the reading thread, and with it
    every later reading, until a writer came.
    """
    target = request_dir / "request.json"
    try:
        if not stat.S_ISREG(target.lstat().st_mode):
            return ""
        fd = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        return ""
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return ""
        raw = os.read(fd, REQUEST_READ_LIMIT)
    except OSError:
        return ""
    finally:
        os.close(fd)
    try:
        ident = json.loads(raw.decode("utf-8")).get("id")
    except UnicodeDecodeError, ValueError, AttributeError, RecursionError:
        return ""
    return ident if isinstance(ident, str) else ""


# ------------------------------------------------------------------------------- the request
def new_request(kind: str, release: str | None, user: str | None, now: datetime) -> dict[str, Any]:
    """A request in exactly its format (concept section 4.6)."""
    return {
        "format": FORMAT,
        "kind": kind,
        "release": release if kind == "install" else None,
        "id": uuid.uuid4().hex,
        "requested_at": now.astimezone(UTC).isoformat(timespec="seconds"),
        "user": user if user is not None and HEX32.fullmatch(user) else None,
    }


def write_request(request_dir: Path, request: dict[str, Any]) -> bool:
    """Put ``request`` in place as ``request.json``; ``False`` if a request is there already.

    Written under a temporary name of its own and renamed to ``request.json``, so that the server
    only ever sees a whole request. Home Assistant is the only writer and the caller holds the
    integration's lock, so the look before the rename is enough for none to be replaced.
    """
    target = request_dir / "request.json"
    if os.path.lexists(target):
        return False
    data = (json.dumps(request) + "\n").encode()
    temporary = request_dir / f".request-{request['id']}.tmp"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.rename(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return True


def withdraw(request_dir: Path, ident: str) -> bool | None:
    """Take back the request ``ident`` that was not taken in time.

    ``True``: removed, so the server never sees it and nothing will happen. ``False``: it was not
    there any more, so the server took it. ``None``: another request is there, left alone. The
    server's rename and this removal cannot both succeed (concept 4.6, "Withdrawal, exactly").
    """
    if waiting_request(request_dir) not in (ident, None):
        return None
    try:
        (request_dir / "request.json").unlink()
    except FileNotFoundError:
        return False
    return True


def remove_old_request(request_dir: Path, now: datetime) -> bool:
    """Remove a ``request.json`` older than 10 minutes, which the server would refuse anyway, so
    that one left behind by a restart never blocks Install; old temporary files of this
    integration go too. ``True`` when a request was removed."""
    removed = False
    try:
        names = os.listdir(request_dir)
    except OSError:
        return False
    for name in names:
        if name != "request.json" and not (name.startswith(".request-") and name.endswith(".tmp")):
            continue
        path = request_dir / name
        try:
            modified = datetime.fromtimestamp(path.lstat().st_mtime, UTC)
            if now - modified > REQUEST_MAX_AGE:
                path.unlink()
                removed = removed or name == "request.json"
        except OSError:
            continue
    return removed


# ----------------------------------------------------------------------- what the entry shows
@dataclass
class Memory:
    """What the integration itself remembers between readings."""

    pending_install: str | None = None
    """The id of the install request whose answer Install waits for."""
    pending_check: str | None = None
    """The id of the check request this integration wrote and the server has not answered."""
    check_written: datetime | None = None
    """When this integration last wrote a check request."""
    check_ended: datetime | None = None
    """When the last check this integration saw answered ended (the server's ``ended``)."""
    not_taken: dict[str, datetime] = field(default_factory=dict)
    """Requests withdrawn because the server did not take them in time: kind, when."""


def remember(files: Files, memory: Memory, now: datetime) -> None:
    """Bring what is remembered up to date with what the files now say."""
    last = files.last
    if last is not None and last.kind == "check" and last.ended is not None:
        memory.check_ended = max(last.ended, memory.check_ended or last.ended)
    if memory.pending_check is None:
        return
    answered = last is not None and last.id == memory.pending_check and last.outcome in CHECK_FINAL
    stale = memory.check_written is not None and now - memory.check_written > STALE
    if answered or stale:
        memory.pending_check = None


def run_active(release: Release | None, now: datetime) -> bool:
    run = release.run if release is not None else None
    return run is not None and now - run.since <= STALE


def run_stale(release: Release | None, now: datetime) -> bool:
    run = release.run if release is not None else None
    return run is not None and now - run.since > STALE


def install_waits(last: LastRequest | None, now: datetime) -> bool:
    """An install the server accepted and has not ended: it waits for the lock or runs."""
    return (
        last is not None
        and last.kind == "install"
        and last.outcome == "accepted"
        and now - last.taken <= STALE
    )


def update_running(files: Files, memory: Memory, now: datetime) -> bool:
    """A run under way, an accepted install that has not ended, or this integration's own
    Install that waits for its answer: then a check is skipped and Install refused."""
    return (
        run_active(files.release, now)
        or install_waits(files.last, now)
        or memory.pending_install is not None
    )


def check_under_way(files: Files, memory: Memory, now: datetime) -> bool:
    """A check this integration asked for that has no answer yet, or one the server took and
    has not ended."""
    if memory.pending_check is not None:
        return True
    last = files.last
    return (
        last is not None
        and last.kind == "check"
        and last.outcome == CHECKING
        and now - last.taken <= STALE
    )


def stage(files: Files, memory: Memory, now: datetime) -> str | None:
    """The stage the entry shows: the run's; ``waiting`` for an install that waits; ``checking``
    for a check, which is no progress."""
    release = files.release
    if release is not None and release.run is not None and run_active(release, now):
        return release.run.stage
    if install_waits(files.last, now) or memory.pending_install is not None:
        return WAITING
    if check_under_way(files, memory, now):
        return CHECKING
    return None


def in_progress(files: Files, memory: Memory, now: datetime) -> bool:
    """In progress while a run is under way or an install request waits; a check is not
    progress, so that it never blocks an Install."""
    return update_running(files, memory, now)


def percentage(files: Files, memory: Memory, now: datetime) -> int | None:
    """A rough guide while in progress: how far the run says it is, or its stage; ``None``
    otherwise."""
    if not in_progress(files, memory, now):
        return None
    run = files.release.run if files.release is not None else None
    if run is not None and run.progress is not None and run_active(files.release, now):
        return run.progress.percent(now)
    return STAGE_PERCENT.get(stage(files, memory, now) or WAITING, 0)


def busy(files: Files, memory: Memory, now: datetime) -> bool:
    """Something is under way that the entry follows closely, every 5 seconds."""
    return (
        update_running(files, memory, now)
        or check_under_way(files, memory, now)
        or files.waiting_id is not None
    )


def set_up(files: Files) -> bool:
    """The server can take a request: its release file says ``ready``."""
    return files.problem is None and files.release is not None and files.release.button == "ready"


def not_set_up_reason(files: Files, shown: Callable[[str], str] = str) -> str | None:
    """What is not set up, in a few words, each name in it as ``shown`` makes it; ``None`` when it
    is, under ``no-systemd``, or when the release file cannot be read (then nothing is known)."""
    release = files.release
    if files.problem is not None:
        return None
    if release is None:
        return "no release file"
    if release.button in ("ready", "no-systemd"):
        return None
    if release.concerned:
        return f"{release.button}: {', '.join(map(shown, release.concerned))}"
    return release.button


def needs_repair(files: Files) -> bool | None:
    """Whether the repair issue should exist; ``None`` when the release file cannot be read, so
    that nothing is known."""
    if files.problem is not None:
        return None
    return not_set_up_reason(files) is not None


def next_check(files: Files, memory: Memory) -> datetime | None:
    """From when another check may be written: one minute after the ``ended`` of the last check,
    or after this integration's own last check request if that has not ended; ``None`` when no
    check is known."""
    ends = [memory.check_ended]
    last = files.last
    if last is not None and last.kind == "check" and last.ended is not None:
        ends.append(last.ended)
    known = [end for end in ends if end is not None]
    end = max(known) if known else None
    written = memory.check_written
    if written is not None and (end is None or end < written):
        return written + CHECK_SPACING
    return None if end is None else end + CHECK_SPACING


HOME_ASSISTANT: Final = "homeassistant"
"""Home Assistant's Compose service (concept section 4.1)."""


def restart_text(release: Release | None, shown: Callable[[str], str] = str) -> str | None:
    """What installing ``latest`` restarts, in a sentence, each service's name in it as ``shown``
    makes it; ``None`` when nothing is offered."""
    if release is None or release.latest is None or release.latest == release.installed:
        return None
    restarts = release.restarts
    if restarts is None:
        return (
            "Installing may restart Home Assistant for about a minute; this page then reconnects "
            "by itself."
        )
    if HOME_ASSISTANT in restarts:
        return (
            "Installing restarts Home Assistant for about a minute; this page reconnects by itself."
        )
    if restarts:
        names = ", ".join(map(shown, restarts))
        return f"Installing should restart only {names}; Home Assistant should keep running."
    return "Installing should not restart Home Assistant: the release changes nothing it runs."


def release_notes(release: Release | None) -> str | None:
    """The notes as a list, as plain text: every sign is escaped, because the dialog reads
    Markdown. The first line names the release they belong to and the installed one, both from the
    same reading of the release file as the notes: Home Assistant's dialog fetches the notes once,
    when it opens, and keeps them while the offer changes, so notes that are not the offer's say so
    themselves. Then what installing it restarts (``restart_text``), since the dialog shows the
    notes and not the summary."""
    if release is None or not release.notes:
        return None
    since = f", since the installed {release.installed}" if release.installed else ""
    heading = plain(f"What {release.latest} brings{since}, newest first:")
    notes = [f"- {markdown_stranger(cut(cleaned(note), NOTE_LIMIT))}" for note in release.notes]
    restart = restart_text(release)
    said = [plain(restart), ""] if restart else []
    return "\n".join([heading, "", *said, *notes])


def plain(text: str) -> str:
    """A sentence, or a part of one, that the server wrote or that has a name in it."""
    return markdown_stranger(cleaned(text))


# ------------------------------------------------------------------------------ the summary
type _Part = tuple[int, int, str]
"""(place in reading order, priority, text); the lowest priority number is kept first."""


def summary(
    files: Files, memory: Memory, now: datetime, local: Callable[[datetime], datetime]
) -> str | None:
    """The release summary, at most 255 characters.

    In reading order: whether updates are automatic; what installing restarts, while nothing
    runs (``restart_text``); the releases that failed and are skipped;
    what became of the last request while it is less than a day old; a run that ended without a
    word; that the file is old; that the button is not set up, with the command. When they do
    not all fit, the ones at the end are kept first, and the command always.

    Home Assistant reads it as Markdown, so what is not this module's own word or a release's
    tag, which has one form, is escaped (``plain``).
    """
    release = files.release
    if files.problem is not None:
        return None

    def at(moment: datetime) -> str:
        return local(moment).strftime("%H:%M")

    parts: list[_Part] = []
    reason = not_set_up_reason(files, plain)
    if reason is not None:
        parts.append(
            (5, 0, f"Install button not set up: run {SET_UP_COMMAND} on the server ({reason}).")
        )
    elif release is not None and release.button == "no-systemd":
        parts.append(
            (5, 0, "Install and check need the server's systemd units, which this machine lacks.")
        )
    told = _last_request_text(files, memory, now, at)
    if told:
        parts.append((2, 2, told))
    if release is not None:
        automatic = "Automatic updates at night." if release.auto_update else "Manual updates only."
        parts.append((0, 5, automatic))
        restart = restart_text(release, plain)
        if restart and not run_active(release, now):
            parts.append((1, 2, restart))
        if release.failed:
            parts.append((1, 4, f"Failed and skipped: {', '.join(release.failed)}."))
        if run_stale(release, now):
            parts.append((3, 1, "An update stopped reporting: see cave status on the server."))
        if now - release.written > FILE_OLD:
            when = local(release.written).strftime("%Y-%m-%d %H:%M")
            parts.append((4, 3, f"The server last wrote this on {when}."))
    return _fit(parts)


def _last_request_text(
    files: Files, memory: Memory, now: datetime, at: Callable[[datetime], str]
) -> str | None:
    last, release = files.last, files.release
    withdrawn = max(memory.not_taken.items(), key=lambda item: item[1], default=None)
    # The server writes its times to the whole second, the withdrawal's has fractions: a request
    # taken in the same second as the withdrawal is the newer of the two.
    if (
        withdrawn is not None
        and now - withdrawn[1] <= LAST_REQUEST_SHOWN
        and (last is None or _whole_second(withdrawn[1]) > _whole_second(last.taken))
    ):
        what = "Install" if withdrawn[0] == "install" else "Check"
        return f"{what} at {at(withdrawn[1])}: the server did not take the request."
    if memory.pending_check is not None and (last is None or last.id != memory.pending_check):
        return "Checking for a new release."
    if last is None or now - last.taken > LAST_REQUEST_SHOWN:
        return None
    when = at(last.ended or last.taken)
    if last.outcome == "refused":
        what = {"install": "Install", "check": "Check"}.get(last.kind or "", "Request")
        return f"{what} at {at(last.taken)} refused: {_message(last)}".rstrip(": ")
    if last.kind == "check":
        return _check_text(last, release, now, when)
    if last.kind == "install":
        return _install_text(last, now, when, at)
    return None


def _message(last: LastRequest) -> str:
    """The server's sentence about a request, without a colon or a blank at its end."""
    return plain(cleaned(last.message).rstrip(": "))


def _whole_second(moment: datetime) -> datetime:
    return moment.replace(microsecond=0)


def _check_text(last: LastRequest, release: Release | None, now: datetime, when: str) -> str | None:
    latest = release.latest if release is not None else None
    if last.outcome == CHECKING:
        return None if now - last.taken > STALE else "Checking for a new release."
    if last.outcome == "checked":
        found = f"{latest} is available" if last.newer and latest else "no newer release"
        return f"Checked at {when}: {found}."
    if last.outcome == "busy":
        return f"Check at {when}: the server was busy, try again later."
    if last.outcome == "failed":
        return f"Check at {when} failed: {_message(last)}".rstrip(": ")
    if last.outcome == "interrupted":
        return f"Check at {when} was interrupted."
    return None


def _install_text(
    last: LastRequest, now: datetime, when: str, at: Callable[[datetime], str]
) -> str | None:
    name = last.release or "the release"
    if not TAG.fullmatch(name):
        name = plain(name)
    if last.outcome == "accepted":
        if now - last.taken > STALE:
            return None
        if last.waiting:
            return f"Install of {name} waits for {plain(last.waiting)}."
        return f"Install of {name} accepted at {at(last.taken)}."
    texts = {
        "installed": f"Installed {name} at {when}.",
        "not-updated": f"Install of {name} at {when}: not installed. {_message(last)}",
        "rolled-back": f"Install of {name} at {when} failed and was rolled back.",
        "broken": f"Install of {name} at {when} failed and the way back did not end healthy: "
        "see the notification.",
        "interrupted": f"Install of {name} at {when} was interrupted: press Install again if it "
        "is still offered.",
    }
    found = texts.get(last.outcome)
    return found.strip() if found else None


def _fit(parts: list[_Part]) -> str | None:
    """Join the parts in reading order, keeping the most important ones within the limit; a part
    too long for the room left is cut at its end, one with less than 20 characters of room is
    left out. The room is counted with the backslashes, and none is left without its sign."""
    kept: list[tuple[int, str]] = []
    room = SUMMARY_LIMIT
    for order, _, text in sorted(parts, key=lambda part: part[1]):
        gap = 1 if kept else 0
        if len(text) + gap > room:
            space = room - gap
            if space < 20:
                continue
            text = text[: space - 1]
            if (len(text) - len(text.rstrip("\\"))) % 2:
                text = text[:-1]
            text = text.rstrip() + "…"
        kept.append((order, text))
        room -= len(text) + gap
    if not kept:
        return None
    return " ".join(text for _, text in sorted(kept))
