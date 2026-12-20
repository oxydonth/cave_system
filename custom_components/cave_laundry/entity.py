"""The base of the laundry's entities (concept section 17.4).

Every entity ID is set explicitly (``sensor.cave_laundry_<id>``,
``button.cave_laundry_<id>_emptied``, ``binary_sensor.cave_laundry_<id>_problem``) and the unique
IDs are ``<id>:<key>``. Each machine is a device of its own. The entities hold no state of their
own: they show what the controller in ``runtime.py`` decided and pass a person's press to it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN

if TYPE_CHECKING:
    from .logic import MachineLogic
    from .runtime import LaundryRuntime


def device_identifier(machine_id: str) -> tuple[str, str]:
    """The device registry's identifier of a machine."""
    return (DOMAIN, f"machine_{machine_id}")


class LaundryEntity(Entity):
    """Shows a machine's state; written whenever it may have changed."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: LaundryRuntime, machine_id: str, entity_id: str, key: str) -> None:
        """Set the entity ID, the unique ID and the machine's device."""
        self.runtime = runtime
        self.machine_id = machine_id
        self.entity_id = entity_id
        self._expected_entity_id = entity_id
        self._attr_unique_id = f"{machine_id}:{key}"
        config = runtime.machines[machine_id].config
        self._attr_device_info = DeviceInfo(
            identifiers={device_identifier(machine_id)},
            name=config.name,
            manufacturer="cave_system",
            model="Washing machine" if config.kind == "washing_machine" else "Dryer",
        )

    @property
    def logic(self) -> MachineLogic:
        """The machine's rules."""
        return self.runtime.machines[self.machine_id]

    async def async_added_to_hass(self) -> None:
        """Follow the controller; say so when the entity did not get its ID (concept 17.4)."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))
        issue = f"entity_id_taken_{self.machine_id}_{self._attr_unique_id.split(':', 1)[1]}"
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
