"""Work package 46: the Shelly's relay leaves Home Assistant's own dashboards while the door
stands in for it, and comes back without a door (``hiding.py``, whose rules the tests of
``tests/cave_heating/test_hiding.py`` cover in full). The contact stays as it is."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from custom_components.cave_garage.const import DOMAIN
from tests.cave_garage.fakes import BASE, RELAY, Garage

USER = er.RegistryEntryHider.USER
BY_INTEGRATION = er.RegistryEntryHider.INTEGRATION
COVER = "cover.cave_garage_door"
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
async def garage(hass: HomeAssistant, freezer: Any) -> AsyncGenerator[Garage]:
    rig = Garage(hass, freezer)
    await rig.async_setup()
    yield rig
    rig.relay.cancel_timer()


def hidden_by(hass: HomeAssistant, entity_id: str) -> er.RegistryEntryHider | None:
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None
    return entry.hidden_by


async def test_the_relay_is_hidden_and_the_door_still_opens(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    assert hidden_by(hass, RELAY) is BY_INTEGRATION
    assert hidden_by(hass, COVER) is None

    garage.relay.on_impulse = lambda: garage.contact(closed=False)
    await garage.open()
    assert garage.relay.on_commands == 1


async def test_a_relay_the_user_hid_as_the_guide_said_stays_the_users(
    hass: HomeAssistant, garage: Garage
) -> None:
    er.async_get(hass).async_update_entity(RELAY, hidden_by=USER)
    await garage.async_start(BASE)
    garage.write(None)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert hidden_by(hass, RELAY) is USER


async def test_without_a_door_the_relay_is_shown_again(hass: HomeAssistant, garage: Garage) -> None:
    await garage.async_start(BASE)
    garage.write(None)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
    await hass.async_block_till_done()
    assert hidden_by(hass, RELAY) is None


async def test_removing_the_entry_shows_the_relay_again(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start(BASE)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert hidden_by(hass, RELAY) is None


async def test_a_relay_that_appears_in_the_registry_later_is_hidden(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start({**BASE, "relay": "switch.later_relay"})
    registry = er.async_get(hass)
    assert registry.async_get("switch.later_relay") is None

    registry.async_get_or_create("switch", "shelly", "later", suggested_object_id="later_relay")
    await hass.async_block_till_done()
    assert hidden_by(hass, "switch.later_relay") is BY_INTEGRATION


@pytest.mark.parametrize("failure", ["no_version", "os_error", "anything_else"])
async def test_an_unreadable_file_of_records_never_stops_the_door(
    hass: HomeAssistant,
    garage: Garage,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    if failure == "no_version":
        hass_storage[STORE] = {"data": {"entities": {}}}  # valid JSON, not a store's file
        await garage.async_start(BASE)
    else:
        with patch.object(Store, "async_load", unreadable(STORE, failure)):
            await garage.async_start(BASE)

    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(COVER) is not None
    assert hidden_by(hass, RELAY) is BY_INTEGRATION
    assert "cave_garage cannot read" in caplog.text
