"""Who may call the cave_garage services (concept section 10).

Both ``reload`` and ``clear_problem`` change what the door does and require an administrator. A
call with no user (an automation or an internal call) is allowed, as Home Assistant allows for its
own admin services. The clear-problem button is not this service: every login may press it.

The refusal test fails if the admin gate is removed: a user who is not an administrator then
clears the problem or reloads instead of being refused with ``Unauthorized``.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from pytest_homeassistant.common import MockUser

from custom_components.cave_garage.const import DOMAIN
from tests.cave_garage.fakes import Garage


@pytest.fixture
async def garage(hass: HomeAssistant, freezer: Any) -> AsyncGenerator[Garage]:
    rig = Garage(hass, freezer)
    await rig.async_setup()
    yield rig
    rig.relay.cancel_timer()


@pytest.fixture
async def partner(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """A user who is not an administrator, as the owner's partner."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    return MockUser(groups=[group]).add_to_hass(hass)


@pytest.mark.parametrize("service", ["reload", "clear_problem"])
async def test_a_non_admin_is_refused_both_services(
    hass: HomeAssistant,
    garage: Garage,
    hass_read_only_user: MockUser,
    partner: MockUser,
    service: str,
) -> None:
    await garage.async_start()
    for user in (hass_read_only_user, partner):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, service, blocking=True, context=Context(user_id=user.id)
            )


@pytest.mark.parametrize("service", ["reload", "clear_problem"])
async def test_an_admin_may_call_both_services(
    hass: HomeAssistant, garage: Garage, hass_admin_user: MockUser, service: str
) -> None:
    await garage.async_start()
    await hass.services.async_call(
        DOMAIN, service, blocking=True, context=Context(user_id=hass_admin_user.id)
    )


async def test_a_context_less_call_still_clears_the_problem(
    hass: HomeAssistant, garage: Garage
) -> None:
    await garage.async_start()
    await hass.services.async_call(DOMAIN, "clear_problem", blocking=True)
