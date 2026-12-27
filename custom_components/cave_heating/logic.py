"""What a room does: the decision table of concept section 5.3 and the input rules of 5.4.

Pure logic without Home Assistant: every function takes the current time as an argument, so the
tests drive time explicitly. The controller in ``runtime.py`` feeds it the states it reads from
Home Assistant and applies the outcome to the thermostats through ``driver.py`` (section 5.5).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum, StrEnum
from typing import Any, Final

from .clock_step import ClockStep

UNAVAILABLE_STATES: Final = frozenset({"unavailable", "unknown"})
# A stored temperature outside this window is damage, not a setting (issue #133).
PLAUSIBLE_MINIMUM: Final = -50.0
PLAUSIBLE_MAXIMUM: Final = 100.0

_LOGGER = logging.getLogger(__package__)

# How far a restored moment may lie beyond the longest time that could have produced it (issue
# #169): a clock synchronised between the store and the restart steps by seconds, and nothing the
# heating times lasts less than a minute that a minute more could prolong noticeably.
RESTORED_TOLERANCE: Final = timedelta(minutes=1)


def _beyond(moment: datetime, now: datetime, longest: timedelta, what: str, instead: str) -> bool:
    """Whether ``moment`` lies further ahead of ``now`` than ``longest`` and
    ``RESTORED_TOLERANCE``; if so, one warning names ``what`` and what is done ``instead``."""
    if moment <= now + longest + RESTORED_TOLERANCE:
        return False
    _LOGGER.warning(
        "The state file holds %s for %s: %s ahead of now, more than the %s it can lie ahead; "
        "it was stored by a clock that was ahead and %s",
        moment.isoformat(),
        what,
        moment - now,
        longest,
        instead,
    )
    return True


def restored_moment(
    moment: datetime | None, now: datetime, longest: timedelta, what: str
) -> datetime | None:
    """A moment read from the state file, or ``None`` when it lies further ahead of ``now`` than
    ``longest``, the longest time that could have produced it, and ``RESTORED_TOLERANCE``. Such a
    moment was stored by a clock that was ahead (a start before the time was synchronised) and is
    not used. One warning names ``what`` (issue #169). For a mark of something done, such as the
    week last summarised; a start counts as now (``restored_start``), an end is cut
    (``restored_end``)."""
    if moment is None or not _beyond(moment, now, longest, what, "is not used"):
        return moment
    return None


def restored_start(moment: datetime, now: datetime, what: str) -> datetime:
    """A start read from the state file, or ``now`` when it lies ahead of now by more than
    ``RESTORED_TOLERANCE``: a start that has not happened was stored by a clock that was ahead,
    and counts from now (issues #169, #188). One warning names ``what``."""
    return now if _beyond(moment, now, timedelta(0), what, "counts as now") else moment


def restored_end(moment: datetime, now: datetime, longest: timedelta, what: str) -> datetime:
    """An end read from the state file, cut to ``now + longest`` when it lies further ahead than
    that and ``RESTORED_TOLERANCE``: ``longest`` is the longest time that could have produced it
    (an override's ``override_max``, a boost's own duration, a reminder's longest wait), so an
    end beyond it was stored by a clock that was ahead or under a bound since lowered, and ends
    at the bound (issues #169, #188). One warning names ``what``."""
    bound = now + longest
    cut = _beyond(moment, now, longest, what, f"is cut to {bound.isoformat()}")
    return bound if cut else moment


class HomeMode(StrEnum):
    """``select.cave_home_mode``."""

    AUTO = "auto"
    AWAY = "away"
    OFF = "off"


class RoomMode(StrEnum):
    """Whether a room is switched on (``heat``) or ``off`` in its thermostat entity."""

    HEAT = "heat"
    OFF = "off"


class Reason(StrEnum):
    """Why a room is at its current target, one per row of the decision table."""

    SUMMER = "summer"
    ROOM_OFF = "room_off"
    WINDOW = "window"
    BOOST = "boost"
    OVERRIDE = "override"
    MOULD = "mould"  # concept section 5.12, row 4a
    HOLIDAY = "holiday"  # concept section 5.11, row 4b
    WARMUP = "warmup"  # concept section 5.11, row 4c
    AWAY = "away"
    PREHEAT = "preheat"  # concept section 5.9, P1
    COMFORT = "comfort"
    ECO = "eco"


class Preset(StrEnum):
    """Presets of the room thermostat."""

    COMFORT = "comfort"
    ECO = "eco"
    AWAY = "away"
    BOOST = "boost"
    NONE = "none"


# --- Section 5.4: presence -------------------------------------------------------------------


class Presence(Enum):
    """What one presence entity says."""

    HOME = "home"
    NOT_HOME = "not_home"
    UNKNOWN = "unknown"


def presence_of(entity_id: str, state: str | None) -> Presence:
    """Read one presence entity (concept section 5.1, ``presence``).

    A zone is home when its count is above zero, a person or device tracker when it is ``home``,
    anything else when it is ``on``. A missing, unknown or unavailable entity says nothing.
    """
    if state is None or state in UNAVAILABLE_STATES:
        return Presence.UNKNOWN
    domain = entity_id.split(".", 1)[0]
    if domain == "zone":
        try:
            return Presence.HOME if float(state) > 0 else Presence.NOT_HOME
        except ValueError:
            return Presence.UNKNOWN
    if domain in ("person", "device_tracker"):
        return Presence.HOME if state == "home" else Presence.NOT_HOME
    return Presence.HOME if state == "on" else Presence.NOT_HOME


def someone_home(readings: Iterable[Presence]) -> bool:
    """Someone is home unless every presence entity reliably says nobody is (fail warm)."""
    readings = list(readings)
    return not readings or any(reading is not Presence.NOT_HOME for reading in readings)


class PresenceReadings:
    """The presence entities' readings, each kept for a grace period while it is unavailable.

    Concept section 5.4: an entity that becomes unavailable keeps its last reading for
    ``presence_unavailable_grace`` and counts as home after that; without a last reading it
    counts as home at once. A router reboot therefore does not end an away setback.
    """

    def __init__(self, grace: timedelta) -> None:
        """No readings yet."""
        self.grace = grace
        self.last: dict[str, Presence] = {}  # the last known home or not-home reading
        self.lost_at: dict[str, datetime] = {}  # since when an entity has said nothing

    def update(self, entity_id: str, reading: Presence, now: datetime) -> None:
        """Record what one entity says now."""
        if reading is Presence.UNKNOWN:
            self.lost_at.setdefault(entity_id, now)
        else:
            self.last[entity_id] = reading
            self.lost_at.pop(entity_id, None)

    def forget(self, entity_id: str) -> None:
        """Its readings are not known any more: it counts as home until it is heard again."""
        self.last.pop(entity_id, None)
        self.lost_at.pop(entity_id, None)

    def effective(self, entity_id: str, now: datetime) -> Presence:
        """The reading that counts now."""
        last = self.last.get(entity_id)
        lost = self.lost_at.get(entity_id)
        if last is None or (lost is not None and now >= lost + self.grace):
            return Presence.UNKNOWN
        return last

    def heard(self, entity_id: str) -> Presence:
        """What it says itself now, without the grace period: unknown from its first silence on."""
        if entity_id in self.lost_at:
            return Presence.UNKNOWN
        return self.last.get(entity_id, Presence.UNKNOWN)

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a kept reading runs out."""
        ends = [
            lost + self.grace
            for entity_id, lost in self.lost_at.items()
            if entity_id in self.last and lost + self.grace > now
        ]
        return min(ends) if ends else None

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: a lost reading is kept no longer for it."""
        self.lost_at = {entity_id: step.start(lost) for entity_id, lost in self.lost_at.items()}

    def to_dict(self) -> dict[str, str]:
        """The last readings, for the state file."""
        return {entity_id: reading.value for entity_id, reading in self.last.items()}

    def restore(self, data: object, now: datetime) -> None:
        """Last readings from before a restart: kept for the grace period from ``now``."""
        if not isinstance(data, dict):
            return
        for entity_id, value in data.items():
            try:
                reading = Presence(value)
            except ValueError:
                continue
            if reading is not Presence.UNKNOWN:
                self.last[str(entity_id)] = reading
                self.lost_at[str(entity_id)] = now


class AwayTracker:
    """Presence after the away delay: ``binary_sensor.cave_home_occupied``."""

    def __init__(self, delay: timedelta) -> None:
        """Start with someone at home."""
        self.delay = delay
        self.nobody_home_since: datetime | None = None

    def update(self, home: bool, now: datetime) -> None:
        """Record what presence says now."""
        if home:
            self.nobody_home_since = None
        elif self.nobody_home_since is None:
            self.nobody_home_since = now

    def occupied(self, now: datetime) -> bool:
        """False once presence has reported nobody home for the away delay."""
        return self.nobody_home_since is None or now < self.nobody_home_since + self.delay

    def next_deadline(self, now: datetime) -> datetime | None:
        """When ``occupied`` changes next without new input."""
        if self.nobody_home_since is None:
            return None
        deadline = self.nobody_home_since + self.delay
        return deadline if deadline > now else None


# --- Section 5.4: window contacts and the window pause (5.3) ---------------------------------


class Contact(Enum):
    """What one window contact says."""

    OPEN = "open"
    CLOSED = "closed"
    SILENT = "silent"  # unavailable or unknown
    MISSING = "missing"  # the entity does not exist


def contact_of(state: str | None) -> Contact:
    """Read one window contact entity."""
    if state is None:
        return Contact.MISSING
    if state in UNAVAILABLE_STATES:
        return Contact.SILENT
    return Contact.OPEN if state == "on" else Contact.CLOSED


@dataclass(slots=True)
class _ContactTrack:
    state: Contact
    changed: datetime  # when the current state began
    open_since: datetime | None  # start of the current opening, if it is or was open
    closed_since: datetime | None  # start of the current closed period, if known
    silent_open: bool  # went silent while open


class WindowPause:
    """The window pause of one room (concept sections 5.3 and 5.4).

    It starts when any contact has been open for ``open_delay`` and ends when all have been
    closed for ``close_delay``. A contact that is unavailable counts as closed, except one that
    went silent while open: that one keeps the pause going for ``grace`` and then counts as
    closed at once, and it is reported as a problem until it is heard from again.

    A pause restored after a restart (``paused`` set before any contact is known) ends by the
    same rule once the contacts report: a contact not heard from yet keeps it, and one that is
    first heard from as unavailable, or does not exist yet, is treated as silent while open. A
    reload keeps the contacts' state; a contact it adds is not treated so.
    """

    def __init__(
        self,
        open_delay: timedelta,
        close_delay: timedelta,
        grace: timedelta,
        contacts: Iterable[str] = (),
    ) -> None:
        """Start without a pause; ``contacts`` are the room's configured contacts."""
        self.open_delay = open_delay
        self.close_delay = close_delay
        self.grace = grace
        self.contacts = tuple(contacts)
        self.paused = False
        self._contacts: dict[str, _ContactTrack] = {}
        # Contacts a reload added: never seen open, so the rule for a restored pause does not
        # apply to them (concept 5.4: an unavailable contact counts as closed).
        self._added: frozenset[str] = frozenset()

    def carry_over(self, previous: WindowPause) -> None:
        """A reload: keep whether the pause is in effect and what each kept contact said."""
        self.paused = previous.paused
        contacts = frozenset(self.contacts)
        self._added = (contacts - frozenset(previous.contacts)) | (previous._added & contacts)
        self._contacts = {
            entity_id: track
            for entity_id, track in previous._contacts.items()
            if entity_id in self.contacts
        }

    def update(self, entity_id: str, state: Contact, changed: datetime) -> None:
        """Record a contact's state and when it began."""
        previous = self._contacts.get(entity_id)
        if previous is not None and previous.state is state:
            return
        if previous is not None and previous.state is Contact.SILENT and state is Contact.MISSING:
            return  # 5.4: an entity that does not exist counts as unavailable
        if previous is not None and previous.state is Contact.OPEN and state is Contact.MISSING:
            # Removed while open: like a contact that goes silent while open (issue #13).
            state = Contact.SILENT
        # A contact silent while open counts as open only for its grace; after that the opening
        # is over, and a contact that answers again starts afresh.
        was_open = previous is not None and (
            previous.state is Contact.OPEN
            or (
                previous.state is Contact.SILENT
                and previous.silent_open
                and changed < previous.changed + self.grace
            )
        )
        previous_closed = previous.closed_since if previous is not None else None
        open_since = previous.open_since if was_open and previous is not None else None
        if (
            previous is None
            and state in (Contact.SILENT, Contact.MISSING)
            and self.paused
            and entity_id not in self._added
        ):
            # First heard from as unavailable, or not existing yet, while a restored pause is
            # in effect: like a contact that went silent while open.
            state = Contact.SILENT
            was_open, open_since = True, changed
        if state is Contact.OPEN:
            track = _ContactTrack(state, changed, open_since or changed, None, False)
        elif state is Contact.SILENT:
            track = _ContactTrack(
                state, changed, open_since, None if was_open else previous_closed, was_open
            )
        elif state is Contact.CLOSED:
            closed_since = changed
            if previous is not None and previous.state is Contact.SILENT and not was_open:
                closed_since = previous_closed or changed
            track = _ContactTrack(state, changed, None, closed_since, False)
        else:
            track = _ContactTrack(state, changed, None, None, False)
        self._contacts[entity_id] = track

    def _is_open(self, track: _ContactTrack, now: datetime) -> bool:
        if track.state is Contact.OPEN:
            return True
        return (
            track.state is Contact.SILENT and track.silent_open and now < track.changed + self.grace
        )

    def _closed_ready(self, track: _ContactTrack) -> datetime | None:
        """From when a closed contact lets the pause end; None while it does not."""
        if track.state is Contact.MISSING:
            return None
        if track.state is Contact.SILENT and track.silent_open:
            return track.changed + self.grace
        return (track.closed_since or track.changed) + self.close_delay

    def evaluate(self, now: datetime) -> bool:
        """Advance the pause to ``now`` and return whether it is in effect."""
        tracks = list(self._contacts.values())
        if not self.paused:
            self.paused = any(
                self._is_open(track, now)
                and track.open_since is not None
                and track.open_since + self.open_delay <= now
                for track in tracks
            )
        elif all(contact in self._contacts for contact in self.contacts):
            self.paused = not all(
                not self._is_open(track, now)
                and ((ready := self._closed_ready(track)) is None or ready <= now)
                for track in tracks
            )
        return self.paused

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: a pause begins and ends no later for it."""
        for track in self._contacts.values():
            step.starts(track, "changed", "open_since", "closed_since")

    def silent_open(self, now: datetime) -> list[str]:
        """Contacts that went silent while open and whose grace has run out."""
        return sorted(
            entity_id
            for entity_id, track in self._contacts.items()
            if track.state is Contact.SILENT
            and track.silent_open
            and now >= track.changed + self.grace
        )

    def next_deadline(self, now: datetime) -> datetime | None:
        """When the pause can change next without new input."""
        candidates: list[datetime] = []
        tracks = list(self._contacts.values())
        for track in tracks:
            if track.state is Contact.SILENT and track.silent_open:
                candidates.append(track.changed + self.grace)
            if not self.paused and self._is_open(track, now) and track.open_since is not None:
                candidates.append(track.open_since + self.open_delay)
        if self.paused and not any(self._is_open(track, now) for track in tracks):
            readies = [ready for track in tracks if (ready := self._closed_ready(track))]
            if readies:
                candidates.append(max(readies))
        future = [candidate for candidate in candidates if candidate > now]
        return min(future) if future else None


# --- Section 5.4: schedule and sensors -------------------------------------------------------


def schedule_on(state: str | None) -> bool:
    """A schedule that is missing, unknown or unavailable counts as on (comfort)."""
    return state != "off"


class ScheduleTracker:
    """Detects changes of a room's schedule, which end an override (section 5.3)."""

    def __init__(self) -> None:
        """No state seen yet."""
        self.last: bool | None = None

    def update(self, state: str | None) -> bool:
        """Record the schedule's state; True when it changed between on and off.

        Going unavailable and coming back is not a change; only a real on or off counts.
        """
        if state not in ("on", "off"):
            return False
        value = state == "on"
        changed = self.last is not None and value != self.last
        self.last = value
        return changed


def sensor_fresh(last_reported: datetime, now: datetime, stale: timedelta) -> bool:
    """A sensor is stale once its last report is ``sensor_stale`` old."""
    return now - last_reported < stale


def room_temperature(
    sensor: float | None, thermostat_readings: Sequence[float]
) -> tuple[float | None, bool]:
    """The room's temperature and whether it comes from the room sensor.

    ``sensor`` is the room sensor's reading if it is available and fresh, otherwise None; then
    the room shows the average of its thermostats' own readings.
    """
    if sensor is not None:
        return sensor, True
    if thermostat_readings:
        return round(sum(thermostat_readings) / len(thermostat_readings), 1), False
    return None, False


# --- Section 5.3: boost, override and the decision table --------------------------------------


@dataclass(frozen=True, slots=True)
class Boost:
    """An active boost."""

    temperature: float
    until: datetime
    # When it began, so that a restart knows its duration, which a call of the service chooses
    # freely (issue #169). None: stored before it was kept.
    since: datetime | None = None


@dataclass(frozen=True, slots=True)
class Override:
    """An active override: a temperature, or a preset chosen by hand."""

    until: datetime
    target: float | None = None
    preset: Preset | None = None
    # Set while the home is away: the next schedule change does not end it until someone is
    # home again, so the flat can be pre-heated from the phone.
    waiting_for_home: bool = False
    # The room's schedule (on or off) when the override was set, kept across a restart so that
    # a schedule change during the restart still ends it. None: no schedule seen.
    schedule: bool | None = None


type HandAction = Boost | Override


@dataclass(slots=True)
class RoomState:
    """The state of a room that is kept across restarts."""

    comfort: float
    eco: float
    mode: RoomMode = RoomMode.HEAT
    hand: HandAction | None = None

    def set_mode(self, mode: RoomMode) -> None:
        """Switch the room on or off. Switching it off ends a boost or override."""
        self.mode = mode
        if mode is RoomMode.OFF:
            self.hand = None

    def set_override(
        self,
        now: datetime,
        override_max: timedelta,
        *,
        away: bool,
        target: float | None = None,
        preset: Preset | None = None,
        schedule: bool | None = None,
    ) -> None:
        """A hand action: it replaces any earlier boost or override."""
        self.hand = Override(
            until=now + override_max,
            target=target,
            preset=preset,
            waiting_for_home=away,
            schedule=schedule,
        )

    def start_boost(self, now: datetime, duration: timedelta, temperature: float) -> None:
        """Start a boost; it replaces any earlier boost or override."""
        self.hand = Boost(temperature=temperature, until=now + duration, since=now)

    def resume(self) -> None:
        """Resume the schedule: the button, the service, or the preset ``none``."""
        self.hand = None

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: a boost or override lasts no longer for it."""
        hand = self.hand
        if isinstance(hand, Boost):
            self.hand = replace(hand, until=step.end(hand.until), since=step.start(hand.since))
        elif hand is not None:
            self.hand = replace(hand, until=step.end(hand.until))

    def expire(self, now: datetime) -> bool:
        """End a boost or override whose time is up. True if one ended."""
        if self.hand is not None and now >= self.hand.until:
            self.hand = None
            return True
        return False

    def on_schedule_change(self, schedule: bool | None = None) -> None:
        """The room's schedule changed: an override ends, unless it waits for someone home.

        A waiting override takes the new schedule state as its own, so that only a change after
        someone is home again ends it, also across a restart.
        """
        if isinstance(self.hand, Override):
            if self.hand.waiting_for_home:
                self.hand = replace(self.hand, schedule=schedule)
            else:
                self.hand = None

    def on_presence(self, away: bool) -> None:
        """Once someone is home again, the next schedule change ends a waiting override."""
        if isinstance(self.hand, Override) and self.hand.waiting_for_home and not away:
            self.hand = replace(self.hand, waiting_for_home=False)

    def on_home_mode_by_hand(self, mode: HomeMode) -> None:
        """Home mode switched to away or off by hand ends every boost and override."""
        if mode in (HomeMode.AWAY, HomeMode.OFF):
            self.hand = None


def mould_row(
    row: tuple[float, Preset, Reason], floor: float | None
) -> tuple[float, Preset, Reason]:
    """Row 4a, the mould protection (concept section 5.12, M9): while it applies (``floor`` is
    its temperature), a target of rows 4b to 8 below it is raised to it: the holiday, its
    warm-up, away, the pre-heat, comfort and eco. The preset stays the one of the row it raises,
    which tells what the room returns to. A boost or an override (row 4) wins; rows 1 to 3 still
    turn the radiators off."""
    target, preset, reason = row
    if floor is None or reason in (Reason.BOOST, Reason.OVERRIDE) or target >= floor:
        return row
    return floor, preset, Reason.MOULD


@dataclass(frozen=True, slots=True)
class HolidayTarget:
    """Rows 4b and 4c (concept section 5.11): the holiday's temperature, or None in its warm-up,
    which takes each room to its own comfort temperature."""

    temperature: float | None


def holiday_row(holiday: HolidayTarget, room: RoomState) -> tuple[float, Preset, Reason]:
    """Row 4b, the holiday: its temperature, shown as the preset ``away``; row 4c, the warm-up
    before the return: the room's comfort temperature, whatever its schedule says."""
    if holiday.temperature is None:
        return room.comfort, Preset.COMFORT, Reason.WARMUP
    return holiday.temperature, Preset.AWAY, Reason.HOLIDAY


@dataclass(frozen=True, slots=True)
class Decision:
    """The outcome of the decision table for one room."""

    target: float  # the outcome of rows 4 to 8, shown also while the radiators are off
    preset: Preset
    reason: Reason
    heating: bool  # False: the radiators are off (rows 1 to 3)


def preset_temperature(preset: Preset, room: RoomState, away_temperature: float) -> float | None:
    """The temperature a schedule preset stands for."""
    if preset is Preset.COMFORT:
        return room.comfort
    if preset is Preset.ECO:
        return room.eco
    if preset is Preset.AWAY:
        return away_temperature
    return None


def decide(
    *,
    home_mode: HomeMode,
    room: RoomState,
    window_paused: bool,
    away: bool,
    schedule_is_on: bool,
    away_temperature: float,
    preheat: bool = False,
    holiday: HolidayTarget | None = None,
    mould_floor: float | None = None,
) -> Decision:
    """Apply the decision table of concept section 5.3. The first matching row wins.

    ``away`` is row 5's condition: home mode ``away``, or presence reporting nobody home for
    longer than the away delay. ``preheat`` is row 6's: pre-heat runs for the room (section 5.9,
    P1), which the pre-heat answers only while the schedule is off. ``schedule_is_on`` is True for
    a room without a schedule. ``mould_floor`` is row 4a's: the mould protection's temperature
    while it applies to the room (section 5.12, M9), None otherwise. ``holiday`` is rows 4b and
    4c's: a holiday or its warm-up is in effect (section 5.11); it gives way to a boost or an
    override and wins over away.
    """
    hand = room.hand
    if isinstance(hand, Boost):
        target, preset, reason = hand.temperature, Preset.BOOST, Reason.BOOST
    elif isinstance(hand, Override):
        preset = hand.preset or Preset.NONE
        chosen = preset_temperature(preset, room, away_temperature)
        target = chosen if chosen is not None else float(hand.target or room.comfort)
        reason = Reason.OVERRIDE
    elif holiday is not None:
        target, preset, reason = holiday_row(holiday, room)
    elif away:
        target, preset, reason = away_temperature, Preset.AWAY, Reason.AWAY
    elif preheat:
        target, preset, reason = room.comfort, Preset.COMFORT, Reason.PREHEAT
    elif schedule_is_on:
        target, preset, reason = room.comfort, Preset.COMFORT, Reason.COMFORT
    else:
        target, preset, reason = room.eco, Preset.ECO, Reason.ECO
    target, preset, reason = mould_row((target, preset, reason), mould_floor)

    if home_mode is HomeMode.OFF:
        return Decision(target, preset, Reason.SUMMER, heating=False)
    if room.mode is RoomMode.OFF:
        return Decision(target, preset, Reason.ROOM_OFF, heating=False)
    if window_paused:
        return Decision(target, preset, Reason.WINDOW, heating=False)
    return Decision(target, preset, reason, heating=True)


def is_away(home_mode: HomeMode, occupied: bool, follows_away: bool = True) -> bool:
    """Row 5's condition: home mode ``away``, or nobody home past the away delay. Never for a
    room with ``follows_away: false`` (section 5.1), which keeps to rows 6 to 8 then, as if
    someone were home."""
    return follows_away and (home_mode is HomeMode.AWAY or not occupied)


# --- Persistence ------------------------------------------------------------------------------


def hand_to_dict(hand: HandAction | None) -> dict[str, Any] | None:
    """Serialise a boost or override for the state file."""
    if isinstance(hand, Boost):
        return {
            "kind": "boost",
            "temperature": hand.temperature,
            "until": hand.until.isoformat(),
            "since": hand.since.isoformat() if hand.since else None,
        }
    if isinstance(hand, Override):
        return {
            "kind": "override",
            "until": hand.until.isoformat(),
            "target": hand.target,
            "preset": hand.preset.value if hand.preset else None,
            "waiting_for_home": hand.waiting_for_home,
            "schedule": hand.schedule,
        }
    return None


def hand_from_dict(
    data: object, now: datetime, override_max: timedelta, what: str = "a room"
) -> HandAction | None:
    """Read a stored boost or override; one that has ended or cannot be read is dropped. One that
    ends further ahead than it can last is cut to the bound (``restored_end``, issues #169 and
    #188): an override to ``override_max`` from now, the room's bound also when it was lowered
    since; a boost to its own duration from now, the time from its start to its end, which only
    a boost stored before its start was kept lacks. A boost that ends further ahead than its
    duration began ahead of now, so this is its start counted as now (``restored_start``)."""
    if not isinstance(data, dict):
        return None
    try:
        until = datetime.fromisoformat(data["until"])
        if until.tzinfo is None or until <= now:
            return None
        if data["kind"] == "boost":
            since = _aware(data.get("since"))
            if since is not None:
                duration = until - since
                until = restored_end(until, now, duration, f"{what}: the end of the boost")
                since = until - duration
                if until <= now:
                    return None
            return Boost(temperature=float(data["temperature"]), until=until, since=since)
        if data["kind"] == "override":
            until = restored_end(until, now, override_max, f"{what}: the end of the override")
            target = data.get("target")
            preset = data.get("preset")
            return Override(
                until=until,
                target=float(target) if target is not None else None,
                preset=Preset(preset) if preset is not None else None,
                waiting_for_home=bool(data.get("waiting_for_home", False)),
                schedule=schedule if isinstance(schedule := data.get("schedule"), bool) else None,
            )
    except KeyError, TypeError, ValueError, OverflowError:
        return None
    return None


def _aware(value: object) -> datetime | None:
    """A stored moment with its time zone; ``None`` for anything else."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def plausible(value: object) -> float | None:
    """``value`` as a temperature if it is a number from -50 to 100 °C; None otherwise, for
    not a number, an infinity, a string or anything else."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not PLAUSIBLE_MINIMUM <= value <= PLAUSIBLE_MAXIMUM:  # false for not a number as well
        return None
    return float(value)


def restored(value: object, setting: str) -> float | None:
    """A temperature read from the state file: as stored within -50 to 100 °C, where the rules of
    work package 48 take it (a value a thermostat accepts beyond 5 to 30 °C stays); None when
    nothing was stored, and None with one warning that names ``setting`` for anything else, so
    that the caller uses its default (issue #133). Only a file edited by hand holds such a value:
    the setters refuse it."""
    if value is None:
        return None
    if (temperature := plausible(value)) is not None:
        return temperature
    _LOGGER.warning(
        "The state file holds %r for %s, which is not a temperature from %g to %g °C; the "
        "default is used",
        value,
        setting,
        PLAUSIBLE_MINIMUM,
        PLAUSIBLE_MAXIMUM,
    )
    return None
