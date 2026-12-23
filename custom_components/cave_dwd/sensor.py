"""``sensor.cave_weather_warnings`` (concept section 22.5): the highest level of the firm warnings
in force or ahead, 0 for none, unknown when nothing is known. And ``sensor.cave_pollen``: today's
highest level of the chosen kinds of pollen, unknown when not known.

The attributes: ``warnings``, each with ``kind``, ``level``, ``advance``, ``start``, ``end`` and
``text``, and ``lines``, one per event, each with ``kind``, ``level``, ``advance``, ``start``,
``end`` and ``windows`` (both not recorded); ``service`` (``ok``, ``unreachable`` or
``missing``); ``as_of``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import pollen
from .const import DOMAIN, POLLEN_ENTITY, POLLEN_UNIQUE_ID, SENSOR_ENTITY

if TYPE_CHECKING:
    from .pollen import Level
    from .pollen_runtime import PollenRuntime
    from .runtime import CaveDwdConfigEntry, DwdRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveDwdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the warnings' sensor, and the pollen forecast's where it is set up."""
    runtime = entry.runtime_data
    if runtime is None:
        return
    async_add_entities([WarningsSensor(runtime)])
    if runtime.pollen is not None:
        async_add_entities([PollenSensor(runtime.pollen)])


class WarningsSensor(SensorEntity):
    """The weather warnings."""

    _attr_has_entity_name = False
    _attr_should_poll = False
    _attr_name = "Weather warnings"
    _attr_icon = "mdi:alert"
    _attr_unique_id = "weather_warnings"
    _unrecorded_attributes = frozenset({"warnings", "lines"})

    def __init__(self, runtime: DwdRuntime) -> None:
        """Set the entity ID."""
        self.runtime = runtime
        self.entity_id = SENSOR_ENTITY

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID."""
        await super().async_added_to_hass()
        self._show()
        self.async_on_remove(self.runtime.async_add_listener(self._changed))
        if self.entity_id == SENSOR_ENTITY:
            ir.async_delete_issue(self.hass, DOMAIN, "entity_id_taken")
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            "entity_id_taken",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="entity_id_taken",
            translation_placeholders={"expected": SENSOR_ENTITY, "actual": self.entity_id},
        )

    @callback
    def _changed(self) -> None:
        self._show()
        self.async_write_ha_state()

    def _show(self) -> None:
        runtime = self.runtime
        as_of = runtime.as_of
        self._attr_native_value = runtime.level()
        self._attr_extra_state_attributes = {
            "warnings": [
                {
                    "kind": w.kind,
                    "level": w.level,
                    "advance": w.advance,
                    "start": dt_util.as_local(w.start).isoformat(),
                    "end": dt_util.as_local(w.end).isoformat(),
                    "text": w.text,
                }
                for w in runtime.ahead()
            ],
            "lines": [
                {
                    "kind": line.kind,
                    "level": line.level,
                    "advance": line.advance,
                    "start": dt_util.as_local(line.start).isoformat(),
                    "end": dt_util.as_local(line.end).isoformat(),
                    "windows": line.windows,
                }
                for line in runtime.lines()
            ],
            "service": runtime.service,
            "as_of": None if as_of is None else dt_util.as_local(as_of).isoformat(),
        }


def _listed(levels: list[Level]) -> list[dict[str, object]]:
    return [{"kind": item.kind, "level": item.level} for item in levels]


class PollenSensor(SensorEntity):
    """The pollen forecast. It names the chosen kinds, and never the region (U21)."""

    _attr_has_entity_name = False
    _attr_should_poll = False
    _attr_name = "Pollen"
    _attr_icon = "mdi:flower-pollen"
    _attr_unique_id = POLLEN_UNIQUE_ID
    _unrecorded_attributes = frozenset({"today", "tomorrow"})

    def __init__(self, runtime: PollenRuntime) -> None:
        """Set the entity ID."""
        self.runtime = runtime
        self.entity_id = POLLEN_ENTITY

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID."""
        await super().async_added_to_hass()
        self._show()
        self.async_on_remove(self.runtime.async_add_listener(self._changed))
        issue = "pollen_entity_id_taken"
        if self.entity_id == POLLEN_ENTITY:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=issue,
            translation_placeholders={"expected": POLLEN_ENTITY, "actual": self.entity_id},
        )

    @callback
    def _changed(self) -> None:
        self._show()
        self.async_write_ha_state()

    def _show(self) -> None:
        runtime = self.runtime
        day = runtime.today()
        today = runtime.levels(day)
        forecast = runtime.forecast
        self._attr_native_value = pollen.state(today)
        self._attr_extra_state_attributes = {
            "today": _listed(today),
            "tomorrow": _listed(runtime.levels(day + timedelta(days=1))),
            "high_today": runtime.high_level() is not None,
            "service": runtime.service,
            "as_of": None if forecast is None else forecast.date.isoformat(),
        }
