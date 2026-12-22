"""``binary_sensor.cave_costs_problem`` (rule K11): on while something needs the owner.

A held reading, readings that go down, a bill that differs from the readings beyond rule K6's
tolerance, and a value answered on the phone that could not be recorded. The notifications
package reports it like a room's problem sensor
(``homeassistant/packages/cave_notifications.yaml``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import CostsEntity, planned_for
from .language import current as current_language
from .language import written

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
        ProblemSensor(runtime, planned) for planned in planned_for(runtime, "binary_sensor")
    )


class ProblemSensor(CostsEntity, BinarySensorEntity):
    """On while the report lists a problem; the attribute ``messages`` says which."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool | None:
        current = self.runtime.report
        return None if current is None else bool(current.problems)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        current = self.runtime.report
        if current is None:
            return {"messages": []}
        language = current_language(self.hass)
        return {"messages": [written(item, language) for item in current.problems]}
