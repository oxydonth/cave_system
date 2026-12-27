"""Guest mode: rules G1 to G12 of work package 103 (concept section 5.19).

Pure logic without Home Assistant, as ``leaving.py``: every function takes the time as an
argument, so the tests drive simulated time. :class:`GuestMode` keeps three things:

* the helper's last reading (G4), which does not grow old;
* since when the residents, the entities of ``presence`` alone, have been gone (G3); and
* the messages that say guest mode is on: at the residents' leaving (G9) and after some days
  (G10).

Whether guest mode counts as presence (G2) is decided in one place, ``PresenceFeature`` in
``home_features.py``. No rule of the heating reads anything else from here but that reading, the
holiday's waiting (G6), for H5 and H7 :meth:`GuestMode.residents_home`, and for a room with
``guest_mode: false`` since when ``residents`` are gone (G12). It switches nothing (G1). Nothing it
says names a person or a device, or says that nobody is at home.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Final

from .clock_step import ClockStep
from .leaving import BUTTON, night
from .logic import AwayTracker, restored_start
from .texts import say
from .window_reminder import Message

# The notification's id below ``cave_heating_``, which is its tag too.
KEY: Final = "guest_mode"
TITLE: Final = say("guest_title")
# G9: how long the residents have been gone when the message comes, by day.
TOLD_AFTER: Final = timedelta(minutes=10)
# G9: a message that found the day's one used comes the next morning from this hour, and, put off
# as it is, never from the second hour to the first.
MORNING_FROM: Final = 8
MORNING_UNTIL: Final = 22
# Which message stands: the one at the residents' leaving (G9), or the reminder (G10).
LEFT: Final = "left"
REMINDER: Final = "reminder"
# G10: after how many days by default, and in which hours of the day the reminder comes.
REMIND_AFTER: Final = 3
REMIND_MOST: Final = 14
REMIND_FROM: Final = 18
REMIND_UNTIL: Final = 21
# A reminder that waits for the other message of this moment is judged again this much later.
NEXT: Final = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class GuestConfig:
    """The ``guest_mode:`` block of ``heating.yaml``."""

    entity: str
    remind_after: int = REMIND_AFTER
    recipients: tuple[str, ...] = ()
    #: G13: a new device on the Wi-Fi asks whether a guest stays (``guest_devices.py``).
    ask_new_devices: bool = False


@dataclass(frozen=True, slots=True)
class Outcome:
    """What to do now: remove the message from these recipients, and send this one."""

    clear: tuple[str, ...] | None = None
    message: Message | None = None


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


@dataclass
class GuestMode:
    """The helper's reading, the residents and the message; the state file keeps all of it."""

    config: GuestConfig
    away_delay: timedelta
    zone: tzinfo
    #: G4: the helper's last reading; without one it counts as off.
    on: bool = False
    #: Since when the reading has been on.
    since: datetime | None = None
    #: G3: the residents, the entities of ``presence`` alone.
    residents: AwayTracker = field(init=False)
    #: Whether the residents were counted at all, here or before a restart.
    counted: bool = False
    #: G3: nothing says since when they have been gone, so this absence counts as complete for H5
    #: and G9 sends nothing for it, until a phone has said "home".
    unknown: bool = False
    #: G9: the departure judged, the day a message went, and what stands on which phones.
    judged: datetime | None = None
    told_on: date | None = None
    standing: str | None = None
    sent_to: tuple[str, ...] = ()
    #: G9: when the message of the judged absence comes, the day's one having been used.
    later: datetime | None = None
    #: G10: when the reminder last came.
    reminded: datetime | None = None

    def __post_init__(self) -> None:
        self.residents = AwayTracker(self.away_delay)

    def configure(self, config: GuestConfig, away_delay: timedelta) -> None:
        """A reload. Another helper starts without a reading (G4)."""
        if config.entity != self.config.entity:
            self.on, self.since, self.reminded = False, None, None
        self.config = config
        self.away_delay = self.residents.delay = away_delay

    def hear(self, state: str | None, now: datetime) -> None:
        """The helper's state. Anything but ``on`` or ``off``, a missing helper too, keeps the
        last reading (G4)."""
        if state not in ("on", "off"):
            return
        on = state == "on"
        if not on:
            self.since = self.reminded = None
        elif not self.on:
            self.since = now
        self.on = on

    def count(self, home: bool, before: datetime | None, now: datetime) -> None:
        """G3: what the entities of ``presence`` say now. ``before`` is since when the home had
        nobody at the first count, which the residents then take over."""
        if not self.counted:
            self.counted = True
            self.residents.nobody_home_since = before
            self.unknown = before is None and not home
        self.residents.update(home, now)
        if home:
            self.unknown = False

    def residents_home(self, now: datetime) -> bool:
        """H5 and H7: whether a resident counts as at home. Guest mode never does."""
        return not self.unknown and self.residents.occupied(now)

    def _due(self, gone_since: datetime, now: datetime) -> datetime:
        """G9: when the absence that began at ``gone_since`` is told (J1, J2)."""
        moment = gone_since + TOLD_AFTER
        if night(moment, self.zone) or (now > moment and night(now, self.zone)):
            return gone_since + self.away_delay
        return moment

    def _waits(self) -> datetime | None:
        """The absence still to tell: guest mode was on when it began, and nothing was judged."""
        gone = self.residents.nobody_home_since
        if not self.on or self.unknown or gone is None or gone == self.judged:
            return None
        return gone if self.since is not None and self.since <= gone else None

    def _morning(self, now: datetime) -> datetime:
        """08:00 of the day after ``now``, local time."""
        day = now.astimezone(self.zone).date() + timedelta(days=1)
        return datetime.combine(day, time(MORNING_FROM), self.zone)

    def _postponed(self, now: datetime, said_home: bool) -> bool:
        """G9: whether the message put off comes now. A phone that is back, another absence and
        guest mode going off cancel it."""
        if self.later is None:
            return False
        if not self.on or said_home or self.residents.nobody_home_since != self.judged:
            self.later = None
            return False
        self.later = min(self.later, self._morning(now))  # a clock set back
        local = now.astimezone(self.zone)
        return now >= self.later and MORNING_FROM <= local.hour < MORNING_UNTIL

    def _tell(self, now: datetime) -> Message:
        """The message at the residents' leaving, the day's one."""
        self.told_on = now.astimezone(self.zone).date()
        self.standing, self.sent_to = LEFT, self.config.recipients
        self.later = None
        return Message(KEY, TITLE, say("guest_left"), buttons=(BUTTON,))

    def _remind_due(self) -> datetime | None:
        """G10: from when the next reminder is due: some days after guest mode went on, and
        after each reminder as many days later."""
        if not self.on or self.since is None:
            return None
        days = timedelta(days=self.config.remind_after)
        if self.reminded is None:
            return self.since + days
        day = self.reminded.astimezone(self.zone).date() + days
        return datetime.combine(day, time(REMIND_FROM), self.zone)

    def _remind(self, now: datetime) -> Message | None:
        """G10: the reminder, at the first evaluation from 18:00 to 21:00 once it is due,
        whoever is home."""
        due = self._remind_due()
        local = now.astimezone(self.zone)
        if (
            self.since is None
            or due is None
            or now < due
            or not REMIND_FROM <= local.hour < REMIND_UNTIL
        ):
            return None
        self.reminded = now
        self.standing, self.sent_to = REMINDER, self.config.recipients
        days = (local.date() - self.since.astimezone(self.zone).date()).days
        said = say("guest_reminder_day") if days <= 1 else say("guest_reminder_days", days=days)
        return Message(KEY, TITLE, said, buttons=(BUTTON,))

    def _remove(self) -> tuple[str, ...] | None:
        if self.standing is None:
            return None
        sent_to, self.standing, self.sent_to = self.sent_to, None, ()
        return sent_to

    def withdraw(self) -> tuple[str, ...] | None:
        """The block is gone: the recipients of a message that stands, which is forgotten."""
        self.later = None
        return self._remove()

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back. All of it moves alike, so that an absence judged stays the one
        judged. ``later``, a morning, is bounded where it is read."""
        step.starts(self.residents, "nobody_home_since")
        step.starts(self, "since", "judged", "reminded")

    def step(self, now: datetime, said_home: bool) -> Outcome:
        """One evaluation. ``said_home``: an entity of ``presence`` says "home" itself."""
        if self.since is not None:
            self.since = min(self.since, now)  # a clock set back
        if self.reminded is not None:
            self.reminded = min(self.reminded, now)
        clear: tuple[str, ...] | None = None
        if not self.on or (self.standing == LEFT and said_home):
            clear = self._remove()
        message: Message | None = None
        gone = self._waits()
        if gone is not None and now >= self._due(gone, now):
            self.judged = gone
            if self.told_on != now.astimezone(self.zone).date():  # at most one a day
                message = self._tell(now)
                clear = None  # the new one replaces the old by its tag
            else:
                self.later = self._morning(now)  # not lost, only later
        elif self._postponed(now, said_home):
            message, clear = self._tell(now), None
        if message is None and (message := self._remind(now)) is not None:
            clear = None
        return Outcome(clear, message)

    def next_deadline(self, now: datetime) -> datetime | None:
        """When something happens without new input."""
        moments: list[datetime | None] = [self.residents.next_deadline(now)]
        if (gone := self._waits()) is not None:
            moments.append(self._due(gone, now))
        if self.later is not None:
            at = max(self.later, now).astimezone(self.zone)
            if at.hour >= MORNING_UNTIL:
                at = datetime.combine(at.date() + timedelta(days=1), time(MORNING_FROM), self.zone)
            elif at.hour < MORNING_FROM:
                at = datetime.combine(at.date(), time(MORNING_FROM), self.zone)
            moments.append(at)
        if (due := self._remind_due()) is not None:
            at = max(due, now).astimezone(self.zone)
            if at.hour >= REMIND_UNTIL:
                at = datetime.combine(at.date() + timedelta(days=1), time(REMIND_FROM), self.zone)
            elif at.hour < REMIND_FROM:
                at = datetime.combine(at.date(), time(REMIND_FROM), self.zone)
            moments.append(at if at > now else now + NEXT)
        future = [moment for moment in moments if moment is not None and moment > now]
        return min(future) if future else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity": self.config.entity,
            "on": self.on,
            "since": _iso(self.since),
            "residents": {
                "gone_since": _iso(self.residents.nobody_home_since),
                "unknown": self.unknown,
            }
            if self.counted
            else None,
            "judged": _iso(self.judged),
            "told_on": None if self.told_on is None else self.told_on.isoformat(),
            "standing": self.standing,
            "sent_to": list(self.sent_to),
            "later": _iso(self.later),
            "reminded": _iso(self.reminded),
        }

    def restore(self, data: object, now: datetime) -> None:
        """What the state file kept; what cannot be read is left out. A start that lies ahead
        counts as now."""
        if not isinstance(data, Mapping):
            return
        if data.get("entity") == self.config.entity and data.get("on") is True:
            since = _moment(data.get("since"))
            self.on = True
            self.since = (
                now if since is None else restored_start(since, now, "since when guest mode is on")
            )
        residents = data.get("residents")
        if isinstance(residents, Mapping):
            self.counted = True
            gone = _moment(residents.get("gone_since"))
            self.residents.nobody_home_since = (
                None
                if gone is None
                else restored_start(gone, now, "since when the residents have been gone")
            )
            self.unknown = residents.get("unknown") is True
        if self.on:
            self.reminded = _moment(data.get("reminded"))
        self.judged = _moment(data.get("judged"))
        self.told_on = _day(data.get("told_on"))
        self.later = _moment(data.get("later"))
        standing, sent_to = data.get("standing"), data.get("sent_to")
        if standing in (LEFT, REMINDER) and isinstance(sent_to, list):
            self.standing = str(standing)
            self.sent_to = tuple(item for item in sent_to if isinstance(item, str))
