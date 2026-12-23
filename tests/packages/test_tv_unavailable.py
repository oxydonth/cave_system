"""A TV or a Cast speaker that is switched off is no "Device unavailable" (concept section 23.2),
in a running Home Assistant with the real package, unless the device has the label "Cave watch".
The devices are registered as their integrations register them.
"""

from __future__ import annotations

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from pytest_homeassistant.common import MockConfigEntry

from tests.packages.helpers import advance, load_package

UNAVAILABLE = "sensor.cave_attention_unavailable"


def device(
    hass: HomeAssistant, integration: str, name: str, domain: str = "media_player"
) -> tuple[str, str]:
    """A device of ``integration`` with one entity, which is ``unavailable``."""
    entry = MockConfigEntry(domain=integration)
    entry.add_to_hass(hass)
    created = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(integration, name)}, name=name
    )
    entity = er.async_get(hass).async_get_or_create(
        domain, integration, name, config_entry=entry, device_id=created.id
    )
    hass.states.async_set(entity.entity_id, "unavailable")
    return created.id, entity.entity_id


def entries(hass: HomeAssistant) -> str:
    state = hass.states.get(UNAVAILABLE)
    assert state is not None
    return str(state.attributes["entries"])


@pytest.mark.parametrize("integration", ["cast", "androidtv_remote", "nfandroidtv"])
async def test_a_switched_off_tv_is_left_out_unless_watched(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, integration: str
) -> None:
    await load_package(hass, freezer)
    tv_id, _ = device(hass, integration, "Living room TV")
    device(hass, "hue", "Hall sensor", "sensor")

    await advance(hass, freezer, 180)

    assert "Hall sensor" in entries(hass)
    assert "Living room TV" not in entries(hass)

    label = lr.async_get(hass).async_create("Cave watch")
    dr.async_get(hass).async_update_device(tv_id, labels={label.label_id})
    await advance(hass, freezer, 180)

    assert "Living room TV" in entries(hass)


async def test_an_entity_without_a_config_entry_breaks_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await load_package(hass, freezer)
    device(hass, "cast", "Living room TV")
    _, entity = device(hass, "hue", "Hall sensor", "sensor")
    er.async_get(hass).async_update_entity(entity, config_entry_id=None)
    device(hass, "shelly", "Cellar plug", "switch")

    await advance(hass, freezer, 180)

    assert "Cellar plug" in entries(hass)
    assert "Hall sensor" in entries(hass)
    assert "Living room TV" not in entries(hass)
