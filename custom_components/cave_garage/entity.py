"""The base of the garage door's entities (concept section 13.5).

Every entity ID is set explicitly (``<domain>.cave_garage_<key>``, the cover
``cover.cave_garage_door``) and the unique IDs are the keys. All belong to one device, the
garage door. The entities hold no state of their own: they show what the controller in
``runtime.py`` decided and pass a person's actions to it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DEVICE_ID, DOMAIN

if TYPE_CHECKING:
    from .runtime import GarageRuntime

DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, DEVICE_ID)},
    translation_key="garage_door",
    manufacturer="cave_system",
    model="Garage door",
)


class GarageEntity(Entity):
    """Shows the controller's state; written whenever it may have changed."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_info = DEVICE_INFO

    def __init__(self, runtime: GarageRuntime, entity_id: str, unique_id: str) -> None:
        """Set the entity ID and the unique ID."""
        self.runtime = runtime
        self.entity_id = entity_id
        self._expected_entity_id = entity_id
        self._attr_unique_id = unique_id

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID (concept 13.5)."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))
        issue = f"entity_id_taken_{self._attr_unique_id}"
        if self.entity_id == self._expected_entity_id:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
        # Another entity has the ID, for example the problem sensor of a heating room whose id
        # is "garage": the card and the notifications package would show the other entity.
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="entity_id_taken",
            translation_placeholders={
                "expected": self._expected_entity_id,
                "actual": self.entity_id,
            },
        )
