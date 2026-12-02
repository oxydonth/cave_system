"""Starting the cost integration in Home Assistant's test harness, as ``./cave apply`` leaves
the state directory: the applied ``heating.yaml`` and ``costs.yaml`` next to each other."""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.cave_costs.const import DOMAIN

HEATING: dict[str, Any] = {
    "version": 1,
    "rooms": [
        {
            "id": "living_room",
            "name": "Wohnzimmer",
            "trvs": [{"entity": "climate.wohnzimmer_heizung"}],
        },
        {
            "id": "bedroom",
            "name": "Schlafzimmer",
            "trvs": [{"entity": "climate.schlafzimmer_heizung"}],
        },
        {"id": "bathroom", "name": "Bad", "trvs": [{"entity": "climate.bad_heizung"}]},
    ],
}


def plain(value: Any) -> Any:
    """Fractions as the decimal text a file holds, for ``yaml.safe_dump``."""
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain(item) for item in value]
    if isinstance(value, Fraction):
        return str(float(value))
    return value


def write_applied(hass: HomeAssistant, name: str, data: dict[str, Any] | None) -> None:
    """Write (or with ``None`` remove) ``cave/.applied/<name>``. Blocking."""
    path = Path(hass.config.path("cave", ".applied", name))
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(plain(data), sort_keys=False), encoding="utf-8")


async def start_costs(
    hass: HomeAssistant, costs: dict[str, Any] | None, heating: dict[str, Any] | None = None
) -> None:
    """Write the applied files and set up cave_costs as configuration.yaml does."""
    await hass.async_add_executor_job(write_applied, hass, "heating.yaml", heating or HEATING)
    await hass.async_add_executor_job(write_applied, hass, "costs.yaml", costs)
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: None})
    await hass.async_block_till_done()


async def call(hass: HomeAssistant, service: str, **data: Any) -> Any:
    """Call a cave_costs service and return its response."""
    return await hass.services.async_call(
        DOMAIN,
        service,
        data,
        blocking=True,
        return_response=service != "reload" and service != "record_monthly_information",
    )


def iso(when: datetime) -> str:
    return when.isoformat()
