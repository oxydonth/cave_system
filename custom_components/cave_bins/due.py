"""What is shown and what is due, from the dates and the clock alone (concept section 21.2).

Pure: no import of Home Assistant, no clock of its own.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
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
# With the city's form the first message about dates that run out comes later (T11).
FORM_WARN_DAYS: Final = 10
UNKNOWN: Final = "unknown"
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
    """What was sent: the evening of the last message about a collection, and for each message
    about the dates running out the last date it was for and the evening it was sent."""

    evening: date | None = None
    running_out: date | None = None
    last_day: date | None = None
    running_out_on: date | None = None
    last_day_on: date | None = None


def drop_ahead(sent: Sent, today: date) -> Sent:
    """``sent`` without what was stored for an evening after ``today``: a clock that was wrong
    stored it, and it must not stand for that evening when it comes (T3, T6)."""

    def ahead(evening: date | None) -> bool:
        return evening is not None and evening > today

    if ahead(sent.evening):
        sent = replace(sent, evening=None)
    if ahead(sent.running_out_on):
        sent = replace(sent, running_out=None, running_out_on=None)
    if ahead(sent.last_day_on):
        sent = replace(sent, last_day=None, last_day_on=None)
    return sent


@dataclass(frozen=True, slots=True)
class Message:
    """A message that is due now: its kind, the bins' names, the last date, and what is stored
    before it is sent."""

    kind: str
    sent: Sent
    names: tuple[str, ...] = ()
    last: date | None = None
    days: tuple[date, ...] = ()


def due(
    config: BinsConfig,
    dates: Mapping[str, Sequence[date]],
    now: datetime,
    sent: Sent,
    unnamed: Sequence[date] = (),
) -> list[Message]:
    """The messages due at ``now`` (local time), in T3's hours, that were not sent (T3, T6).
    Each message's ``sent`` includes those before it in the list. ``unnamed`` are the dates of
    new unknown entries of the city's form (T11); who sends their message forgets them."""
    if not config.time <= now.time() < END:
        return []
    today = now.date()
    dates = known(config, dates)
    messages: list[Message] = []
    sent = drop_ahead(sent, today)
    tomorrow = today + timedelta(days=1)
    names = tuple(item.name for item in config.bins if tomorrow in dates.get(item.id, ()))
    if names and sent.evening != today:
        sent = replace(sent, evening=today)
        messages.append(Message(COLLECTION, sent, names=names))
    last = last_date(dates)
    ahead = tuple(sorted({day for day in unnamed if day >= today}))
    named = [Message(UNKNOWN, sent, days=ahead)] if ahead else []
    warn = WARN_DAYS if config.form is None else FORM_WARN_DAYS
    if last is None or not 0 <= (last - today).days <= warn:
        return messages + [replace(message, sent=sent) for message in named]
    if last == today:
        if sent.last_day != last:
            sent = replace(
                sent, running_out=last, running_out_on=today, last_day=last, last_day_on=today
            )
            messages.append(Message(LAST_DAY, sent, last=last))
    elif sent.running_out != last:
        sent = replace(sent, running_out=last, running_out_on=today)
        messages.append(Message(RUNNING_OUT, sent, last=last))
    return messages + [replace(message, sent=sent) for message in named]
