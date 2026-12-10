"""Work package 46: the unit's own climate entity leaves Home Assistant's own dashboards while
a cooled room stands in for it, and comes back without one (``hiding.py``, whose rules the tests
of ``tests/cave_heating/test_hiding.py`` cover in full)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from custom_components.cave_cooling.const import DOMAIN
from tests.cave_cooling.fakes import CLIMATE, COOLING, SWITCH, UNIT, Cooling

BY_INTEGRATION = er.RegistryEntryHider.INTEGRATION
STORE = f"{DOMAIN}.hidden"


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


@pytest.fixture
async def cooling(hass: HomeAssistant, freezer: Any) -> Cooling:
    rig = Cooling(hass, freezer)
    await rig.async_setup()
    return rig


def hidden_by(hass: HomeAssistant, entity_id: str) -> er.RegistryEntryHider | None:
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    return entry.hidden_by


async def reload(hass: HomeAssistant, cooling: Cooling, config: dict[str, Any] | None) -> None:
    cooling.write(config)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()


async def test_the_unit_is_hidden_and_still_cooled_and_its_switch_stays(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    await cooling.advance(6 * 60)

    assert hidden_by(hass, UNIT) is BY_INTEGRATION
    assert hidden_by(hass, CLIMATE) is None
    assert hidden_by(hass, SWITCH) is None
    assert cooling.unit.calls == [("set_temperature", {"temperature": 24.0, "hvac_mode": "cool"})]


@pytest.mark.parametrize("config", [None, {"version": 1, "rooms": []}])
async def test_without_a_cooled_room_the_unit_is_shown_again(
    hass: HomeAssistant, cooling: Cooling, config: dict[str, Any] | None
) -> None:
    await cooling.async_start()
    await reload(hass, cooling, config)
    assert hidden_by(hass, UNIT) is None


async def test_a_unit_the_user_showed_again_stays_shown_across_a_reload(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start()
    er.async_get(hass).async_update_entity(UNIT, hidden_by=None)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hidden_by(hass, UNIT) is None


async def test_removing_the_entry_shows_the_unit_again(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    await cooling.async_start(COOLING)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert hidden_by(hass, UNIT) is None


@pytest.mark.parametrize("between", [None, {"version": 1, "rooms": []}, {"version": 1}])
async def test_a_unit_the_user_showed_stays_shown_through_a_time_without_cooling(
    hass: HomeAssistant, cooling: Cooling, between: dict[str, Any] | None
) -> None:
    """No file, no room or an invalid file at a start, then cooling again: the user's choice
    holds."""
    await cooling.async_start()
    er.async_get(hass).async_update_entity(UNIT, hidden_by=None)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    cooling.write(between)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await reload(hass, cooling, COOLING)
    assert hass.states.get(CLIMATE) is not None
    assert hidden_by(hass, UNIT) is None


async def test_a_unit_that_appears_in_the_registry_later_is_hidden(
    hass: HomeAssistant, cooling: Cooling
) -> None:
    later = {"version": 1, "rooms": [{**COOLING["rooms"][0], "unit": "climate.later_unit"}]}
    await cooling.async_start(later)
    registry = er.async_get(hass)
    assert registry.async_get("climate.later_unit") is None

    registry.async_get_or_create("climate", "midea", "later", suggested_object_id="later_unit")
    await hass.async_block_till_done()
    assert hidden_by(hass, "climate.later_unit") is BY_INTEGRATION


@pytest.mark.parametrize("failure", ["no_version", "os_error", "anything_else"])
async def test_an_unreadable_file_of_records_never_stops_the_cooling(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    if failure == "no_version":
        hass_storage[STORE] = {"data": {"entities": {}}}  # valid JSON, not a store's file
        await cooling.async_start()
    else:
        with patch.object(Store, "async_load", unreadable(STORE, failure)):
            await cooling.async_start()

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(CLIMATE) is not None
    assert hidden_by(hass, UNIT) is BY_INTEGRATION
    assert "cave_cooling cannot read" in caplog.text
