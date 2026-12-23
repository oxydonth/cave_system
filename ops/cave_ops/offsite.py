"""The backup outside the home: the settings, the names at the provider, the record and the
retention (concept sections 4.2, 4.5 and 11; docs/offsite.md).

Everything here is small and reaches nothing outside the server, because ``cave status`` and
``cave watch`` import it. ``commands/offsite.py`` does the work.

**Names.** What lies at the provider is ``<stamp>.age``, the time stamp of the archive's own name
in UTC (with the archive's counter, ``-2``, for a second archive of the same second), and, while a
file is on its way up, ``upload-<stamp>.partial``. Nothing that the provider lists is used as a
name or a path unless it has one of these two forms.

**The record** is root's, ``record.json`` in ``PRIVATE_BELOW``: per file at the provider its
size, the SHA-256 of the encrypted file that was read back, the archive it came from and the key it
was made for; the last upload and the last test. It decides what is deleted and what is accepted,
so it lies where no other user can write.

**The summary**, ``CAVE_DATA/.cave/offsite.json``, is what ``cave status`` and ``cave watch``,
which run as the service user, may read: times, names and fixed words. Nothing that the command
does is decided by it. No backup or snapshot holds it.
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import nofollow
from .errors import CaveError
from .paths import Paths
from .records import give_to_directory_owner, write_atomic

TO = "CAVE_OFFSITE_TO"
KEEP_DAYS = "CAVE_OFFSITE_KEEP_DAYS"
KEEP_MONTHS = "CAVE_OFFSITE_KEEP_MONTHS"
DEFAULT_DAYS = 7
DEFAULT_MONTHS = 6
USER = "cave-offsite"
"""The user the part that talks to the provider runs as (``provision-host.sh --offsite``)."""
SPOOL_BELOW = "var/lib/cave-offsite"
"""That user's directory below ``Context.host``: ``config/`` holds rclone's settings, ``outbox/``
the encrypted file on its way up."""
PRIVATE_BELOW = "var/lib/cave-offsite/private"
"""Root's own, mode 0700, below ``Context.host``: the record, the command's lock and ``work/``,
where a download lies while it is checked. Outside ``CAVE_DATA`` and ``CAVE_BACKUP_DIR``, so that
nothing of it can be in a backup."""
KEYS_BELOW = "etc/cave/offsite"
"""Root's keys, below ``Context.host``. In no backup."""
FUTURE = 3600.0
"""A time stamp this far ahead of the clock is a wrong clock's, not a newer file."""
_GAP = 45 * 86400
"""A newest file this much later than the one before it: nothing is deleted on its account."""
_LATEST = 2**33
"""No time stamp of a record is at or after this (the year 2242)."""

CHANGED = "the file at the provider is not the one that was uploaded (changed or cut)"
FOREIGN = "the newest file at the provider is not one this server uploaded"
MISSING = "the newest uploaded file is no longer at the provider"
NO_DOWNLOAD = "the file could not be downloaded"
NO_SPACE = "too little free space for the test"
NO_AGE = "the file could not be decrypted: age did not run to its end"
UNDECRYPTABLE = "no key on this server opens the file, or it is damaged"
NOT_A_BACKUP = "what is in the file is not a backup that cave restore accepts"
STALE = (
    "the backup in the file was not made at the time the file's name says (another backup put "
    "under this name?)"
)
NO_HA_DATABASE = "Home Assistant's database is not in the backup as a readable copy"
BAD_DATABASE = "a database in the backup fails SQLite's integrity check"
REJECTED = "this release's validators do not accept the home's files in the backup"
NOT_CHECKED = "a validator could not run"
NOT_UNPACKED = "the backup could not be unpacked (a full disk?)"
REASONS = {
    CHANGED: "changed",
    FOREIGN: "foreign",
    MISSING: "missing",
    NO_DOWNLOAD: "no_download",
    NO_SPACE: "no_space",
    NO_AGE: "no_age",
    UNDECRYPTABLE: "undecryptable",
    NOT_A_BACKUP: "not_a_backup",
    STALE: "stale",
    NO_HA_DATABASE: "no_ha_database",
    BAD_DATABASE: "bad_database",
    REJECTED: "rejected",
    NOT_CHECKED: "not_checked",
    NOT_UNPACKED: "not_unpacked",
}
"""The only reasons a record is believed to hold: they go into alerts, which are fixed words. Each
with the end of its key in the table of messages (``texts.py``, ``offsite.reason.``)."""

_STAMP = r"\d{8}T\d{6}Z(?:-\d{1,4})?"
_FINAL = re.compile(rf"({_STAMP})\.age")
_TEMPORARY = re.compile(rf"upload-{_STAMP}\.partial")
# A remote's plain name (nothing that rclone reads as a connection string, ``:backend:`` or a flag)
# and a path without control characters.
_TARGET = re.compile(r"([A-Za-z0-9_][A-Za-z0-9_.-]*):([^\x00-\x1f\x7f]+)")
_SHA = re.compile(r"[0-9a-f]{64}")
RECIPIENT = re.compile(r"age1[0-9a-z]{58}")


@dataclass(frozen=True)
class Target:
    remote: str
    path: str

    def __str__(self) -> str:
        return f"{self.remote}:{self.path}"

    def file(self, name: str) -> str:
        """``name`` (of one of the two forms) in the target."""
        return f"{self}{'' if self.path.endswith('/') else '/'}{name}"


def parse_target(value: str) -> Target:
    """``<remote>:<path>``. The message never repeats ``value``: what was typed wrongly there
    may be a connection string with a password in it."""
    match = _TARGET.fullmatch(value)
    if match is None or match.group(2) != match.group(2).strip():
        raise CaveError(
            f"{TO} in .env must be <remote>:<path>: the plain name of a remote in rclone's "
            "settings (letters, digits, `_`, `.`, `-`), a colon and a path. A connection string "
            "or a flag is refused, because it could carry a password into .env, the process list "
            "and every backup."
        )
    return Target(match.group(1), match.group(2))


def keep(env: Mapping[str, str]) -> tuple[int, int]:
    """``CAVE_OFFSITE_KEEP_DAYS`` and ``CAVE_OFFSITE_KEEP_MONTHS``."""
    values = []
    for name, default in ((KEEP_DAYS, DEFAULT_DAYS), (KEEP_MONTHS, DEFAULT_MONTHS)):
        raw = env.get(name) or str(default)
        if not raw.isascii() or not raw.isdigit() or int(raw) < 1:
            raise CaveError(f"{name} in .env must be a whole number of at least 1")
        values.append(int(raw))
    return values[0], values[1]


def configured(env: Mapping[str, str]) -> bool:
    return bool(env.get(TO, "").strip())


# ---------------------------------------------------------------------------------------- names
def is_final(name: str) -> bool:
    return _FINAL.fullmatch(name) is not None


def is_temporary(name: str) -> bool:
    return _TEMPORARY.fullmatch(name) is not None


def order(name: str) -> tuple[str, int]:
    """The sort key of a final name: its time, then its counter."""
    stem = name.removesuffix(".age")
    stamp, _, counter = stem.partition("-")
    return stamp, int(counter or 1)


def stamp(name: str) -> float | None:
    """The time in a final name, seconds since the epoch."""
    try:
        made = datetime.datetime.strptime(name[:16], "%Y%m%dT%H%M%SZ")
    except ValueError:
        return None
    return made.replace(tzinfo=datetime.UTC).timestamp()


def in_the_future(name: str, now: float) -> bool:
    made = stamp(name)
    return made is None or made > now + FUTURE


def newest_name(names: Iterable[str], now: float) -> str | None:
    """The newest of ``names`` that is not dated ahead of the clock; only where every one is, the
    newest of all."""
    every = list(names)
    past = [name for name in every if not in_the_future(name, now)]
    return max(past or every, key=order, default=None)


def kept(names: Iterable[str], days: int, months: int, now: float) -> set[str]:
    """What the retention keeps: the newest file of each of the last ``days`` days that have one,
    and the newest of each of the last ``months`` calendar months that have one, the current one
    included. Days and months are UTC's, read from the names.

    Where in doubt, more is kept: a name dated ahead of the clock is kept and counts for no day or
    month, and months are counted among the files, not back from the clock, so that a clock that is
    ahead cannot age the files out. Where the newest file is more than 45 days later than the one
    before it (a long pause, or a wrong clock), everything is kept."""
    every = list(names)
    ahead = {name for name in every if in_the_future(name, now)}
    newest_first = sorted(set(every) - ahead, key=order, reverse=True)
    # A name dated ahead does not count here: it would hold off every deletion for good.
    times = [stamp(name) or 0.0 for name in newest_first]
    if len(times) > 1 and times[0] - times[1] > _GAP:
        return set(every)
    result = set(ahead)
    seen_days: set[str] = set()
    seen_months: set[str] = set()
    for name in newest_first:
        day, month = name[:8], name[:6]
        if day not in seen_days:
            if len(seen_days) < days:
                result.add(name)
            seen_days.add(day)
        if month not in seen_months:
            if len(seen_months) < months:
                result.add(name)
            seen_months.add(month)
    return result


# --------------------------------------------------------------------------------------- record
@dataclass
class File:
    """One file at the provider."""

    size: int
    sha256: str | None = None
    """Of the encrypted file as it was read back; ``None``: not known (the record was lost)."""
    archive: str | None = None
    key: str | None = None
    """The public key it was encrypted for; ``None``: not known."""
    unpacked: int | None = None
    """The bytes of the archive's members, for the free space the test needs."""


@dataclass
class Record:
    target: str | None = None
    files: dict[str, File] = field(default_factory=dict)
    pending: dict[str, File] = field(default_factory=dict)
    """Read back and about to be renamed: confirmed once it is found under its final name."""
    uploaded: str | None = None
    uploaded_size: int | None = None
    uploaded_at: float | None = None
    last_run: float | None = None
    tested_at: float | None = None
    tested_name: str | None = None
    tested: str | None = None
    """``passed``, ``failed`` or ``unfinished``."""
    reason: str | None = None
    passed_at: float | None = None
    waiting: list[str] = field(default_factory=list)
    """The days (UTC) on which an archive waited for a confirmed upload."""
    waiting_alerted: bool = False
    test_alerted: bool = False
    time_told: str | None = None
    """The archive's name at the provider whose differing time was last told."""


@dataclass
class Summary:
    """What ``status`` and ``watch`` show and look at."""

    files: int = 0
    unknown: int = 0
    """Files at the provider whose checksum is not known."""
    uploaded: str | None = None
    uploaded_size: int | None = None
    uploaded_at: float | None = None
    last_run: float | None = None
    tested_at: float | None = None
    tested: str | None = None
    reason: str | None = None
    passed_at: float | None = None


def private(host: Path) -> Path:
    return host / PRIVATE_BELOW


def record_path(host: Path) -> Path:
    return private(host) / "record.json"


def lock_path(host: Path) -> Path:
    """The lock of its own, so that the timer and a run by hand do not overlap."""
    return private(host) / "lock"


def summary_path(paths: Paths) -> Path:
    return paths.lock_file.parent / "offsite.json"


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    # Compared before it is converted: a huge integer cannot become a float, and a time stamp
    # out of range (or infinite, or not a number) cannot be shown.
    return float(value) if 0 <= value < _LATEST else None


def _whole(value: Any) -> int | None:
    good = isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2**53
    return value if good else None


def _matching(pattern: re.Pattern[str], value: Any) -> str | None:
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def _files(raw: Any) -> dict[str, File]:
    found: dict[str, File] = {}
    if not isinstance(raw, dict):
        return found
    for name, value in raw.items():
        if not is_final(name) or not isinstance(value, dict):
            continue
        size = _whole(value.get("size"))
        if size is None:
            continue
        archive = value.get("archive")
        found[name] = File(
            size,
            _matching(_SHA, value.get("sha256")),
            archive if isinstance(archive, str) and archive.isprintable() else None,
            _matching(RECIPIENT, value.get("key")),
            _whole(value.get("unpacked")),
        )
    return found


def _load(path: Path, top: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(nofollow.read_bytes(path, top))
    except (OSError, ValueError, RecursionError):
        return None
    return raw if isinstance(raw, dict) else None


def _final_name(value: Any) -> str | None:
    return value if isinstance(value, str) and is_final(value) else None


def _outcome(value: Any) -> str | None:
    return value if value in ("passed", "failed", "unfinished") else None


def _reason(value: Any) -> str | None:
    return value if isinstance(value, str) and value in REASONS else None


def read(host: Path) -> Record | None:
    """Root's record, or ``None`` when it is lost: missing, or not one that can be read."""
    raw = _load(record_path(host), host)
    if raw is None:
        return None
    target = raw.get("target")
    waiting = raw.get("waiting")
    return Record(
        target=target if isinstance(target, str) else None,
        files=_files(raw.get("files")),
        pending=_files(raw.get("pending")),
        uploaded=_final_name(raw.get("uploaded")),
        uploaded_size=_whole(raw.get("uploaded_size")),
        uploaded_at=_number(raw.get("uploaded_at")),
        last_run=_number(raw.get("last_run")),
        tested_at=_number(raw.get("tested_at")),
        tested_name=_final_name(raw.get("tested_name")),
        tested=_outcome(raw.get("tested")),
        reason=_reason(raw.get("reason")),
        passed_at=_number(raw.get("passed_at")),
        waiting=[day for day in waiting if isinstance(day, str)]
        if isinstance(waiting, list)
        else [],
        waiting_alerted=raw.get("waiting_alerted") is True,
        test_alerted=raw.get("test_alerted") is True,
        time_told=_final_name(raw.get("time_told")),
    )


def read_summary(paths: Paths) -> Summary | None:
    """The summary, which the service user could have written: for showing and for alerts only."""
    raw = _load(summary_path(paths), paths.data)
    if raw is None:
        return None
    return Summary(
        files=_whole(raw.get("files")) or 0,
        unknown=_whole(raw.get("unknown")) or 0,
        uploaded=_final_name(raw.get("uploaded")),
        uploaded_size=_whole(raw.get("uploaded_size")),
        uploaded_at=_number(raw.get("uploaded_at")),
        last_run=_number(raw.get("last_run")),
        tested_at=_number(raw.get("tested_at")),
        tested=_outcome(raw.get("tested")),
        reason=_reason(raw.get("reason")),
        passed_at=_number(raw.get("passed_at")),
    )


def summary_of(record: Record) -> Summary:
    return Summary(
        files=len(record.files),
        unknown=sum(1 for file in record.files.values() if file.sha256 is None),
        uploaded=record.uploaded,
        uploaded_size=record.uploaded_size,
        uploaded_at=record.uploaded_at,
        last_run=record.last_run,
        tested_at=record.tested_at,
        tested=record.tested,
        reason=record.reason,
        passed_at=record.passed_at,
    )


def _json(value: Record | Summary) -> bytes:
    return (json.dumps(asdict(value), indent=2) + "\n").encode()


def write(host: Path, paths: Paths, record: Record) -> None:
    """Root's record, then the summary for ``status`` and ``watch``."""
    write_atomic(record_path(host), _json(record), 0o600)
    path = summary_path(paths)
    write_atomic(path, _json(summary_of(record)), 0o644)
    give_to_directory_owner(path)


def when(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")


def describe(summary: Summary | None) -> str:
    """``cave status``'s line."""
    if summary is None or (summary.last_run is None and not summary.files):
        return "configured, never run"
    if summary.uploaded is None:
        text = "no confirmed upload yet"
    else:
        size = (summary.uploaded_size or 0) / 2**20
        text = (
            f"last confirmed upload {summary.uploaded} ({size:.1f} MiB, "
            f"{when(summary.uploaded_at)})"
        )
    if summary.tested is None:
        text += "; never tested"
    else:
        outcome = {"passed": "passed", "failed": "FAILED", "unfinished": "not finished"}
        text += f"; last test {outcome[summary.tested]} ({when(summary.tested_at)})"
        if summary.tested != "passed" and summary.reason:
            text += f": {summary.reason}"
        if summary.tested != "passed":
            text += f"; last passed {when(summary.passed_at)}"
    if summary.unknown:
        text += f"; {summary.unknown} file(s) at the provider whose checksum is not known"
    return text
