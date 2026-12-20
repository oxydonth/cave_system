"""``button.cave_laundry_<id>_emptied``: the machine was emptied (concept section 17.3, L4).

A done or stopped machine becomes idle, and its notification is removed; at any other time a
press changes nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EMPTIED_ENTITY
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


class EmptiedButton(LaundryEntity, ButtonEntity):
    """The machine was emptied."""

    _attr_translation_key = "emptied"

    def __init__(self, runtime: LaundryRuntime, machine_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, machine_id, EMPTIED_ENTITY.format(machine_id), "emptied")

    async def async_press(self) -> None:
        """A done or stopped machine is idle."""
        self.runtime.emptied(self.machine_id)
