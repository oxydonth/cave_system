"""The weather warnings in Home Assistant: what is shown, and when a message goes out (concept
section 22).

The rules are in ``reader.py`` and ``events.py``. They are asked every minute, at the start of
Home Assistant and when one of the DWD's sensors changes. It calls ``script.cave_notify`` and
``script.cave_notify_clear`` and nothing else (U11).

The region stays in Home Assistant's own entry (U12): nothing here logs an entity ID, a title, an
attribute or the text of an error, any of which can hold it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, State, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import events as rules
from . import reader, sources
from .const import (
    APPLIED_FILE_PARTS,
    CLEAR_SCRIPT,
    DOMAIN,
    NOTIFY_SCRIPT,
    OPEN_WINDOWS,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .language import current, written
from .messages import body, windows_of
from .pollen_runtime import PollenRuntime
from .schema import ConfigError, DwdConfig, load_file
from .stored import async_load, read_part
from .texts import say

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"

# U7: after this long without a newer answer the service counts as unreachable, and after the
# second the state is unknown unless a known firm warning still holds.
STALE_AFTER: Final = timedelta(minutes=45)
UNKNOWN_AFTER: Final = timedelta(hours=3)
# How far the last good read may lie ahead of this clock before it counts as old.
AHEAD_TOLERANCE: Final = timedelta(minutes=10)
# How long the current warnings' new answer waits for the other sensor before it is read alone.
# The DWD integration writes the two in one go, so longer means that the other one is stuck.
ALONE_AFTER: Final = timedelta(minutes=1)
# How long a stop waits for the messages being sent, and one call of a script.
STOP_WAIT: Final = 30.0
CALL_WAIT: Final = 20.0

OK: Final = "ok"
UNREACHABLE: Final = "unreachable"
MISSING: Final = "missing"

type CaveDwdConfigEntry = ConfigEntry[DwdRuntime | None]


def _covers(one: reader.Warn, other: reader.Warn) -> bool:
    """``one`` says all that ``other`` says of its times and level."""
    return (
        (one.kind, one.level, one.advance, one.start)
        == (other.kind, other.level, other.advance, other.start)
    ) and one.end >= other.end


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of dwd.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class Applied:
    """The outcome of reading the applied copy."""

    config: DwdConfig | None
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


class DwdRuntime:
    """The controller of one config entry."""

    def __init__(
        self, hass: HomeAssistant, config: DwdConfig, stored: dict[str, Any] | None
    ) -> None:
        """Take what was stored; a part that cannot be read starts empty, reported."""
        self.hass = hass
        self.config = config
        # Set beside the warnings where the file has ``pollen:`` (concept section 22.7).
        self.pollen: PollenRuntime | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)

        def events() -> tuple[rules.Event, ...]:
            data = stored if isinstance(stored, dict) else {}
            return tuple(rules.Event.from_data(item) for item in data.get("events", ()))

        self.events: tuple[rules.Event, ...] = read_part(
            hass, DOMAIN, STORAGE_KEY, "events", events, tuple
        )
        # The warnings of the last good read, the two sensors' times of it and when it came.
        self.known: tuple[reader.Warn, ...] | None = None
        self._times: tuple[datetime, datetime] | None = None
        self._received: datetime | None = None
        self._unreachable = True
        self.problem: str | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._watched: tuple[str, ...] = ()
        self._unwatch: CALLBACK_TYPE | None = None
        self._lock = asyncio.Lock()
        self._started = False
        # Stopped, and the store is the next controller's.
        self._left = False

    # --- what is shown ------------------------------------------------------------------------

    @property
    def as_of(self) -> datetime | None:
        """The oldest of the last good read's times: the two the service gave and the moment it
        came here."""
        if self._times is None or self._received is None:
            return None
        return min(*self._times, self._received)

    def _older_than(self, limit: timedelta) -> bool:
        """Also true when the last good read lies ahead: the clock was put back."""
        as_of = self.as_of
        return as_of is None or not -AHEAD_TOLERANCE <= dt_util.utcnow() - as_of <= limit

    @property
    def service(self) -> str:
        if self.problem is not None:
            return MISSING
        if self._unreachable or self._older_than(STALE_AFTER):
            return UNREACHABLE
        return OK

    def ahead(self) -> list[reader.Warn]:
        """The known warnings that have not ended, by their start."""
        now = dt_util.utcnow()
        return sorted((w for w in self.known or () if w.end > now), key=lambda w: (w.start, w.kind))

    def lines(self) -> list[rules.Line]:
        return rules.lines(self.known or (), dt_util.utcnow())

    def level(self) -> int | None:
        """The highest level of the firm warnings in force or ahead, 0 for none, ``None`` when
        that is not known."""
        if self.known is None or self.as_of is None:
            return None
        highest = max((w.level for w in self.ahead() if not w.advance), default=0)
        if not highest and self._older_than(UNKNOWN_AFTER):
            return None
        return highest

    # --- life cycle ---------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Follow the clock and the sensors; judge only once Home Assistant has started."""
        self._unsubs.append(async_track_time_change(self.hass, self._on_time, second=0))
        # After the clock was put back, the one above waits until the wall clock has caught up
        # with what it expected; this one counts seconds that pass and sees the new time.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_time, timedelta(minutes=1))
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        """Stop following; a step that is sending finishes first, within ``STOP_WAIT``."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._unwatch is not None:
            self._unwatch()
            self._unwatch = None
        self._watched = ()
        self._started = False
        try:
            async with asyncio.timeout(STOP_WAIT), self._lock:
                pass
        except TimeoutError:
            _LOGGER.warning("The messages were not all sent before the stop")
        self._left = True

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something the entity shows may have changed."""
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
        self.async_request_step()

    @callback
    def _on_time(self, _now: datetime) -> None:
        self.async_request_step()

    @callback
    def _on_sensor(self, _event: Event[Any]) -> None:
        self.async_request_step()

    @callback
    def async_request_step(self) -> None:
        if self._started:
            self.hass.async_create_task(self._step(), f"{DOMAIN} step")

    # --- one step -----------------------------------------------------------------------------

    def _stopped(self) -> bool:
        # Asked through a method: it changes while a step waits.
        return not self._started

    async def _step(self) -> None:
        async with self._lock:
            if self._stopped():
                return
            try:
                await self._judge()
            except Exception as err:  # the type only: the words of an error can name the region
                _LOGGER.error("A step of the weather warnings failed (%s)", type(err).__name__)

    async def _judge(self) -> None:
        found = sources.find(self.hass)
        self._report(found)
        self._watch(found)
        good = self._read(found)
        done = rules.step(
            self.known,
            self.events,
            dt_util.utcnow(),
            dt_util.get_default_time_zone(),
            good_read=good,
        )
        changed = done.events != self.events
        self.events = done.events
        for listener in list(self._listeners):
            listener()
        # Taken away before the store says so, so that a stop in between takes it away again.
        for tag in done.clear:
            await self.async_clear(tag)
        # Stored before it is sent, so that a stop between the two repeats nothing; a severe
        # message counts as sent only once it was: told twice is better than not at all.
        if changed:
            await self._save(rules.pending(done.events, done.send))
        for message in done.send:
            await self._send(message)
        if any(message.severe for message in done.send):
            await self._save(done.events)

    async def _save(self, events: tuple[rules.Event, ...]) -> None:
        if not self._left:
            await self._store.async_save({"events": [e.to_data() for e in events]})

    def _read(self, found: sources.Sources) -> bool:
        """Take the warnings if both sensors bring a newer answer than the last good read. While
        only the current warnings' sensor does, or the other one is unavailable, its warnings are
        added (``_add_current``).

        An answer's own time may lie ahead (this clock is slow, or the service's is wrong): the
        answer counts, and ``as_of`` is when it came. A stored time ahead holds back nothing."""
        if found.problem is not None:
            # Nothing is read, and what was known may be of the wrong region.
            self.known = self._times = self._received = None
            return False
        states = [
            None if entity_id is None else self.hass.states.get(entity_id)
            for entity_id in (found.current, found.advance)
        ]
        lost = [s is None or s.state in ("unknown", "unavailable") for s in states]
        self._unreachable = any(lost)
        current = states[0]
        if self._unreachable:
            if current is not None and not lost[0]:
                self._add_current(current)
            return False
        first, second = (s.attributes for s in states if s is not None)
        newer = (reader.last_update(first), reader.last_update(second))
        if newer[0] is None or newer[1] is None:
            return False
        # The two change one after the other: an answer is new once both have.
        if self._times is not None and (newer[0] == self._times[0] or newer[1] == self._times[1]):
            if current is not None:
                self._add_current(current)
            return False
        if (
            self._times is not None
            and max(self._times) <= dt_util.utcnow()
            and (newer[0] <= self._times[0] or newer[1] <= self._times[1])
        ):
            return False
        received = min(s.last_reported for s in states if s is not None)
        self._times = (newer[0], newer[1])
        self._received = received
        self.known = reader.read(first, advance=False) + reader.read(second, advance=True)
        _LOGGER.debug("Read %d warnings", len(self.known))
        return True

    def _add_current(self, current: State) -> None:
        """U7: the warnings of the current warnings' sensor alone, added to what is known, also
        before a first good read. It is no good read: nothing is taken away, and ``as_of``
        stays."""
        stamp = reader.last_update(current.attributes)
        now = dt_util.utcnow()
        if stamp is None or (self._times is not None and stamp <= self._times[0]):
            return
        if now - current.last_reported < ALONE_AFTER:
            return
        known = self.known or ()
        new = [
            warn
            for warn in reader.read(current.attributes, advance=False)
            if not any(_covers(old, warn) for old in known)
        ]
        if not new:
            return
        kept = [old for old in known if not any(_covers(warn, old) for warn in new)]
        self.known = tuple(w for w in (*kept, *new) if w.end > now)[-2 * reader.MAX_WARNINGS :]

    def _watch(self, found: sources.Sources) -> None:
        watched = tuple(e for e in (found.current, found.advance) if e is not None)
        if watched == self._watched:
            return
        if self._unwatch is not None:
            self._unwatch()
            self._unwatch = None
        self._watched = watched
        if watched:
            self._unwatch = async_track_state_change_event(
                self.hass, list(watched), self._on_sensor
            )

    def _report(self, found: sources.Sources) -> None:
        """The repair issues of U10, which name no region."""
        if found.problem != self.problem and found.problem is not None:
            _LOGGER.warning("The DWD's integration is not set up as needed (%s)", found.problem)
        self.problem = found.problem
        active = {found.problem} if found.problem else set()
        if found.renamed:
            active.add(sources.SENSOR_NAMES)
        if found.unnamed:
            active.add(sources.DEVICE_NAME)
        for issue in sources.ISSUES:
            if issue in active:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=issue,
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue)

    # --- the messages -------------------------------------------------------------------------

    def windows(self) -> Any:
        state = self.hass.states.get(OPEN_WINDOWS)
        if state is None:
            return None
        return windows_of(state.state, state.attributes.get("rooms"))

    async def _send(self, message: rules.Message) -> None:
        await self.async_tell(message, message.tag, "title")

    async def async_tell(self, message: rules.Message, tag: str, title: str) -> None:
        """One message for each of ``recipients``, or one to the helper's phone, in the
        setting's language. The first call of a warning of level 3 or 4 also asks for the TV."""
        language = current(self.hass)
        said = body(message, dt_util.utcnow(), dt_util.get_default_time_zone(), self.windows())
        data = {
            "title": written(say(title), language),
            "message": written(said, language),
            "notification_id": tag,
            "tag": tag,
        }
        await self._notify(data, asks_tv=message.tv)

    async def async_send(self, title: str, message: str, tag: str) -> None:
        """One message under ``tag`` to the recipients; it asks for no TV."""
        data = {"title": title, "message": message, "notification_id": tag, "tag": tag}
        await self._notify(data, asks_tv=False)

    async def _notify(self, data: dict[str, Any], *, asks_tv: bool) -> None:
        sent = False
        for index, service in enumerate(self.config.recipients or (None,)):
            extra: dict[str, Any] = {} if service is None else {"notify_service": service}
            if asks_tv and not index:
                extra["tv"] = True
            sent = await self._call(NOTIFY_SCRIPT, {**data, **extra}) or sent
        if not sent:
            shown = {key: data[key] for key in ("title", "message", "notification_id")}
            await self._in_ui("create", shown)

    async def async_clear(self, tag: str) -> None:
        """Take the message with ``tag`` from the interface and from every recipient's phone."""
        sent = False
        for service in self.config.recipients or (None,):
            extra = {} if service is None else {"notify_service": service}
            data = {"notification_id": tag, "tag": tag, **extra}
            sent = await self._call(CLEAR_SCRIPT, data) or sent
        if not sent:
            await self._in_ui("dismiss", {"notification_id": tag})

    async def _call(self, script: str, data: dict[str, Any]) -> bool:
        """A recipient that fails does not keep the others from the message."""
        try:
            if not self.hass.services.has_service("script", script):
                _LOGGER.warning("script.%s does not exist: nothing is sent", script)
                return False
            async with asyncio.timeout(CALL_WAIT):
                await self.hass.services.async_call("script", script, data, blocking=True)
        except Exception as err:  # a notification never stops the rules
            _LOGGER.warning("script.%s failed (%s)", script, type(err).__name__)
            return False
        return True

    async def _in_ui(self, service: str, data: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call(
                "persistent_notification", service, data, blocking=True
            )
        except Exception as err:  # as above
            _LOGGER.warning("persistent_notification.%s failed (%s)", service, type(err).__name__)
