"""The sensors of concept section 15.9: per radiator its last reading; per room and for the flat
units and euros per period, each with its kind; the bill's comparison, the monthly information
and the two chosen weeks."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .effect import Outcome
from .entity import CostsEntity, Planned, attributes, planned_for
from .language import current
from .report import Shown

if TYPE_CHECKING:
    from .runtime import CostsConfigEntry, CostsRuntime

PARALLEL_UPDATES = 0
UNITS = "units"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CostsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities(CostSensor(runtime, planned) for planned in planned_for(runtime, "sensor"))


class CostSensor(CostsEntity, SensorEntity):
    """One figure of the report."""

    # The paragraphs of ``sensor.cave_costs_changes`` are computed again from the readings, so
    # the recorder keeps none of them.
    _unrecorded_attributes = frozenset({"changes"})

    def __init__(self, runtime: CostsRuntime, planned: Planned) -> None:
        super().__init__(runtime, planned)
        what = planned.what
        if what == "cost":
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_native_unit_of_measurement = "EUR"
            self._attr_suggested_display_precision = 2
        elif what == "electricity_price":
            self._attr_native_unit_of_measurement = "EUR/kWh"
            self._attr_suggested_display_precision = 4
        elif what in ("cooling", "electricity"):
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_native_unit_of_measurement = "kWh"
            self._attr_suggested_display_precision = 2
        elif what in ("reading", "units"):
            self._attr_native_unit_of_measurement = UNITS
            self._attr_suggested_display_precision = 0 if what == "reading" else 1
            if what == "reading":
                self._attr_state_class = SensorStateClass.MEASUREMENT
        elif what == "week_comparison":
            self._attr_native_unit_of_measurement = "%"
        elif what == "degree_hours":
            self._attr_native_unit_of_measurement = "K·h"
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            self._attr_suggested_display_precision = 0
        elif what == "heating_hours":
            self._attr_native_unit_of_measurement = "h"
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            self._attr_suggested_display_precision = 1
        elif what == "calculator":
            self._attr_native_unit_of_measurement = "%"
        elif what == "changes":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = [outcome.value for outcome in Outcome]
        elif what == "bill_check":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["no_bill", "not_compared", "matches", "differs", "incomplete"]

    def _shown(self) -> Shown | None:
        current = self.runtime.report
        if current is None:
            return None
        planned = self.planned
        if planned.what == "reading":
            return current.radiators.get(planned.scope or "")
        if planned.what == "units":
            return current.units.get((planned.scope or "", planned.period or ""))
        if planned.what == "cost":
            return current.costs.get((planned.scope or "", planned.period or ""))
        if planned.what == "cooling":
            cooling = self.runtime.cooling
            found = (
                cooling.shown.get((planned.scope or "", planned.period or "")) if cooling else None
            )
            return Shown(found.state, found.attributes) if found is not None else None
        if planned.what == "electricity":
            devices = self.runtime.devices
            found = (
                devices.shown.get((planned.scope or "", planned.period or "")) if devices else None
            )
            return Shown(found.state, found.attributes) if found is not None else None
        if planned.what == "electricity_price":
            devices = self.runtime.devices
            price = devices.price() if devices else None
            return Shown(price, {}) if price is not None else None
        if planned.what in ("degree_hours", "heating_hours"):
            counters = self.runtime.counters
            room = planned.scope or ""
            total = (
                counters.degree_hours(room)
                if planned.what == "degree_hours"
                else counters.heating_hours(room)
            )
            first = counters.first(room)
            return Shown(
                round(total, 2),
                {"since": first.isoformat() if first else None, "room": room},
            )
        if planned.what == "calculator":
            answer = self.runtime.answer
            if answer is None:
                return Shown(None, {"status": "not asked"})
            return Shown(answer.get("percent"), answer)
        shown: Shown | None = getattr(current, planned.what, None)
        return shown

    @property
    def available(self) -> bool:
        return self._shown() is not None

    @property
    def native_value(self) -> Any:
        shown = self._shown()
        return shown.state if shown else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        shown = self._shown()
        return attributes(shown.attributes, current(self.hass)) if shown else None
