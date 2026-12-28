"""The summer hints in Home Assistant (concept section 5.15).

The rules themselves are tested in ``test_summer_hints.py``; here the controller runs them on
fake thermostats and plain states. Room A and Room B have thermostats and a room sensor, the
Cellar is watched and marked ``damp_in_summer``. A test starts at 00:05 on Sunday 11 July 2027 in
Europe/Berlin and lets that day pass at 22 °C outside, so that Monday counts as warm (E2), then
moves on to the moment it looks at.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import redacted
from custom_components.cave_heating.summer_hints import SummerHints
from tests.cave_dwd import rig as dwd
from tests.cave_heating.fakes import FakeHome, config, room

MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2027, 7, 11, 0, 5, tzinfo=ZONE)
TRV_A, TRV_B = "climate.room_a_heater", "climate.room_b_heater"
TEMPERATURE_A, TEMPERATURE_B = "sensor.room_a_temperature", "sensor.room_b_temperature"
HUMIDITY_A, CELLAR_T = "sensor.room_a_humidity", "sensor.cellar_temperature"
CELLAR_H, WINDOW_A = "sensor.cellar_humidity", "binary_sensor.room_a_window"
CELLAR_WINDOW = "binary_sensor.cellar_window"
OUTDOOR_T, OUTDOOR_H = "sensor.outdoor_temperature", "sensor.outdoor_humidity"
WEATHER = "weather.cave_outdoor"
PHONE = "device_tracker.phone"
SWITCH = "switch.cave_summer_hints"
DAMP = "binary_sensor.cave_cellar_airing_damp"
HINT_ID = "cave_heating_summer_windows"
DAMP_ID = "cave_heating_damp_cellar"
APP_A, APP_B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
UNIT = "climate.cave_cooling_room_a"
WARNINGS = "sensor.cave_weather_warnings"


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """The calls of ``script.cave_notify`` and ``script.cave_notify_clear``."""

    def __init__(self, hass: HomeAssistant, storage: dict[str, Any]) -> None:
        self.calls: list[dict[str, Any]] = []
        self.cleared: list[dict[str, Any]] = []
        self.stored: list[Any] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(dict(call.data))
            data = storage.get(STORAGE_KEY, {}).get("data", {})
            self.stored.append(dict(data.get("summer_hints") or {}))

        async def clear(call: ServiceCall) -> None:
            self.cleared.append(dict(call.data))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("script", "cave_notify_clear", clear)

    def of(self, key: str) -> list[dict[str, Any]]:
        return [data for data in self.calls if data.get("notification_id") == key]


@pytest.fixture
def notes(hass: HomeAssistant, hass_storage: dict[str, Any]) -> Notes:
    return Notes(hass, hass_storage)


def heating(*, hints: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    fields.setdefault("outdoor_temperature", OUTDOOR_T)
    fields.setdefault("outdoor_humidity", OUTDOOR_H)
    fields.setdefault("presence", [PHONE])
    fields.setdefault("away_delay", "00:10:00")
    fields.setdefault(
        "watched_rooms",
        [
            {
                "id": "cellar",
                "name": "Cellar",
                "temperature_sensor": CELLAR_T,
                "humidity_sensor": CELLAR_H,
                "damp_in_summer": True,
            }
        ],
    )
    fields.setdefault(
        "window_reminder",
        {
            "other_rooms": [{"id": "cellar", "name": "Cellar", "windows": [CELLAR_WINDOW]}],
            "on_leaving": False,
            "colder_than": 15.0,
        },
    )
    if hints is not False:
        fields["summer_hints"] = hints or {}
    return config(
        room(
            "room_a",
            TRV_A,
            name="Room A",
            temperature_sensor=TEMPERATURE_A,
            humidity_sensor=HUMIDITY_A,
            windows=[WINDOW_A],
        ),
        room("room_b", TRV_B, name="Room B", temperature_sensor=TEMPERATURE_B),
        timing={"debounce": 0},
        **fields,
    )


class Home:
    """The sensors report every ten minutes, with the values set here."""

    def __init__(self, fake: FakeHome, freezer: FrozenDateTimeFactory) -> None:
        self.fake = fake
        self.freezer = freezer
        self.values: dict[str, str | None] = {
            OUTDOOR_T: "22.0",
            OUTDOOR_H: "40",
            TEMPERATURE_A: "22.0",
            TEMPERATURE_B: "22.0",
            HUMIDITY_A: "50",
            CELLAR_T: "17.0",
            CELLAR_H: "70",
        }
        self.weather: float | None = None

    def report(self) -> None:
        if self.weather is not None:
            self.fake.set(WEATHER, "sunny", temperature=self.weather, temperature_unit="°C")
        for entity, value in self.values.items():
            if value is not None:
                unit = "%" if "humidity" in entity else "°C"
                self.fake.set(entity, value, unit_of_measurement=unit)

    async def to(self, day: int, hour: int, minute: int = 0) -> None:
        target = datetime(2027, 7, day, hour, minute, tzinfo=ZONE)
        while (now := self.fake.now()) < target:
            self.report()
            await self.fake.advance(self.freezer, min(10 * MIN, target - now))
        self.report()
        await self.fake.settle()

    async def set(self, entity: str, value: str, **attributes: Any) -> None:
        if entity in self.values:
            self.values[entity] = value
            self.report()
        else:
            self.fake.set(entity, value, **attributes)
        await self.fake.settle()


async def started(
    fake: FakeHome,
    freezer: FrozenDateTimeFactory,
    cfg: dict[str, Any] | None = None,
    *,
    warm_day: bool = True,
    **values: str,
) -> Home:
    home = Home(fake, freezer)
    fake.set(PHONE, "home")
    fake.set(WINDOW_A, "off")
    fake.set(CELLAR_WINDOW, "off")
    home.report()
    await fake.thermostat(TRV_A, target=15.0, current=22.0)
    await fake.thermostat(TRV_B, target=15.0, current=22.0)
    await fake.start(cfg if cfg is not None else heating())
    if warm_day:
        await home.to(12, 6)
    home.values.update({TEMPERATURE_A: "26.4", TEMPERATURE_B: "25.2", **values})
    return home


async def cool_evening(home: Home) -> None:
    """Monday evening, 21.5 °C outside."""
    await home.to(12, 17)
    await home.set(OUTDOOR_T, "21.5")
    await home.to(12, 19)


async def restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def texts(calls: list[dict[str, Any]]) -> list[str]:
    return [call["message"] for call in calls]


# --- the block ----------------------------------------------------------------------------------


async def test_a_home_without_the_block_has_nothing_of_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating(hints=False)  # type: ignore[arg-type]
    cfg["watched_rooms"][0].pop("damp_in_summer")
    simulated = await started(home, freezer, cfg)
    await cool_evening(simulated)
    assert hass.states.get(SWITCH) is None
    assert hass.states.get(DAMP) is None
    assert notes.calls == []
    assert home.runtime().diagnostics()["summer_hints"] is None


async def test_the_evening_hint_goes_to_each_recipient_after_the_day_is_stored(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, heating(hints={"recipients": [APP_A, APP_B]}))
    await cool_evening(simulated)
    sent = notes.of(HINT_ID)
    assert [call["notify_service"] for call in sent] == [APP_A, APP_B]
    assert sent[0]["tag"] == HINT_ID
    assert texts(sent)[0] == (
        "The outdoor sensor reads 21.5 °C, cooler than in Room A (26.4 °C) and Room B "
        "(25.2 °C). Open the windows to let the warmth out."
    )
    assert notes.stored[0]["evening_sent"] == "2027-07-12"
    state = home.state(SWITCH)
    assert state.state == "on"
    assert state.attributes["last"]["evening"]["result"] == "sent"
    assert state.attributes["last"]["evening"]["rooms"] == ["room_a", "room_b"]


async def test_without_a_warm_yesterday_there_is_no_hint(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, warm_day=False, **{OUTDOOR_T: "21.5"})
    await simulated.to(11, 21)
    assert notes.calls == []
    assert home.state(SWITCH).attributes["last"]["evening"]["result"] == "no_warm_day"


async def test_a_contact_that_says_open_leaves_the_room_out(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(WINDOW_A, "on")
    await cool_evening(simulated)
    assert "Room A" not in texts(notes.of(HINT_ID))[0]


async def test_switched_off_nothing_is_sent(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    await cool_evening(simulated)
    assert notes.calls == []


async def test_a_silent_room_sensor_takes_its_room_out_after_90_minutes(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.to(12, 16)
    simulated.values[TEMPERATURE_A] = None
    await cool_evening(simulated)
    assert "Room B" in texts(notes.of(HINT_ID))[0]
    assert "Room A" not in texts(notes.of(HINT_ID))[0]


async def test_nobody_home_waits_for_the_first_arrival(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(PHONE, "not_home")
    await cool_evening(simulated)
    assert notes.calls == []
    await simulated.set(PHONE, "home")
    await simulated.to(12, 19, 10)
    assert len(notes.of(HINT_ID)) == 1


# --- E6 -------------------------------------------------------------------------------------------


async def test_a_unit_that_cools_holds_the_hint_until_30_minutes_after(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(UNIT, "cool", hvac_action="cooling")
    await cool_evening(simulated)
    assert notes.calls == []
    await simulated.set(UNIT, "off", hvac_action="off")
    stopped = home.now()
    await simulated.to(12, 19, 29)
    assert notes.calls == []
    await simulated.to(12, 19, 31)
    assert len(notes.of(HINT_ID)) == 1
    assert stopped < home.now()


async def test_a_unit_that_is_unavailable_holds_nothing_back(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(UNIT, "unavailable", hvac_action="cooling")
    await cool_evening(simulated)
    assert len(notes.of(HINT_ID)) == 1


@pytest.mark.parametrize(
    ("language", "says"),
    [
        ("English", "Switch the cooling off on the dashboard first, then open the windows."),
        ("Deutsch", "Schalte zuerst die Kühlung im Dashboard aus und öffne dann die Fenster."),
    ],
)
async def test_a_cooling_unit_in_a_cooled_down_evening_is_told_to_stop(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, language: str, says: str
) -> None:
    home.hass.states.async_set("input_select.cave_message_language", language)
    simulated = await started(home, freezer)
    await simulated.set(
        UNIT, "cool", hvac_action="cooling", current_temperature=24.0, friendly_name="Study Cooling"
    )
    await cool_evening(simulated)
    [call] = notes.of(HINT_ID)
    assert says in call["message"]
    assert "actions" not in call
    assert "Study Cooling (24 °C)" in call["message"]
    await simulated.set(
        UNIT, "off", hvac_action="off", current_temperature=24.0, friendly_name="Study Cooling"
    )
    await simulated.to(12, 22, 30)
    assert len(notes.of(HINT_ID)) == 1
    assert notes.cleared == []


async def cooled_then(simulated: Home, state: str, **attributes: Any) -> None:
    """A unit cools while it is still warm outside; then it gets cool and its state changes."""
    await simulated.set(UNIT, "cool", hvac_action="cooling", current_temperature=23.5)
    await simulated.to(12, 19)
    await simulated.set(UNIT, state, current_temperature=23.5, **attributes)
    await simulated.set(OUTDOOR_T, "21.5")


@pytest.mark.parametrize("reason", ["idle", "start_delay", "protection"])
async def test_a_unit_that_rests_still_brings_the_hint_to_stop_cooling(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, reason: str
) -> None:
    simulated = await started(home, freezer)
    await cooled_then(simulated, "cool", hvac_action="idle", reason=reason)
    await simulated.to(12, 19, 20)
    [call] = notes.of(HINT_ID)
    assert "Switch the cooling off" in call["message"]


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ("off", "room_off"),
        ("off", "idle"),
        ("cool", "override"),
        ("cool", "room_off"),
        ("cool", "unreachable"),
        ("cool", "starting"),
        ("cool", "cannot_cool"),
        ("cool", "heating"),
        ("cool", "away"),
        ("cool", "schedule"),
        ("cool", "no_temperature"),
        ("cool", "cooling"),
    ],
)
async def test_a_unit_that_does_not_merely_rest_counts_as_switched_off(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, state: str, reason: str
) -> None:
    simulated = await started(home, freezer)
    action = "off" if state == "off" else "idle"
    await cooled_then(simulated, state, hvac_action=action, reason=reason)
    await simulated.to(12, 19, 29)
    assert notes.calls == []
    await simulated.to(12, 19, 31)
    [call] = notes.of(HINT_ID)
    assert call["message"].endswith("Open the windows to let the warmth out.")


async def test_a_unit_that_cools_by_hand_counts(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(
        UNIT, "off", hvac_action="cooling", reason="override", current_temperature=24.0
    )
    await cool_evening(simulated)
    [call] = notes.of(HINT_ID)
    assert "Switch the cooling off" in call["message"]


async def test_a_cooled_room_is_named_by_its_device(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cooling = MockConfigEntry(domain="cave_cooling")
    cooling.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=cooling.entry_id, identifiers={("cave_cooling", "study")}, name="Study"
    )
    er.async_get(hass).async_get_or_create(
        "climate",
        "cave_cooling",
        "study",
        device_id=device.id,
        suggested_object_id="cave_cooling_study",
    )
    simulated = await started(home, freezer)
    await simulated.set(
        "climate.cave_cooling_study",
        "cool",
        hvac_action="cooling",
        current_temperature=24.0,
        friendly_name="Study Cooling",
    )
    await cool_evening(simulated)
    [call] = notes.of(HINT_ID)
    assert "and Study (24 °C). Switch the cooling off" in call["message"]


async def test_a_restart_keeps_the_hint_to_stop_cooling(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(UNIT, "cool", hvac_action="cooling", current_temperature=25.0)
    await cool_evening(simulated)
    assert len(notes.of(HINT_ID)) == 1
    await restart(hass, freezer)
    await simulated.to(12, 22, 30)
    assert len(notes.of(HINT_ID)) == 1
    assert notes.cleared == []


def warning(kind: str, start: str, end: str) -> dict[str, Any]:
    return {"warnings": [{"kind": kind, "level": 2, "start": start, "end": end}]}


@pytest.mark.parametrize(
    ("state", "attributes", "told"),
    [
        ("2", warning("storm", "2027-07-12T23:00+02:00", "2027-07-13T02:00+02:00"), False),
        ("2", warning("rain", "2027-07-13T06:59+02:00", "2027-07-13T09:00+02:00"), False),
        ("2", warning("rain", "2027-07-13T07:00+02:00", "2027-07-13T09:00+02:00"), True),
        ("2", warning("heat", "2027-07-12T12:00+02:00", "2027-07-13T02:00+02:00"), True),
        ("2", warning("storm", "2027-07-12T10:00+02:00", "2027-07-12T17:00+02:00"), True),
        ("unavailable", warning("storm", "2027-07-12T23:00+02:00", "2027-07-13T02:00+02:00"), True),
        ("2", {"warnings": [{"kind": "storm", "start": None, "end": "soon"}]}, True),
    ],
)
async def test_a_weather_warning_holds_the_evening_hint(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    state: str,
    attributes: Mapping[str, Any],
    told: bool,
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(WARNINGS, state, **attributes)
    await cool_evening(simulated)
    assert bool(notes.of(HINT_ID)) is told


@pytest.mark.parametrize(
    ("code", "loaded", "state", "told"),
    [(52, True, "2", False), (247, True, "2", True), (52, False, "unavailable", True)],
    ids=["storm", "heat", "unavailable"],
)
async def test_the_warnings_of_cave_dwd_itself_hold_the_hint_only_for_wet_or_wind(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    code: int,
    loaded: bool,
    state: str,
    told: bool,
) -> None:
    """The sensor's attributes as cave_dwd writes them, not as this file makes them up."""
    simulated = await started(home, freezer)
    with dwd.service() as weather:
        warnings = dwd.Home(hass, freezer, weather)
        await warnings.start(home.now(), stub=False)
        night = (dwd.at(12, 23).replace(year=2027), dwd.at(13, 2).replace(year=2027))
        await warnings.poll(dwd.warning(code, 2, *night))
        assert warnings.state == "2"
        if not loaded:
            assert await hass.config_entries.async_unload(warnings.entry.entry_id)
        await cool_evening(simulated)
        assert warnings.state == state
    assert bool(notes.of(HINT_ID)) is told


async def test_while_the_window_reminder_would_ask_to_close_nothing_is_sent(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating()
    cfg["window_reminder"]["colder_than"] = 22.0
    simulated = await started(home, freezer, cfg)
    await cool_evening(simulated)
    assert notes.calls == []


# --- E4, E7, E15 ------------------------------------------------------------------------------


async def test_the_morning_hint_replaces_it_and_airing_does_not_judge(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating(mould={"high_for": "24:00:00"}, airing_reminder={"time": "09:00"})
    simulated = await started(home, freezer, cfg)
    await cool_evening(simulated)
    await simulated.set(OUTDOOR_T, "22.0")
    await simulated.to(13, 7)
    before = len(notes.of("cave_heating_airing"))
    await simulated.set(WINDOW_A, "on")
    await simulated.set(OUTDOOR_T, "27.0")
    await simulated.to(13, 8)
    assert texts(notes.of(HINT_ID))[-1] == (
        "The outdoor sensor reads 27 °C, now warmer than in Room B (25.2 °C). "
        "Close the windows: Room A. Perhaps still open: Room B."
    )
    await simulated.to(13, 10)
    assert home.state("switch.cave_airing_reminder").attributes["last"]["result"] == "warm_outside"
    assert len(notes.of("cave_heating_airing")) == before


async def test_the_evening_hint_is_removed_from_every_phone(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, heating(hints={"recipients": [APP_A, APP_B]}))
    await cool_evening(simulated)
    await simulated.set(OUTDOOR_T, "26.0")
    await simulated.to(12, 19, 30)
    cleared = [(c["notification_id"], c["tag"], c["notify_service"]) for c in notes.cleared]
    assert cleared == [(HINT_ID, HINT_ID, APP_A), (HINT_ID, HINT_ID, APP_B)]


# --- E14, E15 ----------------------------------------------------------------------------------


async def test_a_restart_sends_nothing_again(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await cool_evening(simulated)
    await restart(hass, freezer)
    await simulated.to(12, 22)
    assert len(notes.of(HINT_ID)) == 1


async def test_removing_the_block_removes_the_messages_and_the_entities(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await cool_evening(simulated)
    cfg = heating(hints=False)  # type: ignore[arg-type]
    cfg["watched_rooms"][0].pop("damp_in_summer")
    await home.reload(cfg)
    await home.settle()
    assert [c["notification_id"] for c in notes.cleared] == [HINT_ID]
    assert hass.states.get(SWITCH) is None
    assert hass.states.get(DAMP) is None


async def test_a_failure_of_the_hints_leaves_the_heating(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(*_args: object) -> None:
        raise ZeroDivisionError("broken")

    monkeypatch.setattr(SummerHints, "step", broken)
    simulated = await started(home, freezer)
    await home.runtime().hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": "climate.cave_room_a", "temperature": 23.0},
        blocking=True,
    )
    await simulated.to(12, 7)
    assert home.state("climate.cave_room_a").attributes["temperature"] == 23.0
    failing = home.runtime().diagnostics()["failing"]
    assert [key for key in failing if not key.startswith("the summer hints")] == []
    assert failing["the summer hints: its evaluation after the rooms"] == "ZeroDivisionError"
    assert notes.calls == []


async def test_the_diagnostics_leave_out_what_says_who_was_home(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await cool_evening(simulated)
    shown = redacted(*home.runtime().download())["summer_hints"]
    assert {key for key, value in shown.items() if value != "**REDACTED**"} == {"switch", "damp"}


# --- E8 to E10: the marked room --------------------------------------------------------------


async def test_the_marked_room_says_whether_airing_brings_damp_in(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, **{OUTDOOR_H: "60"})
    await simulated.set(OUTDOOR_T, "30.0")
    await simulated.to(12, 7)
    assert home.state(DAMP).state == "on"
    await simulated.set(OUTDOOR_H, "10")
    assert home.state(DAMP).state == "off"
    simulated.values[CELLAR_H] = None
    home.set(CELLAR_H, "unavailable")
    await simulated.to(12, 7, 10)
    assert home.state(DAMP).state == "unavailable"


async def test_the_change_to_damp_is_told_and_an_open_window_too(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, **{OUTDOOR_H: "10"})
    await simulated.to(12, 8)
    await simulated.set(OUTDOOR_T, "28.0")
    await simulated.set(OUTDOOR_H, "60")
    assert texts(notes.of(DAMP_ID)) == [
        "Better not air Cellar for now: the air outside is damper (dew point 19.5 °C) than the "
        "air in it (11.5 °C). The dashboard shows when airing does no harm again."
    ]
    await simulated.set(CELLAR_WINDOW, "on")
    await simulated.to(12, 9)
    assert texts(notes.of(DAMP_ID))[-1].startswith("A window in Cellar is open and airing")
    assert len(notes.of(DAMP_ID)) == 2


async def test_what_waits_to_be_told_is_dropped_when_the_switch_goes_off(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The air outside turns damp at night, when nothing is told, and the cellar's sensor falls
    silent. The switch goes off and on before the morning: the change is not told any more."""

    async def night(day: int) -> None:
        simulated.values[CELLAR_H] = "70"
        simulated.values[OUTDOOR_H] = "10"
        await simulated.to(day, 22)
        simulated.values[OUTDOOR_H] = "60"
        await simulated.to(day + 1, 2)
        assert home.state(DAMP).state == "on"
        simulated.values[CELLAR_H] = None
        home.set(CELLAR_H, "unavailable")
        await home.settle()

    async def morning(day: int) -> list[str]:
        simulated.values[CELLAR_H] = "70"
        await simulated.to(day, 9)
        return texts(notes.of(DAMP_ID))

    simulated = await started(home, freezer, **{OUTDOOR_T: "28.0"})
    await night(12)
    for service in ("turn_off", "turn_on"):
        await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)
    assert await morning(13) == []
    await night(13)
    assert len(await morning(14)) == 1, "left on, it waits for the morning"


async def test_a_hint_cannot_wait_for_the_quiet_hours(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The windows are to be opened now: no hint carries ``later``."""
    simulated = await started(home, freezer)
    await cool_evening(simulated)
    (sent,) = notes.of(HINT_ID)
    assert "later" not in sent


async def test_without_the_outdoor_humidity_nothing_about_damp_is_sent(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, **{OUTDOOR_H: "10"})
    await simulated.to(12, 8)
    simulated.values[OUTDOOR_H] = None
    home.set(OUTDOOR_H, "unavailable")
    await simulated.set(OUTDOOR_T, "30.0")
    assert notes.of(DAMP_ID) == []


# --- E16 ------------------------------------------------------------------------------------------


async def mould_after_two_hours(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    cfg: dict[str, Any],
    **values: str,
) -> Home:
    simulated = await started(home, freezer, cfg, warm_day=False, **values)
    simulated.values.update(values)
    await simulated.to(11, 4)
    return simulated


def mould_text(notes: Notes, room_id: str) -> str:
    return texts(notes.of(f"cave_heating_mould_{room_id}"))[0]


@pytest.mark.parametrize(
    ("outdoor", "humidity", "advice"),
    [
        ("28.0", "60", "Air it when it is cooler and drier outside, such as early in the morning."),
        ("2.0", "60", "Air the room briefly with the window wide open"),
    ],
)
async def test_the_mould_message_of_a_guarded_room_without_the_mark(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    outdoor: str,
    humidity: str,
    advice: str,
) -> None:
    """19 °C and 81 % inside: on a humid summer day airing would dry nothing."""
    await mould_after_two_hours(
        home,
        freezer,
        heating(mould={}),
        **{TEMPERATURE_A: "19.0", HUMIDITY_A: "88", OUTDOOR_T: outdoor, OUTDOOR_H: humidity},
    )
    text = mould_text(notes, "room_a")
    assert advice in text
    assert "heat it to at least" in text.lower()
    if advice.startswith("Air it when"):
        assert "Air the room" not in text


async def test_without_the_block_the_mould_message_is_as_before(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating(hints=False, mould={})  # type: ignore[arg-type]
    cfg["watched_rooms"][0].pop("damp_in_summer")
    await mould_after_two_hours(
        home,
        freezer,
        cfg,
        **{TEMPERATURE_A: "19.0", HUMIDITY_A: "88", OUTDOOR_T: "28.0", OUTDOOR_H: "60"},
    )
    assert "Air the room briefly" in mould_text(notes, "room_a")


CONDITION = "but only while the dashboard shows that airing does no harm."


@pytest.mark.parametrize("outdoor", [("28.0", "60"), ("2.0", "60"), ("28.0", "unavailable")])
async def test_the_mould_message_of_a_marked_room_is_one_sentence_in_every_state(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, outdoor: tuple[str, str]
) -> None:
    await mould_after_two_hours(
        home,
        freezer,
        heating(mould={}),
        **{CELLAR_H: "88", OUTDOOR_T: outdoor[0], OUTDOOR_H: outdoor[1]},
    )
    state = {"28.0": "on", "2.0": "off"}[outdoor[0]] if outdoor[1] == "60" else "unavailable"
    assert home.state(DAMP).state == state
    text = mould_text(notes, "cellar")
    assert CONDITION in text
    assert "Air the room briefly" not in text


async def test_the_two_messages_of_a_marked_room_never_advise_the_opposite(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A mould warning on a dry day still stands when the air outside turns damp."""
    simulated = await mould_after_two_hours(
        home, freezer, heating(mould={}), **{CELLAR_H: "88", OUTDOOR_T: "10.0", OUTDOOR_H: "60"}
    )
    assert notes.of(DAMP_ID) == []
    await simulated.set(OUTDOOR_T, "28.0")
    await simulated.to(11, 8)
    damp = texts(notes.of(DAMP_ID))[-1]
    assert damp.startswith("Better not air Cellar")
    assert CONDITION in mould_text(notes, "cellar")


async def test_a_weather_second_source_is_read(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, heating(hints={"weather": WEATHER}))
    await simulated.to(12, 16)
    simulated.weather = 26.0
    await cool_evening(simulated)
    assert notes.calls == [], "the weather says it is not cooler"
    simulated.weather = 20.0
    await simulated.to(12, 19, 20)
    assert texts(notes.of(HINT_ID))[0].startswith("It is cooler outside (21.5 °C)")


async def test_a_reload_that_marks_a_room_adds_its_sensor_and_one_that_unmarks_removes_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    unmarked = heating()
    unmarked["watched_rooms"][0].pop("damp_in_summer")
    await started(home, freezer, unmarked, warm_day=False)
    assert hass.states.get(DAMP) is None
    await home.reload(heating())
    assert hass.states.get(DAMP) is not None
    await home.reload(unmarked)
    await home.settle()
    assert hass.states.get(DAMP) is None


async def test_a_warm_marked_room_is_not_named_in_the_hint(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, **{CELLAR_T: "27.0"})
    await cool_evening(simulated)
    assert "Cellar" not in texts(notes.of(HINT_ID))[0]


async def test_a_warm_day_before_yesterday_does_not_count(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    # The newest stored day is two days old, as after days that were not counted.
    season = hass.config_entries.async_entries(DOMAIN)[0].runtime_data.summer
    season.days = [replace(season.days[-1], start=season.days[-1].start - timedelta(days=1))]
    await cool_evening(simulated)
    assert notes.of(HINT_ID) == []
    assert home.state(SWITCH).attributes["last"]["evening"]["result"] == "no_warm_day"


async def test_a_silent_outdoor_sensor_decides_nothing_after_90_minutes(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, **{TEMPERATURE_A: "22.0", TEMPERATURE_B: "22.0"})
    await simulated.to(12, 16)
    await simulated.set(OUTDOOR_T, "21.5")
    simulated.values[OUTDOOR_T] = None
    simulated.values.update({TEMPERATURE_A: "26.4", TEMPERATURE_B: "25.2"})
    await simulated.to(12, 19)
    assert notes.of(HINT_ID) == []
    assert home.state(SWITCH).attributes["last"]["evening"]["result"] == "no_outdoor_reading"


async def test_the_marked_rooms_advice_holds_with_the_switch_off(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(
        home,
        freezer,
        heating(mould={}),
        warm_day=False,
        **{CELLAR_H: "88", OUTDOOR_T: "28.0", OUTDOOR_H: "60"},
    )
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    simulated.values.update({CELLAR_H: "88", OUTDOOR_T: "28.0", OUTDOOR_H: "60"})
    await simulated.to(11, 4)
    assert CONDITION in mould_text(notes, "cellar")


async def test_a_silent_outdoor_humidity_says_nothing_after_90_minutes(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating()
    cfg["timing"]["sensor_stale"] = "03:00:00"
    simulated = await started(home, freezer, cfg)
    assert home.state(DAMP).state != "unavailable"
    simulated.values[OUTDOOR_H] = None
    await simulated.to(12, 8)
    assert home.state(DAMP).state == "unavailable"


async def test_a_holiday_sends_no_hint(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, heating(holiday={}))
    for entity, moment in (
        ("datetime.cave_holiday_start", datetime(2027, 7, 12, 12, 0, tzinfo=ZONE)),
        ("datetime.cave_holiday_end", datetime(2027, 7, 20, 12, 0, tzinfo=ZONE)),
    ):
        await hass.services.async_call(
            "datetime", "set_value", {"entity_id": entity, "datetime": moment}, blocking=True
        )
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cave_holiday"}, blocking=True
    )
    await cool_evening(simulated)
    assert notes.of(HINT_ID) == []
    assert home.state(SWITCH).attributes["last"]["evening"]["result"] == "holiday"


async def cool_morning_of_20_degrees(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, **reminder: Any
) -> Home:
    """A window reminder that asks to close below 25 °C, at 21.5 °C outside."""
    cfg = heating(
        window_reminder={
            "other_rooms": [{"id": "cellar", "name": "Cellar", "windows": [CELLAR_WINDOW]}],
            "on_leaving": False,
            "colder_than": 25.0,
        },
        **reminder,
    )
    return await started(home, freezer, cfg)


@pytest.mark.parametrize("off", ["home_mode", "reminder"])
async def test_a_window_reminder_that_would_not_ask_holds_nothing_back(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    off: str,
) -> None:
    simulated = await cool_morning_of_20_degrees(hass, home, freezer)
    if off == "home_mode":
        await hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": "select.cave_home_mode", "option": "off"},
            blocking=True,
        )
    else:
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.cave_window_reminder"}, blocking=True
        )
    await cool_evening(simulated)
    assert len(notes.of(HINT_ID)) == 1


async def test_without_the_reading_the_reminder_judges_no_hint_to_open_is_sent(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The window reminder asks to close while it has no outdoor temperature (W5)."""
    simulated = await started(home, freezer, heating(hints={"weather": WEATHER}))
    simulated.weather = 20.0
    await simulated.set(OUTDOOR_T, "unavailable")
    await simulated.to(12, 19)
    assert notes.of(HINT_ID) == []
    assert home.state(SWITCH).attributes["last"]["evening"]["result"] == "cold_outside"


async def test_a_detection_that_missed_the_opening_leaves_the_room_concerned(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The room has no contact: a source that says closed is no more than a guess."""
    cfg = heating(window_reminder={"detection": True, "on_leaving": False, "colder_than": 15.0})
    cfg["rooms"][1]["window_detection"] = ["binary_sensor.room_b_detection"]
    home.set("binary_sensor.room_b_detection", "off")
    simulated = await started(home, freezer, cfg)
    await cool_evening(simulated)
    await simulated.set(OUTDOOR_T, "28.0")
    await simulated.to(13, 8)
    assert "Perhaps still open: Room B." in texts(notes.of(HINT_ID))[-1]
    assert "Room A" not in texts(notes.of(HINT_ID))[-1].split("°C).")[-1], "contact says closed"


async def test_the_damp_message_is_removed_from_the_phone(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer)
    await simulated.set(OUTDOOR_T, "28.0")
    await simulated.set(OUTDOOR_H, "60")
    await simulated.to(12, 8)
    assert len(notes.of(DAMP_ID)) == 1
    await simulated.set(OUTDOOR_H, "20")
    await simulated.to(12, 8, 30)
    assert [call["notification_id"] for call in notes.cleared] == [DAMP_ID]


async def test_the_hints_own_second_source_counts_for_the_window_reminder(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The reminder's own reading is 21.5 °C; the hints' weather says 14 °C, below 15."""
    simulated = await started(home, freezer, heating(hints={"weather": WEATHER}))
    simulated.weather = 14.0
    await cool_evening(simulated)
    assert notes.of(HINT_ID) == []
    assert home.state(SWITCH).attributes["last"]["evening"]["result"] == "cold_outside"


# --- E15: what takes the evening hint back ------------------------------------------------------


@pytest.mark.parametrize("cause", ["thunderstorm", "cooling"])
async def test_the_evening_hint_is_taken_back_once_and_not_sent_again(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, cause: str
) -> None:
    simulated = await started(home, freezer)
    await cool_evening(simulated)
    assert len(notes.of(HINT_ID)) == 1
    assert notes.cleared == []
    if cause == "cooling":
        await simulated.set(UNIT, "cool", hvac_action="cooling")
    else:
        night = warning(cause, "2027-07-13T01:00+02:00", "2027-07-13T03:00+02:00")
        await simulated.set(WARNINGS, "2", **night)
    assert [c["notification_id"] for c in notes.cleared] == [HINT_ID]
    if cause == "cooling":
        await simulated.set(UNIT, "off", hvac_action="off")
    else:
        await simulated.set(WARNINGS, "0", warnings=[])
    await simulated.to(12, 22, 30)
    assert len(notes.of(HINT_ID)) == 1
    assert len(notes.cleared) == 1


@pytest.mark.parametrize(
    ("start", "taken_back"),
    [("2027-07-13T07:00+02:00", False), ("2027-07-13T06:59+02:00", True)],
)
async def test_only_a_warning_that_would_have_held_it_back_takes_it_back(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, start: str, taken_back: bool
) -> None:
    simulated = await started(home, freezer)
    await cool_evening(simulated)
    await simulated.set(WARNINGS, "2", **warning("storm", start, "2027-07-13T09:00+02:00"))
    assert bool(notes.cleared) is taken_back


async def test_in_the_morning_a_warning_takes_the_hint_back_once_it_is_in_force(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    simulated = await started(home, freezer, heating(hints={"morning": "06:30-12:00"}))
    await cool_evening(simulated)
    later = warning("storm", "2027-07-13T09:00+02:00", "2027-07-13T11:00+02:00")
    await simulated.set(WARNINGS, "2", **later)
    await simulated.to(13, 8, 59)
    assert notes.cleared == []
    await simulated.to(13, 9, 1)
    assert [c["notification_id"] for c in notes.cleared] == [HINT_ID]


async def test_a_watched_room_taken_out_of_the_guard_loses_its_mould_sensor_and_gets_it_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Its device stays for the damp sensor, so the mould sensor is removed by itself."""
    risk = "sensor.cave_cellar_mould_risk"
    await started(home, freezer, heating(mould={}), warm_day=False)
    assert hass.states.get(risk) is not None
    left_out = heating(mould={})
    left_out["watched_rooms"][0]["mould"] = False
    await home.reload(left_out)
    assert er.async_get(hass).async_get(risk) is None
    assert hass.states.get(risk) is None
    assert hass.states.get(DAMP) is not None, "the room's device stays"
    await home.reload(heating(mould={}))
    assert hass.states.get(risk) is not None
    assert "does not generate unique IDs" not in caplog.text
