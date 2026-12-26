"""The mould guard in Home Assistant (concept section 5.12).

The rules themselves are tested in ``test_mould.py``; here the controller runs them on a fake
thermostat and plain sensor states: the risk sensor with its freshness, the notification through
``script.cave_notify`` and its end, ``switch.cave_mould_protection`` with row 4a and
``number.cave_mould_protection_temperature``, what wins over the protection, a restart, a reload
and a home without the block. The bedroom is at eco (15 °C) throughout: its schedule is off. At
17.5 °C and 64 % in the room and 2 °C outside, the coldest wall is at about 86 %: high.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import (
    CoreState,
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from tests.cave_dwd import rig as dwd
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 7, 6, 0, tzinfo=ZONE)
TRV = "climate.schlafzimmer_heizung"
TEMPERATURE = "sensor.schlafzimmer_temperature"
HUMIDITY = "sensor.schlafzimmer_humidity"
OUTDOOR = "sensor.outdoor_temperature"
PLAN = "input_boolean.schlafzimmer_plan"
CONTACT = "binary_sensor.schlafzimmer_fenster"
RISK = "sensor.cave_bedroom_mould_risk"
REASON = "sensor.cave_bedroom_reason"
CLIMATE = "climate.cave_bedroom"
SWITCH = "switch.cave_mould_protection"
NUMBER = "number.cave_mould_protection_temperature"
ID = "cave_heating_mould_bedroom"
TIMING = {"debounce": 0}
HIGH = (
    "Schlafzimmer: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity "
    "is about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room "
    "briefly with the window wide open, and heat it to at least 16 °C."
)
PROTECTED = HIGH.replace(
    ", and heat it to at least 16 °C.",
    "; the mould protection heats it to at least 16 °C until the risk is low.",
)
OVER = (
    "Schlafzimmer: the risk of mould is over. On the coldest spot of its outer walls the humidity "
    "is about 61 % now."
)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """06:00 on a Monday in December, Europe/Berlin."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """``script.cave_notify`` and the persistent notifications' removals, in order."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(("notify", dict(call.data)))

        async def dismiss(call: ServiceCall) -> None:
            self.calls.append(("dismiss", dict(call.data)))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("persistent_notification", "dismiss", dismiss)

    def sent(self) -> list[dict[str, Any]]:
        return [data for kind, data in self.calls if kind == "notify"]

    def pushed(self) -> list[str]:
        return [data["message"] for data in self.sent() if data.get("copy", True)]

    def dismissed(self) -> list[str]:
        return [data["notification_id"] for kind, data in self.calls if kind == "dismiss"]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def bedroom(**fields: Any) -> dict[str, Any]:
    return room(
        "bedroom",
        TRV,
        name="Schlafzimmer",
        temperature_sensor=TEMPERATURE,
        humidity_sensor=HUMIDITY,
        schedule=PLAN,
        comfort_temperature=21.0,
        eco_temperature=15.0,
        **fields,
    )


def heating(
    *, mould: dict[str, Any] | None = None, rooms: list[dict[str, Any]] | None = None, **fields: Any
) -> dict[str, Any]:
    """The bedroom, the outdoor temperature and the guard (``mould={}`` unless given)."""
    fields.setdefault("outdoor_temperature", OUTDOOR)
    return config(
        *(rooms if rooms is not None else [bedroom()]),
        timing=TIMING,
        mould={} if mould is None else mould,
        **fields,
    )


def without_guard(**fields: Any) -> dict[str, Any]:
    return config(bedroom(), outdoor_temperature=OUTDOOR, timing=TIMING, **fields)


def readings(
    home: FakeHome, temperature: str = "17.5", humidity: str | None = "64", outdoor: str = "2.0"
) -> None:
    """The sensors report; ``humidity=None`` leaves the humidity sensor silent."""
    home.set(OUTDOOR, outdoor, unit_of_measurement="°C")
    home.set(TEMPERATURE, temperature, unit_of_measurement="°C")
    if humidity is not None:
        home.set(HUMIDITY, humidity, unit_of_measurement="%")


async def keep(
    home: FakeHome, freezer: FrozenDateTimeFactory, duration: timedelta, **values: Any
) -> None:
    """The sensors report every 10 minutes for ``duration``, with the readings given."""
    end = home.now() + duration
    while home.now() < end:
        readings(home, **values)
        await home.advance(freezer, min(10 * MIN, end - home.now()))


async def started(
    home: FakeHome, cfg: dict[str, Any] | None = None, **values: Any
) -> FakeThermostat:
    """The bedroom at eco with its readings; the thermostat at 15 °C."""
    home.set(PLAN, "off")
    home.set(CONTACT, "off")
    readings(home, **values)
    trv = await home.thermostat(TRV, target=15.0, current=17.0)
    await home.start(cfg if cfg is not None else heating())
    trv.commands.clear()
    return trv


def targets(trv: FakeThermostat) -> list[float]:
    return [data["temperature"] for name, data in trv.commands if name == "set_temperature"]


async def switch(hass: HomeAssistant, on: bool) -> None:
    service = "turn_on" if on else "turn_off"
    await hass.services.async_call("switch", service, {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()


async def restart(hass: HomeAssistant, freezer: FrozenDateTimeFactory, stopped: timedelta) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(stopped)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


# --- a home without the block (M12) ---------------------------------------------------------------


async def test_a_home_without_the_block_is_as_before(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    trv = await started(home, without_guard())
    assert HUMIDITY not in home.runtime()._sensor_entities, "its reports are not watched"
    registry = er.async_get(hass)
    for entity in (RISK, SWITCH, NUMBER):
        assert hass.states.get(entity) is None, entity
    assert registry.async_get_entity_id("sensor", DOMAIN, "bedroom_mould_risk") is None
    assert registry.async_get_entity_id("switch", DOMAIN, "home_mould_protection") is None
    await keep(home, freezer, 4 * HOUR)
    assert notes.calls == []
    assert targets(trv) == []
    assert home.state(REASON).state == "eco"
    assert home.state(CLIMATE).attributes["temperature"] == 15.0
    assert home.runtime().diagnostics()["mould"] is None
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "mould" not in hass_storage[STORAGE_KEY]["data"]


# --- the entities (M6, M9) ------------------------------------------------------------------------


async def test_the_risk_sensor_the_switch_and_the_number(
    hass: HomeAssistant, home: FakeHome
) -> None:
    living = room(
        "living_room", "climate.wohnzimmer", name="Wohnzimmer", temperature_sensor="sensor.t"
    )
    await home.thermostat("climate.wohnzimmer", target=21.0)
    home.set("sensor.t", "20.0", unit_of_measurement="°C")
    await started(home, heating(rooms=[bedroom(), living]))
    risk = home.state(RISK)
    assert risk.state == "high"
    assert {key: risk.attributes[key] for key in ("dew_point", "surface_humidity")} == {
        "dew_point": 10.6,
        "surface_humidity": 86.3,
    }
    assert risk.attributes["surface_temperature"] == 12.8
    assert risk.attributes["outdoor"] == 2.0
    assert risk.attributes["outdoor_assumed"] is False
    assert risk.attributes["protection"] is False, "not before high_for"
    assert risk.attributes["device_class"] == "enum"
    assert risk.attributes["options"] == ["low", "elevated", "high"]
    assert hass.states.get("sensor.cave_living_room_mould_risk") is None, "no humidity sensor"
    assert HUMIDITY in home.runtime()._sensor_entities, "judged by its reports, as M2 says"
    assert home.state(SWITCH).state == "off", "off the first time"
    assert home.state(SWITCH).attributes["rooms"] == ["bedroom"]
    assert float(home.state(NUMBER).state) == 16.0
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("switch", DOMAIN, "home_mould_protection") == SWITCH
    assert registry.async_get_entity_id("number", DOMAIN, "home_mould_protection_temperature") == (
        NUMBER
    )
    assert registry.async_get_entity_id("sensor", DOMAIN, "bedroom_mould_risk") == RISK


async def test_without_an_outdoor_temperature_one_is_assumed(home: FakeHome) -> None:
    """M3: in December 1.8 °C less 5 K."""
    await started(home, heating(outdoor_temperature=None))
    risk = home.state(RISK)
    assert risk.attributes["outdoor"] == -3.2
    assert risk.attributes["outdoor_assumed"] is True
    assert risk.attributes["surface_humidity"] == 95.6


async def test_an_outdoor_temperature_gone_stale_is_assumed_too(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    end = home.now() + 3 * HOUR
    while home.now() < end:
        home.set(TEMPERATURE, "17.5", unit_of_measurement="°C")
        home.set(HUMIDITY, "64", unit_of_measurement="%")
        await home.advance(freezer, 10 * MIN)
    assert home.state(RISK).attributes["outdoor_assumed"] is True


# --- freshness (M2) -------------------------------------------------------------------------------


async def test_the_risk_is_unavailable_while_the_humidity_is_stale_and_back_with_a_report(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home)
    await keep(home, freezer, 2 * HOUR + 50 * MIN, humidity=None)
    assert home.state(RISK).state == "high"
    await keep(home, freezer, 20 * MIN, humidity=None)
    assert home.state(RISK).state == "unavailable", "3 hours since the humidity sensor reported"
    readings(home)
    await home.settle()
    assert home.state(RISK).state == "high"


@pytest.mark.parametrize("silent", [TEMPERATURE, HUMIDITY])
async def test_the_risk_is_unavailable_while_a_sensor_is_unavailable(
    home: FakeHome, silent: str
) -> None:
    await started(home)
    home.set(silent, "unavailable")
    await home.settle()
    assert home.state(RISK).state == "unavailable"
    readings(home)
    await home.settle()
    assert home.state(RISK).state == "high"


async def test_the_thermostats_reading_is_never_used(home: FakeHome) -> None:
    """The room shows its thermostat's reading without the room sensor (5.4); the guard does
    not take it: humidity is relative to where it is measured."""
    await started(home)
    home.set(TEMPERATURE, "unavailable")
    await home.settle()
    assert home.state(CLIMATE).attributes["current_temperature"] == 17.0
    assert home.state(RISK).state == "unavailable"


# --- the notification (M7) ------------------------------------------------------------------------


async def test_the_notification_after_two_hours_high_and_its_end(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await keep(home, freezer, 119 * MIN)
    assert notes.calls == []
    await keep(home, freezer, 2 * MIN)
    assert notes.sent() == [
        {
            "title": "Mould risk",
            "message": HIGH,
            "notification_id": ID,
            "actions": [
                {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/room-bedroom"}
            ],
        },
    ]
    await keep(home, freezer, HOUR)
    assert len(notes.sent()) == 1, "once"
    await keep(home, freezer, 10 * MIN, humidity="45")
    assert notes.pushed() == [HIGH, OVER]
    assert notes.sent()[-1] == {"title": "Mould risk", "message": OVER, "notification_id": ID}


async def test_a_shower_spike_sends_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, humidity="90")
    await keep(home, freezer, 90 * MIN, humidity="90")
    await keep(home, freezer, 3 * HOUR, humidity="45")
    assert notes.calls == []


# --- the protection (M9, row 4a) ------------------------------------------------------------------


async def test_the_protection_is_off_at_first_and_raises_eco_while_on(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home)
    await keep(home, freezer, 2 * HOUR)
    assert targets(trv) == [], "high for two hours, and the switch is off at first"
    assert home.state(REASON).state == "eco"
    await switch(hass, True)
    assert targets(trv) == [16.0]
    assert home.state(REASON).state == "mould"
    climate = home.state(CLIMATE).attributes
    assert (climate["temperature"], climate["preset_mode"]) == (16.0, "eco")
    await switch(hass, False)
    assert targets(trv) == [16.0, 15.0]
    assert home.state(REASON).state == "eco"


async def test_the_protection_lasts_until_the_risk_is_low(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home)
    await switch(hass, True)
    await keep(home, freezer, 119 * MIN)
    assert targets(trv) == [], "M9: not before the risk has been high for high_for"
    assert home.state(RISK).attributes["protection"] is False
    await keep(home, freezer, MIN)
    assert targets(trv) == [16.0]
    assert home.state(RISK).attributes["protection"] is True
    await keep(home, freezer, 30 * MIN, humidity="52")
    assert home.state(RISK).state == "elevated"
    assert targets(trv) == [16.0], "the protection's own warmth does not end it"
    await keep(home, freezer, 10 * MIN, humidity="45")
    assert home.state(RISK).state == "low"
    assert targets(trv) == [16.0, 15.0]
    await keep(home, freezer, 10 * MIN, humidity="58")
    assert targets(trv) == [16.0, 15.0], "elevated again: no protection without high"


async def test_the_protection_temperature(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home)
    await switch(hass, True)
    await keep(home, freezer, 2 * HOUR)
    await hass.services.async_call(
        "number", "set_value", {"entity_id": NUMBER, "value": 18.0}, blocking=True
    )
    await home.settle()
    assert targets(trv) == [16.0, 18.0]
    assert float(home.state(NUMBER).state) == 18.0
    await restart(hass, freezer, MIN)
    assert float(home.state(NUMBER).state) == 18.0
    assert home.state(SWITCH).state == "on", "both kept across a restart"


async def test_a_window_pause_the_home_mode_off_and_a_boost_win(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home, heating(rooms=[bedroom(windows=[CONTACT])]))
    await switch(hass, True)
    await keep(home, freezer, 2 * HOUR)
    assert home.state(REASON).state == "mould"
    home.set(CONTACT, "on")
    await keep(home, freezer, 2 * MIN)
    assert home.state(REASON).state == "window"
    assert trv.commands[-1] == ("set_hvac_mode", {"hvac_mode": "off"})
    home.set(CONTACT, "off")
    await keep(home, freezer, 3 * MIN)
    assert home.state(REASON).state == "mould"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.cave_home_mode", "option": "off"}
    )
    await home.settle()
    assert home.state(REASON).state == "summer"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.cave_home_mode", "option": "auto"}
    )
    await home.settle()
    assert home.state(REASON).state == "mould"
    await hass.services.async_call(
        DOMAIN, "boost", {"entity_id": CLIMATE, "temperature": 14}, blocking=True
    )
    await home.settle()
    assert home.state(REASON).state == "boost"
    assert targets(trv)[-1] == 14.0


async def test_away_is_raised_too(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home)
    await hass.services.async_call(
        "number", "set_value", {"entity_id": "number.cave_away_temperature", "value": 12.0}
    )
    await hass.services.async_call(
        "select", "select_option", {"entity_id": "select.cave_home_mode", "option": "away"}
    )
    await home.settle()
    assert targets(trv) == [12.0]
    await switch(hass, True)
    await keep(home, freezer, 2 * HOUR)
    assert targets(trv) == [12.0, 16.0]
    climate = home.state(CLIMATE).attributes
    assert (climate["preset_mode"], climate["reason"]) == ("away", "mould")


async def test_a_holiday_is_raised_to_the_protection_and_its_warmup_is_not(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Row 4a before rows 4b and 4c (section 5.11): the holiday's 8 °C is raised once the room
    needs protection, with the holiday's preset; its warm-up's comfort temperature stays, and a
    boost wins."""

    def why() -> tuple[Any, Any, Any]:
        attributes = home.state(CLIMATE).attributes
        return attributes["temperature"], attributes["preset_mode"], attributes["reason"]

    async def call(domain: str, service: str, entity: str, **data: Any) -> None:
        await hass.services.async_call(
            domain, service, {"entity_id": entity, **data}, blocking=True
        )
        await hass.async_block_till_done()

    trv = await started(home, heating(holiday={}))
    await switch(hass, True)
    await call("datetime", "set_value", "datetime.cave_holiday_start", datetime=START + 5 * MIN)
    await call("datetime", "set_value", "datetime.cave_holiday_end", datetime=START + 12 * HOUR)
    await call("switch", "turn_on", "switch.cave_holiday")
    await keep(home, freezer, 10 * MIN)
    assert why() == (8.0, "away", "holiday"), "high, but not yet for high_for"
    await keep(home, freezer, 2 * HOUR - 10 * MIN)
    assert why() == (16.0, "away", "mould")
    assert targets(trv)[-1] == 16.0
    await keep(home, freezer, 3 * HOUR)  # the warm-up begins 7 hours before the end, at 11:00
    assert why() == (21.0, "comfort", "warmup"), "warmer than the protection"
    assert targets(trv)[-1] == 21.0
    await call("climate", "set_preset_mode", CLIMATE, preset_mode="boost")
    assert why()[1:] == ("boost", "boost")


# --- restarts and reloads (M8, M12) ---------------------------------------------------------------


async def test_a_restart_holds_the_protection_until_readings_return(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """After a restart the sensors are unknown until their devices report; the protection holds
    meanwhile, so nothing is sent, and the notification shown is shown again in the UI only."""
    trv = await started(home)
    await switch(hass, True)
    await keep(home, freezer, 2 * HOUR + MIN)
    assert notes.pushed() == [PROTECTED]
    home.set(TEMPERATURE, "unknown")
    home.set(HUMIDITY, "unknown")
    await restart(hass, freezer, 5 * MIN)
    assert notes.sent()[-1] == {
        "title": "Mould risk",
        "message": PROTECTED,
        "notification_id": ID,
        "copy": False,
    }
    assert notes.pushed() == [PROTECTED], "nothing pushed again"
    assert home.state(RISK).state == "unavailable"
    assert home.state(REASON).state == "mould"
    assert targets(trv) == [16.0], "nothing sent: the thermostat is where it should be"
    await keep(home, freezer, 10 * MIN, humidity="45")
    assert targets(trv) == [16.0, 15.0]
    assert notes.pushed() == [PROTECTED, OVER]


async def test_a_real_start_shows_the_notification_again_once_started(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """M8 across a real start of Home Assistant, not a reload while it runs: the entry is set up
    while Home Assistant starts, nothing is sent then, and once it has started the notification
    shown before the stop is shown again, in the UI only."""
    await started(home)
    await keep(home, freezer, 2 * HOUR + MIN)
    assert notes.pushed() == [HIGH]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    before = len(notes.calls)
    hass.set_state(CoreState.starting)
    freezer.tick(5 * MIN)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await keep(home, freezer, 10 * MIN)
    assert notes.calls[before:] == [], "nothing before Home Assistant has started"
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.settle()
    assert notes.calls[before:] == [
        (
            "notify",
            {"title": "Mould risk", "message": HIGH, "notification_id": ID, "copy": False},
        )
    ]
    await keep(home, freezer, HOUR)
    assert notes.pushed() == [HIGH], "and nothing pushed again"


async def test_a_report_without_a_change_brings_an_unknown_risk_back_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The humidity sensor stale, then its device reports the same value again: Home Assistant
    records a report, not a change, and the risk is known at once rather than at the next
    timer."""
    await started(home)
    await keep(home, freezer, 3 * HOUR + 10 * MIN, humidity=None)
    assert home.state(RISK).state == "unavailable", "the humidity sensor is stale"
    hass.states.async_set(HUMIDITY, "64", {"unit_of_measurement": "%"})
    await home.settle()
    assert home.state(RISK).state == "high"


async def test_nothing_is_read_before_home_assistant_has_started(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """M8: while Home Assistant starts, the readings there are not read yet, so the risk is
    unavailable and nothing is sent; once it has started they are."""
    hass.set_state(CoreState.starting)
    await started(home)
    await keep(home, freezer, 10 * MIN)
    assert home.state(RISK).state == "unavailable"
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await keep(home, freezer, MIN)
    assert home.state(RISK).state == "high"
    assert notes.calls == []


async def test_without_readings_the_protection_ends_three_hours_after_the_last(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await started(home)
    await switch(hass, True)
    await keep(home, freezer, 2 * HOUR)  # the last reading at 08:00, when the protection began
    home.set(TEMPERATURE, "unknown")
    home.set(HUMIDITY, "unknown")
    await restart(hass, freezer, 2 * HOUR)
    assert home.state(REASON).state == "mould"
    await home.advance(freezer, 59 * MIN)
    assert home.state(REASON).state == "mould"
    await home.advance(freezer, 2 * MIN)
    assert home.state(REASON).state == "eco"
    assert targets(trv) == [16.0, 15.0]


async def test_a_reload_without_the_block_removes_everything(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    trv = await started(home)
    await switch(hass, True)
    await keep(home, freezer, 2 * HOUR + MIN)
    await home.reload(without_guard())
    assert notes.dismissed() == [ID]
    registry = er.async_get(hass)
    for domain, unique_id in (
        ("sensor", "bedroom_mould_risk"),
        ("switch", "home_mould_protection"),
        ("number", "home_mould_protection_temperature"),
    ):
        assert registry.async_get_entity_id(domain, DOMAIN, unique_id) is None, unique_id
    assert targets(trv) == [16.0, 15.0]
    assert home.state(REASON).state == "eco"
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "mould" not in hass_storage[STORAGE_KEY]["data"]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await home.reload(heating())
    assert home.state(SWITCH).state == "off", "the block back: as the first time"


async def test_a_reload_that_leaves_the_room_out(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await keep(home, freezer, 2 * HOUR + MIN)
    await home.reload(heating(rooms=[bedroom(mould=False)]))
    assert notes.dismissed() == [ID]
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "bedroom_mould_risk") is None
    assert home.state(SWITCH).attributes["rooms"] == []


async def test_an_applied_file_that_cannot_be_read_at_a_start_forgets_nothing(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home)
    await switch(hass, True)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    kept = hass_storage[STORAGE_KEY]["data"]["mould"]
    assert kept["switch"] is True
    await hass.async_add_executor_job(home.write_applied, "version: [")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await home.advance(freezer, 6 * timedelta(seconds=1))  # the state file's delayed write
    assert hass_storage[STORAGE_KEY]["data"]["mould"] == kept


# --- issue #188: moments stored by a clock that was ahead --------------------------------------


def stored_high(
    hass_storage: dict[str, Any], known_at: datetime, high_since: datetime, *, protected: bool
) -> None:
    """A state file whose bedroom has been high, with the protection switched on."""
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {
            "mould": {
                "switch": True,
                "temperature": 16.0,
                "rooms": {
                    "bedroom": {
                        "level": "high",
                        "known_at": known_at.isoformat(),
                        "high_since": high_since.isoformat(),
                        "alerted": False,
                        "text": None,
                        "needs_protection": protected,
                    }
                },
            }
        },
    }


async def test_a_last_reading_stored_days_ahead_holds_the_protection_for_three_hours_only(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """M12, issue #188: a last reading three days ahead counts as now, so without readings the
    protection ends three hours (``sensor_stale``) after the start, not three days later."""
    now = home.now()
    stored_high(hass_storage, now + timedelta(days=3), now - 3 * HOUR, protected=True)
    await started(home, humidity=None)
    assert "room bedroom: the last humidity reading" in caplog.text
    assert home.state(REASON).state == "mould"
    await home.advance(freezer, 3 * HOUR - MIN)
    assert home.state(REASON).state == "mould"
    await home.advance(freezer, 2 * MIN)
    assert home.state(REASON).state == "eco"


async def test_a_level_stored_as_high_since_days_ahead_protects_after_two_hours(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    notes: Notes,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """M12, issue #188: since when the level has been high, stored three days ahead, counts as
    now: the notification and the protection come ``high_for`` (2 hours) after the start, not
    three days later."""
    now = home.now()
    stored_high(hass_storage, now - 15 * MIN, now + timedelta(days=3), protected=False)
    await started(home)
    assert "room bedroom: since when the mould risk is high" in caplog.text
    await keep(home, freezer, 2 * HOUR - 10 * MIN)
    assert notes.pushed() == []
    assert home.state(REASON).state == "eco"
    await keep(home, freezer, 20 * MIN)
    assert notes.pushed() == [PROTECTED]
    assert home.state(REASON).state == "mould"


# --- M13: a weather warning --------------------------------------------------------------------

WARNINGS = "sensor.cave_weather_warnings"


def storm(home: FakeHome, start: datetime, end: datetime, level: int = 2) -> None:
    warning = {"kind": "storm", "level": level, "start": start.isoformat(), "end": end.isoformat()}
    home.set(WARNINGS, str(level), warnings=[warning])


async def test_a_warning_holds_the_mould_message_back_until_it_ends(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    trv = await started(home)
    await switch(home.hass, True)
    end = START + 4 * HOUR
    storm(home, START, end)
    await keep(home, freezer, 3 * HOUR)
    assert notes.pushed() == []
    # The judgement, the sensor and the protection are untouched.
    assert home.state(RISK).state == "high"
    assert home.state(RISK).attributes["protection"] is True
    assert targets(trv)[-1] == 16.0
    await keep(home, freezer, HOUR - MIN)
    assert notes.pushed() == []
    await keep(home, freezer, MIN)
    assert len(notes.pushed()) == 1
    assert "risk of mould for 4 hours" in notes.pushed()[0]


async def test_after_a_warning_nothing_is_said_of_a_risk_that_is_gone(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    storm(home, START, START + 4 * HOUR)
    await keep(home, freezer, 3 * HOUR)
    await keep(home, freezer, 2 * HOUR, humidity="40")
    assert notes.pushed() == []


async def test_a_mould_message_that_stands_stays_when_a_warning_begins(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await keep(home, freezer, 3 * HOUR)
    assert notes.pushed() == [HIGH]
    storm(home, home.now(), home.now() + HOUR)
    await keep(home, freezer, 2 * HOUR)
    assert notes.pushed() == [HIGH]
    assert notes.dismissed() == []


async def test_an_unavailable_warning_sensor_does_not_silence_the_mould_message(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    warning = {
        "kind": "storm",
        "level": 3,
        "start": START.isoformat(),
        "end": (START + 9 * HOUR).isoformat(),
    }
    await keep(home, freezer, HOUR)
    home.set(WARNINGS, "unavailable", warnings=[warning])
    await keep(home, freezer, 2 * HOUR)
    assert notes.pushed() == [HIGH]


@pytest.mark.parametrize(("level", "due"), [(1, 2), (2, 26)])
async def test_four_warnings_in_a_row_hold_the_mould_message_a_day_at_most(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    level: int,
    due: int,
) -> None:
    await started(home)
    warnings = [
        {
            "kind": "storm",
            "level": level,
            "start": (START + day * 24 * HOUR).isoformat(),
            "end": (START + (day + 1) * 24 * HOUR).isoformat(),
        }
        for day in range(4)
    ]
    home.set(WARNINGS, str(level), warnings=warnings)
    await keep(home, freezer, (due - 1) * HOUR)
    await restart(hass, freezer, MIN)  # the count survives it
    await keep(home, freezer, HOUR - 2 * MIN)
    assert notes.pushed() == []
    await keep(home, freezer, 2 * MIN)
    assert len(notes.pushed()) == 1


@pytest.mark.parametrize("returns", [True, False])
async def test_after_a_restart_the_mould_message_waits_up_to_5_minutes_for_the_warnings(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    returns: bool,
) -> None:
    await started(home)
    storm(home, START, START + 9 * HOUR)
    await keep(home, freezer, 3 * HOUR)
    home.set(WARNINGS, "unknown")
    await restart(hass, freezer, MIN)
    await keep(home, freezer, 3 * MIN)
    assert notes.pushed() == []
    if returns:
        storm(home, START, START + 9 * HOUR)
    await keep(home, freezer, 2 * MIN)
    assert len(notes.pushed()) == (0 if returns else 1)


async def test_after_a_slow_start_the_wait_counts_from_the_start(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The sensor stands ``unknown`` while Home Assistant starts, and is read only after it."""
    await started(home)
    storm(home, START, START + 9 * HOUR)
    await keep(home, freezer, 3 * HOUR)
    home.set(WARNINGS, "unknown")
    await restart(hass, freezer, 6 * MIN)
    await keep(home, freezer, 4 * MIN)
    assert notes.pushed() == []
    await keep(home, freezer, 2 * MIN)
    assert len(notes.pushed()) == 1


async def test_a_reload_of_cave_dwd_during_a_warning_sends_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """``cave_dwd.reload`` with a changed file leaves the sensor unreadable for a moment."""
    await started(home)
    await keep(home, freezer, HOUR)
    with dwd.service() as service:
        warnings = dwd.Home(hass, freezer, service)
        await warnings.start(home.now(), stub=False)
        await warnings.poll(dwd.warning(52, 2, START, START + 9 * HOUR))
        await keep(home, freezer, 2 * HOUR)
        assert warnings.state == "2"
        assert [text for text in notes.pushed() if "mould" in text] == []
        seen: list[str] = []
        controller = hass.config_entries.async_entries(DOMAIN)[0].runtime_data

        @callback
        def evaluate_at_once(event: Event[EventStateChangedData]) -> None:
            """An evaluation may fall into any moment of the reload: force one into each."""
            assert event.data["new_state"] is not None
            seen.append(event.data["new_state"].state)
            controller.evaluate()

        async_track_state_change_event(hass, WARNINGS, evaluate_at_once)
        warnings.write("version: 1\nrecipients: [notify.mobile_app_phone_a]\n")
        await hass.services.async_call("cave_dwd", "reload", {}, blocking=True)
        await home.settle()
        await keep(home, freezer, 10 * MIN)
        assert "unavailable" in seen, "the reload was a real one"
        assert warnings.state == "2"
    assert [text for text in notes.pushed() if "mould" in text] == []


@pytest.mark.parametrize("state", ["unknown", "unavailable"])
async def test_a_warnings_sensor_that_turns_unreadable_is_waited_for_5_minutes_in_all(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, state: str
) -> None:
    await started(home)
    storm(home, START, START + 9 * HOUR)
    await keep(home, freezer, 3 * HOUR)
    home.set(WARNINGS, state)
    for flip in ("unavailable", "unknown", "unavailable", "unknown"):
        await home.advance(freezer, MIN)
        home.set(WARNINGS, flip)
        await home.settle()
    assert notes.pushed() == []
    await keep(home, freezer, 2 * MIN)
    assert len(notes.pushed()) == 1


async def test_a_clock_set_back_does_not_lengthen_the_wait_after_a_start(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    storm(home, START, START + 9 * HOUR)
    await keep(home, freezer, 3 * HOUR)
    home.set(WARNINGS, "unknown")
    await restart(hass, freezer, MIN)
    freezer.tick(-HOUR)
    for _ in range(7):
        await keep(home, freezer, MIN)
    assert len(notes.pushed()) == 1
