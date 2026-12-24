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
not repeated. What waits is held in memory: a restart of Home Assistant drops it.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Final, override
from uuid import uuid4

import probatio as vol
from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HassJob, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.typing import ConfigType

DOMAIN: Final = "cave_push"
SERVICE_SEND: Final = "send"
READY: Final = "cave_push.ready"
"""A state the automation of the notifications package reads: without it, it calls the phone
app's action itself, as before this integration."""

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
    }
)

_LOGGER = logging.getLogger(__name__)

# Set for the length of one attempt, and copied by asyncio into whatever that attempt starts,
# the app's local push among it, whose fallback to the push service runs seconds later.
_FAILED: ContextVar[Callable[[], None] | None] = ContextVar("cave_push_failed", default=None)


class _Watch(logging.Handler):
    """Sees the phone app integration log an error during an attempt."""

    @override
    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno >= logging.ERROR and (failed := _FAILED.get()) is not None:
            failed()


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
        self.notices: set[str] = set()
        """The ids of the persistent notifications there are now."""

    @callback
    def notices_changed(
        self,
        change: persistent_notification.UpdateType,
        notifications: dict[str, persistent_notification.Notification],
    ) -> None:
        if change is not persistent_notification.UpdateType.REMOVED:
            self.notices.update(notifications)
            return
        self.notices.difference_update(notifications)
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
            token = _FAILED.set(failed)
            push.sending = True
            try:
                await self.hass.services.async_call("notify", push.service, push.data, True)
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


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    pusher = _Pusher(hass)
    watch = _Watch()
    logger = logging.getLogger(PUSH_LOGGER)
    logger.addHandler(watch)
    # From now on, so that a removal is seen also while its message still waits to be sent.
    unsubscribe = persistent_notification.async_register_callback(hass, pusher.notices_changed)

    @callback
    def _stop(_event: Event) -> None:
        logger.removeHandler(watch)
        unsubscribe()
        pusher.stop()

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _stop)
    hass.services.async_register(DOMAIN, SERVICE_SEND, pusher.send, schema=SEND_SCHEMA)
    hass.states.async_set(READY, "on")
    return True
