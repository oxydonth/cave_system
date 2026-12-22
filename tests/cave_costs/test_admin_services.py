"""Who may call the cave_costs services (concept section 10).

The services that write or correct the ledger, record the monthly information, or reload the
applied configuration require an administrator; the what-if calculator changes nothing (rule K1)
and stays open to any logged-in user. A call with no user (an automation or an internal call) is
allowed, as Home Assistant allows for its own admin services.

The refusal tests fail if the admin gate is removed: a user who is not an administrator then
reaches the business logic instead of being refused with ``Unauthorized``.
"""

from __future__ import annotations

import contextlib
from typing import Any

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from pytest_homeassistant.common import MockUser

from custom_components.cave_costs.const import DOMAIN
from tests.cave_costs.rig import start_costs
from tests.cave_costs.synthetic import config_data

# Each admin-only service with a well-formed payload; the data never reaches the logic for a
# non-admin, as the admin gate refuses the call first.
ADMIN_ONLY: dict[str, dict[str, Any]] = {
    "record_reading": {"radiator": "living_window", "value": 1380},
    "correct_reading": {"radiator": "living_window", "value": 1400},
    "confirm_reading": {"radiator": "living_window"},
    "record_monthly_information": {"month": "2026-01", "units": 10},
    "reload": {},
}


@pytest.fixture
async def partner(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """A user who is not an administrator, as the owner's partner."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    return MockUser(groups=[group]).add_to_hass(hass)


@pytest.mark.parametrize("service", sorted(ADMIN_ONLY))
async def test_a_non_admin_is_refused_the_writing_and_reload_services(
    hass: HomeAssistant,
    hass_read_only_user: MockUser,
    partner: MockUser,
    service: str,
) -> None:
    await start_costs(hass, config_data())
    for user in (hass_read_only_user, partner):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                service,
                ADMIN_ONLY[service],
                blocking=True,
                context=Context(user_id=user.id),
            )


@pytest.mark.parametrize("service", sorted(ADMIN_ONLY))
async def test_an_admin_may_call_the_writing_and_reload_services(
    hass: HomeAssistant, hass_admin_user: MockUser, service: str
) -> None:
    await start_costs(hass, config_data())
    # An administrator is not refused: the call reaches the business logic, where a domain
    # validation error (an out-of-order value, say) is a success for this test's purpose.
    with contextlib.suppress(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            service,
            ADMIN_ONLY[service],
            blocking=True,
            context=Context(user_id=hass_admin_user.id),
        )


async def test_the_calculator_stays_open_to_a_non_admin(
    hass: HomeAssistant, hass_read_only_user: MockUser
) -> None:
    await start_costs(hass, config_data())
    response = await hass.services.async_call(
        DOMAIN,
        "calculate",
        {"change": "comfort_temperature", "amount": 1},
        blocking=True,
        return_response=True,
        context=Context(user_id=hass_read_only_user.id),
    )
    assert response is not None


async def test_a_context_less_call_still_records_a_reading(hass: HomeAssistant) -> None:
    await start_costs(hass, config_data())
    await hass.services.async_call(
        DOMAIN,
        "record_reading",
        {"radiator": "living_window", "value": 1380},
        blocking=True,
    )
    assert float(hass.states.get("sensor.cave_costs_living_window_reading").state) == 1380
