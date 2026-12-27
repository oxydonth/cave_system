"""Who may call the cave_cooling services (concept section 10).

``reload`` changes the applied configuration and requires an administrator. ``resume`` is comfort
control and stays open to any logged-in user, as each room's resume button is, which does not call
it. A call with no user (an automation or an internal call) is allowed, as Home Assistant allows
for its own admin services.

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

from custom_components.cave_cooling.const import DOMAIN
from tests.cave_cooling.fakes import CLIMATE, Cooling


@pytest.fixture
async def cooling(hass: HomeAssistant, freezer: Any) -> Cooling:
    rig = Cooling(hass, freezer)
    await rig.async_setup()
    return rig


@pytest.fixture
async def partner(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """A user who is not an administrator, as the owner's partner."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    return MockUser(groups=[group]).add_to_hass(hass)


async def test_a_non_admin_is_refused_reload(
    hass: HomeAssistant,
    cooling: Cooling,
    hass_read_only_user: MockUser,
    partner: MockUser,
) -> None:
    await cooling.async_start()
    for user in (hass_read_only_user, partner):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, "reload", blocking=True, context=Context(user_id=user.id)
            )


async def test_an_admin_may_reload(
    hass: HomeAssistant, cooling: Cooling, hass_admin_user: MockUser
) -> None:
    await cooling.async_start()
    await hass.services.async_call(
        DOMAIN, "reload", blocking=True, context=Context(user_id=hass_admin_user.id)
    )


async def test_a_non_admin_may_still_resume(
    hass: HomeAssistant, cooling: Cooling, hass_read_only_user: MockUser
) -> None:
    await cooling.async_start()
    await hass.services.async_call(
        DOMAIN,
        "resume",
        {"entity_id": CLIMATE},
        blocking=True,
        context=Context(user_id=hass_read_only_user.id),
    )


async def test_a_context_less_reload_still_works(hass: HomeAssistant, cooling: Cooling) -> None:
    await cooling.async_start()
    await hass.services.async_call(DOMAIN, "reload", blocking=True)
