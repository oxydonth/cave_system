"""``sensor.cave_parcels``: the parcels not delivered yet (concept section 19.4).

The attributes: ``parcels``, the list in the order of arrival, delivered ones of today at its
end (not recorded); ``listed``, its length, which is what the dashboard's cards are shown by;
``mailbox`` (``ok`` or ``unreachable``) and ``mailbox_since``, since when it is unreachable. All
of it is a fixed vocabulary, dates and times (P4); no number of a parcel is shown (P9).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, SENSOR_ENTITY
from .ledger import waiting

if TYPE_CHECKING:
    from .runtime import CaveParcelsConfigEntry, ParcelsRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveParcelsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the one sensor."""
    if entry.runtime_data is not None:
        async_add_entities([ParcelsSensor(entry.runtime_data)])


class ParcelsSensor(SensorEntity):
    """The number of parcels expected."""

    _attr_has_entity_name = False
    _attr_should_poll = False
    _attr_name = "Parcels"
    _attr_icon = "mdi:package-variant-closed"
    _attr_unique_id = "parcels"
    _unrecorded_attributes = frozenset({"parcels"})

    def __init__(self, runtime: ParcelsRuntime) -> None:
        """Set the entity ID."""
        self.runtime = runtime
        self.entity_id = SENSOR_ENTITY

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID (concept 19.4)."""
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
        """Take the number, the list and the mailbox; the list is worked out once."""
        shown = self.runtime.lines()
        since = self.runtime.unreachable_since
        self._attr_native_value = waiting(shown)
        self._attr_extra_state_attributes = {
            "parcels": [line.to_dict() for line in shown],
            "listed": len(shown),
            "mailbox": self.runtime.mailbox,
            "mailbox_since": None if since is None else since.isoformat(),
        }
