"""The home whose days ``test_record.py`` records: every block of ``heating.yaml``, five rooms, two
phones, a router and two calendars, played from a cold Sunday in January to a hot day in July.

Every name, reading and date is invented, in 2030, in Europe/Berlin; the 6th of January is a
Sunday. The rooms warm and cool by a simple rule (``PlayedHome._weather``), so that a
warm-up is one.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import count
from types import SimpleNamespace
from typing import Any, Final
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.calendar import CalendarEvent
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import event
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.setup import async_setup_component
from homeassistant.util.async_ import get_scheduled_timer_handles
from pytest_homeassistant import common
from pytest_homeassistant.common import MockModule, MockPlatform, mock_integration, mock_platform

from custom_components.cave_heating import guest_devices
from custom_components.cave_heating.builtin_features import BOOK_KEY
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.language import SETTING
from custom_components.cave_heating.preheat import Basis, PreheatConfig, RoomSetup
from custom_components.cave_heating.radiator_check import Line
from custom_components.cave_heating.runtime import PHONE_ACTION_EVENT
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
from tests.cave_heating.record_files import WIDTH, Record, refusal, wrapped
from tests.cave_heating.test_guest_devices_ha import Router
from tests.cave_heating.test_holiday_ha import FakeCalendar

ZONE: Final = ZoneInfo("Europe/Berlin")
MIN, HOUR, DAY = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
#: How often the sensors report and the rooms' temperatures move.
REPORTS: Final = 20 * MIN

PHONE_A, PHONE_B = "device_tracker.phone_a", "device_tracker.phone_b"
APP_A, APP_B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
OUTDOOR_T, OUTDOOR_H = "sensor.outdoor_temperature", "sensor.outdoor_humidity"
GUEST, IRON = "input_boolean.guest_mode", "switch.iron"
HOLIDAYS, PUBLIC = "calendar.holidays", "calendar.public_holidays"
DEN_WINDOW, BATH_WINDOW = "binary_sensor.den_window", "binary_sensor.bath_window"
STUDY_WINDOW = "binary_sensor.study_window_guessed_by_thermostat"
#: The rooms with a thermostat, warmest first. The hall has nothing but its thermostat.
HEATED: Final = ("den", "kitchen", "study", "hall")
SENSED: Final = ("den", "kitchen", "study", "cellar")
#: How much a room gains and loses in ``REPORTS``. The study's radiator is a weak one.
GAINS: Final = {"den": 0.7, "kitchen": 0.7, "study": 0.3, "hall": 0.7, "cellar": 0.0}
LOSS, LOSS_OPEN = 0.1, 0.8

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


def full(*, guess: bool = False) -> dict[str, Any]:
    """The applied file with every block. The guess from the room sensors evaluates every minute,
    so only the morning that needs it plays with it."""
    blocks = dict(BLOCKS)
    blocks["window_reminder"] = {**BLOCKS["window_reminder"], "guess": guess}
    return config(*rooms(), timing=TIMING, **blocks)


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
    "leaving_note": ("presence",),
    "radiator_check": ("preheat", "insights", "outdoor_temperature"),
    "summer_hints": ("outdoor_temperature",),
    "dry_air": ("mould", "outdoor_temperature"),
    "watched_rooms": ("summer_hints", "outdoor_temperature", "outdoor_humidity"),
}


def only(block: str, *, follow: bool = True) -> dict[str, Any]:
    """The same rooms with ``block`` and what it needs; ``follow``: whether they follow away."""
    applied = without_blocks()
    if not follow:
        for item in applied["rooms"]:
            item["follows_away"] = False
    return applied | {name: BLOCKS[name] for name in (*NEEDS.get(block, ()), block)}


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


#: What a press calls, for an entity that a call under way still holds.
_CALLED: Final = {
    "switch": ("async_turn_on", "async_turn_off"),
    "button": ("async_press",),
    "datetime": ("async_set_value",),
    "number": ("async_set_native_value",),
}


def leave_nothing_to_chance(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every run plays the same. Of the timers that are due, the test library fires those first
    that happen to stand first in the event loop's heap, and Home Assistant spreads its own over
    half a second by chance: here the earliest fires first, and of two for the same moment the one
    that was set first. The key of a phone's hash counts from one."""
    numbers, made, set_at = count(), count(1), hass.loop.call_at
    numbered: dict[int, int] = {}

    def call_at(when: float, *args: Any, **kwargs: Any) -> Any:
        handle = set_at(when, *args, **kwargs)
        numbered[id(handle)] = next(numbers)
        return handle

    def in_order(loop: Any) -> list[Any]:
        handles = get_scheduled_timer_handles(loop)
        return sorted(handles, key=lambda h: (round(h.when(), 3), numbered.get(id(h), -1)))

    monkeypatch.setattr(hass.loop, "call_at", call_at)
    monkeypatch.setattr(common, "get_scheduled_timer_handles", in_order)
    monkeypatch.setattr(event, "randint", lambda least, _most: least)
    secrets = SimpleNamespace(token_hex=lambda size: f"{next(made):0{2 * size}x}")
    monkeypatch.setattr(guest_devices, "secrets", secrets)


class PlayedHome:
    """Plays the home and tells the record what a person does."""

    def __init__(
        self,
        hass: HomeAssistant,
        home: FakeHome,
        freezer: FrozenDateTimeFactory,
        storage: dict[str, Any],
        record: Record,
    ) -> None:
        self.hass, self.home, self.freezer = hass, home, freezer
        self.storage, self.record = storage, record
        self.temperature = dict.fromkeys(GAINS, 17.5) | {"cellar": 14.0}
        self.humidity = dict.fromkeys(SENSED, "50")
        self.outdoor = ("2.0", "80")
        self.open: set[str] = set()
        self.thermostats: dict[str, FakeThermostat] = {}
        self.calendars: dict[str, FakeCalendar] = {}
        self.router: Router | None = None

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
        self.router = Router(self.hass, added=now - 30 * DAY)
        self.storage[STORAGE_KEY] = {
            "version": 1,
            "key": STORAGE_KEY,
            "data": {"preheat": _learnt(now)},
        }
        self.storage[BOOK_KEY] = {"version": 1, "key": BOOK_KEY, "data": _book(now)}
        self._weather()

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

    async def restart(self, moment: datetime, language: str) -> None:
        """Home Assistant was stopped until ``moment`` and speaks ``language`` from then on."""
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        assert await self.hass.config_entries.async_unload(entry.entry_id)
        await self.home.settle()
        self.hass.set_state(CoreState.starting)
        self.freezer.move_to(moment)
        common.async_fire_time_changed_exact(self.hass)  # what was due meanwhile, in its order
        self.hass.config.language = {"Deutsch": "de", "English": "en"}[language]
        self.home.set(SETTING, language)
        self._weather()
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.home.advance(self.freezer, MIN)
        await self.has_started()

    async def reload(self, what: str, applied: dict[str, Any]) -> None:
        self.record.event(f"reload: {what}")
        await self.home.reload(applied)

    # --- Time -----------------------------------------------------------------------------------

    async def until(self, moment: datetime) -> None:
        """Play on to ``moment``; the sensors report on the way and at its end."""
        while (now := self.home.now()) < moment:
            await self.home.advance(self.freezer, min(REPORTS, moment - now))
            self._weather()
            await self.home.settle()

    async def pause(self, minutes: int) -> None:
        await self.home.advance(self.freezer, timedelta(minutes=minutes))

    def _weather(self) -> None:
        """Every room warms while its thermostat asks for more than it has, and cools else."""
        self.home.set(OUTDOOR_T, self.outdoor[0], unit_of_measurement="°C")
        self.home.set(OUTDOOR_H, self.outdoor[1], unit_of_measurement="%")
        for name, trv in self.thermostats.items():
            warmth = self.temperature[name]
            wanted = trv.target_temperature or 0.0
            if name in self.open:
                warmth -= LOSS_OPEN
            elif trv.hvac_mode == "heat" and wanted > warmth:
                warmth = min(warmth + GAINS[name], wanted)
            elif warmth > float(self.outdoor[0]):
                warmth -= LOSS
            self.temperature[name] = round(max(warmth, 12.0), 1)
            trv.report(current=round(self.temperature[name] * 2) / 2 + 0.5)
        for name in SENSED:
            self.home.set(
                f"sensor.{name}_temperature",
                f"{self.temperature[name]:.1f}",
                unit_of_measurement="°C",
                device_class="temperature",
            )
            self.home.set(
                f"sensor.{name}_humidity",
                self.humidity[name],
                unit_of_measurement="%",
                device_class="humidity",
            )

    # --- What people and things do --------------------------------------------------------------

    async def note(self, moment: str, *, kept: bool = False, download: bool = False) -> None:
        """A moment of the record: what the home shows, and what it keeps and gives away. A
        download is compared with the state file, which is written a few seconds later."""
        await self.home.settle()
        if download:
            await self.home.advance(self.freezer, timedelta(seconds=10))
        self.record.moment(moment, kept=kept or download)
        if download:
            await self.record.note_download()

    async def set(self, *entities: str, to: str) -> None:
        """The state of a phone, a contact or a helper changes."""
        self.record.event(f"{', '.join(entities)}: {to}")
        for entity in entities:
            self.home.set(entity, to)
        await self.home.settle()

    async def press(self, entity: str, service: str, **data: Any) -> str | None:
        """A person does something to an entity of the heating; a refusal is recorded, and its
        key given back."""
        shown = "".join(f" {value}" for value in data.values())
        self.record.event(f"press: {entity} {service}{shown}")
        with self.record.refusals() as refused:
            await self.hass.services.async_call(
                entity.partition(".")[0], service, {"entity_id": entity, **data}, blocking=True
            )
        await self.home.settle()
        return refused[0] if refused else None

    async def flip(self, entity: str) -> None:
        """A switch, turned the other way."""
        on = self.home.state(entity).state == "on"
        await self.press(entity, "turn_off" if on else "turn_on")

    async def flip_room(self, name: str) -> None:
        """A room is set to another temperature than it has."""
        entity = f"climate.cave_{name}"
        other = 22.0 if self.home.state(entity).attributes["temperature"] != 22.0 else 18.0
        await self.press(entity, "set_temperature", temperature=other)

    async def phone_button(self, title: str) -> None:
        """The button ``title`` of the newest message that has one is pressed on the phone."""
        action = self.record.button(title)
        self.record.event(f'the phone\'s button "{title}"')
        self.hass.bus.async_fire(PHONE_ACTION_EVENT, {"action": action})
        await self.home.settle()

    async def window(self, name: str, contact: str | None, *, opened: bool) -> None:
        """A window; its room gets colder. ``contact`` says so, or nothing does."""
        (self.open.add if opened else self.open.discard)(name)
        if contact is not None:
            await self.set(contact, to="on" if opened else "off")
        else:
            self.record.event(f"the window of {name} is {'opened' if opened else 'closed'}")

    async def new_phone(self, address: str, name: str) -> None:
        """The router lists a phone it did not know."""
        assert self.router is not None
        self.record.event(f"the router lists {name}")
        await self.router.lists(address, name)

    def event(self, calendar: str, start: datetime, end: datetime, summary: str) -> None:
        self.record.event(f'{calendar}: "{summary}"')
        self.calendars[calendar].change(CalendarEvent(start=start, end=end, summary=summary))

    def held(self, *entities: str) -> list[Any]:
        """The objects of these entities, as a call that is under way holds them."""
        found = [
            self.hass.data[DATA_INSTANCES][e.partition(".")[0]].get_entity(e) for e in entities
        ]
        assert None not in found
        return found

    async def press_held(self, held: list[Any]) -> None:
        """What comes of a press that reaches an entity whose block was just taken out: every
        outcome once, with the presses that had it."""
        values = {"datetime": [self.home.now()], "number": [15.0]}
        outcomes: dict[str, dict[str, str]] = {}
        for entity in held:
            domain = entity.entity_id.partition(".")[0]
            for method in _CALLED[domain]:
                outcome = "nothing happens"
                try:
                    await getattr(entity, method)(*values.get(domain, []))
                except HomeAssistantError as err:
                    outcome = "\n".join(refusal(err))
                pressed = outcomes.setdefault(outcome, {})
                before = pressed.get(entity.entity_id, entity.entity_id)
                pressed[entity.entity_id] = f"{before} {method.removeprefix('async_')}"
        for outcome, pressed in outcomes.items():
            lines = wrapped("late presses: ", [*pressed.values()], ",", WIDTH - 9)
            self.record.event(*(line.strip() for line in lines), f"-> {outcome}")

    def registry_name(self, entity: str, name: str | None) -> None:
        """The person gives an entity a name of their own."""
        self.record.event(f'{entity} is called "{name}" from now on')
        er.async_get(self.hass).async_update_entity(entity, name=name)
