"""The form on the costs view: which radiator the value is for (concept section 15.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import CostsEntity, planned_for

if TYPE_CHECKING:
    from .runtime import CostsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CostsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities(
        RadiatorSelect(runtime, planned) for planned in planned_for(runtime, "select")
    )


class RadiatorSelect(CostsEntity, SelectEntity):
    """The radiators by name; the chosen one is what the form's buttons act on."""

    def _names(self) -> dict[str, str]:
        config = self.runtime.config
        names: dict[str, str] = {}
        for radiator in config.radiators if config else ():
            name = (
                radiator.name if radiator.name not in names else f"{radiator.name} ({radiator.id})"
            )
            names[name] = radiator.id
        return names

    @property
    def options(self) -> list[str]:
        return list(self._names())

    @property
    def current_option(self) -> str | None:
        for name, radiator_id in self._names().items():
            if radiator_id == self.runtime.form_radiator:
                return name
        return None

    async def async_select_option(self, option: str) -> None:
        self.runtime.form_radiator = self._names()[option]
        self.runtime.refresh()
