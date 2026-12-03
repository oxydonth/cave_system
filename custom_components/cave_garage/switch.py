"""``switch.cave_garage_arrival_opening``: whether the door opens by itself on arrival (13.4).

Off after the install. Its value is stored in a file of its own at every change, before the
change takes effect, so that a switch turned off stays off across a power cut. It is off whenever
the stored value cannot be read, and after a restore, because ``cave backup`` leaves the file
out. It exists only while the configuration has an ``arrival`` block.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ARRIVAL_SWITCH_ENTITY
from .entity import GarageEntity

if TYPE_CHECKING:
    from .runtime import CaveGarageConfigEntry, GarageRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveGarageConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switch when the arrival rule is configured."""
    runtime = entry.runtime_data
    if runtime is not None and runtime.config.arrival is not None:
        async_add_entities([ArrivalOpeningSwitch(runtime)])


class ArrivalOpeningSwitch(GarageEntity, SwitchEntity):
    """Arrival opening, on or off."""

    _attr_translation_key = "arrival_opening"

    def __init__(self, runtime: GarageRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, ARRIVAL_SWITCH_ENTITY, "arrival_opening")

    @property
    def is_on(self) -> bool:
        """What the controller follows."""
        return self.runtime.logic.arrival_opening

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch arrival opening on."""
        await self.runtime.async_set_arrival_opening(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch arrival opening off."""
        await self.runtime.async_set_arrival_opening(False)
