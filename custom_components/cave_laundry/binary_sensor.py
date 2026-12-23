"""``binary_sensor.cave_laundry_<id>_problem``: the plug carries more than it is made for
(concept section 17.3, L8).

On once the power has been above the machine's ``max_power`` for two refreshes, off once it has
been at or below it for two refreshes. The attribute ``messages`` says what is wrong. Nothing is
switched off (L1): the notification asks for a plug that carries the machine.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .care import CareEntry, due
from .const import CARE_ENTITY, PROBLEM_ENTITY
from .entity import LaundryEntity
from .language import current, written

if TYPE_CHECKING:
    from .runtime import CaveLaundryConfigEntry, LaundryRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveLaundryConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one problem sensor per machine."""
    runtime = entry.runtime_data
    if runtime is not None:
        async_add_entities(PlugProblem(runtime, machine_id) for machine_id in runtime.machines)
        async_add_entities(
            CareDue(runtime, machine.id, item)
            for machine in runtime.config.machines
            for item in machine.care
        )


class PlugProblem(LaundryEntity, BinarySensorEntity):
    """On while the plug is overloaded."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problem"

    def __init__(self, runtime: LaundryRuntime, machine_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, machine_id, PROBLEM_ENTITY.format(machine_id), "problem")

    @property
    def is_on(self) -> bool:
        """L8's problem stands."""
        return self.logic.problem

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What is wrong."""
        language = current(self.hass)
        return {"messages": [written(item, language) for item in self.logic.problem_messages]}


class CareDue(LaundryEntity, BinarySensorEntity):
    """On while a care is due (L11); named by its task."""

    def __init__(self, runtime: LaundryRuntime, machine_id: str, item: CareEntry) -> None:
        """Set the entity ID."""
        entity_id = CARE_ENTITY.format(machine_id, item.id)
        super().__init__(runtime, machine_id, entity_id, f"care_{item.id}")
        self._entry = item.id
        self._attr_name = item.task

    @property
    def is_on(self) -> bool:
        """The count has reached the number."""
        count, every, _ = self.runtime.care_status(self.machine_id, self._entry)
        return due(count, every)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The count, the number, and since when it counts."""
        count, every, since = self.runtime.care_status(self.machine_id, self._entry)
        return {
            "count": count,
            "every": every,
            "unit": "runs",
            "since": datetime.fromtimestamp(since, tz=UTC).isoformat(),
        }
