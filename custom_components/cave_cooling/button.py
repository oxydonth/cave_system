"""``button.cave_cooling_<room>_resume``: ends a change made at the unit (C9)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import resume_entity
from .entity import CoolingEntity

if TYPE_CHECKING:
    from .runtime import CaveCoolingConfigEntry, CoolingRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveCoolingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one per cooled room."""
    runtime = entry.runtime_data
    if runtime is not None:
        async_add_entities(ResumeButton(runtime, room_id) for room_id in runtime.rooms)


class ResumeButton(CoolingEntity, ButtonEntity):
    """The rules apply again."""

    _attr_translation_key = "resume"

    def __init__(self, runtime: CoolingRuntime, room_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room_id, resume_entity(room_id), "resume")

    async def async_press(self) -> None:
        """End the override."""
        self.runtime.resume(self.room_id)
