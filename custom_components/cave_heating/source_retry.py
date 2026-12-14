"""Asks the outdoor temperature's source to update while it has no temperature (concept 5.7).

Home Assistant's Met.no integration refreshes every 55 to 65 minutes. A refresh that fails makes
its weather entity unavailable until the next one succeeds, so a connection error of a minute
cost the outdoor temperature about an hour. While the source has no temperature, this asks Home
Assistant to update it every ``INTERVAL`` through the action ``homeassistant.update_entity``,
which for an entity of a data update coordinator, as Met.no's is, refreshes the coordinator
(``CoordinatorEntity.async_update``, read in Home Assistant 2026.12.2). What reaches Met.no is
still limited by ``PyMetno`` 0.14, which after a failure asks again no earlier than a delay that
starts at a minute and doubles with every failure up to about an hour; a request before then
fails at once without asking anything.

- A request is made ``INTERVAL`` after the source was first seen without a temperature, and then
  every ``INTERVAL`` while it still has none; none while the source has one, so at most one per
  ``INTERVAL``. Which source, and whether it has a temperature, is the controller's to say
  (``wanted``), read anew each time.
- Only an entity that exists as an entity of Home Assistant is asked: a state written by hand,
  a restored one whose integration is not loaded, or no state at all, is not. Home Assistant
  would only log a warning for each of those.
- A request runs in the background, so that nothing waits for it, and gives up after
  ``TIMEOUT``, well within ``INTERVAL``, so two never overlap; Home Assistant would not run a
  second update of an entity beside one under way either (``Entity.async_device_update``).
  Stopping cancels a request under way.
- A request that fails is logged once per outage, as a warning; it never raises.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.entity import entity_sources
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# How often a source without a temperature is asked to update.
INTERVAL: Final = timedelta(minutes=5)
# How long one request may take; PyMetno itself gives up on Met.no after 30 seconds.
TIMEOUT: Final = 60.0


def entity_exists(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether Home Assistant has an entity object for ``entity_id``, as
    ``homeassistant.update_entity`` needs one: entities enter ``entity_sources`` when they are
    added to Home Assistant and leave it when they are removed."""
    return entity_id in entity_sources(hass)


class SourceRetry:
    """While ``wanted`` names an entity, ask Home Assistant to update it every ``INTERVAL``."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, wanted: Callable[[], str | None]
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._wanted = wanted
        self._unsub: CALLBACK_TYPE | None = None
        self._task: asyncio.Task[None] | None = None
        self._told = False

    @callback
    def follow(self) -> None:
        """After each reading of the source: arm the request when it has no temperature and none
        is due yet; forget it when the source has one again."""
        if self._source() is None:
            self._calm()
        elif self._unsub is None:
            self._unsub = async_call_later(self._hass, INTERVAL, self._fire)

    @callback
    def stop(self) -> None:
        """Nothing more is asked, and a request under way is cancelled."""
        self._calm()
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None

    def _source(self) -> str | None:
        source = self._wanted()
        if source is None or not entity_exists(self._hass, source):
            return None
        return source

    def _calm(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        self._told = False

    @callback
    def _fire(self, _now: datetime) -> None:
        self._unsub = None
        source = self._source()
        if source is None:
            self._told = False
            return
        self._unsub = async_call_later(self._hass, INTERVAL, self._fire)
        self._task = self._entry.async_create_background_task(
            self._hass, self._ask(source), f"{DOMAIN} update {source}"
        )

    async def _ask(self, source: str) -> None:
        _LOGGER.debug("%s has no outdoor temperature; asking it to update", source)
        try:
            async with asyncio.timeout(TIMEOUT):
                await self._hass.services.async_call(
                    "homeassistant",
                    "update_entity",
                    {ATTR_ENTITY_ID: source},
                    blocking=True,
                )
        except Exception as err:  # never raises; told once per outage
            if not self._told:
                self._told = True
                _LOGGER.warning(
                    "Asking %s to update failed (%r); asked again every %d minutes while it has "
                    "no outdoor temperature",
                    source,
                    err,
                    INTERVAL.seconds // 60,
                )
