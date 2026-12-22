"""The backup outside the home: the settings, the names at the provider, the record and the
retention (concept sections 4.2, 4.5 and 11; docs/offsite.md).

Everything here is small and reaches nothing outside the server, because ``cave status`` and
``cave watch`` import it. ``commands/offsite.py`` does the work.

**Names.** What lies at the provider is ``<stamp>.age``, the time stamp of the archive's own name
in UTC (with the archive's counter, ``-2``, for a second archive of the same second), and, while a
file is on its way up, ``upload-<stamp>.partial``. Nothing that the provider lists is used as a
name or a path unless it has one of these two forms.

**The record**, ``CAVE_DATA/.cave/offsite.json``: per file at the provider its size, the SHA-256
of the encrypted file that was read back, the archive it came from and the key it was made for;
the last upload and the last test. No backup or snapshot holds it. It is in a directory of the
service user's, so every value of another form than the command writes is dropped on reading.
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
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
KEYS_BELOW = "etc/cave/offsite"
"""Root's keys, below ``Context.host``. In no backup."""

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


def newest_name(names: Iterable[str]) -> str | None:
    return max(names, key=order, default=None)


def kept(names: Iterable[str], days: int, months: int, now: float) -> set[str]:
    """What the retention keeps: the newest file of each of the last ``days`` days that have one,
    and the newest of each of the last ``months`` calendar months, the current one included.
    Days and months are UTC's, read from the names."""
    newest_first = sorted(names, key=order, reverse=True)
    today = datetime.datetime.fromtimestamp(now, datetime.UTC)
    this_month = today.year * 12 + today.month - 1
    result: set[str] = set()
    seen_days: set[str] = set()
    seen_months: set[str] = set()
    for name in newest_first:
        day, month = name[:8], name[:6]
        if day not in seen_days:
            if len(seen_days) < days:
                result.add(name)
            seen_days.add(day)
        if month not in seen_months:
            seen_months.add(month)
            if this_month - (int(month[:4]) * 12 + int(month[4:]) - 1) < months:
                result.add(name)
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


def record_path(paths: Paths) -> Any:
    return paths.lock_file.parent / "offsite.json"


def lock_path(paths: Paths) -> Any:
    """The lock of its own, so that the timer and a run by hand do not overlap."""
    return paths.lock_file.parent / "offsite.lock"


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def _whole(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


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


def read(paths: Paths) -> Record | None:
    """The record, or ``None`` when it is lost: missing, or not one that can be read."""
    try:
        raw = json.loads(nofollow.read_bytes(record_path(paths), paths.data))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(raw, dict):
        return None
    name = raw.get("uploaded")
    tested = raw.get("tested")
    tested_name = raw.get("tested_name")
    target = raw.get("target")
    reason = raw.get("reason")
    waiting = raw.get("waiting")
    return Record(
        target=target if isinstance(target, str) else None,
        files=_files(raw.get("files")),
        pending=_files(raw.get("pending")),
        uploaded=name if isinstance(name, str) and is_final(name) else None,
        uploaded_size=_whole(raw.get("uploaded_size")),
        uploaded_at=_number(raw.get("uploaded_at")),
        last_run=_number(raw.get("last_run")),
        tested_at=_number(raw.get("tested_at")),
        tested_name=tested_name if isinstance(tested_name, str) and is_final(tested_name) else None,
        tested=tested if tested in ("passed", "failed", "unfinished") else None,
        reason=reason if isinstance(reason, str) and reason.isprintable() else None,
        passed_at=_number(raw.get("passed_at")),
        waiting=[day for day in waiting if isinstance(day, str)]
        if isinstance(waiting, list)
        else [],
        waiting_alerted=raw.get("waiting_alerted") is True,
        test_alerted=raw.get("test_alerted") is True,
    )


def write(paths: Paths, record: Record) -> None:
    path = record_path(paths)
    write_atomic(path, (json.dumps(asdict(record), indent=2) + "\n").encode(), 0o644)
    give_to_directory_owner(path)


def when(seconds: float | None) -> str:
    if seconds is None:
        return "never"
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")


def describe(record: Record | None) -> str:
    """``cave status``'s line."""
    if record is None or (record.last_run is None and not record.files):
        return "configured, never run"
    if record.uploaded is None:
        text = "no confirmed upload yet"
    else:
        size = (record.uploaded_size or 0) / 2**20
        text = (
            f"last confirmed upload {record.uploaded} ({size:.1f} MiB, {when(record.uploaded_at)})"
        )
    if record.tested is None:
        text += "; never tested"
    else:
        outcome = {"passed": "passed", "failed": "FAILED", "unfinished": "not finished"}
        text += f"; last test {outcome[record.tested]} ({when(record.tested_at)})"
        if record.tested != "passed" and record.reason:
            text += f": {record.reason}"
        if record.tested != "passed":
            text += f"; last passed {when(record.passed_at)}"
    unknown = sum(1 for file in record.files.values() if file.sha256 is None)
    if unknown:
        text += f"; {unknown} file(s) at the provider whose checksum is not known"
    return text
