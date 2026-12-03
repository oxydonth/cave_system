"""``button.cave_garage_clear_problem``: a person has looked at the door and clears the problem."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CLEAR_BUTTON_ENTITY
from .entity import GarageEntity

if TYPE_CHECKING:
    from .runtime import CaveGarageConfigEntry, GarageRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveGarageConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the button."""
    if entry.runtime_data is not None:
        async_add_entities([ClearProblemButton(entry.runtime_data)])


class ClearProblemButton(GarageEntity, ButtonEntity):
    """Clears the problem (G2)."""

    _attr_translation_key = "clear_problem"

    def __init__(self, runtime: GarageRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, CLEAR_BUTTON_ENTITY, "clear_problem")

    async def async_press(self) -> None:
        """Clear the problem."""
        self.runtime.clear_problem()
