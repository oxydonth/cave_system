"""``binary_sensor.cave_cooling_<room>_problem``: on when something needs attention (14.5).

The attribute ``messages`` says what, in words; ``unit`` the state of the commands to the unit
(``ok``, ``pending``, ``unresponsive``, ``refused``, ``held``, ``unreachable``); ``radiators``
each thermostat that rule C1 reads, ``off`` or what makes it count as heating.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .care import CareEntry, due
from .const import ATTR_MESSAGES, ATTR_RADIATORS, ATTR_UNIT, care_entity, problem_entity
from .entity import CoolingEntity
from .language import current, written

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
        async_add_entities(ProblemSensor(runtime, room_id) for room_id in runtime.rooms)
        async_add_entities(
            CareDue(runtime, room.id, item) for room in runtime.config.rooms for item in room.care
        )


class ProblemSensor(CoolingEntity, BinarySensorEntity):
    """On while a problem stands."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problem"

    def __init__(self, runtime: CoolingRuntime, room_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room_id, problem_entity(room_id), "problem")

    @property
    def is_on(self) -> bool:
        """Whether anything needs attention."""
        return bool(self.logic.problems)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What, the unit, the radiators."""
        logic = self.logic
        return {
            ATTR_MESSAGES: [written(item, current(self.hass)) for item in logic.problems],
            ATTR_UNIT: str(logic.unit_status),
            ATTR_RADIATORS: dict(logic.radiators.statuses),
        }


class CareDue(CoolingEntity, BinarySensorEntity):
    """On while a care is due (L11); named by its task."""

    def __init__(self, runtime: CoolingRuntime, room_id: str, item: CareEntry) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room_id, care_entity(room_id, item.id), f"care_{item.id}")
        self._entry = item.id
        self._attr_name = item.task

    async def async_added_to_hass(self) -> None:
        """Follow the hours too."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.async_add_care_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        """The count has reached the number."""
        count, every, _ = self.runtime.care_status(self.room_id, self._entry)
        return due(count, every)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The count, the number, and since when it counts."""
        count, every, since = self.runtime.care_status(self.room_id, self._entry)
        return {
            "count": count,
            "every": every,
            "unit": "hours",
            "since": datetime.fromtimestamp(since, tz=UTC).isoformat(),
        }
