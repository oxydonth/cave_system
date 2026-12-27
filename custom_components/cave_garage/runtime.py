"""The garage door in Home Assistant: what the rules of ``logic.py`` hear, and what they do.

The runtime follows the Shelly's relay and contact, the arrival entity, its conditions and the
phones, feeds every change into ``GarageLogic``, and carries out what it answers: the relay's
on (the impulse) and off through ``switch.turn_on`` and ``switch.turn_off``, the notifications
through ``script.cave_notify`` (concept sections 4.5 and 6) or, while that script does not
exist, a persistent notification, and the storage of what has to outlast a restart.

Nothing is carried out before Home Assistant has finished starting, and then not for one travel
time (G6). A reload of the integration is a start too.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STOP,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_state_report_event,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import storage
from .const import (
    APPLIED_FILE_PARTS,
    DOMAIN,
    NOTIFICATION_TITLE,
    NOTIFY_SCRIPT,
    STATE_STORAGE_KEY,
    SWITCH_STORAGE_KEY,
)
from .kinds import accurate, presence, refused_kind
from .language import SETTING, current, written
from .logic import (
    Action,
    Contact,
    Dismiss,
    GarageLogic,
    Impulse,
    Kind,
    Notify,
    Presence,
    Refusal,
    Relay,
    RelayOff,
    Save,
    Stored,
)
from .schema import ConfigError, GarageConfig, load_file
from .texts import say

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
# How long an impulse waits for the save of its check before it goes out all the same: the
# impulse must leave no later than a moment after it was decided (G1, G2), whatever the disk does.
SAVE_WAIT_BEFORE_IMPULSE: Final = 1.0
ISSUE_KIND_PREFIX: Final = "refused_kind_"

type CaveGarageConfigEntry = ConfigEntry[GarageRuntime | None]


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of garage.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class FileResult:
    """The outcome of reading the applied copy."""

    config: GarageConfig | None
    missing: bool = False
    errors: tuple[str, ...] = ()


def read_applied_file(path: Path) -> FileResult:
    """Read and validate the applied copy. Blocking: run it in the executor. Never raises."""
    try:
        if not path.is_file():
            return FileResult(None, missing=True)
        return FileResult(load_file(path))
    except ConfigError as err:
        return FileResult(None, errors=tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.exception("Reading %s failed", path)
        return FileResult(None, errors=(f"The file {path} cannot be read: {err!r}.",))


def _local_time(seconds: float) -> str:
    return dt_util.as_local(datetime.fromtimestamp(seconds, tz=UTC)).strftime("%H:%M:%S")


def _available(state: State | None) -> bool:
    return state is not None and state.state != STATE_UNAVAILABLE


def storage_path(hass: HomeAssistant, key: str) -> Path:
    """A file of this integration in Home Assistant's ``.storage`` directory."""
    return Path(hass.config.path(".storage", key))


def load_stored(path: Path) -> tuple[Stored, bool]:
    """What outlasts a restart (blocking), and whether the file could not be read. A damaged
    file, or one of another version, is a standing problem: what it held cannot be known, so a
    person looks at the door before it moves again (G2)."""
    loaded = storage.read(path)
    if not loaded.damaged:
        try:
            return Stored.from_dict(loaded.data), False
        except Exception:  # read as a damaged file
            _LOGGER.exception("The garage door's stored state %s cannot be used", path)
    _LOGGER.error("The garage door's stored state %s cannot be read", path)
    return Stored(problem=(say("state_unreadable"),)), True


def load_switch(path: Path) -> tuple[bool, bool]:
    """The stored value of arrival opening (blocking): off unless the file says on (13.4); and
    whether the file could not be read."""
    loaded = storage.read(path)
    if loaded.damaged:
        _LOGGER.warning("The stored switch for arrival opening cannot be read; it is off")
        return False, True
    return isinstance(loaded.data, dict) and loaded.data.get("on") is True, False


class ImpulseDroppedError(Exception):
    """An impulse that was decided but not sent: a problem arose before it went out."""


class GarageRuntime:
    """The garage door's controller for one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: GarageConfig,
        stored: Stored,
        arrival_opening: bool,
    ) -> None:
        """Keep the configuration; ``async_start`` starts following the entities."""
        self.hass = hass
        self.config = config
        self._state_path = storage_path(hass, STATE_STORAGE_KEY)
        self._switch_path = storage_path(hass, SWITCH_STORAGE_KEY)
        # One save at a time, each writing the state as it is when it writes (G2).
        self._save_lock = asyncio.Lock()
        self.logic = GarageLogic(
            config,
            self._now(),
            stored,
            arrival_opening=arrival_opening and config.arrival is not None,
            format_time=_local_time,
        )
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._issues: set[str] = set()
        self._stopped = False

    # --- life cycle ---------------------------------------------------------------------------

    @staticmethod
    def _now() -> float:
        return dt_util.utcnow().timestamp()

    @callback
    def async_start(self) -> None:
        """Follow the entities; act once Home Assistant has started."""
        config = self.config
        hass = self.hass
        self._apply(self.logic.start())
        watched = [config.relay, config.contact, *config.phones]
        if config.arrival is not None:
            watched += [config.arrival.entity, *config.arrival.conditions]
        self._unsubs.append(async_track_state_change_event(hass, watched, self._on_change))
        if config.arrival is not None:
            self._unsubs.append(
                async_track_state_report_event(
                    hass, list(config.arrival.conditions), self._on_report
                )
            )
        now = self._now()
        self._feed(config.relay, hass.states.get(config.relay), now, live=False)
        self._feed(config.contact, hass.states.get(config.contact), now, live=False)
        for entity in self._presence_entities():
            self._feed(entity, hass.states.get(entity), now, live=False)
        if config.arrival is not None:
            for entity in config.arrival.conditions:
                self._feed(entity, hass.states.get(entity), now, live=False)
        self._unsubs.append(async_at_started(hass, self._on_started))
        # The problem sensor's messages are written in the setting's language.
        self._unsubs.append(async_track_state_change_event(hass, [SETTING], self._on_language))
        self._unsubs.append(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._on_stop))
        self._changed()

    async def async_stop(self) -> None:
        """Stop following; what has to be kept is stored at every change already. An impulse's
        off that is still to come is sent first: the stop would cancel its timer (G7)."""
        await self._off_before_stopping()
        self._stopped = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        for issue in self._issues:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        self._issues.clear()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something an entity shows may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    # --- what is heard ------------------------------------------------------------------------

    async def _on_stop(self, _event: Event[Any]) -> None:
        if self.hass.is_stopping:  # the event alone is no stop
            await self._off_before_stopping()

    async def _off_before_stopping(self) -> None:
        if not self._stopped and self.logic.off_due:
            _LOGGER.info("Home Assistant or the integration stops within an impulse: its off now")
            await self._relay_off()

    async def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it (G6)
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        self._apply(self.logic.home_assistant_started(self._now()))

    @callback
    def _on_language(self, _event: Event[Any]) -> None:
        self._changed()

    @callback
    def _on_change(self, event: Event[Any]) -> None:
        entity = event.data["entity_id"]
        self._feed(entity, event.data.get("new_state"), self._now(), live=True)
        self._changed()

    @callback
    def _on_report(self, event: Event[Any]) -> None:
        entity = event.data["entity_id"]
        self._feed(entity, self.hass.states.get(entity), self._now(), live=True)
        self._changed()

    def _presence_entities(self) -> list[str]:
        entities = list(self.config.phones)
        if self.config.arrival is not None and self.config.arrival.entity not in entities:
            entities.append(self.config.arrival.entity)
        return entities

    def _feed(self, entity: str, state: State | None, now: float, *, live: bool) -> None:
        config = self.config
        logic = self.logic
        if entity == config.relay:
            relay = Relay.UNKNOWN
            if state is not None and state.state in (STATE_ON, "off"):
                relay = Relay.ON if state.state == STATE_ON else Relay.OFF
            self._apply(logic.relay_update(now, relay, available=_available(state)))
            return
        if entity == config.contact:
            contact = Contact.UNKNOWN
            if state is not None and state.state in (STATE_ON, "off"):
                # The input is on while the contact's circuit is closed: the door is closed.
                contact = Contact.CLOSED if state.state == STATE_ON else Contact.NOT_CLOSED
            self._apply(logic.contact_update(now, contact, available=_available(state)))
            return
        arrival = config.arrival
        if entity in config.phones or (arrival is not None and entity == arrival.entity):
            why = refused_kind(self.hass, entity, config.light_barrier)
            self._issue(entity, why)
            here = presence(state)
            if entity in config.phones:
                self._apply(logic.phone_update(entity, here is Presence.HOME and why is None))
            if arrival is not None and entity == arrival.entity:
                usable = why is None and (
                    not config.light_barrier or accurate(state, arrival.max_accuracy)
                )
                self._apply(logic.arrival_update(now, here, usable=usable, live=live))
        if arrival is not None and entity in arrival.conditions:
            # Reported is when Home Assistant last received it, changed or not.
            on: bool | None = None
            reported = now
            if state is not None:
                reported = state.last_reported.timestamp()
                if state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                    on = state.state == STATE_ON
            self._apply(logic.condition_update(entity, on, reported))

    def _issue(self, entity: str, why: str | None) -> None:
        issue = f"{ISSUE_KIND_PREFIX}{entity}"
        if why is None:
            if issue in self._issues:
                self._issues.discard(issue)
                ir.async_delete_issue(self.hass, DOMAIN, issue)
            return
        if issue not in self._issues:
            _LOGGER.warning("%s; it does not count as at home", why)
        self._issues.add(issue)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="refused_kind",
            translation_placeholders={"entity": entity, "reason": why},
        )

    # --- what a person does -------------------------------------------------------------------

    async def async_command(self, kind: Kind) -> None:
        """Open or close by a person's command; a refusal fails the call with its reason."""
        try:
            actions = self.logic.command(self._now(), kind)
        except Refusal as refusal:
            # What was due before the command was judged (a check's problem) is carried out.
            self._apply(refusal.actions)
            _LOGGER.info("Command to %s refused: %s", kind, refusal.message)
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key=f"refused_{refusal.key}",
                translation_placeholders=self._placeholders(refusal),
            ) from None
        # The relay's off and the check are due from now, whatever the call below takes.
        self._reschedule()
        self._changed()
        error = await self._carry_out(actions)
        if isinstance(error, ImpulseDroppedError):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="impulse_dropped")
        if error is not None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="impulse_failed",
                translation_placeholders={"error": str(error) or type(error).__name__},
            )

    def _placeholders(self, refusal: Refusal) -> dict[str, str]:
        """A refusal's placeholders, the problem it quotes in the setting's language."""
        if "messages" not in refusal.placeholders:
            return refusal.placeholders
        language = current(self.hass)
        messages = " ".join(written(item, language) for item in self.logic.problem)
        return {**refusal.placeholders, "messages": messages}

    async def async_set_arrival_opening(self, on: bool) -> None:
        """Switch arrival opening on or off; stored before it takes effect (13.4)."""
        if on and self.config.arrival is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_arrival")
        hass = self.hass
        if not on:
            # Off at once, the safe side; then stored, or the file removed, which reads as off.
            self._apply(self.logic.set_arrival_opening(False))
            try:
                await hass.async_add_executor_job(
                    storage.write, self._switch_path, SWITCH_STORAGE_KEY, {"on": False}
                )
            except OSError:
                try:
                    await hass.async_add_executor_job(storage.remove, self._switch_path)
                except OSError as err:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="switch_not_stored",
                        translation_placeholders={"error": str(err)},
                    ) from err
            return
        try:
            await hass.async_add_executor_job(
                storage.write, self._switch_path, SWITCH_STORAGE_KEY, {"on": True}
            )
        except OSError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="switch_not_stored",
                translation_placeholders={"error": str(err)},
            ) from err
        self._apply(self.logic.set_arrival_opening(True))

    @callback
    def clear_problem(self) -> None:
        """A person looked at the door and clears the problem (G2)."""
        self._apply(self.logic.clear_problem(self._now()))

    # --- what is done -------------------------------------------------------------------------

    @callback
    def _apply(self, actions: list[Action]) -> None:
        """Carry out actions that need not be waited for, and keep the timer and the entities
        up to date."""
        if self._stopped:
            return
        if actions:
            self.hass.async_create_task(self._carry_out(actions), f"{DOMAIN} actions")
        self._reschedule()
        self._changed()

    async def _carry_out(self, actions: list[Action]) -> Exception | None:
        """Carry out actions in order; returns the error of an impulse that failed."""
        failed: Exception | None = None
        for index, action in enumerate(actions):
            following = actions[index + 1] if index + 1 < len(actions) else None
            if isinstance(action, Save) and isinstance(following, Impulse):
                # The save of the impulse's check gets a moment's head start, no more: a disk
                # that hangs must not hold the impulse back (G2).
                save = self.hass.async_create_task(self._save(), f"{DOMAIN} save")
                try:
                    await asyncio.wait_for(asyncio.shield(save), SAVE_WAIT_BEFORE_IMPULSE)
                except TimeoutError:
                    _LOGGER.warning(
                        "The garage door's state was not stored within %s s; the impulse goes "
                        "out all the same",
                        SAVE_WAIT_BEFORE_IMPULSE,
                    )
            elif isinstance(action, Impulse):
                if not self.logic.impulse_still_allowed():
                    # A problem arose while the impulse waited: it is not sent (G2), and
                    # counts as sent for G1.
                    _LOGGER.warning(
                        "The impulse to %s the garage door was not sent: a problem arose before "
                        "it went out",
                        action.kind,
                    )
                    self._apply(self.logic.impulse_dropped(self._now()))
                    failed = ImpulseDroppedError()
                    continue
                failed = await self._impulse(action)
            elif isinstance(action, RelayOff):
                await self._relay_off()
            elif isinstance(action, Notify):
                await self._notify(action)
            elif isinstance(action, Dismiss):
                await self.hass.services.async_call(
                    "persistent_notification",
                    "dismiss",
                    {"notification_id": f"{DOMAIN}_{action.key}"},
                )
            elif isinstance(action, Save):
                await self._save()
        self._reschedule()
        self._changed()
        return failed

    async def _impulse(self, impulse: Impulse) -> Exception | None:
        _LOGGER.info("Impulse to %s the garage door, by %s", impulse.kind, impulse.by)
        try:
            await self.hass.services.async_call(
                "switch", "turn_on", {"entity_id": self.config.relay}, blocking=True
            )
        except Exception as err:  # the impulse counts as sent all the same (G1)
            _LOGGER.warning(
                "The impulse to %s the garage door was not confirmed (%s); it counts as sent",
                impulse.kind,
                err,
            )
            self._apply(self.logic.impulse_failed(self._now()))
            return err
        return None

    async def _save(self) -> None:
        """Write the state as it is when this save gets its turn: saves never overtake each
        other, so a slow first write cannot put back an older state (G2)."""
        async with self._save_lock:
            try:
                await self.hass.async_add_executor_job(
                    storage.write,
                    self._state_path,
                    STATE_STORAGE_KEY,
                    self.logic.stored().to_dict(),
                )
            except OSError as err:
                _LOGGER.error(
                    "The garage door's state cannot be stored in %s (%s): a standing problem "
                    "or a pending check would not outlast a restart",
                    self._state_path,
                    err,
                )
                failed = True
            else:
                failed = False
        if failed:
            # A standing problem of its own, so that a person looks (G2).
            self._apply(self.logic.storage_failed(self._now()))

    async def _relay_off(self) -> None:
        try:
            await self.hass.services.async_call(
                "switch", "turn_off", {"entity_id": self.config.relay}, blocking=True
            )
        except Exception as err:  # the Shelly's own auto-off is the first line (G7)
            _LOGGER.warning("Switching the garage door's relay off failed: %s", err)

    async def _notify(self, notify: Notify) -> None:
        notification_id = f"{DOMAIN}_{notify.key}"
        language = current(self.hass)
        data = {
            "title": written(NOTIFICATION_TITLE, language),
            "message": written(notify.message, language),
            "notification_id": notification_id,
        }
        try:
            if self.hass.services.has_service("script", NOTIFY_SCRIPT):
                await self.hass.services.async_call(
                    "script", NOTIFY_SCRIPT, {**data, "copy": notify.copy}, blocking=True
                )
                return
        except Exception as err:  # a notification never stops what follows it
            _LOGGER.warning("script.%s failed (%s); notifying in the UI only", NOTIFY_SCRIPT, err)
        await self.hass.services.async_call("persistent_notification", "create", data)

    # --- time and listeners -------------------------------------------------------------------

    @callback
    def _reschedule(self) -> None:
        if self._stopped:
            return
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        wakeup = self.logic.next_wakeup(self._now())
        if wakeup is not None:
            self._unsub_timer = async_track_point_in_utc_time(
                self.hass, self._on_timer, datetime.fromtimestamp(wakeup, tz=UTC)
            )

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        self._apply(self.logic.tick(self._now()))

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()
