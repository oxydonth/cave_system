"""``sensor.cave_cooling_<room>_reason``: why the room cools or does not (concept 14.5)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import reason_entity
from .entity import CoolingEntity
from .logic import Reason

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
        async_add_entities(ReasonSensor(runtime, room_id) for room_id in runtime.rooms)


class ReasonSensor(CoolingEntity, SensorEntity):
    """One of the reasons of ``logic.Reason``."""

    _attr_translation_key = "reason"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [str(reason) for reason in Reason]

    def __init__(self, runtime: CoolingRuntime, room_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room_id, reason_entity(room_id), "reason")

    @property
    def native_value(self) -> str:
        """The reason."""
        return str(self.logic.reason)
