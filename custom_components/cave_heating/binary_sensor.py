"""Window pause and problem per room, presence for the home (concept section 5.2)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import AIRING_DAMP, ATTR_MESSAGES, ATTR_PRESENCE, ATTR_THERMOSTATS
from .entity import HomeEntity, RoomEntity, WatchedEntity
from .language import current, written

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime
    from .schema import WatchedRoomConfig

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the occupancy sensor, and window and problem sensors per room."""
    runtime = entry.runtime_data

    def add(rooms: list[RoomRuntime]) -> None:
        async_add_entities(
            entity
            for room in rooms
            for entity in (WindowOpenSensor(runtime, room), ProblemSensor(runtime, room))
        )

    def add_damp(room_ids: set[str]) -> None:
        entities: list[BinarySensorEntity] = [
            AiringDampSensor(runtime, runtime.rooms[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.rooms
        ]
        entities += [
            WatchedAiringDampSensor(runtime, runtime.watched[room_id])
            for room_id in sorted(room_ids)
            if room_id in runtime.watched
        ]
        runtime.damp_sensors |= room_ids
        async_add_entities(entities)

    async_add_entities([OccupiedSensor(runtime)])
    add(list(runtime.rooms.values()))
    add_damp(runtime.wanted_damp_sensors())
    runtime.register_room_adder(add)
    runtime.register_damp_adder(add_damp)


class WindowOpenSensor(RoomEntity, BinarySensorEntity):
    """``binary_sensor.cave_<room>_window_open``: on while the window pause is in effect.

    It has no device class: it is the pause, which starts after the open delay and ends after the
    close delay, not the window, so "Open" and "Closed" would contradict the contact's own row.
    The translations name its states "Paused" and "Not paused".
    """

    _attr_translation_key = "window_pause"

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "binary_sensor", "window_open")

    @property
    def is_on(self) -> bool | None:
        """Whether the window pause is in effect."""
        room = self.room
        return room.windows.paused if room else None


class ProblemSensor(RoomEntity, BinarySensorEntity):
    """``binary_sensor.cave_<room>_problem``: on when something needs attention.

    A held thermostat is not a problem: ``cave device-check`` holds one on purpose.
    """

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_translation_key = "problem"

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "binary_sensor", "problem")

    @property
    def is_on(self) -> bool | None:
        """Whether anything in the room needs attention."""
        room = self.room
        return bool(self.runtime.problems(room)) if room else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``thermostats``: the status of each; ``messages``: what is wrong, in words."""
        room = self.room
        if room is None:
            return {}
        return {
            ATTR_THERMOSTATS: self.runtime.thermostat_statuses(room),
            ATTR_MESSAGES: [
                written(item, current(self.hass)) for item in self.runtime.problems(room)
            ],
        }


def _damp(runtime: HeatingRuntime, room_id: str) -> bool | None:
    hints = runtime.summer_hints
    return None if hints is None else hints.now_damp.get(room_id)


class AiringDampSensor(RoomEntity, BinarySensorEntity):
    """``binary_sensor.cave_<room>_airing_damp``: on while airing would bring damp in (concept
    section 5.15, E8), unavailable while a reading is missing."""

    _attr_translation_key = AIRING_DAMP

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "binary_sensor", AIRING_DAMP)

    @property
    def available(self) -> bool:
        """While both readings of the room and the outdoor two are known."""
        return super().available and _damp(self.runtime, self.room_id) is not None

    @property
    def is_on(self) -> bool | None:
        """Whether airing would bring damp in."""
        return _damp(self.runtime, self.room_id)


class WatchedAiringDampSensor(WatchedEntity, BinarySensorEntity):
    """The same for a room without a thermostat."""

    _attr_translation_key = AIRING_DAMP

    def __init__(self, runtime: HeatingRuntime, room: WatchedRoomConfig) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room, "binary_sensor", AIRING_DAMP)

    @property
    def available(self) -> bool:
        """While both readings of the room and the outdoor two are known."""
        return super().available and _damp(self.runtime, self.room_id) is not None

    @property
    def is_on(self) -> bool | None:
        """Whether airing would bring damp in."""
        return _damp(self.runtime, self.room_id)


class OccupiedSensor(HomeEntity, BinarySensorEntity):
    """``binary_sensor.cave_home_occupied``: presence after the away delay.

    Its attribute ``presence`` names the entities of ``presence`` in the applied file, so that the
    notification package can tell the phones the heating relies on from a guest's phone. A
    configuration, not a reading: the recorder leaves it out.
    """

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_translation_key = "home_occupied"
    _unrecorded_attributes = frozenset({ATTR_PRESENCE})

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID."""
        super().__init__(runtime, "binary_sensor", "home_occupied")

    @property
    def is_on(self) -> bool:
        """Whether someone is home, after the away delay."""
        return self.runtime.occupied

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``presence``: the entities the file lists under ``presence``, empty without any."""
        return {ATTR_PRESENCE: list(self.runtime.config.presence)}
