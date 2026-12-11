"""Watches the rooms' thermostats for link losses (work package 49, concept section 5.2).

What a loss is and how it is counted is ``links.py``'s; this is what Home Assistant adds:

- the thermostats are those the rooms of the applied file name under ``trvs``, taken from the
  controller after each of its evaluations (so after a reload too), and only while a valid file
  is loaded, so that a file that cannot be read forgets nothing;
- a thermostat's group is its config entry in the entity registry (one FRITZ!Box), or, for one
  set up without a config entry, its integration; one the registry does not know has none. The
  groups are taken again whenever the registry changes a watched thermostat, so that one that
  joins the registry after the start gets its group at once;
- a thermostat without a state (disabled, or not there) is noted as unavailable, so that it is
  left out of the hub's comparison as one with an empty battery is;
- a change to ``unavailable`` is a loss only when the state before was available (neither
  ``unavailable`` nor ``unknown``, and not the first state after a start), Home Assistant is
  running (not starting or stopping), and the thermostat's config entry is loaded; any other
  ``unavailable`` is not, nor is a restart;
- except one: a change to ``unavailable`` while the config entry is being unloaded is the hub's
  loss. FRITZ!SmartHome reloads its entry as soon as the box does not answer (its coordinator
  calls ``async_schedule_reload``, read in Home Assistant 2026.11), so a box that restarts takes
  every thermostat down that way, and they stay so until the box is back. A reload by hand is
  over within seconds, shorter than a loss, and changes nothing that is shown;
- the losses are kept in ``.storage/cave_heating.link_losses``, written a few seconds after a
  change and when the integration stops.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Final

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STORAGE_SAVE_DELAY_SECONDS
from .links import Figures, LinkLog, combined

if TYPE_CHECKING:
    from .runtime import HeatingRuntime, RoomRuntime

_LOGGER = logging.getLogger(__name__)

LINKS_STORAGE_KEY: Final = f"{DOMAIN}.link_losses"
LINKS_STORAGE_VERSION: Final = 1


class Cause(Enum):
    """Whose loss a change to ``unavailable`` is."""

    NONE = "none"  # no loss
    LINK = "link"  # the thermostat's, unless the hub's rule of ``links.py`` finds otherwise
    HUB = "hub"  # the hub's: the thermostat's integration stops


def _available(state: State | None) -> bool:
    return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


async def async_get_link_watch(hass: HomeAssistant) -> LinkWatch:
    """A watch with the losses kept from before; a file it cannot read is taken as none."""
    store: Store[dict[str, Any]] = Store(hass, LINKS_STORAGE_VERSION, LINKS_STORAGE_KEY)
    try:
        stored = await store.async_load()
    except Exception:  # Whatever the file holds, the integration must start.
        _LOGGER.warning(
            "%s cannot read %s and starts counting link losses anew",
            DOMAIN,
            store.path,
            exc_info=True,
        )
        stored = None
    return LinkWatch(hass, store, stored)


class LinkWatch:
    """Follows the rooms' thermostats and keeps their losses; see the module's description."""

    def __init__(
        self, hass: HomeAssistant, store: Store[dict[str, Any]], stored: Mapping[str, Any] | None
    ) -> None:
        """Start from the stored losses."""
        self.hass = hass
        self._store = store
        self.log = LinkLog.from_dict(stored)
        self._runtime: HeatingRuntime | None = None
        self._watched: frozenset[str] | None = None
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsub: list[CALLBACK_TYPE] = []
        self._unsub_states: CALLBACK_TYPE | None = None
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._timer_at: datetime | None = None

    # --- Start and stop ---------------------------------------------------------------------

    @callback
    def start(self, runtime: HeatingRuntime) -> None:
        """Follow the controller's rooms from now on."""
        self._runtime = runtime
        self._unsub.append(runtime.async_add_listener(self._sync))
        self._unsub.append(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._on_registry, event_filter=self._watches
            )
        )
        self._sync()

    async def async_stop(self) -> None:
        """Stop following and write the losses."""
        for unsub in self._unsub:
            unsub()
        self._unsub = []
        if self._unsub_states is not None:
            self._unsub_states()
            self._unsub_states = None
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        self._runtime = None
        await self._store.async_save(self.log.to_dict())

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call ``listener`` whenever what is shown may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    # --- What is watched --------------------------------------------------------------------

    @callback
    def _sync(self) -> None:
        """Watch the thermostats the loaded file names, once they changed."""
        runtime = self._runtime
        if runtime is None or not runtime.loaded:
            return
        wanted = frozenset(runtime.drivers)
        if wanted == self._watched:
            return
        self._watched = wanted
        now = dt_util.utcnow()
        changed = self.log.configure(self._groups(wanted))
        if self._unsub_states is not None:
            self._unsub_states()
            self._unsub_states = None
        if wanted:
            self._unsub_states = async_track_state_change_event(
                self.hass, sorted(wanted), self._on_state
            )
        for entity_id in sorted(wanted):
            state = self.hass.states.get(entity_id)
            if _available(state):
                changed = self.log.available(entity_id, now) or changed
            elif state is None or state.state == STATE_UNAVAILABLE:
                self.log.unavailable(entity_id, now)
        self._changed(now, save=changed)

    @callback
    def _watches(self, data: er.EventEntityRegistryUpdatedData) -> bool:
        watched = self._watched or frozenset()
        return data["entity_id"] in watched or data.get("old_entity_id") in watched

    @callback
    def _on_registry(self, _event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        """A watched thermostat joined, left or changed in the registry: take its group again."""
        if self._runtime is None or self._watched is None:
            return
        groups = self._groups(self._watched)
        if groups != self.log.groups:
            now = dt_util.utcnow()
            self._changed(now, save=self.log.configure(groups))

    def _groups(self, entity_ids: frozenset[str]) -> dict[str, str | None]:
        registry = er.async_get(self.hass)
        groups: dict[str, str | None] = {}
        for entity_id in entity_ids:
            entry = registry.async_get(entity_id)
            if entry is None:
                groups[entity_id] = None
            elif entry.config_entry_id is not None:
                groups[entity_id] = f"entry:{entry.config_entry_id}"
            else:
                groups[entity_id] = f"platform:{entry.platform}"
        return groups

    def _cause(self, entity_id: str) -> Cause:
        """Whose loss a thermostat's going unavailable now is, if it is one."""
        if self.hass.state is not CoreState.running:
            return Cause.NONE
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.config_entry_id is None:
            return Cause.LINK
        config_entry = self.hass.config_entries.async_get_entry(entry.config_entry_id)
        state = config_entry.state if config_entry is not None else None
        if state is ConfigEntryState.LOADED:
            return Cause.LINK
        if state is ConfigEntryState.UNLOAD_IN_PROGRESS:
            return Cause.HUB
        return Cause.NONE

    # --- What the thermostats do ------------------------------------------------------------

    @callback
    def _on_state(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        old = event.data["old_state"]
        new = event.data["new_state"]
        now = dt_util.utcnow()
        changed = False
        if _available(new):
            changed = self.log.available(entity_id, now)
        elif new is None:  # removed, or disabled
            self.log.unavailable(entity_id, now)
        elif new.state == STATE_UNAVAILABLE:
            cause = self._cause(entity_id) if _available(old) else Cause.NONE
            if cause is Cause.NONE:
                self.log.unavailable(entity_id, now)
            else:
                hub = True if cause is Cause.HUB else None
                changed = self.log.went_down(entity_id, now, hub=hub)
        if changed:
            self._changed(now, save=True)

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        self._timer_at = None
        self._changed(dt_util.utcnow(), save=False)

    @callback
    def _changed(self, now: datetime, *, save: bool) -> None:
        """Decide what is due, write the losses if they changed, tell the sensors, and wait
        for the next moment that changes anything."""
        if self.log.step(now) or save:
            data = self.log.to_dict()
            self._store.async_delay_save(lambda: data, STORAGE_SAVE_DELAY_SECONDS)
        for listener in list(self._listeners):
            listener()
        next_at = self.log.next_moment(now)
        if next_at == self._timer_at and self._unsub_timer is not None:
            return
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        self._timer_at = next_at
        if next_at is not None and self._runtime is not None:
            self._unsub_timer = async_track_point_in_utc_time(self.hass, self._on_timer, next_at)

    # --- What is shown ----------------------------------------------------------------------

    def room_figures(self, room: RoomRuntime) -> tuple[Figures, dict[str, Figures]]:
        """The room's figures, and each of its thermostats'."""
        now = dt_util.utcnow()
        each = {trv.entity: self.log.figures(trv.entity, now) for trv in room.config.trvs}
        return combined(each.values()), each
