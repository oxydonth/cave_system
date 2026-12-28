"""Repeat a push to the Home Assistant phone app that could not be delivered (issue #263).

``notify.mobile_app_*`` catches a failed push to the app's push service, writes it to the log and
returns as after a success. So this sends the message itself and watches that integration's logger
for the length of its own call: a ``ContextVar`` marks the call, so a record logged inside it
belongs to this message and no other. The record's text is not read; only its level is. An error
is a push that failed; the integration logs a rate limit as a warning, which is not repeated.
Nothing of the integration is changed or called. Should it stop logging this way, nothing is
repeated, and ``tests/packages/test_push_repeat.py`` fails.

Messages are told apart by the notify action and the phone app's ``tag``, and by the id of their
persistent notification; one without a tag gets one of its own, so that a repeat of a push that
did arrive replaces it instead of showing it twice. Only the newest message of a tag or an id is
repeated, a clear is a message of its tag, and a message whose persistent notification is gone is
not repeated. What waits to be repeated is held in memory: a restart of Home Assistant drops it.

A message whose sender says that it can wait (``later``) is held instead, in a home whose helper
"Notify: what can wait comes at" holds a time, and comes with the others as one message then
(``later.py``; rules V1 to V17 of concept section 6). That list is on disk before the message
counts as taken, and a message leaves it only when it arrived as far as can be seen.
"""

from __future__ import annotations

import asyncio
import glob
import logging
import os
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from functools import partial
from typing import Any, Final, override
from uuid import uuid4

import probatio as vol
from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    HassJob,
    HomeAssistant,
    ServiceCall,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.json import save_json
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
from homeassistant.util.json import load_json

from .language import current
from .later import (
    COPY_AUTOMATION_ID,
    COPY_EVENT,
    FIRST,
    HELPER_PHONE,
    HELPER_TIME,
    LAST,
    MAX_WAITING,
    Waiting,
    chosen_time,
    expired,
    fits,
    from_data,
    phone_action,
    replaced,
    summary,
    to_data,
)

DOMAIN: Final = "cave_push"
SERVICE_SEND: Final = "send"
READY: Final = "cave_push.ready"
"""A state the automation of the notifications package reads: without it, it calls the phone
app's action itself, as before this integration. Its attribute ``later`` tells the automation
that ``send`` takes the fields ``later`` and ``named``."""

LIST_FILE: Final = "cave_push.later"
"""The waiting messages, under ``.storage``."""
SETTLE: Final = 60
"""The seconds after a summary's push returned in which a failure may still be heard: the app's
local push falls back to the push service after 10 seconds and gives that up after 10 more."""
RETRY: Final = 3600
WRITE_LIMIT: Final = 10
"""The seconds a message waits for its write before it goes at once."""
GAP: Final = timedelta(minutes=5)
"""A pause of the looks up to this long over the chosen minute (a machine that slept) counts as
minutes that could not be judged."""
LOOK: Final = timedelta(seconds=30)
"""How often the clock is looked at, so that no minute is missed."""
GIVE_BACK_AT_ONCE: Final = 10
"""The most messages given back at one look, and only while the copy's automation runs nothing:
it queues at most 100 and drops what does not fit."""

REPEAT_AFTER: Final = (60, 300, 900, 1800)
"""The seconds from a failure to the next attempt: four repeats within about 51 minutes."""

KEPT: Final = 100
"""The most messages remembered, waiting ones included."""

PUSH_LOGGER: Final = "homeassistant.components.mobile_app.notify"

CONFIG_SCHEMA: Final = cv.empty_config_schema(DOMAIN)

SEND_SCHEMA: Final = vol.Schema(
    {
        vol.Required("action"): vol.All(cv.string, vol.Match(r"^notify\.mobile_app_\w+$")),
        vol.Required("data"): vol.Schema({vol.Required("message"): object}, extra=vol.ALLOW_EXTRA),
        # The persistent notification the message belongs to. It does not go to the phone.
        vol.Optional("notification_id", default=""): cv.string,
        # The message may wait for the daily summary; ``named`` says that its sender named the
        # action, not the helper. Neither goes to the phone.
        vol.Optional("later", default=False): cv.boolean,
        vol.Optional("named", default=False): cv.boolean,
    }
)

_LOGGER = logging.getLogger(__name__)

# Set for the length of one attempt, and copied by asyncio into whatever that attempt starts,
# the app's local push among it, whose fallback to the push service runs seconds later. What
# hears the failure, and the least level of a log record that is one.
_FAILED: ContextVar[tuple[Callable[[], None], int] | None] = ContextVar(
    "cave_push_failed", default=None
)


class _Watch(logging.Handler):
    """Sees the phone app integration log an error during an attempt (of a summary, also a
    warning: the rate limit)."""

    @override
    def emit(self, record: logging.LogRecord) -> None:
        if (heard := _FAILED.get()) is not None and record.levelno >= heard[1]:
            heard[0]()


@dataclass(eq=False)
class _Push:
    service: str
    tag: str
    data: dict[str, Any]
    notification_id: str
    """Empty for a message without a persistent notification of a known id."""
    removed: bool = False
    """Its persistent notification was removed."""
    sending: bool = False
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    repeats: int = 0
    cancel: CALLBACK_TYPE | None = None


class _Pusher:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.newest: OrderedDict[tuple[str, str], _Push] = OrderedDict()
        self.notices: dict[str, str] = {}
        """The persistent notifications there are now: what each says, by id."""
        self.collector: _Collector

    @callback
    def notices_changed(
        self,
        change: persistent_notification.UpdateType,
        notifications: dict[str, persistent_notification.Notification],
    ) -> None:
        if change is not persistent_notification.UpdateType.REMOVED:
            self.notices.update((key, notice["message"]) for key, notice in notifications.items())
            return
        for key in notifications:
            self.notices.pop(key, None)
        self.collector.removed(set(notifications))
        for push in self.newest.values():
            if push.notification_id in notifications:
                push.removed = True
                self._stop_waiting(push)

    def _gone(self, push: _Push) -> bool:
        """Whether the message's persistent notification was removed, also before it was sent."""
        return bool(push.notification_id) and (
            push.removed or push.notification_id not in self.notices
        )

    async def send(self, call: ServiceCall) -> None:
        service = call.data["action"].removeprefix("notify.")
        data = dict(call.data["data"])
        extra = dict(data.get("data") or {})
        tag = str(extra.get("tag") or "")
        # A message that is held, or left out because it was read, is not sent now.
        if await self.collector.arrived(call, data, extra, tag):
            return
        if not tag:
            tag = extra["tag"] = f"cave_push_{uuid4().hex[:16]}"
            data["data"] = extra
        notice = call.data["notification_id"]
        push = _Push(service, tag, data, notice)
        older = [
            key
            for key, other in self.newest.items()
            if other.service == service
            and (other.tag == tag or (notice and other.notification_id == notice))
        ]
        for key in older:
            previous = self.newest.pop(key)
            self._stop_waiting(previous)
            # An attempt of an older message that is under way is waited for, so that this one
            # cannot overtake it.
            if previous.sending or not push.lock.locked():
                push.lock = previous.lock
        self.newest[(service, tag)] = push
        self._forget()
        await self._attempt(push)

    async def _attempt(self, push: _Push) -> None:
        async with push.lock:
            if self.newest.get((push.service, push.tag)) is not push:
                return
            if push.repeats and self._gone(push):
                return
            failed = partial(self._failed, push, push.repeats)
            token = _FAILED.set((failed, logging.ERROR))
            push.sending = True
            try:
                await self._notify(push.service, push.data)
            except ServiceNotFound:
                # A wrong name fails as it did without this integration; a name that goes away
                # later (the app registers again) may come back.
                if push.repeats == 0:
                    raise
                failed()
            except HomeAssistantError as err:
                if push.repeats == 0:
                    _LOGGER.warning("A push could not be sent (%s)", type(err).__name__)
                failed()
            except Exception:
                # Anything else, such as an answer that cannot be read, is repeated too; the
                # first time it also reaches the caller, as without this integration.
                failed()
                if push.repeats == 0:
                    raise
            finally:
                push.sending = False
                _FAILED.reset(token)

    async def _notify(self, service: str, data: dict[str, Any]) -> None:
        """The one place that calls a service, the phone app's notify action."""
        await self.hass.services.async_call("notify", service, data, True)

    async def deliver(
        self,
        service: str,
        data: dict[str, Any],
        notification_id: str,
        heard: Callable[[], None],
    ) -> None:
        """One attempt of the daily summary's, without repeats: ``heard`` is told of a failure,
        a rate limit included. It takes the place of an older push of its tag, whose repeats
        end, and a clear that follows does not overtake it."""
        tag = str(data["data"]["tag"])
        push = _Push(service, tag, data, notification_id)
        if (previous := self.newest.pop((service, tag), None)) is not None:
            self._stop_waiting(previous)
            push.lock = previous.lock
        self.newest[(service, tag)] = push
        self._forget()
        async with push.lock:
            token = _FAILED.set((heard, logging.WARNING))
            push.sending = True
            try:
                await self._notify(service, data)
            except Exception as err:
                _LOGGER.warning("A daily summary could not be sent (%s)", type(err).__name__)
                heard()
            finally:
                push.sending = False
                _FAILED.reset(token)

    @callback
    def _failed(self, push: _Push, attempt: int) -> None:
        key = (push.service, push.tag)
        if self.newest.get(key) is not push or attempt != push.repeats or push.cancel:
            return
        if self._gone(push):
            return
        if push.repeats >= len(REPEAT_AFTER):
            del self.newest[key]
            _LOGGER.warning(
                "A push could not be delivered after %d repeats; it is given up", push.repeats
            )
            return
        push.cancel = async_call_later(
            self.hass,
            REPEAT_AFTER[push.repeats],
            HassJob(partial(self._repeat, push), cancel_on_shutdown=True),
        )

    async def _repeat(self, push: _Push, _now: Any) -> None:
        push.cancel = None
        push.repeats += 1
        await self._attempt(push)

    def _stop_waiting(self, push: _Push) -> None:
        if push.cancel is not None:
            push.cancel()
            push.cancel = None

    def _forget(self) -> None:
        """Keep at most ``KEPT``: the oldest that neither waits nor is being sent goes first."""
        while len(self.newest) > KEPT:
            older = list(self.newest)[:-1]  # never the one that is about to be sent
            key = next(
                (k for k in older if self.newest[k].cancel is None and not self.newest[k].sending),
                None,
            )
            if key is None:
                key = older[0]
                _LOGGER.warning("A push that waited to be repeated is given up: too many wait")
            self._stop_waiting(self.newest.pop(key))

    @callback
    def stop(self) -> None:
        for push in self.newest.values():
            self._stop_waiting(push)
        self.newest.clear()


@dataclass(eq=False)
class _Attempt:
    action: str
    numbers: frozenset[int]
    helper: bool
    """Some of its messages are for the helper's phone."""
    failed: bool = False


class _Collector:
    """The messages that wait for the daily summary (rules V1 to V17).

    The list changes in memory without waiting for anything; each write holds it as it is when
    the write begins, and the writes follow one another, so an older list never lands last.
    """

    def __init__(self, hass: HomeAssistant, pusher: _Pusher) -> None:
        self.hass = hass
        self.pusher = pusher
        self.path = hass.config.path(".storage", LIST_FILE)
        self.entries: dict[int, Waiting] = {}
        self.next_number = 1
        self.broken = False
        """A change could not be written: nothing more is taken until a write succeeds (V14)."""
        self.write_lock = asyncio.Lock()
        self.slow = 0
        """Writes of a taking that took longer than allowed and have not ended."""
        self.taking: set[int] = set()
        """Added, and not yet on disk."""
        self.sending: set[int] = set()
        """In an attempt whose minute runs."""
        self.returning: set[int] = set()
        """To be given back."""
        self.busy: set[str] = set()
        """The actions of those attempts."""
        self.started = False
        self.unread_since: datetime | None = None
        """The first minute that could not be judged, a helper being unreadable."""
        self.last_run: datetime | None = None
        self.last_look: datetime | None = None
        self.retries: dict[str, CALLBACK_TYPE] = {}
        self.timers: set[CALLBACK_TYPE] = set()
        self.write_retry: CALLBACK_TYPE | None = None
        self.missing_told: dict[str, str] = {}
        self.unsubscribe: list[CALLBACK_TYPE] = []

    # --- the file ----------------------------------------------------------------------------

    def _read(self) -> list[Waiting]:
        """In the executor. A damaged list is set aside and an empty one begins."""
        try:
            data = load_json(self.path, default=None)
            return [] if data is None else from_data(data)
        except Exception as err:  # whatever is wrong with it, cave_push must start
            aside = f"{self.path}.damaged-{int(dt_util.utcnow().timestamp())}"
            try:
                os.replace(self.path, aside)
                # Only the newest is kept: they hold messages' texts and go into every backup.
                for older in glob.glob(f"{glob.escape(self.path)}.damaged-*"):
                    if older != aside:
                        with suppress(OSError):
                            os.remove(older)
            except OSError:
                # It stays where it is and is never written over: nothing is taken, so nothing
                # is ever written.
                self.broken = True
                _LOGGER.warning(
                    "The list of waiting messages is damaged and cannot be set aside; every "
                    "message comes at once"
                )
                return []
            _LOGGER.warning(
                "The list of waiting messages is damaged (%s); it is set aside as %s",
                type(err).__name__,
                os.path.basename(aside),
            )
            return []

    def _save(self, data: dict[str, Any]) -> None:
        """In the executor. ``Store`` is not used: it hides a write that failed."""
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        save_json(self.path, data, private=True, atomic_writes=True)

    async def _write_now(self) -> bool:
        """Write the list as it is once the writes before are done. A task of its own, never
        cancelled with a caller: its thread goes on, and no other may begin beside it."""
        async with self.write_lock:
            data = to_data(list(self.entries.values()))
            try:
                await self.hass.async_add_executor_job(self._save, data)
            except Exception as err:  # the reason is all that is logged, never the list
                _LOGGER.debug("The list could not be written (%s)", type(err).__name__)
                return False
        if self.broken:
            self.broken = False
            _LOGGER.warning("The list of waiting messages can be written again")
        if self.write_retry is not None:
            self.write_retry()
            self.write_retry = None
        return True

    @callback
    def _changed(self) -> None:
        """Write a change that is not a taking."""
        self.hass.async_create_task(self._write_change(), f"{DOMAIN} list")

    async def _write_change(self) -> None:
        if await self._write_now():
            return
        if not self.broken:
            self.broken = True
            _LOGGER.error(
                "The list of waiting messages cannot be written; until it can, every message "
                "comes at once"
            )
        if self.write_retry is None:

            async def again(_now: datetime) -> None:
                self.write_retry = None
                await self._write_change()

            self.write_retry = async_call_later(
                self.hass, RETRY, HassJob(again, cancel_on_shutdown=True)
            )

    # --- start and stop ----------------------------------------------------------------------

    async def async_start(self) -> None:
        entries = await self.hass.async_add_executor_job(self._read)
        now = dt_util.utcnow()
        old = 0
        for entry in sorted(entries, key=lambda item: item.number):
            self.next_number = max(self.next_number, entry.number + 1)
            if expired(entry, now):
                old += 1
                self._log_old(entry)
                continue
            self.entries[entry.number] = entry
            # V5: the interface is empty after a restart; without these the message would
            # count as read, and no sender could withdraw it.
            if entry.notification_id:
                persistent_notification.async_create(
                    self.hass, entry.in_ui or entry.message, entry.title, entry.notification_id
                )
        if old:
            self._changed()
        # By the passing of time, not by a time of day: a clock set back would leave a time
        # pattern waiting until the clock is where it was.
        self.unsubscribe.append(
            async_track_time_interval(self.hass, self._tick, LOOK, cancel_on_shutdown=True)
        )
        self.unsubscribe.append(async_at_started(self.hass, self._on_started))

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self.unsubscribe.append(async_at_started(hass, self._on_started))
            return
        self.started = True
        self._tick(dt_util.now())

    @callback
    def stop(self) -> None:
        for cancel in [*self.unsubscribe, *self.retries.values(), *self.timers]:
            cancel()
        if self.write_retry is not None:
            self.write_retry()
        self.unsubscribe.clear()
        self.retries.clear()
        self.timers.clear()

    # --- what comes and what goes ------------------------------------------------------------

    async def arrived(
        self, call: ServiceCall, data: dict[str, Any], extra: dict[str, Any], tag: str
    ) -> bool:
        """A push on its way to the phone. It takes the place of what waits under its tag, or
        under its id with the same words (V4). True: it is not to be sent now."""
        notification_id = call.data["notification_id"]
        recipient = call.data["action"] if call.data["named"] else ""
        gone = [
            number
            for number, old in self.entries.items()
            if replaced(
                old,
                recipient,
                tag=tag,
                notification_id=notification_id,
                title=data.get("title"),
                message=data.get("message"),
            )
        ]
        for old_number in gone:
            del self.entries[old_number]
        number: int | None = None
        try:
            if not call.data["later"] or not self._may_wait(data, extra):
                return False
            if notification_id and notification_id not in self.pusher.notices:
                return True  # read, or withdrawn, while its copy was on the way (V4)
            if sum(old.recipient == recipient for old in self.entries.values()) >= MAX_WAITING:
                return False
            number = self.next_number
            self.next_number += 1
            self.entries[number] = Waiting(
                number=number,
                recipient=recipient,
                title=data["title"],
                message=data["message"],
                in_ui=self.pusher.notices.get(notification_id, ""),
                actions=tuple(dict(action) for action in extra.get("actions") or ()),
                tag=tag or f"cave_push_{uuid4().hex[:16]}",
                notification_id=notification_id,
                came=dt_util.utcnow(),
            )
            self.taking.add(number)
            if not await self._write_taken():
                _LOGGER.warning("A message could not be kept for the summary; it comes at once")
                self.entries.pop(number, None)
                return False
            gone = []  # written with it
            return True
        except Exception as err:  # whatever goes wrong, the message goes at once (V1)
            _LOGGER.warning("A message could not be held back (%s)", type(err).__name__)
            if number is not None:
                self.entries.pop(number, None)
            return False
        finally:
            if number is not None:
                self.taking.discard(number)
            if gone:
                self._changed()

    async def _write_taken(self) -> bool:
        """The write of a taking, given ``WRITE_LIMIT``: the copies behind it, urgent ones
        among them, wait for it. Until a write that took longer has ended, nothing is taken."""
        write = self.hass.async_create_task(self._write_now(), eager_start=True)
        try:
            async with asyncio.timeout(WRITE_LIMIT):
                return await asyncio.shield(write)
        except TimeoutError:
            self.slow += 1
            write.add_done_callback(self._written_late)
            return False

    @callback
    def _written_late(self, _write: asyncio.Task[bool]) -> None:
        """It holds the message that went at once: write the list again, without it."""
        self.slow -= 1
        self._changed()

    def _may_wait(self, data: dict[str, Any], extra: dict[str, Any]) -> bool:
        state = self.hass.states.get(HELPER_TIME)
        title, message = data.get("title"), data.get("message")
        return (
            not self.broken
            and not self.slow
            and state is not None
            and chosen_time(state.state) is not None
            and set(data) <= {"title", "message", "data"}
            and set(extra) <= {"actions", "tag"}
            and isinstance(title, str)
            and isinstance(message, str)
            and fits(title, message)
        )

    @callback
    def removed(self, notification_ids: set[str]) -> None:
        """Notifications left the interface: what waits under them counts as read (V4)."""
        gone = [n for n, e in self.entries.items() if e.notification_id in notification_ids]
        for number in gone:
            del self.entries[number]
        if gone:
            self._changed()

    def _log_old(self, entry: Waiting) -> None:
        _LOGGER.warning("A waiting message older than 7 days is left out (number %d)", entry.number)

    @callback
    def _leave_out(self) -> None:
        """Before a summary: what is too old, and what has no notification any more (V4)."""
        now = dt_util.utcnow()
        gone = []
        for number, entry in self.entries.items():
            if number in self.taking or number in self.sending:
                continue
            if expired(entry, now):
                self._log_old(entry)
                gone.append(number)
            elif entry.notification_id and entry.notification_id not in self.pusher.notices:
                gone.append(number)
        for number in gone:
            del self.entries[number]
        if gone:
            self._changed()

    def _ready(self) -> list[Waiting]:
        """What may be sent or given back now, in the order it came."""
        return [
            entry
            for number, entry in sorted(self.entries.items())
            if number not in self.taking
            and number not in self.sending
            and number not in self.returning
        ]

    @callback
    def _give_back(self, entries: list[Waiting]) -> None:
        """Send each the way every message goes (V8)."""
        if not entries:
            return
        self.returning.update(entry.number for entry in entries)
        self._return_some()

    @callback
    def _return_some(self) -> None:
        """The event is fired before the list is written: a stop between the two sends a message
        twice and loses none."""
        self.returning &= set(self.entries)
        if not self.returning:
            return
        automation = er.async_get(self.hass).async_get_entity_id(
            "automation", "automation", COPY_AUTOMATION_ID
        )
        copies = None if automation is None else self.hass.states.get(automation)
        if copies is None or copies.state != "on" or copies.attributes.get("current"):
            return
        for number in sorted(self.returning)[:GIVE_BACK_AT_ONCE]:
            self.returning.discard(number)
            entry = self.entries.pop(number)
            self.hass.bus.async_fire(
                COPY_EVENT,
                {
                    "title": entry.title,
                    "message": entry.message,
                    "actions": [dict(action) for action in entry.actions],
                    "tag": entry.tag,
                    "notification_id": entry.notification_id,
                    "tv": False,
                    "notify_service": entry.recipient,
                },
            )
        self._changed()

    # --- when --------------------------------------------------------------------------------

    @callback
    def _tick(self, now: datetime) -> None:
        """Twice a minute: is it the chosen one (V6, V7)?"""
        if not self.started:
            return
        self._return_some()
        minute = dt_util.as_local(now).replace(second=0, microsecond=0)
        looked, self.last_look = self.last_look, minute
        if not self.entries:
            self.unread_since = None
            return
        if looked is not None and timedelta(minutes=1) < minute - looked <= GAP:
            self.unread_since = self.unread_since or looked + timedelta(minutes=1)
        state = self.hass.states.get(HELPER_TIME)
        if state is None or state.state == STATE_UNAVAILABLE:
            self.unread_since = self.unread_since or minute
            return
        at = chosen_time(state.state)
        since, self.unread_since = self.unread_since or minute, None
        if at is None:
            self._leave_out()
            self._give_back(self._ready())
            return
        chosen = minute.replace(hour=at.hour, minute=at.minute)
        if since <= chosen <= minute and minute.time() <= LAST and chosen != self.last_run:
            if self._run():
                self.last_run = chosen
            else:
                self.unread_since = chosen

    def _phone(self) -> tuple[bool, str | None]:
        """Whether the helper that names the phone can be read, and the phone it names."""
        state = self.hass.states.get(HELPER_PHONE)
        if state is None or state.state == STATE_UNAVAILABLE:
            return False, None
        return True, phone_action(state.state)

    @callback
    def _run(self, only: set[str] | None = None) -> bool:
        """Begin the summaries, of all or ``only`` these actions. False: not yet, the helper
        that names the phone cannot be read."""
        self._leave_out()
        readable, phone = self._phone()
        ready = self._ready()
        if not readable and any(not entry.recipient for entry in ready):
            return False
        if readable and phone is None:
            self._give_back([entry for entry in ready if not entry.recipient])
        actions = dict.fromkeys(
            action for entry in ready if (action := entry.recipient or phone) is not None
        )
        for action in actions:
            if action not in self.busy and (only is None or action in only):
                self._begin(action, phone)
        return True

    @callback
    def _begin(self, action: str, phone: str | None) -> None:
        entries = [e for e in self._ready() if (e.recipient or phone) == action]
        if not entries:
            return
        if (cancel := self.retries.pop(action, None)) is not None:
            cancel()
        try:
            if len(entries) == 1:
                data, numbers = entries[0].push(), [entries[0].number]
                notification_id = entries[0].notification_id
            else:
                data, numbers = summary(entries, current(self.hass), dt_util.now().date())
                notification_id = ""
        except Exception as err:  # V15
            _LOGGER.warning("The daily summary could not be made (%s)", type(err).__name__)
            self._give_back(entries)
            return
        helper = any(not entry.recipient for entry in entries)
        service = action.removeprefix("notify.")
        if not self.hass.services.has_service("notify", service):
            today = dt_util.now().date().isoformat()
            if self.missing_told.get(action) != today:
                self.missing_told[action] = today
                _LOGGER.warning(
                    "A phone's notify action does not exist; its messages wait (%d)", len(entries)
                )
            self._try_again(action, helper)
            return
        attempt = _Attempt(action, frozenset(numbers), helper)
        self.busy.add(action)
        self.sending |= attempt.numbers
        self.hass.async_create_task(
            self._send(attempt, service, data, notification_id), f"{DOMAIN} summary"
        )

    async def _send(
        self, attempt: _Attempt, service: str, data: dict[str, Any], notification_id: str
    ) -> None:
        def heard() -> None:
            attempt.failed = True

        await self.pusher.deliver(service, data, notification_id, heard)

        @callback
        def settle(_now: datetime) -> None:
            self.timers.discard(cancel)
            self._settle(attempt)

        cancel = async_call_later(self.hass, SETTLE, HassJob(settle, cancel_on_shutdown=True))
        self.timers.add(cancel)

    @callback
    def _settle(self, attempt: _Attempt) -> None:
        """The minute is over (V13)."""
        self.busy.discard(attempt.action)
        self.sending -= attempt.numbers
        if attempt.failed:
            _LOGGER.warning("A daily summary could not be delivered; it is kept")
            self._try_again(attempt.action, attempt.helper)
            return
        arrived = [number for number in attempt.numbers if number in self.entries]
        for number in arrived:
            del self.entries[number]
        if arrived:
            self._changed()

    @callback
    def _try_again(self, action: str, helper: bool, after: int = RETRY) -> None:
        """In an hour, while that is still a time of day for it; else at the next day's."""
        due = dt_util.now() + timedelta(seconds=after)
        if due.date() != dt_util.now().date() or due.time() > time(LAST.hour, LAST.minute, 59):
            return

        @callback
        def again(_now: datetime) -> None:
            self.retries.pop(action, None)
            now = dt_util.now().time()
            if not FIRST <= now.replace(second=0, microsecond=0) <= LAST:
                return
            state = self.hass.states.get(HELPER_TIME)
            at = None if state is None else chosen_time(state.state)
            if at is not None and at > dt_util.now().time():
                return  # moved to later today: it comes then (V7)
            phone = self._phone()[1]
            targets = {action} | ({phone} if helper and phone is not None else set())
            if not self._run(targets):
                self._try_again(action, helper, 60)

        if (cancel := self.retries.pop(action, None)) is not None:
            cancel()
        self.retries[action] = async_call_later(
            self.hass, after, HassJob(again, cancel_on_shutdown=True)
        )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    pusher = _Pusher(hass)
    pusher.collector = collector = _Collector(hass, pusher)
    watch = _Watch()
    logger = logging.getLogger(PUSH_LOGGER)
    logger.addHandler(watch)
    # From now on, so that a removal is seen also while its message still waits to be sent.
    # Never unsubscribed: send() keeps working while Home Assistant stops, and a notification it
    # did not hear of would count as read, and one dismissed then would stay in the list.
    persistent_notification.async_register_callback(hass, pusher.notices_changed)
    await collector.async_start()

    @callback
    def _stop(_event: Event) -> None:
        if not hass.is_stopping:  # the event alone is no stop
            return
        logger.removeHandler(watch)
        collector.stop()
        pusher.stop()

    hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _stop)
    hass.services.async_register(DOMAIN, SERVICE_SEND, pusher.send, schema=SEND_SCHEMA)
    hass.states.async_set(READY, "on", {"later": True})
    return True
