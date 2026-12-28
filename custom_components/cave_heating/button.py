"""``button.cave_<room>_resume_schedule`` (concept section 5.2), and ``button.cave_end_holiday``
(concept section 5.11) while ``holiday`` is configured."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components.button import ButtonEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEntity, RoomEntity
from .features import DeclaredEntity, Feature

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a resume button per room, and the buttons the file asks for, also after a reload."""
    runtime = entry.runtime_data

    def add(rooms: list[RoomRuntime]) -> None:
        async_add_entities(ResumeScheduleButton(runtime, room) for room in rooms)

    def add_declared(_feature: Feature[Any] | None, declared: DeclaredEntity) -> None:
        async_add_entities([DECLARED_BUTTONS[declared.key](runtime)])

    def add_radiator(room_ids: set[str]) -> None:
        async_add_entities(
            RadiatorResetButton(runtime, runtime.rooms[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.rooms
        )

    add(list(runtime.rooms.values()))
    add_radiator(runtime.wanted_radiator_rooms())
    runtime.radiator_rooms |= runtime.wanted_radiator_rooms()
    runtime.register_radiator_adder(add_radiator)
    runtime.register_room_adder(add)
    runtime.register_declared_adder(Platform.BUTTON, add_declared)


class ResumeScheduleButton(RoomEntity, ButtonEntity):
    """Ends a boost or override."""

    _attr_translation_key = "resume_schedule"

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "button", "resume_schedule")

    async def async_press(self) -> None:
        """Resume the schedule."""
        if (room := self.room) is not None:
            self.runtime.resume_schedule(room)


class RadiatorResetButton(RoomEntity, ButtonEntity):
    """ "This is the new normal": the radiator check compares anew from now (section 5.16)."""

    _attr_translation_key = "radiator_reset"

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``button.cave_<room>_radiator_reset``."""
        super().__init__(runtime, room, "button", "radiator_reset")

    @property
    def available(self) -> bool:
        """While the room has its radiator sensor."""
        return super().available and self.room_id in self.runtime.wanted_radiator_rooms()

    async def async_press(self) -> None:
        """Compare anew."""
        self.runtime.reset_radiator(self.room_id)


class EndHolidayButton(HomeEntity, ButtonEntity):
    """Ends every holiday in effect now, from the dashboard or the calendar (H5); refused while
    none is."""

    _attr_translation_key = "end_holiday"

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``button.cave_end_holiday``."""
        super().__init__(runtime, "button", "end_holiday")

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.holiday is not None

    async def async_press(self) -> None:
        """End the holiday."""
        self.runtime.end_holiday()


#: The home's buttons that a feature declares (``features.py``), by their key.
DECLARED_BUTTONS: Final[dict[str, Callable[[HeatingRuntime], ButtonEntity]]] = {
    "end_holiday": EndHolidayButton,
}
