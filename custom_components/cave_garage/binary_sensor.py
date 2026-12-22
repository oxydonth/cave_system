"""``binary_sensor.cave_garage_problem``: a problem a person has to look at (G2, G7).

On while a command did not do what it should, or the Shelly did something of its own. While it
is on, no command is carried out and the arrival rule does not open. It stays on across a
restart until a person clears it (``button.cave_garage_clear_problem`` or the service
``cave_garage.clear_problem``). The attribute ``messages`` says what happened.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PROBLEM_ENTITY
from .entity import GarageEntity
from .language import current, written

if TYPE_CHECKING:
    from .runtime import CaveGarageConfigEntry, GarageRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveGarageConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the problem sensor."""
    if entry.runtime_data is not None:
        async_add_entities([GarageProblemSensor(entry.runtime_data)])


class GarageProblemSensor(GarageEntity, BinarySensorEntity):
    """On while a problem stands."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problem"

    def __init__(self, runtime: GarageRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, PROBLEM_ENTITY, "problem")

    @property
    def is_on(self) -> bool:
        """A problem stands."""
        return bool(self.runtime.logic.problem)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What happened, and since when."""
        logic = self.runtime.logic
        since = logic.problem_since
        return {
            "messages": [written(item, current(self.hass)) for item in logic.problem],
            "since": None if since is None else datetime.fromtimestamp(since, tz=UTC).isoformat(),
        }
