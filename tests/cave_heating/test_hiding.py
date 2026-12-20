"""Work package 46: each thermostat shows once in Home Assistant's own dashboards.

``cave_heating`` hides the radiator thermostats that its rooms stand in for, in Home Assistant's
entity registry with ``hidden_by`` "integration", leaves the user's choice alone, and shows them
again when a room no longer names them or the config entry is removed (``hiding.py``).
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.climate import DOMAIN as CLIMATE_DOMAIN
from homeassistant.components.climate import SERVICE_SET_TEMPERATURE
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

import custom_components.cave_heating as integration
from custom_components.cave_heating.const import DOMAIN
from tests.cave_heating.fakes import FRITZ, FakeHome, config, room

USER = er.RegistryEntryHider.USER
BY_INTEGRATION = er.RegistryEntryHider.INTEGRATION
STORE = f"{DOMAIN}.hidden"
SEC = timedelta(seconds=1)
COMPONENTS = Path(integration.__file__).parent.parent


def hidden_by(hass: HomeAssistant, entity_id: str) -> er.RegistryEntryHider | None:
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None, f"{entity_id} is not in the registry"
    return entry.hidden_by


def set_hidden(hass: HomeAssistant, entity_id: str, by: er.RegistryEntryHider | None) -> None:
    er.async_get(hass).async_update_entity(entity_id, hidden_by=by)


def registry_id(hass: HomeAssistant, entity_id: str) -> str:
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    return entry.id


async def written(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """Let the delayed save of the records happen."""
    await home.advance(freezer, timedelta(seconds=10))


def two_rooms() -> dict[str, Any]:
    return config(
        room("living_room", "climate.living_trv"),
        room("bedroom", "climate.bed_trv"),
    )


async def two_thermostats(home: FakeHome) -> None:
    await home.thermostat("climate.living_trv", integration=FRITZ, unique_id="ain-living")
    await home.thermostat("climate.bed_trv", integration=FRITZ, unique_id="ain-bed")


async def test_the_rooms_thermostats_are_hidden_and_nothing_else(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await two_thermostats(home)
    await home.thermostat("climate.not_named", integration=FRITZ, unique_id="ain-other")
    await home.start(two_rooms())

    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    assert hidden_by(hass, "climate.bed_trv") is BY_INTEGRATION
    assert hidden_by(hass, "climate.not_named") is None
    # The rooms' own climates are what the dashboards show instead.
    assert hidden_by(hass, "climate.cave_living_room") is None
    assert hidden_by(hass, "climate.cave_bedroom") is None
    await written(home, freezer)
    assert hass_storage[STORE]["data"] == {
        "entities": {
            registry_id(hass, "climate.living_trv"): True,
            registry_id(hass, "climate.bed_trv"): True,
        }
    }


async def test_a_thermostat_the_registry_does_not_know_is_left_alone_and_still_driven(
    hass: HomeAssistant,
    home: FakeHome,
    caplog: pytest.LogCaptureFixture,
    freezer: FrozenDateTimeFactory,
) -> None:
    await home.thermostat("climate.living_trv", target=17.0)  # no unique ID
    caplog.set_level("DEBUG", logger="custom_components.cave_heating.hiding")
    await home.start(config(room("living_room", "climate.living_trv")))
    await home.advance(freezer, 3 * SEC)

    assert er.async_get(hass).async_get("climate.living_trv") is None
    assert "cave_heating does not hide climate.living_trv" in caplog.text
    assert home.state("climate.living_trv").attributes[ATTR_TEMPERATURE] == 21.0


async def test_a_hidden_thermostat_still_receives_the_rooms_commands(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await home.thermostat(
        "climate.living_trv", target=21.0, integration=FRITZ, unique_id="ain-living"
    )
    await home.start(config(room("living_room", "climate.living_trv")))
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    trv.commands.clear()

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: "climate.cave_living_room", ATTR_TEMPERATURE: 23.5},
        blocking=True,
    )
    await home.advance(freezer, 3 * SEC)

    assert trv.sent == [("set_temperature", {ATTR_TEMPERATURE: 23.5})]
    assert home.state("climate.living_trv").attributes[ATTR_TEMPERATURE] == 23.5


async def test_a_thermostat_the_user_hid_stays_the_users(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await two_thermostats(home)
    set_hidden(hass, "climate.living_trv", USER)
    entry = await home.start(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is USER

    # Shown again by the user later: cave does not take it over.
    set_hidden(hass, "climate.living_trv", None)
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is None
    # Nor when it leaves the file, nor after the entry is removed.
    set_hidden(hass, "climate.living_trv", USER)
    await home.reload(config(room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv") is USER
    assert await hass.config_entries.async_remove(entry.entry_id)
    await home.settle()
    assert hidden_by(hass, "climate.living_trv") is USER
    assert hidden_by(hass, "climate.bed_trv") is None


async def test_a_thermostat_the_user_showed_again_stays_shown(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await two_thermostats(home)
    entry = await home.start(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION

    set_hidden(hass, "climate.living_trv", None)
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is None
    assert await hass.config_entries.async_reload(entry.entry_id)
    await home.settle()
    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is BY_INTEGRATION
    await written(home, freezer)
    assert hass_storage[STORE]["data"]["entities"] == {
        registry_id(hass, "climate.living_trv"): False,
        registry_id(hass, "climate.bed_trv"): True,
    }


async def test_what_the_user_showed_again_is_remembered_across_a_restart(
    hass: HomeAssistant, home: FakeHome, hass_storage: dict[str, Any]
) -> None:
    """The records are read from the file at the start: a visible thermostat decided before
    stays visible, one hidden by an integration that the file says cave hid is shown again
    when it leaves the configuration."""
    await two_thermostats(home)
    await home.thermostat("climate.old_trv", integration=FRITZ, unique_id="ain-old")
    set_hidden(hass, "climate.old_trv", BY_INTEGRATION)
    hass_storage[STORE] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE,
        "data": {
            "entities": {
                registry_id(hass, "climate.living_trv"): False,
                registry_id(hass, "climate.old_trv"): True,
            }
        },
    }
    await home.start(two_rooms())

    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is BY_INTEGRATION
    assert hidden_by(hass, "climate.old_trv") is None


async def test_a_thermostat_hidden_by_its_own_integration_is_never_shown_by_cave(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await two_thermostats(home)
    set_hidden(hass, "climate.living_trv", BY_INTEGRATION)
    entry = await home.start(two_rooms())
    await home.reload(config(room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    assert await hass.config_entries.async_remove(entry.entry_id)
    await home.settle()
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION


async def test_a_thermostat_that_leaves_the_file_is_shown_again(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await two_thermostats(home)
    await home.start(two_rooms())

    await home.reload(config(room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is BY_INTEGRATION
    await written(home, freezer)
    assert hass_storage[STORE]["data"]["entities"] == {registry_id(hass, "climate.bed_trv"): True}

    # Named again, it is new: hidden again.
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION


async def test_an_empty_room_list_shows_every_thermostat_and_a_broken_file_changes_nothing(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await two_thermostats(home)
    await home.start(two_rooms())

    with pytest.raises(ServiceValidationError):
        await home.reload("version: 1\nrooms: 3\n")
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION

    await home.reload(config())
    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is None


async def test_a_thermostat_added_by_a_reload_is_hidden(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await two_thermostats(home)
    await home.start(config(room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv") is None

    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION


async def test_a_thermostat_paired_after_it_was_named_is_hidden_when_it_appears(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await home.thermostat("climate.bed_trv", integration=FRITZ, unique_id="ain-bed")
    await home.start(two_rooms())
    assert er.async_get(hass).async_get("climate.living_trv") is None

    await home.thermostat("climate.living_trv", integration=FRITZ, unique_id="ain-living")
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    # Another entity that appears is not touched.
    await home.thermostat("climate.not_named", integration=FRITZ, unique_id="ain-other")
    assert hidden_by(hass, "climate.not_named") is None


async def test_removing_the_entry_shows_what_cave_hid_and_forgets_it(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await two_thermostats(home)
    entry = await home.start(config(*two_rooms()["rooms"], room("hall", "climate.not_paired_yet")))
    await written(home, freezer)
    assert STORE in hass_storage

    assert await hass.config_entries.async_remove(entry.entry_id)
    await home.settle()
    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is None
    await written(home, freezer)
    assert STORE not in hass_storage

    # The file named it, but the entry is gone: paired now, it stays visible.
    await home.thermostat("climate.not_paired_yet", integration=FRITZ, unique_id="ain-new")
    assert hidden_by(hass, "climate.not_paired_yet") is None


async def test_an_entry_added_again_in_the_same_run_starts_from_no_records(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Removing the entry forgets what was decided, the user's choices among them, in memory
    too: an entry added again before Home Assistant restarts hides as a new one would."""
    await two_thermostats(home)
    entry = await home.start(two_rooms())
    set_hidden(hass, "climate.living_trv", None)  # the user shows this one
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is None

    assert await hass.config_entries.async_remove(entry.entry_id)
    await home.settle()
    assert hidden_by(hass, "climate.bed_trv") is None
    await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={})
    await home.settle()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1

    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    assert hidden_by(hass, "climate.bed_trv") is BY_INTEGRATION
    await written(home, freezer)
    assert hass_storage[STORE]["data"]["entities"] == {
        registry_id(hass, "climate.living_trv"): True,
        registry_id(hass, "climate.bed_trv"): True,
    }


async def test_a_thermostat_the_user_took_over_after_cave_hid_it_stays_hidden_when_it_leaves(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """Shown and hidden again by the user, it is the user's: leaving the file shows nothing."""
    await two_thermostats(home)
    await home.start(two_rooms())
    set_hidden(hass, "climate.living_trv", USER)
    await home.reload(config(room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv") is USER


async def test_a_renamed_thermostat_is_shown_again_and_hidden_under_its_new_name(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The file names entity IDs: one renamed away is no longer a room's thermostat, until the
    file names its new ID."""
    await two_thermostats(home)
    await home.start(two_rooms())
    er.async_get(hass).async_update_entity(
        "climate.living_trv", new_entity_id="climate.living_trv_renamed"
    )
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv_renamed") is None

    renamed = room("living_room", "climate.living_trv_renamed")
    await home.reload(config(renamed, room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv_renamed") is BY_INTEGRATION


async def test_an_entity_renamed_to_a_named_thermostat_is_hidden_at_once(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The file names an entity ID that a thermostat gets only later, by a rename."""
    await home.thermostat("climate.bed_trv", integration=FRITZ, unique_id="ain-bed")
    await home.thermostat("climate.new_device", integration=FRITZ, unique_id="ain-living")
    await home.start(two_rooms())
    assert hidden_by(hass, "climate.new_device") is None

    registry = er.async_get(hass)
    registry.async_update_entity("climate.new_device", new_entity_id="climate.living_trv")
    await home.settle()
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    # A rename to an entity ID the file does not name changes nothing.
    await home.thermostat("climate.other", integration=FRITZ, unique_id="ain-other")
    registry.async_update_entity("climate.other", new_entity_id="climate.other_2")
    await home.settle()
    assert hidden_by(hass, "climate.other_2") is None


async def test_a_thermostat_the_user_showed_stays_shown_when_it_leaves_and_comes_back(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await two_thermostats(home)
    await home.start(two_rooms())
    set_hidden(hass, "climate.living_trv", None)
    await home.reload(two_rooms())

    await home.reload(config(room("bedroom", "climate.bed_trv")))
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is None
    # Also with no room at all in between.
    await home.reload(config())
    await home.reload(two_rooms())
    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is BY_INTEGRATION


async def test_a_thermostat_removed_from_the_registry_keeps_its_record_until_it_returns(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Re-paired, or its integration added again: Home Assistant brings it back with the same
    registry ID and the hidden_by it had, and cave still knows what it decided."""
    await two_thermostats(home)
    await home.start(two_rooms())
    set_hidden(hass, "climate.bed_trv", None)  # the user shows this one
    await home.reload(two_rooms())
    living, bed = registry_id(hass, "climate.living_trv"), registry_id(hass, "climate.bed_trv")
    registry = er.async_get(hass)
    registry.async_remove("climate.living_trv")
    registry.async_remove("climate.bed_trv")
    await home.settle()

    await home.reload(two_rooms())
    await written(home, freezer)
    assert hass_storage[STORE]["data"]["entities"] == {living: True, bed: False}

    await two_thermostats(home)
    assert registry_id(hass, "climate.living_trv") == living
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    assert hidden_by(hass, "climate.bed_trv") is None
    # Still cave's: shown again when it leaves the file.
    await home.reload(config(room("bedroom", "climate.bed_trv")))
    assert hidden_by(hass, "climate.living_trv") is None
    assert hidden_by(hass, "climate.bed_trv") is None


async def test_a_record_whose_entity_is_gone_for_good_is_dropped(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    await two_thermostats(home)
    hass_storage[STORE] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE,
        "data": {"entities": {"0123456789abcdef0123456789abcdef": False}},
    }
    await home.start(two_rooms())
    await written(home, freezer)
    assert hass_storage[STORE]["data"]["entities"] == {
        registry_id(hass, "climate.living_trv"): True,
        registry_id(hass, "climate.bed_trv"): True,
    }


def unreadable(key: str, failure: str) -> Any:
    """A Store.async_load that fails for ``key`` only, as ``failure`` says."""
    original = Store.async_load

    async def load(store: Store[Any]) -> Any:
        if store.key != key:
            return await original(store)
        if failure == "os_error":
            raise OSError("Input/output error")
        raise RuntimeError("anything else")

    return load


@pytest.mark.parametrize("failure", ["no_version", "os_error", "anything_else"])
async def test_an_unreadable_file_of_records_never_stops_the_heating(
    hass: HomeAssistant,
    home: FakeHome,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    await two_thermostats(home)
    if failure == "no_version":
        hass_storage[STORE] = {"data": {"entities": {}}}  # valid JSON, not a store's file
        entry = await home.start(two_rooms())
    else:
        with patch.object(Store, "async_load", unreadable(STORE, failure)):
            entry = await home.start(two_rooms())

    assert entry.state is ConfigEntryState.LOADED
    assert home.state("climate.cave_living_room").state == "heat"
    assert hidden_by(hass, "climate.living_trv") is BY_INTEGRATION
    assert "cave_heating cannot read cave_heating.hidden of its stored state" in caplog.text
    # Reported once, by the repair notice of every stored part that cannot be read (issue #166).
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    assert issue is not None
    assert "- cave_heating.hidden (" in (issue.translation_placeholders or {})["parts"]


def test_the_four_copies_of_the_helper_are_the_same() -> None:
    """cave_heating, cave_cooling, cave_garage and cave_laundry share one file; a change goes to
    all four."""
    copies = {
        name: (COMPONENTS / name / "hiding.py").read_bytes()
        for name in ("cave_heating", "cave_cooling", "cave_garage", "cave_laundry")
    }
    assert len(set(copies.values())) == 1, sorted(copies)
