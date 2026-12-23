"""The words of one message (concept section 22.4, rule U8): kind, level, times in local time
and one hint. It holds no text of the weather service and no place.

Pure: no Home Assistant.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, tzinfo
from typing import Final

from .events import Message
from .language import Joined, Said
from .reader import RAIN, STORM, THUNDERSTORM
from .texts import say

# The kinds whose hint names the open windows.
WINDOW_KINDS: Final = (STORM, THUNDERSTORM, RAIN)
MAX_NAME: Final = 60

# The open windows: the names of the rooms to close and of those where a window may be open, or
# ``None`` when nothing can be said about them.
Windows = tuple[Sequence[str], Sequence[str]] | None


def windows_of(state: str | None, rooms: object) -> Windows:
    """What ``sensor.cave_open_windows`` says: ``state`` and its attribute ``rooms``."""
    if state is None or state in ("unknown", "unavailable") or not isinstance(rooms, list):
        return None
    close: list[str] = []
    maybe: list[str] = []
    for room in rooms:
        if not isinstance(room, dict):
            return None
        name = " ".join(str(room.get("name") or room.get("id") or "").split())[:MAX_NAME]
        (close if room.get("source") == "contact" else maybe).append(name)
    return close, maybe


def _hint(kind: str, windows: Windows) -> object:
    if kind not in WINDOW_KINDS:
        return say(f"hint_{kind}")
    if windows is None:
        return say("check_windows")
    sentences: list[Said] = []
    for found, key in zip(windows, ("close", "maybe"), strict=True):
        if found:
            form = "one" if len(found) == 1 else "many"
            sentences.append(say(f"{key}_{form}", names=Joined(found, ", ", say("and"))))
    return Joined(sentences, " ") if sentences else say("none_known")


def _day(moment: datetime, now: datetime) -> Said | Joined:
    days = (moment.date() - now.date()).days
    if days == 0:
        return say("today")
    if days == 1:
        return say("tomorrow")
    name = say(f"weekday_{moment.weekday()}")
    # A week or more away, or past: the day of the month as well.
    return name if 1 < days < 7 else Joined((name, f"{moment:%d.%m.}"), " ")


def _moment(moment: datetime, now: datetime) -> Said:
    return say("moment", day=_day(moment, now), time=f"{moment:%H:%M}")


def when(start: datetime, end: datetime, now: datetime, zone: tzinfo) -> Said:
    """ "today 18:00 to 23:00", in local time."""
    start, end, now = start.astimezone(zone), end.astimezone(zone), now.astimezone(zone)
    if start.date() == end.date():
        return say("same_day", day=_day(start, now), start=f"{start:%H:%M}", end=f"{end:%H:%M}")
    return say("over_days", first=_moment(start, now), last=_moment(end, now))


def body(message: Message, now: datetime, zone: tzinfo, windows: Windows) -> Said:
    """The message's text."""
    level = say("level_advance" if message.level is None else f"level_{message.level}")
    values: dict[str, object] = {
        "kind": say(f"kind_{message.kind}"),
        "level": level,
        "when": when(message.start, message.end, now, zone),
        "hint": _hint(message.kind, windows),
    }
    if message.from_level is None:
        return say("message", **values)
    since = message.from_level.astimezone(zone)
    local = now.astimezone(zone)
    values["since"] = (
        _moment(since, local)
        if since.date() != message.start.astimezone(zone).date()
        else say("time", time=f"{since:%H:%M}")
    )
    return say("message_from", **values)
