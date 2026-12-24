"""``sensor.cave_batteries``: how many batteries are to be changed now or soon (concept 6).

The attributes, none of them recorded: ``batteries``, every battery with its ``name``, ``level``,
``outlook`` (``low``, ``weeks``, ``months``, ``unknown`` or ``flag``), ``weeks``, ``type`` and
``count``; ``to_buy``, the types of the due ones with their number; and ``without_type``, the
names of the due ones without a type in ``batteries.yaml``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, SENSOR_ENTITY
from .runtime import to_buy

if TYPE_CHECKING:
    from .runtime import BatteriesRuntime, CaveBatteriesConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveBatteriesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the one sensor."""
    if entry.runtime_data is not None:
        async_add_entities([BatteriesSensor(entry.runtime_data)])


class BatteriesSensor(SensorEntity):
    """The batteries to change now or soon."""

    _attr_has_entity_name = False
    _attr_should_poll = False
    _attr_name = "Batteries to change"
    _attr_icon = "mdi:battery-clock"
    _attr_unique_id = "batteries"
    _unrecorded_attributes = frozenset({"batteries", "to_buy", "without_type"})

    def __init__(self, runtime: BatteriesRuntime) -> None:
        """Set the entity ID."""
        self.runtime = runtime
        self.entity_id = SENSOR_ENTITY

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID."""
        await super().async_added_to_hass()
        self._show()
        self.async_on_remove(self.runtime.async_add_listener(self._changed))
        if self.entity_id == SENSOR_ENTITY:
            ir.async_delete_issue(self.hass, DOMAIN, "entity_id_taken")
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            "entity_id_taken",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="entity_id_taken",
            translation_placeholders={"expected": SENSOR_ENTITY, "actual": self.entity_id},
        )

    @callback
    def _changed(self) -> None:
        self._show()
        self.async_write_ha_state()

    def _show(self) -> None:
        batteries = self.runtime.batteries()
        due = [item for item in batteries if item.due]
        self._attr_native_value = len(due)
        self._attr_extra_state_attributes = {
            "batteries": [
                {
                    "name": item.name,
                    "level": item.level,
                    "outlook": item.kind,
                    "weeks": item.weeks,
                    "type": None if item.of is None else item.of.type,
                    "count": None if item.of is None else item.of.count,
                }
                for item in batteries
            ],
            "to_buy": [{"type": kind, "count": count} for kind, count in to_buy(due)],
            "without_type": [item.name for item in due if item.of is None],
        }
