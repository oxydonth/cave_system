"""cave_cooling in Home Assistant, with a fake unit: the entities, the services, what is read of
the heating, the commands and their refusals, the notifications and what outlasts a restart.

Every test in which a command could be sent counts the unit's (and the switch's) calls exactly.
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.components import persistent_notification as pn
from homeassistant.components.climate import HVACMode
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.cave_cooling.const import DOMAIN, STORAGE_KEY
from custom_components.cave_cooling.logic import Stored
from custom_components.cave_cooling.runtime import CoolingRuntime
from custom_components.cave_cooling.schema import DEFAULT_TARGET, CoolingConfig, RoomConfig
from tests.cave_cooling.fakes import (
    CLIMATE,
    COOLING,
    PROBLEM,
    QUIET,
    REASON,
    RESUME,
    SCHEDULE,
    SENSOR,
    TRV,
    UNIT,
    Cooling,
)
from tests.refusals import refused
from tests.stored_copies import copies, copies_written, store_file, without_copies

ENTITIES = sorted([CLIMATE, REASON, PROBLEM, RESUME])


@pytest.fixture
async def cooling(hass: HomeAssistant, freezer: Any) -> Cooling:
    rig = Cooling(hass, freezer)
    await rig.async_setup()
    return rig


def ours(hass: HomeAssistant) -> list[str]:
    return sorted(
        entry.entity_id
        for entry in er.async_get(hass).entities.values()
        if entry.platform == DOMAIN
    )


def state(hass: HomeAssistant, entity_id: str) -> str | None:
    found = hass.states.get(entity_id)
    return None if found is None else found.state


def attribute(hass: HomeAssistant, entity_id: str, name: str) -> Any:
    found = hass.states.get(entity_id)
    return None if found is None else found.attributes.get(name)


async def cool(cooling: Cooling) -> None:
    """Start with a warm room and let the waiting time and the start delay pass."""
    await cooling.async_start()
    await cooling.advance(6 * 60)


# --- A home without cooling ---------------------------------------------------------------------


@pytest.mark.parametrize("config", [None, {"version": 1, "rooms": []}])
async def test_a_home_without_cooling_has_nothing_of_it(
    hass: HomeAssistant, cooling: Cooling, config: dict[str, Any] | None
) -> None:
    await cooling.async_start(config)
    await cooling.advance(10 * 60)
    entries = hass.config_entries.async_entries(DOMAIN)
    assert [entry.state for entry in entries] == [ConfigEntryState.LOADED]
    assert ours(hass) == []
    assert hass.states.async_entity_ids("sensor") == ["sensor.cave_bedroom_reason"]
    assert cooling.notified == []
    assert cooling.unit.calls == []


async def test_a_room_removed_from_the_configuration_leaves_nothing(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    assert ours(hass) == ENTITIES
    cooling.write(None)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert ours(hass) == []
    assert hass.states.get(CLIMATE) is None
    assert dr.async_get(hass).async_get_devices(identifiers={(DOMAIN, "cooled_room_bedroom")}) == []


# --- The entities -------------------------------------------------------------------------------


async def test_the_entities_their_ids_and_the_device_in_the_heating_rooms_area(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    assert ours(hass) == ENTITIES
    registry = er.async_get(hass)
    assert {registry.async_get(e).unique_id for e in ENTITIES} == {  # type: ignore[union-attr]
        "bedroom_cooling",
        "bedroom_reason",
        "bedroom_problem",
        "bedroom_resume",
    }
    room = hass.states.get(CLIMATE)
    assert room is not None
    assert room.state == "cool"
    assert room.attributes["hvac_modes"] == ["cool", "off"]
    assert room.attributes["temperature"] == 25.0
    assert room.attributes["current_temperature"] == 27.0
    assert room.attributes["source"] == UNIT
    assert room.attributes["reason"] == "starting"
    assert state(hass, REASON) == "starting"
    assert state(hass, PROBLEM) == "off"
    entry = registry.async_get(CLIMATE)
    assert entry is not None
    assert entry.device_id is not None
    device = dr.async_get(hass).async_get(entry.device_id)
    assert device is not None
    assert device.name == "Schlafzimmer"
    assert cooling.unit.calls == []


async def test_cooling_starts_with_one_command_and_the_entities_show_it(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cool(cooling)
    assert cooling.unit.calls == [("set_temperature", {"temperature": 24.0, "hvac_mode": "cool"})]
    assert state(hass, REASON) == "cooling"
    assert attribute(hass, CLIMATE, "hvac_action") == "cooling"
    assert attribute(hass, CLIMATE, "cooling") is True
    assert attribute(hass, CLIMATE, "unit_target") == 24.0
    assert attribute(hass, CLIMATE, "unit_reported_target") == 24.0
    assert attribute(hass, PROBLEM, "unit") == "ok"
    assert attribute(hass, PROBLEM, "radiators") == {TRV: "off"}
    assert cooling.notified == []


async def test_the_room_switched_off_and_on_in_the_ui(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cool(cooling)
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": CLIMATE, "hvac_mode": "off"}, blocking=True
    )
    await hass.async_block_till_done()
    assert cooling.unit.services() == ["set_temperature", "set_hvac_mode"]
    assert state(hass, CLIMATE) == "off"
    assert state(hass, REASON) == "room_off"
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": CLIMATE, "temperature": 23.0}, blocking=True
    )
    assert attribute(hass, CLIMATE, "temperature") == 23.0
    await hass.services.async_call("climate", "turn_on", {"entity_id": CLIMATE}, blocking=True)
    await cooling.advance(6 * 60)
    assert cooling.unit.calls[-1] == (
        "set_temperature",
        {"temperature": 22.0, "hvac_mode": "cool"},
    )


# --- What is read of the heating (C1) ---------------------------------------------------------


async def test_c1_reads_the_heating_rooms_reason_problem_sensor_and_thermostat(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    cooling.summer(trv_state="heat")
    hass.states.async_set("sensor.cave_bedroom_reason", "comfort")
    await cooling.async_start()
    await cooling.advance(10 * 60)
    assert cooling.unit.calls == []
    assert state(hass, REASON) == "heating"
    assert len(cooling.messages("heating")) == 1
    # Back to summer, but the thermostat's own entity still heats (the heating's debounce).
    cooling.summer(trv_state="heat")
    await cooling.advance(60)
    assert cooling.unit.calls == []
    assert attribute(hass, PROBLEM, "radiators") == {TRV: "heating"}
    cooling.summer()
    await cooling.advance(60)
    assert cooling.unit.services() == ["set_temperature"]


async def test_c1_a_missing_problem_sensor_counts_as_heating(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    hass.states.async_remove("binary_sensor.cave_bedroom_problem")
    await cooling.async_start()
    await cooling.advance(10 * 60)
    assert cooling.unit.calls == []
    assert attribute(hass, PROBLEM, "radiators") == {TRV: "unknown"}


async def test_c1_the_home_mode_set_to_auto_stops_the_cooling_at_once(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cool(cooling)
    hass.states.async_set("sensor.cave_bedroom_reason", "comfort")
    await hass.async_block_till_done()
    assert cooling.unit.services() == ["set_temperature", "set_hvac_mode"]
    assert state(hass, UNIT) == "off"


async def test_c7_the_occupancy_sensor_unavailable_counts_as_someone_home(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    hass.states.async_set("binary_sensor.cave_home_occupied", "unavailable")
    await cool(cooling)
    assert cooling.unit.services() == ["set_temperature"]
    hass.states.async_set("binary_sensor.cave_home_occupied", "off")
    await cooling.advance(11 * 60)
    assert cooling.unit.services() == ["set_temperature", "set_hvac_mode"]
    assert state(hass, REASON) == "away"


async def test_c6_a_missing_schedule_counts_as_on_and_a_missing_quiet_schedule_as_off(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    hass.states.async_remove(SCHEDULE)
    hass.states.async_remove(QUIET)
    await cool(cooling)
    assert cooling.unit.services() == ["set_temperature"]
    assert cooling.switch.calls == []
    messages = attribute(hass, PROBLEM, "messages")
    assert any(SCHEDULE in message for message in messages)


async def test_c6_quiet_hours_through_the_services(hass: HomeAssistant, cooling: Cooling) -> None:
    await cool(cooling)
    hass.states.async_set(QUIET, "on")
    await cooling.advance(30)
    assert cooling.unit.services() == ["set_temperature", "set_fan_mode"]
    assert cooling.switch.calls == ["turn_on"]
    hass.states.async_set(QUIET, "off")
    await cooling.advance(30)
    assert cooling.unit.calls[-1] == ("set_fan_mode", {"fan_mode": "auto"})
    assert cooling.switch.calls == ["turn_on", "turn_off"]


async def test_c3_a_fresh_room_sensor_decides_and_a_stale_one_hands_over(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    config = {"version": 1, "rooms": [{**COOLING["rooms"][0], "temperature_sensor": SENSOR}]}
    config["rooms"][0]["timing"] = {"sensor_stale": 600}
    hass.states.async_set(SENSOR, "24.0")
    await cooling.async_start(config)
    await cooling.advance(5 * 60)
    assert attribute(hass, CLIMATE, "source") == SENSOR
    assert attribute(hass, CLIMATE, "current_temperature") == 24.0
    assert cooling.unit.calls == []
    # No report for ten minutes: stale; the unit's 27 °C decides.
    await cooling.advance(6 * 60)
    assert attribute(hass, CLIMATE, "source") == UNIT
    assert state(hass, PROBLEM) == "on"
    assert len(cooling.messages("sensor")) == 1
    await cooling.advance(6 * 60)
    assert cooling.unit.services() == ["set_temperature"]


# --- C9 and C10 through Home Assistant ----------------------------------------------------------


async def test_c9_a_change_at_the_unit_holds_and_the_resume_button_and_service_end_it(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cool(cooling)
    await cooling.advance(10 * 60)
    cooling.unit.person(hvac_mode=HVACMode.OFF)
    await hass.async_block_till_done()
    assert state(hass, REASON) == "override"
    assert attribute(hass, CLIMATE, "override_until") is not None
    assert len(cooling.messages("stopped")) == 1
    await cooling.advance(30 * 60)
    assert cooling.unit.services() == ["set_temperature"]
    await hass.services.async_call("button", "press", {"entity_id": RESUME}, blocking=True)
    await cooling.advance(10)
    assert cooling.unit.services() == ["set_temperature", "set_temperature"]
    cooling.unit.person(hvac_mode=HVACMode.FAN_ONLY)
    await hass.async_block_till_done()
    assert state(hass, REASON) == "override"
    await hass.services.async_call(DOMAIN, "resume", {"entity_id": CLIMATE}, blocking=True)
    # The compressor stopped when the person chose fan only: C5's minimum off time holds first.
    await cooling.advance(4 * 60)
    assert cooling.unit.services() == ["set_temperature"] * 2
    assert state(hass, REASON) == "protection"
    await cooling.advance(2 * 60)
    assert cooling.unit.services() == ["set_temperature"] * 3


async def test_the_resume_service_refuses_what_is_not_a_cooled_room(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "resume", {"entity_id": UNIT}, blocking=True)


async def test_c10_a_command_refused_by_home_assistant_raises_the_problem_once(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    cooling.unit.fail = "not connected"
    await cool(cooling)
    await cooling.advance(30 * 60)
    assert cooling.unit.services() == ["set_temperature"]
    assert state(hass, PROBLEM) == "on"
    assert attribute(hass, PROBLEM, "unit") == "refused"


async def test_c10_an_unconfirmed_command_is_resent_then_unresponsive(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    cooling.unit.lose = True
    await cool(cooling)
    await cooling.advance(7 * 60)
    assert cooling.unit.services() == ["set_temperature"] * 3
    assert attribute(hass, PROBLEM, "unit") == "unresponsive"
    assert len(cooling.messages("unresponsive")) == 1


async def test_c8_an_unavailable_unit_is_sent_nothing_and_notified_after_the_grace(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    cooling.unit.set_available(False)
    await cooling.advance(20 * 60)
    assert cooling.unit.calls == []
    assert state(hass, REASON) == "unreachable"
    assert state(hass, PROBLEM) == "on"
    assert len(cooling.messages("unreachable")) == 1
    cooling.unit.set_available(True)
    await hass.async_block_till_done()
    assert len(cooling.messages("unreachable")) == 2
    assert cooling.notified
    assert not [call for call in cooling.notified if "later" in call.data], "it comes at once"


async def test_notifications_fall_back_to_a_persistent_notification(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    hass.services.async_remove("script", "cave_notify")
    hass.states.async_set("select.cave_home_mode", "auto")
    hass.states.async_set("sensor.cave_bedroom_reason", "comfort")
    await cooling.async_start()
    await cooling.advance(10 * 60)
    notifications = pn._async_get_or_create_notifications(hass)
    assert "cave_cooling_bedroom_heating" in notifications


# --- C11: what outlasts a restart -------------------------------------------------------------


async def test_c11_a_reload_with_the_unit_cooling_sends_nothing_and_keeps_the_override(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cool(cooling)
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": CLIMATE, "temperature": 24.5}, blocking=True
    )
    await cooling.advance(30)
    cooling.unit.person(target_temperature=21.0)
    await hass.async_block_till_done()
    until = attribute(hass, CLIMATE, "override_until")
    calls = list(cooling.unit.calls)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await cooling.advance(30 * 60)
    assert cooling.unit.calls == calls
    assert attribute(hass, CLIMATE, "override_until") == until
    assert attribute(hass, CLIMATE, "temperature") == 24.5
    assert state(hass, REASON) == "override"


async def test_a_started_event_before_home_assistant_has_started_is_no_start(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    """The core's state says whether Home Assistant has started, not the event; the start that
    follows is still heard."""
    hass.set_state(CoreState.starting)
    await cooling.async_start()
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await cooling.advance(900, step=60)
    assert state(hass, REASON) == "starting"
    assert cooling.unit.calls == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await cooling.advance(900, step=60)
    assert state(hass, REASON) != "starting"
    assert cooling.unit.calls != []


async def restart_with_the_schedules_late(
    hass: HomeAssistant, *, schedule: str, quiet: str
) -> None:
    """Home Assistant restarts and sets cave_cooling up before the schedules exist (a missing
    one counts as on, a missing quiet schedule as off); they appear, then it has started."""
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_remove(SCHEDULE)
    hass.states.async_remove(QUIET)
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set(SCHEDULE, schedule)
    hass.states.async_set(QUIET, quiet)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()


async def test_c11_a_restart_with_the_schedules_appearing_late_keeps_the_override(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    """The person cools by hand while the schedule is off: an override that the schedule's next
    change ends (C9). The schedule missing for a moment at the restart is no change."""
    hass.states.async_set(SCHEDULE, "off")
    await cool(cooling)
    assert cooling.unit.calls == []
    cooling.unit.person(hvac_mode=HVACMode.COOL, target_temperature=21.0)
    await hass.async_block_till_done()
    assert state(hass, REASON) == "override"
    until = attribute(hass, CLIMATE, "override_until")
    await restart_with_the_schedules_late(hass, schedule="off", quiet="off")
    await cooling.advance(10 * 60)
    assert state(hass, REASON) == "override"
    assert attribute(hass, CLIMATE, "override_until") == until
    assert cooling.unit.calls == []


async def test_c11_a_restart_in_quiet_hours_with_the_schedules_appearing_late_keeps_the_fan(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    """Quiet hours set the silent fan; across a restart, during which the quiet schedule is
    missing for a moment, the fan to restore stays the one from before quiet hours (C6)."""
    await cool(cooling)
    hass.states.async_set(QUIET, "on")
    await cooling.advance(30)
    assert cooling.unit.services() == ["set_temperature", "set_fan_mode"]
    assert cooling.switch.calls == ["turn_on"]
    await restart_with_the_schedules_late(hass, schedule="on", quiet="on")
    await cooling.advance(5 * 60)
    assert cooling.unit.services() == ["set_temperature", "set_fan_mode"]
    hass.states.async_set(QUIET, "off")
    await cooling.advance(30)
    assert cooling.unit.calls[-1] == ("set_fan_mode", {"fan_mode": "auto"})
    assert cooling.switch.calls == ["turn_on", "turn_off"]


@pytest.mark.parametrize(
    ("stored", "reason", "calls", "until", "warned"),
    [
        ({"override_until": 3 * 86400.0}, "override", [], 6 * 3600.0, True),
        ({"last_stop": 3 * 86400.0}, "cooling", ["set_temperature"], None, True),
        ({"override_until": 2 * 3600.0}, "override", [], 2 * 3600.0, False),
    ],
    ids=["override three days ahead", "stop three days ahead", "override within override_max"],
)
async def test_c11_a_restored_moment_further_ahead_than_it_can_last_is_bounded(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    stored: dict[str, float],
    reason: str,
    calls: list[str],
    until: float | None,
    warned: bool,
) -> None:
    """Issues #169 and #188: moments stored by a clock that was days ahead, read at the start.
    The override is cut to end ``override_max`` (6 hours) from now, and the stop counts as just
    now, so the warm room cools once the waiting time, the start delay and min_off have passed;
    an override that can be real is kept as it was."""
    now = dt_util.utcnow().timestamp()
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"rooms": {"bedroom": {key: now + value for key, value in stored.items()}}},
    }
    await cool(cooling)
    assert state(hass, REASON) == reason
    assert cooling.unit.services() == calls
    assert ("room bedroom:" in caplog.text) is warned
    if until is not None:
        shown = hass.states.get(CLIMATE)
        assert shown is not None
        ends = dt_util.parse_datetime(shown.attributes["override_until"])
        assert ends is not None
        assert now + until <= ends.timestamp() <= now + until + 60


async def test_a_reload_of_an_unchanged_file_changes_nothing_and_an_invalid_one_is_refused(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cool(cooling)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    runtime = entry.runtime_data
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    assert entry.runtime_data is runtime
    bad = {"version": 1, "rooms": [{**COOLING["rooms"][0], "heating_room": "attic"}]}
    cooling.write(bad)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "reload", blocking=True)
    assert entry.runtime_data is runtime
    assert cooling.unit.services() == ["set_temperature"]


async def test_an_invalid_applied_file_at_start_raises_a_repair_notice(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    cooling.write({"version": 1, "rooms": [{"id": "x"}]})

    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()
    assert ours(hass) == []
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "applied_file_invalid")
    assert issue is not None
    assert 'field "name"' in (issue.translation_placeholders or {})["errors"]


REFUSED = (
    "cave_cooling refused its applied file cave/.applied/cooling.yaml: "
    "Home Assistant's repair notice of it says why"
)


@pytest.mark.parametrize(
    "heating", [None, {"version": 1, "rooms": []}], ids=["invalid", "room_not_in_heating"]
)
async def test_healthy_sees_an_applied_copy_refused_until_a_valid_one_is_reloaded(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_client: ClientSessionGenerator,
    heating: dict[str, Any] | None,
) -> None:
    """Concept section 4.5: the entry is loaded, with no cooling; `cave`'s question over the REST
    API finds the refusal, and no longer once a valid copy is applied."""
    if heating is None:
        cooling.write({"version": 1, "rooms": [{"id": "x"}]})
    else:
        cooling.write(COOLING, heating=heating)
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert await refused(hass, hass_client, DOMAIN) == [REFUSED]
    cooling.write(COOLING)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert ours(hass) == ENTITIES
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_healthy_sees_no_refusal_without_cooling(
    hass: HomeAssistant, cooling: Cooling, hass_client: ClientSessionGenerator
) -> None:
    await cooling.async_start(None)
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_the_heating_yaml_it_reads_is_the_applied_one(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    cooling.write(COOLING, heating={"version": 1, "rooms": []})

    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()
    # heating_room "bedroom" is not a room of the applied heating.yaml any more.
    assert ours(hass) == []
    assert ir.async_get(hass).async_get_issue(DOMAIN, "applied_file_invalid") is not None


# --- C1 with the automatic summer mode of section 5.7 (work package 32) -------------------------


async def test_c1_holds_when_the_summer_mode_sets_the_home_mode_off_and_back(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    """The summer mode's ``off`` is a change of the home mode like a hand change: the room cools
    only once its thermostat has confirmed off, and stops at once when the mode returns to auto."""
    hass.states.async_set("select.cave_home_mode", "auto", {"set_by": "hand"})
    hass.states.async_set("sensor.cave_bedroom_reason", "comfort")
    hass.states.async_set("binary_sensor.cave_bedroom_problem", "off", {"thermostats": {TRV: "ok"}})
    hass.states.async_set(TRV, "heat", {"hvac_modes": ["heat", "off"], "min_temp": 8})
    await cooling.async_start()
    await cooling.advance(10 * 60)
    assert cooling.unit.calls == []
    # Just after midnight the summer mode sets off; the heating sends the thermostat off.
    hass.states.async_set("select.cave_home_mode", "off", {"set_by": "summer"})
    hass.states.async_set("sensor.cave_bedroom_reason", "summer")
    hass.states.async_set(
        "binary_sensor.cave_bedroom_problem", "on", {"thermostats": {TRV: "pending"}}
    )
    await cooling.advance(10 * 60)
    assert cooling.unit.calls == []
    assert attribute(hass, PROBLEM, "radiators") == {TRV: "pending"}
    assert state(hass, REASON) == "heating"
    # The FRITZ! thermostat confirms after some minutes.
    hass.states.async_set("binary_sensor.cave_bedroom_problem", "off", {"thermostats": {TRV: "ok"}})
    hass.states.async_set(TRV, "off", {"hvac_modes": ["heat", "off"], "min_temp": 8})
    await cooling.advance(30)
    assert cooling.unit.calls == [("set_temperature", {"temperature": 24.0, "hvac_mode": "cool"})]
    # Three days without weather: the season becomes unknown and the summer mode's off becomes
    # auto (S7). Cooling ends at once, before min_run.
    hass.states.async_set("select.cave_home_mode", "auto", {"set_by": "summer"})
    hass.states.async_set("sensor.cave_bedroom_reason", "comfort")
    await hass.async_block_till_done()
    assert cooling.unit.calls[1:] == [("set_hvac_mode", {"hvac_mode": "off"})]
    assert state(hass, REASON) == "heating"


# --- Stored state that cannot be read (issue #166) ---------------------------------------------


def reported_parts(hass: HomeAssistant) -> str | None:
    """The parts the repair notice ``stored_state_unreadable`` names, or ``None``."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    return (
        None if issue is None else without_copies((issue.translation_placeholders or {})["parts"])
    )


def stored_target(target: float, **room: Any) -> dict[str, Any]:
    return {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"rooms": {"bedroom": {"target": target, **room}}},
    }


async def test_a_state_file_of_another_version_starts_the_rooms_anew_and_is_reported(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_storage: dict[str, Any],
    hass_client: ClientSessionGenerator,
) -> None:
    hass_storage[STORAGE_KEY] = {**stored_target(22.0), "version": 2}
    await cooling.async_start()
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert hass.states.get(CLIMATE).attributes["temperature"] == 25.0  # type: ignore[union-attr]
    assert reported_parts(hass) == f"- {STORAGE_KEY} (UnsupportedStorageVersionError)"
    assert await refused(hass, hass_client, DOMAIN) == []


def broken_rooms(monkeypatch: pytest.MonkeyPatch) -> None:
    """A room's part marked ``broken`` cannot be read."""
    original = Stored.from_dict.__func__  # type: ignore[attr-defined]

    def from_dict(cls: type[Stored], data: object) -> Stored:
        if isinstance(data, dict) and data.get("broken"):
            raise RuntimeError("a part nothing foresaw")
        return original(cls, data)  # type: ignore[no-any-return]

    monkeypatch.setattr(Stored, "from_dict", classmethod(from_dict))


async def test_a_rooms_part_that_cannot_be_read_starts_that_room_anew(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    broken_rooms(monkeypatch)
    original = store_file(hass.config.config_dir, hass_storage, stored_target(22.0, broken=True))
    await cooling.async_start()
    await copies_written(hass)
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert hass.states.get(CLIMATE).attributes["temperature"] == 25.0  # type: ignore[union-attr]
    assert reported_parts(hass) == f"- {STORAGE_KEY}: room bedroom (RuntimeError)"
    [kept] = copies(hass.config.config_dir, STORAGE_KEY)
    assert kept.read_bytes() == original


async def test_the_other_rooms_keep_their_parts(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the room whose part cannot be read starts from its first-start values."""
    broken_rooms(monkeypatch)
    rooms = tuple(
        RoomConfig(id=room_id, name=room_id.title(), unit=f"climate.{room_id}_unit")
        for room_id in ("bedroom", "office")
    )
    stored = {"rooms": {"bedroom": {"target": 22.0, "broken": True}, "office": {"target": 22.0}}}
    controller = CoolingRuntime(hass, CoolingConfig(rooms=rooms), stored)
    targets = {room_id: logic.target for room_id, logic in controller.rooms.items()}
    assert targets == {"bedroom": DEFAULT_TARGET, "office": 22.0}
    assert reported_parts(hass) == f"- {STORAGE_KEY}: room bedroom (RuntimeError)"
