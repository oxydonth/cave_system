"""Who may call the cave_heating services (concept section 10).

``reload`` changes the applied configuration and requires an administrator. The comfort controls
(``hold``, ``release``, ``boost``, ``resume_schedule``) stay open to any logged-in user, so a
non-admin household account keeps everyday heating control. A call with no user (an automation or
an internal call) is allowed, as Home Assistant allows for its own admin services.

The reload refusal test fails if the admin gate is removed: a non-admin then reloads instead of
being refused with ``Unauthorized``.
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from pytest_homeassistant.common import MockUser

from custom_components.cave_heating.const import DOMAIN
from tests.cave_heating.fakes import FakeHome, config, room

LIVING = "climate.cave_living_room"
TRV = "climate.wohnzimmer_heizung"
SENSOR = "sensor.wohnzimmer_temperature"


async def a_living_room(home: FakeHome) -> None:
    """Start cave_heating with one room, its thermostat and its room sensor."""
    await home.thermostat(TRV, target=21.0, current=22.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    await home.start(config(room("living_room", TRV, temperature_sensor=SENSOR)))


@pytest.fixture
async def partner(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """A user who is not an administrator, as the owner's partner."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    return MockUser(groups=[group]).add_to_hass(hass)


async def test_a_non_admin_is_refused_reload(
    hass: HomeAssistant,
    home: FakeHome,
    hass_read_only_user: MockUser,
    partner: MockUser,
) -> None:
    await a_living_room(home)
    for user in (hass_read_only_user, partner):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, "reload", blocking=True, context=Context(user_id=user.id)
            )


async def test_an_admin_may_reload(
    hass: HomeAssistant, home: FakeHome, hass_admin_user: MockUser
) -> None:
    await a_living_room(home)
    await hass.services.async_call(
        DOMAIN, "reload", blocking=True, context=Context(user_id=hass_admin_user.id)
    )


async def test_a_non_admin_may_still_control_comfort(
    hass: HomeAssistant, home: FakeHome, hass_read_only_user: MockUser
) -> None:
    await a_living_room(home)
    # resume_schedule is everyday comfort control; the owner keeps it open to a non-admin.
    await hass.services.async_call(
        DOMAIN,
        "resume_schedule",
        {"entity_id": LIVING},
        blocking=True,
        context=Context(user_id=hass_read_only_user.id),
    )


async def test_a_context_less_reload_still_works(hass: HomeAssistant, home: FakeHome) -> None:
    await a_living_room(home)
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
