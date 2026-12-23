"""``sensor.cave_bins``: the date of the next collection (concept section 21.3).

The attributes: ``bins``, every bin in the file's order with its ``name`` and next ``date`` (not
recorded); ``last_date``, of any bin; and ``days_until``, the days to the next collection, by
which the start view's card is shown. Without a date left the state is unknown. With the city's
form also ``fetched``, the day of the last calendar taken from it; ``problem``, a word of rule
T11 or none; and ``unknown_entries``, how many unknown entries lie ahead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, SENSOR_ENTITY

if TYPE_CHECKING:
    from .runtime import BinsRuntime, CaveBinsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveBinsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the one sensor."""
    if entry.runtime_data is not None:
        async_add_entities([BinsSensor(entry.runtime_data)])


class BinsSensor(SensorEntity):
    """The next collection."""

    _attr_has_entity_name = False
    _attr_should_poll = False
    _attr_name = "Bins"
    _attr_icon = "mdi:trash-can-outline"
    _attr_unique_id = "bins"
    _attr_device_class = SensorDeviceClass.DATE
    _unrecorded_attributes = frozenset({"bins"})

    def __init__(self, runtime: BinsRuntime) -> None:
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
        today = self.runtime.today()
        bins = self.runtime.next_dates(today)
        soonest = min((item.date for item in bins if item.date is not None), default=None)
        last = self.runtime.last_date()
        self._attr_native_value = soonest
        self._attr_extra_state_attributes = {
            "bins": [
                {"name": item.name, "date": None if item.date is None else item.date.isoformat()}
                for item in bins
            ],
            "last_date": None if last is None else last.isoformat(),
            "days_until": None if soonest is None else (soonest - today).days,
        }
        if self.runtime.config.form is not None:
            state = self.runtime.state
            self._attr_extra_state_attributes |= {
                "fetched": None if state.fetched is None else state.fetched.isoformat(),
                "problem": state.problem,
                "unknown_entries": self.runtime.unknown_ahead(today),
            }
