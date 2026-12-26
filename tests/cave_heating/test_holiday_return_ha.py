"""The return from a holiday in Home Assistant (work package 107; H3, H8 and H10 of concept section
5.11): each room is at its own comfort temperature by the end, and the warm-up begins earlier than
its lead when a room needs longer by what the pre-heat has learnt.

The rooms are simulated here: each keeps the temperature its room sensor shows, and warms by a
kelvin in ``RATE`` minutes while its fake thermostat's target is above it. The state file they
start from holds what they have learnt of that. Every date is synthetic, in 2030.
"""

from __future__ import annotations

import traceback
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY, STORAGE_VERSION
from custom_components.cave_heating.preheat import Basis, Doubt, Preheat, RoomSetup
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.preheat_helpers import Learnt, learnt_state

ZONE = ZoneInfo("Europe/Berlin")
MIN, HOUR = timedelta(minutes=1), timedelta(hours=1)
STEP = 10 * MIN
START = datetime(2030, 1, 9, 12, 0, tzinfo=ZONE)
END = datetime(2030, 1, 11, 15, 0, tzinfo=ZONE)
LEAD_FROM = END - 7 * HOUR
T0 = END - 14 * HOUR  # within the holiday, before any warm-up may begin
RATE = 60.0  # minutes a kelvin, learnt and simulated
COLD = 12.0
# From 12 to 20.8 °C at that rate, with 15 minutes of dead time and 10 of margin: 553 minutes, in
# steps of 5.
NEEDED = timedelta(minutes=555)
ROOMS = {"living_room": 21.0, "bedroom": 18.0}  # each with its own comfort temperature
PHONE = "device_tracker.phone"
SENSOR = "sensor.cave_holiday"
TOLD = "The warm-up has begun."


def thermostat(room_id: str) -> str:
    return f"climate.{room_id}_trv"


def sensor(room_id: str) -> str:
    return f"sensor.{room_id}_temperature"


def heating(
    *, preheat: bool = True, holiday: bool = True, **rooms: dict[str, Any]
) -> dict[str, Any]:
    """Two rooms with their own sensors and schedules (off throughout), and the holiday."""
    blocks: dict[str, Any] = {}
    if preheat:
        blocks["preheat"] = {}
    if holiday:
        blocks["holiday"] = {}
    return config(
        *[
            room(
                room_id,
                thermostat(room_id),
                temperature_sensor=sensor(room_id),
                schedule=f"schedule.{room_id}",
                comfort_temperature=comfort,
                **rooms.get(room_id, {}),
            )
            for room_id, comfort in ROOMS.items()
        ],
        presence=PHONE,
        away_delay="00:10:00",
        timing={"debounce": 0},
        **blocks,
    )


class Flat:
    """The two rooms, their thermostats and what was told."""

    def __init__(self, hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
        self.hass, self.home, self.freezer = hass, home, freezer
        self.air = dict.fromkeys(ROOMS, COLD)
        self.thermostats: dict[str, FakeThermostat] = {}
        self.lost: set[str] = set()  # rooms whose room sensor is unavailable
        # How far below its target a room stays, its thermostat reading the radiator's warmth.
        self.short: dict[str, float] = {}
        self.told: list[str] = []

    def stored(self, *, learnt: bool = True, **holiday: Any) -> dict[str, Any]:
        """The state file: what the rooms have learnt, with the pre-heat's switch off, and the
        holiday from START to END, as the release before this one wrote it."""
        rooms = {
            room_id: Learnt(
                RoomSetup(room_id, Basis.ROOM_SENSOR, True, (sensor(room_id), thermostat(room_id))),
                [RATE] * (8 if learnt else 7),
            )
            for room_id in ROOMS
        }
        return {
            "version": STORAGE_VERSION,
            "minor_version": 1,
            "key": STORAGE_KEY,
            "data": {
                "preheat": learnt_state(rooms, dt_util.utcnow(), ZONE, switch=False),
                "holiday": {
                    "temperature": COLD,
                    "warmup": True,
                    "warmup_temperature": 26.0,
                    "warmup_lead": 25200.0,
                    "armed": True,
                    "start": START.isoformat(),
                    "end": END.isoformat(),
                    "calendar": None,
                    "title": None,
                    "spans": [],
                    "done": [],
                    "told": [],
                    **holiday,
                },
            },
        }

    async def start(self, cfg: dict[str, Any] | None = None) -> None:
        async def notify(call: ServiceCall) -> None:
            if call.data["notification_id"] == "cave_heating_holiday":
                self.told.append(call.data["message"])

        self.hass.services.async_register("script", "cave_notify", notify)
        self.home.set(PHONE, "not_home")
        for room_id in ROOMS:
            self.home.set(f"schedule.{room_id}", "off")
            self.thermostats[room_id] = await self.home.thermostat(
                thermostat(room_id), target=COLD, current=COLD
            )
        self.report()
        await self.home.start(heating() if cfg is None else cfg)

    def report(self) -> None:
        for room_id, value in self.air.items():
            state = "unavailable" if room_id in self.lost else f"{value:.2f}"
            self.home.set(
                sensor(room_id),
                state,
                unit_of_measurement="°C",
                step=dt_util.utcnow().isoformat(),
            )

    def target(self, room_id: str) -> float:
        return float(self.home.state(thermostat(room_id)).attributes["temperature"])

    async def until(self, moment: datetime) -> None:
        """To ``moment``, in steps of ten minutes, the rooms warming as their thermostats ask."""
        while (left := moment - dt_util.utcnow()) > timedelta(0):
            step = min(left, STEP)
            before = {room_id: self.target(room_id) for room_id in ROOMS}
            await self.home.advance(self.freezer, step)
            for room_id, target in before.items():
                reached = target - self.short.get(room_id, 0.0)
                if reached > self.air[room_id]:
                    self.air[room_id] = min(reached, self.air[room_id] + step / MIN / RATE)
            self.report()
            await self.home.settle()

    async def restart(self) -> None:
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        assert await self.hass.config_entries.async_unload(entry.entry_id)
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.home.settle()

    def phase(self) -> str:
        return str(self.home.state(SENSOR).state)

    def reasons(self) -> set[str]:
        return {
            str(self.home.state(f"climate.cave_{room_id}").attributes["reason"])
            for room_id in ROOMS
        }


@pytest.fixture
async def flat(hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> Flat:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)
    return Flat(hass, home, freezer)


async def test_cold_rooms_begin_earlier_and_are_at_their_comfort_by_the_end(
    flat: Flat, hass_storage: dict[str, Any]
) -> None:
    """The living room needs 9 h 15 min, the bedroom 6 h 15 min: the home begins together at the
    earlier. The pre-heat's own switch is off. No thermostat is sent more than its room's
    comfort temperature, from a state file that still holds the 26 °C of the release before."""
    hass_storage[STORAGE_KEY] = flat.stored()
    await flat.start()
    shown = flat.home.state(SENSOR).attributes
    assert dt_util.parse_datetime(shown["warmup_from"]) == LEAD_FROM, "at the latest"
    await flat.until(END - NEEDED - MIN)
    assert (flat.phase(), flat.reasons(), flat.told) == ("holiday", {"holiday"}, [])
    await flat.until(END - NEEDED)
    assert (flat.phase(), flat.reasons(), flat.told) == ("warmup", {"warmup"}, [TOLD])
    shown = flat.home.state(SENSOR).attributes
    assert dt_util.parse_datetime(shown["warmup_from"]) == END - NEEDED
    await flat.until(END)
    for room_id, comfort in ROOMS.items():
        assert flat.air[room_id] >= comfort - 0.2, room_id
        sent = [data["temperature"] for _name, data in flat.thermostats[room_id].commands]
        assert max(sent) == comfort, room_id
    assert flat.told == [TOLD]


@pytest.mark.parametrize("why", ["warm", "no preheat", "still learning"])
async def test_otherwise_the_warmup_begins_exactly_at_the_lead(
    flat: Flat, hass_storage: dict[str, Any], why: str
) -> None:
    if why == "warm":
        flat.air = {"living_room": 18.0, "bedroom": 16.0}
    hass_storage[STORAGE_KEY] = flat.stored(learnt=why != "still learning")
    await flat.start(heating(preheat=why != "no preheat"))
    await flat.until(LEAD_FROM - MIN)
    assert (flat.phase(), flat.told) == ("holiday", [])
    await flat.until(LEAD_FROM)
    assert (flat.phase(), flat.told) == ("warmup", [TOLD])


async def test_begun_early_it_stays_begun_whatever_happens(
    flat: Flat, hass_storage: dict[str, Any]
) -> None:
    """The rooms warm, their sensors drop out, their models become doubtful, and Home Assistant
    restarts: from then on nobody asks for more than the lead, and the warm-up runs on."""
    hass_storage[STORAGE_KEY] = flat.stored()
    await flat.start()
    begins = END - NEEDED
    await flat.until(begins)
    assert flat.phase() == "warmup"
    flat.air = {"living_room": 20.0, "bedroom": 18.0}
    await flat.until(begins + 10 * MIN)
    assert (flat.phase(), flat.reasons()) == ("warmup", {"warmup"})
    flat.air = dict.fromkeys(ROOMS, COLD)
    flat.lost = set(ROOMS)
    await flat.until(begins + 20 * MIN)
    assert (flat.phase(), flat.reasons()) == ("warmup", {"warmup"})
    for learnt in flat.home.runtime().preheat.rooms.values():
        learnt.doubt = Doubt.SCATTER
    await flat.until(begins + 30 * MIN)
    assert (flat.phase(), flat.reasons()) == ("warmup", {"warmup"})
    await flat.restart()
    assert (flat.phase(), flat.reasons()) == ("warmup", {"warmup"})
    await flat.until(LEAD_FROM - MIN)
    assert (flat.phase(), flat.reasons()) == ("warmup", {"warmup"})
    assert all(flat.target(room_id) == comfort for room_id, comfort in ROOMS.items())
    assert flat.told == [TOLD]


async def test_a_beginning_missed_while_stopped_is_caught_up_at_once(
    flat: Flat, hass_storage: dict[str, Any]
) -> None:
    hass_storage[STORAGE_KEY] = flat.stored()
    await flat.start()
    await flat.until(END - NEEDED - HOUR)
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    flat.freezer.tick(90 * MIN)
    flat.report()
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.advance(flat.freezer, timedelta(seconds=5))
    assert (flat.phase(), flat.reasons(), flat.told) == ("warmup", {"warmup"}, [TOLD])


@pytest.mark.parametrize("why", ["follows_away", "room_off", "home_off"])
async def test_a_room_the_warmup_does_not_heat_asks_for_nothing_earlier(
    flat: Flat, hass_storage: dict[str, Any], why: str
) -> None:
    """The cold living room is out of the holiday and as cold by its own eco temperature, switched
    off, or in a home whose mode is off; the bedroom is warm. Back in the holiday, the living room
    asks at once."""
    flat.air["bedroom"] = 17.0
    hass_storage[STORAGE_KEY] = flat.stored()
    living: dict[str, Any] = {}
    if why == "follows_away":
        living = {"follows_away": False, "eco_temperature": COLD}
    await flat.start(heating(living_room=living))
    services = flat.hass.services
    climate, mode = "climate.cave_living_room", "select.cave_home_mode"
    if why == "room_off":
        await services.async_call(
            "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "off"}, blocking=True
        )
    if why == "home_off":
        await services.async_call(
            "select", "select_option", {"entity_id": mode, "option": "off"}, blocking=True
        )
    await flat.until(LEAD_FROM - HOUR)
    assert (flat.phase(), flat.told) == ("holiday", [])
    assert flat.air["living_room"] == COLD
    if why == "room_off":
        await services.async_call(
            "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "heat"}, blocking=True
        )
    if why == "home_off":
        await services.async_call(
            "select", "select_option", {"entity_id": mode, "option": "auto"}, blocking=True
        )
    await flat.until(LEAD_FROM - 50 * MIN)
    assert flat.phase() == ("holiday" if why == "follows_away" else "warmup")


@pytest.mark.parametrize("learnt", [2.0, None])
async def test_the_warmup_corrects_a_room_held_below_its_comfort(
    flat: Flat, hass_storage: dict[str, Any], learnt: float | None
) -> None:
    """The living room stays 2 K below what its thermostat is sent. What its sensor correction
    was before the holiday is sent at once with the warm-up; forgotten meanwhile, it is learnt
    in the warm-up, as in any comfort period: by at most 0.5 K a step, at most 3 K."""
    flat.short["living_room"] = 2.0
    hass_storage[STORAGE_KEY] = stored = flat.stored(learnt=False)
    correction = {"offset": 0.0, "hand_until": None, "checked": dt_util.utcnow().isoformat()}
    stored["data"]["rooms"] = {
        "living_room": {"sensor_correction": correction | {"before_setback": learnt}}
    }
    await flat.start(heating(living_room={"sensor_correction": True}))
    await flat.until(LEAD_FROM - MIN)
    assert flat.phase() == "holiday"
    # So that the room is near its comfort temperature, and only the correction is missing.
    flat.air["living_room"] = 18.5
    commands = flat.thermostats["living_room"].commands
    commands.clear()
    await flat.until(LEAD_FROM + MIN)
    assert (flat.phase(), flat.target("living_room")) == ("warmup", 21.0 + (learnt or 0.0))
    await flat.until(END)
    assert flat.reasons() == {"warmup"}
    assert flat.air["living_room"] == pytest.approx(21.0, abs=0.3)
    assert flat.home.state("climate.cave_living_room").attributes["temperature"] == 21.0
    sent = [data["temperature"] for _name, data in commands if "temperature" in data]
    assert max(sent) <= 24.0
    assert all(abs(after - before) <= 0.5 for before, after in pairwise(sent))


async def test_a_reckoning_that_fails_leaves_the_lead(
    flat: Flat,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A fault in the pre-heat neither stops the holiday nor begins its warm-up early."""

    def broken(*_args: Any) -> datetime:
        raise RuntimeError("the model is broken")

    monkeypatch.setattr(Preheat, "begins_for", broken)
    hass_storage[STORAGE_KEY] = flat.stored()
    await flat.start()
    await flat.until(LEAD_FROM - MIN)
    assert flat.phase() == "holiday"
    await flat.until(LEAD_FROM)
    assert (flat.phase(), flat.reasons(), flat.told) == ("warmup", {"warmup"}, [TOLD])
    # The log and the diagnostics say what failed, and nothing of a holiday.
    failing = flat.home.runtime().diagnostics()["failing"]
    logged = [record for record in caplog.records if "the pre-heat" in record.getMessage()]
    assert [name for name in failing if "living_room" in name]
    assert logged
    frames = [
        f"{frame.name} {frame.line}"
        for record in logged
        for frame in traceback.extract_tb(record.exc_info[2] if record.exc_info else None)
        if frame.filename != __file__
    ]
    assert frames
    for text in (*failing, *(record.getMessage() for record in logged), *frames):
        assert "holiday" not in text.lower()
        assert "warm-up for the return" not in text.lower()


@pytest.mark.parametrize("holiday", [True, False])
async def test_the_number_that_was_removed_leaves_no_entity_behind(
    flat: Flat, hass_storage: dict[str, Any], holiday: bool
) -> None:
    """An installed home has it in its registry and its value in the state file."""
    registry = er.async_get(flat.hass)
    old = "number.cave_holiday_warmup_temperature"
    hass_storage[STORAGE_KEY] = flat.stored()
    await flat.start(heating(holiday=holiday))
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    registry.async_get_or_create(
        "number",
        DOMAIN,
        "home_holiday_warmup_temperature",
        suggested_object_id="cave_holiday_warmup_temperature",
        config_entry=entry,
    )
    assert registry.async_get(old) is not None
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    assert registry.async_get(old) is None
    assert flat.hass.states.get(old) is None
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    assert "warmup_temperature" not in str(hass_storage[STORAGE_KEY])
