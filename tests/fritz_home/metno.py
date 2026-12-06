"""Met.no for the FRITZ! home, answered in-process (concept section 5.7, testing).

Home Assistant's real Met.no integration runs with the real ``PyMetno``; its requests go through
Home Assistant's shared client session, which the test library's ``aioclient_mock`` replaces, so
nothing leaves the machine. The answers are in Met.no's locationforecast 2.0 "complete" format
with invented values. The entry is made as ``cave bootstrap`` makes it: through the integration's
config flow with the rounded location, titled ``cave_system Met.no``, its entity renamed to
``weather.cave_outdoor`` (``tools/bootstrap.py``, ``ensure_weather``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker, AiohttpClientMockResponse

# Home Assistant's dedicated endpoint (homeassistant/components/met/coordinator.py, URL).
MET_URL: Final = "https://aa015h6buqvih86i1.api.met.no/weatherapi/locationforecast/2.0/complete"
ENTITY: Final = "weather.cave_outdoor"
TITLE: Final = "cave_system Met.no"
# An invented place, rounded as bootstrap rounds it, and what Met.no is then asked.
STORED: Final = {"location": {"latitude": 52.52, "longitude": 13.41}, "elevation": 40}
ASKED: Final = {"lat": "52.52", "lon": "13.41", "altitude": "40"}


def forecast(temperature: float, steps: int = 3) -> dict[str, Any]:
    """Met.no's answer, invented: ``steps`` hourly steps from the current hour on, with the fields
    ``PyMetno`` reads. The first step is the current weather (metno/__init__.py); Home
    Assistant's hourly forecast is the 48 steps after it, so 49 make it whole."""
    hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
    series = [
        {
            "time": (hour + timedelta(hours=step)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data": {
                "instant": {
                    "details": {
                        "air_pressure_at_sea_level": 1013.2,
                        "air_temperature": temperature,
                        "cloud_area_fraction": 80.5,
                        "dew_point_temperature": 3.1,
                        "relative_humidity": 74.2,
                        "wind_from_direction": 231.4,
                        "wind_speed": 3.2,
                    }
                },
                "next_1_hours": {
                    "summary": {"symbol_code": "cloudy"},
                    "details": {"precipitation_amount": 0.0},
                },
            },
        }
        for step in range(steps)
    ]
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [13.41, 52.52, 40]},
        "properties": {
            "meta": {"updated_at": hour.isoformat(), "units": {"air_temperature": "celsius"}},
            "timeseries": series,
        },
    }


@dataclass
class MetNo:
    """Met.no as the integration sees it: what it answers, and every request it received."""

    temperature: float = 7.4
    steps: int = 3
    status: int = 200
    error: Exception | None = None
    seen: list[dict[str, str]] = field(default_factory=list)

    async def answer(self, method: str, url: Any, data: Any) -> AiohttpClientMockResponse:
        self.seen.append(dict(url.query))
        if self.error is not None:
            raise self.error
        body = forecast(self.temperature, self.steps) if self.status == 200 else None
        return AiohttpClientMockResponse(method, url, status=self.status, json=body)

    def install(self, mock: AiohttpClientMocker) -> None:
        mock.get(MET_URL, side_effect=self.answer)


async def add_entry(hass: HomeAssistant) -> ConfigEntry:
    """The entry as bootstrap makes it, through the real config flow."""
    result = await hass.config_entries.flow.async_init(
        "met", context={"source": "user"}, data=dict(STORED)
    )
    assert result["type"] == "create_entry", result
    await hass.async_block_till_done()
    entry = result["result"]
    hass.config_entries.async_update_entry(entry, title=TITLE)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("weather", "met", "52.52-13.41")
    if entity_id is not None and entity_id != ENTITY:
        registry.async_update_entity(entity_id, new_entity_id=ENTITY)
        await hass.async_block_till_done()
    return entry


async def refresh(hass: HomeAssistant) -> None:
    """Ask Met.no now, as the integration does about once an hour."""
    (entry,) = hass.config_entries.async_entries("met")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
