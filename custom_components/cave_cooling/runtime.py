"""Cooling in Home Assistant: what the rules of ``logic.py`` read, and what they do.

The runtime follows each cooled room's unit, its silent switch, room sensor and schedules, the
heating's entities that rule C1 reads (concept section 14.4: the home mode, the occupancy, the
heating room's reason, the rooms' problem sensors and the thermostats' own climate entities),
feeds every change into the room's ``RoomLogic`` and carries out what it answers: commands to
the unit through Home Assistant's climate and switch services, notifications through
``script.cave_notify`` (concept sections 4.5 and 6) or, while that script does not exist, a
persistent notification. What has to outlast a restart (C11) is stored a moment after every
change and when Home Assistant stops.

Nothing is sent before Home Assistant has finished starting (C8, C11). A reload of the
integration is a start too.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STOP,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import care
from .const import (
    APPLIED_FILE_PARTS,
    CARE_ACTION,
    CARE_KEY,
    CARE_LOOK_SECONDS,
    CARE_VERSION,
    DOMAIN,
    HEATING_APPLIED_PARTS,
    HOME_MODE_ENTITY,
    NOTIFICATION_TITLE,
    NOTIFY_SCRIPT,
    OCCUPIED_ENTITY,
    PHONE_ACTION_EVENT,
    STORAGE_KEY,
    STORAGE_SAVE_DELAY_SECONDS,
    STORAGE_VERSION,
    heating_problem_entity,
    heating_reason_entity,
)
from .hours import Looks
from .language import SETTING, current, written
from .logic import (
    PLAUSIBLE_MAXIMUM,
    PLAUSIBLE_MINIMUM,
    Action,
    Command,
    Dismiss,
    Environment,
    Heating,
    Notify,
    RoomLogic,
    Stored,
    Thermostat,
    UnitReport,
    restored_moments,
)
from .schema import ConfigError, CoolingConfig, RoomConfig, load_file, load_heating_rooms
from .stored import async_load, read_part
from .texts import say

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
_UNAVAILABLE: Final = (STATE_UNAVAILABLE, STATE_UNKNOWN)
# The unique ID Zigbee2MQTT gives a device's last_seen sensor (as in cave_heating, section 5.4).
_LAST_SEEN_PREFIX: Final = "_last_seen_"

type CaveCoolingConfigEntry = ConfigEntry[CoolingRuntime | None]


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of cooling.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class FileResult:
    """The outcome of reading the applied copy."""

    config: CoolingConfig | None
    missing: bool = False
    errors: tuple[str, ...] = ()


def read_applied_file(config_dir: Path) -> FileResult:
    """Read and validate the applied copy against the applied heating.yaml. Blocking: run it in
    the executor. Never raises. A home without the file has no cooling."""
    path = config_dir.joinpath(*APPLIED_FILE_PARTS)
    try:
        if not path.is_file():
            return FileResult(None, missing=True)
        heating = config_dir.joinpath(*HEATING_APPLIED_PARTS)
        rooms = load_heating_rooms(heating) if heating.is_file() else ()
        config = load_file(path, rooms)
    except ConfigError as err:
        return FileResult(None, errors=tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.exception("Reading %s failed", path)
        return FileResult(None, errors=(f"The file {path} cannot be read: {err!r}.",))
    if not config.rooms:
        return FileResult(None)
    return FileResult(config)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)  # type: ignore[arg-type]
    except TypeError, ValueError, OverflowError:
        return None
    return result if math.isfinite(result) else None


def _local_time(seconds: float) -> str:
    return dt_util.as_local(datetime.fromtimestamp(seconds, tz=UTC)).strftime("%H:%M")


def _local_day(seconds: float) -> str:
    return dt_util.as_local(datetime.fromtimestamp(seconds, tz=UTC)).date().isoformat()


def unit_report(state: State | None) -> UnitReport:
    """The unit's climate entity as the rules read it."""
    if state is None or state.state in _UNAVAILABLE:
        return UnitReport(mode=None)
    attributes = state.attributes
    modes = attributes.get("hvac_modes") or ()
    fan_modes = attributes.get("fan_modes") or ()
    return UnitReport(
        mode=state.state,
        target=_number(attributes.get("temperature")),
        current=_number(attributes.get("current_temperature")),
        fan=attributes.get("fan_mode") if isinstance(attributes.get("fan_mode"), str) else None,
        preset=(
            attributes.get("preset_mode")
            if isinstance(attributes.get("preset_mode"), str)
            else None
        ),
        modes=tuple(str(mode) for mode in modes),
        fan_modes=tuple(str(mode) for mode in fan_modes),
        min_temp=_number(attributes.get("min_temp")) or 16.0,
        max_temp=_number(attributes.get("max_temp")) or 30.0,
        step=_number(attributes.get("target_temp_step")),
    )


class CoolingRuntime:
    """The cooling controller for one config entry: one ``RoomLogic`` per cooled room."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: CoolingConfig,
        stored: dict[str, Any] | None,
        stored_care: object = None,
    ) -> None:
        """Build each room's rules from what was stored."""
        self.hass = hass
        self.config = config
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        rooms_stored = stored.get("rooms", {}) if isinstance(stored, dict) else {}
        self.rooms: dict[str, RoomLogic] = {}
        now = self._now()
        for room in config.rooms:
            data = rooms_stored.get(room.id) if isinstance(rooms_stored, dict) else None
            # A room's part that cannot be read starts that room from its first-start values,
            # reported (``stored.py``); the other rooms keep theirs.
            self.rooms[room.id] = read_part(
                hass,
                DOMAIN,
                STORAGE_KEY,
                f"room {room.id}",
                partial(_restored_room, room, data, now),
                partial(_restored_room, room, None, now),
            )
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._stopped = False
        self._watched: dict[str, set[str]] = {}
        # Care by use (C13, L9 to L14): nothing of it in a home without ``care``.
        self._cares = {(room.id, item.id): item for room in config.rooms for item in room.care}
        self._care_store: Store[dict[str, Any]] = Store(hass, CARE_VERSION, CARE_KEY)
        self._care: care.Book | None = None
        if self._cares:
            self._care = care.Book(
                stored_care, self._cares, now, partial(read_part, hass, DOMAIN, CARE_KEY)
            )
        self._looks = {room_id: Looks() for room_id, _ in self._cares}
        # Each room's next 15-minute look (L10): its moment and its cancellation.
        self._look_timers: dict[str, tuple[float, CALLBACK_TYPE]] = {}
        self._care_saved = now
        self._care_wake: CALLBACK_TYPE | None = None
        self._care_started = False
        self._care_listeners: list[Callable[[], None]] = []
        self._care_phones = asyncio.Lock()

    # --- life cycle ---------------------------------------------------------------------------

    @staticmethod
    def _now() -> float:
        return dt_util.utcnow().timestamp()

    def _room_entities(self, room: RoomConfig) -> set[str]:
        entities = {room.unit, HOME_MODE_ENTITY, OCCUPIED_ENTITY}
        for optional in (
            room.silent_switch,
            room.temperature_sensor,
            room.schedule,
            room.quiet_schedule,
        ):
            if optional:
                entities.add(optional)
        if room.heating_room is not None:
            entities.add(heating_reason_entity(room.heating_room))
            entities.add(heating_problem_entity(room.heating_room))
        else:
            for heating in self.config.heating:
                entities.add(heating_problem_entity(heating.id))
        entities.update(self.config.thermostats(room))
        if room.temperature_sensor:
            entities.update(self._device_entities(room.temperature_sensor))
        return entities

    @callback
    def async_start(self) -> None:
        """Follow the entities; send nothing before Home Assistant has started."""
        now = self._now()
        watched: set[str] = set()
        for room in self.config.rooms:
            entities = self._room_entities(room)
            self._watched[room.id] = entities
            watched |= entities
            logic = self.rooms[room.id]
            logic.unit_report(now, unit_report(self.hass.states.get(room.unit)))
        self._unsubs.append(
            async_track_state_change_event(self.hass, sorted(watched), self._on_change)
        )
        units = sorted({room.unit for room in self.config.rooms})
        self._unsubs.append(async_track_state_report_event(self.hass, units, self._on_report))
        self._unsubs.append(async_at_started(self.hass, self._on_started))
        # The problem sensors' messages are written in the setting's language.
        self._unsubs.append(async_track_state_change_event(self.hass, [SETTING], self._on_language))
        for room in self.config.rooms:
            self._evaluate(room.id)
        if self._care is not None:
            self._unsubs.append(self.hass.bus.async_listen(PHONE_ACTION_EVENT, self._on_action))
            for room_id in self._looks:
                self._look(room_id)
            if self._care.changed:
                self._save_care()
            self._unsubs.append(async_at_started(self.hass, self._on_care_started))
            self._unsubs.append(
                self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._on_care_stop)
            )

    async def async_stop(self) -> None:
        """Stop following and store what has to outlast the stop."""
        self._stopped = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for unsub in self._timers.values():
            unsub()
        self._timers.clear()
        if self._care is not None:
            for room_id in self._looks:
                self._look(room_id)
            for _, unsub in self._look_timers.values():
                unsub()
            self._look_timers.clear()
            if self._care_wake is not None:
                self._care_wake()
                self._care_wake = None
            await self._care_store.async_save(self._care.to_dict())
        await self._store.async_save(self._data())

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something an entity shows may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    # --- what is heard ------------------------------------------------------------------------

    @callback
    def _on_language(self, _event: Event[Any]) -> None:
        for listener in list(self._listeners):
            listener()

    async def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        now = self._now()
        for room_id, logic in self.rooms.items():
            logic.home_assistant_started(now)
            self._evaluate(room_id)

    @callback
    def _on_change(self, event: Event[Any]) -> None:
        entity = event.data["entity_id"]
        self._heard(entity, event.data.get("new_state"))

    @callback
    def _on_report(self, event: Event[Any]) -> None:
        entity = event.data["entity_id"]
        self._heard(entity, self.hass.states.get(entity))

    def _heard(self, entity: str, state: State | None) -> None:
        if self._stopped:
            return
        now = self._now()
        for room in self.config.rooms:
            if entity not in self._watched.get(room.id, ()):
                continue
            logic = self.rooms[room.id]
            if entity == room.unit:
                if room.id in self._looks:
                    self._look(room.id)
                self._carry_out(room.id, logic.unit_report(now, unit_report(state)))
            self._evaluate(room.id)

    # --- what a person does in the UI ---------------------------------------------------------

    @callback
    def set_mode(self, room_id: str, on: bool) -> None:
        """The room switched on or off (C5, C9)."""
        self.rooms[room_id].set_mode(self._now(), on)
        self._evaluate(room_id)

    @callback
    def set_target(self, room_id: str, target: float) -> None:
        """A new cooling target (C4): refused outside what the unit accepts, with the range in
        the message, and rounded to its step otherwise (work package 48)."""
        logic = self.rooms[room_id]
        accepted = logic.target_range
        if not math.isfinite(target) or not accepted.accepts(target):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="temperature_out_of_range",
                translation_placeholders={
                    "temperature": f"{target:g}",
                    "min": f"{accepted.minimum:g}",
                    "max": f"{accepted.maximum:g}",
                    "step": f"{accepted.step:g}",
                },
            )
        logic.set_target(self._now(), accepted.fit(target))
        self._evaluate(room_id)

    @callback
    def resume(self, room_id: str) -> None:
        """The resume button or service (C9)."""
        self.rooms[room_id].resume(self._now())
        self._evaluate(room_id)

    # --- care by use ----------------------------------------------------------------------------
    # The unit's hours and what is due (C13, L9 to L14). Nothing here reaches ``_evaluate`` or a
    # ``RoomLogic``: it reads the unit's state, and it only tells.

    @callback
    def async_add_care_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever a care entity may have changed."""
        self._care_listeners.append(listener)

        def remove() -> None:
            self._care_listeners.remove(listener)

        return remove

    def care_status(self, room_id: str, entry_id: str) -> tuple[int, int, float]:
        """The whole hours, the number at which the care is due, and when the count began."""
        assert self._care is not None  # noqa: S101  (only for configured entries)
        state = self._care.states[room_id, entry_id]
        return int(state.seconds // 3600), self._cares[room_id, entry_id].every, state.since

    @callback
    def _look(self, room_id: str) -> None:
        """Count the time since the last look at the unit (L10)."""
        assert self._care is not None  # noqa: S101
        room = next(item for item in self.config.rooms if item.id == room_id)
        looks = self._looks[room_id]
        was_on = looks.on
        now = self._now()
        added = looks.look(now, unit_report(self.hass.states.get(room.unit)).on)
        if added:
            for (owner, _), state in self._care.states.items():
                if owner == room_id:
                    state.seconds += added
        if (was_on and not looks.on) or (
            looks.on and abs(now - self._care_saved) >= CARE_LOOK_SECONDS
        ):
            self._save_care()
        self._arm_look(room_id, now)
        if added:
            self._care_check()
            self._care_changed()

    @callback
    def _arm_look(self, room_id: str, now: float) -> None:
        """While the unit is on, look again at the latest when the counts are next to be
        written, and at least every 15 minutes."""
        armed = self._look_timers.get(room_id)
        target = None
        if self._looks[room_id].on and not self._stopped:
            target = min(self._care_saved, now) + CARE_LOOK_SECONDS
            target = target if target > now else now + CARE_LOOK_SECONDS
        if armed is not None:
            if armed[0] == target:
                return
            armed[1]()
            del self._look_timers[room_id]
        if target is None:
            return

        @callback
        def again(_now: datetime) -> None:
            del self._look_timers[room_id]
            self._look(room_id)

        moment = datetime.fromtimestamp(target, tz=UTC)
        self._look_timers[room_id] = (
            target,
            async_track_point_in_utc_time(self.hass, again, moment),
        )

    @callback
    def _on_care_stop(self, _event: Event[Any]) -> None:
        """Home Assistant stops, which does not unload the entry: write the hours (L14)."""
        if not self.hass.is_stopping:  # the event alone is no stop
            return
        for room_id in self._looks:
            self._look(room_id)
        self._save_care()

    @callback
    def care_done(self, room_id: str, entry_id: str) -> None:
        """The care was done: the count begins at zero and the message goes (L13)."""
        assert self._care is not None  # noqa: S101  (only for configured entries)
        self._look(room_id)  # what ran until now belongs to the old count
        state = self._care.states[room_id, entry_id]
        state.since, state.told, state.seconds = self._now(), None, 0.0
        self._save_care()
        self.hass.async_create_task(
            self._care_dismiss(f"{DOMAIN}_{room_id}_care_{entry_id}"), f"{DOMAIN} dismiss"
        )
        self._care_check()
        self._care_changed()

    async def _care_dismiss(self, notification_id: str) -> None:
        # After any message that is still going out.
        async with self._care_phones:
            await self._dismiss(notification_id)

    async def _dismiss(self, notification_id: str) -> None:
        try:
            await self.hass.services.async_call(
                "persistent_notification", "dismiss", {"notification_id": notification_id}
            )
        except Exception as err:  # said in the log only
            _LOGGER.warning("A notification could not be removed (%s)", type(err).__name__)

    @callback
    def _on_action(self, event: Event[Any]) -> None:
        """The button "Done" pressed on the phone; an old message's does nothing (L13)."""
        assert self._care is not None  # noqa: S101
        action = event.data.get("action")
        for (room_id, entry_id), state in self._care.states.items():
            if care.pressed(action, CARE_ACTION, room_id, entry_id, state):
                _LOGGER.info("%s: %s done, by the phone's button", room_id, entry_id)
                self.care_done(room_id, entry_id)
                return

    @callback
    def _on_care_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_care_started))
            return
        self._care_started = True
        self._care_check()

    @callback
    def _care_check(self) -> None:
        """Tell what is due (L11), and wake at 08:00 for what has to wait."""
        if self._care_wake is not None:
            self._care_wake()
            self._care_wake = None
        if self._care is None or not self._care_started or self._stopped:
            return
        local = dt_util.now()
        changed = False
        wake: datetime | None = None
        for key, state in self._care.states.items():
            before = state.told
            count = int(state.seconds // 3600)
            tell, morning = care.check(state, count, self._cares[key].every, local)
            changed = changed or state.told != before
            wake = morning or wake
            if tell:
                self.hass.async_create_task(
                    self._care_tell(key, state.since, count), f"{DOMAIN} care"
                )
        if changed:
            self._save_care()
        if wake is None:
            return

        @callback
        def morning_came(_now: datetime) -> None:
            self._care_wake = None
            self._care_check()

        self._care_wake = async_track_point_in_utc_time(self.hass, morning_came, wake)

    async def _care_tell(self, key: tuple[str, str], since: float, count: int) -> None:
        """Store ``told``, then send the message, unless the count began anew meanwhile."""
        assert self._care is not None  # noqa: S101
        await self._care_store.async_save(self._care.to_dict())
        room_id, entry_id = key
        entry = self._cares[key]
        async with self._care_phones:
            state = self._care.states[key]
            if self._stopped or state.since != since or state.told != count:
                return
            name = self.rooms[room_id].config.name
            action = care.phone_action(CARE_ACTION, room_id, entry_id, since)
            await self._notify(
                room_id,
                Notify(
                    f"care_{entry_id}",
                    say("care", name=name, count=count, task=entry.task),
                    ((action, say("care_done")),),
                    later=True,
                ),
            )

    @callback
    def _save_care(self) -> None:
        assert self._care is not None  # noqa: S101
        self._care_saved = self._now()
        self.hass.async_create_task(
            self._care_store.async_save(self._care.to_dict()), f"{DOMAIN} care store"
        )

    @callback
    def _care_changed(self) -> None:
        for listener in list(self._care_listeners):
            listener()

    # --- the inputs ---------------------------------------------------------------------------

    def _environment(self, room: RoomConfig, now: float) -> Environment:
        states = self.hass.states
        missing: list[str] = []
        occupied_state = states.get(OCCUPIED_ENTITY)
        # C7: someone counts as home while the occupancy sensor is unavailable.
        occupied = occupied_state is None or occupied_state.state != "off"

        def schedule(entity: str | None, missing_means: bool) -> bool:
            if not entity:
                return missing_means
            found = states.get(entity)
            if found is None:
                missing.append(entity)
                return missing_means
            if found.state in _UNAVAILABLE:
                return missing_means
            return found.state == STATE_ON

        # C6: a missing or unavailable cooling schedule counts as on, a quiet one as off.
        cooling_on = schedule(room.schedule, True)
        quiet = schedule(room.quiet_schedule, False)
        silent: bool | None = None
        if room.silent_switch:
            found = states.get(room.silent_switch)
            if found is None:
                missing.append(room.silent_switch)
            elif found.state not in _UNAVAILABLE:
                silent = found.state == STATE_ON
        sensor, problem = self._sensor(room, now)
        return Environment(
            occupied=occupied,
            schedule=cooling_on,
            quiet=quiet,
            sensor=sensor,
            sensor_problem=problem,
            silent_switch=silent,
            missing=tuple(missing),
        )

    def _sensor(self, room: RoomConfig, now: float) -> tuple[float | None, str | None]:
        """The room sensor's reading if it is available and fresh (C3, section 5.4)."""
        entity = room.temperature_sensor
        if not entity:
            return None, None
        state = self.hass.states.get(entity)
        if state is None:
            return None, "missing"
        if state.state in _UNAVAILABLE:
            return None, "unavailable"
        value = _number(state.state)
        if value is None:
            return None, "unavailable"
        last = self._last_report(entity)
        if last is None or now - last >= room.timing.sensor_stale.total_seconds():
            return None, "stale"
        return value, None

    def _device_entities(self, entity_id: str) -> list[str]:
        registry = er.async_get(self.hass)
        entry = registry.async_get(entity_id)
        if entry is None or entry.device_id is None:
            return []
        return [
            item.entity_id
            for item in er.async_entries_for_device(registry, entry.device_id)
            if item.entity_id != entity_id
        ]

    def _last_report(self, sensor: str) -> float | None:
        """When the sensor's device last reported, by the rule of concept section 5.4: its
        Zigbee2MQTT ``last_seen`` sensor where it has one with a value, at most as late as Home
        Assistant received it; otherwise the newest report of any entity of the device. The
        same rule as ``cave_heating``'s, written here so that the heating stays as it is."""
        registry = er.async_get(self.hass)
        siblings = self._device_entities(sensor)
        for entity_id in siblings:
            entry = registry.async_get(entity_id)
            if (
                entry is None
                or entry.platform != "mqtt"
                or entry.domain != "sensor"
                or _LAST_SEEN_PREFIX not in entry.unique_id
            ):
                continue
            state = self.hass.states.get(entity_id)
            if state is None or state.state in _UNAVAILABLE:
                continue
            seen = dt_util.parse_datetime(state.state)
            if seen is not None and seen.tzinfo is not None:
                return min(seen, state.last_reported).timestamp()
        times = []
        for entity_id in (sensor, *siblings):
            state = self.hass.states.get(entity_id)
            if state is not None and state.state not in _UNAVAILABLE:
                times.append(state.last_reported.timestamp())
        return max(times) if times else None

    def _heating(self, room: RoomConfig) -> Heating:
        """What rule C1 reads of the heating (concept section 14.4)."""
        states = self.hass.states
        home = states.get(HOME_MODE_ENTITY)
        home_mode = home.state if home is not None and home.state not in _UNAVAILABLE else None
        reason: str | None = None
        problems: list[str]
        if room.heating_room is not None:
            found = states.get(heating_reason_entity(room.heating_room))
            if found is not None and found.state not in _UNAVAILABLE:
                reason = found.state
            problems = [heating_problem_entity(room.heating_room)]
        else:
            problems = [heating_problem_entity(heating.id) for heating in self.config.heating]
        statuses: dict[str, str] = {}
        for problem in problems:
            found = states.get(problem)
            if found is None or found.state in _UNAVAILABLE:
                continue
            attribute = found.attributes.get("thermostats")
            if isinstance(attribute, dict):
                statuses.update(
                    {str(key): str(value) for key, value in attribute.items() if value is not None}
                )
        thermostats: list[Thermostat] = []
        for entity in self.config.thermostats(room):
            found = states.get(entity)
            modes = found.attributes.get("hvac_modes") if found is not None else None
            thermostats.append(
                Thermostat(
                    entity=entity,
                    status=statuses.get(entity),
                    state=found.state if found is not None else None,
                    target=_number(found.attributes.get("temperature")) if found else None,
                    min_temp=_number(found.attributes.get("min_temp")) if found else None,
                    modes=tuple(str(mode) for mode in modes or ()),
                )
            )
        return Heating(
            named=room.heating_room is not None,
            home_mode=home_mode,
            reason=reason,
            thermostats=tuple(thermostats),
        )

    # --- what is done -------------------------------------------------------------------------

    @callback
    def _evaluate(self, room_id: str) -> None:
        if self._stopped:
            return
        room = next(item for item in self.config.rooms if item.id == room_id)
        logic = self.rooms[room_id]
        now = self._now()
        if room.silent_switch:
            switch = self.hass.states.get(room.silent_switch)
            on = None
            if switch is not None and switch.state not in _UNAVAILABLE:
                on = switch.state == STATE_ON
            logic.switch_report(now, on)
        if (changed := logic.fit_target()) is not None:
            accepted = logic.target_range
            _LOGGER.info(
                "%s: the cooling target was %g °C, which the unit does not accept (%g to %g °C in "
                "%g K steps); it is now %g °C, the nearest it accepts",
                room_id,
                changed[0],
                accepted.minimum,
                accepted.maximum,
                accepted.step,
                changed[1],
            )
        actions = logic.evaluate(now, self._environment(room, now), self._heating(room))
        self._carry_out(room_id, actions)
        self._reschedule(room_id)
        self._store.async_delay_save(self._data, STORAGE_SAVE_DELAY_SECONDS)
        for listener in list(self._listeners):
            listener()

    def _carry_out(self, room_id: str, actions: list[Action]) -> None:
        for action in actions:
            if isinstance(action, Command):
                self.hass.async_create_task(
                    self._send(room_id, action), f"{DOMAIN} {room_id} {action.kind}"
                )
            elif isinstance(action, Notify):
                self.hass.async_create_task(
                    self._notify(room_id, action), f"{DOMAIN} {room_id} notify"
                )
            elif isinstance(action, Dismiss):
                self.hass.async_create_task(
                    self._dismiss(f"{DOMAIN}_{room_id}_{action.key}"),
                    f"{DOMAIN} {room_id} dismiss",
                )

    async def _send(self, room_id: str, command: Command) -> None:
        _LOGGER.info("%s: %s.%s %s", room_id, command.domain, command.service, dict(command.data))
        error: str | None = None
        try:
            await self.hass.services.async_call(
                command.domain, command.service, dict(command.data), blocking=True
            )
        except Exception as err:  # refused by Home Assistant: not repeated (C10)
            error = str(err) or type(err).__name__
            _LOGGER.warning("%s: Home Assistant refused %s: %s", room_id, command.kind, error)
        if self._stopped:
            return
        self.rooms[room_id].command_result(self._now(), command, error)
        if error is not None:
            self._evaluate(room_id)

    async def _notify(self, room_id: str, notify: Notify) -> None:
        notification_id = f"{DOMAIN}_{room_id}_{notify.key}"
        language = current(self.hass)
        data = {
            "title": written(NOTIFICATION_TITLE, language),
            "message": written(notify.message, language),
            "notification_id": notification_id,
        }
        script_data: dict[str, Any] = dict(data)
        if notify.buttons:
            script_data["actions"] = [
                {"action": action, "title": written(title, language)}
                for action, title in notify.buttons
            ]
        if notify.later:
            script_data["later"] = True
        try:
            if self.hass.services.has_service("script", NOTIFY_SCRIPT):
                await self.hass.services.async_call(
                    "script",
                    NOTIFY_SCRIPT,
                    script_data,
                    blocking=True,
                )
                return
        except Exception as err:  # a notification never stops what follows it
            _LOGGER.warning("script.%s failed (%s); notifying in the UI only", NOTIFY_SCRIPT, err)
        try:
            await self.hass.services.async_call("persistent_notification", "create", dict(data))
        except Exception as err:  # said in the log only
            _LOGGER.error("The message could not be shown (%s)", type(err).__name__)

    def _data(self) -> dict[str, Any]:
        return {
            "rooms": {room_id: logic.stored().to_dict() for room_id, logic in self.rooms.items()}
        }

    @callback
    def _reschedule(self, room_id: str) -> None:
        if (unsub := self._timers.pop(room_id, None)) is not None:
            unsub()
        if self._stopped:
            return
        now = self._now()
        times = [t for t in (self.rooms[room_id].next_wakeup(now),) if t is not None]
        room = next(item for item in self.config.rooms if item.id == room_id)
        if room.temperature_sensor and (last := self._last_report(room.temperature_sensor)):
            stale_at = last + room.timing.sensor_stale.total_seconds()
            if stale_at > now:
                times.append(stale_at)
        if not times:
            return

        @callback
        def wake(_now: datetime) -> None:
            self._timers.pop(room_id, None)
            self._evaluate(room_id)

        self._timers[room_id] = async_track_point_in_utc_time(
            self.hass, wake, datetime.fromtimestamp(min(times), tz=UTC)
        )


def _restored_room(room: RoomConfig, data: Any, now: float) -> RoomLogic:
    """A room's rules from its part of the state file (C11), or from its first-start values."""
    restored = Stored.from_dict(data) if data is not None else None
    if restored is not None:
        restored = restored_moments(restored, now, room.timing, room.id)
    target = data.get("target") if isinstance(data, dict) else None
    if restored is not None and target is not None and restored.target is None:
        _LOGGER.warning(
            "The state file holds %r for room %s: the cooling target, which is not a "
            "temperature from %g to %g °C; the default is used",
            target,
            room.id,
            PLAUSIBLE_MINIMUM,
            PLAUSIBLE_MAXIMUM,
        )
    return RoomLogic(room, restored, day_key=_local_day, format_time=_local_time)


async def async_load_care(hass: HomeAssistant) -> object:
    """What was stored of the care's counts (L14). A file that cannot be read starts every
    count anew, reported (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, CARE_VERSION, CARE_KEY)
    return await async_load(hass, DOMAIN, store)


async def async_load_stored(hass: HomeAssistant) -> dict[str, Any] | None:
    """What was stored for the rooms (C11). A file that cannot be read starts every room from
    its first-start values, reported (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    stored: dict[str, Any] | None = await async_load(hass, DOMAIN, store)
    return stored
