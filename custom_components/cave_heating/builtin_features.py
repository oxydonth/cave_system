"""The heating's features that implement :class:`features.Feature` (work package 57).

Each class holds what ``runtime.py`` once held for its feature: how it is configured from the
applied file, restored from the state file, when it next needs the timer, what it stores and what
it does in an evaluation. ``runtime.py`` lists them in ``HeatingRuntime._features``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import TrackStates, async_track_state_change_filtered
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .airing import SENT, Airing, AiringConfig, Candidate, Inputs, outdoor_dew_point
from .book import ALARM, CONTACT_OPEN, MOULD_HIGH, OPENINGS, Book
from .book import MEASURES as BOOK_MEASURES
from .clock_step import ClockStep
from .clock_watch import stepped
from .const import (
    AIRING_REMINDER,
    DOMAIN,
    HOLIDAY,
    ISSUE_BOOK_WAITS,
    MOULD,
    MOULD_PROTECTION,
    MOULD_PROTECTION_TEMPERATURE,
    ON_OUR_WAY,
)
from .dry_air import KEY as DRY_KEY
from .dry_air import Conditions as DryConditions
from .dry_air import DryAir, DryAirConfig, RoomSpec
from .dry_air import Reading as DryReading
from .features import (
    DeclaredEntity,
    DeclaredSwitch,
    Feature,
    OptionalFeature,
    named,
    named_each,
    refused,
    without_anywhere,
)
from .guest_devices import KEY as QUESTION_KEY
from .guest_devices import NewDevices, names_by_hash, new_client
from .guest_mode import KEY as GUEST_KEY
from .guest_mode import GuestConfig, GuestMode
from .holiday import BUTTONS as HOLIDAY_BUTTONS
from .holiday import Holiday, HolidayConfig, Refused, Span, calendar_spans
from .home_features import _outdoor_celsius
from .insights import (
    HEAT_CALL,
    HOME,
    OFF,
    WINDOW_OPEN,
    Insights,
    InsightsConfig,
    heat_call,
    key_of,
    windows_open,
)
from .language import current
from .leaving import (
    ALSO,
    FAILED,
    MACHINE,
    MAYBE,
    NOTHING,
    WINDOW,
    Item,
    Leaving,
    LeavingConfig,
    Seen,
)
from .leaving import KEY as NOTE_KEY
from .logic import UNAVAILABLE_STATES, Contact, HomeMode, Presence, contact_of
from .mould import Level, MouldConfig, MouldGuard, dew_point
from .on_our_way import End, OnOurWay
from .open_windows import CONTACT, DETECTION, GUESS, WindowSource, decided
from .open_windows import sources as window_sources
from .pollen_line import AIRING as AIRING_LINE
from .pollen_line import EVENING as EVENING_LINE
from .pollen_line import pollen_line
from .radiator_check import NOHEAT_KEY, RadiatorCheck, RadiatorConfig, Reading, View
from .stored import read_part
from .summer import DayClock
from .summer_hints import (
    FRESH,
    NIGHT_END,
    DampRoom,
    SummerHints,
    SummerHintsConfig,
)
from .summer_hints import Inputs as HintInputs
from .summer_hints import Room as HintRoom
from .summer_hints import Unit as HintUnit
from .window_guess import WindowGuess, guessed
from .window_reminder import Conditions, Message, WindowReminder, WindowReminderConfig, held_back
from .window_reminder import room_key as window_key
from .window_reminder import sources as reminder_sources

if TYPE_CHECKING:
    from .runtime import HeatingRuntime
    from .schema import HeatingConfig

# How often the insights' figures are stored at the latest (concept section 5.8, I7). Its timer
# also counts them at least this often: the insights take a longer gap than the pre-heat's
# ``GAP_MAX`` as not known (I3, issue #169).
INSIGHTS_CHECKPOINT: Final = timedelta(hours=1)
# After the insights failed, none of their moments is due again before this long.
INSIGHTS_RETRY: Final = timedelta(minutes=5)
# How often the holiday calendar is read at the latest, how long an answer may take, and how far
# ahead it is read (concept section 5.11, H1).
CALENDAR_CHECK: Final = timedelta(minutes=15)
CALENDAR_TIMEOUT: Final = 10.0
CALENDAR_AHEAD: Final = timedelta(days=60)
# After the holiday failed, none of its moments, the calendar's read among them, is due again
# before this long (concept section 5.11).
HOLIDAY_RETRY: Final = timedelta(minutes=5)
# Work package 90, rule J7: the integration whose sensors say that a machine is running.
_LAUNDRY: Final = "cave_laundry"
# After the airing reminder failed, none of its moments is due again before this long (A2).
AIRING_RETRY: Final = timedelta(minutes=5)
# The states of the other integrations the summer hints read (concept section 5.15, E6).
COOLING_PREFIX: Final = "climate.cave_cooling_"
WARNINGS: Final = "sensor.cave_weather_warnings"
_WARNING_KINDS: Final = frozenset({"storm", "thunderstorm", "rain"})
_WARNINGS_MOST: Final = 100
# How long warnings that cannot be read yet are waited for (A10, M13).
WARNINGS_AWAITED: Final = timedelta(minutes=5)
# M13: the level from which a warning holds the mould message back.
MOULD_WARNING_LEVEL: Final = 2
# The book of days, a store of its own (work package 84, concept section 5.8).
BOOK_KEY: Final = f"{DOMAIN}.days"
BOOK_VERSION: Final = 1

_LOGGER = logging.getLogger(__package__)
# The reasons (concept section 14.5) with which a unit that does not cool only rests (E17).
_RESTING: Final = frozenset({"idle", "start_delay", "protection"})


def _unit_on(state: State) -> bool:
    """E17: whether a unit cools or only rests. Any other reason, such as an off at the remote
    (C9) or a unit out of reach, counts as switched off, though the entity stays ``cool``."""
    if state.attributes.get("hvac_action") == "cooling":
        return True
    return state.state != "off" and state.attributes.get("reason") in _RESTING


#: What the download has of each room of the mould guard: all that the state file keeps (M12).
_MOULD_ROOM_SHOWN: Final = frozenset(
    {"level", "known_at", "high_since", "alerted", "text", "title", "needs_protection"}
)


class MouldFeature(OptionalFeature[MouldGuard, MouldConfig]):
    """The mould guard (concept section 5.12, M12), kept across a reload."""

    name = "the mould guard"
    key = MOULD
    entities = (
        DeclaredSwitch(key=MOULD_PROTECTION),
        DeclaredEntity(platform=Platform.NUMBER, key=MOULD_PROTECTION_TEMPERATURE),
    )
    shows = frozenset({"switch", "temperature", "rooms"})
    words = "failing_mould"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self._awaited = _AwaitedWarnings()

    def block(self, config: HeatingConfig) -> MouldConfig | None:
        return config.mould

    def is_on(self, key: str, now: datetime) -> bool:
        """The protection may raise a room's target (row 4a, M9); the first time the switch
        appears it is off, and the guard only shows and notifies."""
        return self.instance is not None and self.instance.switch_on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``rooms``: the ids of the rooms the guard covers (M1), which the notification
        package's "High humidity" leaves out (M11)."""
        return {"rooms": self.instance.covered() if self.instance is not None else []}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """Off ends every protection; each room returns to what rows 4b to 8 give it."""
        if self.instance is not None:
            self.instance.switch_on = on

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        shown = super().download(name, entry, config)
        if isinstance(shown, dict) and "rooms" in shown:
            shown["rooms"] = named_each(shown["rooms"], partial(named, keys=_MOULD_ROOM_SHOWN))
        return shown

    def _rooms(self, config: HeatingConfig) -> tuple[dict[str, str], set[str], timedelta]:
        """The rooms that take part with their names, the watched ones among them, and how long
        a level is held."""
        rooms = {room.id: room.name for room in config.rooms if room.mould_guarded}
        # The watched rooms take part as the heated ones, without the protection (M1, M9).
        unheated = {room.id for room in config.watched_rooms if room.mould_guarded}
        rooms |= {room.id: room.name for room in config.watched_rooms if room.id in unheated}
        return rooms, unheated, config.timing.sensor_stale

    def create(self, block: MouldConfig, config: HeatingConfig, now: datetime) -> MouldGuard:
        rooms, unheated, hold = self._rooms(config)
        guard = MouldGuard(block, rooms, hold, unheated)
        guard.language = partial(current, self.host.hass)
        guard.no_airing = self._no_airing
        return guard

    def _no_airing(self, room_id: str) -> str | None:
        """E16 of concept section 5.15: what "Mould risk" says in place of the advice to air."""
        return self.host.airing_brings_damp(room_id)

    def restore_into(self, instance: MouldGuard, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored, now)

    def reconfigure(
        self, instance: MouldGuard, block: MouldConfig, config: HeatingConfig, now: datetime
    ) -> None:
        rooms, unheated, hold = self._rooms(config)
        instance.configure(block, rooms, hold, unheated)

    def drop(self, instance: MouldGuard | None, now: datetime) -> None:
        """Every room's notification it showed is removed."""
        if instance is not None:
            for message in instance.close():
                self.host.send_mould(message)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        """When a notification of the guard falls due, a level held lapses, and a humidity
        sensor it reads turns stale (M2, M7, M9); for a watched room also its temperature sensor,
        which no room's deadlines cover."""
        guard, host = self.instance, self.host
        if guard is None or not host.started:
            return []
        moments: list[datetime | None] = [guard.next_deadline(now)]
        moments += [*_warning_moments(host.hass), *self._awaited.moments()]
        stale = host.config.timing.sensor_stale
        for room_id in guard.rooms:
            sensors: tuple[str | None, ...] = ()
            if (room := host.rooms.get(room_id)) is not None:
                sensors = (room.config.humidity_sensor,)
            elif (watched := host.watched.get(room_id)) is not None:
                sensors = (watched.temperature_sensor, watched.humidity_sensor)
            for sensor in sensors:
                if sensor and host.fresh_reading(sensor, now) is not None:
                    last = host.sensor_last_report(sensor)
                    if last is not None:
                        moments.append(last + stale)
        return moments

    def sensors(self) -> Iterable[str]:
        """The weather warnings, whose end a held notification waits for (M13)."""
        return (WARNINGS,) if self.instance is not None else ()

    def started(self, now: datetime) -> None:
        """The notifications shown before are shown again, in the UI only (M8)."""
        self._awaited.started = now
        if self.instance is not None:
            self.instance.started(now)

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)
        self._awaited.clock_stepped(step)

    def after_rooms(self, now: datetime, away: bool) -> None:
        """A watched room's readings (M2), then the guard's notifications; nothing before Home
        Assistant has started (M8)."""
        guard, host = self.instance, self.host
        if guard is None:
            return
        for room in host.watched.values():
            if room.id not in guard.rooms:
                continue
            read = partial(host.fresh_reading, room.temperature_sensor, now)
            temperature = host.hook(self, f"the temperature of room {room.id}", read, lambda: None)
            host.observe_mould(room.id, room.humidity_sensor, temperature, now)
        if host.started:
            awaited = self._awaited.holds(host.hass, now)
            warned = awaited or _warning_in_force(host.hass, now, MOULD_WARNING_LEVEL)
            for message in guard.step(now, warning=warned):
                host.send_mould(message)


class AiringFeature(OptionalFeature[Airing, AiringConfig]):
    """The airing reminder (concept section 5.14, A1 to A10), kept across a reload: the first
    feature added through the interface of ``features.py`` (work package 71)."""

    name = "the airing reminder"
    # It reads the guard's present risks (section 5.14), and a morning hint sent now keeps it from
    # judging the day (section 5.15, E7).
    after = ("the mould guard", "the summer hints")
    key = AIRING_REMINDER
    entities = (DeclaredSwitch(key=AIRING_REMINDER),)
    # Not its days: a day that waited says that nobody was home (A8).
    shows = frozenset({"switch"})
    words = "failing_airing"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.retry: datetime | None = None  # after a failure, not before
        self._awaited = _AwaitedWarnings()

    def block(self, config: HeatingConfig) -> AiringConfig | None:
        return config.airing_reminder

    def is_on(self, key: str, now: datetime) -> bool:
        """It judges and notifies; the first time the switch appears it is on."""
        return self.instance is not None and self.instance.switch_on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``rooms``: those that take part (A6); ``last``: what it found last, with the day, the
        result, the rooms named and the dew points (A7)."""
        reminder = self.instance
        if reminder is None:
            return {"rooms": [], "last": None}
        return {"rooms": list(reminder.covered), "last": reminder.shown()}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """Off sends nothing and counts no day (A6)."""
        if self.instance is not None:
            self.instance.turn(on, now)

    @staticmethod
    def _covered(config: HeatingConfig) -> tuple[str, ...]:
        """The rooms the mould guard covers, in the order of the file with the watched rooms
        after the others (A4, M1, M11)."""
        heated = (room.id for room in config.rooms if room.mould_guarded)
        watched = (room.id for room in config.watched_rooms if room.mould_guarded)
        return (*heated, *watched)

    def create(self, block: AiringConfig, config: HeatingConfig, now: datetime) -> Airing:
        return Airing(block, dt_util.get_default_time_zone(), covered=self._covered(config))

    def restore_into(self, instance: Airing, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored, now)

    def reconfigure(
        self, instance: Airing, block: AiringConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.configure(block, self._covered(config), now)

    def started(self, now: datetime) -> None:
        self._awaited.started = now

    def sensors(self) -> Iterable[str]:
        """The outdoor humidity sensor, and the weather warnings (A10)."""
        humidity = self.host.config.outdoor_humidity
        if self.instance is None or humidity is None:
            return ()
        return (humidity, WARNINGS)

    def awaits_report(self) -> bool:
        """A day waits for a reading (A3): a report of the humidity sensor, or of the outdoor
        temperature's, is a reason to judge it again."""
        reminder = self.instance
        return reminder is not None and reminder.waiting is not None

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        reminder = self.instance if self.host.started else None
        if reminder is None:
            return []
        warnings = [*_warning_moments(self.host.hass), *self._awaited.moments()]
        moments = [reminder.next_deadline(now), *warnings]
        retry = self.retry
        if retry is None:
            return moments
        # A day left waiting by a failure is judged again once the retry is due (A2).
        return [*(None if m is None else max(m, retry) for m in moments), retry]

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)
        self._awaited.clock_stepped(step)
        step.ends(self, "retry")

    def step_failed(self, now: datetime) -> None:
        """A day that waits is tried again after ``AIRING_RETRY`` (A2)."""
        self.retry = now + AIRING_RETRY

    def step_ok(self, now: datetime) -> None:
        self.retry = None

    def after_rooms(self, now: datetime, away: bool) -> None:
        """Judge the morning when it is due, and send the message (A1 to A7). Nothing before Home
        Assistant has finished starting; it reads and never sends a command (A9)."""
        reminder, host = self.instance, self.host
        if reminder is None or not host.started:
            return
        holiday = host.holiday
        awaited = self._awaited.holds(host.hass, now)
        message = reminder.step(
            now,
            home=not away,
            holiday=holiday is not None and holiday.current(now) is not None,
            warning=awaited or _warning_in_force(host.hass, now),
            read=lambda: self._read(now),
        )
        if message is not None:
            host.send(message, reminder.config.recipients)

    def _read(self, now: datetime) -> Inputs:
        """The readings of this moment (A2, A4): the outdoor dew point from the outdoor
        temperature and humidity, both fresh, and each room of the guard with known readings."""
        host = self.host
        config = host.config
        guard = host.mould
        humidity = (
            host.fresh_reading(config.outdoor_humidity, now)
            if config.outdoor_humidity is not None
            else None
        )
        rooms: list[Candidate] = []
        unknown = 0
        for room_id in self.instance.covered if self.instance is not None else ():
            guarded = guard.rooms.get(room_id) if guard is not None else None
            if guard is None or guarded is None or guarded.risk is None:
                unknown += 1
                continue
            rooms.append(
                Candidate(
                    id=room_id,
                    name=guarded.name,
                    heated=guarded.heated,
                    surface_humidity=guarded.risk.surface_humidity,
                    dew_point=guarded.risk.dew_point,
                    notified=guard.in_force(room_id),
                )
            )
        line = pollen_line(host.hass, AIRING_LINE)
        return Inputs(outdoor_dew_point(host.outdoor, humidity), tuple(rooms), unknown, line)


class LeavingFeature(OptionalFeature[Leaving, LeavingConfig]):
    """The note of what is still open or on (concept section 5.18, J1 to J16), kept across a
    reload. It only tells (J16). It stands before the window reminder in the controller's list, so
    that a reminder due in the same evaluation is put off by the note instead of following it."""

    # A warning that names this feature comes only at a departure, so neither says so (J12).
    name = "an optional message"
    failure = "%s failed; the rest goes on"
    key = "leaving_note"
    entities = (DeclaredSwitch(key=key, unrecorded=frozenset({"last"})),)
    # The others are not even there (``download``): they say when the home was left (J12).
    shows = frozenset({"switch"})
    # Not which one: the note goes out when everybody leaves (J12).
    words = "failing_optional"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        #: The recipients of a note that stands from before a start at which the block is gone:
        #: it is removed once Home Assistant has started.
        self._orphan: tuple[str, ...] | None = None
        #: Whether a part of the last reading could not be read.
        self._part_failed = False

    def block(self, config: HeatingConfig) -> LeavingConfig | None:
        return config.leaving_note

    def is_on(self, key: str, now: datetime) -> bool:
        """The note is sent; the first time the switch appears it is on. While it is off, the
        window reminder's message at leaving stays away too (J9)."""
        return self.instance is not None and self.instance.switch_on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``last``: what came of the last time, ``sent``, ``nothing``, ``came_back``,
        ``switched_off`` or ``failed``."""
        return {"last": self.instance.last if self.instance is not None else None}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """It governs messages only."""
        if self.instance is not None:
            self.instance.turn(on)

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        if isinstance(entry, Mapping):
            entry = {"switch": entry.get("switch")}
        return super().download(name, entry, config)

    def create(self, block: LeavingConfig, config: HeatingConfig, now: datetime) -> Leaving:
        return Leaving(block, config.away_delay, dt_util.get_default_time_zone())

    def restore_into(self, instance: Leaving, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored)

    def reconfigure(
        self, instance: Leaving, block: LeavingConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.configure(block, config.away_delay)

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        stored = self.kept
        if self.block(config) is None and self.instance is None and stored is not None:
            gone = Leaving(LeavingConfig(), config.away_delay, dt_util.get_default_time_zone())
            gone.restore(stored)
            self._orphan = gone.withdraw()
        super().configure(config, now)
        if self.host.started:  # a valid file that came only after the start, without the block
            self.started(now)

    def drop(self, instance: Leaving | None, now: datetime) -> None:
        """The block is gone: a note that stands is removed."""
        if instance is not None and (sent_to := instance.withdraw()) is not None:
            self.host.clear(NOTE_KEY, sent_to)

    def started(self, now: datetime) -> None:
        orphan, self._orphan = self._orphan, None
        if orphan is not None:
            self.host.clear(NOTE_KEY, orphan)

    def sensors(self) -> Iterable[str]:
        """What the note may name and no room's own listening covers: the entries of ``also``
        and the laundry's machines."""
        if (leaving := self.instance) is None:
            return ()
        found = [also.entity for also in leaving.config.also]
        if leaving.config.machines:
            found += [entry.entity_id for entry in self._machines()]
        return tuple(dict.fromkeys(found))

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        leaving = self.instance if self.host.started else None
        if leaving is None:
            return []
        return [leaving.next_deadline(now, self.host.away.nobody_home_since)]

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)

    def after_rooms(self, now: datetime, away: bool) -> None:
        """Follow the departure, send the note when it is due and remove it (J1 to J15). Nothing
        before Home Assistant has finished starting; it sends no command (J16)."""
        leaving, host = self.instance, self.host
        if leaving is None or not host.started:
            return
        seen = Seen(
            gone_since=host.away.nobody_home_since,
            # G8 of section 5.19: guest mode counts as somebody at home.
            home=host.guest_on
            or any(
                host.presence.effective(entity, now) is Presence.HOME
                for entity in host.config.presence
            ),
            mode=host.home_mode.value,
        )
        self._part_failed = False
        outcome = leaving.step(
            now,
            seen,
            read=lambda: self._read(leaving, now),
            holds=lambda item: self._holds(leaving, item),
            also_on=lambda: any(self._on(also.entity) for also in leaving.config.also),
        )
        if self._part_failed and leaving.last == NOTHING:
            leaving.last = FAILED  # what could not be read is not "nothing"
        if outcome.clear is not None:
            host.clear(NOTE_KEY, outcome.clear)
        if outcome.message is None:
            return
        reminder = host.window_reminder
        # J9, at once, so that a reminder due in this evaluation waits; taken back if the note
        # does not go.
        undo = None if reminder is None else reminder.told(outcome.named, now)
        note = leaving.note

        def still() -> bool:
            """Removed before it went: then it does not go."""
            if self.instance is leaving and leaving.note is note:
                return True
            if undo is not None:
                undo()
                host.evaluate()
            return False

        host.send(outcome.message, leaving.config.recipients, still=still)

    def _on(self, entity_id: str) -> bool:
        state = self.host.hass.states.get(entity_id)
        return state is not None and state.state == "on"

    def _machines(self) -> list[er.RegistryEntry]:
        """J7: the laundry's sensors of the machines' states."""
        return sorted(
            (
                entry
                for entry in er.async_get(self.host.hass).entities.values()
                if entry.platform == _LAUNDRY
                and entry.domain == "sensor"
                and entry.unique_id.endswith(":state")
            ),
            key=lambda entry: entry.unique_id,
        )

    def _contact(self, entity_id: str) -> Contact:
        state = self.host.hass.states.get(entity_id)
        return contact_of(state.state if state else None)

    def _window(self, room: WindowSource) -> tuple[str, bool] | None:
        """J6: what the room's source says of its window: how it is open (``contact``,
        ``silent``, ``guess``, ``detection``) with True, ``closed`` with False, or None while
        nothing is known."""
        if any(self._contact(entity) is Contact.OPEN for entity in room.contacts):
            return CONTACT, True
        reminder = self.host.window_reminder
        if reminder is not None and room.id in reminder.openings:
            return "silent", True  # a contact fell silent while it was open (W2)
        found = decided(room, self._contact, self.host.window_guess)
        if found is None:
            return None
        source, is_open = found
        return (source, True) if is_open else ("closed", False)

    def _held(self, room_id: str) -> bool:
        """W5 as it holds a reminder back; without a ``window_reminder:`` block its default
        ``colder_than``."""
        host = self.host
        reminder = host.window_reminder
        return held_back(
            host.config.window_reminder or WindowReminderConfig(),
            Conditions(
                outdoor=host.outdoor,
                summer_off=host.home_mode is HomeMode.OFF,
                rooms_off=host.rooms_off(),
            ),
            switch_on=reminder is None or reminder.switch_on,
            room_id=room_id,
            heating=room_id in host.rooms,
        )

    def _still_to_tell(self, room_id: str) -> bool:
        """J9 and W12: whether the phone was not told of this opening, or will not be again: one
        not reminded yet (the reminder sent lately was an earlier one's) and one whose reminders
        were stopped are named."""
        reminder = self.host.window_reminder
        opening = None if reminder is None else reminder.openings.get(room_id)
        return opening is not None and (opening.stopped or opening.sent == 0)

    def _read(self, leaving: Leaving, now: datetime) -> list[Item]:
        """J6 to J9: what is open or on now. A part that cannot be read costs only itself."""
        items: list[Item] = []
        parts: tuple[tuple[str, Callable[[], list[Item]]], ...] = (
            ("windows", lambda: self._read_windows(leaving, now)),
            ("machines", lambda: self._read_machines(leaving)),
            ("others", lambda: self._read_also(leaving)),
        )
        for part, read in parts:

            def none() -> list[Item]:
                self._part_failed = True
                return []

            items += self.host.hook(self, part, read, none)
        return items

    def _read_machines(self, leaving: Leaving) -> list[Item]:
        items: list[Item] = []
        if leaving.config.machines:
            for entry in self._machines():
                state = self.host.hass.states.get(entry.entity_id)
                if state is not None and state.state == "running":
                    items.append(Item(MACHINE, entry.entity_id, state.name))
        return items

    def _read_also(self, leaving: Leaving) -> list[Item]:
        return [
            Item(ALSO, also.entity, also.name)
            for also in leaving.config.also
            if self._on(also.entity)
        ]

    def _read_windows(self, leaving: Leaving, now: datetime) -> list[Item]:
        host, config = self.host, leaving.config
        left_out = {room.id for room in host.config.rooms if not room.window_reminder}
        items: list[Item] = []
        guess = host.window_guess
        for room in window_sources(host.config):
            found = self._window(room)
            if room.id in left_out or found is None or not found[1]:
                continue
            source = found[0]
            if (config.only_when_cold or source in (GUESS, DETECTION)) and self._held(room.id):
                continue
            # Of rooms that share their air only the one whose notice was sent (W16a).
            if (
                source == GUESS
                and guess is not None
                and guess.shares(room.id)
                and not guess.notified(room.id)
            ):
                continue
            if (
                not config.recipients
                and leaving.recently_reminded(room.id, now)
                and not self._still_to_tell(room.id)
            ):
                continue  # J9: this phone was just told
            items.append(Item(WINDOW if source == CONTACT else MAYBE, room.id, room.name))
        return items

    def _holds(self, leaving: Leaving, item: Item) -> bool:
        """J14: whether what the note named still holds; what is not known still does, so that
        a note is removed only when it is known to be over."""
        host = self.host
        if item.kind in (WINDOW, MAYBE):
            for room in window_sources(host.config):
                if room.id == item.key:
                    found = self._window(room)
                    return found is None or found[1]
            return False
        state = host.hass.states.get(item.key)
        unknown = state is None or state.state in UNAVAILABLE_STATES
        if item.kind == MACHINE:
            if er.async_get(host.hass).async_get(item.key) is None:
                return False
            return unknown or (state is not None and state.state == "running")
        if item.key not in {also.entity for also in leaving.config.also}:
            return False
        return unknown or self._on(item.key)


class ReminderFeature(OptionalFeature[WindowReminder, WindowReminderConfig]):
    """The window-open reminder (concept section 5.10, W9), kept across a reload."""

    name = "the window-open reminder"
    # The note puts off a reminder due in the same evaluation, so that one message goes and not two
    # (work package 90, J9).
    after = ("an optional message",)
    key = "window_reminder"
    entities = (DeclaredSwitch(key=key),)
    # Whether each contact says open now, but no opening, a contact's or a detected one, with its
    # moments and texts: windows are opened by people. Nor whether the message at leaving was sent.
    shows = frozenset({"switch", "contacts"})
    words = "failing_window_reminder"
    host: HeatingRuntime

    def block(self, config: HeatingConfig) -> WindowReminderConfig | None:
        return config.window_reminder

    def is_on(self, key: str, now: datetime) -> bool:
        """The reminder notifies; the first time the switch appears it is on."""
        return self.instance is not None and self.instance.switch_on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``rooms``: the ids of the rooms of heating.yaml it covers (W1), which the notification
        package's "Window left open" leaves out (W10)."""
        return {"rooms": self.instance.covered() if self.instance is not None else []}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """Off holds every reminder and the message at leaving back (W5). On, one that was held
        back meanwhile goes out at once."""
        if self.instance is not None:
            self.instance.switch_on = on

    def create(
        self, block: WindowReminderConfig, config: HeatingConfig, now: datetime
    ) -> WindowReminder:
        rooms = reminder_sources(block, config.rooms)
        reminder = WindowReminder(block, rooms, dt_util.get_default_time_zone())
        reminder.language = partial(current, self.host.hass)
        return reminder

    def restore_into(
        self, instance: WindowReminder, stored: Mapping[str, Any], now: datetime
    ) -> None:
        instance.restore(stored, now)
        # W8: a reminder's copy is on the phone from before the restart, also when the window
        # was closed meanwhile and nothing is shown again.
        for room_id, opening in instance.openings.items():
            if opening.sent:
                self.host.sent_before(window_key(room_id))

    def reconfigure(
        self,
        instance: WindowReminder,
        block: WindowReminderConfig,
        config: HeatingConfig,
        now: datetime,
    ) -> None:
        instance.configure(block, reminder_sources(block, config.rooms))

    def drop(self, instance: WindowReminder | None, now: datetime) -> None:
        """Every opening is forgotten and every notification it showed removed."""
        if instance is not None:
            for message in instance.close():
                self.host.send_reminder(message)

    def hears(self) -> Iterable[str]:
        """The window contacts and ``window_detection`` entities of its rooms."""
        rooms = self.instance.rooms.values() if self.instance is not None else ()
        return [entity for room in rooms for entity in (*room.contacts, *room.detection)]

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        """Nothing is told before Home Assistant has finished starting; the first reading then
        is the start's (W9)."""
        if self.instance is not None and self.host.started:
            self.instance.observe(entity_id, contact_of(state.state if state else None), now)

    def read(self, entity_id: str, state: State | None, now: datetime, at_start: bool) -> None:
        """At the start (W9), or after a reload, when a source it did not read before begins an
        opening at its state's last change."""
        if self.instance is None or not self.host.started:
            return
        self.instance.observe(
            entity_id,
            contact_of(state.state if state else None),
            now if at_start or state is None else min(state.last_changed, now),
            at_start=at_start,
        )

    def started(self, now: datetime) -> None:
        if self.instance is not None:
            self.instance.started(now)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        reminder = self.instance if self.host.started else None
        return [] if reminder is None else [reminder.next_deadline(now)]

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)

    def after_rooms(self, now: datetime, away: bool) -> None:
        """Send the reminders that are due and that nothing holds back (W3 to W6). Nothing is
        sent before Home Assistant has finished starting (W9); the reminder reads and never
        sends a command (W11)."""
        reminder, host = self.instance, self.host
        if reminder is None or not host.started:
            return
        conditions = Conditions(
            outdoor=host.outdoor,
            summer_off=host.home_mode is HomeMode.OFF,
            rooms_off=host.rooms_off(),
            away=away,
            note=host.config.leaving_note is not None,
            readings={
                room_id: host.sensor_value(room, now) for room_id, room in host.rooms.items()
            },
        )
        for message in reminder.step(now, conditions):
            host.send_reminder(message)


class GuessFeature(Feature[WindowGuess]):
    """The guess from the room sensor (concept section 5.10, W13 and W20): nothing of it is in
    the state file (W20)."""

    name = "the window guess"
    shows = None
    words = "failing_window_guess"
    host: HeatingRuntime

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        """Kept across a reload for the rooms still guessed for with the same sensors. Without a
        room to guess for, as without ``guess: true`` or the block, it does not exist, and every
        guessed opening's notification is removed."""
        wanted = config.window_reminder
        rooms = guessed(wanted, config.rooms, config.watched_rooms) if wanted is not None else ()
        guess = self.instance
        if wanted is None or not rooms:
            if guess is not None:
                for message in guess.close():
                    self.host.send_reminder(message)
            self.instance = None
            return
        stale = config.timing.sensor_stale
        names = {room.id: room.name for room in config.rooms}
        names.update({room.id: room.name for room in config.watched_rooms})
        if guess is None:
            self.instance = WindowGuess(wanted, rooms, stale, names)
            return
        guess.configure(wanted, rooms, stale, names)
        for message in guess.drain():
            self.host.send_reminder(message)

    def sensors(self) -> Iterable[str]:
        """The guessed rooms' sensors, judged as a room sensor is (W17)."""
        return () if self.instance is None else sorted(self.instance.entities())

    def hears(self) -> Iterable[str]:
        return self.sensors()

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        """Each state with the time Home Assistant stamped it (W14). Nothing is told before Home
        Assistant has finished starting; the readings then begin at the start (W20)."""
        if self.instance is not None and self.host.started:
            stamp = state.last_changed if state is not None else now
            self.instance.observe(entity_id, state.state if state is not None else None, stamp)

    def read(self, entity_id: str, state: State | None, now: datetime, at_start: bool) -> None:
        """A room guessed for anew begins its readings now (W14a); for a room kept, its readings
        go on."""
        if self.instance is not None and self.host.started:
            value = state.state if state is not None else None
            self.instance.observe(entity_id, value, now, heard=False)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        guess = self.instance if self.host.started else None
        return [] if guess is None else [guess.next_deadline(now)]

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)

    def after_rooms(self, now: datetime, away: bool) -> None:
        """Evaluate the guess (W14a to W17) and send or remove its notifications (W16), with the
        checks of W5 as a reminder's; nothing before Home Assistant has finished starting. It
        never sends a command and starts no window pause (W19)."""
        guess, host = self.instance, self.host
        reminder = host.window_reminder
        if guess is None or reminder is None or not host.started:
            return
        conditions = Conditions(
            outdoor=host.outdoor,
            summer_off=host.home_mode is HomeMode.OFF,
            rooms_off=host.rooms_off(),
        )
        heard = {
            sensor: moment
            for sensor in guess.entities()
            if (moment := host.sensor_last_report(sensor)) is not None
        }
        for message in guess.step(now, conditions, switch_on=reminder.switch_on, heard=heard):
            host.send_reminder(message)


class GuestFeature(OptionalFeature[GuestMode, GuestConfig]):
    """Guest mode (concept section 5.19, G1 to G11), kept across a reload. It stands before the
    presence in the controller's list: the residents are counted from what the home's absence was
    before guest mode counted as presence in it."""

    name = "guest mode"
    key = GUEST_KEY
    # Who is in the home, and since when.
    shows = None
    words = "failing_guests"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        #: The recipients of a message that stands from before a start at which the block is gone.
        self._orphan: tuple[str, ...] | None = None

    def block(self, config: HeatingConfig) -> GuestConfig | None:
        return config.guest_mode

    def create(self, block: GuestConfig, config: HeatingConfig, now: datetime) -> GuestMode:
        return GuestMode(block, config.away_delay, dt_util.get_default_time_zone())

    def restore_into(self, instance: GuestMode, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored, now)

    def reconfigure(
        self, instance: GuestMode, block: GuestConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.configure(block, config.away_delay)

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        stored = self.kept
        if self.block(config) is None and self.instance is None and stored is not None:
            gone = GuestMode(GuestConfig(""), config.away_delay, dt_util.get_default_time_zone())
            gone.restore(stored, now)
            self._orphan = gone.withdraw()
            self._hand_over(gone)
        super().configure(config, now)
        if self.host.started:
            self.started(now)

    def drop(self, instance: GuestMode | None, now: datetime) -> None:
        if instance is None:
            return
        self._hand_over(instance)
        if (sent_to := instance.withdraw()) is not None:
            self.host.clear(GUEST_KEY, sent_to)

    def _hand_over(self, guest: GuestMode) -> None:
        """The block is gone: the home takes over since when the residents have been gone, or a
        home that guest mode held occupied would count somebody as just gone, and a warm-up of a
        holiday that waited would end as if a resident had come (G6)."""
        if (gone := guest.residents.nobody_home_since) is not None:
            self.host.away.nobody_home_since = gone

    def started(self, now: datetime) -> None:
        orphan, self._orphan = self._orphan, None
        if orphan is not None:
            self.host.clear(GUEST_KEY, orphan)

    def hears(self) -> Iterable[str]:
        return () if self.instance is None else (self.instance.config.entity,)

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        if self.instance is not None:
            self.instance.hear(state.state if state else None, now)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        guest = self.instance if self.host.started else None
        return [] if guest is None else [guest.next_deadline(now)]

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)

    def read_home(self, now: datetime) -> None:
        guest, host = self.instance, self.host
        if guest is None:
            return
        try:
            guest.count(host.presence_home(now), host.away.nobody_home_since, now)
        except Exception:  # fails warm: a room that follows the residents alone (G12) as well
            guest.residents.update(True, now)
            raise
        # G5: only a helper that says "on" now, not a kept reading, and not during the start.
        state = host.hass.states.get(guest.config.entity)
        if (
            host.started
            and state is not None
            and state.state == "on"
            and host.home_mode is HomeMode.AWAY
        ):
            host.summer.on_hand(HomeMode.AUTO)
            host.change_home_mode(HomeMode.AUTO)

    def after_rooms(self, now: datetime, away: bool) -> None:
        guest, host = self.instance, self.host
        if guest is None or not host.started:
            return
        outcome = guest.step(
            now,
            said_home=any(
                host.presence.effective(entity, now) is Presence.HOME
                for entity in host.config.presence
            ),
        )
        if outcome.clear is not None:
            host.clear(GUEST_KEY, outcome.clear)
        if outcome.message is None:
            return
        standing = guest.standing

        def still() -> bool:
            """Removed before it went: then it does not go."""
            return self.instance is guest and guest.standing == standing

        host.send(outcome.message, guest.config.recipients, still=still)


class NewDeviceFeature(OptionalFeature[NewDevices, GuestConfig]):
    """The question about a new phone (concept section 5.19, G13 to G17), only with
    ``guest_mode.ask_new_devices``: without it nothing listens to the registry and nothing is
    stored."""

    name = "the question about a new phone"
    key = "guest_devices"
    # Which phones were here, and the secret of their hashes.
    shows = None
    words = "failing_new_phone"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self._unsub: CALLBACK_TYPE | None = None
        #: The recipients of a question that stands from before a start at which it is off.
        self._orphan: tuple[str, ...] | None = None

    def block(self, config: HeatingConfig) -> GuestConfig | None:
        guest = config.guest_mode
        return guest if guest is not None and guest.ask_new_devices else None

    def create(self, block: GuestConfig, config: HeatingConfig, now: datetime) -> NewDevices:
        return NewDevices(dt_util.get_default_time_zone(), block.recipients)

    def restore_into(self, instance: NewDevices, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored, now)

    def reconfigure(
        self, instance: NewDevices, block: GuestConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.recipients = block.recipients

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        stored = self.kept
        if self.block(config) is None and self.instance is None and stored is not None:
            gone = NewDevices(dt_util.get_default_time_zone())
            gone.restore(stored, now)
            self._orphan = gone.withdraw()
        super().configure(config, now)
        if self.host.started:
            self.started(now)

    def settled(self, config: HeatingConfig, now: datetime) -> None:
        if self._unsub is None:
            self._unsub = self.host.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._on_registry
            )

    def drop(self, instance: NewDevices | None, now: datetime) -> None:
        self.stopping(now)
        if instance is not None and (sent_to := instance.withdraw()) is not None:
            self.host.clear(QUESTION_KEY, sent_to)

    def stopping(self, now: datetime) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    def started(self, now: datetime) -> None:
        orphan, self._orphan = self._orphan, None
        if orphan is not None:
            self.host.clear(QUESTION_KEY, orphan)

    @callback
    def _on_registry(self, event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        # G14: only an entry that is created; a rename, a new entity_id or a tracker that is
        # enabled is an update.
        if event.data["action"] != "create":
            return
        entity_id = event.data["entity_id"]
        self.host.hook(self, "a new entity", partial(self._hear, entity_id), _unheard)

    def _hear(self, entity_id: str) -> None:
        devices, host = self.instance, self.host
        # What comes while Home Assistant starts does not count (G14).
        if devices is None or not host.started:
            return
        now = dt_util.utcnow()
        if (client := new_client(host.hass, entity_id, now)) is not None:
            devices.seen(client.address, now, phone=client.phone)
            host.evaluate()

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        devices = self.instance if self.host.started else None
        return [] if devices is None else [devices.next_deadline(now)]

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)

    def after_rooms(self, now: datetime, away: bool) -> None:
        devices, host = self.instance, self.host
        if devices is None or not host.started:
            return
        outcome = devices.step(
            now, host.guest_on, partial(names_by_hash, host.hass, devices.digest)
        )
        if outcome.clear is not None:
            host.clear(QUESTION_KEY, outcome.clear)
        if outcome.message is None:
            return
        until = devices.until

        def still() -> bool:
            """Removed before it went: then it does not go."""
            return self.instance is devices and devices.until == until

        host.send(outcome.message, devices.sent_to, still=still)


def offers_on_our_way(config: HeatingConfig) -> bool:
    """Z2: whether the home has ``switch.cave_on_our_way``."""
    return bool(config.presence) and any(room.follows_away for room in config.rooms)


def _unheard() -> None:
    """What a registry event that failed gives: nothing."""


_WARMUP: Final = "holiday_warmup"  # the switch beside that of the holiday itself
#: What nobody gets to see of the holiday: whether one is set, its dates, those read from the
#: calendar, which of these have begun, and when a warm-up for a return began; and which calendar
#: is read, with the words it looks for in a title.
_HOLIDAY_HIDDEN: Final = frozenset(
    {
        *("armed", "start", "end", "spans", "done", "told", "entered", "begun"),
        *("calendar", "title"),
    }
)


class HolidayFeature(OptionalFeature[Holiday, HolidayConfig]):
    """Holiday mode (concept section 5.11, H8), kept across a reload. It also reads the holiday
    calendar (H1), whose answer the controller evaluates at once."""

    name = "the holiday mode"
    # An arrival may end the holiday.
    after = ("the warm-up on request",)
    key = HOLIDAY
    entities = (
        DeclaredSwitch(key=HOLIDAY, gone_with_feature=True),
        DeclaredSwitch(key=_WARMUP, gone_with_feature=True),
        DeclaredEntity(platform=Platform.DATETIME, key="holiday_start"),
        DeclaredEntity(platform=Platform.DATETIME, key="holiday_end"),
        DeclaredEntity(platform=Platform.NUMBER, key="holiday_temperature"),
        DeclaredEntity(platform=Platform.NUMBER, key="holiday_warmup_lead"),
        DeclaredEntity(platform=Platform.BUTTON, key="end_holiday"),
        DeclaredEntity(platform=Platform.SENSOR, key=HOLIDAY),
    )
    shows = frozenset({"temperature", "warmup", "warmup_lead", "unread_since"})
    words = "failing_holiday"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.calendar_due: datetime | None = None  # when the calendar is read next
        self.asking = False
        self.retry: datetime | None = None  # after a failure, not before

    def block(self, config: HeatingConfig) -> HolidayConfig | None:
        return config.holiday

    def is_on(self, key: str, now: datetime) -> bool:
        """``switch.cave_holiday``: the holiday set by the dates on the dashboard acts (H1). Off
        the first time it appears; it turns itself off once its holiday is over.
        ``switch.cave_holiday_warmup``: every holiday, from the dashboard or the calendar, ends
        with the warm-up for the return (H3). On the first time it appears, and kept for every
        holiday after it."""
        holiday = self.instance
        if holiday is None:
            return False
        return holiday.warmup if key == _WARMUP else holiday.armed

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """Off ends the dashboard's holiday, also one in effect; without the warm-up the holiday
        temperature holds until the end."""

        def change(holiday: Holiday) -> None:
            if key == _WARMUP:
                holiday.warmup = on
            else:
                holiday.arm(on, now)

        self.changed(change)

    def changed(self, change: Callable[[Holiday], None]) -> None:
        """A change on the dashboard, by a switch, a date, a number or the button; one that the
        holiday refuses raises with its message (H9)."""
        if self.instance is None:
            raise refused("holiday_not_configured")
        try:
            change(self.instance)
        except Refused as err:
            raise refused(err.key, **err.placeholders) from None

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        """Its dates and names are left out at any depth, whatever ``shows`` names."""
        return super().download(name, without_anywhere(entry, _HOLIDAY_HIDDEN), config)

    def create(self, block: HolidayConfig, config: HeatingConfig, now: datetime) -> Holiday:
        holiday = Holiday(block, dt_util.get_default_time_zone())
        holiday.needs = self.host.warmup_needed
        return holiday

    def restore_into(self, instance: Holiday, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored)

    def reconfigure(
        self, instance: Holiday, block: HolidayConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.configure(block)

    def drop(self, instance: Holiday | None, now: datetime) -> None:
        self.calendar_due = None

    def settled(self, config: HeatingConfig, now: datetime) -> None:
        """The calendar is read at once after every change of the block; without a calendar
        nothing is read, and no read may be due: it would arm the timer."""
        holiday = config.holiday
        self.calendar_due = now if holiday is not None and holiday.calendar is not None else None
        # A waiting holiday is not shown as in effect before the first evaluation (G6 of 5.19).
        self.read_home(now)

    def hears(self) -> Iterable[str]:
        block = self.host.config.holiday
        return () if block is None or block.calendar is None else (block.calendar,)

    def heard(self, entity_id: str, state: State | None, now: datetime) -> None:
        """The calendar changed (an event began or ended, or the next one changed): it is read
        again at once."""
        self.calendar_due = now

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        """The holiday's next phase change and the calendar's next read."""
        holiday, host = self.instance, self.host
        if holiday is None:
            return []
        moments: list[datetime] = []
        if (moment := holiday.next_deadline(now)) is not None:
            moments.append(moment)
        block = host.config.holiday
        if (
            host.started
            and block is not None
            and block.calendar is not None
            and self.calendar_due is not None
            and not self.asking
        ):
            moments.append(max(self.calendar_due, now + timedelta(seconds=1)))
        retry = self.retry
        return moments if retry is None else [max(m, retry) for m in moments]

    def read_home(self, now: datetime) -> None:
        """G6 of concept section 5.19: a holiday waits while guest mode is on."""
        if self.instance is not None:
            self.instance.waiting = self.host.guest_on

    def before_rooms(self, now: datetime, away: bool) -> None:
        """What the holiday does at an evaluation (H3, H5, H7), and the calendar read when it is
        due (H1). Nothing is told or ended before Home Assistant has finished starting, and a
        holiday that begins is not told from 22:00 to 08:00.

        Someone is home while ``binary_sensor.cave_home_occupied`` is on; with ``guest_mode``
        only the residents count (G6 of section 5.19). In a home without ``presence`` nobody is
        ever known to come home, and the warm-up holds until its end.
        """
        holiday, host = self.instance, self.host
        if holiday is None or not host.started:
            return
        home = None
        if host.config.presence:
            guest = host.guest
            home = host.away.occupied(now) if guest is None else guest.residents_home(now)
        for note in holiday.step(now, home):
            host.notify(note, actions=HOLIDAY_BUTTONS)
        self.ask_calendar(now)

    def clock_stepped(self, step: ClockStep) -> None:
        """The holiday's own moments were chosen on the calendar and stay (H10)."""
        step.dues(self, "calendar_due")  # not read while Home Assistant starts
        step.ends(self, "retry")
        if self.instance is not None:
            self.instance.unread.clock_stepped(step)

    def step_failed(self, now: datetime) -> None:
        """Its moments may now lie in the past; the timer must not fire again at once."""
        self.retry = now + HOLIDAY_RETRY

    def step_ok(self, now: datetime) -> None:
        self.retry = None

    def ask_calendar(self, now: datetime) -> None:
        """Read the holiday calendar when it is due: at the start, after a reload, when the
        calendar changes and every ``CALENDAR_CHECK`` (H1)."""
        block, host = self.host.config.holiday, self.host
        calendar = block.calendar if block is not None else None
        due = self.calendar_due
        if calendar is None or self.asking or due is None or now < due:
            return
        self.asking = True
        self.calendar_due = now + CALENDAR_CHECK
        host.entry.async_create_task(
            host.hass,
            self._read_calendar(calendar, now),
            f"{DOMAIN} holiday calendar",
            eager_start=False,
        )

    async def _read_calendar(self, calendar: str, now: datetime) -> None:
        """Ask the calendar for its events from ``wait_after_end`` ago to ``CALENDAR_AHEAD``
        ahead through ``calendar.get_events``. An answer that fails or takes more than
        ``CALENDAR_TIMEOUT`` changes nothing: what was last read stands (H1, H10), and after a
        day of them the owner is told (``unread.py``)."""
        host, response = self.host, None
        try:
            block = host.config.holiday
            wait = block.wait_after_end if block is not None else timedelta(0)
            async with asyncio.timeout(CALENDAR_TIMEOUT):
                response = await host.hass.services.async_call(
                    "calendar",
                    "get_events",
                    {
                        ATTR_ENTITY_ID: calendar,
                        "start_date_time": now - wait,
                        "end_date_time": now + CALENDAR_AHEAD,
                    },
                    blocking=True,
                    return_response=True,
                )
        except Exception as err:  # what was last read stands
            _LOGGER.info("The holiday calendar %s could not be read: %r", calendar, err)
        self.asking = False
        answer = response.get(calendar) if isinstance(response, Mapping) else None
        events = answer.get("events") if isinstance(answer, Mapping) else None
        current = self.instance
        if current is not None and host.running and current.config.calendar == calendar:
            now = dt_util.utcnow()
            if isinstance(events, list):
                current.read(calendar_spans(events, current.config.title, current.zone), now)
            elif host.hass.states.get(calendar) is not None:  # a missing one has its own notice
                current.unread.failed(now)
        host.evaluate()  # also for the timer of the next read


class OnOurWayFeature(Feature[OnOurWay]):
    """On our way (concept section 5.21), kept across a reload. It exists while somebody can be
    seen arriving and a room follows away. It stands after the presence in the controller's list,
    so that an arrival has ended the home's away and the holiday before the rooms are decided."""

    name = "the warm-up on request"
    # The presence says who is home.
    after = ("the presence",)
    key = ON_OUR_WAY
    entities = (DeclaredSwitch(key=ON_OUR_WAY, wanted=offers_on_our_way, gone_with_feature=True),)
    # Nothing by its value: whether somebody is on the way says that nobody is home. ``TO_REDACT``
    # leaves the entry out as a whole, also while nothing runs.
    shows = frozenset()
    words = "failing_on_our_way"
    host: HeatingRuntime

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        stored, self.kept = self.kept, None
        if not offers_on_our_way(config):
            self.instance = None
        elif self.instance is None:
            self.instance = (
                OnOurWay()
                if stored is None
                else self.host.restored_part(
                    self.name, OnOurWay, lambda created: created.restore(stored, now)
                )
            )

    def is_on(self, key: str, now: datetime) -> bool:
        """The rooms are warmed for the arrival now."""
        return self.instance is not None and self.instance.running(now)

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``until``: when it ends if nobody comes; none while it is off."""
        run = self.instance.run if self.instance is not None and self.is_on(key, now) else None
        return {"until": run.until.isoformat() if run is not None else None}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """On warms the rooms for whoever is coming home, off takes it back (Z1, Z7). Refused
        where it would do nothing (Z2)."""
        way, host = self.instance, self.host
        if way is None:
            return
        if not on:
            way.cancel()
        elif not way.running(now):
            if host.home_mode is HomeMode.OFF:
                raise refused("on_our_way_heating_off")
            if host.guest_on:
                raise refused("refused_guest_mode")
            holidays = self.holidays(now)
            if not holidays and host.home_mode is not HomeMode.AWAY and host.presence_home(now):
                raise refused("on_our_way_not_set_back")
            way.press(now, self.last(), holidays)

    def store(self) -> Any:
        return self.kept if self.instance is None else self.instance.to_dict()

    def holidays(self, now: datetime) -> list[Span]:
        """The holidays in effect."""
        holiday = self.host.holiday
        return [] if holiday is None else [found.span for found in holiday.in_effect(now)]

    def last(self) -> dict[str, Presence]:
        """Z5: what each entity of ``presence`` said last, before an outage perhaps."""
        last = self.host.presence.last
        return {entity: last[entity] for entity in self.host.config.presence if entity in last}

    def read_home(self, now: datetime) -> None:
        """The run up to now. Nothing ends before Home Assistant has finished starting, when the
        trackers may still be loading; the rooms go by the time alone meanwhile."""
        way, host = self.instance, self.host
        if way is None or way.run is None or not host.started:
            return
        if host.guest_on or host.home_mode is HomeMode.OFF:  # Z7
            way.cancel()
            return
        heard = {entity: host.presence.heard(entity) for entity in host.config.presence}
        if stepped(host.hass):  # before the clock's next check, which clears it as well
            way.run.gone.clear()
        finished = way.step(now, heard, host.config.away_delay, self.holidays(now))
        if finished is not None and finished.end is End.ARRIVED:
            host.arrived(now, finished.holidays)

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        way = self.instance
        return [] if way is None else way.next_moments(self.host.config.away_delay)


class InsightsFeature(OptionalFeature[Insights, InsightsConfig]):
    """The heating insights (concept section 5.8, I7), kept across a reload.

    What the state file holds of them is taken at the checkpoints of I7 only, so that the
    counting does not write the file at every evaluation; it is kept as stored until a valid file
    says whether insights are wanted.
    """

    name = "the insights"
    # The pre-heat's step follows the rooms' decisions at once.
    after = ("the pre-heat",)
    key = "insights"
    # When somebody was home can be read from the figures (section 5.8, Y7).
    shows = None
    words = "failing_insights"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.saved: Mapping[str, Any] | None = self.kept
        self.checkpoint: datetime | None = None
        self.retry: datetime | None = None  # after a failure, not before

    def block(self, config: HeatingConfig) -> InsightsConfig | None:
        return config.insights

    def _clock(self, config: HeatingConfig) -> DayClock:
        return DayClock(config.timing.insights_day, dt_util.get_default_time_zone())

    @staticmethod
    def _keys(config: HeatingConfig) -> set[str]:
        keys = {key_of(HOME, OFF)}
        for room in config.rooms:
            keys.add(key_of(room.id, HEAT_CALL))
            if room.windows or room.window_detection:
                keys.add(key_of(room.id, WINDOW_OPEN))
        # For the book of days: the rooms of ``sensor.cave_open_windows`` and of the mould guard,
        # the watched rooms and ``other_rooms`` among them.
        for source in window_sources(config):
            keys.add(key_of(source.id, OPENINGS))
            if source.contacts:
                keys.add(key_of(source.id, CONTACT_OPEN))
        if config.mould is not None:
            guarded = [room.id for room in config.rooms if room.mould_guarded]
            guarded += [room.id for room in config.watched_rooms if room.mould_guarded]
            keys.update(key_of(room_id, MOULD_HIGH) for room_id in guarded)
        return keys

    def keeps(self, instance: Insights, block: InsightsConfig, config: HeatingConfig) -> bool:
        """A changed length of the day or time zone begins every figure anew."""
        clock = self._clock(config)
        return instance.clock.length == clock.length and instance.clock.zone == clock.zone

    def create(self, block: InsightsConfig, config: HeatingConfig, now: datetime) -> Insights:
        insights = Insights(self._clock(config), now)
        insights.configure(self._keys(config))
        return insights

    def restore_into(self, instance: Insights, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored)

    def reconfigure(
        self, instance: Insights, block: InsightsConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.configure(self._keys(config))

    def drop(self, instance: Insights | None, now: datetime) -> None:
        """Nothing is counted and what was stored is forgotten."""
        self.saved = None
        self.checkpoint = None

    def settled(self, config: HeatingConfig, now: datetime) -> None:
        """Also after a restore: a source taken out of the file is forgotten."""
        if self.instance is not None:
            self.instance.openings.keep(
                {
                    room.id: [
                        source
                        for source, has in (
                            (CONTACT, room.contacts),
                            (GUESS, room.guess),
                            (DETECTION, room.detection),
                        )
                        if has
                    ]
                    for room in window_sources(config)
                }
            )
        self.take(now)

    def take(self, now: datetime) -> None:
        """Take the insights' figures for the state file (I7). When that fails, the state file
        keeps what it had and the next try is at the next checkpoint."""
        insights = self.instance
        if insights is not None:
            self.saved = self.host.hook(
                self, "its part of the state file", insights.to_dict, lambda: self.saved
            )
            self.checkpoint = now

    def store(self) -> Any:
        return self.saved

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        host = self.host
        if self.instance is None or host.config.insights is None or not host.started:
            return []
        moments: list[datetime | None] = [self.instance.next_boundary()]
        if self.checkpoint is not None:
            moments.append(self.checkpoint + INSIGHTS_CHECKPOINT)
        moments.append(self.instance.summary_due(now, host.config.insights.summary_time))
        retry = self.retry
        return moments if retry is None else [None if m is None else max(m, retry) for m in moments]

    def after_rooms(self, now: datetime, away: bool) -> None:
        """Count what each room did up to now and take what it does now (I1 to I3); store the
        figures at the checkpoints of I7; send the weekly summary when it is due (I6).

        Nothing is counted before Home Assistant has finished starting: that time is not known.
        The insights read and never send (I5).
        """
        insights, host = self.instance, self.host
        config = host.config.insights
        if insights is None or config is None or not host.started:
            return
        values: dict[str, bool | None] = {key_of(HOME, OFF): host.home_mode is HomeMode.OFF}
        for room in host.rooms.values():
            decision = room.decision
            values[key_of(room.config.id, HEAT_CALL)] = heat_call(
                heating=None if decision is None or room.error else decision.heating,
                available=room.available,
                action=room.heating_action,
                temperature=room.temperature,
                target=decision.target if decision else None,
            )
            sources = room.config.windows + room.config.window_detection
            if sources:
                states = (host.hass.states.get(entity_id) for entity_id in sources)
                values[key_of(room.config.id, WINDOW_OPEN)] = windows_open(
                    state.state if state else None for state in states
                )
        completed = insights.observe(now, values)
        summarised = insights.summarised
        note = insights.summarise(
            now, config, [(room.config.id, room.config.name) for room in host.rooms.values()]
        )
        checkpoint = self.checkpoint
        if (
            completed
            or summarised != insights.summarised
            or checkpoint is None
            or now >= checkpoint + INSIGHTS_CHECKPOINT
        ):
            self.take(now)
        if note is not None:
            host.notify(note, later=True)

    def clock_stepped(self, step: ClockStep) -> None:
        """What was counted stands still until the clock has passed it (I8)."""
        step.ends(self, "retry")
        step.starts(self, "checkpoint")

    def step_failed(self, now: datetime) -> None:
        """Their moments may now lie in the past; the timer must not fire again at once."""
        self.retry = now + INSIGHTS_RETRY

    def step_ok(self, now: datetime) -> None:
        self.retry = None

    def stopping(self, now: datetime) -> None:
        """Count the running day up to now, so that the state file written last has it."""
        if self.instance is not None:
            self.instance.stop(now)
            self.take(now)


class SummerHintsFeature(OptionalFeature[SummerHints, SummerHintsConfig]):
    """The summer hints (concept section 5.15, E1 to E17), kept across a reload. They read other
    integrations' states and send messages; nothing here switches, heats or cools (E15)."""

    name = "the summer hints"
    key = "summer_hints"
    entities = (DeclaredSwitch(key=key),)
    # Neither its days and moments nor what follows from them (E14): a message sent, or a change
    # still to be told, says whether anybody was home.
    shows = frozenset({"switch", "damp"})
    words = "failing_summer_hints"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.retry: datetime | None = None
        self._unsub: CALLBACK_TYPE | None = None

    def block(self, config: HeatingConfig) -> SummerHintsConfig | None:
        return config.summer_hints

    def is_on(self, key: str, now: datetime) -> bool:
        """The hints and the messages about a damp room are sent; the first time the switch
        appears it is on."""
        return self.instance is not None and self.instance.switch_on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``last``: what each hint found last."""
        return {"last": self.instance.shown() if self.instance is not None else None}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """It governs messages only: the sensors of the marked rooms go on."""
        if self.instance is not None:
            self.instance.turn(on)

    @staticmethod
    def _marked(config: HeatingConfig) -> set[str]:
        return {room.id for room in config.all_rooms if room.damp_in_summer}

    def create(self, block: SummerHintsConfig, config: HeatingConfig, now: datetime) -> SummerHints:
        return SummerHints(block, dt_util.get_default_time_zone())

    def restore_into(self, instance: SummerHints, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored, now)

    def reconfigure(
        self,
        instance: SummerHints,
        block: SummerHintsConfig,
        config: HeatingConfig,
        now: datetime,
    ) -> None:
        instance.configure(block, self._marked(config))

    def settled(self, config: HeatingConfig, now: datetime) -> None:
        if self.instance is not None:
            self.instance.configure(self.instance.config, self._marked(config))
        if self._unsub is None:
            tracker = async_track_state_change_filtered(
                self.host.hass,
                TrackStates(False, {WARNINGS}, {"climate"}),
                self._on_other,
            )
            self._unsub = tracker.async_remove

    def drop(self, instance: SummerHints | None, now: datetime) -> None:
        """The block is gone: the hints' messages and the rooms' are removed."""
        self._stop_listening()
        if instance is not None:
            for key in instance.close():
                self.host.clear(key, instance.config.recipients)

    def stopping(self, now: datetime) -> None:
        self._stop_listening()

    def _stop_listening(self) -> None:
        unsub, self._unsub = self._unsub, None
        if unsub is not None:
            unsub()

    @callback
    def _on_other(self, event: Event[EventStateChangedData]) -> None:
        """A cooled room's unit or the weather warnings changed (E6)."""
        entity_id = event.data["entity_id"]
        if not (entity_id.startswith(COOLING_PREFIX) or entity_id == WARNINGS):
            return
        hints = self.instance
        if hints is None or not self.host.started or not self.host.running:
            return
        self.host.evaluate()

    def sensors(self) -> Iterable[str]:
        if self.instance is None:
            return ()
        config = self.host.config
        rooms = config.all_rooms
        found = {room.temperature_sensor for room in rooms}
        found |= {room.humidity_sensor for room in rooms if room.damp_in_summer}
        found |= {self.instance.config.weather, config.outdoor_humidity}
        return tuple(sorted(sensor for sensor in found if sensor is not None))

    def awaits_report(self) -> bool:
        return self.instance is not None and self.instance.missing

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        hints = self.instance if self.host.started else None
        if hints is None:
            return []
        moments = [hints.next_deadline(now)]
        # When a reading stops counting (E12): after 90 minutes, a marked room's after
        # ``sensor_stale``.
        stale = self.host.config.timing.sensor_stale
        for sensor in self.sensors():
            last = self.host.sensor_last_report(sensor)
            if last is not None:
                moments += [last + min(FRESH, stale), last + stale]
        # A warning that starts takes the evening hint back in the morning (E15).
        moments += _warning_moments(self.host.hass)
        if self.retry is not None:
            moments = [None if m is None else max(m, self.retry) for m in moments]
            moments.append(self.retry)
        return moments

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)
        step.ends(self, "retry")

    def step_failed(self, now: datetime) -> None:
        self.retry = now + AIRING_RETRY

    def step_ok(self, now: datetime) -> None:
        self.retry = None

    def after_rooms(self, now: datetime, away: bool) -> None:
        hints, host = self.instance, self.host
        if hints is None or not host.started:
            return
        outcome = hints.step(now, self._read(hints, now, away))
        if outcome.warm_outside and host.airing is not None:
            host.airing.warm_outside(now)
        for key in outcome.clear:
            host.clear(key, hints.config.recipients)
        for message in outcome.messages:
            host.send(message, hints.config.recipients)

    # --- The readings -----------------------------------------------------------------------

    def _fresh(self, sensor: str | None, now: datetime, within: timedelta) -> datetime | None:
        """The sensor's last report, if it was heard from ``within``."""
        if sensor is None:
            return None
        last = self.host.sensor_last_report(sensor)
        return last if last is not None and now - last < within else None

    def _outdoor(self, source: str | None, now: datetime) -> float | None:
        """An outdoor source in °C, heard from within 90 minutes (E12)."""
        within = min(FRESH, self.host.config.timing.outdoor_stale)
        if source is None or self._fresh(source, now, within) is None:
            return None
        return _outdoor_celsius(source, self.host.hass.states.get(source))

    def _reading(self, sensor: str | None, now: datetime, within: timedelta) -> float | None:
        if sensor is None or self._fresh(sensor, now, within) is None:
            return None
        return self.host.fresh_reading(sensor, now)

    def _windows(self) -> tuple[dict[str, str], set[str], set[str]]:
        """The rooms whose window a source says is open, those any source says something of,
        and those whose contact says closed."""
        host = self.host
        opened, watched = host.open_windows()

        def contact(entity_id: str) -> Contact:
            state = host.hass.states.get(entity_id)
            return contact_of(state.state if state else None)

        closed = {
            room.id
            for room in window_sources(host.config)
            if decided(room, contact, host.window_guess) == (CONTACT, False)
        }
        return (
            {room["id"]: room["source"] for room in opened},
            {room["id"] for room in watched},
            closed,
        )

    def units(self) -> tuple[HintUnit, ...]:
        """The cooled rooms' units that are available (E6, E17): whether each cools now, only
        rests or counts as switched off, and its room's name and temperature as the cooling
        decides by it."""
        found = []
        for state in self.host.hass.states.async_all("climate"):
            if not state.entity_id.startswith(COOLING_PREFIX) or state.state in UNAVAILABLE_STATES:
                continue
            temperature = state.attributes.get("current_temperature")
            found.append(
                HintUnit(
                    state.entity_id.removeprefix(COOLING_PREFIX),
                    self._cooled_name(state),
                    float(temperature) if isinstance(temperature, int | float) else None,
                    cooling=state.attributes.get("hvac_action") == "cooling",
                    on=_unit_on(state),
                )
            )
        return tuple(found)

    def _cooled_name(self, state: State) -> str:
        """The cooled room's name, which its device has; the entity's where there is none."""
        entry = er.async_get(self.host.hass).async_get(state.entity_id)
        if entry is not None and entry.device_id is not None:
            device = dr.async_get(self.host.hass).async_get(entry.device_id)
            if device is not None and (name := device.name_by_user or device.name):
                return name
        return state.name

    def _warning(self, now: datetime) -> bool:
        """A warning that holds or begins before 07:00 (E6)."""
        local = now.astimezone(dt_util.get_default_time_zone())
        day = local.date() if local.time() < NIGHT_END else local.date() + timedelta(days=1)
        seven = datetime.combine(day, NIGHT_END, tzinfo=local.tzinfo)
        return any(w.end > now and w.start < seven for w in _warnings(self.host.hass))

    def _warm_day(self, now: datetime) -> bool:
        """E2: yesterday has a valid mean of at least ``day_from``."""
        hints = self.instance
        mean = self.host.yesterdays_outdoor_mean(now)
        return hints is not None and mean is not None and mean >= hints.config.day_from

    def _cold(self, *read: float | None) -> bool:
        """E6: whether the window reminder would soon ask to close again, by its own rule (W5):
        on what it judges itself, and on the hints' two sources where they have a value."""
        host = self.host
        reminder = host.window_reminder
        if reminder is None:
            return False
        return any(
            not held_back(
                reminder.config,
                Conditions(outdoor=outdoor, summer_off=host.home_mode is HomeMode.OFF),
                switch_on=reminder.switch_on,
                room_id="",
                heating=False,
            )
            for outdoor in (host.outdoor, *(value for value in read if value is not None))
        )

    def _read(self, hints: SummerHints, now: datetime, away: bool) -> HintInputs:
        host = self.host
        config = host.config
        stale = config.timing.sensor_stale
        opened, watched, closed = self._windows()
        units = self.units()
        cooling = {unit.id for unit in units if unit.cooling}
        rooms = tuple(
            HintRoom(
                room.id,
                room.name,
                self._reading(room.temperature_sensor, now, min(FRESH, stale)),
                open=opened.get(room.id),
                closed=room.id in closed,
                cooling=room.id in cooling,
            )
            for room in config.all_rooms
            if room.temperature_sensor and not room.damp_in_summer
        )
        heated = {room.id for room in config.rooms}
        damp = tuple(
            DampRoom(
                room.id,
                room.name,
                self._reading(room.temperature_sensor, now, stale),
                self._reading(room.humidity_sensor, now, stale),
                open=opened.get(room.id),
                watched=room.id in watched,
                heated=room.id in heated,
            )
            for room in config.all_rooms
            if room.damp_in_summer
        )
        source = config.outdoor_temperature
        outdoor = self._outdoor(source, now)
        weather = self._outdoor(hints.config.weather, now)
        holiday = host.holiday
        airing = host.airing
        return HintInputs(
            sensor=outdoor,
            weather=weather,
            probe=source is not None and source.startswith("sensor."),
            humidity=self._reading(config.outdoor_humidity, now, FRESH),
            rooms=rooms,
            damp=damp,
            warm_day=self._warm_day(now),
            home=not away,
            holiday=holiday is not None and holiday.current(now) is not None,
            cooling=bool(cooling),
            units=units,
            warning=self._warning(now),
            warning_in_force=_warning_in_force(host.hass, now),
            cold=self._cold(outdoor, weather),
            airing_sent=airing.sent_at if airing is not None else None,
            pollen=pollen_line(host.hass, EVENING_LINE),
        )

    # --- E16 and the entities ---------------------------------------------------------------

    def airing_brings_damp(self, room_id: str, now: datetime) -> str | None:
        """E16: ``damp`` for a marked room, whatever its sensor says now, for its message stands
        for days; ``moist`` for another one while the block and the outdoor humidity are
        configured and the outdoor dew point is at or above the room's (A4's two values). None
        otherwise, and whenever a value is missing."""
        host, hints = self.host, self.instance
        if hints is None:
            return None
        config = host.config
        rooms = {room.id: room for room in config.all_rooms}
        room = rooms.get(room_id)
        if room is None:
            return None
        if room.damp_in_summer:
            return "damp"
        temperature = self._reading(room.temperature_sensor, now, config.timing.sensor_stale)
        humidity = self._reading(room.humidity_sensor, now, config.timing.sensor_stale)
        outside = self._reading(config.outdoor_humidity, now, config.timing.sensor_stale)
        outdoor = outdoor_dew_point(host.outdoor, outside)
        if outdoor is None or temperature is None or humidity is None or not 0 < humidity <= 100:
            return None
        return "moist" if outdoor >= dew_point(temperature, humidity) else None


class _Warning(NamedTuple):
    start: datetime
    end: datetime
    level: int  # 0 where the entry gives none


def _warnings(hass: HomeAssistant) -> list[_Warning]:
    """Each official warning of storm, thunderstorm or rain, firm or in advance (E6). What
    cannot be read holds nothing back, an entry at a time."""
    state = hass.states.get(WARNINGS)
    if state is None or state.state in UNAVAILABLE_STATES:
        return []
    warnings = state.attributes.get("warnings")
    if not isinstance(warnings, list):
        return []
    found = []
    for item in warnings[:_WARNINGS_MOST]:
        try:
            if item["kind"] not in _WARNING_KINDS:
                continue
            start, end = (_warning_time(item[key]) for key in ("start", "end"))
            level = item.get("level")
        except KeyError, TypeError, ValueError, OverflowError:
            continue
        if start is not None and end is not None:
            found.append(_Warning(start, end, level if type(level) is int else 0))
    return found


def _warning_in_force(hass: HomeAssistant, now: datetime, level: int = 0) -> bool:
    """Whether such a warning of at least ``level`` has begun and not ended (A10, M13)."""
    return any(w.start <= now < w.end and w.level >= level for w in _warnings(hass))


class _AwaitedWarnings:
    """The wait for warnings that cannot be read yet (A10, M13): at most ``WARNINGS_AWAITED``
    from when the sensor became ``unknown`` or ``unavailable``, a change between the two not
    counting anew, or from the start if that came later (``cave_dwd`` reads only once Home
    Assistant has started), and from the start while it is registered and has no state. A moment
    that lies ahead of the clock counts as now."""

    def __init__(self) -> None:
        self.started: datetime | None = None
        self.unreadable: datetime | None = None

    def holds(self, hass: HomeAssistant, now: datetime) -> bool:
        """Asked at every evaluation, so that a sensor read again ends its wait."""
        if self.started is not None:
            self.started = min(self.started, now)
        state = hass.states.get(WARNINGS)
        if state is not None and state.state in UNAVAILABLE_STATES:
            self.unreadable = min(self.unreadable or state.last_changed, now)
            since: datetime | None = max(self.unreadable, self.started or self.unreadable)
        else:
            self.unreadable = None
            registered = state is None and er.async_get(hass).async_get(WARNINGS) is not None
            since = self.started if registered else None
        return since is not None and now < since + WARNINGS_AWAITED

    def clock_stepped(self, step: ClockStep) -> None:
        step.starts(self, "started", "unreadable")

    def moments(self) -> list[datetime]:
        """When a wait ends."""
        return [s + WARNINGS_AWAITED for s in (self.started, self.unreadable) if s is not None]


def _warning_moments(hass: HomeAssistant) -> list[datetime]:
    """Every start and end, when what a warning holds back may change."""
    return [moment for w in _warnings(hass) for moment in (w.start, w.end)]


def _warning_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    parsed = dt_util.parse_datetime(value)
    return parsed if parsed is not None and parsed.tzinfo is not None else None


class BookFeature(Feature[Book]):
    """The book of days (work package 84, rules Y1 to Y5): it tells the insights what only the
    book keeps, the openings and the mould risk, and writes each completed day into its store.

    It comes after the mould guard and the guess in the controller's list, whose present state it
    reads. The book is never emptied: without ``insights`` it is left as it is. It has no entity
    and sends nothing (Y7).
    """

    name = "the book of days"
    # It keeps what they say (section 5.8).
    after = ("the mould guard", "the window guess")
    # Openings, days and rooms: when somebody was home can be read from them (section 5.8, Y7).
    shows = None
    words = "failing_book"
    host: HeatingRuntime

    def __init__(
        self, host: HeatingRuntime, counting: InsightsFeature, stored: object = None
    ) -> None:
        """``counting`` are the insights, which the book's figures go through; ``stored`` is what
        the store held, and what of it cannot be read is set aside."""
        super().__init__(host)
        self.counting = counting
        self.store_of_days: Store[dict[str, Any]] = Store(host.hass, BOOK_VERSION, BOOK_KEY)
        book = self.instance = Book()
        if stored is None:
            return
        data: Mapping[str, Any] = self._part("the book", lambda: _mapping(stored), _nothing)
        if not data:
            return
        book.names = self._part("the names", lambda: Book.read_names(data["rooms"]), dict)
        days: Mapping[str, Any] = self._part("the days", lambda: _mapping(data["days"]), _nothing)
        for label, raw in days.items():
            day: dict[str, Any] = self._part(
                f"day {label}", partial(Book.read_day, label, raw), dict
            )
            if day:
                book.days[label] = day
        if "radiator" in data:
            book.radiator = dict(
                self._part("the radiators' warm-ups", lambda: _mapping(data["radiator"]), _nothing)
            )

    def _part[T](self, part: str, read: Callable[[], T], first: Callable[[], T]) -> T:
        return read_part(self.host.hass, DOMAIN, BOOK_KEY, part, read, first)

    def after_rooms(self, now: datetime, away: bool) -> None:
        insights = self.counting.instance
        if insights is None:
            self._wait(None)
        if insights is None or not self.host.started:
            return
        # While the insights fail, nothing is added: the failure is theirs.
        if self.counting.retry is not None:
            insights.unknown(BOOK_MEASURES)
            return
        self._observe_mould(insights, now)
        self._observe_windows(insights, now)
        until = self._waits_for(insights, now)
        self._wait(until)
        if until is None and insights.clock.calendar:  # Y5: a shortened day is no day of the book
            self._write(insights)

    def step_failed(self, now: datetime) -> None:
        """What the book's figures hold is not known from now on."""
        if (insights := self.counting.instance) is not None:
            insights.unknown(BOOK_MEASURES)

    def _observe_mould(self, insights: Insights, now: datetime) -> None:
        """The time high, and whether M7's condition holds now (Y1)."""
        guard = self.host.mould
        if guard is None:
            return
        values: dict[str, bool | None] = {}
        for room_id, room in guard.rooms.items():
            known = room.risk is not None and room.level is not None
            values[key_of(room_id, MOULD_HIGH)] = room.level is Level.HIGH if known else None
        insights.observe(now, values)
        for room_id in guard.rooms:
            if guard.lasting(room_id, now):
                insights.mark(key_of(room_id, MOULD_HIGH), ALARM)

    def _observe_windows(self, insights: Insights, now: datetime) -> None:
        """Each room's deciding source, the openings that begin with it (Y2), and the time open
        as its contacts tell it."""
        readings = {room.id: self._reading(room) for room in window_sources(self.host.config)}
        values: dict[str, bool | None] = {}
        for room_id, reading in readings.items():
            values[key_of(room_id, OPENINGS)] = None if reading is None else reading[1]
            by_contact = reading is not None and reading[0] == CONTACT
            values[key_of(room_id, CONTACT_OPEN)] = reading[1] if reading and by_contact else None
        insights.observe(now, values)
        block = self.host.config.window_reminder
        shared = block.guess_shared if block is not None else ()
        hold = block.guess_shared_hold if block is not None else timedelta(0)
        for room_id, source in insights.openings.observe(now, readings, shared, hold):
            insights.count_up(key_of(room_id, OPENINGS), source)

    def _reading(self, room: WindowSource) -> tuple[str, bool] | None:
        """What ``sensor.cave_open_windows`` judges the room by now. A guess that has not yet
        heard enough to see a window cannot say that it is closed."""
        guess = self.host.window_guess

        def state(entity_id: str) -> Any:
            found = self.host.hass.states.get(entity_id)
            return contact_of(found.state if found else None)

        reading = decided(room, state, guess)
        if reading == (GUESS, False) and guess is not None and not guess.warmed(room.id):
            return None
        return reading

    def _wait(self, until: str | None) -> None:
        """Raise the notice that no day is written until the clock has passed ``until``, or
        remove it."""
        if until is None:
            ir.async_delete_issue(self.host.hass, DOMAIN, ISSUE_BOOK_WAITS)
            return
        ir.async_create_issue(
            self.host.hass,
            DOMAIN,
            ISSUE_BOOK_WAITS,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_BOOK_WAITS,
            translation_placeholders={"until": until},
        )

    def _waits_for(self, insights: Insights, now: datetime) -> str | None:
        """The moment the clock has to pass before a day is written, or None: what the paused
        figures counted up to, or the newest day of a book that outlived them."""
        if insights.paused:
            return f"{dt_util.as_local(insights.counted):%Y-%m-%d %H:%M}"
        days = self.instance.days if self.instance and insights.clock.calendar else {}
        newest = max(days, default="")
        return newest if insights.clock.label(insights.clock.start_of(now)) < newest else None

    def _write(self, insights: Insights) -> None:
        """Y3: the completed days the insights keep and the book lacks, written when there is one:
        once a day, and at a start after a write that failed. A day in which the system did not
        run at all has no entry."""
        book, config = self.instance, self.host.config
        if book is None:
            return
        running = [day for day in insights.days(key_of(HOME, OFF)) if round(day.known)]
        if all(day.label in book.days for day in running):
            return
        rooms: dict[str, dict[str, Any]] = {}
        for key in insights.tracks:
            room_id, _, measure = key.rpartition(".")
            if key != key_of(HOME, OFF):
                rooms.setdefault(room_id, {})[measure] = insights.days(key)
        names = {room.id: room.name for room in config.watched_rooms}
        names.update({room.id: room.name for room in window_sources(config)})
        names.update({room.id: room.name for room in config.rooms})
        if book.add(running, rooms, names, heat=HEAT_CALL):
            self.save()

    def save(self) -> None:
        """Write the book's store."""
        if self.instance is not None:
            data = self.instance.to_dict()
            self.store_of_days.async_delay_save(lambda: data, 0)


class RadiatorFeature(OptionalFeature[RadiatorCheck, RadiatorConfig]):
    """The weak radiator check (work package 88, concept section 5.16). Its lines are in the book's
    store, the rest in the state file. It only tells (Q12): it reads and never sends a command."""

    name = "the radiator check"
    key = "radiator_check"
    # As the days of the book: when somebody was home can be read from them (section 5.8, Y7).
    shows = None
    words = "failing_radiator_check"
    host: HeatingRuntime

    def __init__(
        self, host: HeatingRuntime, book: BookFeature, stored: Mapping[str, Any] | None = None
    ) -> None:
        super().__init__(host, stored)
        self.book = book
        self.failed = False  # the last step failed: it holds back nothing of the pre-heat's

    def block(self, config: HeatingConfig) -> RadiatorConfig | None:
        return config.radiator_check

    def create(self, block: RadiatorConfig, config: HeatingConfig, now: datetime) -> RadiatorCheck:
        check = RadiatorCheck(block, dt_util.get_default_time_zone())
        book = self.book.instance
        for room_id, raw in (book.radiator if book is not None else {}).items():
            # A room that cannot be read is set aside (concept section 11); it learns again.
            read_part(
                self.host.hass,
                DOMAIN,
                BOOK_KEY,
                f"the radiator of room {room_id}",
                partial(check.load, room_id, raw),
                lambda: None,
            )
        return check

    def restore_into(
        self, instance: RadiatorCheck, stored: Mapping[str, Any], now: datetime
    ) -> None:
        instance.restore(stored)

    def reconfigure(
        self,
        instance: RadiatorCheck,
        block: RadiatorConfig,
        config: HeatingConfig,
        now: datetime,
    ) -> None:
        instance.config = block
        instance.zone = dt_util.get_default_time_zone()

    def drop(self, instance: RadiatorCheck | None, now: datetime) -> None:
        """The notifications it showed are removed; the lines stay, as the book's days do."""
        if instance is not None:
            for message in instance.close():
                self._tell(message, instance.config.recipients)

    def _tell(self, message: Message, recipients: Sequence[str]) -> None:
        """A message of the check, or its removal from the phones named now (5.16). The
        removal does not ask what was sent: a message can stand longer than a restart."""
        if message.message is None:
            self.host.clear(message.key, recipients)
        else:
            # Found over weeks, it can wait; that the home gets cold, or warm again, not. There is
            # no day of it in the state file to write first.
            self.host.send(message, recipients, stored=False, later=message.key != NOHEAT_KEY)

    def quiet(self, room_id: str) -> bool:
        """Whether the pre-heat's "doubtful" for the room waits (Q9)."""
        if self.instance is None or self.failed:
            return False
        return self.instance.quiet(room_id, dt_util.utcnow())

    def shown(self, room_id: str) -> View | None:
        preheat = self.host.preheat
        if self.instance is None or preheat is None or room_id not in preheat.rooms:
            return None
        return self.instance.view(room_id, dt_util.utcnow())

    def reset(self, room_id: str) -> None:
        """ "This is the new normal" (Q13)."""
        if self.instance is None:
            return
        for message in self.instance.reset(room_id, dt_util.utcnow()):
            self._tell(message, self.instance.config.recipients)
        self._keep()

    def _keep(self) -> None:
        """Hand the changed lines to the book's store."""
        instance, book = self.instance, self.book.instance
        if instance is None or book is None or not instance.changed:
            return
        instance.changed = False
        kept = {key: raw for key, raw in book.radiator.items() if key in self.host.rooms}
        book.radiator = {**kept, **instance.book_data()}
        self.book.save()

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        if self.instance is None or self.host.preheat is None or not self.host.started:
            return []
        return self.instance.moments(now, self.host.preheat)

    def step_failed(self, now: datetime) -> None:
        self.failed = True

    def step_ok(self, now: datetime) -> None:
        self.failed = False

    def after_rooms(self, now: datetime, away: bool) -> None:
        check, host = self.instance, self.host
        preheat, insights = host.preheat, host.insights
        if check is None or preheat is None or insights is None or not host.started:
            return
        # While the clock is behind what was counted, nothing is noted or judged (I8).
        if insights.behind(now):
            check.pause()
            return
        try:
            for message in check.prune(set(host.rooms)):
                self._tell(message, check.config.recipients)
            for message in check.step(now, preheat, self._readings(now)):
                self._tell(message, check.config.recipients)
        finally:
            self._keep()

    def _readings(self, now: datetime) -> dict[str, Reading]:
        host = self.host
        guess = host.window_guess
        sources = {source.id: source for source in window_sources(host.config)}

        def state(entity_id: str) -> Any:
            found = host.hass.states.get(entity_id)
            return contact_of(found.state if found else None)

        readings: dict[str, Reading] = {}
        for room_id, room in host.rooms.items():
            found = decided(sources[room_id], state, guess) if room_id in sources else None
            values = [
                driver.report.current
                for driver in room.drivers
                if driver.available and driver.report and driver.report.current is not None
            ]
            sensor = room.config.temperature_sensor
            readings[room_id] = Reading(
                window_open=room.windows.paused or (found is not None and found[1]),
                temperature=room.temperature,
                thermostat=sum(values) / len(values) if values else None,
                heard=host.sensor_last_report(sensor) if sensor else None,
            )
        return readings


def _nothing() -> Mapping[str, Any]:
    return {}


def _mapping(value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("not a mapping")
    return value


#: What the download has of each room of the "Dry air" hint.
_DRY_ROOM_SHOWN: Final = frozenset({"sensor", "day", "days", "dry"})


class DryAirFeature(OptionalFeature[DryAir, DryAirConfig]):
    """The "Dry air" hint (concept section 5.17, DA1 to DA10), kept across a reload. It only
    tells."""

    name = "the dry-air hint"
    # It reads what both said in this evaluation (section 5.17, DA5, DA8).
    after = ("the mould guard", "the airing reminder")
    key = DRY_KEY
    entities = (DeclaredSwitch(key=DRY_KEY),)
    # Not when a message went, to whom, and whether it stands: that says whether anybody was home
    # (DA9).
    shows = frozenset({"switch", "rooms"})
    words = "failing_dry_air"
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, stored: Mapping[str, Any] | None = None) -> None:
        super().__init__(host, stored)
        self.retry: datetime | None = None
        #: The recipients of a message that stands from before a start at which the block is
        #: gone: it is removed once Home Assistant has started.
        self._orphan: tuple[str, ...] | None = None

    def block(self, config: HeatingConfig) -> DryAirConfig | None:
        return config.dry_air

    def is_on(self, key: str, now: datetime) -> bool:
        """The message is sent; the first time the switch appears it is on."""
        return self.instance is not None and self.instance.switch_on

    def attributes(self, key: str, now: datetime) -> Mapping[str, Any]:
        """``rooms``: those that take part; ``dry``: those that are dry now; ``last``: the day and
        the rooms of the last message."""
        dry = self.instance
        if dry is None:
            return {"rooms": [], "dry": [], "last": None}
        return {"rooms": list(dry.rooms), "dry": dry.dry(), "last": dry.shown()}

    def turn(self, key: str, on: bool, now: datetime) -> None:
        """It governs messages only: the rooms' days are counted all the same. Off removes a
        message that stands."""
        if self.instance is not None and (sent_to := self.instance.turn(on)) is not None:
            self.host.clear(DRY_KEY, sent_to)

    def download(self, name: str, entry: Any, config: HeatingConfig) -> Any:
        shown = super().download(name, entry, config)
        if isinstance(shown, dict) and "rooms" in shown:
            shown["rooms"] = named_each(shown["rooms"], partial(named, keys=_DRY_ROOM_SHOWN))
        return shown

    @staticmethod
    def _rooms(config: HeatingConfig) -> dict[str, RoomSpec]:
        """DA1: the rooms the guard covers that are not marked ``damp_in_summer``, the heated
        ones first."""
        heated = {room.id for room in config.rooms}
        return {
            room.id: RoomSpec(room.name, room.id in heated, room.humidity_sensor)
            for room in config.all_rooms
            if room.mould_guarded and not room.damp_in_summer and room.humidity_sensor
        }

    def create(self, block: DryAirConfig, config: HeatingConfig, now: datetime) -> DryAir:
        return DryAir(block, dt_util.get_default_time_zone(), self._rooms(config), now)

    def restore_into(self, instance: DryAir, stored: Mapping[str, Any], now: datetime) -> None:
        instance.restore(stored, now)

    def reconfigure(
        self, instance: DryAir, block: DryAirConfig, config: HeatingConfig, now: datetime
    ) -> None:
        instance.configure(block, self._rooms(config), now)

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        stored = self.kept
        if self.block(config) is None and self.instance is None and stored is not None:
            sent_to = stored.get("sent_to")
            if stored.get("stands") is True and isinstance(sent_to, list):
                self._orphan = tuple(item for item in sent_to if isinstance(item, str))
        super().configure(config, now)
        if self.host.started:  # a valid file that came only after the start, without the block
            self.started(now)

    def drop(self, instance: DryAir | None, now: datetime) -> None:
        """The block is gone: a message that stands is removed."""
        if instance is not None and (sent_to := instance.withdraw()) is not None:
            self.host.clear(DRY_KEY, sent_to)

    def started(self, now: datetime) -> None:
        orphan, self._orphan = self._orphan, None
        if orphan is not None:
            self.host.clear(DRY_KEY, orphan)

    def stopping(self, now: datetime) -> None:
        if self.instance is not None:
            self.instance.stop(now)

    def sensors(self) -> Iterable[str]:
        if self.instance is None:
            return ()
        return tuple(room.spec.sensor for room in self.instance.rooms.values())

    def awaits_report(self) -> bool:
        """A stale sensor's report, though it repeats its value, counts again."""
        now = dt_util.utcnow()
        return any(self.host.fresh_reading(sensor, now) is None for sensor in self.sensors())

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        dry = self.instance if self.host.started else None
        if dry is None:
            return []
        moments = [dry.next_deadline(now)]
        stale = self.host.config.timing.sensor_stale
        for sensor in self.sensors():
            last = self.host.sensor_last_report(sensor)
            if last is not None:
                moments.append(last + stale)
        if self.retry is not None:
            moments = [None if m is None else max(m, self.retry) for m in moments]
            moments.append(self.retry)
        return moments

    def clock_stepped(self, step: ClockStep) -> None:
        if self.instance is not None:
            self.instance.clock_stepped(step)
        step.ends(self, "retry")

    def step_failed(self, now: datetime) -> None:
        self.retry = now + AIRING_RETRY

    def step_ok(self, now: datetime) -> None:
        self.retry = None

    def after_rooms(self, now: datetime, away: bool) -> None:
        """After the mould guard and the airing reminder (DA5, DA8). Nothing before Home
        Assistant has finished starting."""
        dry, host = self.instance, self.host
        if dry is None or not host.started:
            return
        outcome = dry.step(now, self._readings(dry, now), self._conditions(dry, now, away))
        if outcome.clear is not None:
            host.clear(DRY_KEY, outcome.clear)
        if outcome.message is not None:
            # Removed before it went (DA9): then it does not go.
            host.send(
                outcome.message,
                dry.config.recipients,
                still=lambda: self.instance is dry and dry.stands,
                later=True,
            )

    def _readings(self, dry: DryAir, now: datetime) -> dict[str, DryReading]:
        host = self.host
        stale = host.config.timing.sensor_stale
        readings = {}
        for room_id, room in dry.rooms.items():
            sensor = room.spec.sensor
            last = host.sensor_last_report(sensor)
            readings[room_id] = DryReading(
                host.fresh_reading(sensor, now), None if last is None else last + stale
            )
        return readings

    def _conditions(self, dry: DryAir, now: datetime, away: bool) -> DryConditions:
        host = self.host
        guard = host.mould
        damp: set[str] = set()
        told: set[str] = set()
        for room_id in dry.rooms:
            guarded = guard.rooms.get(room_id) if guard is not None else None
            # DA5: whether the level is known now is read from ``risk``: ``level`` is held on.
            if guarded is None or guarded.risk is None or guarded.level is not Level.LOW:
                damp.add(room_id)
            if guard is not None and guard.in_force(room_id):
                told.add(room_id)
        airing = host.airing
        today = now.astimezone(dt_util.get_default_time_zone()).date()
        last = airing.last if airing is not None else None
        if last is not None and last.day == today and last.result == SENT:
            told.update(last.rooms)
        holiday = host.holiday
        hints = host.summer_hints
        return DryConditions(
            home=not away,
            holiday=holiday is not None and holiday.current(now) is not None,
            off=host.home_mode is HomeMode.OFF,
            outdoor_mean=host.yesterdays_outdoor_mean(now),
            day_from=None if hints is None else hints.config.day_from,
            damp=damp,
            told=told,
        )
