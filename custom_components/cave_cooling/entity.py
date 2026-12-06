"""The base of the cooled rooms' entities (concept section 14.5).

Every entity ID is set explicitly from the room id (``<domain>.cave_cooling_<room>[_<key>]``)
and every unique ID is ``<room id>_<key>``. Each cooled room is a device, placed in the area of
its heating room, or of its own name. The entities hold no state of their own: they show what
the controller in ``runtime.py`` decided and pass a person's actions to it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, ROOM_DEVICE_PREFIX

if TYPE_CHECKING:
    from .logic import RoomLogic
    from .runtime import CoolingRuntime


class CoolingEntity(Entity):
    """An entity of a cooled room."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: CoolingRuntime, room_id: str, entity_id: str, key: str) -> None:
        """Set the entity ID, the unique ID and the room's device."""
        self.runtime = runtime
        self.room_id = room_id
        self.entity_id = entity_id
        self._expected_entity_id = entity_id
        self._attr_unique_id = f"{room_id}_{key}"
        config = runtime.rooms[room_id].config
        area = config.name
        if config.heating_room is not None:
            heating = runtime.config.heating_room(config.heating_room)
            if heating is not None:
                area = heating.name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{ROOM_DEVICE_PREFIX}{room_id}")},
            name=config.name,
            suggested_area=area,
            manufacturer="cave_system",
            model="Cooled room",
        )

    @property
    def logic(self) -> RoomLogic:
        """The room's rules."""
        return self.runtime.rooms[self.room_id]

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))
        issue = f"entity_id_taken_{self._attr_unique_id}"
        if self.entity_id == self._expected_entity_id:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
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
