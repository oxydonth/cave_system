"""The mould guard: rules M1 to M13 of concept section 5.12.

Pure logic without Home Assistant, as ``window_reminder.py``: every function takes the time as an
argument, so the tests drive simulated time. The controller in ``runtime.py`` gives it each room's
fresh readings and the outdoor temperature (:func:`assess`, :meth:`MouldGuard.observe`), asks it
at every evaluation whether a room is protected (:meth:`MouldGuard.floor`, row 4a of section 5.3)
and sends the messages it gets back (:meth:`MouldGuard.step`) through ``script.cave_notify``.

* :func:`dew_point`, :func:`surface_temperature` and :func:`surface_humidity` are the physics
  (M4): the Magnus formula of the WMO's guide and the temperature factor of DIN 4108-2.
* :func:`assumed_outdoor` is the outdoor temperature taken without one (M3).
* :func:`level_of` gives the level with its hysteresis (M5).
* :class:`MouldGuard` follows each room's level, its notification (M7, M8) and its need of
  protection (M9), and what a restart and a reload keep (M12).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Final

from .clock_step import ClockStep
from .language import ENGLISH, Joined, Said, written
from .logic import restored, restored_start
from .texts import celsius, count, percent, say
from .window_reminder import Button, Message

TITLE: Final = say("mould_title")
# M7: one notification per room, ``cave_heating_mould_<room id>``.
KEY_PREFIX: Final = "mould_"
# M7: the alert's button on the phone opens the room's page of the heating dashboard (concept
# section 4.5: URL path cave-heating; the generator names each room's page room-<room id>).
ROOM_PAGE: Final = "/cave-heating/room-{room_id}"
# A watched room, which has no thermostat, has no page of its own: its button opens the
# start view, where its readings and its risk are (work package 51).
ROOMS_PAGE: Final = "/cave-heating/rooms"

# M4: the Magnus formula for the saturation vapour pressure over water, with the coefficients of
# the WMO's Guide to Instruments and Methods of Observation (WMO-No. 8), Annex 4.B: e_w(t) =
# 6.112 hPa · exp(17.62 t / (243.12 °C + t)), for -45 to 60 °C.
MAGNUS_E0: Final = 6.112  # hPa
MAGNUS_B: Final = 17.62
MAGNUS_C: Final = 243.12  # °C
# The range of temperatures the formula is given for; a reading outside it is no reading (M2).
TEMPERATURE_RANGE: Final = (-45.0, 60.0)

# M5: the surface's relative humidity at which the risk is high (DIN 4108-2's criterion, the
# Umweltbundesamt's guide: growth conditions for many indoor moulds) and elevated (the guide:
# below about 70 % no growth), and how far below each the level falls back (the hysteresis).
HIGH: Final = 80.0
ELEVATED: Final = 70.0
HYSTERESIS: Final = 5.0

# M3: the long-term monthly mean air temperatures for Germany, 1991 to 2020, from the Deutscher
# Wetterdienst's open data (regional_averages_DE, monthly air_temperature_mean, column
# "Deutschland"), as cave_costs/outdoor.py reads them (read on 2 December 2026), and how much
# colder than the month's mean a home without an outdoor temperature assumes it is outside.
DWD_MEANS_1991_2020: Final[Mapping[int, float]] = {
    1: 0.9,
    2: 1.5,
    3: 4.6,
    4: 9.0,
    5: 13.1,
    6: 16.4,
    7: 18.3,
    8: 18.0,
    9: 13.8,
    10: 9.4,
    11: 4.8,
    12: 1.8,
}
COLDER_THAN_MEAN: Final = 5.0

ADVICE: Final = say("mould_advice")


# --- The physics (M4) --------------------------------------------------------------------------


def saturation_pressure(temperature: float) -> float:
    """The saturation vapour pressure over water at ``temperature`` °C, in hPa (Magnus, WMO)."""
    return MAGNUS_E0 * math.exp(MAGNUS_B * temperature / (MAGNUS_C + temperature))


def dew_point(temperature: float, humidity: float) -> float:
    """The dew point in °C of air at ``temperature`` °C and ``humidity`` % relative humidity."""
    gamma = math.log(humidity / 100) + MAGNUS_B * temperature / (MAGNUS_C + temperature)
    return MAGNUS_C * gamma / (MAGNUS_B - gamma)


def surface_temperature(room: float, outdoor: float, factor: float) -> float:
    """The temperature of the coldest spot of the outer walls, from the temperature factor
    f_Rsi = (θsi - θe) / (θi - θe) of DIN 4108-2: θsi = θe + f_Rsi · (θi - θe). Never warmer than
    the room: on a day warmer than the room the formula would call the wall warm and dry, and a
    wall against the ground is colder than the room just then."""
    return min(room, outdoor + factor * (room - outdoor))


def surface_humidity(temperature: float, humidity: float, surface: float) -> float:
    """The relative humidity in % of the room's air where it touches a surface at ``surface`` °C:
    the air's vapour pressure over the saturation pressure at the surface, at most 100 %."""
    vapour = humidity / 100 * saturation_pressure(temperature)
    return min(100.0, 100 * vapour / saturation_pressure(surface))


def assumed_outdoor(month: int) -> float:
    """M3: the outdoor temperature of a home without one: the month's long-term mean in Germany
    less 5 K. In January -4.1 °C, close to DIN 4108-2's -5 °C."""
    return DWD_MEANS_1991_2020[month] - COLDER_THAN_MEAN


@dataclass(frozen=True, slots=True)
class Risk:
    """What one room's readings say (M4), unrounded."""

    temperature: float
    humidity: float
    outdoor: float
    outdoor_assumed: bool
    dew_point: float
    surface_temperature: float
    surface_humidity: float


def _in_range(value: float) -> bool:
    low, high = TEMPERATURE_RANGE
    return math.isfinite(value) and low <= value <= high


def assess(
    temperature: float | None,
    humidity: float | None,
    outdoor: float | None,
    *,
    month: int,
    factor: float,
) -> Risk | None:
    """M2 to M4: a room's risk from its fresh readings, or None without both.

    ``outdoor`` is ``sensor.cave_outdoor_temperature``'s value, None without one; then the outdoor
    temperature is assumed for ``month`` (M3). A temperature outside the formula's range, or a
    humidity not above 0 % or above 100 %, is no reading.
    """
    if temperature is None or humidity is None or not _in_range(temperature):
        return None
    if not math.isfinite(humidity) or not 0 < humidity <= 100:
        return None
    assumed = outdoor is None or not _in_range(outdoor)
    outside = assumed_outdoor(month) if assumed or outdoor is None else outdoor
    surface = surface_temperature(temperature, outside, factor)
    return Risk(
        temperature=temperature,
        humidity=humidity,
        outdoor=outside,
        outdoor_assumed=assumed,
        dew_point=dew_point(temperature, humidity),
        surface_temperature=surface,
        surface_humidity=surface_humidity(temperature, humidity, surface),
    )


# --- The levels (M5) ---------------------------------------------------------------------------


class Level(StrEnum):
    """``sensor.cave_<room>_mould_risk``."""

    LOW = "low"
    ELEVATED = "elevated"
    HIGH = "high"


def level_of(surface: float, previous: Level | None) -> Level:
    """M5: high from 80 %, elevated from 70 %; a level is left only 5 points below where it
    begins, so a reading that wavers around a threshold does not flap."""
    if surface >= HIGH or (previous is Level.HIGH and surface >= HIGH - HYSTERESIS):
        return Level.HIGH
    if surface >= ELEVATED or (
        previous in (Level.HIGH, Level.ELEVATED) and surface >= ELEVATED - HYSTERESIS
    ):
        return Level.ELEVATED
    return Level.LOW


# --- The guard ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MouldConfig:
    """The ``mould:`` block of ``heating.yaml``, with its defaults."""

    surface_factor: float = 0.70  # DIN 4108-2's minimum temperature factor f_Rsi
    high_for: timedelta = timedelta(hours=2)  # how long high before the notification (M7)


# M12: the time of a room's last reading goes into the state file to this step, rounded down,
# so that a reading at every evaluation does not write the file each time (as the insights' and
# the pre-heat's checkpoints keep it from). A level held after a restart lapses up to that much
# early, which errs on the side of the readings.
KNOWN_AT_STEP: Final = timedelta(minutes=15)

# M13: how long a weather warning holds a due notification back at most.
WARNING_HOLDS: Final = timedelta(hours=24)

# M9: the protection temperature the first time the guard exists: the Umweltbundesamt's guide
# finds 16 to 18 °C in a bedroom generally enough to avoid damp and mould.
PROTECTION_TEMPERATURE: Final = 16.0


@dataclass(slots=True)
class RoomGuard:
    """One room's state (M5 to M9)."""

    name: str
    level: Level | None = None  # the last level known; None: none known, or no longer held
    known_at: datetime | None = None  # when the last reading came
    risk: Risk | None = None  # the present readings' risk; None while not known
    high_since: datetime | None = None  # since when the level has been high
    alerted: bool = False  # the notification of M7 was sent, and not yet told over
    text: str | None = None  # its text, shown again after a start (M8)
    title: str | None = None  # its title, when it was not sent in English
    needs_protection: bool = False  # M9: from high_for of high until low
    # False for a room of ``watched_rooms``: no thermostat, so no protection (M9), and its
    # notification advises warming it by other means (M7).
    heated: bool = True


def open_room(room_id: str, *, heated: bool = True) -> Button:
    """M7: "Open dashboard", to the room's page with its risk and the protection; for a watched
    room, which has no page, to the start view."""
    return Button(
        "URI", say("open_dashboard"), ROOM_PAGE.format(room_id=room_id) if heated else ROOMS_PAGE
    )


def room_key(room_id: str) -> str:
    """M7: the key of a room's notification, below ``cave_heating_``."""
    return f"{KEY_PREFIX}{room_id}"


def _datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _step_down(moment: datetime) -> datetime:
    """``moment`` rounded down to ``KNOWN_AT_STEP`` since the Unix epoch (M12)."""
    epoch = datetime(1970, 1, 1, tzinfo=moment.tzinfo)
    return moment - (moment - epoch) % KNOWN_AT_STEP


def _celsius(value: float) -> str:
    """A temperature as the texts show it: to a tenth, without a trailing zero."""
    return celsius(value)


def _percent(value: float) -> str:
    return percent(value)


# The numbers as the guard's texts round them, for the airing reminder's (``airing.py``, A7).
celsius_text = _celsius
percent_text = _percent


def _duration(delta: timedelta) -> Joined | Said:
    """``2 hours``, ``1 hour and 5 minutes``, ``3 days``: whole minutes, at most two parts."""
    minutes = max(int(delta.total_seconds() // 60), 0)
    days, rest = divmod(minutes, 24 * 60)
    hours, minutes = divmod(rest, 60)
    parts = [
        count(unit, number)
        for number, unit in ((days, "day"), (hours, "hour"), (minutes, "minute"))
        if number
    ]
    return Joined(parts[:2], say("and")) if parts else say("no_minutes")


class MouldGuard:
    """The guard of every room that takes part (M1); one per controller while ``mould`` is
    configured."""

    def __init__(
        self,
        config: MouldConfig,
        rooms: Mapping[str, str],
        hold: timedelta,
        unheated: Collection[str] = (),
    ) -> None:
        """No reading known; the protection off and at its first temperature."""
        self.config = config
        self.hold = hold
        # The language a warning is written in: the kept text is shown again as it was sent.
        self.language: Callable[[], str] = lambda: ENGLISH
        # E16 of concept section 5.15: what to say in place of the advice to air: ``damp`` for
        # a marked room, ``moist`` for another one while airing would bring damp in.
        self.no_airing: Callable[[str], str | None] = lambda _room: None
        self.switch_on = False
        self.protection_temperature = PROTECTION_TEMPERATURE
        self.rooms: dict[str, RoomGuard] = {}
        self._outbox: list[Message] = []
        self.configure(config, rooms, hold, unheated)

    # --- Configuration, restart and reload (M12) ---------------------------------------------

    def configure(
        self,
        config: MouldConfig,
        rooms: Mapping[str, str],
        hold: timedelta,
        unheated: Collection[str] = (),
    ) -> None:
        """Take the configuration in effect: ``rooms`` maps each room that takes part to its
        name, ``unheated`` names the watched rooms among them, which have no thermostat. A room
        that stays keeps its state; a room that leaves loses it and its notification is removed
        from the UI."""
        self.config = config
        self.hold = hold
        for room_id in list(self.rooms):
            if room_id not in rooms and self.rooms.pop(room_id).alerted:
                self._outbox.append(Message(room_key(room_id), TITLE, None))
        for room_id, name in rooms.items():
            if room_id not in self.rooms:
                self.rooms[room_id] = RoomGuard(name)
            room = self.rooms[room_id]
            room.name = name
            room.heated = room_id not in unheated
            if not room.heated:
                room.needs_protection = False

    def close(self) -> list[Message]:
        """The block is gone from the file: every notification shown is removed (M12)."""
        for room_id, room in self.rooms.items():
            if room.alerted:
                self._outbox.append(Message(room_key(room_id), TITLE, None))
        self.rooms.clear()
        return self._drain()

    def covered(self) -> list[str]:
        """M11: the ids of the rooms that take part, in file order."""
        return list(self.rooms)

    def in_force(self, room_id: str) -> bool:
        """Whether the room's "Mould risk" notification is in force: M7's was sent and not yet
        replaced with "the risk is over". The airing reminder leaves such a room out (A4)."""
        room = self.rooms.get(room_id)
        return room is not None and room.alerted

    def lasting(self, room_id: str, now: datetime) -> bool:
        """Whether M7's condition holds at ``now``: high for ``high_for`` without a break, with a
        present reading, whether or not the notification was sent already."""
        room = self.rooms.get(room_id)
        return (
            room is not None
            and room.risk is not None
            and room.level is Level.HIGH
            and room.high_since is not None
            and now >= room.high_since + self.config.high_for
        )

    def to_dict(self) -> dict[str, Any]:
        """What the state file keeps (M12). The present risk is not kept: it is read again."""
        return {
            "switch": self.switch_on,
            "temperature": self.protection_temperature,
            "rooms": {
                room_id: {
                    "level": room.level.value if room.level is not None else None,
                    "known_at": _step_down(room.known_at).isoformat() if room.known_at else None,
                    "high_since": room.high_since.isoformat() if room.high_since else None,
                    "alerted": room.alerted,
                    "text": room.text,
                    **({} if room.title is None else {"title": room.title}),
                    "needs_protection": room.needs_protection,
                }
                for room_id, room in self.rooms.items()
            },
        }

    def restore(self, data: object, now: datetime) -> None:
        """Take what the state file kept, for the rooms that still take part.

        Anything that cannot be read is left out, a value at a time, so a damaged file loses a
        room's level rather than stopping the heating. The time of the last reading and since
        when the level has been high are starts: one ahead of ``now`` was stored by a clock that
        was ahead and counts as now (``restored_start``, issue #188), so that it neither keeps a
        level held nor holds the notification and the protection back by as long as it is ahead.
        The guard stores no end: its deadlines follow from these two starts.
        """
        if not isinstance(data, Mapping):
            return
        if isinstance(data.get("switch"), bool):
            self.switch_on = data["switch"]
        # Kept as stored; fitted to what the thermostats accept once they have reported (work
        # package 48). Outside -50 to 100 °C the default stays (issue #133).
        temperature = restored(data.get("temperature"), "the mould protection temperature")
        if temperature is not None:
            self.protection_temperature = temperature
        rooms = data.get("rooms")
        for room_id, raw in (rooms if isinstance(rooms, Mapping) else {}).items():
            room = self.rooms.get(room_id)
            if room is None or not isinstance(raw, Mapping):
                continue
            try:
                room.level = Level(raw["level"]) if raw.get("level") is not None else None
            except ValueError:
                room.level = None
            name = f"room {room_id}"
            known_at = _datetime(raw.get("known_at"))
            room.known_at = (
                None
                if known_at is None
                else restored_start(known_at, now, f"{name}: the last humidity reading")
            )
            high_since = _datetime(raw.get("high_since")) if room.level is Level.HIGH else None
            room.high_since = (
                None
                if high_since is None
                else restored_start(high_since, now, f"{name}: since when the mould risk is high")
            )
            room.alerted = raw.get("alerted") is True
            text = raw.get("text")
            room.text = text if isinstance(text, str) and room.alerted else None
            title = raw.get("title")
            room.title = title if isinstance(title, str) and room.alerted else None
            room.needs_protection = (
                room.heated and raw.get("needs_protection") is True
            ) and room.level in (
                Level.HIGH,
                Level.ELEVATED,
            )

    def started(self, now: datetime) -> None:
        """Home Assistant has finished starting (M8): each notification shown before the stop
        that is not over is shown again, in the UI only; a level no longer held is forgotten."""
        for room_id, room in self.rooms.items():
            self._lapse(room, now)
            if room.alerted and room.text is not None:
                title = room.title if room.title is not None else str(TITLE)
                self._outbox.append(Message(room_key(room_id), title, room.text, copy=False))

    # --- The readings (M2 to M6) -------------------------------------------------------------

    def _lapse(self, room: RoomGuard, now: datetime) -> None:
        """M6, M9: without a reading for ``hold`` after the last one, nothing is known any more."""
        if room.risk is None and (room.known_at is None or now >= room.known_at + self.hold):
            room.level = None
            room.high_since = None
            room.needs_protection = False

    def observe(self, room_id: str, risk: Risk | None, now: datetime) -> None:
        """A room's risk at an evaluation, None while its readings are not known."""
        room = self.rooms.get(room_id)
        if room is None:
            return
        room.risk = risk
        if risk is None:
            self._lapse(room, now)
            return
        room.level = level_of(risk.surface_humidity, room.level)
        room.known_at = now
        if room.level is Level.HIGH:
            if room.high_since is None:
                room.high_since = now
            if room.heated and now >= room.high_since + self.config.high_for:
                room.needs_protection = True
            return
        room.high_since = None
        if room.level is Level.LOW:
            room.needs_protection = False
        if room.alerted:
            room.alerted = False
            room.text = room.title = None
            self._outbox.append(Message(room_key(room_id), TITLE, self._over(room, risk)))

    def shown(self, room_id: str) -> tuple[str, dict[str, Any]] | None:
        """``sensor.cave_<room>_mould_risk``: its state and attributes, None while unavailable."""
        room = self.rooms.get(room_id)
        if room is None or room.risk is None or room.level is None:
            return None
        risk = room.risk
        return room.level.value, {
            "dew_point": round(risk.dew_point, 1),
            "surface_humidity": round(risk.surface_humidity, 1),
            "surface_temperature": round(risk.surface_temperature, 1),
            "temperature": risk.temperature,
            "humidity": risk.humidity,
            "outdoor": round(risk.outdoor, 1),
            "outdoor_assumed": risk.outdoor_assumed,
            "high_since": room.high_since.isoformat() if room.high_since else None,
            "protection": room.needs_protection,
        }

    # --- The protection (M9) -----------------------------------------------------------------

    def floor(self, room_id: str, now: datetime) -> float | None:
        """Row 4a's temperature for the room, or None while the protection does not apply: the
        switch is on and the room needs protection, from ``high_for`` of a level high until it is
        low, also for up to ``hold`` after its last reading while no reading is known."""
        room = self.rooms.get(room_id)
        if room is None or not self.switch_on or not room.needs_protection:
            return None
        if room.risk is None and (room.known_at is None or now >= room.known_at + self.hold):
            return None
        return self.protection_temperature

    def clock_stepped(self, step: ClockStep) -> None:
        """The clock was set back: no level is held and no notification waits longer for it."""
        for room in self.rooms.values():
            step.starts(room, "known_at", "high_since")

    # --- The notifications (M7, M8) ----------------------------------------------------------

    def step(self, now: datetime, *, warning: bool = False) -> list[Message]:
        """The notifications due: a room high for ``high_for`` with a present reading. Returns
        them, and the ones queued since the last step (over, removed, shown again). While a
        weather ``warning`` holds, a due one waits, since it asks to open a window, but for at
        most ``WARNING_HOLDS`` after it was first due (M13)."""
        for room_id, room in self.rooms.items():
            if (
                room.alerted
                or room.risk is None
                or room.level is not Level.HIGH
                or room.high_since is None
                or now < room.high_since + self.config.high_for
                or (warning and now < room.high_since + self.config.high_for + WARNING_HOLDS)
            ):
                continue
            room.alerted = True
            language = self.language()
            damp = self.no_airing(room_id)
            text = self._high(room, room.risk, now - room.high_since, damp=damp)
            room.text = written(text, language)
            title = written(TITLE, language)
            room.title = None if title == TITLE else title
            self._outbox.append(
                Message(
                    room_key(room_id),
                    title,
                    room.text,
                    buttons=(open_room(room_id, heated=room.heated),),
                )
            )
        return self._drain()

    def next_deadline(self, now: datetime) -> datetime | None:
        """When a notification or the need of protection falls due, or a level held without a
        reading lapses."""
        moments: list[datetime] = []
        for room in self.rooms.values():
            if (
                room.level is Level.HIGH
                and room.high_since is not None
                and not (room.alerted and room.needs_protection)
            ):
                due = room.high_since + self.config.high_for
                moments += [due, due + WARNING_HOLDS]
            if room.risk is None and room.known_at is not None and room.level is not None:
                moments.append(room.known_at + self.hold)
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    # --- The texts (M7) ----------------------------------------------------------------------

    @staticmethod
    def _outside(risk: Risk) -> str:
        key = "outside_assumed" if risk.outdoor_assumed else "outside_read"
        return say(key, temperature=_celsius(risk.outdoor))

    def _high(self, room: RoomGuard, risk: Risk, lasted: timedelta, *, damp: str | None) -> str:
        warmth = _celsius(self.protection_temperature)
        if not room.heated:
            key = "mould_unheated"
        elif self.switch_on:
            key = "mould_protecting"
        else:
            key = "mould_heat"
        if damp:
            key = f"{key}_{damp}"
        return say(
            "mould_high",
            name=room.name,
            duration=_duration(lasted),
            surface=_percent(risk.surface_humidity),
            temperature=_celsius(risk.temperature),
            humidity=_percent(risk.humidity),
            dew_point=_celsius(risk.dew_point),
            outside=self._outside(risk),
            what=say(key, advice=ADVICE, warmth=warmth),
        )

    @staticmethod
    def _over(room: RoomGuard, risk: Risk) -> str:
        return say("mould_over", name=room.name, surface=_percent(risk.surface_humidity))

    def _drain(self) -> list[Message]:
        messages, self._outbox = self._outbox, []
        return messages
