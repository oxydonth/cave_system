"""The form on the costs view: the value read, and the reference-date value when one is asked
for (concept section 15.3). Both are empty until typed and empty again once used."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import CostsEntity, planned_for

if TYPE_CHECKING:
    from .runtime import CostsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CostsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities(
        (CalculatorAmount if planned.what == "calculator_amount" else FormNumber)(runtime, planned)
        for planned in planned_for(runtime, "number")
    )


class FormNumber(CostsEntity, NumberEntity):
    """A field of the form, typed in a box: the display has five digits (00000 to 99999)."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 99999
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "units"

    @property
    def native_value(self) -> float | None:
        if self.planned.what == "reading_value":
            return self.runtime.form_value
        return self.runtime.form_reference

    async def async_set_native_value(self, value: float) -> None:
        if self.planned.what == "reading_value":
            self.runtime.form_value = value
        else:
            self.runtime.form_reference = value
        self.runtime.refresh()


class CalculatorAmount(CostsEntity, NumberEntity):
    """How much the calculator changes: kelvin, hours a day or days, by the change chosen."""

    _attr_mode = NumberMode.BOX
    _attr_native_min_value = -366
    _attr_native_max_value = 366
    _attr_native_step = 0.5

    @property
    def native_value(self) -> float:
        return self.runtime.calc_amount

    async def async_set_native_value(self, value: float) -> None:
        self.runtime.calc_amount = value
        self.runtime.refresh()
