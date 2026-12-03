"""``button.cave_system_check_for_updates``: ask the server for a check, for a dashboard and the
phone app. Every user who may press a button may press it; it says why when it is refused, and
does nothing while an update runs (concept section 4.6)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CHECK_BUTTON_ENTITY
from .entity import CaveUpdateEntity
from .runtime import CaveUpdateConfigEntry, UpdateRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveUpdateConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the button."""
    async_add_entities([CheckForUpdatesButton(entry.runtime_data)])


class CheckForUpdatesButton(CaveUpdateEntity, ButtonEntity):
    """Asks for a check."""

    _attr_translation_key = "check_for_updates"

    def __init__(self, runtime: UpdateRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, CHECK_BUTTON_ENTITY, "check_for_updates")

    async def async_press(self) -> None:
        """Write a check request, or say why not."""
        await self.runtime.async_check(self._user())
