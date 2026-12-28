"""Reads the server's files, writes the requests, and keeps what the two entities show.

The files are read every 30 seconds, every 5 while something is under way, on a timer of the
integration's own: Home Assistant does not poll the entities. Every decision is in ``model.py``;
this module does the reading and writing around it, the waits, and the repair issue.

Refusals are ``ServiceValidationError`` with a message in English and German
(``translations/``): an action that is refused through the REST API then answers 400 without an
error in Home Assistant's log, which the end-to-end test of the demo reads.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HassJob, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import model
from .const import (
    BUSY_READ_INTERVAL,
    CHECK_TAKE_WAIT,
    DOMAIN,
    ISSUE_NOT_SET_UP,
    PATH_UNIT,
    READ_INTERVAL,
    TAKE_POLL,
    TAKE_TIMEOUT,
)

_LOGGER = logging.getLogger(__package__)

type CaveUpdateConfigEntry = ConfigEntry[UpdateRuntime]

_UNSET: Any = object()


def refusal(key: str, **placeholders: str) -> ServiceValidationError:
    """A refusal in the words of ``translations/*.json``, ``exceptions.<key>``."""
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


class UpdateRuntime:
    """What the two files say, what this integration remembers, and the requests it writes."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, status_dir: Path, request_dir: Path
    ) -> None:
        """Nothing is read yet: ``async_start`` reads."""
        self.hass = hass
        self.entry = entry
        self.status_dir = status_dir
        self.request_dir = request_dir
        self.files = model.Files()
        self.memory = model.Memory()
        self._listeners: list[Callable[[], None]] = []
        self._write_lock = asyncio.Lock()
        self._read_lock = asyncio.Lock()
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._repair: Any = _UNSET
        self._stopped = False

    @staticmethod
    def now() -> datetime:
        return dt_util.utcnow()

    # --- life cycle ---------------------------------------------------------------------------

    async def async_start(self) -> None:
        """Remove a request left behind for more than 10 minutes, then read the files."""
        if await self.hass.async_add_executor_job(
            model.remove_old_request, self.request_dir, self.now()
        ):
            _LOGGER.info("Removed a request older than 10 minutes, which the server would refuse")
        await self.async_refresh()

    @callback
    def async_stop(self) -> None:
        """Stop reading; the repair issue goes with the integration."""
        self._stopped = True
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_NOT_SET_UP)

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever what the entities show may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    # --- reading ------------------------------------------------------------------------------

    async def async_refresh(self) -> model.Files:
        """Read the files now, show what they say, and plan the next reading."""
        async with self._read_lock:
            try:
                files = await self.hass.async_add_executor_job(
                    model.read_files, self.status_dir, self.request_dir
                )
                self.files = files
                model.remember(files, self.memory, self.now())
                self._update_repair()
                self._changed()
            finally:
                self._schedule()
        return files

    @callback
    def _schedule(self) -> None:
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        if self._stopped:
            return
        busy = model.busy(self.files, self.memory, self.now())
        delay = BUSY_READ_INTERVAL if busy else READ_INTERVAL
        self._unsub_timer = async_call_later(
            self.hass,
            delay,
            HassJob(self._on_timer, f"{DOMAIN} read the files", cancel_on_shutdown=True),
        )

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        self.entry.async_create_background_task(
            self.hass, self._read_on_timer(), f"{DOMAIN} read the files"
        )

    async def _read_on_timer(self) -> None:
        try:
            await self.async_refresh()
        except Exception:
            _LOGGER.exception("The update's files could not be read")

    @callback
    def _update_repair(self) -> None:
        """The repair issue while the button is not set up (concept 4.6); unchanged while the
        release file cannot be read, because then nothing is known. Repairs are read as
        Markdown, so the server's names are escaped."""
        wanted = model.needs_repair(self.files)
        if wanted is None:
            return
        reason = model.not_set_up_reason(self.files, model.plain) if wanted else None
        if reason == self._repair:
            return
        self._repair = reason
        if reason is None:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_NOT_SET_UP)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_NOT_SET_UP,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_NOT_SET_UP,
            translation_placeholders={"reason": reason, "command": model.SET_UP_COMMAND},
        )

    # --- what the entities show ----------------------------------------------------------------

    @property
    def available(self) -> bool:
        return self.files.problem is None

    def summary(self) -> str | None:
        return model.summary(self.files, self.memory, self.now(), dt_util.as_local)

    # --- the requests -------------------------------------------------------------------------

    @staticmethod
    def _refuse_unless_set_up(files: model.Files) -> model.Release:
        """The release file of a server that can take a request; a refusal otherwise."""
        if files.problem is not None:
            raise refusal("unreadable", problem=files.problem)
        reason = model.not_set_up_reason(files)
        if reason is not None:
            raise refusal("not_set_up", reason=reason, command=model.SET_UP_COMMAND)
        if files.release is None or not model.set_up(files):
            raise refusal("no_systemd")
        return files.release

    async def _write(self, request: dict[str, Any]) -> bool:
        try:
            return await self.hass.async_add_executor_job(
                model.write_request, self.request_dir, request
            )
        except OSError as error:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="write_failed",
                translation_placeholders={"error": error.strerror or str(error)},
            ) from error

    async def async_install(self, user: str | None) -> None:
        """Install (concept 4.6): write the request for the release shown and wait up to 60
        seconds until the last request names it, longer while the server runs a check; withdraw
        it if the server did not take it."""
        shown = self.files.release.latest if self.files.release is not None else None
        async with self._write_lock:
            files = await self.async_refresh()
            now = self.now()
            release = self._refuse_unless_set_up(files)
            if model.update_running(files, self.memory, now):
                raise refusal("update_running")
            if files.waiting_id is not None:
                raise refusal("request_waits")
            if release.latest is None or release.latest == release.installed:
                raise refusal("nothing_newer")
            request = model.new_request("install", shown or release.latest, user, now)
            if not await self._write(request):
                raise refusal("request_waits")
            ident = str(request["id"])
            self.memory.pending_install = ident
            _LOGGER.info("Asked the server to install %s (request %s)", request["release"], ident)
        self._changed()
        self._schedule()
        try:
            await self._await_install(ident)
        finally:
            self.memory.pending_install = None
            self._changed()
            self._schedule()

    async def _await_install(self, ident: str) -> None:
        last = await self._await_answer(ident)
        if last is None:
            async with self._write_lock:
                withdrawn = await self.hass.async_add_executor_job(
                    model.withdraw, self.request_dir, ident
                )
            if withdrawn:
                self.memory.not_taken["install"] = self.now()
                _LOGGER.warning(
                    "The server did not take the install request %s within %g seconds; it is "
                    "withdrawn and nothing will be installed",
                    ident,
                    TAKE_TIMEOUT,
                )
                raise refusal("not_taken", path_unit=PATH_UNIT, command=model.SET_UP_COMMAND)
            # Gone already: the server took it in the last moment. Wait once more for its answer.
            last = await self._await_answer(ident)
            if last is None:
                raise refusal("no_answer")
        if last.outcome == "refused":
            raise refusal("refused", message=last.message or "no reason given")

    async def _await_answer(self, ident: str) -> model.LastRequest | None:
        """Wait up to ``TAKE_TIMEOUT`` seconds for the last request to name ``ident``. A look
        while the server runs a check does not count, for up to ``CHECK_TAKE_WAIT`` seconds: the
        request service takes the next request only once the check has ended."""
        left = max(1, math.ceil(TAKE_TIMEOUT / TAKE_POLL))
        during_check = math.ceil(CHECK_TAKE_WAIT / TAKE_POLL)
        while left > 0:
            await asyncio.sleep(TAKE_POLL)
            files = await self.async_refresh()
            last = files.last
            if last is not None and last.id == ident:
                return last
            if during_check > 0 and model.check_under_way(files, self.memory, self.now()):
                during_check -= 1
            else:
                left -= 1
        return None

    async def async_check(self, user: str | None) -> None:
        """Ask for a check (concept 4.6): refused while the button is not set up, a request
        waits or within the minute; skipped, silently, while an update runs."""
        async with self._write_lock:
            files = await self.async_refresh()
            now = self.now()
            self._refuse_unless_set_up(files)
            if model.update_running(files, self.memory, now):
                _LOGGER.debug("No check while an update runs: its end writes the release file")
                return
            if files.waiting_id is not None:
                raise refusal("request_waits")
            allowed = model.next_check(files, self.memory)
            if allowed is not None and now < allowed:
                raise refusal("too_soon", time=dt_util.as_local(allowed).strftime("%H:%M:%S"))
            request = model.new_request("check", None, user, now)
            if not await self._write(request):
                raise refusal("request_waits")
            ident = str(request["id"])
            self.memory.pending_check = ident
            self.memory.check_written = now
            _LOGGER.info("Asked the server to check for a new release (request %s)", ident)
        self._changed()
        self._schedule()
        self.entry.async_create_background_task(
            self.hass, self._withdraw_check_unless_taken(ident), f"{DOMAIN} check {ident}"
        )

    async def async_check_quietly(self) -> None:
        """The check of ``homeassistant.update_entity``, which never raises (point a): a refusal
        is logged at debug level, a failure to write as a warning."""
        try:
            await self.async_check(None)
        except ServiceValidationError as error:
            _LOGGER.debug("No check: %s", error)
        except HomeAssistantError as error:
            _LOGGER.warning("No check: %s", error)

    async def _withdraw_check_unless_taken(self, ident: str) -> None:
        """A check request that the server has not taken within the same 60 seconds as an
        Install's is withdrawn, so that it never keeps Install refused."""
        for _ in range(max(1, math.ceil(TAKE_TIMEOUT / TAKE_POLL))):
            await asyncio.sleep(TAKE_POLL)
            waiting = await self.hass.async_add_executor_job(
                model.waiting_request, self.request_dir
            )
            if waiting != ident:
                return
        async with self._write_lock:
            withdrawn = await self.hass.async_add_executor_job(
                model.withdraw, self.request_dir, ident
            )
        if not withdrawn:
            return
        _LOGGER.warning(
            "The server did not take the check request %s within %g seconds; it is withdrawn",
            ident,
            TAKE_TIMEOUT,
        )
        self.memory.not_taken["check"] = self.now()
        if self.memory.pending_check == ident:
            self.memory.pending_check = None
        await self.async_refresh()
