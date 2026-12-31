"""The home of ``test_record.py``: every block of ``heating.yaml``, four heated rooms and a cellar,
two phones, a router and two calendars, on a cold night in January.

Every name, reading and date is invented, in 2030, in Europe/Berlin; the 6th of January is a
Sunday.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Final
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEvent
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockModule, MockPlatform, mock_integration, mock_platform

from custom_components.cave_heating.builtin_features import BOOK_KEY
from custom_components.cave_heating.const import STORAGE_KEY
from custom_components.cave_heating.language import SETTING
from custom_components.cave_heating.preheat import Basis, PreheatConfig, RoomSetup
from custom_components.cave_heating.radiator_check import Line
from tests.cave_heating.fakes import (
    FRITZ,
    FakeHome,
    FakeNumber,
    FakeSelect,
    FakeThermostat,
    config,
    room,
)
from tests.cave_heating.preheat_helpers import Learnt, learnt_state
from tests.cave_heating.test_guest_devices_ha import Router
from tests.cave_heating.test_holiday_ha import FakeCalendar

ZONE: Final = ZoneInfo("Europe/Berlin")
MIN, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
#: How often the sensors report.
REPORTS: Final = 20 * MIN

PHONE_A, PHONE_B = "device_tracker.phone_a", "device_tracker.phone_b"
APP_A, APP_B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
OUTDOOR_T, OUTDOOR_H = "sensor.outdoor_temperature", "sensor.outdoor_humidity"
GUEST, IRON = "input_boolean.guest_mode", "switch.iron"
HOLIDAYS, PUBLIC = "calendar.holidays", "calendar.public_holidays"
DEN_WINDOW, BATH_WINDOW = "binary_sensor.den_window", "binary_sensor.bath_window"
STUDY_WINDOW = "binary_sensor.study_window_guessed_by_thermostat"
#: The rooms with a thermostat. The hall has nothing but it.
HEATED: Final = ("den", "kitchen", "study", "hall")
SENSED: Final = ("den", "kitchen", "study", "cellar")
#: Every room, the one with nothing but a window as well.
ROOMS: Final = (*HEATED, "cellar", "bath")
WORKDAY: Final = [("06:30:00", "08:00:00"), ("16:00:00", "22:00:00")]
WEEKEND: Final = [("09:00:00", "22:00:00")]


def at(month: int, day: int, clock: str) -> datetime:
    """A time of a day of 2030."""
    hour, minute = clock.split(":")
    return datetime(2030, month, day, int(hour), int(minute), tzinfo=ZONE)


#: What the file has beside ``version``, ``defaults``, ``timing`` and ``rooms``.
BLOCKS: Final[dict[str, Any]] = {
    "presence": [PHONE_A, PHONE_B],
    "away_delay": "00:10:00",
    "heat_while_away": "17:00-22:00",
    "away_temperature": 16.0,
    "outdoor_temperature": OUTDOOR_T,
    "outdoor_humidity": OUTDOOR_H,
    "summer": {"summer_days": 1, "heating_days": 1, "min_coverage": 0.5},
    "insights": {},
    "preheat": {"min_samples": 3},
    "window_reminder": {
        "repeats": 1,
        "detection": True,
        "guess": True,
        "other_rooms": [{"id": "bath", "name": "Bath", "windows": [BATH_WINDOW]}],
    },
    "holiday": {"calendar": HOLIDAYS, "title": "Holiday"},
    "mould": {"high_for": "01:00:00"},
    "airing_reminder": {"recipients": [APP_A, APP_B]},
    "leaving_note": {"also": [{"entity": IRON, "name": "Iron"}], "recipients": [APP_A]},
    "guest_mode": {
        "entity": GUEST,
        "remind_after": 1,
        "ask_new_devices": True,
        "recipients": [APP_B],
    },
    "days_off": {"public_holidays": PUBLIC},
    "radiator_check": {"recipients": [APP_A]},
    "summer_hints": {"recipients": [APP_A]},
    "dry_air": {"days": 2, "recipients": [APP_B]},
    "watched_rooms": [
        {
            "id": "cellar",
            "name": "Cellar",
            "temperature_sensor": "sensor.cellar_temperature",
            "humidity_sensor": "sensor.cellar_humidity",
            "damp_in_summer": True,
        }
    ],
}


def rooms() -> list[dict[str, Any]]:
    """Four heated rooms, each with something the others lack."""
    return [
        room(
            "den",
            "climate.den_trv",
            temperature_sensor="sensor.den_temperature",
            humidity_sensor="sensor.den_humidity",
            windows=[DEN_WINDOW],
            schedule="schedule.den",
            sensor_correction=True,
            full_warmup=True,
        ),
        room(
            "kitchen",
            {
                "entity": "climate.kitchen_trv",
                "external_temperature": "number.kitchen_trv_external",
                "settings": {"select.kitchen_trv_sensor": "remote"},
            },
            temperature_sensor="sensor.kitchen_temperature",
            humidity_sensor="sensor.kitchen_humidity",
            schedule="schedule.kitchen",
            eco_temperature=16.0,
        ),
        room(
            "study",
            "climate.study_trv",
            temperature_sensor="sensor.study_temperature",
            humidity_sensor="sensor.study_humidity",
            window_detection=[STUDY_WINDOW],
            schedule="schedule.study",
            guest_mode=False,
        ),
        room("hall", "climate.hall_trv", follows_away=False),
    ]


def full() -> dict[str, Any]:
    """The applied file with every block."""
    return config(*rooms(), timing=TIMING, **BLOCKS)


#: Fewer looks at a warm-up and fewer reports to the kitchen's thermostat than a real home has.
TIMING: Final = {
    "debounce": 0,
    "preheat_check": "00:15:00",
    "feed_max_interval": "06:00:00",
    "feed_threshold": 1.0,
}


_OF_BLOCKS: Final = {"window_detection", "guest_mode", "follows_away"}


def without_blocks() -> dict[str, Any]:
    """The same rooms and nothing else: what is a room's part of a block goes with it."""
    bare = [
        {key: value for key, value in item.items() if key not in _OF_BLOCKS} for item in rooms()
    ]
    return config(*bare, timing=TIMING)


#: What a block needs beside it in the file.
NEEDS: Final[dict[str, tuple[str, ...]]] = {
    "outdoor_humidity": ("outdoor_temperature",),
    "summer": ("outdoor_temperature",),
    "airing_reminder": ("mould", "outdoor_temperature", "outdoor_humidity"),
    "heat_while_away": ("presence",),
    "leaving_note": ("presence",),
    "radiator_check": ("preheat", "insights", "outdoor_temperature"),
    "summer_hints": ("outdoor_temperature",),
    "dry_air": ("mould", "outdoor_temperature"),
    "watched_rooms": ("summer_hints", "outdoor_temperature", "outdoor_humidity"),
}


def only(block: str) -> dict[str, Any]:
    """The same rooms with ``block`` and what it needs."""
    return without_blocks() | {name: BLOCKS[name] for name in (*NEEDS.get(block, ()), block)}


def _learnt(now: datetime) -> dict[str, Any]:
    """The den and the study have three warm-ups each, as many as the file asks for."""

    def setup(name: str, warm: bool) -> RoomSetup:
        sensor, trv = f"sensor.{name}_temperature", f"climate.{name}_trv"
        return RoomSetup(name.title(), Basis.ROOM_SENSOR, True, (sensor, trv), full_warmup=warm)

    learnt = {
        "den": Learnt(setup("den", True), (28.0, 30.0, 32.0)),
        "study": Learnt(setup("study", False), (50.0, 55.0, 60.0), told=False),
    }
    return learnt_state(learnt, now, ZONE, config=PreheatConfig(min_samples=3))


def _book(now: datetime) -> dict[str, Any]:
    """Nine healthy mornings of the study and four slow ones: its radiator is told as slow."""

    def line(days_ago: int, minutes: int, verdict: str) -> str:
        start = (now - days_ago * DAY).replace(hour=6, minute=30)
        factor = minutes / 30 if verdict else None
        stamp = int(start.timestamp())
        return Line(
            stamp, "r", 17.5, 1.0, minutes, False, 1.0, verdict=verdict, factor=factor
        ).pack()

    lines = [line(days, 30, "") for days in range(14, 6, -1)]
    lines += [line(6, 30, "n")] + [line(days, 70, "s") for days in range(5, 1, -1)]
    identity = ["sensor.study_temperature", "climate.study_trv"]
    radiator = {"study": {"identity": identity, "number": 0, "since": None, "lines": lines}}
    return {"rooms": {}, "days": {}, "radiator": radiator}


class PlayedHome:
    """The home, and what of it changes while the time goes by."""

    def __init__(
        self,
        hass: HomeAssistant,
        home: FakeHome,
        freezer: FrozenDateTimeFactory,
        storage: dict[str, Any],
    ) -> None:
        self.hass, self.home, self.freezer, self.storage = hass, home, freezer, storage
        self.thermostats: dict[str, FakeThermostat] = {}
        self.calendars: dict[str, FakeCalendar] = {}

    # --- Before the start -----------------------------------------------------------------------

    async def furnish(self) -> None:
        """Everything of the home that is not the heating's."""
        now = self.home.now()
        for name in HEATED:
            trv = FakeThermostat(
                f"climate.{name}_trv", target=17.5, current=18.0, unique_id=f"{name}-trv"
            )
            self.thermostats[name] = trv
            await self.home.add(trv, **({"integration": FRITZ} if name == "hall" else {}))
        await self.home.add(FakeNumber("number.kitchen_trv_external", 20.0))
        await self.home.add(FakeSelect("select.kitchen_trv_sensor", ["own", "remote"], "own"))
        week = dict.fromkeys(("monday", "tuesday", "wednesday", "thursday", "friday"), WORKDAY)
        week |= {"saturday": WEEKEND, "sunday": WEEKEND}
        helper = {
            day: [{"from": start, "to": end} for start, end in pairs] for day, pairs in week.items()
        }
        assert await async_setup_component(
            self.hass,
            "schedule",
            {"schedule": {name: {"name": name, **helper} for name in SENSED[:3]}},
        )
        await self._calendars()
        for entity in (PHONE_A, PHONE_B):
            self.home.set(entity, "home")
        for entity in (DEN_WINDOW, BATH_WINDOW, STUDY_WINDOW, GUEST, IRON):
            self.home.set(entity, "off")
        self.home.set(SETTING, "English")
        Router(self.hass, added=now - 30 * DAY)
        self.storage[STORAGE_KEY] = {
            "version": 1,
            "key": STORAGE_KEY,
            "data": {"preheat": _learnt(now)},
        }
        self.storage[BOOK_KEY] = {"version": 1, "key": BOOK_KEY, "data": _book(now)}
        self._report()

    async def _calendars(self) -> None:
        self.hass.config.components.add("http")
        self.hass.http = MagicMock()  # the calendar's views are not served
        for entity, name in ((HOLIDAYS, "Holidays"), (PUBLIC, "Public holidays")):
            calendar = FakeCalendar()
            calendar.entity_id, calendar._attr_name = entity, name
            self.calendars[entity] = calendar
        self.calendars[PUBLIC].events = [
            CalendarEvent(start=date(2030, 1, 8), end=date(2030, 1, 9), summary="A public holiday")
        ]
        mock_integration(self.hass, MockModule("fake_calendar"))

        async def setup(hass: HomeAssistant, _config: Any, add: Any, _info: Any = None) -> None:
            add(self.calendars.values())

        mock_platform(self.hass, "fake_calendar.calendar", MockPlatform(async_setup_platform=setup))
        assert await async_setup_component(
            self.hass, "calendar", {"calendar": [{"platform": "fake_calendar"}]}
        )

    # --- Starts and reloads ---------------------------------------------------------------------

    async def start(self, applied: dict[str, Any]) -> None:
        """Home Assistant starts with the heating and finishes a minute later."""
        self.hass.set_state(CoreState.starting)
        await self.home.start(applied)
        await self.home.advance(self.freezer, MIN)
        await self.has_started()

    async def has_started(self) -> None:
        self.hass.set_state(CoreState.running)
        self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await self.home.settle()

    # --- Time -----------------------------------------------------------------------------------

    async def until(self, moment: datetime) -> None:
        """Play on to ``moment``; the sensors report on the way and at its end."""
        while (now := self.home.now()) < moment:
            await self.home.advance(self.freezer, min(REPORTS, moment - now))
            self._report()
            await self.home.settle()

    def _report(self) -> None:
        """Every sensor and thermostat reports what it had, so that none is stale."""
        self.home.set(OUTDOOR_T, "2.0", unit_of_measurement="°C")
        self.home.set(OUTDOOR_H, "80", unit_of_measurement="%")
        for trv in self.thermostats.values():
            trv.report(current=18.0)
        for name in SENSED:
            for quantity, value, unit in (("temperature", "17.5", "°C"), ("humidity", "50", "%")):
                self.home.set(
                    f"sensor.{name}_{quantity}",
                    value,
                    unit_of_measurement=unit,
                    device_class=quantity,
                )

    async def set(self, *entities: str, to: str) -> None:
        """The state of a phone, a contact or a helper changes."""
        for entity in entities:
            self.home.set(entity, to)
        await self.home.settle()
