"""Public holidays and days off in the controller (concept section 5.20, work package 111).

:class:`DaysOffFeature` reads the weeks of the rooms' schedule helpers and the calendar of the
public holidays, and answers the controller what a room's schedule says now
(:meth:`DaysOffFeature.schedule`). Every reader of a room's schedule asks
``HeatingRuntime.schedule_state``, which asks here. The rules are ``days_off.py``'s.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.util import dt as dt_util

from .builtin_features import CALENDAR_AHEAD, CALENDAR_CHECK, CALENDAR_TIMEOUT
from .clock_step import ClockStep
from .const import DOMAIN
from .days_off import AHEAD, KEY, DaysOff, DaysOffConfig, public_days
from .features import DeclaredSwitch, OptionalFeature
from .values import moment
from .week import week_from_schedule

if TYPE_CHECKING:
    from .runtime import HeatingRuntime, RoomRuntime
    from .schema import HeatingConfig

_LOGGER = logging.getLogger(__package__)

SCHEDULE: Final = "schedule"
# The integration whose calendar lists the days that are worked, the opposite of what is asked.
WORKDAY: Final = "workday"
_NEXT_EVENT: Final = "next_event"


async def _answer(hass: HomeAssistant, domain: str, action: str, data: dict[str, Any]) -> Any:
    """What an action answers for the one entity of ``data``."""
    response = await hass.services.async_call(
        domain, action, data, blocking=True, return_response=True
    )
    return response.get(data[ATTR_ENTITY_ID]) if isinstance(response, Mapping) else None


class DaysOffFeature(OptionalFeature[DaysOff, DaysOffConfig]):
    """Public holidays and days off, kept across a reload."""

    name = "the days off"
    key = KEY
    entities = tuple(
        DeclaredSwitch(key=day, unrecorded=frozenset({"public_holiday", "follows_sunday"}))
        for day in AHEAD
    )
    # Which schedules' weeks are known, and nothing else (DO8): ``reports`` gives neither the
    # dates, chosen or read, nor the calendar's name, which may tell the region.
    shows = frozenset({"weeks"})
    words = "failing_days_off"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self._sources: frozenset[str] = frozenset()  # the rooms' schedule helpers
        self._unsub: list[CALLBACK_TYPE] = []
        self.calendar_due: datetime | None = None  # when the calendar is read next
        self._asking = False

    # --- Its life -----------------------------------------------------------------------------

    def block(self, config: HeatingConfig) -> DaysOffConfig | None:
        return config.days_off

    def is_on(self, key: str, now: datetime) -> bool:
        """The day of the switch was chosen by hand (DO5). The date is kept, so at midnight
        "tomorrow" is off and "today" on, and a day later "today" is off."""
        return self.instance is not None and self.instance.is_chosen(AHEAD[key], now)

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``public_holiday``: whether the calendar names the day, None while it was not read;
        ``follows_sunday``: whether the rooms follow their Sunday on it, for either reason
        (DO2)."""
        if (days := self.instance) is None:
            return {}
        day = days.today(now) + timedelta(days=AHEAD[key])
        return {
            "public_holiday": days.is_public(day),
            "follows_sunday": days.follows_sunday(day),
        }

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """On: the rooms follow their Sunday on the day. Off: it is an ordinary one again, unless
        it is a public holiday."""
        if self.instance is not None:
            self.instance.choose(AHEAD[key], on, now)

    def reports(self, stored: Mapping[str, Any]) -> Mapping[str, Any]:
        """Only in a home with the block; None where it is in the file and could not be set up."""
        if self.block(self.host.config) is None:
            return {}
        days = self.instance
        return {KEY: None if days is None else {"weeks": sorted(days.weeks)}}

    def create(self, block: DaysOffConfig, config: HeatingConfig, now: datetime) -> DaysOff:
        return DaysOff(block, dt_util.get_default_time_zone())

    def restore_into(self, instance: DaysOff, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored)

    def reconfigure(
        self, instance: DaysOff, block: DaysOffConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.zone = dt_util.get_default_time_zone()

    def settled(self, config: HeatingConfig, now: datetime) -> None:
        """Follow the helpers of the applied file, and read all of them and the calendar anew."""
        instance, block = self.instance, self.block(config)
        if instance is None or block is None:
            return
        sources = frozenset(
            room.schedule
            for room in config.rooms
            if room.schedule is not None and room.schedule.startswith(f"{SCHEDULE}.")
        )
        instance.configure(block, sources)
        self.calendar_due = now if block.public_holidays is not None else None
        self._stop_listening()
        self._sources = sources
        if not sources:
            return
        # A helper whose week is edited writes its state, also when it stays the same: Home
        # Assistant then tells ``state_reported``.
        hass = self.host.hass
        self._unsub = [
            async_track_state_change_event(hass, sources, self._written),
            async_track_state_report_event(hass, sources, self._written),
        ]
        for source in sorted(sources):
            self._ask_week(source)

    def drop(self, instance: DaysOff | None, now: datetime) -> None:
        self.calendar_due = None
        self._stop_listening()

    def stopping(self, now: datetime) -> None:
        self._stop_listening()

    def _stop_listening(self) -> None:
        for unsub in self._unsub:
            unsub()
        self._unsub = []
        self._sources = frozenset()

    # --- What the schedule says (DO4) ---------------------------------------------------------

    def schedule(self, room: RoomRuntime, state: State | None, now: datetime) -> State | None:
        """The state of the room's schedule helper as it counts now: ``state`` itself without the
        block, on an ordinary day and when the answer fails, else a state in its place."""
        if self.instance is None or state is None:
            return state
        call = partial(self._schedule, self.instance, state, now)
        return self.host.room_hook(self, room, "its schedule", call, lambda: state)

    @staticmethod
    def _schedule(instance: DaysOff, state: State, now: datetime) -> State:
        shown = instance.schedule(
            state.entity_id, state.state, moment(state.attributes.get(_NEXT_EVENT)), now
        )
        if shown is None:
            return state
        return State(
            state.entity_id,
            "on" if shown.on else "off",
            {**state.attributes, _NEXT_EVENT: shown.next_event},
        )

    def read_home(self, now: datetime) -> None:
        """An evaluation, first of all: the dates move on, and a change that no helper told, at
        midnight, by a switch or on a day off, is told to the rooms as the helper's is."""
        instance, host = self.instance, self.host
        if instance is None:
            return
        if host.started:  # until then the server's clock may be behind
            instance.tidy(now)
        for room in host.rooms.values():
            if room.config.schedule in self._sources:
                host.follow_schedule(room, now)

    def clock_stepped(self, step: ClockStep) -> None:
        """The days are dates and stay; the calendar is read no later."""
        step.dues(self, "calendar_due")  # not read while Home Assistant starts
        if self.instance is not None:
            self.instance.unread.clock_stepped(step)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        instance = self.instance
        if instance is None:
            return []
        moments: list[datetime | None] = [*instance.moments(now)]
        if self.host.started and self.calendar_due is not None and not self._asking:
            moments.append(max(self.calendar_due, now + timedelta(seconds=1)))
        return moments

    def hears(self) -> Iterable[str]:
        return () if self.calendar is None else (self.calendar,)

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        """The calendar of the public holidays changed: it is read again at once."""
        self.calendar_due = now

    # --- The helpers' weeks -------------------------------------------------------------------

    @callback
    def _written(self, event: Event[Any]) -> None:
        self._ask_week(event.data["entity_id"])

    def _ask_week(self, source: str) -> None:
        self.host.entry.async_create_task(
            self.host.hass,
            self._read_week(source),
            f"{DOMAIN} reads the week of {source}",
            eager_start=False,
        )

    async def _read_week(self, source: str) -> None:
        """A helper that does not answer, or not with a week, changes nothing: what was last read
        stands (DO6)."""
        try:
            answer = await _answer(
                self.host.hass, SCHEDULE, "get_schedule", {ATTR_ENTITY_ID: source}
            )
        except Exception as err:  # it is read again when the helper writes its state
            _LOGGER.debug("The week of %s could not be read: %r", source, err)
            return
        week, instance = week_from_schedule(answer), self.instance
        if (
            week is not None
            and instance is not None
            and source in self._sources
            and instance.set_week(source, week)
        ):
            self.host.evaluate()

    # --- The calendar of the public holidays (DO1) --------------------------------------------

    @property
    def calendar(self) -> str | None:
        """The calendar the applied file names."""
        return None if self.instance is None else self.instance.config.public_holidays

    def lists_workdays(self) -> bool:
        """Whether the calendar is the Workday integration's, whose events are the days that are
        worked: it is not read, or every working day would be a Sunday."""
        if (calendar := self.calendar) is None:
            return False
        entry = er.async_get(self.host.hass).async_get(calendar)
        return entry is not None and entry.platform == WORKDAY

    def before_rooms(self, now: datetime, away: bool) -> None:
        """Read the calendar when it is due: at the start, after a reload, when the calendar
        writes its state and every ``CALENDAR_CHECK``."""
        instance, calendar, due = self.instance, self.calendar, self.calendar_due
        if instance is None or calendar is None or due is None or not self.host.started:
            return
        if self.lists_workdays():
            instance.public = None
            instance.unread.works()
            self.calendar_due = now + CALENDAR_CHECK
            return
        if self._asking or now < due:
            return
        self._asking = True
        self.calendar_due = now + CALENDAR_CHECK
        self.host.entry.async_create_task(
            self.host.hass,
            self._read_calendar(calendar, now),
            f"{DOMAIN} calendar of the public holidays",
            eager_start=False,
        )

    async def _read_calendar(self, calendar: str, now: datetime) -> None:
        """Ask for the events from the day before yesterday, whose night may still count, to
        ``CALENDAR_AHEAD``. An answer that fails or takes too long changes nothing (DO6)."""
        host, answer = self.host, None
        try:
            async with asyncio.timeout(CALENDAR_TIMEOUT):
                answer = await _answer(
                    host.hass,
                    "calendar",
                    "get_events",
                    {
                        ATTR_ENTITY_ID: calendar,
                        "start_date_time": now - timedelta(days=2),
                        "end_date_time": now + CALENDAR_AHEAD,
                    },
                )
        except Exception as err:  # what was last read stands
            _LOGGER.info(
                "The calendar of the public holidays could not be read: %s", type(err).__name__
            )
        finally:
            self._asking = False
        events = answer.get("events") if isinstance(answer, Mapping) else None
        instance = self.instance
        if instance is not None and self.calendar == calendar and not self.lists_workdays():
            days = public_days(events)
            if days is not None:
                instance.public = days
                instance.unread.works()
                instance.tidy(dt_util.utcnow())
            elif host.hass.states.get(calendar) is not None:  # a missing one has its own notice
                instance.unread.failed(dt_util.utcnow())
        host.evaluate()  # also for the timer of the next read
