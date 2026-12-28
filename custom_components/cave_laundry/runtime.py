"""The laundry in Home Assistant: what the rules of ``logic.py`` hear, and what they do.

The runtime follows each machine's power sensor, energy sensor and switch, feeds every change
into its ``MachineLogic``, and carries out what it answers: the notifications through
``script.cave_notify`` (concept sections 4.5 and 6) or, while that script does not exist, a
persistent notification, their removal from the recipients' phones through
``script.cave_notify_clear``, and the storage of what outlasts a restart (L7). It reads the
switch and never calls a service of it, nor of any other entity of a plug (L1): it calls only
``script.cave_notify``, ``script.cave_notify_clear`` and ``persistent_notification``.

A power sensor in kW or mW is read in W, an energy sensor in Wh or MWh in kWh; a state that is
not a number (``unavailable``, ``unknown``) is an unknown reading (L5).
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, State, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import care, month
from .const import (
    APPLIED_FILE_PARTS,
    CALL_WAIT,
    CARE_ACTION,
    CARE_KEY,
    CARE_VERSION,
    CLEAR_SCRIPT,
    DOMAIN,
    NOTIFICATION_TITLE,
    NOTIFY_SCRIPT,
    PHONE_ACTION_EVENT,
    RUNS_KEY,
    RUNS_VERSION,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .language import SETTING, current, written
from .logic import Action, Dismiss, MachineLogic, Notify, Phase, PriceNow, Save, StoredMachine
from .month_days import default_month, month_of, ranges
from .runs import Run, Runs
from .schema import ConfigError, LaundryConfig, MachineConfig, load_file
from .stored import async_load, read_part
from .texts import say

_LOGGER = logging.getLogger(__package__)

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID: Final = "applied_file_invalid"
# Seconds a change waits before it is written, so that a burst of changes is one write; Home
# Assistant writes what waits when it stops.
SAVE_DELAY: Final = 1.0

_POWER_UNITS: Final = {"W": 1.0, "kW": 1000.0, "mW": 0.001}
_ENERGY_UNITS: Final = {"kWh": 1.0, "Wh": 0.001, "MWh": 1000.0}
_PRICE_UNITS: Final = ("EUR/kWh", "€/kWh")

type CaveLaundryConfigEntry = ConfigEntry[LaundryRuntime | None]


def applied_file_path(hass: HomeAssistant) -> Path:
    """Where the applied copy of laundry.yaml lives (concept section 4.5)."""
    return Path(hass.config.path(*APPLIED_FILE_PARTS))


@dataclass(frozen=True, slots=True)
class FileResult:
    """The outcome of reading the applied copy."""

    config: LaundryConfig | None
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


async def async_load_runs(hass: HomeAssistant) -> object:
    """What the list of runs held. A file that cannot be read starts an empty list, reported
    (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, RUNS_VERSION, RUNS_KEY)
    return await async_load(hass, DOMAIN, store)


async def async_load_care(hass: HomeAssistant) -> object:
    """What was stored of the care's counts (L14). A file that cannot be read starts every
    count anew, reported (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, CARE_VERSION, CARE_KEY)
    return await async_load(hass, DOMAIN, store)


def _restored_runs(hass: HomeAssistant, stored: object) -> tuple[Runs, bool]:
    """The list of runs from what was stored, and whether it is one that was not stored yet."""
    today = dt_util.now().date().isoformat()
    if stored is None:
        return Runs(today), True

    def lines() -> list[object] | None:
        found = stored["runs"] if isinstance(stored, Mapping) else None
        if not isinstance(found, list):
            raise ValueError("the runs are not a list")
        return found

    kept = read_part(hass, DOMAIN, RUNS_KEY, "the runs", lines, lambda: None)
    since = read_part(
        hass, DOMAIN, RUNS_KEY, "the day it began", partial(Runs.read_since, stored), lambda: today
    )
    # Without the runs before, the list does not reach back to the day it began.
    runs = Runs(today if kept is None else since)
    for line in kept or ():
        read_part(hass, DOMAIN, RUNS_KEY, "a run", partial(runs.keep, line), lambda: None)
    return runs, False


async def async_load_stored(hass: HomeAssistant) -> dict[str, Any] | None:
    """What was stored (L7). A file that cannot be read starts every machine idle, reported
    (``stored.py``)."""
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    stored: dict[str, Any] | None = await async_load(hass, DOMAIN, store)
    return stored


def reading(state: State | None, units: dict[str, float], default: float) -> float | None:
    """A sensor's state as a number in the unit ``units`` converts to; ``None`` when unknown."""
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    factor = units.get(unit, default) if isinstance(unit, str) else default
    return value * factor


def switch_state(state: State | None) -> bool | None:
    """A switch as on, off, or ``None`` for unknown."""
    if state is None or state.state not in (STATE_ON, STATE_OFF):
        return None
    return state.state == STATE_ON


def _local_time(seconds: float) -> str:
    return dt_util.as_local(datetime.fromtimestamp(seconds, tz=UTC)).strftime("%H:%M")


def price_now(hass: HomeAssistant, entity: str) -> tuple[float | None, str | None]:
    """The electricity price ``entity`` holds now, in EUR/kWh, or ``None`` and why there is
    none (K14). The unit has to say that it is a price per kWh."""
    state = hass.states.get(entity)
    if state is None:
        return None, f"the price entity {entity} does not exist"
    if state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None, f"the price entity {entity} is {state.state}"
    try:
        value = float(state.state)
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        return None, f"the price entity {entity} is not a number"
    unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if unit not in _PRICE_UNITS:
        said = "no unit" if unit is None else f"the unit {unit}"
        return None, f"the price entity {entity} has {said}, not EUR/kWh"
    return value, None


def _restored(
    machine: MachineConfig, refresh: float, data: object, now: float, price: PriceNow | None
) -> MachineLogic:
    stored = None if data is None else StoredMachine.from_dict(data, now)
    return MachineLogic(machine, refresh, stored, format_time=_local_time, price=price)


class LaundryRuntime:
    """The laundry's controller for one config entry: one ``MachineLogic`` per machine."""

    def __init__(
        self,
        hass: HomeAssistant,
        config: LaundryConfig,
        stored: dict[str, Any] | None,
        stored_runs: object = None,
        stored_care: object = None,
    ) -> None:
        """Build each machine's rules and the list of runs from what was stored."""
        self.hass = hass
        self.config = config
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._runs_store: Store[dict[str, Any]] = Store(hass, RUNS_VERSION, RUNS_KEY)
        self.runs, self._runs_new = _restored_runs(hass, stored_runs)
        raw = stored.get("machines", {}) if isinstance(stored, dict) else {}
        raw = raw if isinstance(raw, dict) else {}
        refresh = config.refresh.total_seconds()
        now = self._now()
        # K15: without a price entity nothing of the price happens. It is read at a run's end,
        # so a cost integration that starts after the laundry is no matter.
        price = (
            None if config.price_entity is None else partial(price_now, hass, config.price_entity)
        )
        self.machines: dict[str, MachineLogic] = {}
        for machine in config.machines:
            # A machine's part that cannot be read starts that machine idle, reported
            # (``stored.py``); the others keep theirs.
            self.machines[machine.id] = read_part(
                hass,
                DOMAIN,
                STORAGE_KEY,
                f"machine {machine.id}",
                partial(_restored, machine, refresh, raw.get(machine.id), now, price),
                partial(_restored, machine, refresh, None, now, price),
            )
        self._roles: dict[str, list[tuple[str, str]]] = {}
        for machine in config.machines:
            for entity, role in machine.entities():
                self._roles.setdefault(entity, []).append((machine.id, role))
        # Care by use (L9 to L14): nothing of it in a home without ``care``.
        self._cares = {
            (machine.id, item.id): item for machine in config.machines for item in machine.care
        }
        self._care_store: Store[dict[str, Any]] = Store(hass, CARE_VERSION, CARE_KEY)
        self._care: care.Book | None = None
        if self._cares:
            self._care = care.Book(
                stored_care, self._cares, now, partial(read_part, hass, DOMAIN, CARE_KEY)
            )
        self._counts = dict.fromkeys(self._cares, 0)
        self._care_wake: float | None = None
        self._started = False
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._unsub_timer: CALLBACK_TYPE | None = None
        self._stopped = False
        # Messages and their removal go out in the order the rules asked for them.
        self._phones = asyncio.Lock()

    # --- life cycle ---------------------------------------------------------------------------

    @staticmethod
    def _now() -> float:
        return dt_util.utcnow().timestamp()

    @callback
    def async_start(self) -> None:
        """Follow the plugs' entities and the phone app's buttons."""
        self._unsubs.append(
            async_track_state_change_event(self.hass, sorted(self._roles), self._on_change)
        )
        self._unsubs.append(self.hass.bus.async_listen(PHONE_ACTION_EVENT, self._on_phone_action))
        # The problem sensors' messages are written in the setting's language.
        self._unsubs.append(async_track_state_change_event(self.hass, [SETTING], self._on_language))
        now = self._now()
        # Y6: the last run of each machine, if a stop came before it was written.
        if self._record_runs() or self._runs_new:
            self._write_runs()
        for entity in self._roles:
            self._feed(entity, self.hass.states.get(entity), now)
        if self._care is not None:
            self._recount()
            if self._care.changed:
                self._save_care()
            self._unsubs.append(async_at_started(self.hass, self._on_started))
        self._reschedule()
        self._changed()

    async def async_stop(self) -> None:
        """Stop following and store what outlasts the stop."""
        self._stopped = True
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        await self._store.async_save(self._data())
        if self._care is not None:
            await self._care_store.async_save(self._care.to_dict())

    @callback
    def async_month(self, asked: str | None) -> dict[str, Any]:
        """The answer of ``cave_laundry.month`` (work package 84); changes nothing."""
        today = dt_util.now().date()
        asked = asked or default_month(today)
        refuse = None
        if asked > month_of(today):
            refuse = "month_future"
        elif asked < self.runs.since[:7]:
            refuse = "month_before"
        if refuse is not None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key=refuse)
        return month.answer(
            {machine.id: machine.name for machine in self.config.machines},
            self.runs.runs(),
            self.runs.since,
            ranges(asked, today),
            dt_util.get_default_time_zone(),
        )

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` whenever something an entity shows may have changed."""
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    # --- what is heard ------------------------------------------------------------------------

    @callback
    def _on_change(self, event: Event[Any]) -> None:
        self._feed(event.data["entity_id"], event.data.get("new_state"), self._now())
        self._reschedule()
        self._changed()

    def _feed(self, entity: str, state: State | None, now: float) -> None:
        for machine_id, role in self._roles.get(entity, ()):
            logic = self.machines[machine_id]
            if role == "power":
                actions = logic.power(now, reading(state, _POWER_UNITS, 1.0))
            elif role == "energy":
                actions = logic.energy(now, reading(state, _ENERGY_UNITS, 1.0))
            else:
                actions = logic.switch(now, switch_state(state))
            self._carry_out(actions)

    @callback
    def _on_language(self, _event: Event[Any]) -> None:
        self._changed()

    @callback
    def _on_phone_action(self, event: Event[Any]) -> None:
        """The button "Emptied" pressed on the phone (L4); another app's action, and one of a
        run that is no longer the last, change nothing."""
        action = event.data.get("action")
        if not isinstance(action, str):
            return
        now = self._now()
        if self._care is not None:
            for (owner, entry_id), state in self._care.states.items():
                if care.pressed(action, CARE_ACTION, owner, entry_id, state):
                    _LOGGER.info("Laundry: %s %s done, by the phone's button", owner, entry_id)
                    self.care_done(owner, entry_id)
                    return
        for machine_id, logic in self.machines.items():
            actions = logic.press(now, action)
            if actions is not None:
                _LOGGER.info("Laundry: %s emptied, by the phone's button", machine_id)
                self._carry_out(actions)
                self._reschedule()
                self._changed()

    @callback
    def emptied(self, machine_id: str) -> None:
        """The button "Emptied" on the dashboard (L4)."""
        self._carry_out(self.machines[machine_id].emptied(self._now()))
        self._reschedule()
        self._changed()

    # --- care by use ----------------------------------------------------------------------------

    def care_status(self, machine_id: str, entry_id: str) -> tuple[int, int, float]:
        """The count, the number at which the care is due, and when the count began."""
        assert self._care is not None  # noqa: S101  (only for configured entries)
        key = machine_id, entry_id
        return self._counts[key], self._cares[key].every, self._care.states[key].since

    @callback
    def care_done(self, machine_id: str, entry_id: str) -> None:
        """The care was done: the count begins at zero and the message goes (L13)."""
        assert self._care is not None  # noqa: S101  (only for configured entries)
        state = self._care.states[machine_id, entry_id]
        state.since, state.told = self._now(), None
        self._recount()
        self._save_care()
        key = f"{machine_id}_care_{entry_id}"
        self.hass.async_create_task(self._dismiss(key), f"{DOMAIN} dismiss")
        if self.config.recipients:
            self._unsubs.append(async_at_started(self.hass, partial(self._clear, key)))
        self._reschedule()
        self._changed()

    async def _dismiss(self, key: str) -> None:
        # After any message that is still going out, which would otherwise stay.
        async with self._phones:
            try:
                await self.hass.services.async_call(
                    "persistent_notification", "dismiss", {"notification_id": f"{DOMAIN}_{key}"}
                )
            except Exception as err:  # said in the log only
                _LOGGER.warning("A notification could not be removed (%s)", type(err).__name__)

    @callback
    def _on_started(self, hass: HomeAssistant) -> None:
        if hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._unsubs.append(async_at_started(hass, self._on_started))
            return
        self._started = True
        self._care_check()
        self._reschedule()

    @callback
    def _recount(self) -> None:
        """Count each entry's runs anew (L9), then tell what is due."""
        if self._care is None:
            return
        now = self._now()
        runs = self.runs.runs()
        for key, state in self._care.states.items():
            self._counts[key] = sum(
                run.machine == key[0] and state.since < run.finished <= now for run in runs
            )
        self._care_check()

    @callback
    def _care_check(self) -> None:
        """Tell what is due (L11), and note when to look again."""
        self._care_wake = None
        if self._care is None or not self._started or self._stopped:
            return
        local = dt_util.now()
        changed = False
        for key, state in self._care.states.items():
            before = state.told
            tell, morning = care.check(state, self._counts[key], self._cares[key].every, local)
            changed = changed or state.told != before
            if morning is not None:
                moment = morning.timestamp()
                self._care_wake = min(moment, self._care_wake or moment)
            if tell:
                self.hass.async_create_task(
                    self._care_tell(key, state.since, self._counts[key]), f"{DOMAIN} care"
                )
        if changed:
            self._save_care()

    async def _care_tell(self, key: tuple[str, str], since: float, count: int) -> None:
        """Store ``told``, then send the message, unless the count began anew meanwhile."""
        assert self._care is not None  # noqa: S101
        await self._care_store.async_save(self._care.to_dict())
        machine_id, entry_id = key
        entry = self._cares[key]
        async with self._phones:
            state = self._care.states[key]
            if self._stopped or state.since != since or state.told != count:
                return
            name = self.machines[machine_id].config.name
            action = care.phone_action(CARE_ACTION, machine_id, entry_id, since)
            await self._send(
                Notify(
                    f"{machine_id}_care_{entry_id}",
                    say("care", name=name, count=count, task=entry.task),
                    ((action, say("care_done")),),
                    later=True,
                )
            )

    @callback
    def _save_care(self) -> None:
        assert self._care is not None  # noqa: S101
        self.hass.async_create_task(
            self._care_store.async_save(self._care.to_dict()), f"{DOMAIN} care store"
        )

    # --- what is done -------------------------------------------------------------------------

    @callback
    def _carry_out(self, actions: list[Action]) -> None:
        if self._stopped:
            return
        save = False
        for action in actions:
            if isinstance(action, Save):
                save = True
            elif isinstance(action, Notify):
                self.hass.async_create_task(self._notify(action), f"{DOMAIN} notify")
            elif isinstance(action, Dismiss):
                self.hass.async_create_task(self._dismiss(action.key), f"{DOMAIN} dismiss")
                if self.config.recipients:
                    # Not before Home Assistant has started: until then nothing may be there to
                    # hear it (a run's hold that ran out while Home Assistant was down).
                    self._unsubs.append(
                        async_at_started(self.hass, partial(self._clear, action.key))
                    )
        if save:
            self._store.async_delay_save(self._data, SAVE_DELAY)
            if self._record_runs():
                self._write_runs()
                self._recount()

    def _record_runs(self) -> bool:
        """Add each machine's last run that ended to the list (Y6). Whether one was new."""
        added = False
        for machine_id, logic in self.machines.items():
            run = logic.stored()
            if run.phase is Phase.RUNNING or run.started is None or run.finished is None:
                continue
            # A start and end that are one moment were both ahead of the clock at this start
            # (``StoredMachine.from_dict``): the run is in the list under its own end.
            if run.finished <= run.started:
                continue
            minutes = round(max(run.finished - run.started, 0.0) / 60)
            record = Run(machine_id, int(run.finished), minutes, run.energy, run.euros)
            added = self.runs.add(record) or added
        return added

    @callback
    def _write_runs(self) -> None:
        """Store the machines' state first, then the list: after a stop between the two the
        run is added from the state at the next start, and a run never ends twice."""

        async def write() -> None:
            await self._store.async_save(self._data())
            await self._runs_store.async_save(self.runs.to_dict())

        self.hass.async_create_task(write(), f"{DOMAIN} runs")

    async def _clear(self, key: str, _hass: HomeAssistant) -> None:
        """Remove the message under ``key`` from the phone of each of ``recipients``, by the tag
        it was sent with. A recipient that fails does not keep it on the others' phones."""
        async with self._phones:
            for service in self.config.recipients:
                try:
                    if not self.hass.services.has_service("script", CLEAR_SCRIPT):
                        break
                    async with asyncio.timeout(CALL_WAIT):
                        await self.hass.services.async_call(
                            "script",
                            CLEAR_SCRIPT,
                            {"tag": f"{DOMAIN}_{key}", "notify_service": service},
                            blocking=True,
                        )
                except Exception as err:  # a notification never stops the rules
                    _LOGGER.warning("script.%s failed (%s)", CLEAR_SCRIPT, type(err).__name__)

    async def _notify(self, notify: Notify) -> None:
        async with self._phones:
            await self._send(notify)

    async def _send(self, notify: Notify) -> None:
        """One message for each of ``recipients``, or one to the helper's phone (L4, L8), in
        the setting's language. The persistent notification has one id, so it shows once. A
        recipient that fails does not keep the message from the others. A recipient's copy has
        the notification's id as its tag: a later one replaces it there, and ``_clear`` removes
        it."""
        notification_id = f"{DOMAIN}_{notify.key}"
        language = current(self.hass)
        data: dict[str, Any] = {
            "title": written(NOTIFICATION_TITLE, language),
            "message": written(notify.message, language),
            "notification_id": notification_id,
        }
        script_data = dict(data)
        if notify.buttons:
            script_data["actions"] = [
                {"action": action, "title": written(title, language)}
                for action, title in notify.buttons
            ]
        if notify.later:
            script_data["later"] = True
        shown = False
        for index, service in enumerate(self.config.recipients or (None,)):
            sent = script_data
            if service is not None:
                sent = {**sent, "notify_service": service, "tag": notification_id}
            if notify.tv and not index:
                sent = {**sent, "tv": True}  # once per message, whatever the number of phones
            try:
                if not self.hass.services.has_service("script", NOTIFY_SCRIPT):
                    break
                async with asyncio.timeout(CALL_WAIT):
                    await self.hass.services.async_call(
                        "script", NOTIFY_SCRIPT, sent, blocking=True
                    )
                shown = True
            except Exception as err:  # a notification never stops the rules
                _LOGGER.warning("script.%s failed (%s)", NOTIFY_SCRIPT, type(err).__name__)
        if shown:
            return
        try:
            await self.hass.services.async_call("persistent_notification", "create", data)
        except Exception as err:  # logged; the rules go on
            _LOGGER.error("The message could not be shown (%s)", type(err).__name__)

    def _data(self) -> dict[str, Any]:
        return {
            "machines": {
                machine_id: logic.stored().to_dict() for machine_id, logic in self.machines.items()
            }
        }

    # --- time and listeners -------------------------------------------------------------------

    @callback
    def _reschedule(self) -> None:
        if self._stopped:
            return
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        moments = [m for logic in self.machines.values() if (m := logic.next_wakeup()) is not None]
        if self._care_wake is not None:
            moments.append(self._care_wake)
        if moments:
            self._unsub_timer = async_track_point_in_utc_time(
                self.hass, self._on_timer, datetime.fromtimestamp(min(moments), tz=UTC)
            )

    @callback
    def _on_timer(self, _now: datetime) -> None:
        self._unsub_timer = None
        now = self._now()
        for logic in self.machines.values():
            self._carry_out(logic.tick(now))
        if self._care_wake is not None and now >= self._care_wake:
            self._care_check()
        self._reschedule()
        self._changed()

    @callback
    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()
