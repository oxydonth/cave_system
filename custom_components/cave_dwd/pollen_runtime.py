"""The pollen forecast in Home Assistant (concept section 22.7): when it is asked for, what is
shown, and the morning message. The rules are in ``pollen.py``, the request in
``pollen_source.py``.

It runs beside the weather warnings and takes nothing from them: the request is a task of its
own, cancelled at the unload, with a store of its own. Nothing here logs the region, a kind, or
anything of an answer (U21); the log has one line per change of the service's word.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, CoreState, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change, async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ssl import client_context

from . import pollen, pollen_source
from .const import DOMAIN, POLLEN_STORAGE_KEY, STORAGE_VERSION
from .language import current, written
from .schema import PollenConfig
from .stored import async_load, read_part
from .texts import say

_LOGGER = logging.getLogger(__package__)

OK: Final = "ok"
# The id and tag of the morning message.
MESSAGE_ID: Final = f"{DOMAIN}_pollen"
# How long a stop waits for a message being sent.
STOP_WAIT: Final = 30.0
# At most one request in this time, while the file held is not the newest (U13).
ASK_EVERY: Final = timedelta(hours=1)

type Tell = Callable[[str, str, str], Awaitable[None]]
"""Send a title and a message under an id to the recipients."""
type Clear = Callable[[str], Awaitable[None]]


@dataclass
class _Asked:
    """What the requests came to, kept in memory across a reload."""

    at: datetime | None = None
    word: str | None = None
    logged: str | None = None


_ASKED: HassKey[_Asked] = HassKey(f"{DOMAIN}_pollen_asked")


@dataclass(frozen=True, slots=True)
class _Sent:
    """The last morning message: its local date, and whether it still stands."""

    day: date | None = None
    stands: bool = False


def _sent(data: Any) -> _Sent:
    if data is None:
        return _Sent()
    stands = data["stands"]
    if not isinstance(stands, bool):
        raise TypeError("stands")
    return _Sent(date.fromisoformat(data["date"]), stands)


async def async_load_pollen(
    hass: HomeAssistant,
    entry: ConfigEntry[Any],
    config: PollenConfig,
    tell: Tell,
    clear: Clear,
) -> PollenRuntime:
    """The controller with what was stored."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, POLLEN_STORAGE_KEY)
    stored = await async_load(hass, DOMAIN, store)
    return PollenRuntime(hass, entry, config, tell, clear, stored)


class PollenRuntime:
    """The pollen forecast of one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[Any],
        config: PollenConfig,
        tell: Tell,
        clear: Clear,
        stored: Any,
    ) -> None:
        """Take what was stored; a part that cannot be read starts empty, reported."""
        self.hass = hass
        self.config = config
        self._entry = entry
        self._tell = tell
        self._clear = clear
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, POLLEN_STORAGE_KEY)
        data = stored if isinstance(stored, dict) else {}

        def forecast() -> pollen.Forecast | None:
            found = data.get("forecast")
            return None if found is None else pollen.from_data(found)

        self.forecast: pollen.Forecast | None = read_part(
            hass, DOMAIN, POLLEN_STORAGE_KEY, "forecast", forecast, lambda: None
        )
        self.sent: _Sent = read_part(
            hass,
            DOMAIN,
            POLLEN_STORAGE_KEY,
            "message",
            lambda: _sent(data.get("message")),
            _Sent,
        )
        self._asked = hass.data.setdefault(_ASKED, _Asked())
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._request: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._started = False
        self._left = False

    # --- what is shown ------------------------------------------------------------------------

    def today(self) -> date:
        return dt_util.now().date()

    def levels(self, day: date) -> list[pollen.Level]:
        return pollen.levels(self.forecast, self.config.region, self.config.kinds, day)

    def high_level(self) -> float | None:
        """Today's level on a high day (U17), else ``None``."""
        found = self.levels(self.today())
        return pollen.state(found) if pollen.is_high(found, self.config.from_level) else None

    @property
    def service(self) -> str | None:
        """U16: ``None`` while there is neither a file nor an ended request. Never ``ok`` without
        a file: a reload that cuts off the save of the first one leaves the word, not the file."""
        word = self._asked.word
        if word not in (None, OK):
            return word
        if self.forecast is None:
            return None
        return OK if self.config.region in self.forecast.regions else pollen_source.CHANGED

    # --- life cycle ---------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Follow the clock; ask only once Home Assistant has started."""
        self._unsubs.append(async_track_time_change(self.hass, self._on_time, second=0))
        # Counts seconds that pass, for a clock that was put back.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_time, timedelta(minutes=1))
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        """Stop following and end a request at once."""
        self._started = False
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._request is not None:
            self._request.cancel()
            await asyncio.wait([self._request])
            self._request = None
        # A step that is sending finishes first, within ``STOP_WAIT``.
        try:
            async with asyncio.timeout(STOP_WAIT), self._lock:
                pass
        except TimeoutError:
            _LOGGER.warning("The pollen message was not sent before the stop")
        self._left = True

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        self._started = True
        self._request_step()

    @callback
    def _on_time(self, _now: datetime) -> None:
        self._request_step()

    @callback
    def _request_step(self) -> None:
        if self._started:
            self.hass.async_create_task(self._step(), f"{DOMAIN} pollen step")

    # --- one step -----------------------------------------------------------------------------

    def _stopped(self) -> bool:
        # Asked through a method: it changes while a step waits.
        return not self._started

    async def _step(self) -> None:
        async with self._lock:
            if self._stopped():
                return
            try:
                self._publish()
                await self._message()
                self._ask()
            except Exception as err:  # the type only: an error's words could name the region
                _LOGGER.error("A step of the pollen forecast failed (%s)", type(err).__name__)

    @callback
    def _publish(self) -> None:
        word = self.service
        if word is not None and word != self._asked.logged:
            self._asked.logged = word
            _LOGGER.log(
                logging.INFO if word == OK else logging.WARNING,
                "The pollen forecast is now %s",
                word,
            )
        for listener in list(self._listeners):
            listener()

    async def _save(self) -> None:
        if self._left:
            return
        data: dict[str, Any] = {}
        if self.forecast is not None:
            data["forecast"] = pollen.to_data(self.forecast)
        if self.sent.day is not None:
            data["message"] = {"date": self.sent.day.isoformat(), "stands": self.sent.stands}
        await self._store.async_save(data)

    # --- the request (U13) --------------------------------------------------------------------

    @callback
    def _ask(self) -> None:
        if self._request is not None and not self._request.done():
            return
        now = dt_util.now()
        at = self._asked.at
        # A last request that lies ahead of the clock holds nothing back.
        if pollen.is_newest(self.forecast, now) or (at is not None and at <= now < at + ASK_EVERY):
            return
        self._asked.at = now
        self._request = self._entry.async_create_background_task(
            self.hass, self._fetch(), f"{DOMAIN} pollen request"
        )

    async def _fetch(self) -> None:
        word = OK
        try:
            try:
                body = await pollen_source.fetch(pollen_source.URL, client_context())
                found = await self.hass.async_add_executor_job(pollen.read_answer, body)
            except pollen_source.PollenError as err:
                word = err.word
            except Exception as err:  # its words could quote the answer
                if not isinstance(err, pollen.Unreadable):
                    _LOGGER.debug("Reading the pollen forecast failed (%s)", type(err).__name__)
                word = pollen_source.CHANGED
            if self._stopped():
                return
            async with self._lock:
                taken = word == OK and pollen.newer(self.forecast, found, self.today())
                if taken:
                    self.forecast = found
                self._asked.word = word
                if taken:
                    await self._save()
        except asyncio.CancelledError:
            # A request that was not ended does not count: the next one may ask at once.
            self._asked.at = None
            raise
        self._request_step()

    # --- the morning message (U20) ------------------------------------------------------------

    async def _message(self) -> None:
        now = dt_util.now()
        today = now.date()
        sent = self.sent
        if sent.day is not None and sent.day > today:  # noted by a clock that was ahead
            sent = self.sent = _Sent(today, sent.stands)
        if sent.stands and sent.day != today:
            # Taken away before the store says so, so that a stop in between takes it again.
            await self._clear(MESSAGE_ID)
            sent = self.sent = _Sent(sent.day)
            await self._save()
        level = self.high_level()
        if (
            not self.config.message
            or sent.day == today
            or not pollen.message_hours(now)
            or level is None
        ):
            return
        # Stored before it is sent, so that a stop between the two never sends a second one.
        self.sent = _Sent(today, True)
        await self._save()
        await self.async_tell(level, MESSAGE_ID, "pollen_title")

    async def async_tell(self, level: float, tag: str, title: str) -> None:
        """The morning message's words, in the setting's language."""
        language = current(self.hass)
        said = say("pollen_message", level=say(f"pollen_level_{round(level * 2)}"))
        await self._tell(written(say(title), language), written(said, language), tag)
