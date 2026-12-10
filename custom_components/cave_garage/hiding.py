"""Hide the device entities a cave integration stands in for (work package 46).

A cave integration puts an entity of its own in place of a device's entity: a room's thermostat
in place of its radiator thermostats, a cooled room in place of the unit, the garage door in
place of the relay that moves it. Home Assistant's own dashboards, the Climate page and the area
views among them, would then show both, the device's one under "Other devices" with a state of
its own. Touching the device's entity there is also wrong: the integration reads it as a change
by hand, or, for the door's relay, it bypasses the door's rules. So the integration hides the
device's entity in Home Assistant's entity registry, with ``hidden_by`` "integration", as Home
Assistant's own helpers do for what they wrap (``switch_as_x``, ``group``). A hidden entity keeps
working: services reach it, and a card that names it shows it. It only leaves the dashboards
that Home Assistant generates.

The rules:

* Only an entity that is not hidden is hidden. One hidden by the user, or by its own
  integration, is left as it is.
* What was decided is kept per registry entry, by its ID, which survives a renamed entity ID,
  in ``.storage/<domain>.hidden``: whether this integration hid it. An entity once decided is
  never hidden again while it stays wanted, so one the user un-hid stays visible, and one the
  user hid stays the user's.
* An entity that stops being wanted (the configuration no longer names it, or its entity ID now
  belongs to another registry entry) is un-hidden if this integration hid it and it is still
  hidden by an integration; then it is forgotten, so that naming it again counts as new.
* Removing the integration's config entry un-hides the same way and removes the file.
* An entity the registry does not know (one without a unique ID, or one not added yet) is left
  alone, with a line in the debug log. One added later, while it is wanted, is hidden then.

The same file is in ``cave_heating``, ``cave_cooling`` and ``cave_garage``; a test holds the
copies identical. Each copy keeps its own records, under its own domain.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any, Final

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION: Final = 1
# The registry writes its own changes a few seconds later as well; Home Assistant writes both
# when it stops.
SAVE_DELAY_SECONDS: Final = 5
_BY_INTEGRATION: Final = er.RegistryEntryHider.INTEGRATION


def _hider_key(domain: str) -> HassKey[Hider]:
    return HassKey(f"{domain}_hiding")


async def async_get_hider(hass: HomeAssistant, domain: str) -> Hider:
    """The one ``Hider`` of ``domain``, with its records loaded."""
    key = _hider_key(domain)
    hider = hass.data.get(key)
    if hider is None:
        store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{domain}.hidden")
        stored = await store.async_load()
        # Another caller may have loaded it while this one waited.
        hider = hass.data.setdefault(key, Hider(hass, domain, store, stored))
    return hider


async def async_unhide_all(hass: HomeAssistant, domain: str) -> None:
    """The config entry is removed: un-hide what ``domain`` hid, and forget it."""
    hider = await async_get_hider(hass, domain)
    hider.stop()
    hider.sync(())
    await hider.async_remove_records()


class Hider:
    """Hides the entities an integration stands in for; see the module's description."""

    def __init__(
        self,
        hass: HomeAssistant,
        domain: str,
        store: Store[dict[str, Any]],
        stored: Mapping[str, Any] | None,
    ) -> None:
        """Start from the stored records: registry entry ID to whether this integration hid it."""
        self.hass = hass
        self.domain = domain
        self._store = store
        raw = stored.get("entities") if isinstance(stored, Mapping) else None
        self.decided: dict[str, bool] = (
            {str(key): value for key, value in raw.items() if isinstance(value, bool)}
            if isinstance(raw, Mapping)
            else {}
        )
        self.wanted: frozenset[str] = frozenset()
        self._unsub: CALLBACK_TYPE | None = None

    @callback
    def sync(self, wanted: Iterable[str]) -> None:
        """Make ``wanted`` (entity IDs) the entities to hide, and bring the registry in line."""
        self.wanted = frozenset(wanted)
        registry = er.async_get(self.hass)
        decided: dict[str, bool] = {}
        for entity_id in sorted(self.wanted):
            entry = registry.async_get(entity_id)
            if entry is None:
                _LOGGER.debug(
                    "%s does not hide %s: the entity registry does not know it (it has no "
                    "unique ID, or its integration has not added it yet)",
                    self.domain,
                    entity_id,
                )
                continue
            decided[entry.id] = self._decide(registry, entry)
        for registry_id, hid in self.decided.items():
            if hid and registry_id not in decided:
                self._unhide(registry, registry_id)
        if decided != self.decided:
            self.decided = decided
            self._store.async_delay_save(self._data, SAVE_DELAY_SECONDS)

    def _decide(self, registry: er.EntityRegistry, entry: er.RegistryEntry) -> bool:
        """Whether this integration has ``entry`` hidden, hiding it if it is new and visible."""
        known = self.decided.get(entry.id)
        if known is not None:
            # Decided before: hidden by this integration only while nobody has changed that.
            return known and entry.hidden_by is _BY_INTEGRATION
        if entry.hidden_by is not None:
            return False  # The user's, or its own integration's: left as it is.
        _LOGGER.info(
            "%s hides %s in Home Assistant's own dashboards: it stands in for it",
            self.domain,
            entry.entity_id,
        )
        registry.async_update_entity(entry.entity_id, hidden_by=_BY_INTEGRATION)
        return True

    def _unhide(self, registry: er.EntityRegistry, registry_id: str) -> None:
        entry = registry.async_get(registry_id)
        if entry is None or entry.hidden_by is not _BY_INTEGRATION:
            return
        _LOGGER.info(
            "%s shows %s again: it no longer stands in for it", self.domain, entry.entity_id
        )
        registry.async_update_entity(entry.entity_id, hidden_by=None)

    def _data(self) -> dict[str, Any]:
        return {"entities": dict(self.decided)}

    @callback
    def listen(self) -> CALLBACK_TYPE:
        """Hide a wanted entity that its integration adds to the registry later."""
        self.stop()

        @callback
        def created(data: er.EventEntityRegistryUpdatedData) -> bool:
            return data["action"] == "create" and data["entity_id"] in self.wanted

        @callback
        def on_created(_event: Event[er.EventEntityRegistryUpdatedData]) -> None:
            self.sync(self.wanted)

        self._unsub = self.hass.bus.async_listen(
            er.EVENT_ENTITY_REGISTRY_UPDATED, on_created, event_filter=created
        )
        return self.stop

    @callback
    def stop(self) -> None:
        """Stop listening for added entities."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    async def async_remove_records(self) -> None:
        """Remove the file of records (after ``sync(())``, which leaves none)."""
        await self._store.async_remove()
