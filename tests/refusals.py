"""What `cave`'s "Healthy" (concept section 4.5) learns from a real Home Assistant about an
integration that refused its applied copy, or (`cave_heating` only) misses it, for the
integrations' own tests.

It asks the way `ops/cave_ops/health.py` does: ``POST /api/template`` with
``REPAIR_ISSUES_TEMPLATE`` through Home Assistant's REST API (with an administrator's token, as
the script token is), decoded and judged by the same functions.
"""

from __future__ import annotations

import json
from http import HTTPStatus

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.typing import ClientSessionGenerator

from cave_ops.ha import REPAIR_ISSUES_TEMPLATE, parse_repair_issues
from cave_ops.health import copy_problems


async def refused(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, domain: str
) -> list[str]:
    """The problems "Healthy" reports for ``domain``'s applied copy, refused or (for
    ``cave_heating``) missing (none: ``[]``)."""
    assert await async_setup_component(hass, "api", {})
    client = await hass_client()
    response = await client.post("/api/template", json={"template": REPAIR_ISSUES_TEMPLATE})
    assert response.status == HTTPStatus.OK, await response.text()
    return copy_problems([domain], parse_repair_issues(json.loads(await response.text())))
