"""The parcels in Home Assistant: when the mailbox is read, and what is kept (concept 19).

The runtime reads new messages at an ``imap_content`` event of the mailbox's IMAP entry, at the
start, at a reload, once an hour and after the mailbox came back. It calls ``imap.fetch``, and
``imap.fetch_part`` for the HTML of a message whose text fits no pattern, and no other action of
any integration (P1). The rules are in ``parser.py``, ``reader.py`` and ``ledger.py``.

With ``details_for`` the records also hold what is in a parcel (P11). It goes to nobody but the
store and ``details``, which ``services.py`` answers to the named people; it is dropped as soon
as no line of the list shows it.

A named person takes a line off the list (P12). That is one synchronous change of the records,
so it cannot fall into the middle of a step, which takes the records only after its last wait.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, tzinfo
from functools import partial
from pathlib import Path
from typing import Any, Final, cast

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    APPLIED_FILE_PARTS,
    DOMAIN,
    IMAP_DOMAIN,
    IMAP_EVENT,
    IMAP_FETCH,
    IMAP_FETCH_PART,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .ledger import (
    Key,
    Line,
    Record,
    apply,
    detailed,
    finish,
    lines,
    make_room,
    note,
    sweep,
    text_keys,
)
from .parser import Mention
from .reader import HASHES_KEPT, Stuck, Unreachable, read_new
from .schema import ConfigError, ParcelsConfig, load_file
from .stored import async_load, read_part

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
# What says that the IMAP entry is not as the parcels need it (P10); not part of the health.
ISSUE_MAILBOX: Final = "mailbox_not_imap"
ISSUE_SETTINGS: Final = "imap_settings"
# A person of ``details_for`` who is not there or has no login; it names nobody.
ISSUE_PEOPLE: Final = "details_person"

SAVE_DELAY: Final = 1.0
EVERY: Final = timedelta(hours=1)
RETRY: Final = 300.0
# How long one action of the IMAP integration may take before the mailbox does not answer.
CALL_TIMEOUT: Final = 120.0
# How many steps one message may fail, while others are answered, before it is left out, and
# for how long it then is.
STRIKES: Final = 3
SKIP_FOR: Final = timedelta(days=1)

MAILBOX_OK: Final = "ok"
MAILBOX_UNREACHABLE: Final = "unreachable"

type CaveParcelsConfigEntry = ConfigEntry[ParcelsRuntime | None]


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of parcels.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class FileResult:
    """The outcome of reading the applied copy."""

    config: ParcelsConfig | None
    errors: tuple[str, ...] = ()


def read_applied_file(path: Path) -> FileResult:
    """Read and validate the applied copy. Blocking: run it in the executor. Never raises."""
    try:
        if not path.is_file():
            return FileResult(None)
        return FileResult(load_file(path))
    except ConfigError as err:
        return FileResult(None, errors=tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.error("Reading %s failed (%s)", path, type(err).__name__)
        return FileResult(None, errors=(f"The file {path} cannot be read.",))


def _store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """The store. Private: it can hold what is in a parcel (P11), so its file is for Home
    Assistant's user alone, also one that an earlier release left readable to all."""
    return Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True)


async def async_load_stored(hass: HomeAssistant) -> dict[str, Any] | None:
    """What was stored. A file that cannot be read starts an empty list, reported
    (``stored.py``)."""
    store = _store(hass)
    stored: dict[str, Any] | None = await async_load(hass, DOMAIN, store)
    return stored


async def async_drop_contents(hass: HomeAssistant) -> None:
    """Without the file the parcels are off and no text of theirs stays in the store (P11).
    Everything else of the store is left as it is, for the file's return."""
    store = _store(hass)
    stored = await async_load(hass, DOMAIN, store)
    records = stored.get("records") if isinstance(stored, dict) else None
    if not isinstance(records, list):
        return
    with_text = [item for item in records if isinstance(item, dict) and "contents" in item]
    for item in with_text:
        del item["contents"]
    if with_text:
        await store.async_save(cast("dict[str, Any]", stored))


def _records(data: object) -> dict[Key, Record]:
    records = [
        Record.from_dict(cast("Mapping[str, Any]", item)) for item in cast("list[Any]", data)
    ]
    return {record.key: record for record in records}


def _hashes(data: object) -> list[str]:
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise TypeError("the hashes are no list of texts")
    return data[-HASHES_KEPT:]


def _count(data: object) -> int | None:
    if data is not None and not isinstance(data, int):
        raise TypeError("the count is no number")
    return data


def _moment(data: object) -> datetime | None:
    if data is None:
        return None
    moment = datetime.fromisoformat(cast("str", data))
    if moment.tzinfo is None:
        raise ValueError("a moment without a zone")
    return moment


class ParcelsRuntime:
    """The parcels' controller for one config entry."""

    def __init__(
        self, hass: HomeAssistant, config: ParcelsConfig, stored: dict[str, Any] | None
    ) -> None:
        """Take what was stored; a part that cannot be read starts empty, reported."""
        self.hass = hass
        self.config = config
        # The key of the lines' ids (P12): new at each start, and never stored or logged.
        self._secret = secrets.token_bytes(32)
        self._store = _store(hass)
        data = stored if isinstance(stored, dict) else {}

        def part[T](name: str, read: Callable[[object], T], first: T) -> T:
            if name not in data:
                return first
            return read_part(
                hass, DOMAIN, STORAGE_KEY, name, partial(read, data[name]), lambda: first
            )

        records: dict[Key, Record] | None = part("records", _records, None)
        self.records: dict[Key, Record] = records or {}
        # Without the records, what was read is read again: all of it starts empty together.
        read_again = records is None
        self._hashes: list[str] = [] if read_again else part("hashes", _hashes, [])
        self._started: bool = False if read_again else part("started", bool, False)
        self._count: int | None = None if read_again else part("count", _count, None)
        # Failed tries of a message by its number, and the messages left out after them.
        self._strikes: dict[int, int] = {}
        self._skip: dict[int, datetime] = {}
        self.unreachable_since: datetime | None = part("mailbox_since", _moment, None)
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._unsub_retry: CALLBACK_TYPE | None = None
        self._task: asyncio.Task[None] | None = None
        self._again = False
        self._stopped = False

    # --- what is shown ------------------------------------------------------------------------

    @property
    def mailbox(self) -> str:
        return MAILBOX_OK if self.unreachable_since is None else MAILBOX_UNREACHABLE

    def _zone(self) -> tzinfo:
        return dt_util.get_default_time_zone()

    def _today(self) -> datetime:
        return dt_util.now()

    def _current(self) -> tuple[dict[Key, Record], date]:
        """The records as they are now, and the day."""
        today = self._today().date()
        current = dict(self.records)
        sweep(current, today, self.config.forget_after, self._zone())
        return current, today

    def lines(self) -> list[Line]:
        """The list, as it is now."""
        return lines(*self._current())

    def details(self) -> list[dict[str, Any]]:
        """The list with what is in each parcel, for a named person alone (P11)."""
        return detailed(*self._current(), self._secret)

    async def async_done(self, parcel: str) -> bool:
        """Take the line ``parcel`` off the list and store that (P12); ``False`` without it."""
        current, today = self._current()
        if not finish(current, today, self._secret, parcel):
            return False
        self.records = current
        self._drop_texts()
        self._changed()
        await self._store.async_save(self._data())
        return True

    def user_is_named(self, user_id: str | None) -> bool:
        """Whether ``user_id`` is the login of a person of ``details_for``, as the ``person``
        entities say now: a login that was removed counts no longer."""
        return user_id is not None and user_id in {self._login(p) for p in self.config.details_for}

    def _login(self, person: str) -> str | None:
        state = self.hass.states.get(person)
        login = None if state is None else state.attributes.get("user_id")
        return login if isinstance(login, str) and login else None

    @callback
    def _drop_texts(self) -> bool:
        """Drop every text that no line of the list shows, and all without ``details_for``."""
        keep = text_keys(*self._current()) if self.config.details_for else set()
        gone = [k for k, r in self.records.items() if r.contents is not None and k not in keep]
        for key in gone:
            self.records[key] = replace(self.records[key], contents=None)
        return bool(gone)

    @callback
    def _clean(self) -> None:
        if self._drop_texts():
            self._save()

    @callback
    def _check_people(self) -> None:
        """Say when a named person is not there or has no login; before Home Assistant has
        started, the persons may not be loaded yet."""
        if self.hass.is_running:
            missing = any(self._login(person) is None for person in self.config.details_for)
            _issue(self.hass, ISSUE_PEOPLE, missing)

    @callback
    def _on_person(self, _event: Event[Any]) -> None:
        self._check_people()

    # --- life cycle ---------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Follow the mailbox and the clock, and read it once Home Assistant has started."""
        self._unsubs.append(self.hass.bus.async_listen(IMAP_EVENT, self._on_mail))
        self._unsubs.append(
            async_track_state_change_event(self.hass, [self.config.mailbox], self._on_mailbox)
        )
        self._unsubs.append(async_track_time_interval(self.hass, self._on_time, EVERY))
        # A delivered parcel leaves at midnight and an expected day passes then.
        self._unsubs.append(
            async_track_time_change(self.hass, self._on_midnight, hour=0, minute=0, second=1)
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))
        if self.config.details_for:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, list(self.config.details_for), self._on_person
                )
            )
        self._clean()
        self._check_people()

    async def async_stop(self) -> None:
        """Stop following and store what outlasts the stop."""
        self._stopped = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_retry()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._drop_texts()
        await self._store.async_save(self._data())

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something the entity shows may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    # --- what is heard ------------------------------------------------------------------------

    def _entry_id(self) -> str | None:
        """The IMAP entry of the configured sensor, or ``None``."""
        found = er.async_get(self.hass).async_get(self.config.mailbox)
        if found is None or found.platform != IMAP_DOMAIN:
            return None
        return found.config_entry_id

    @callback
    def _on_mail(self, event: Event[Any]) -> None:
        if (entry_id := self._entry_id()) is not None and event.data.get("entry_id") == entry_id:
            self.async_request_step()

    @callback
    def _on_mailbox(self, event: Event[Any]) -> None:
        def gone(state: Any) -> bool:
            return state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)

        old, new = event.data.get("old_state"), event.data.get("new_state")
        if gone(new) and not gone(old):
            self._unreachable()
        elif gone(old) and not gone(new):
            self.async_request_step()

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        self._check_people()
        self.async_request_step()

    @callback
    def _on_time(self, _now: datetime) -> None:
        # Also while the mailbox does not answer, when no step comes to its end.
        self._clean()
        self._check_people()
        self.async_request_step()

    @callback
    def _on_midnight(self, _now: datetime) -> None:
        self._clean()
        self._changed()

    # --- the step -----------------------------------------------------------------------------

    @callback
    def async_request_step(self) -> None:
        """Read the mailbox; steps never overlap, and a request during one starts one more.

        Not before Home Assistant has started: the IMAP integration may be set up later than this
        one (the manifest does not wait for it, ``mailbox_access.py``), and the start reads
        whatever has arrived (``_on_started``)."""
        if self._stopped or self.hass.state is not CoreState.running:
            return
        self._again = True
        if self._task is None or self._task.done():
            # Not at once: the IMAP integration's event comes before its sensor has the new
            # number.
            self._task = self.hass.async_create_background_task(
                self._run(), f"{DOMAIN} read", eager_start=False
            )

    async def _run(self) -> None:
        while self._again and not self._stopped:
            self._again = False
            await self._step()

    def _check_entry(self) -> str | None:
        """The IMAP entry to read, after saying what is wrong with it (P10); ``None`` when it
        cannot be read."""
        entry_id = self._entry_id()
        entry = None if entry_id is None else self.hass.config_entries.async_get_entry(entry_id)
        _issue(self.hass, ISSUE_MAILBOX, entry is None)
        if entry is None:
            _issue(self.hass, ISSUE_SETTINGS, False)
            return None
        every = entry.data.get("search") == "ALL"
        # Push is the integration's default.
        _issue(self.hass, ISSUE_SETTINGS, not every or entry.data.get("enable_push", True))
        # Without the search ALL the sensor is not the number of the newest message.
        return entry.entry_id if every else None

    async def _call(self, service: str, data: dict[str, Any]) -> Mapping[str, Any]:
        try:
            async with asyncio.timeout(CALL_TIMEOUT):
                response = await self.hass.services.async_call(
                    IMAP_DOMAIN, service, data, blocking=True, return_response=True
                )
        except ServiceValidationError as err:
            # A refusal of a message (``fetch_failed``) may pass, so it counts like no answer.
            if err.translation_key == "invalid_part_index":
                raise ValueError("the message has no such part") from None
            raise Unreachable from err
        except TimeoutError as err:
            raise Unreachable from err
        return cast("Mapping[str, Any]", response)

    async def _step(self) -> None:
        self._cancel_retry()
        entry_id = self._check_entry()
        state = self.hass.states.get(self.config.mailbox)
        count = None if state is None or not state.state.isdecimal() else int(state.state)
        if entry_id is None or count is None:
            self._unreachable()
            return

        async def fetch(number: int) -> Mapping[str, Any]:
            return await self._call(IMAP_FETCH, {"entry": entry_id, "uid": str(number)})

        async def fetch_part(number: int, part: str) -> Mapping[str, Any]:
            return await self._call(
                IMAP_FETCH_PART, {"entry": entry_id, "uid": str(number), "part": part}
            )

        if self._count is not None and count < self._count:  # the numbers moved
            self._strikes.clear()
            self._skip.clear()
        for number, since in list(self._skip.items()):
            if dt_util.utcnow() - since >= SKIP_FOR:
                del self._skip[number]
        try:
            read = await read_new(
                count,
                frozenset(self._hashes),
                fetch,
                fetch_part,
                self.hass.async_add_executor_job,
                first_start=not self._started,
                now=dt_util.utcnow(),
                zone=self._zone(),
                previous=self._count,
                skip=self._skip.keys(),
                doubted=self._strikes.keys(),
                details=bool(self.config.details_for),
            )
        except Unreachable as err:
            if isinstance(err, Stuck):
                tries = self._strikes[err.number] = self._strikes.get(err.number, 0) + 1
                if tries >= STRIKES:
                    _LOGGER.warning("A message cannot be fetched and is left out")
                    self._skip[err.number] = dt_util.utcnow()
                    del self._strikes[err.number]
            _LOGGER.debug("The mailbox does not answer (%s)", type(err.__cause__).__name__)
            self._unreachable()
            self._unsub_retry = async_call_later(self.hass, RETRY, self._on_time)
            return
        if read.cut_short:
            _LOGGER.warning("The mailbox holds more new messages than are read; older ones are not")
        # Nothing of a step is kept before all of it succeeded.
        records = dict(self.records)
        full = False
        today = self._today().date()
        for report in read.reports:
            if isinstance(report, Mention):
                note(records, report)
                continue
            apply(records, report)
            if not make_room(records, today, self.config.forget_after, self._zone()):
                full = True
        if full:
            _LOGGER.warning("The list of parcels is full; some are left out")
        sweep(records, self._today().date(), self.config.forget_after, self._zone())
        self.records = records
        self._drop_texts()
        self._hashes = [*self._hashes, *read.hashes][-HASHES_KEPT:]
        self._started = True
        self._count = count
        self._strikes.clear()
        self.unreachable_since = None
        self._save()
        self._changed()

    @callback
    def _unreachable(self) -> None:
        if self.unreachable_since is None:
            self.unreachable_since = dt_util.utcnow()
            self._save()
        self._changed()

    @callback
    def _cancel_retry(self) -> None:
        if self._unsub_retry is not None:
            self._unsub_retry()
            self._unsub_retry = None

    # --- what is kept -------------------------------------------------------------------------

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY)

    def _data(self) -> dict[str, Any]:
        since = self.unreachable_since
        return {
            "records": [record.to_dict() for record in self.records.values()],
            "hashes": self._hashes,
            "started": self._started,
            "count": self._count,
            "mailbox_since": None if since is None else since.isoformat(),
        }

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()


@callback
def _issue(hass: HomeAssistant, issue: str, present: bool) -> None:
    """Raise or clear a repair issue about the IMAP entry; it never names the mailbox."""
    if not present:
        ir.async_delete_issue(hass, DOMAIN, issue)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=issue,
    )
