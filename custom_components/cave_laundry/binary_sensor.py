"""``binary_sensor.cave_laundry_<id>_problem``: the plug carries more than it is made for
(concept section 17.3, L8).

On once the power has been above the machine's ``max_power`` for two refreshes, off once it has
been at or below it for two refreshes. The attribute ``messages`` says what is wrong. Nothing is
switched off (L1): the notification asks for a plug that carries the machine.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PROBLEM_ENTITY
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
