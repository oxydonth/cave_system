"""A home with cave_dwd and Home Assistant's own DWD integration, the weather service alone made
up: ``dwdwfsapi``'s requests are answered with invented warnings in the service's format, so
nothing here asks the DWD. The region, too, is invented.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

ZONE = ZoneInfo("Europe/Berlin")
ENTITY = "sensor.cave_weather_warnings"
# Invented: the region's name and warn cell ID, which must show nowhere (U12).
REGION = "Zzyzxingen"
CELL = "999999999"
SEVERITY = {1: "Minor", 2: "Moderate", 3: "Severe", 4: "Extreme"}


def at(day: int, hour: int, minute: int = 0, month: int = 7) -> datetime:
    """A moment of July 2030 (1 July 2030 is a Monday) in the home's zone."""
    return datetime(2030, month, day, hour, minute, tzinfo=ZONE)


def warning(
    code: int,
    level: int,
    start: datetime | str | None,
    end: datetime | str | None,
    *,
    advance: bool = False,
    headline: str = "Amtliche WARNUNG vor STURM",
    description: str = "Es treten Sturmboeen auf.",
) -> dict[str, Any]:
    """One feature's properties, as the service's WFS answers them."""
    found: dict[str, Any] = {
        "EC_II": str(code),
        "SEVERITY": SEVERITY.get(level, "Unknown"),
        "URGENCY": "Future" if advance else "Immediate",
        "EVENT": "STURM",
        "HEADLINE": headline,
        "DESCRIPTION": description,
    }
    for key, value in (("ONSET", start), ("EXPIRES", end)):
        if value is not None:
            found[key] = value if isinstance(value, str) else value.isoformat()
    return found


class _Response:
    status_code = 200

    def __init__(self, data: Any) -> None:
        self.data = data

    def json(self) -> Any:
        return self.data


class Service:
    """The weather service: the warnings it has now, and whether it answers."""

    def __init__(self) -> None:
        self.warnings: list[dict[str, Any]] = []
        self.down = False
        # How far the answer's own time is off from the server's clock.
        self.skew = timedelta()
        # An answer's time that stays as it is, whatever the clock.
        self.stamp: datetime | None = None
        self.queries: list[str] = []

    def get(self, url: str, timeout: float) -> _Response:
        self.queries.append(url)
        if self.down:
            raise OSError("no connection")
        if "Warngebiete_" in url:
            found = [{"properties": {"WARNCELLID": int(CELL), "NAME": f"Stadt {REGION}"}}]
        else:
            found = [{"properties": item} for item in self.warnings]
        return _Response(
            {
                "timeStamp": (self.stamp or dt_util.utcnow() + self.skew).isoformat(),
                "numberReturned": len(found),
                "features": found,
            }
        )


@contextmanager
def service() -> Iterator[Service]:
    fake = Service()
    with patch("dwdwfsapi.core.requests.get", fake.get):
        yield fake


@dataclass
class Home:
    """Home Assistant with both integrations, a frozen clock and stand-ins for the scripts."""

    hass: HomeAssistant
    freezer: FrozenDateTimeFactory
    service: Service
    calls: list[ServiceCall] = field(default_factory=list)
    cleared: list[ServiceCall] = field(default_factory=list)
    dwd: MockConfigEntry | None = None

    def write(self, text: str | None) -> None:
        path = Path(self.hass.config.path("cave", ".applied", "dwd.yaml"))
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(text, encoding="utf-8")

    async def add_dwd(
        self,
        data: dict[str, str] | None = None,
        *,
        unique_id: str = CELL,
        rename: bool = True,
        name: str | None = "DWD",
    ) -> MockConfigEntry:
        """The DWD's entry, its sensors renamed as the guide says."""
        entry = MockConfigEntry(
            domain="dwd_weather_warnings",
            title=REGION,
            unique_id=unique_id,
            data=data if data is not None else {"region_identifier": CELL},
        )
        entry.add_to_hass(self.hass)
        await self.hass.config_entries.async_setup(entry.entry_id)
        await self.hass.async_block_till_done()
        if rename:
            registry = er.async_get(self.hass)
            for item in er.async_entries_for_config_entry(registry, entry.entry_id):
                short = "current" if item.unique_id.endswith("current_warning_level") else "advance"
                registry.async_update_entity(item.entity_id, new_entity_id=f"sensor.dwd_{short}")
            await self.hass.async_block_till_done()
        if name is not None:
            devices = dr.async_get(self.hass)
            for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
                devices.async_update_device(device.id, name_by_user=name)
        self.dwd = entry
        return entry

    async def start(
        self,
        now: datetime,
        config: str | None = "version: 1\n",
        *,
        dwd: bool = True,
        stub: bool = True,
    ) -> None:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        self.freezer.move_to(now)
        if stub:
            self.calls = async_mock_service(self.hass, "script", "cave_notify")
            self.cleared = async_mock_service(self.hass, "script", "cave_notify_clear")
        if dwd:
            await self.add_dwd()
        self.write(config)
        assert await async_setup_component(self.hass, "cave_dwd", {"cave_dwd": {}})
        await self.hass.async_block_till_done()

    def entry_id_of(self) -> str:
        """The entry's id, also while it is not loaded."""
        (entry,) = self.hass.config_entries.async_entries("cave_dwd")
        return str(entry.entry_id)

    @property
    def entry(self) -> Any:
        (entry,) = self.hass.config_entries.async_entries("cave_dwd")
        assert entry.state is ConfigEntryState.LOADED
        return entry

    async def go(self, now: datetime) -> None:
        """Move the clock and let what follows it run."""
        self.freezer.move_to(now)
        async_fire_time_changed(self.hass, dt_util.utcnow())
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def poll(self, *warnings: dict[str, Any], now: datetime | None = None) -> None:
        """The DWD integration asks the service, which has these warnings, at ``now``."""
        if now is not None:
            self.freezer.move_to(now)
        else:
            self.freezer.tick(timedelta(seconds=1))
        self.service.warnings = list(warnings)
        assert self.dwd is not None
        await self.dwd.runtime_data.async_refresh()
        await self.hass.async_block_till_done(wait_background_tasks=True)

    @property
    def state(self) -> str:
        found = self.hass.states.get(ENTITY)
        assert found is not None
        return found.state

    def attribute(self, name: str) -> Any:
        found = self.hass.states.get(ENTITY)
        assert found is not None
        return found.attributes[name]

    @property
    def messages(self) -> list[str]:
        return [call.data["message"] for call in self.calls]
