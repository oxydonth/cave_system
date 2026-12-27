"""Holiday mode: rules H1 to H11 of concept section 5.11.

Pure logic without Home Assistant, as ``logic.py``, ``summer.py`` and ``window_reminder.py``:
every function takes the time as an argument, so the tests drive simulated time, clock jumps
included. The controller in ``runtime.py`` passes on what is set on the dashboard (the arming
switch, the two dates and the numbers), the calendar's answers (:func:`calendar_spans`), and at
every evaluation whether someone is home (:meth:`Holiday.step`); it asks :meth:`Holiday.target`
for rows 4b and 4c of the decision table (section 5.3) and sends what :meth:`Holiday.step`
tells through ``script.cave_notify``.

* A holiday is a :class:`Span`: from the dashboard while its switch is on, or from the calendar
  (H1). When both are in effect, the dashboard's wins (H4).
* A holiday's phase (:class:`Phase`) follows from the time alone: planned before its start, the
  holiday temperature from its start, the warm-up from its end less the lead until its end plus
  ``wait_after_end``, then over (H2, H3); someone home during the warm-up ends every holiday in
  effect (H5).
* The warm-up begins before the lead when the rooms need longer by what the pre-heat has learnt
  (:attr:`Holiday.needs`), at most ``EARLIEST`` before the end; once begun it stays begun for that
  end (H3).
* Every moment is kept in UTC, so that the lead and the wait are real hours also across a change
  of the clocks to or from summer time (H10).
* A holiday is known by its end, the return: one from the calendar that was ended early, or whose
  warm-up was told, stays so while its end stays, also when the calendar's answer no longer holds
  an event merged into its start (H5, H7).
* A holiday from the calendar that begins to act while someone is home is told once, with where to
  end it (H7): unlike the dashboard's, it was set elsewhere, perhaps weeks before. In the night
  nothing is told: that is decided at 08:00.

It never changes the home mode or a room's state: all it gives is a target for rows 4b and 4c.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from enum import StrEnum
from typing import Any, Final

from .logic import HolidayTarget, restored
from .summer import Notification
from .texts import say
from .unread import Unread

# The defaults of the entities (concept section 5.11). 8 °C is the lowest target a FRITZ!Smart
# Thermo 302 takes in heat mode; lower targets are clamped to it anyway (section 5.5).
DEFAULT_TEMPERATURE: Final = 8.0
DEFAULT_WARMUP_LEAD: Final = timedelta(hours=7)
WARMUP_LEAD_MOST: Final = timedelta(hours=48)
# H3: the rooms may ask for the warm-up at most this long before the end, so that one wrong model
# does not heat an empty home for days. A longer lead set by hand stays as set.
EARLIEST: Final = timedelta(hours=12)
# H3, H10: how far a clock may step back behind the earliest beginning with the warm-up still begun.
CLOCK_SLACK: Final = timedelta(hours=2)
DEFAULT_WAIT: Final = timedelta(hours=2)
WAIT_MOST: Final = timedelta(hours=24)
# H7: the notification's id below ``cave_heating_``, and its title, which says nothing of a holiday.
KEY: Final = "holiday"
TITLE: Final = say("heating_title")
# H7: its button on the Home Assistant phone app (section 6), a link to the heating dashboard's
# start view, whose holiday card moves the end of a holiday or sets one again. It changes nothing.
BUTTONS: Final = ({"action": "URI", "title": say("open_dashboard"), "uri": "/cave-heating/rooms"},)
# Holidays ended early or told longer ago than this after their end are forgotten (H8).
FORGET_AFTER: Final = timedelta(days=30)
# H7: from the first to the second nothing is told of a calendar's holiday that begins; an all-day
# event begins at midnight.
QUIET_FROM: Final = time(22)
QUIET_UNTIL: Final = time(8)
# What a restored date may be (H8): anything else cannot be real.
_YEARS: Final = (2000, 2999)


@dataclass(frozen=True, slots=True)
class HolidayConfig:
    """The ``holiday:`` block of ``heating.yaml``, with its defaults."""

    calendar: str | None = None  # a calendar entity whose events are holidays
    title: str | None = None  # only events whose title contains this text, case ignored
    wait_after_end: timedelta = DEFAULT_WAIT


class Phase(StrEnum):
    """Where a holiday stands; ``sensor.cave_holiday`` shows the one in effect or next."""

    OFF = "off"
    PLANNED = "planned"
    HOLIDAY = "holiday"
    WARMUP = "warmup"


class Source(StrEnum):
    """Where a holiday comes from (H1)."""

    DASHBOARD = "dashboard"
    CALENDAR = "calendar"


@dataclass(frozen=True, slots=True, order=True)
class Span:
    """A holiday's start and end, both kept in UTC (H10)."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        """Hours added to either are real hours, also across a change of the clocks."""
        object.__setattr__(self, "start", self.start.astimezone(UTC))
        object.__setattr__(self, "end", self.end.astimezone(UTC))


@dataclass(frozen=True, slots=True)
class Effective:
    """A holiday, where it comes from, and its phase at one moment."""

    span: Span
    source: Source
    phase: Phase


class Refused(Exception):
    """A change on the dashboard that the holiday refuses (H9); ``key`` names the message."""

    def __init__(self, key: str, **placeholders: str) -> None:
        """Keep the message's key and its placeholders."""
        super().__init__(key)
        self.key = key
        self.placeholders = placeholders


def utc(value: datetime, zone: tzinfo) -> datetime:
    """A moment in UTC; one without a zone is local time. Hours added to or taken from it are
    real hours, also across a change of the clocks (H10)."""
    return (value if value.tzinfo is not None else value.replace(tzinfo=zone)).astimezone(UTC)


def moment(value: object, zone: tzinfo) -> datetime | None:
    """A calendar event's start or end as ``calendar.get_events`` gives it, in UTC: a date
    (``YYYY-MM-DD``, an all-day event: local midnight) or a date and time with its offset. None
    for one that cannot be read, or that lies outside the years a stored moment may have (H8):
    near the first or last year a date can have, the conversion to UTC, or the wait added to the
    end, would overflow."""
    if not isinstance(value, str):
        return None
    try:
        if len(value) == len("YYYY-MM-DD"):
            result = utc(datetime.combine(date.fromisoformat(value), time()), zone)
        else:
            result = utc(datetime.fromisoformat(value), zone)
    except ValueError, OverflowError:
        return None
    return result if _YEARS[0] <= result.year <= _YEARS[1] else None


def calendar_spans(events: object, title: str | None, zone: tzinfo) -> tuple[Span, ...]:
    """H1: the calendar's holidays: its events whose title contains ``title``, case ignored
    (every event when there is none), merged where they overlap or touch, oldest first. An all-day
    event runs from midnight before its first day to midnight after its last."""
    found: list[Span] = []
    for event in events if isinstance(events, list) else []:
        if not isinstance(event, Mapping):
            continue
        summary = event.get("summary")
        if title is not None and (
            not isinstance(summary, str) or title.casefold() not in summary.casefold()
        ):
            continue
        start, end = moment(event.get("start"), zone), moment(event.get("end"), zone)
        if start is not None and end is not None and start < end:
            found.append(Span(start, end))
    merged: list[Span] = []
    for span in sorted(found):
        if merged and span.start <= merged[-1].end:
            merged[-1] = Span(merged[-1].start, max(merged[-1].end, span.end))
        else:
            merged.append(span)
    return tuple(merged)


def _aware(value: object) -> datetime | None:
    """A stored moment, or None when it cannot be real (H8)."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None or not _YEARS[0] <= parsed.year <= _YEARS[1]:
        return None
    return parsed.astimezone(UTC)


def _spans(data: object) -> list[Span]:
    result: list[Span] = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, list) and len(item) == 2:
            start, end = _aware(item[0]), _aware(item[1])
            if start is not None and end is not None and start < end:
                result.append(Span(start, end))
    return result


def _known(span: Span, spans: set[Span] | tuple[Span, ...]) -> bool:
    """Whether ``spans`` holds the holiday of ``span``: one with the same end, the return."""
    return any(item.end == span.end for item in spans)


def _temperature(value: object, default: float, setting: str) -> float:
    """A stored temperature as it is, fitted to what the thermostats accept once they have
    reported (work package 48); the default for one outside -50 to 100 °C (issue #133)."""
    temperature = restored(value, setting)
    return default if temperature is None else temperature


class Holiday:
    """The home's holiday: what the dashboard sets, what the calendar says, and the phases."""

    def __init__(self, config: HolidayConfig, zone: tzinfo) -> None:
        """No holiday set, every number at its default and the warm-up on (H1, H3)."""
        self.config = config
        self.zone = zone
        self.temperature = DEFAULT_TEMPERATURE
        self.warmup = True
        self.warmup_lead = DEFAULT_WARMUP_LEAD
        # The dashboard's holiday: its switch and its two dates, also while it is off.
        self.armed = False
        self.start: datetime | None = None
        self.end: datetime | None = None
        # The calendar's holidays as last read, those of them ended early (H5), and the
        # holidays whose warm-up was told (H7).
        self.spans: tuple[Span, ...] = ()
        self.done: set[Span] = set()
        self.told: set[Span] = set()
        # The calendar's holidays that have begun to act and for which it is decided whether that
        # was told (H7).
        self.entered: set[Span] = set()
        # Since when the calendar cannot be read; what was last read stands (H1).
        self.unread = Unread()
        # The warm-ups that have begun: each from its beginning to its holiday's end (H3).
        self.begun: set[Span] = set()
        # H3: when the rooms need the warm-up to begin for a return at the first argument, as they
        # are at the second; None while no room asks. Set by the controller.
        self.needs: Callable[[datetime, datetime], datetime | None] = lambda _end, _now: None
        # G6 of concept section 5.19: while guest mode is on, a holiday waits as planned. Set at
        # every evaluation and never stored.
        self.waiting = False

    def configure(self, config: HolidayConfig) -> None:
        """A reload: another calendar or title makes what was read of the old one void."""
        if (config.calendar, config.title) != (self.config.calendar, self.config.title):
            self.spans = ()
            self.done = set()
            self.entered = set()
        if config.calendar != self.config.calendar:
            self.unread = Unread()
        self.config = config

    # --- The phases (H2, H3) --------------------------------------------------------------------

    def over_at(self, span: Span) -> datetime:
        """When the holiday is over: its end plus ``wait_after_end`` with the warm-up, else its
        end."""
        return span.end + (self.config.wait_after_end if self.warmup else timedelta(0))

    def warmup_from(self, span: Span) -> datetime | None:
        """When the warm-up began, or begins at the latest: the end less the lead, not before
        the start; None while the warm-up is switched off."""
        if not self.warmup:
            return None
        begun = next((item.start for item in self.begun if item.end == span.end), None)
        return max(span.start, span.end - self.warmup_lead if begun is None else begun)

    def _stays_begun(self, span: Span, now: datetime) -> bool:
        """Whether the warm-up of ``span`` has begun and stays so at ``now`` (H3), whatever the
        rooms, their sensors or the clock do since. Not much further from the end than a warm-up
        may begin: a clock that was days ahead and is set right does not heat for days."""
        most = max(self.warmup_lead, EARLIEST) + CLOCK_SLACK
        return _known(span, self.begun) and now >= span.end - most

    def phase_of(self, span: Span, now: datetime) -> Phase:
        """The holiday's phase at ``now``, from the time and whether its warm-up has begun."""
        if now < span.start:
            return Phase.PLANNED
        if now >= self.over_at(span):
            return Phase.OFF
        if not self.warmup:
            return Phase.HOLIDAY
        due = now >= span.end - self.warmup_lead or self._stays_begun(span, now)
        return Phase.WARMUP if due else Phase.HOLIDAY

    def dashboard(self) -> Span | None:
        """The dashboard's holiday while its switch is on."""
        if not self.armed or self.start is None or self.end is None or self.end <= self.start:
            return None
        return Span(self.start, self.end)

    def _candidates(self) -> Iterator[tuple[Span, Source]]:
        """The holidays that may act, the dashboard's first (H4)."""
        if (span := self.dashboard()) is not None:
            yield span, Source.DASHBOARD
        for span in self.spans:
            if not _known(span, self.done):
                yield span, Source.CALENDAR

    def current(self, now: datetime) -> Effective | None:
        """The holiday in effect at ``now``: the dashboard's when both are (H4). None while it
        waits for guest mode to go off (G6)."""
        return None if self.waiting else self.due_now(now)

    def due_now(self, now: datetime) -> Effective | None:
        """The holiday that the time asks for at ``now``, whether it waits or not."""
        for span, source in self._candidates():
            phase = self.phase_of(span, now)
            if phase in (Phase.HOLIDAY, Phase.WARMUP):
                return Effective(span, source, phase)
        return None

    def shown(self, now: datetime) -> Effective | None:
        """``sensor.cave_holiday``: the holiday in effect, or else the next one planned. One that
        waits shows as planned, with its real dates (G6)."""
        if (due := self.due_now(now)) is not None:
            return Effective(due.span, due.source, Phase.PLANNED) if self.waiting else due
        planned = [(span, source) for span, source in self._candidates() if now < span.start]
        if not planned:
            return None
        span, source = min(planned, key=lambda item: item[0].start)
        return Effective(span, source, Phase.PLANNED)

    def target(self, now: datetime) -> HolidayTarget | None:
        """Rows 4b and 4c: the holiday temperature, or the warm-up; None without a holiday."""
        current = self.current(now)
        if current is None:
            return None
        return HolidayTarget(None if current.phase is Phase.WARMUP else self.temperature)

    def _needed(self, now: datetime) -> tuple[Span, datetime] | None:
        """H3: the holiday in effect whose warm-up has not begun, and when the rooms need it to
        begin as they are now, at most ``EARLIEST`` before its end; before that moment they are
        not asked. None while there is none, or no room asks for it before the lead."""
        current = self.current(now)
        if current is None or current.phase is not Phase.HOLIDAY or not self.warmup:
            return None
        span = current.span
        earliest = max(span.start, span.end - EARLIEST)
        if now < earliest:
            return span, earliest
        needed = self.needs(span.end, now)
        return None if needed is None else (span, max(needed, earliest))

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a phase changes next without new input."""
        moments: list[datetime] = []
        if (needed := self._needed(now)) is not None:
            # Needed by now: the rooms have cooled in this evaluation, and the next one begins it.
            moments.append(max(needed[1], now + timedelta(seconds=1)))
        current, morning = self.current(now), self._quiet_until(now)
        if current is not None and morning is not None and self._undecided(current):
            moments.append(morning)
        for span, _source in self._candidates():
            moments += [span.start, self.over_at(span)]
            if (begins := self.warmup_from(span)) is not None:
                moments.append(begins)
        future = [item for item in moments if item > now]
        return min(future) if future else None

    # --- What happens at an evaluation (H3, H5, H7) ---------------------------------------------

    def step(self, now: datetime, home: bool | None) -> list[Notification]:
        """Bring the holiday to ``now``. ``home`` is True while someone is home, False while
        nobody is, None in a home without presence, where nobody is ever known to come home.

        The dashboard's holiday that is over switches itself off. One from the calendar that is
        first seen to act by day is told once when someone is home then, and not later when
        someone comes (H7). A warm-up seen for the first time is told once (H7); someone home
        during it ends every holiday in effect at once, as the end button does, so that a longer
        one from the calendar under it does not take over with someone home (H5).
        """
        self._forget(now)
        notes: list[Notification] = []
        dashboard = self.dashboard()
        if dashboard is not None and now >= self.over_at(dashboard):
            self.armed = False
        self._begin(now)
        current = self.current(now)
        if current is None:
            return notes
        if self._undecided(current) and self._quiet_until(now) is None:
            self.entered.add(current.span)
            if home and current.phase is Phase.HOLIDAY:
                notes.append(Notification(KEY, TITLE, say("holiday_begun")))
        if current.phase is not Phase.WARMUP:
            return notes
        if not _known(current.span, self.told):
            self.told.add(current.span)
            notes.append(self._warmup_note(home))
        if home:
            self.end_now(now)
        return notes

    def _undecided(self, current: Effective) -> bool:
        """H7: a holiday from the calendar acts, and it is not decided yet whether to tell it."""
        return current.source is Source.CALENDAR and not _known(current.span, self.entered)

    def _quiet_until(self, now: datetime) -> datetime | None:
        """The end of the night ``now`` lies in, or None by day."""
        local = now.astimezone(self.zone)
        if QUIET_UNTIL <= local.time() < QUIET_FROM:
            return None
        day = local.date() + timedelta(days=local.time() >= QUIET_FROM)
        return datetime.combine(day, QUIET_UNTIL, self.zone).astimezone(UTC)

    def _begin(self, now: datetime) -> None:
        """H3: begin the warm-up of the holiday in effect when its lead or the rooms ask for it,
        and keep that it has begun while its end stays; an end that was moved, or a holiday that
        is no more, is reckoned anew."""
        spans = [span for span, _source in self._candidates()]
        self.begun = {
            item
            for item in self.begun
            if any(item.end == span.end and self._stays_begun(span, now) for span in spans)
        }
        if (needed := self._needed(now)) is not None and needed[1] <= now:
            self.begun.add(Span(now, needed[0].end))
        current = self.current(now)
        if (
            current is not None
            and current.phase is Phase.WARMUP
            and not _known(current.span, self.begun)
            and (begins := self.warmup_from(current.span)) is not None
        ):
            self.begun.add(Span(begins, current.span.end))

    def read(self, spans: tuple[Span, ...], now: datetime) -> None:
        """H1: the calendar's holidays as just read. One first seen after its end is in the past
        and does nothing: it counts as ended (H9)."""
        known = set(self.spans)
        self.done |= {span for span in spans if not _known(span, known) and span.end <= now}
        self.spans = spans
        self.unread.works()

    def in_effect(self, now: datetime) -> list[Effective]:
        """Every holiday in effect at ``now``, whether it waits or not, the dashboard's first."""
        return [
            Effective(span, source, phase)
            for span, source in self._candidates()
            if (phase := self.phase_of(span, now)) in (Phase.HOLIDAY, Phase.WARMUP)
        ]

    def end_now(self, now: datetime, ends: Collection[datetime] | None = None) -> bool:
        """``button.cave_end_holiday``: end every holiday in effect now (H5). False when none
        is. One that waits for guest mode ends as well (G6). With ``ends`` only those that end at
        one of these moments, by which a holiday is known (Z5 of concept section 5.21)."""
        ending = [
            current for current in self.in_effect(now) if ends is None or current.span.end in ends
        ]
        for current in ending:
            self._end(current)
        return bool(ending)

    def _end(self, current: Effective) -> None:
        if current.source is Source.DASHBOARD:
            self.armed = False
        else:
            self.done.add(current.span)

    def _forget(self, now: datetime) -> None:
        def keep(span: Span) -> bool:
            return now < span.end + self.config.wait_after_end + FORGET_AFTER

        self.done = {span for span in self.done if keep(span)}
        self.told = {span for span in self.told if keep(span)}
        self.entered = {span for span in self.entered if keep(span)}

    def stamp(self, value: datetime) -> str:
        """A moment as a refusal's message says it in either language, in local time:
        ``2030-01-07 13:00``."""
        return f"{value.astimezone(self.zone):%Y-%m-%d %H:%M}"

    def _warmup_note(self, home: bool | None) -> Notification:
        """H7: the one message at the start of a holiday's warm-up. It names no end, time or
        room; the dashboard shows those."""
        return Notification(KEY, TITLE, say("holiday_home" if home else "holiday_warmup"))

    # --- Changes on the dashboard (H1, H9) ------------------------------------------------------

    def set_start(self, value: datetime) -> None:
        """``datetime.cave_holiday_start``: refused while the switch is on and it is not before
        the end."""
        value = utc(value, self.zone)
        if self.armed and self.end is not None and value >= self.end:
            raise Refused(
                "holiday_end_before_start", start=self.stamp(value), end=self.stamp(self.end)
            )
        self.start = value

    def set_end(self, value: datetime) -> None:
        """``datetime.cave_holiday_end``: refused while the switch is on and it is not after the
        start."""
        value = utc(value, self.zone)
        if self.armed and self.start is not None and value <= self.start:
            raise Refused(
                "holiday_end_before_start", start=self.stamp(self.start), end=self.stamp(value)
            )
        self.end = value

    def arm(self, on: bool, now: datetime) -> None:
        """``switch.cave_holiday``: on needs both dates, the end after the start, and an end that
        is still ahead (H9)."""
        if not on:
            self.armed = False
            return
        if self.start is None or self.end is None:
            raise Refused("holiday_dates_missing")
        if self.end <= self.start:
            raise Refused(
                "holiday_end_before_start", start=self.stamp(self.start), end=self.stamp(self.end)
            )
        if now >= self.end:
            raise Refused("holiday_over", end=self.stamp(self.end))
        self.armed = True

    # --- The state file (H8) --------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Everything kept across a restart."""

        def spans(items: set[Span] | tuple[Span, ...]) -> list[list[str]]:
            return [[span.start.isoformat(), span.end.isoformat()] for span in sorted(items)]

        return {
            "temperature": self.temperature,
            "warmup": self.warmup,
            "warmup_lead": self.warmup_lead.total_seconds(),
            "armed": self.armed,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "calendar": self.config.calendar,
            "title": self.config.title,
            "spans": spans(self.spans),
            "done": spans(self.done),
            "told": spans(self.told),
            "entered": spans(self.entered),
            "begun": spans(self.begun),
            **self.unread.stored(),
        }

    def restore(self, data: object) -> None:
        """What the state file kept; a value that cannot be read or be real is left out."""
        if not isinstance(data, Mapping):
            return
        self.temperature = _temperature(
            data.get("temperature"), DEFAULT_TEMPERATURE, "the holiday temperature"
        )
        if isinstance(data.get("warmup"), bool):
            self.warmup = data["warmup"]
        lead = data.get("warmup_lead")
        if (
            not isinstance(lead, bool)
            and isinstance(lead, int | float)
            and 0 <= lead <= WARMUP_LEAD_MOST.total_seconds()
        ):
            self.warmup_lead = timedelta(seconds=lead)
        self.start, self.end = _aware(data.get("start")), _aware(data.get("end"))
        self.armed = data.get("armed") is True and self.dashboard_ready()
        self.told = set(_spans(data.get("told")))
        self.begun = set(_spans(data.get("begun")))
        if data.get("calendar") == self.config.calendar:
            self.unread.restore(data.get("unread_since"))
        if (data.get("calendar"), data.get("title")) == (self.config.calendar, self.config.title):
            self.spans = tuple(_spans(data.get("spans")))
            self.done = set(_spans(data.get("done")))
            self.entered = set(_spans(data.get("entered")))

    def dashboard_ready(self) -> bool:
        """Whether the dashboard's dates make a holiday: both set, the end after the start."""
        return self.start is not None and self.end is not None and self.start < self.end
