"""The batteries in Home Assistant: what is read, kept, shown and said (concept section 6).

The rules are in ``forecast.py``. A reading is taken whenever a battery sensor changes and once an
hour. Nothing is sent but at the time of the file, once a day; a start sends nothing by itself.
A reading that is missing or unavailable is no reading, never 0 %.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT, EVENT_STATE_CHANGED
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, State, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    APPLIED_FILE_PARTS,
    DOMAIN,
    IGNORE_LABEL,
    LOW_DEFAULT,
    LOW_HELPER,
    NOTIFY_SCRIPT,
    STORAGE_KEY,
    STORAGE_VERSION,
    WATCH_LABEL,
)
from .forecast import (
    KEEP_DAYS,
    LOW,
    UNKNOWN,
    WEEKS,
    Outlook,
    Track,
    advise,
    from_data,
    observe,
    outlook,
    pending,
    to_data,
)
from .language import Joined, Said, current, written
from .schema import BatteriesConfig, BatteryType, ConfigError, load_file
from .stored import async_load, read_part
from .texts import say

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
BATTERY_CLASS: Final = "battery"
# A battery that only says low or ok.
FLAG: Final = "flag"
SAVE_DELAY: Final = 60
DAY_FROM: Final = time(8, 0)
DAY_UNTIL: Final = time(20, 59, 59)

type CaveBatteriesConfigEntry = ConfigEntry[BatteriesRuntime | None]


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of batteries.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class Applied:
    """The outcome of reading the applied file."""

    config: BatteriesConfig | None
    errors: tuple[str, ...] = ()


def read_applied(hass: HomeAssistant) -> Applied:
    """Read the applied copy. Blocking: run it in the executor. Never raises."""
    path = applied_file_path(hass)
    try:
        if not path.is_file():
            return Applied(None)
        return Applied(load_file(path))
    except ConfigError as err:
        return Applied(None, tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.error("Reading %s failed (%s)", path, type(err).__name__)
        return Applied(None, (f"The file {path} cannot be read.",))


async def async_load_stored(hass: HomeAssistant) -> dict[str, Any] | None:
    """What was stored. A file that cannot be read starts empty, reported (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    stored: dict[str, Any] | None = await async_load(hass, DOMAIN, store)
    return stored


def level_of(state: State) -> float | None:
    """The percentage a battery sensor shows, or ``None``: unavailable, unknown, out of range or
    another unit is no reading."""
    if state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) not in (None, "%"):
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    return value if math.isfinite(value) and 0 <= value <= 100 else None


def _is_battery(state: State) -> bool:
    return (
        state.domain in ("sensor", "binary_sensor")
        and state.attributes.get(ATTR_DEVICE_CLASS) == BATTERY_CLASS
    )


@dataclass(frozen=True, slots=True)
class Battery:
    """One battery as it is shown: ``kind`` is a word of ``forecast`` or ``FLAG``."""

    entity_id: str
    name: str
    kind: str
    level: float | None = None
    weeks: int | None = None
    of: BatteryType | None = None
    due: bool = False
    device: str | None = None


class BatteriesRuntime:
    """The batteries' controller for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: BatteriesConfig,
        stored: dict[str, Any] | None,
    ) -> None:
        """Take what was stored; a track that cannot be read starts empty, reported."""
        self.hass = hass
        self.config = config
        self.types = dict(config.types)
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        kept: dict[str, Any] = read_part(
            hass,
            DOMAIN,
            STORAGE_KEY,
            "batteries",
            partial(_tracks_of, stored),
            dict,
        )
        self.tracks: dict[str, Track] = {}
        for entity_id, data in kept.items():
            track = read_part(hass, DOMAIN, STORAGE_KEY, entity_id, partial(from_data, data), Track)
            if track != Track():
                self.tracks[entity_id] = track
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._started = False

    # --- which batteries ----------------------------------------------------------------------

    def _labelled(self, label_id: str) -> set[str]:
        """The devices with the label of this ID or name, as the notification package's."""
        name = label_id.replace("_", "")
        ids = {
            label.label_id
            for label in lr.async_get(self.hass).async_list_labels()
            if label.label_id == label_id or label.normalized_name == name
        }
        devices = dr.async_get(self.hass)
        return {
            device.id
            for label_id in ids
            for device in dr.async_entries_for_label(devices, label_id)
        }

    def states(self) -> list[tuple[State, str | None]]:
        """Every battery sensor that counts, with its device: not a phone's or tablet's, and not
        of a device labelled "Cave ignore" without "Cave watch" (as "Low battery")."""
        entities = er.async_get(self.hass)
        ignored = self._labelled(IGNORE_LABEL)
        watched = self._labelled(WATCH_LABEL)
        found = []
        for state in self.hass.states.async_all(("sensor", "binary_sensor")):
            if not _is_battery(state):
                continue
            entry = entities.async_get(state.entity_id)
            device = None if entry is None else entry.device_id
            phone = entry is not None and entry.platform == "mobile_app"
            if device not in watched and (phone or device in ignored):
                continue
            found.append((state, device))
        return found

    def low(self) -> float:
        """The level of "Low battery", from the notification package's helper."""
        state = self.hass.states.get(LOW_HELPER)
        if state is None:
            return LOW_DEFAULT
        try:
            value = float(state.state)
        except ValueError:
            return LOW_DEFAULT
        return value if math.isfinite(value) else LOW_DEFAULT

    def _type_of(self, entity_id: str, device: str | None) -> BatteryType | None:
        """The type written for this sensor, else for another sensor of its device."""
        if entity_id in self.types:
            return self.types[entity_id]
        if device is None:
            return None
        entities = er.async_get(self.hass)
        for other, kind in self.types.items():
            entry = entities.async_get(other)
            if entry is not None and entry.device_id == device:
                return kind
        return None

    def batteries(self) -> list[Battery]:
        """Every battery, the urgent ones first. A device with a percentage is shown by it; its
        low flag only adds that it is low. A device with only a flag gets no forecast."""
        today = dt_util.now().date()
        low = self.low()
        found = self.states()
        percent = [(state, device) for state, device in found if state.domain == "sensor"]
        flags = [(state, device) for state, device in found if state.domain == "binary_sensor"]
        flagged = {device for state, device in flags if state.state == "on" and device}
        measured = {device for _, device in percent if device}
        result = []
        for state, device in percent:
            level = level_of(state)
            seen = Outlook(UNKNOWN)
            if level is not None:
                seen = outlook(self.tracks.get(state.entity_id, Track()), today, low)
                if level <= low:
                    seen = Outlook(LOW)
            if device in flagged:
                seen = Outlook(LOW)
            result.append(
                Battery(
                    state.entity_id,
                    state.name,
                    seen.kind,
                    level,
                    seen.weeks,
                    self._type_of(state.entity_id, device),
                    seen.kind == LOW
                    or (seen.weeks is not None and seen.weeks <= self.config.ahead_weeks),
                    device,
                )
            )
        for state, device in flags:
            if device in measured:
                continue
            kind = LOW if state.state == "on" else FLAG if state.state == "off" else UNKNOWN
            result.append(
                Battery(
                    state.entity_id,
                    state.name,
                    kind,
                    of=self._type_of(state.entity_id, device),
                    due=kind == LOW,
                    device=device,
                )
            )
        order = {LOW: 0, WEEKS: 1}
        return sorted(
            result,
            key=lambda item: (
                not item.due,
                order.get(item.kind, 2),
                item.weeks or 0,
                item.name.casefold(),
            ),
        )

    # --- readings -----------------------------------------------------------------------------

    @callback
    def _take(self, state: State) -> None:
        """Keep a percentage sensor's reading."""
        if state.domain != "sensor" or (value := level_of(state)) is None:
            return
        before = self.tracks.get(state.entity_id, Track())
        after = observe(before, dt_util.now().date(), value)
        if after != before:
            self.tracks[state.entity_id] = after
            self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def _sample(self) -> None:
        """Take every reading, and forget batteries that gave none for a long time."""
        for state, _ in self.states():
            self._take(state)
        # "Long ago" is measured from the newest day that two readings' days have reached, so
        # that a clock far ahead forgets nothing on its first day.
        confirmed = [track.days[-2][0] for track in self.tracks.values() if len(track.days) > 1]
        if not confirmed:
            return
        newest = max(confirmed)
        for entity_id, track in list(self.tracks.items()):
            if not track.days or (newest - track.days[-1][0]).days >= KEEP_DAYS:
                del self.tracks[entity_id]
                self._store.async_delay_save(self._data, SAVE_DELAY)

    def _data(self) -> dict[str, Any]:
        return {"batteries": {key: to_data(track) for key, track in self.tracks.items()}}

    # --- life cycle ---------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Follow the sensors and the clock."""

        @callback
        def battery_changed(data: Mapping[str, Any]) -> bool:
            state = data["new_state"]
            return state is not None and _is_battery(state)

        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._on_state, event_filter=battery_changed
            )
        )
        self._unsubs.append(
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._on_registry)
        )
        self._unsubs.append(async_track_time_interval(self.hass, self._on_hour, timedelta(hours=1)))
        self._unsubs.append(
            async_track_time_change(
                self.hass,
                self._on_message_time,
                hour=self.config.time.hour,
                minute=self.config.time.minute,
                second=0,
            )
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        """Stop following and write what was read."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._started = False
        await self._store.async_save(self._data())

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something the entity shows may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        self._started = True
        self._warn_unknown()
        self._sample()
        self._changed()

    @callback
    def _on_state(self, event: Event[Any]) -> None:
        # ``states`` decides whether it counts.
        entity_id = event.data["new_state"].entity_id
        for state, _ in self.states():
            if state.entity_id == entity_id:
                self._take(state)
        self._changed()

    @callback
    def _on_registry(self, event: Event[Any]) -> None:
        """A renamed sensor keeps its history; its type in the file names the old ID."""
        old = event.data.get("old_entity_id")
        if event.data.get("action") != "update" or old is None:
            return
        new = event.data["entity_id"]
        if old in self.tracks:
            self.tracks[new] = self.tracks.pop(old)
            self._store.async_delay_save(self._data, SAVE_DELAY)
        if old in self.types:
            self.types[new] = self.types.pop(old)
            _LOGGER.warning(
                "batteries.yaml names %s, which is now %s: change it there, or the type is "
                "lost at the next start",
                old,
                new,
            )
        self._changed()

    def _warn_unknown(self) -> None:
        """Say in the log which sensors of the file Home Assistant does not know."""
        entities = er.async_get(self.hass)
        for entity_id in self.types:
            if self.hass.states.get(entity_id) is None and entities.async_get(entity_id) is None:
                _LOGGER.warning("batteries.yaml names %s, which is unknown", entity_id)

    @callback
    def _on_hour(self, _now: datetime) -> None:
        self._sample()
        self._changed()

    @callback
    def _on_message_time(self, _now: datetime) -> None:
        # A timer that fires late (a server that slept) must not send at night.
        if self._started and DAY_FROM <= dt_util.now().time() <= DAY_UNTIL:
            self.hass.async_create_task(self._advise(), f"{DOMAIN} message")

    # --- the message --------------------------------------------------------------------------

    async def _advise(self) -> None:
        self._sample()
        today: date = dt_util.now().date()
        low = self.low()
        batteries = self.batteries()
        told: set[str] = set()
        changed = False
        for battery in batteries:
            track = self.tracks.get(battery.entity_id)
            if track is None:
                continue
            if battery.level is None:
                # Without a reading now there is nothing to judge, and "soon" starts over.
                after, send = replace(track, soon=None), False
            else:
                seen = Outlook(LOW) if battery.kind == LOW else outlook(track, today, low)
                after, send = advise(track, seen, today, self.config.ahead_weeks)
            if after != track:
                self.tracks[battery.entity_id] = after
                changed = True
            if send:
                told.add(battery.entity_id)
        if changed:
            # Stored before it is sent: a stop between the two loses the message and never
            # repeats it.
            await self._store.async_save(self._data())
        self._changed()
        if told:
            # The message replaces the one before, so it holds what that one said and is still
            # to be done: every battery that is due, and every named one not seen changed, while
            # it has no reading or still has weeks left (a change need not show as a jump).
            await self._notify(
                [
                    battery
                    for battery in batteries
                    if battery.due
                    or (
                        (battery.level is None or battery.kind == WEEKS)
                        and self._still_named(battery.entity_id)
                    )
                ]
            )

    def _still_named(self, entity_id: str) -> bool:
        """Announced before, and not seen changed: a new battery's first day counts as changed."""
        track = self.tracks.get(entity_id, Track())
        return track.named and not pending(track)

    def _item(self, battery: Battery) -> Said:
        if battery.kind == LOW:
            return say("item_low", name=battery.name)
        if battery.weeks is None or battery.weeks > self.config.ahead_weeks:
            return say("item_soon", name=battery.name)
        if battery.weeks == 1:
            return say("item_week", name=battery.name)
        return say("item_weeks", name=battery.name, weeks=battery.weeks)

    async def _notify(self, batteries: list[Battery]) -> None:
        """One message for all that are due, in the setting's language."""
        items: list[object] = []
        for battery in batteries:
            item = self._item(battery)
            if battery.of is not None:
                item = say("item_typed", item=item, count=battery.of.count, type=battery.of.type)
            items.append(item)
        pieces = [say("piece", count=count, type=kind) for kind, count in to_buy(batteries)]
        said = say(
            "message",
            soon=say("soon", items=Joined(items, between="; ")),
            buy=say("buy", list=Joined(pieces)) if pieces else "",
        )
        language = current(self.hass)
        tag = f"{DOMAIN}_soon"
        data = {
            "title": written(say("title"), language),
            "message": written(said, language),
            "notification_id": tag,
        }
        try:
            if self.hass.services.has_service("script", NOTIFY_SCRIPT):
                await self.hass.services.async_call(
                    "script", NOTIFY_SCRIPT, {**data, "tag": tag, "later": True}, blocking=True
                )
                return
        except Exception as err:  # a notification never stops the rules
            _LOGGER.warning("script.%s failed (%s)", NOTIFY_SCRIPT, type(err).__name__)
        try:
            await self.hass.services.async_call("persistent_notification", "create", data)
        except Exception as err:  # said in the log only
            _LOGGER.error(
                "The message about the batteries could not be shown (%s)", type(err).__name__
            )


def to_buy(batteries: list[Battery]) -> list[tuple[str, int]]:
    """The cells to buy for ``batteries``, by type; a type counts once per device."""
    cells: dict[tuple[str, str], int] = {}
    for battery in batteries:
        if battery.of is not None:
            key = (battery.device or battery.entity_id, battery.of.type)
            cells[key] = max(cells.get(key, 0), battery.of.count)
    found: dict[str, int] = {}
    for (_, kind), count in cells.items():
        found[kind] = found.get(kind, 0) + count
    return sorted(found.items())


def _tracks_of(stored: dict[str, Any] | None) -> dict[str, Any]:
    """The stored tracks by entity ID, each still as data. Raises on anything else."""
    if stored is None:
        return {}
    tracks = stored["batteries"]
    if not isinstance(tracks, dict):
        raise TypeError("the batteries are a mapping")
    return tracks
