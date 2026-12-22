"""What is shown and what is due, from the dates and the clock alone (concept section 21.2).

Pure: no import of Home Assistant, no clock of its own.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Final

from .dates import last_date
from .schema import BinsConfig

# No message from this time of the evening on (T3).
END: Final = time(22, 0)
# The first message about dates that run out (T6).
WARN_DAYS: Final = 14

# The messages, each with an id of its own.
COLLECTION: Final = "collection"
RUNNING_OUT: Final = "running_out"
LAST_DAY: Final = "last_day"


@dataclass(frozen=True, slots=True)
class Next:
    """One bin's next collection, from today on."""

    id: str
    name: str
    date: date | None


def next_dates(config: BinsConfig, dates: Mapping[str, Sequence[date]], today: date) -> list[Next]:
    """Every bin in the file's order with its next date."""
    return [
        Next(
            item.id,
            item.name,
            min((day for day in dates.get(item.id, ()) if day >= today), default=None),
        )
        for item in config.bins
    ]


def known(config: BinsConfig, dates: Mapping[str, Sequence[date]]) -> dict[str, Sequence[date]]:
    """The dates of the bins the configuration has; another bin's are not this home's."""
    return {item.id: dates[item.id] for item in config.bins if dates.get(item.id)}


@dataclass(frozen=True, slots=True)
class Sent:
    """What was sent: the evening of the last message about a collection, and the last date
    that each message about the dates running out was for."""

    evening: date | None = None
    running_out: date | None = None
    last_day: date | None = None


@dataclass(frozen=True, slots=True)
class Message:
    """A message that is due now: its kind, the bins' names, the last date, and what is stored
    before it is sent."""

    kind: str
    sent: Sent
    names: tuple[str, ...] = ()
    last: date | None = None


def due(
    config: BinsConfig, dates: Mapping[str, Sequence[date]], now: datetime, sent: Sent
) -> list[Message]:
    """The messages due at ``now`` (local time), in T3's hours, that were not sent (T3, T6).
    Each message's ``sent`` includes those before it in the list."""
    if not config.time <= now.time() < END:
        return []
    today = now.date()
    dates = known(config, dates)
    messages: list[Message] = []
    # A stored evening that lies ahead was stored by a clock that was wrong.
    evening = None if sent.evening is not None and sent.evening > today else sent.evening
    tomorrow = today + timedelta(days=1)
    names = tuple(item.name for item in config.bins if tomorrow in dates.get(item.id, ()))
    if names and evening != today:
        sent = Sent(today, sent.running_out, sent.last_day)
        messages.append(Message(COLLECTION, sent, names=names))
    last = last_date(dates)
    if last is None or not 0 <= (last - today).days <= WARN_DAYS:
        return messages
    if last == today:
        if sent.last_day != last:
            sent = Sent(sent.evening, last, last)
            messages.append(Message(LAST_DAY, sent, last=last))
    elif sent.running_out != last:
        sent = Sent(sent.evening, last, sent.last_day)
        messages.append(Message(RUNNING_OUT, sent, last=last))
    return messages
