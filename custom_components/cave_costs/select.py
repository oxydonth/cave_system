"""The form on the costs view: which radiator the value is for (concept section 15.3); and the
calculator's room and change (concept section 15.7)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .calculator import ALL_CHANGES, CHANGES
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
    kinds = {
        "reading_radiator": RadiatorSelect,
        "calculator_room": CalculatorRoom,
        "calculator_change": CalculatorChange,
    }
    async_add_entities(
        kinds[planned.what](runtime, planned) for planned in planned_for(runtime, "select")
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


ALL_ROOMS = "All rooms"


class CalculatorRoom(CostsEntity, SelectEntity):
    """Every room, or one: the rooms by name."""

    def _names(self) -> dict[str, str | None]:
        config = self.runtime.config
        names: dict[str, str | None] = {ALL_ROOMS: None}
        for room in config.rooms if config else ():
            name = room.name if room.name not in names else f"{room.name} ({room.id})"
            names[name] = room.id
        for room_id, cooled in self.runtime.cooled_names().items():
            if room_id in names.values():
                continue
            name = cooled if cooled not in names else f"{cooled} ({room_id})"
            names[name] = room_id
        return names

    @property
    def options(self) -> list[str]:
        return list(self._names())

    @property
    def current_option(self) -> str | None:
        for name, room_id in self._names().items():
            if room_id == self.runtime.calc_room:
                return name
        return None

    async def async_select_option(self, option: str) -> None:
        self.runtime.calc_room = self._names()[option]
        self.runtime.notify()


class CalculatorChange(CostsEntity, SelectEntity):
    """What the calculator changes: a temperature, the comfort hours or days away; and, with
    cooling costs, the cooling target."""

    @property
    def options(self) -> list[str]:
        return list(ALL_CHANGES if self.runtime.cooled_names() else CHANGES)

    @property
    def current_option(self) -> str | None:
        return self.runtime.calc_change

    async def async_select_option(self, option: str) -> None:
        self.runtime.calc_change = option
        self.runtime.notify()
