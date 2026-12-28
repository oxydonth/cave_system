"""What can wait (concept section 6, work package 100): when it comes, what leaves the list and
how the one message is made. This module knows nothing of Home Assistant; ``__init__.py`` feeds
it and sends.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from .language import Date, written
from .texts import say

HELPER_TIME: Final = "input_text.cave_notify_summary_at"
HELPER_PHONE: Final = "input_text.cave_notify_service"
COPY_EVENT: Final = "cave_notify_copy"
COPY_AUTOMATION_ID: Final = "cave_notify_copy"
"""The unique id of the automation that sends what ``COPY_EVENT`` carries, whatever it is named
now: nothing is given back while it is not on, or the message would go to nobody."""

FIRST: Final = time(6, 0)
LAST: Final = time(21, 59)
MAX_WAITING: Final = 50
"""The most messages that wait for one recipient."""
MAX_BYTES: Final = 3000
"""The most bytes of a message's line, and of a summary's lines, in UTF-8."""
MAX_AGE: Final = timedelta(days=7)
SUMMARY_TAG: Final = "cave_push_summary"
START_VIEW: Final = "/cave-heating/rooms"
VERSION: Final = 1

_TIME: Final = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
_PHONE: Final = re.compile(r"notify\.mobile_app_\w+")


@dataclass(frozen=True, slots=True)
class Waiting:
    """A message that waits for the next summary."""

    number: int
    recipient: str
    """The notify action its sender named, or empty: the helper's phone."""
    title: str
    message: str
    actions: tuple[dict[str, str], ...]
    tag: str
    notification_id: str
    came: datetime
    in_ui: str = ""
    """What its persistent notification said, which is read as Markdown: the sender's
    ``ui_message`` where it gave one. Empty without a notification, and in a list that an earlier
    release wrote."""

    def push(self) -> dict[str, Any]:
        """What the notify action gets when this message goes on its own."""
        extra: dict[str, Any] = {}
        if self.actions:
            extra["actions"] = [dict(action) for action in self.actions]
        extra["tag"] = self.tag
        return {"title": self.title, "message": self.message, "data": extra}


def chosen_time(value: str) -> time | None:
    """The time the helper holds; None for empty, ``unknown`` or anything out of hours."""
    match = _TIME.fullmatch(value)
    if match is None:
        return None
    found = time(int(match[1]), int(match[2]))
    return found if FIRST <= found <= LAST else None


def phone_action(value: str) -> str | None:
    """The phone app's action the helper names, as the copy's automation reads it, or None."""
    given = value.strip()
    full = given if "." in given else f"notify.{given}"
    return full if _PHONE.fullmatch(full) else None


def line(title: str, message: str) -> str:
    """One message as a line of the summary."""
    return f"{title}: {message}"


def fits(title: str, message: str) -> bool:
    """Whether the message may wait at all: a longer one the push service would refuse."""
    return len(line(title, message).encode()) <= MAX_BYTES


def replaced(
    old: Waiting,
    recipient: str,
    *,
    tag: str,
    notification_id: str,
    title: object,
    message: object,
) -> bool:
    """Whether a newer push for ``recipient`` takes the place of ``old``: the same tag (a clear
    is a message of its tag), or the same id with the same title and text."""
    if old.recipient != recipient:
        return False
    if tag and old.tag == tag:
        return True
    return bool(notification_id) and (
        old.notification_id == notification_id and old.title == title and old.message == message
    )


def expired(entry: Waiting, now: datetime) -> bool:
    return now - entry.came > MAX_AGE


def summary(
    entries: Sequence[Waiting], language: str, day: date
) -> tuple[dict[str, Any], list[int]]:
    """One message for ``entries``, in their order, and the numbers of those that are in it."""
    lines: list[str] = []
    numbers: list[int] = []
    size = 0
    for entry in entries:
        text = line(entry.title, entry.message)
        size += len(text.encode()) + (1 if lines else 0)
        if size > MAX_BYTES:
            break
        lines.append(text)
        numbers.append(entry.number)
    if not numbers:
        raise ValueError("no waiting message fits into a summary")
    rest = len(entries) - len(numbers)
    if rest:
        more = say("more_one") if rest == 1 else say("more", count=rest)
        lines.append(written(more, language))
    button = {
        "action": "URI",
        "title": written(say("open_dashboard"), language),
        "uri": START_VIEW,
    }
    data = {
        "title": written(say("title", date=Date(day)), language),
        "message": "\n".join(lines),
        "data": {"actions": [button], "tag": SUMMARY_TAG},
    }
    return data, numbers


def to_data(entries: Sequence[Waiting]) -> dict[str, Any]:
    """The list as it is written."""
    return {
        "version": VERSION,
        "waiting": [
            {
                "number": entry.number,
                "recipient": entry.recipient,
                "title": entry.title,
                "message": entry.message,
                "actions": [dict(action) for action in entry.actions],
                "tag": entry.tag,
                "notification_id": entry.notification_id,
                "came": entry.came.isoformat(),
                "in_ui": entry.in_ui,
            }
            for entry in entries
        ],
    }


def _text(item: dict[str, Any], key: str) -> str:
    value = item[key]
    if not isinstance(value, str):
        raise TypeError(key)
    return value


def from_data(data: object) -> list[Waiting]:
    """The list as it was written; ValueError for anything of another shape."""
    try:
        if not isinstance(data, dict) or data["version"] != VERSION:
            raise ValueError("another version")
        entries = []
        for item in data["waiting"]:
            came = datetime.fromisoformat(_text(item, "came"))
            if came.tzinfo is None or type(item["number"]) is not int:
                raise ValueError("an entry of another shape")
            entries.append(
                Waiting(
                    number=item["number"],
                    recipient=_text(item, "recipient"),
                    title=_text(item, "title"),
                    message=_text(item, "message"),
                    actions=tuple(dict(action) for action in item["actions"]),
                    tag=_text(item, "tag"),
                    notification_id=_text(item, "notification_id"),
                    came=came,
                    in_ui=_text(item, "in_ui") if "in_ui" in item else "",
                )
            )
    except (KeyError, TypeError, AttributeError) as err:
        raise ValueError("another shape") from err
    return entries
