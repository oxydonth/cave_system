"""``button.cave_laundry_<id>_emptied``: the machine was emptied (concept section 17.3, L4).

A done or stopped machine becomes idle, and its notification is removed; at any other time a
press changes nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .care import CareEntry
from .const import CARE_DONE_ENTITY, EMPTIED_ENTITY
from .entity import LaundryEntity

if TYPE_CHECKING:
    from .runtime import CaveLaundryConfigEntry, LaundryRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveLaundryConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one button per machine."""
    runtime = entry.runtime_data
    if runtime is not None:
        async_add_entities(EmptiedButton(runtime, machine_id) for machine_id in runtime.machines)
        async_add_entities(
            CareDoneButton(runtime, machine.id, item)
            for machine in runtime.config.machines
            for item in machine.care
        )


class EmptiedButton(LaundryEntity, ButtonEntity):
    """The machine was emptied."""

    _attr_translation_key = "emptied"

    def __init__(self, runtime: LaundryRuntime, machine_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, machine_id, EMPTIED_ENTITY.format(machine_id), "emptied")

    async def async_press(self) -> None:
        """A done or stopped machine is idle."""
        self.runtime.emptied(self.machine_id)


class CareDoneButton(LaundryEntity, ButtonEntity):
    """A care was done: its count begins at zero."""

    _attr_translation_key = "care_done"

    def __init__(self, runtime: LaundryRuntime, machine_id: str, item: CareEntry) -> None:
        """Set the entity ID."""
        entity_id = CARE_DONE_ENTITY.format(machine_id, item.id)
        super().__init__(runtime, machine_id, entity_id, f"care_{item.id}_done")
        self._entry = item.id
        self._attr_translation_placeholders = {"task": item.task}

    async def async_press(self) -> None:
        """Begin the count again."""
        self.runtime.care_done(self.machine_id, self._entry)
