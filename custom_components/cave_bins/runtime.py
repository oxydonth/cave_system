"""The bin days in Home Assistant: what is shown, and when a message goes out (concept 21).

The rules are in ``due.py``. It is asked every minute, at the start of Home Assistant, after the
dates changed and when the holiday's state changes, so that a restart or a jump of the clock into
the evening sends what is due (T3). It calls only ``script.cave_notify`` and, without that
script, ``persistent_notification.create``. No title, place or address of the calendar reaches
it: it reads dates and bin ids only (T7).

With ``form`` it keeps its own dates, which the city's form (``form.py``) and ``bins-dates.json``
both feed, by the rules of ``renewal.py``. The calendar the form gives out holds the address: it
is read in a thread into dates and bin ids and dropped. Nothing about a try is logged but its
step and one word (T12).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.ssl import client_context

from .const import (
    APPLIED_FILE_PARTS,
    DATES_FILE_PARTS,
    DOMAIN,
    HOLIDAY_ENTITY,
    HOLIDAY_STATE,
    NOTIFY_SCRIPT,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .dates import Dates, last_date, loads, read_mark
from .due import (
    COLLECTION,
    RUNNING_OUT,
    UNKNOWN,
    Message,
    Next,
    Sent,
    drop_ahead,
    due,
    known,
    next_dates,
)
from .form import FORM_CHANGED, NOT_A_CALENDAR, FormError, fetch
from .ics import CalendarError, read
from .language import Date, Joined, current, written
from .renewal import (
    State,
    failed,
    from_data,
    incomplete,
    notice_mark,
    started,
    take_form,
    take_hand,
    to_data,
    try_due,
)
from .schema import BinsConfig, ConfigError, Form, load_file
from .stored import async_load, read_part
from .texts import say

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
# The dates a message about unknown entries names; the rest it counts.
NAMED_DAYS: Final = 10

type CaveBinsConfigEntry = ConfigEntry[BinsRuntime | None]


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of bins.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class Applied:
    """The outcome of reading the applied files."""

    config: BinsConfig | None
    dates: Dates
    errors: tuple[str, ...] = ()
    mark: str | None = None


def read_applied(hass: HomeAssistant) -> Applied:
    """Read the applied copy and the dates. Blocking: run it in the executor. Never raises.

    A dates file that is missing or cannot be read means no dates, not a refused copy.
    """
    path = applied_file_path(hass)
    try:
        if not path.is_file():
            return Applied(None, {})
        config = load_file(path)
    except ConfigError as err:
        return Applied(None, {}, errors=tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.error("Reading %s failed (%s)", path, type(err).__name__)
        return Applied(None, {}, errors=(f"The file {path} cannot be read.",))
    dates_path = Path(hass.config.path(*DATES_FILE_PARTS))
    dates: Dates = {}
    mark: str | None = None
    try:
        text = dates_path.read_text(encoding="utf-8")
        dates, mark = loads(text), read_mark(text)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as err:
        _LOGGER.warning("The dates in %s cannot be read (%s)", dates_path, type(err).__name__)
    return Applied(config, dates, mark=mark)


async def async_load_stored(hass: HomeAssistant) -> dict[str, Any] | None:
    """What was stored. A file that cannot be read starts empty, reported (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    stored: dict[str, Any] | None = await async_load(hass, DOMAIN, store)
    return stored


def _day(data: object) -> date | None:
    return None if data is None else date.fromisoformat(data)  # type: ignore[arg-type]


class BinsRuntime:
    """The bins' controller for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: BinsConfig,
        dates: Dates,
        stored: dict[str, Any] | None,
    ) -> None:
        """Take what was stored; a part that cannot be read starts empty, reported."""
        self.hass = hass
        self.config = config
        self.dates = dates
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        data = stored if isinstance(stored, dict) else {}

        def part(name: str) -> date | None:
            read: Callable[[], date | None] = partial(_day, data.get(name))
            return read_part(hass, DOMAIN, STORAGE_KEY, name, read, lambda: None)

        self.sent = Sent(**{field.name: part(field.name) for field in fields(Sent)})
        self.state: State = read_part(
            hass, DOMAIN, STORAGE_KEY, "form", partial(from_data, data.get("form")), State
        )
        # Whether the store has the form's part.
        self._kept = data.get("form") is not None
        self._file = dates
        self._fetch: asyncio.Task[None] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._lock = asyncio.Lock()
        self._started = False

    # --- what is shown ------------------------------------------------------------------------

    def today(self) -> date:
        return dt_util.now().date()

    def next_dates(self, today: date) -> list[Next]:
        return next_dates(self.config, self.dates, today)

    def unknown_ahead(self, today: date) -> int:
        return sum(1 for day in self.state.unknown if day >= today)

    def last_date(self) -> date | None:
        return last_date(known(self.config, self.dates))

    async def async_take(self, dates: Dates, mark: str | None) -> None:
        """Take what ``bins-dates.json`` holds. Without ``form`` it is the truth; with it, one
        of two sources of the dates the store keeps (T8)."""
        async with self._lock:
            self._file = dates
            if self.config.form is None:
                self.dates = dates
                # Taken out of the file, the form's dates are forgotten, not how often the
                # city was asked.
                if self._kept:
                    self.state = self.state.limits()
                    await self._save(self.sent)
                return
            state = notice_mark(self.state, mark)
            state = take_hand(state, self.config, known(self.config, dates), self.today())
            if state != self.state or not self._kept:
                self.state = state
                await self._save(self.sent)
            self.dates = self.state.dates

    # --- life cycle ---------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Follow the clock and the holiday; send only once Home Assistant has started."""
        self._unsubs.append(async_track_time_change(self.hass, self._on_time, second=0))
        # After the clock was put back, the one above waits until the wall clock has caught up
        # with what it expected; this one counts seconds that pass and sees the new time.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_time, timedelta(minutes=1))
        )
        self._unsubs.append(
            async_track_state_change_event(self.hass, [HOLIDAY_ENTITY], self._on_holiday)
        )
        self._unsubs.append(async_at_started(self.hass, self._on_started))

    async def async_stop(self) -> None:
        """Stop following; what was sent is stored already."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._started = False
        if self._fetch is not None:
            self._fetch.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._fetch
            self._fetch = None

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something the entity shows may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    async def async_set_dates(self, dates: Dates, mark: str | None) -> None:
        """Take dates read anew."""
        await self.async_take(dates, mark)
        self._changed()
        self._check()

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        self._started = True
        self._changed()
        self._check()

    @callback
    def _on_time(self, _now: datetime) -> None:
        # The day, and with it the next collection, may have changed.
        self._changed()
        self._check()

    @callback
    def _on_holiday(self, _event: Event[Any]) -> None:
        self._check()

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    # --- the messages -------------------------------------------------------------------------

    @callback
    def _check(self) -> None:
        if self._started:
            self.hass.async_create_task(self._send_due(), f"{DOMAIN} messages")
            self._ask_when_due()

    # --- the city's form ----------------------------------------------------------------------

    @callback
    def _ask_when_due(self) -> None:
        if self.config.form is None or (self._fetch is not None and not self._fetch.done()):
            return
        state, why = self._due_try()
        # A block set by a wrong clock is cut to a week once, or it would move on every day.
        if state.blocked != self.state.blocked:
            self.state = state
            self.hass.async_create_task(self._save(self.sent), f"{DOMAIN} store")
        if why is not None:
            self._fetch = self.hass.async_create_background_task(
                self._ask(self.config.form), f"{DOMAIN} form"
            )

    def _due_try(self) -> tuple[State, str | None]:
        now = dt_util.now()
        last = self.last_date()
        days_left = 0 if last is None else (last - now.date()).days
        return try_due(self.state, now, days_left)

    async def _ask(self, form: Form) -> None:
        async with self._lock:
            state, why = self._due_try()
            if why is None:
                return
            # Counted and stored before the city is asked (T9).
            self.state = started(state, self.today(), why)
            await self._save(self.sent)
        word: str | None = None
        missing = False
        try:
            content = await fetch(form, client_context())
            found = await self.hass.async_add_executor_job(
                read, content, self.config, self.today(), dt_util.get_default_time_zone()
            )
        except FormError as err:
            word = err.word
            _LOGGER.warning('The city\'s form failed at the step "%s": %s', err.step, word)
        except CalendarError as err:
            missing = err.missing
            word = None if missing else NOT_A_CALENDAR
            _LOGGER.warning("The city's calendar is not taken (%s)", word or "bin_missing")
        except Exception as err:  # its words could quote the address
            word = FORM_CHANGED
            _LOGGER.warning("The city's form failed (%s)", type(err).__name__)
        async with self._lock:
            today = self.today()
            if word is not None:
                self.state = failed(self.state, today, word)
            elif missing:
                self.state = incomplete(self.state, today)
            else:
                self.state = take_form(self.state, self.config, found, today)
            await self._save(self.sent)
            self.dates = self.state.dates
        self._changed()
        if self._started:
            self.hass.async_create_task(self._send_due(), f"{DOMAIN} messages")

    def _stopped(self) -> bool:
        # Asked through a method: it changes while the loop below waits.
        return not self._started

    def _holiday(self) -> bool:
        state = self.hass.states.get(HOLIDAY_ENTITY)
        return state is not None and state.state == HOLIDAY_STATE

    async def _send_due(self) -> None:
        async with self._lock:
            if not self._started:
                return
            now = dt_util.now()
            # When first seen, also with nothing due and during a holiday.
            if (kept := drop_ahead(self.sent, now.date())) != self.sent:
                await self._save(kept)
            if self._holiday():
                return
            unnamed = self.state.to_name if self.config.form is not None else ()
            for message in due(self.config, self.dates, now, self.sent, unnamed):
                # A reload may have stopped this controller while the one before was sent: what
                # is left is the new controller's to send.
                if self._stopped():
                    return
                # Stored before it is sent: a stop between the two loses the message and never
                # repeats it.
                if message.kind == UNKNOWN:
                    self.state = replace(self.state, to_name=())
                await self._save(message.sent)
                await self._notify(message)

    async def _save(self, sent: Sent) -> None:
        self.sent = sent
        data: dict[str, Any] = {
            name: None if day is None else day.isoformat() for name, day in asdict(sent).items()
        }
        if self.config.form is not None or self._kept:
            data["form"] = to_data(self.state)
            self._kept = True
        await self._store.async_save(data)

    async def _notify(self, message: Message) -> None:
        """One message to the helper's phone, in the setting's language."""
        language = current(self.hass)
        if message.kind == COLLECTION:
            tag = f"{DOMAIN}_collection"
            said = say("tomorrow", names=Joined(message.names))
        elif message.kind == UNKNOWN:
            tag = f"{DOMAIN}_unknown"
            days: list[object] = [Date(day) for day in message.days[:NAMED_DAYS]]
            if len(message.days) > NAMED_DAYS:
                days.append(say("unknown_more", count=len(message.days) - NAMED_DAYS))
            said = say("unknown", dates=Joined(days, last=say("and")))
        else:
            tag = f"{DOMAIN}_calendar"
            said = say(message.kind, date=None if message.last is None else Date(message.last))
        data: Mapping[str, Any] = {
            "title": written(say("title"), language),
            "message": written(said, language),
            "notification_id": tag,
        }
        try:
            if self.hass.services.has_service("script", NOTIFY_SCRIPT):
                sent = {**data, "tag": tag}
                if message.kind == COLLECTION:
                    sent["tv"] = True  # the next day's bins are shown on the TV (section 23.2)
                # It can wait for the daily summary while the first date it names is at least
                # two days away: an entry for tomorrow would be read on the day itself.
                first = None
                if message.kind == UNKNOWN:
                    first = message.days[0]
                elif message.kind == RUNNING_OUT:
                    first = message.last
                if first is not None and first >= self.today() + timedelta(days=2):
                    sent["later"] = True
                await self.hass.services.async_call("script", NOTIFY_SCRIPT, sent, blocking=True)
                return
        except Exception as err:  # a notification never stops the rules
            _LOGGER.warning("script.%s failed (%s)", NOTIFY_SCRIPT, type(err).__name__)
        try:
            await self.hass.services.async_call("persistent_notification", "create", dict(data))
        except Exception as err:  # said in the log only
            _LOGGER.error("The message about the bins could not be shown (%s)", type(err).__name__)
