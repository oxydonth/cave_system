"""The measured devices' electricity at run time (rules K8, K12 to K14).

What it computes comes from ``electricity.py`` and, for the reading of counters and of the price
entity, from ``metering.py``, which the cooling uses too. It reads the hourly long-term statistics
of each device's energy counter and the price entity, and writes to no device.

**What it keeps** (rule K10) is in a storage file of its own, ``.storage/cave_costs.electricity``,
beside the cooling's, whose file and version stay, so that a release before this one still reads
the cooling's: per device and counter the hourly changes, since which hour each counter is the
device's, and the price entity's values.

**The price of this moment**, ``sensor.cave_costs_electricity_price``, is read from the price
entity or the configured ranges when the sensor is shown, and shown again when the price entity
changes, at local midnight and at every pass. It is unavailable without a price and while the
price entity has none; the hourly figures then keep the last price (rule K12).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_utc_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import electricity
from .const import DOMAIN
from .cooling import PriceTimeline, RoomFigures, Shown
from .metering import PRICE_UNITS, SYNC_MINUTE, Metering, price_value
from .schema import Electricity
from .stored import async_load, read_part
from .texts import say

if TYPE_CHECKING:
    from .runtime import CostsRuntime

ELECTRICITY_STORAGE_KEY: Final = f"{DOMAIN}.electricity"
ELECTRICITY_STORAGE_VERSION: Final = 1


class DeviceCosts(Metering):
    """The devices' part of the cost integration."""

    def __init__(self, hass: HomeAssistant, owner: CostsRuntime, stored: dict[str, Any]) -> None:
        super().__init__(hass, owner, stored)
        self.store = Store(hass, ELECTRICITY_STORAGE_VERSION, ELECTRICITY_STORAGE_KEY)
        self.figures: dict[str, RoomFigures] = {}
        self.shown: dict[tuple[str, str], Shown] = {}

    @classmethod
    async def async_load(cls, hass: HomeAssistant, owner: CostsRuntime) -> DeviceCosts:
        store: Store[dict[str, Any]] = Store(
            hass, ELECTRICITY_STORAGE_VERSION, ELECTRICITY_STORAGE_KEY
        )
        stored = await async_load(hass, DOMAIN, store) or {}
        return read_part(
            hass,
            DOMAIN,
            ELECTRICITY_STORAGE_KEY,
            "the devices' figures",
            lambda: cls(hass, owner, stored),
            lambda: cls(hass, owner, {}),
        )

    @property
    def settings(self) -> Electricity | None:
        config = self.config
        return config.electricity if config is not None else None

    @property
    def price_entity(self) -> str | None:
        settings = self.settings
        return settings.price_entity if settings is not None else None

    # --- start and stop --------------------------------------------------------------------------

    @callback
    def start(self) -> None:
        """Begin listening; the first pass runs once Home Assistant has started."""
        settings = self.settings
        if settings is None:
            return
        self._name_counters(((d.id, d.energy) for d in settings.devices), dt_util.utcnow())
        self._unsubscribe.append(
            async_track_state_change_event(
                self.hass, [d.energy for d in settings.devices], self._on_counter_change
            )
        )
        if settings.price_entity:
            self._log_price()
            self._unsubscribe.append(
                async_track_state_change_event(
                    self.hass, [settings.price_entity], self._on_price_change
                )
            )
        elif settings.prices:
            # A range begins at local midnight.
            self._unsubscribe.append(
                async_track_time_change(self.hass, self._on_midnight, hour=0, minute=0, second=0)
            )
        self._unsubscribe.append(
            async_track_utc_time_change(self.hass, self._on_hour, minute=SYNC_MINUTE, second=0)
        )
        self.compute()

    async def async_stop(self) -> None:
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()
        if self.settings is not None:
            await self.async_save_now()
        self._stopped = True

    async def _on_hour(self, _now: datetime) -> None:
        await self.async_sync()

    @callback
    def _on_midnight(self, _now: datetime) -> None:
        self.owner.refresh()

    # --- the figures ------------------------------------------------------------------------------

    async def async_sync(self) -> None:
        """Read the counters' statistics, keep their changes, compute and show the figures."""
        settings = self.settings
        if settings is None or self.stopped():
            return
        if settings.price_entity:
            self._log_price()
        await self._async_read_statistics([d.id for d in settings.devices])
        if self.stopped():  # reloaded while it read the statistics
            return
        self.compute()
        self._save()
        self.owner.refresh()

    @callback
    def compute(self) -> None:
        """The figures, the entities' states and the problems from what is kept."""
        settings = self.settings
        self.figures, self.shown, self.problems = {}, {}, []
        if settings is None:
            return
        for device in settings.devices:
            reason = self._check_entity(device.energy)
            self._counter_reasons[device.energy] = reason
            if reason is not None:
                self.problems.append(say("device_reason", name=device.name, reason=reason))
        tz = self.tz
        now = dt_util.utcnow()
        self.figures = electricity.figures(
            settings, PriceTimeline(self.price_log), self.changes, self.counters, tz
        )
        self.shown = electricity.build(settings, self.figures, now, tz)
        self.problems += electricity.problems(settings, self.figures, now, tz)
        self.problems += list(self.entity_problems.values())

    def price(self) -> float | None:
        """The price of this moment in EUR/kWh; ``None`` without one."""
        settings = self.settings
        if settings is None:
            return None
        if settings.price_entity is None:
            found = electricity.current_price(settings, dt_util.utcnow(), self.tz)
            return float(found) if found is not None else None
        state = self.hass.states.get(settings.price_entity)
        if state is None:
            return None
        value = price_value(state.state)
        unit = state.attributes.get("unit_of_measurement")
        if value is None or (unit is not None and unit not in PRICE_UNITS):
            return None
        return float(value)
