"""cave_garage in Home Assistant, with a fake relay: the entities, the commands and their refusals,
the notifications, the storage, rule G9's kinds and the conditions' reports (concept 13).

Every test in which an impulse could be sent counts the relay's ``turn_on`` commands exactly.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import AsyncGenerator
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components import persistent_notification as pn
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.cave_garage import storage
from custom_components.cave_garage import stored as garage_stored
from custom_components.cave_garage.const import DOMAIN
from tests.cave_garage.fakes import (
    BASE,
    CAR,
    CONTACT,
    PHONE,
    RELAY,
    ROUTER,
    WITH_ARRIVAL,
    Garage,
)
from tests.refusals import refused
from tests.stored_copies import copies, without_copies

COVER = "cover.cave_garage_door"
SWITCH = "switch.cave_garage_arrival_opening"
PROBLEM = "binary_sensor.cave_garage_problem"
BUTTON = "button.cave_garage_clear_problem"


@pytest.fixture
async def garage(hass: HomeAssistant, freezer: Any) -> AsyncGenerator[Garage]:
    rig = Garage(hass, freezer)
    await rig.async_setup()
    yield rig
    rig.relay.cancel_timer()


def state(hass: HomeAssistant, entity_id: str) -> str | None:
    found = hass.states.get(entity_id)
    return None if found is None else found.state


def ours(hass: HomeAssistant) -> list[str]:
    return sorted(
        entry.entity_id
        for entry in er.async_get(hass).entities.values()
        if entry.platform == DOMAIN
    )


# --- A home without a garage door -------------------------------------------------------------


async def test_a_home_without_a_garage_door_has_nothing_of_it(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(None)
    entries = hass.config_entries.async_entries(DOMAIN)
    assert [entry.state for entry in entries] == [ConfigEntryState.LOADED]
    assert ours(hass) == []
    assert hass.states.async_entity_ids("cover") == []
    assert garage.notified == []
    assert garage.relay.on_commands == 0


async def test_a_door_removed_from_the_configuration_leaves_nothing(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(WITH_ARRIVAL)
    assert ours(hass) == [PROBLEM, BUTTON, COVER, SWITCH]
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1
    garage.write(None)
    # Deprecated, and gone with Home Assistant 2027.8: the lookup names the config entry.
    with patch.object(dr.DeviceRegistry, "async_get_device", side_effect=AssertionError):
        await hass.services.async_call(DOMAIN, "reload", blocking=True)
        await hass.async_block_till_done()
    assert ours(hass) == []
    assert dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id) == []
    assert hass.states.get(COVER) is None
    assert garage.relay.on_commands == 0


# --- The entities -----------------------------------------------------------------------------


async def test_the_entities_and_their_ids(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(WITH_ARRIVAL)
    assert ours(hass) == [PROBLEM, BUTTON, COVER, SWITCH]
    cover = hass.states.get(COVER)
    assert cover is not None
    assert cover.state == "closed"
    assert cover.attributes["device_class"] == "garage"
    assert cover.attributes["supported_features"] == 1  # open only: no light barrier
    assert cover.attributes["light_barrier"] is False
    assert state(hass, SWITCH) == "off"  # off after the install
    assert state(hass, PROBLEM) == "off"
    registry = er.async_get(hass)
    assert {registry.async_get(e).unique_id for e in ours(hass)} == {  # type: ignore[union-attr]
        "garage_door",
        "arrival_opening",
        "problem",
        "clear_problem",
    }
    assert garage.relay.on_commands == 0


async def test_the_door_names_the_phones_and_the_arrival_entity_of_the_file(
    hass: HomeAssistant, garage: Garage
) -> None:
    """What the notification package reads to keep reporting the phones the door relies on."""
    await garage.async_start({**WITH_ARRIVAL, "phones": [PHONE, "device_tracker.anna_phone"]})
    cover = hass.states.get(COVER)
    assert cover is not None
    assert cover.attributes["phones"] == [PHONE, "device_tracker.anna_phone"]
    assert cover.attributes["arrival_entity"] == PHONE
    entity = next(
        entity
        for entity in hass.data["entity_components"]["cover"].entities
        if entity.entity_id == COVER
    )
    assert {"phones", "arrival_entity"} <= entity._Entity__combined_unrecorded_attributes


async def test_the_switch_exists_only_with_an_arrival_block(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    assert SWITCH not in ours(hass)
    assert garage.relay.on_commands == 0
    cover = hass.states.get(COVER)
    assert cover is not None
    assert cover.attributes["phones"] == [PHONE]
    assert cover.attributes["arrival_entity"] is None


async def test_with_a_light_barrier_closing_is_offered(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start({**BASE, "light_barrier": True})
    cover = hass.states.get(COVER)
    assert cover is not None
    assert cover.attributes["supported_features"] == 3
    assert garage.relay.on_commands == 0


async def test_the_cover_follows_the_contact(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(BASE)
    garage.contact(closed=False)
    await hass.async_block_till_done()
    assert state(hass, COVER) == "open"
    garage.contact(closed=None)
    await hass.async_block_till_done()
    assert state(hass, COVER) == "unknown"
    assert garage.relay.on_commands == 0


# --- Commands ---------------------------------------------------------------------------------


async def test_opening_sends_one_impulse_and_the_relays_off(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    garage.relay.on_impulse = lambda: garage.contact(closed=False)
    await garage.open()
    assert garage.relay.on_commands == 1
    assert state(hass, COVER) == "opening"
    await garage.advance(2)
    assert garage.relay.off_commands == 0  # the relay's own off after one second came
    await garage.advance(1)
    assert garage.relay.off_commands == 1  # then the system's, at 2.5 s (G7)
    await garage.advance(18)
    assert state(hass, COVER) == "open"
    cover = hass.states.get(COVER)
    assert cover is not None
    assert cover.attributes["last_command"] == "open"
    assert cover.attributes["last_command_by"] == "person"
    assert garage.relay.on_commands == 1


async def test_a_refused_command_fails_with_its_reason_and_sends_nothing(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    garage.contact(closed=False)
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_not_closed"
    assert "not closed" in str(caught.value)
    cover = hass.states.get(COVER)
    assert cover is not None
    assert "not closed" in cover.attributes["last_refusal"]
    assert garage.relay.on_commands == 0


async def test_closing_is_refused_by_home_assistant_without_a_light_barrier(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    garage.contact(closed=False)
    with pytest.raises(HomeAssistantError):
        await garage.close()
    assert garage.relay.on_commands == 0


async def test_no_phone_at_home_refuses_the_command(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(BASE)
    hass.states.async_set(PHONE, "not_home", ROUTER)
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_no_phone_home"
    hass.states.async_set(PHONE, "unavailable")
    with pytest.raises(ServiceValidationError):
        await garage.open()
    assert garage.relay.on_commands == 0


async def test_a_command_right_after_the_start_waits_one_travel_time(
    hass: HomeAssistant, garage: Garage
) -> None:
    garage.write(BASE)
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_waiting"
    await garage.advance(20)
    await garage.open()
    assert garage.relay.on_commands == 1


async def test_an_impulse_that_fails_counts_as_sent(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(BASE)
    garage.relay.fail = "the connection dropped"
    with pytest.raises(HomeAssistantError) as caught:
        await garage.open()
    assert caught.value.translation_key == "impulse_failed"
    garage.relay.fail = None
    with pytest.raises(ServiceValidationError) as refused:
        await garage.open()
    assert refused.value.translation_key == "refused_travel_time"
    assert garage.relay.on_commands == 0
    # The door did not move, so the check raises the problem (G2).
    await garage.advance(10)
    assert state(hass, PROBLEM) == "on"


# --- The problem ------------------------------------------------------------------------------


async def test_a_problem_is_notified_kept_across_a_restart_and_cleared_by_a_person(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    await garage.open()  # the fake door does not move: the contact stays closed
    await garage.advance(10)
    assert state(hass, PROBLEM) == "on"
    problem = hass.states.get(PROBLEM)
    assert problem is not None
    assert "still said closed" in problem.attributes["messages"][0]
    (message,) = garage.messages("cave_garage_problem")
    assert "rule G2" in message
    assert garage.stored("cave_garage.state")["problem"]
    # A notification carries a text and nothing that could move the door.
    for call in garage.notified:
        assert set(call.data) == {"title", "message", "notification_id", "copy"}
    # A reload with a changed file is a start: the problem stays, and the UI is shown it again
    # without a phone copy.
    garage.write({**BASE, "open_alert_after": 300})
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await garage.advance(21)
    assert state(hass, PROBLEM) == "on"
    assert garage.notified[-1].data["copy"] is False
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_problem"
    await hass.services.async_call("button", "press", {"entity_id": BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert state(hass, PROBLEM) == "off"
    assert garage.stored("cave_garage.state")["problem"] == []
    await garage.open()
    assert garage.relay.on_commands == 2


async def test_the_relay_on_by_itself_raises_the_problem(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    garage.relay.switch_on_by_itself()
    await hass.async_block_till_done()
    assert state(hass, PROBLEM) == "on"
    assert garage.relay.on_commands == 0


# --- The switch for arrival opening -----------------------------------------------------------


async def test_the_switch_is_stored_at_every_change(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(WITH_ARRIVAL)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    assert garage.stored("cave_garage.arrival_opening") == {"on": True}
    assert state(hass, SWITCH) == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    assert garage.stored("cave_garage.arrival_opening") == {"on": False}
    assert garage.relay.on_commands == 0


@pytest.mark.parametrize(
    ("stored", "expected"),
    [({"on": True}, "on"), ({"on": "yes"}, "off"), (None, "off"), ("garbage", "off")],
)
async def test_the_switch_is_off_unless_its_stored_value_says_on(
    hass: HomeAssistant,
    garage: Garage,
    stored: Any,
    expected: str,
) -> None:
    if stored is not None:
        garage.store("cave_garage.arrival_opening", stored)
    await garage.async_start(WITH_ARRIVAL)
    assert state(hass, SWITCH) == expected
    assert garage.relay.on_commands == 0


async def test_the_switch_is_off_when_its_file_cannot_be_read(
    hass: HomeAssistant, garage: Garage
) -> None:
    garage.storage_file("cave_garage.arrival_opening").write_text("{ not json")
    await garage.async_start(WITH_ARRIVAL)
    assert state(hass, SWITCH) == "off"
    assert garage.relay.on_commands == 0


# --- The arrival through Home Assistant -------------------------------------------------------


async def arrive(hass: HomeAssistant, garage: Garage, *, report_car: bool = True) -> None:
    hass.states.async_set(CAR, "on")
    await garage.advance(5)
    hass.states.async_set(PHONE, "not_home", ROUTER)
    await garage.advance(15 * 60, step=60)
    if report_car:
        # The app reports the car connection again, unchanged: Home Assistant moves only its
        # last_reported, and fires state_reported.
        hass.states.async_set(CAR, "on")
        await hass.async_block_till_done()
    hass.states.async_set(PHONE, "home", ROUTER)
    await garage.advance(30)


async def test_an_arrival_opens_once_and_says_so(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(WITH_ARRIVAL)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await arrive(hass, garage)
    assert garage.relay.on_commands == 1
    assert "opened because a phone arrived" in garage.messages("cave_garage_arrival")[-1]
    cover = hass.states.get(COVER)
    assert cover is not None
    assert cover.attributes["last_command_by"] == "arrival"
    await garage.advance(3600, step=60)
    assert garage.relay.on_commands == 1


async def test_an_unchanged_report_before_the_departure_is_stale(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(WITH_ARRIVAL)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await arrive(hass, garage, report_car=False)
    assert garage.relay.on_commands == 0
    assert garage.messages("cave_garage_arrival") == []


async def test_a_gps_tracker_is_refused_without_a_light_barrier(
    hass: HomeAssistant, garage: Garage
) -> None:
    hass.states.async_set(PHONE, "home", {"source_type": "gps", "gps_accuracy": 5})
    await garage.async_start(WITH_ARRIVAL)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"refused_kind_{PHONE}")
    assert issue is not None
    assert issue.translation_placeholders is not None
    assert "gps" in issue.translation_placeholders["reason"]
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_no_phone_home"
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    hass.states.async_set(CAR, "on")
    hass.states.async_set(PHONE, "not_home", {"source_type": "gps"})
    await garage.advance(15 * 60, step=60)
    hass.states.async_set(CAR, "on")
    hass.states.async_set(PHONE, "home", {"source_type": "gps", "gps_accuracy": 5})
    await garage.advance(30)
    assert garage.relay.on_commands == 0
    # Corrected (a router's tracker): the issue goes, and the phone counts.
    hass.states.async_set(PHONE, "home", ROUTER)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"refused_kind_{PHONE}") is None
    await garage.open()
    assert garage.relay.on_commands == 1


async def _wifi_helper(hass: HomeAssistant, template: str, sensor_unique: str) -> str:
    """A mobile_app Wi-Fi sensor in the registry and a template helper reading it."""
    registry = er.async_get(hass)
    sensor = registry.async_get_or_create(
        "sensor", "mobile_app", f"webhook123_{sensor_unique}", suggested_object_id="max_phone_wifi"
    )
    hass.states.async_set(sensor.entity_id, "Home")
    entry = MockConfigEntry(
        domain="template",
        options={
            "name": "Max phone home wifi",
            "template_type": "binary_sensor",
            "state": template,
        },
        title="Max phone home wifi",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    helpers = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert len(helpers) == 1
    return helpers[0].entity_id


@pytest.mark.parametrize(
    ("template", "sensor_unique", "accepted"),
    [
        ("{{ is_state('sensor.max_phone_wifi', 'Home') }}", "wifi_connection", True),
        ("{{ states('sensor.max_phone_wifi') == 'Home' }}", "connectivity_ssid", True),
        ("{{ is_state('sensor.max_phone_wifi', 'Home') }}", "battery_level", False),
        (
            "{{ is_state('sensor.max_phone_wifi', 'Home') or is_state('person.max', 'home') }}",
            "wifi_connection",
            False,
        ),
        ("{{ states.sensor.max_phone_wifi.state == 'Home' }}", "wifi_connection", False),
    ],
)
async def test_the_wifi_helper_is_recognised_and_nothing_else(
    hass: HomeAssistant,
    garage: Garage,
    template: str,
    sensor_unique: str,
    accepted: bool,
) -> None:
    helper = await _wifi_helper(hass, template, sensor_unique)
    config = {**BASE, "phones": [helper]}
    await garage.async_start(config)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"refused_kind_{helper}")
    if accepted:
        assert issue is None
        await garage.open()
        assert garage.relay.on_commands == 1
    else:
        assert issue is not None
        with pytest.raises(ServiceValidationError):
            await garage.open()
        assert garage.relay.on_commands == 0


async def test_an_input_boolean_is_not_the_wifi_helper(hass: HomeAssistant, garage: Garage) -> None:
    hass.states.async_set("binary_sensor.someone_home", "on")
    await garage.async_start({**BASE, "phones": ["binary_sensor.someone_home"]})
    assert ir.async_get(hass).async_get_issue(DOMAIN, "refused_kind_binary_sensor.someone_home")
    with pytest.raises(ServiceValidationError):
        await garage.open()
    assert garage.relay.on_commands == 0


# --- The applied file -------------------------------------------------------------------------


async def test_an_invalid_applied_file_means_no_door_and_a_repair_notice(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start({**BASE, "relay": "light.garage"})
    assert ours(hass) == []
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "applied_file_invalid")
    assert issue is not None
    assert garage.relay.on_commands == 0


async def test_healthy_sees_an_applied_copy_refused_until_a_valid_one_is_reloaded(
    hass: HomeAssistant, garage: Garage, hass_client: ClientSessionGenerator
) -> None:
    """Concept section 4.5: the entry is loaded, with no door; `cave`'s question over the REST
    API finds the refusal, and no longer once a valid copy is applied."""
    await garage.async_start({**BASE, "travel_time": 0})
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert await refused(hass, hass_client, DOMAIN) == [
        "cave_garage refused its applied file cave/.applied/garage.yaml: "
        "Home Assistant's repair notice of it says why"
    ]
    garage.write(BASE)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert state(hass, COVER) is not None
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_healthy_sees_no_refusal_without_a_garage_door(
    hass: HomeAssistant, garage: Garage, hass_client: ClientSessionGenerator
) -> None:
    await garage.async_start(None)
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_a_reload_with_an_invalid_file_keeps_the_running_door(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    garage.write({**BASE, "travel_time": 0})
    with pytest.raises(ServiceValidationError) as caught:
        await hass.services.async_call(DOMAIN, "reload", blocking=True)
    assert "travel_time" in str(caught.value)
    assert state(hass, COVER) == "closed"
    await garage.open()
    assert garage.relay.on_commands == 1


async def test_the_flow_from_the_ui_explains_the_file(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(None)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "abort"
    assert result["reason"] == "configured_by_file"
    assert garage.relay.on_commands == 0


def test_the_translations_have_every_refusal() -> None:
    root = Path(__file__).resolve().parents[2] / "custom_components" / "cave_garage"
    for language in ("en", "de"):
        exceptions = json.loads((root / "translations" / f"{language}.json").read_text())[
            "exceptions"
        ]
        for key in (
            "problem",
            "no_close",
            "starting",
            "contact_unknown",
            "travel_time",
            "waiting",
            "not_closed",
            "closed",
            "no_phone_home",
        ):
            assert f"refused_{key}" in exceptions, (language, key)


async def test_relay_and_contact_names(hass: HomeAssistant, garage: Garage) -> None:
    """The fake devices stand where the Shelly's entities stand (WP21's recorded IDs)."""
    assert RELAY == "switch.garage"
    assert CONTACT == "binary_sensor.garage_input_0"
    assert state(hass, CONTACT) == "on"
    assert CAR.startswith("binary_sensor.")
    assert garage.relay.on_commands == 0


# --- Round 1 of the review --------------------------------------------------------------------


async def test_the_switch_is_cleared_when_the_arrival_rule_is_taken_out(
    hass: HomeAssistant, garage: Garage
) -> None:
    """A rule configured later starts off, as after the install (13.4)."""
    await garage.async_start(WITH_ARRIVAL)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    garage.write(BASE)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert not garage.storage_file("cave_garage.arrival_opening").exists()
    garage.write(WITH_ARRIVAL)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert state(hass, SWITCH) == "off"
    assert garage.relay.on_commands == 0


async def test_a_switch_that_cannot_be_stored_is_not_switched_on_and_off_stays_off(
    hass: HomeAssistant, garage: Garage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await garage.async_start(WITH_ARRIVAL)

    def full_disk(*args: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("custom_components.cave_garage.storage.write", full_disk)
    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    assert caught.value.translation_key == "switch_not_stored"
    assert state(hass, SWITCH) == "off"
    monkeypatch.undo()
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    monkeypatch.setattr("custom_components.cave_garage.storage.write", full_disk)
    # Turning off: off at once, and the file removed, which reads as off after a restart.
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    assert state(hass, SWITCH) == "off"
    assert not garage.storage_file("cave_garage.arrival_opening").exists()
    assert garage.relay.on_commands == 0


async def test_a_damaged_state_file_is_a_standing_problem(
    hass: HomeAssistant, garage: Garage
) -> None:
    garage.storage_file("cave_garage.state").write_text("{ not json")
    await garage.async_start(BASE)
    assert state(hass, PROBLEM) == "on"
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_problem"
    assert garage.relay.on_commands == 0


def reported_parts(hass: HomeAssistant) -> str | None:
    """The parts the repair notice ``stored_state_unreadable`` names, or ``None``."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    return (
        None if issue is None else without_copies((issue.translation_placeholders or {})["parts"])
    )


def of_version(garage: Garage, key: str, version: int, data: Any) -> None:
    document = {"version": version, "minor_version": 1, "key": key, "data": data}
    garage.storage_file(key).write_text(json.dumps(document), encoding="utf-8")


async def test_a_state_file_of_another_version_is_a_standing_problem_and_reported(
    hass: HomeAssistant, garage: Garage
) -> None:
    """Issue #166: what another release meant by its file is not known, so the door does what
    it does for a damaged file (G2), and the file is reported like every other part."""
    of_version(garage, "cave_garage.state", 2, {"problem": []})
    original = garage.storage_file("cave_garage.state").read_bytes()
    await garage.async_start(BASE)
    assert state(hass, PROBLEM) == "on"
    with pytest.raises(ServiceValidationError):
        await garage.open()
    assert garage.relay.on_commands == 0
    assert reported_parts(hass) == (
        "- cave_garage.state, which stands as the door's problem (damaged, or of another version)"
    )
    [kept] = copies(hass.config.config_dir, "cave_garage.state")
    assert kept.read_bytes() == original


async def test_the_doors_copy_is_written_before_the_door_starts(
    hass: HomeAssistant, garage: Garage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The set-up waits for the copy: the door, whose writes go to the same file, starts only
    after it (the copy is taken from the disk, there are no bytes read before)."""
    of_version(garage, "cave_garage.state", 2, {"problem": []})
    original = garage.storage_file("cave_garage.state").read_bytes()
    seen: list[Any] = []
    keep = garage_stored._keep

    def slow_keep(*args: Any) -> None:
        time.sleep(0.3)
        entries = hass.config_entries.async_entries(DOMAIN)
        seen.append(getattr(entries[0], "runtime_data", None) if entries else None)
        keep(*args)

    monkeypatch.setattr(garage_stored, "_keep", slow_keep)
    await garage.async_start(BASE)
    assert seen == [None], "the door had not started when the copy was written"
    [kept] = copies(hass.config.config_dir, "cave_garage.state")
    assert kept.read_bytes() == original


async def test_a_switch_file_of_another_version_is_off_and_reported(
    hass: HomeAssistant, garage: Garage
) -> None:
    garage.store("cave_garage.state", {"problem": []})
    of_version(garage, "cave_garage.arrival_opening", 2, {"on": True})
    await garage.async_start(WITH_ARRIVAL)
    assert state(hass, SWITCH) == "off"
    assert state(hass, PROBLEM) == "off"
    assert reported_parts(hass) == "- cave_garage.arrival_opening (damaged, or of another version)"


async def test_a_problem_is_stored_before_it_is_notified_and_a_failing_script_is_survived(
    hass: HomeAssistant, garage: Garage
) -> None:
    seen: list[Any] = []

    async def broken_script(call: Any) -> None:
        # What was stored when the notification went out.
        seen.append(garage.stored("cave_garage.state"))
        raise RuntimeError("a script that fails in a way of its own")

    hass.services.async_register("script", "cave_notify", broken_script)
    shown: dict[str, Any] = {}

    def update(kind: Any, notifications: dict[str, Any]) -> None:
        shown.update(notifications)

    pn.async_register_callback(hass, update)
    await garage.async_start(BASE)
    garage.relay.switch_on_by_itself()
    await hass.async_block_till_done()
    assert state(hass, PROBLEM) == "on"
    assert seen
    assert seen[0]["problem"]  # stored before the notification went out
    # The script failed in a way of its own: the notification is shown in the UI all the same.
    assert "cave_garage_problem" in shown
    assert garage.relay.on_commands == 0


async def test_a_reload_within_an_impulse_sends_its_off_and_keeps_its_check(
    hass: HomeAssistant, garage: Garage
) -> None:
    """``./cave apply`` reloads within the pulse: the off is sent before the stop, the new start
    finds the relay off (no false problem), and the check goes on (the door did not move)."""
    garage.relay.auto_off = None  # the off can only be the system's
    await garage.async_start(BASE)
    await garage.open()
    garage.write({**BASE, "open_alert_after": 300})  # a changed file: the controller restarts
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert garage.relay.off_commands == 1
    assert state(hass, "switch.garage") == "off"
    await garage.advance(25)
    problem = hass.states.get(PROBLEM)
    assert problem is not None
    assert problem.state == "on"
    assert len(problem.attributes["messages"]) == 1
    assert "was interrupted by a stop" in problem.attributes["messages"][0]
    assert garage.relay.on_commands == 1


async def test_an_event_alone_is_neither_a_stop_nor_a_start(
    hass: HomeAssistant, garage: Garage
) -> None:
    """The core's state says whether Home Assistant stops or has started. Within an impulse a stop
    event changes nothing, a real stop sends the off (G7)."""
    garage.relay.auto_off = None  # the off can only be the system's
    hass.set_state(CoreState.starting)
    await garage.async_start(BASE)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await garage.advance(60)
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_starting"
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await garage.advance(60)
    await garage.open()
    assert (garage.relay.on_commands, garage.relay.off_commands) == (1, 0)

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert garage.relay.off_commands == 0
    hass.set_state(CoreState.stopping)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert garage.relay.off_commands == 1
    hass.set_state(CoreState.running)


async def test_an_entity_that_did_not_get_its_id_raises_a_repair_notice(
    hass: HomeAssistant, garage: Garage
) -> None:
    """A heating room with the id garage has binary_sensor.cave_garage_problem already."""
    hass.states.async_set(PROBLEM, "off", {"friendly_name": "Garage Problem (a heating room)"})
    await garage.async_start(BASE)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "entity_id_taken_problem")
    assert issue is not None
    assert issue.translation_placeholders == {
        "expected": PROBLEM,
        "actual": f"{PROBLEM}_2",
    }
    assert ir.async_get(hass).async_get_issue(DOMAIN, "entity_id_taken_garage_door") is None
    assert garage.relay.on_commands == 0


# --- Round 2 of the review --------------------------------------------------------------------


async def test_a_reload_of_an_unchanged_file_changes_nothing(
    hass: HomeAssistant, garage: Garage
) -> None:
    """``./cave apply`` calls the reload on every run; an unchanged file restarts nothing, so the
    door does not wait one travel time after it (G6), and a changed one does."""
    await garage.async_start(BASE)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    await garage.open()  # at once: no start, no wait
    assert garage.relay.on_commands == 1
    garage.contact(closed=False)
    await garage.advance(21)
    garage.contact(closed=True)
    garage.write({**BASE, "open_alert_after": 300})
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as caught:
        await garage.open()
    assert caught.value.translation_key == "refused_waiting"
    assert garage.relay.on_commands == 1


def _gate(monkeypatch: pytest.MonkeyPatch) -> tuple[threading.Event, list[Any]]:
    """The first state write waits for the returned event; every write is recorded."""
    gate = threading.Event()
    writes: list[Any] = []
    real = storage.write

    def write(path: Any, key: str, data: Any) -> None:
        writes.append(data)
        if len(writes) == 1 and key == "cave_garage.state":
            gate.wait(10)
        real(path, key, data)

    monkeypatch.setattr("custom_components.cave_garage.storage.write", write)
    return gate, writes


async def _spin(rounds: int = 50) -> None:
    """Let the loop run without waiting for the executor (``async_block_till_done`` would)."""
    for _ in range(rounds):
        await asyncio.sleep(0)
    await asyncio.to_thread(time.sleep, 0.05)
    for _ in range(rounds):
        await asyncio.sleep(0)


async def test_two_saves_close_together_store_the_newer_state(
    hass: HomeAssistant, garage: Garage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The contact leaves closed and the relay switches on by itself in the same instant (as a
    Shelly whose relay follows its input pushes them), the first write is the slower: the file
    ends with the problem, not with the state before it (G2)."""
    await garage.async_start(BASE)
    gate, writes = _gate(monkeypatch)
    garage.contact(closed=False)  # a save: when the door left closed
    await _spin()
    assert len(writes) == 1  # the first write hangs
    garage.relay.switch_on_by_itself()  # a save: the problem
    await _spin()
    assert len(writes) == 1  # the second waits for the first, and does not overtake it
    gate.set()
    await hass.async_block_till_done()
    assert garage.stored("cave_garage.state")["problem"]
    assert garage.relay.on_commands == 0


async def test_a_hanging_disk_does_not_hold_the_impulse_back(
    hass: HomeAssistant, garage: Garage, freezer: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The save of the impulse's check gets one second; then the impulse goes out (G2)."""
    await garage.async_start(BASE)
    gate, _writes = _gate(monkeypatch)
    command = hass.async_create_task(garage.open())
    await _spin()
    assert garage.relay.on_commands == 0  # the save has its moment
    freezer.tick(timedelta(seconds=1.1))
    async_fire_time_changed(hass)
    await _spin()
    assert garage.relay.on_commands == 1  # out, although the disk still hangs
    gate.set()
    await command
    await hass.async_block_till_done()
    assert garage.stored("cave_garage.state")["check"] is not None


async def test_an_impulse_that_waited_is_dropped_when_a_problem_arose_meanwhile(
    hass: HomeAssistant, garage: Garage, freezer: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    await garage.async_start(BASE)
    gate, _writes = _gate(monkeypatch)
    command = hass.async_create_task(garage.open())
    await _spin()
    garage.relay.switch_on_by_itself()  # within the impulse's window: counted as its own...
    garage.relay.switch_off_now()
    garage.relay.switch_on_by_itself()  # ...but a second on is not: a problem
    await _spin()
    assert state(hass, PROBLEM) == "on"
    freezer.tick(timedelta(seconds=1.1))
    async_fire_time_changed(hass)
    await _spin()
    gate.set()
    with pytest.raises(HomeAssistantError) as caught:
        await command
    assert caught.value.translation_key == "impulse_dropped"
    await hass.async_block_till_done()
    assert garage.relay.on_commands == 0  # the system's own impulse never went out


async def test_a_state_that_cannot_be_written_is_a_standing_problem(
    hass: HomeAssistant, garage: Garage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await garage.async_start(BASE)

    def full_disk(*args: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("custom_components.cave_garage.storage.write", full_disk)
    garage.contact(closed=False)  # a save
    await hass.async_block_till_done()
    problem = hass.states.get(PROBLEM)
    assert problem is not None
    assert problem.state == "on"
    assert "cannot be stored" in problem.attributes["messages"][0]
    assert len(problem.attributes["messages"]) == 1
    assert garage.relay.on_commands == 0


async def test_a_relay_with_automatic_on_gets_no_endless_offs(
    hass: HomeAssistant, garage: Garage
) -> None:
    """A Shelly with "automatic on" and no auto-off switches on again after every off. The
    system's regular off after its impulse is followed by one on of the Shelly's own, and
    then no further off: two impulses in all, not one every second (G7)."""
    garage.relay.auto_off = None
    garage.relay.auto_on = 1.0
    await garage.async_start(BASE)
    await garage.open()
    await garage.advance(120)
    assert garage.relay.on_commands == 1
    assert garage.relay.off_commands == 1  # the regular off at 2.5 s
    assert garage.relay.closed == 2  # the system's impulse and the Shelly's own
    assert state(hass, PROBLEM) == "on"
