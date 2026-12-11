"""Watches the rooms' thermostats for link losses (work package 49, concept section 5.2).

What a loss is and how it is counted is ``links.py``'s; this is what Home Assistant adds:

- the thermostats are those the rooms of the applied file name under ``trvs``, taken from the
  controller after each of its evaluations (so after a reload too), and only while a valid file
  is loaded, so that a file that cannot be read forgets nothing;
- a thermostat's group is its config entry in the entity registry (one FRITZ!Box), or, for one
  set up without a config entry, its integration; one the registry does not know has none;
- a change to ``unavailable`` is a loss only when the state before was available (neither
  ``unavailable`` nor ``unknown``, and not the first state after a start), Home Assistant is
  running (not starting or stopping), and the thermostat's config entry is loaded (not being set
  up, reloaded or unloaded); any other ``unavailable`` is not, nor is a restart;
- the losses are kept in ``.storage/cave_heating.link_losses``, written a few seconds after a
  change and when the integration stops.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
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
            elif state is not None and state.state == STATE_UNAVAILABLE:
                self.log.unavailable(entity_id, now)
        self._changed(now, save=changed)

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

    def _counting(self, entity_id: str) -> bool:
        """Home Assistant runs and the thermostat's integration is loaded."""
        if self.hass.state is not CoreState.running:
            return False
        entry = er.async_get(self.hass).async_get(entity_id)
        if entry is None or entry.config_entry_id is None:
            return True
        config_entry = self.hass.config_entries.async_get_entry(entry.config_entry_id)
        return config_entry is not None and config_entry.state is ConfigEntryState.LOADED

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
        elif new is not None and new.state == STATE_UNAVAILABLE:
            if _available(old) and self._counting(entity_id):
                changed = self.log.went_down(entity_id, now)
            else:
                self.log.unavailable(entity_id, now)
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
