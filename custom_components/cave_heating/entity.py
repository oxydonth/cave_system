"""Base classes for the entities of concept section 5.2.

Every entity ID is set explicitly from the room id (``<domain>.cave_<room>_<key>``) and every
unique ID is ``<room id>_<key>``; the home's entities use ``home`` in place of a room id. The
entities hold no state of their own: they show what the controller in ``runtime.py`` decided and
pass hand actions to it.

One exception, rule V1 of work package 78: ``climate.cave_<room>``,
``sensor.cave_<room>_temperature`` and ``sensor.cave_<room>_mould_risk`` show one stored snapshot
of their room (``RoomDisplay``), in which a measured number that moved only a little waits up to
five minutes. Every write of a changed state is a row in the recorder's database, and a Bluetooth
thermometer changes a number several times a minute. Only what is shown waits: nothing that
decides reads these entities (V2).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import CALLBACK_TYPE, HassJob, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from .const import DOMAIN, HOME_DEVICE_ID, ROOM_DEVICE_PREFIX, WATCHED_DEVICE_PREFIX

if TYPE_CHECKING:
    from .runtime import HeatingRuntime, RoomRuntime
    from .schema import WatchedRoomConfig

MANUFACTURER = "cave_system"

# Rule V1: how long a changed number is held back, and the moves that are written at once, in
# tenths: 0.2 °C and 2 %. Tenths, because 21.3 - 21.1 is less than 0.2 in floats.
WRITE_AFTER: Final = timedelta(minutes=5)
_TEMPERATURE_STEP: Final = 2
_HUMIDITY_STEP: Final = 20


@dataclass(frozen=True, slots=True)
class View:
    """What one entity shows of its room. A change of ``fixed`` is written at once, as is a
    number that appears or disappears; the room's ``temperature`` and ``humidity`` are written at
    once when they move by the steps of V1; anything in ``derived`` only ever waits."""

    fixed: Mapping[str, Any]
    temperature: float | None = None
    humidity: float | None = None
    derived: Mapping[str, float] = field(default_factory=dict)


def _tenths(value: float | None) -> int | None:
    return None if value is None else round(round(value, 1) * 10)


def _at_once(old: View, new: View) -> bool:
    """Whether ``new`` may not wait (V1)."""
    if old.fixed != new.fixed or old.derived.keys() != new.derived.keys():
        return True
    for before, after, step in (
        (old.temperature, new.temperature, _TEMPERATURE_STEP),
        (old.humidity, new.humidity, _HUMIDITY_STEP),
    ):
        first, then = _tenths(before), _tenths(after)
        if first is None or then is None:
            if first != then:
                return True
        elif abs(then - first) >= step:
            return True
    return False


def _differs(old: View, new: View) -> bool:
    """Whether ``new`` shows anything ``old`` does not (a temperature is shown to a tenth)."""
    return (
        _at_once(old, new)
        or _tenths(old.temperature) != _tenths(new.temperature)
        or old.humidity != new.humidity
        or old.derived != new.derived
    )


class Snapshot:
    """The views of one room's entities as last written, and when (rule V1). No Home Assistant:
    the test of a day of readings runs it as the entities do."""

    def __init__(self) -> None:
        """Nothing written yet."""
        self.views: dict[str, View] = {}
        self.written_at: datetime | None = None

    def offer(self, live: Mapping[str, View], now: datetime) -> tuple[bool, datetime | None]:
        """Take ``live``, what the entities would show now, if it is due: whether it was taken,
        and if not, when a held change falls due (None: nothing is held)."""
        written_at = self.written_at
        if (
            written_at is not None
            and live.keys() == self.views.keys()
            and not any(_at_once(self.views[key], view) for key, view in live.items())
        ):
            if not any(_differs(self.views[key], view) for key, view in live.items()):
                return False, None
            due = written_at + WRITE_AFTER
            # A clock set back does not hold a value for longer.
            if written_at <= now < due:
                return False, due
        self.views = dict(live)
        self.written_at = now
        return True, None


def room_device_info(room: RoomRuntime) -> DeviceInfo:
    """One device per room, placed in the Home Assistant area named like the room."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{ROOM_DEVICE_PREFIX}{room.config.id}")},
        name=room.config.name,
        suggested_area=room.config.name,
        manufacturer=MANUFACTURER,
        model="Room",
    )


def watched_device_info(room: WatchedRoomConfig) -> DeviceInfo:
    """One device per watched room (``watched_rooms``, work package 51), placed in its area as a
    heated room's is, with a model that says it is not heated."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{WATCHED_DEVICE_PREFIX}{room.id}")},
        name=room.name,
        suggested_area=room.name,
        manufacturer=MANUFACTURER,
        model="Room without a thermostat",
    )


HOME_DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, HOME_DEVICE_ID)},
    translation_key="home",
    manufacturer=MANUFACTURER,
    model="Home",
)


class CaveEntity(Entity):
    """Shows the controller's state; written after every evaluation."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Keep the controller."""
        self.runtime = runtime

    async def async_added_to_hass(self) -> None:
        """Follow the controller."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.runtime.async_add_listener(self._on_evaluated, f"what {self.entity_id} shows")
        )

    @callback
    def _on_evaluated(self) -> None:
        """After every evaluation: write the state."""
        self.async_write_ha_state()


class HeldEntity(CaveEntity):
    """An entity that shows its room's stored snapshot (rule V1). Its properties read ``view``
    and nothing else, so that a write Home Assistant makes by itself shows no held value."""

    room_id: str
    view: View
    _display: RoomDisplay

    def live_view(self) -> View:
        """What the entity would show now."""
        raise NotImplementedError

    async def async_added_to_hass(self) -> None:
        """Follow the controller, and join the room's snapshot."""
        await super().async_added_to_hass()
        displays = self.runtime.displays
        if (display := displays.get(self.room_id)) is None:
            display = displays[self.room_id] = RoomDisplay(self.hass, displays, self.room_id)
        self._display = display
        self.async_on_remove(display.join(self))

    @callback
    def _on_evaluated(self) -> None:
        """After every evaluation: write the state, of the snapshot as it is now."""
        self._display.update(skip=self)
        self.async_write_ha_state()


class RoomDisplay:
    """One room's snapshot, the entities that show it, and the timer of a held value (V1)."""

    def __init__(self, hass: HomeAssistant, displays: dict[str, RoomDisplay], room_id: str) -> None:
        """Without entities."""
        self._hass = hass
        self._displays = displays
        self._room_id = room_id
        self._entities: dict[str, HeldEntity] = {}
        self._snapshot = Snapshot()
        self._due: datetime | None = None
        self._unsub_timer: CALLBACK_TYPE | None = None

    @callback
    def join(self, entity: HeldEntity) -> CALLBACK_TYPE:
        """Add an entity; returns the function that removes it."""
        key = str(entity.unique_id)
        self._entities[key] = entity
        self.update(skip=entity)
        # Home Assistant writes the joining entity itself, once it is added.
        entity.view = self._snapshot.views[key]

        @callback
        def leave() -> None:
            # A removed entity holds nothing back: whoever still has it sees it as it is.
            entity.view = entity.live_view()
            if self._entities.get(key) is entity:
                del self._entities[key]
            if not self._entities:
                self._set_timer(None)
                self._displays.pop(self._room_id, None)

        return leave

    @callback
    def update(self, skip: HeldEntity | None = None) -> None:
        """Store what is due and write it, all of the room at one moment; ``skip`` is written by
        the caller. A value held back is written by a timer, not by the next reading."""
        live = {key: entity.live_view() for key, entity in self._entities.items()}
        taken, due = self._snapshot.offer(live, dt_util.utcnow())
        self._set_timer(due)
        if not taken:
            return
        for key, entity in self._entities.items():
            entity.view = self._snapshot.views[key]
        for entity in self._entities.values():
            if entity is not skip:
                entity.async_write_ha_state()

    @callback
    def _set_timer(self, due: datetime | None) -> None:
        if due == self._due:
            return
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        self._due = due
        if due is not None:
            self._unsub_timer = async_track_point_in_utc_time(
                self._hass, HassJob(self._on_timer, cancel_on_shutdown=True), due
            )

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        self._due = None
        self.update()


class HomeEntity(CaveEntity):
    """An entity of the home device."""

    _attr_device_info = HOME_DEVICE_INFO

    def __init__(self, runtime: HeatingRuntime, domain: str, key: str) -> None:
        """Set ``<domain>.cave_<key>`` and the unique ID ``home_<key>``."""
        super().__init__(runtime)
        self.entity_id = f"{domain}.cave_{key}"
        self._attr_unique_id = f"{HOME_DEVICE_ID}_{key.removeprefix('home_')}"


class RoomEntity(CaveEntity):
    """An entity of a room's device."""

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime, domain: str, key: str) -> None:
        """Set ``<domain>.cave_<room>[_<key>]`` and the unique ID ``<room>_<key>``."""
        super().__init__(runtime)
        self.room_id = room.config.id
        suffix = "" if domain == "climate" else f"_{key}"
        self.entity_id = f"{domain}.cave_{self.room_id}{suffix}"
        self._attr_unique_id = f"{self.room_id}_{key}"
        self._attr_device_info = room_device_info(room)

    @property
    def room(self) -> RoomRuntime | None:
        """The room, or None once it has been removed from the file."""
        return self.runtime.rooms.get(self.room_id)

    @property
    def available(self) -> bool:
        """Room entities exist as long as the room does."""
        return self.room is not None


class WatchedEntity(CaveEntity):
    """An entity of a watched room's device (work package 51)."""

    def __init__(
        self, runtime: HeatingRuntime, room: WatchedRoomConfig, domain: str, key: str
    ) -> None:
        """Set ``<domain>.cave_<room>_<key>`` and the unique ID ``<room>_<key>``, as a heated
        room's; the ids of both kinds of room are distinct (concept section 5.1)."""
        super().__init__(runtime)
        self.room_id = room.id
        self.entity_id = f"{domain}.cave_{self.room_id}_{key}"
        self._attr_unique_id = f"{self.room_id}_{key}"
        self._attr_device_info = watched_device_info(room)

    @property
    def available(self) -> bool:
        """As long as the file lists the room under ``watched_rooms``."""
        return self.room_id in self.runtime.watched
