"""The base of the two entities: one device, "cave_system", explicit entity IDs, no polling.

The entities hold no state of their own: they show what ``runtime.py`` last read and pass a
person's actions to it.
"""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DEVICE_ID, DEVICE_NAME, DOMAIN
from .runtime import UpdateRuntime

DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, DEVICE_ID)},
    name=DEVICE_NAME,
    manufacturer="cave_system",
    model="Server",
    entry_type=DeviceEntryType.SERVICE,
)


class CaveUpdateEntity(Entity):
    """Shows what the runtime read; written whenever that may have changed."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_info = DEVICE_INFO
    _attr_entity_picture = None

    def __init__(self, runtime: UpdateRuntime, entity_id: str, unique_id: str) -> None:
        """Set the entity ID, which does not depend on the language, and the unique ID."""
        self.runtime = runtime
        self.entity_id = entity_id
        self._attr_unique_id = unique_id

    async def async_added_to_hass(self) -> None:
        """Follow the runtime."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))

    def _user(self) -> str | None:
        """The user who called the action, ``None`` for an automation."""
        context = self._context
        return context.user_id if context is not None else None
