"""The cost integration at run time: the stored readings, the report, the reminders and the
long-term statistics.

Everything it computes comes from the pure modules (``report.py`` and below); this module only
keeps the ledger in Home Assistant's storage (rule K10), writes the statistics, and talks to the
phone and to persistent notifications (rule K11, concept section 15.3). It calls no service of
the heating, of a thermostat or of any other device (rule K1): its only service calls are the
notify action named in ``input_text.cave_notify_service`` (through ``cave_push.send`` where that
integration is there), ``persistent_notification``, and, in a home with the daily summary (work
package 100), ``script.cave_notify`` and ``script.cave_notify_clear``.

With a ``radio`` block in the configuration (work package 30) it subscribes to the decoded
telegrams wmbusmeters publishes (concept section 15.9) and records one reading of the source
``radio`` per allocator and day, the finer values in the long-term statistics only; ``radio.py``
decides what each telegram means.

It also feeds the two counters of concept section 15.7 (``counters.py``) from the states of the
heating's entities (concept section 5.2), which it only reads, and answers the calculator
(``calculator.py``), which computes and changes nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, tzinfo
from enum import Enum, auto
from fractions import Fraction
from pathlib import Path
from typing import Any

import probatio as vol

# mqtt is imported with the module, which Home Assistant does in an executor: imported later, in
# the event loop, its client library reads files there (work package 30).
from homeassistant.components import mqtt, persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceNotFound, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
    async_track_utc_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import calculator, model, month, outdoor, radio, report
from .calculator import COOLING_TARGET, Question
from .const import (
    ACTION_LATER,
    ACTION_READING,
    ACTION_REFERENCE,
    APPLIED_FILE_PARTS,
    DOMAIN,
    HEATING_APPLIED_PARTS,
    POSTPONE,
    REMINDER_CHECK_INTERVAL,
    RETRY_AFTER,
    RETRY_BEFORE_HOUR,
    RETRY_FROM_HOUR,
    STOP_WAIT,
    STORAGE_KEY,
    STORAGE_VERSION,
    VIEW_PATH,
    WEIGHTS_SAVE_DELAY_SECONDS,
    WEIGHTS_STORAGE_KEY,
    WEIGHTS_STORAGE_VERSION,
)
from .cooling import CoolingQuestion
from .cooling_runtime import CoolingCosts
from .counters import Counters, Observed, hour_key, hour_start
from .electricity_runtime import DeviceCosts
from .entity import plan, said_in
from .estimate import IntervalCache
from .language import SETTING, Date, Joined, Said, current, restored, to_data, written
from .ledger import Ledger, Outcome, as_fraction
from .month_days import default_month, month_of, ranges
from .schema import (
    ConfigError,
    CostsConfig,
    heating_rooms,
    load_file,
    read_file,
    with_follows_away,
)
from .stored import async_load, read_part
from .texts import TEXTS, say

_LOGGER = logging.getLogger(__name__)

type CostsConfigEntry = ConfigEntry[CostsRuntime]

# A contract: while it is open, `cave` counts the stack as not healthy (concept section 4.5).
ISSUE_FILE_INVALID = "applied_file_invalid"
NOTIFY_HELPER = "input_text.cave_notify_service"
SUMMARY_HELPER = "input_text.cave_notify_summary_at"
# The times at which the daily summary comes, 06:00 to 21:59, as ``cave_push`` reads the helper.
_SUMMARY_TIME = re.compile(r"(0[6-9]|1\d|2[01]):[0-5]\d")
NOTIFY_SCRIPT = "cave_notify"
CLEAR_SCRIPT = "cave_notify_clear"
# custom_components/cave_push: its state while it takes messages, and its service.
PUSH_READY = "cave_push.ready"
PUSH_DOMAIN = "cave_push"
PUSH_SEND = "send"
MOBILE_APP_ACTION = "mobile_app_notification_action"
REMINDER_ID = "cave_costs_readings_due"
REFERENCE_ID = "cave_costs_reference_{radiator}"
# What a name is escaped by where Markdown is read, as the dashboard's ``markdown_text``.
_MARKDOWN_SPECIAL = "\\*_[]<>&`~#|"
AWAY_TEMPERATURE = "number.cave_away_temperature"


def heating_entities(room: str) -> dict[str, str]:
    """The heating's entities of a room that the counters read (concept section 5.2)."""
    return {
        "reason": f"sensor.cave_{room}_reason",
        "climate": f"climate.cave_{room}",
        "comfort": f"number.cave_{room}_comfort_temperature",
        "eco": f"number.cave_{room}_eco_temperature",
    }


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if number == number else None  # not NaN


def statistic_id(radiator_id: str) -> str:
    """The long-term statistic of a radiator's readings (concept section 15.9)."""
    return f"{DOMAIN}:{radiator_id}_units"


@dataclass(frozen=True, slots=True)
class FileResult:
    """The applied copy as read: a configuration, nothing (no costs), or the problems."""

    config: CostsConfig | None
    errors: tuple[str, ...] = ()


def read_applied(config_dir: Path) -> FileResult:
    """Read and validate the applied copy against the applied heating.yaml. Blocking.

    A missing file is a home without costs, not a problem. Never raises.
    """
    path = config_dir.joinpath(*APPLIED_FILE_PARTS)
    if not path.is_file():
        return FileResult(None)
    try:
        heating = config_dir.joinpath(*HEATING_APPLIED_PARTS)
        data = read_file(heating) if heating.is_file() else None
        return FileResult(with_follows_away(load_file(path, heating_rooms(data)), data))
    except ConfigError as err:
        return FileResult(None, tuple(err.errors))
    except Exception as err:  # reported as a repair notice, never raised
        _LOGGER.exception("Reading %s failed", path)
        return FileResult(None, (f"The file {path} cannot be read: {err!r}.",))


def markdown_text(text: str) -> str:
    """``text`` as plain Markdown text, for a persistent notification: white space folded, every
    formatting character escaped. A phone shows plain text and gets the name as it is."""
    folded = " ".join(text.split())
    return "".join(f"\\{char}" if char in _MARKDOWN_SPECIAL else char for char in folded)


# A value as an allocator shows it, typed by hand, also one that ends with its point; and an
# action's reading number.
_TYPED = re.compile(r"-?[0-9]{1,9}(\.[0-9]{0,6})?")
_READING_ID = re.compile(r"[0-9]{1,9}")
REPLY_SHOWN = 40
# How many months' requests are remembered per radiator, for an answer that comes late.
MONTHS_ASKED = 24


def parse_reply(text: object) -> Fraction | None:
    """A value typed into the phone: digits, with a decimal point or comma."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip().replace(" ", "").replace(",", ".")
    return Fraction(cleaned) if _TYPED.fullmatch(cleaned) else None


def _reply_shown(text: object) -> str:
    """What was typed, as the message about it repeats it: text, and no more than a line."""
    return text[:REPLY_SHOWN] if isinstance(text, str) else ""


class Handed(Enum):
    """What became of a message to the phone."""

    YES = auto()
    """Sent, or taken by ``cave_push``, which repeats it itself."""
    NO = auto()
    """Certainly not sent: the notify action is not there, or its name cannot be one."""
    UNSURE = auto()
    """The action failed in another way: the message may have arrived."""


@dataclass
class Memory:
    """What the reminders remember, stored with the ledger."""

    sent: dict[str, str] = field(default_factory=dict)
    """Radiator to the month its phone notification was sent for."""
    asked: dict[str, list[str]] = field(default_factory=dict)
    """Radiator to the months the phone was asked for its reading, by a notification of its own or
    by the one for all: what an answer from the phone may be for (``_was_asked``)."""
    postponed: dict[str, str] = field(default_factory=dict)
    """Radiator to when a postponed notification is due again."""
    unsent: dict[str, list[Any]] = field(default_factory=dict)
    """Radiator to [month, attempts, when to try next] of a request that failed. Without a time
    it is not tried again that month, and the reminder in Home Assistant lists the radiator."""
    refused: dict[str, str] = field(default_factory=dict)
    """Radiator to why a value answered on the phone could not be recorded."""
    shown: list[str] = field(default_factory=list)
    """The radiators the persistent reminder lists."""
    shown_month: str | None = None
    together: str | None = None
    """The month whose one request for all readings, under ``REMINDER_ID``, is out."""
    references: list[str] = field(default_factory=list)
    """The radiators with a persistent request for a reference-date value."""
    weeks: list[str | None] = field(default_factory=lambda: [None, None])


def _memory(memory: Mapping[str, Any]) -> Memory:
    """What the reminders remember, as stored with the ledger."""
    return Memory(
        sent=dict(memory.get("sent", {})),
        # A release before this key says the last month only.
        asked={
            radiator: list(months)
            for radiator, months in memory.get(
                "asked", {radiator: [month] for radiator, month in memory.get("sent", {}).items()}
            ).items()
        },
        postponed=dict(memory.get("postponed", {})),
        unsent={key: list(value) for key, value in memory.get("unsent", {}).items()},
        refused={
            radiator: restored(TEXTS, str(reason), memory.get("refused_said", {}).get(radiator))
            for radiator, reason in memory.get("refused", {}).items()
        },
        shown=list(memory.get("shown", [])),
        shown_month=memory.get("shown_month"),
        together=memory.get("together"),
        references=list(memory.get("references", [])),
        weeks=list(memory.get("weeks", [None, None])),
    )


async def async_create_runtime(hass: HomeAssistant, entry: CostsConfigEntry) -> CostsRuntime:
    """Read the applied file and the storage, raise or clear the repair notice."""
    result = await hass.async_add_executor_job(read_applied, Path(hass.config.config_dir))
    ir.async_delete_issue(hass, DOMAIN, ISSUE_FILE_INVALID)
    if result.errors:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_FILE_INVALID,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_FILE_INVALID,
            translation_placeholders={
                "path": hass.config.path(*APPLIED_FILE_PARTS),
                "errors": "\n".join(f"- {error}" for error in result.errors),
            },
        )
    # A file or a part of one that cannot be read starts from its first-start value, reported
    # (``stored.py``).
    store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    stored = await async_load(hass, DOMAIN, store) or {}
    # The counters hand Home Assistant a snapshot of plain strings (``Counters.to_json``), so it
    # is encoded and written away from the event loop.
    weights: Store[dict[str, Any]] = Store(
        hass, WEIGHTS_STORAGE_VERSION, WEIGHTS_STORAGE_KEY, serialize_in_event_loop=False
    )
    counted = await async_load(hass, DOMAIN, weights)
    runtime = CostsRuntime(hass, entry, store, stored, result.config)
    runtime.weights_store = weights
    runtime.counters = read_part(
        hass,
        DOMAIN,
        WEIGHTS_STORAGE_KEY,
        "the counters",
        lambda: Counters.from_json(counted),
        Counters,
    )
    runtime.cooling = await CoolingCosts.async_load(hass, runtime)
    runtime.cooling.compute()
    runtime.devices = await DeviceCosts.async_load(hass, runtime)
    runtime.devices.compute()
    runtime.remove_stale_entities()
    runtime.refresh()
    return runtime


class CostsRuntime:
    """The ledger, the report and the reminders of one configuration."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: CostsConfigEntry,
        store: Store[dict[str, Any]],
        stored: dict[str, Any],
        config: CostsConfig | None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.store = store
        self.config = config
        self.ledger = read_part(
            hass,
            DOMAIN,
            STORAGE_KEY,
            "the readings",
            lambda: Ledger.from_json(stored.get("ledger")),
            lambda: Ledger.from_json(None),
        )
        self.memory = read_part(
            hass,
            DOMAIN,
            STORAGE_KEY,
            "the reminders",
            lambda: _memory(stored.get("memory") or {}),
            Memory,
        )
        self.report: report.Report | None = None
        self.form_radiator: str | None = config.radiators[0].id if config else None
        self.form_value: float | None = None
        self.form_reference: float | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubscribe: list[Callable[[], None]] = []
        self._unsubscribe_answers: Callable[[], None] | None = None
        self._unsubscribe_started: Callable[[], None] | None = None
        self._day: date | None = None
        # The notification of the one request lists the radiators since this start.
        self._listed = False
        self._tick_lock = asyncio.Lock()
        self.weights_store: Store[dict[str, Any]] | None = None
        self.counters = Counters()
        self._outdoor: float | None = None
        self._outdoor_problem: str | None = None
        # Intervals between readings that lie before the counters' running hour never change
        # again; they are computed once per applied configuration (estimate.intervals).
        self._interval_cache: IntervalCache = {}
        # "What did it bring?" keeps its last answers until their inputs change (report.Effects).
        self._effects = report.Effects()
        # The calculator's inputs on the view, and its last answer (concept section 15.7).
        self.calc_room: str | None = None
        self.calc_change: str = calculator.COMFORT_TEMPERATURE
        self.calc_amount: float = -1.0
        self.calc_from: date | None = None
        self.calc_to: date | None = None
        self.answer: dict[str, Any] | None = None
        # The allocators by radio (work package 30), when the configuration has a radio block.
        self.radio: radio.RadioReceiver | None = (
            radio.RadioReceiver(config) if config is not None and config.radio else None
        )
        self._radio_lock = asyncio.Lock()
        self._radio_problem: str | None = None
        self._radio_subscribing = False
        self._radio_topics: set[str] = set()
        self._radio_shown: list[str] = []
        # Set by ``async_stop``: an attempt to subscribe still in flight subscribes nothing.
        self._stopped = False
        # Set once ``async_stop`` has saved: the store belongs to the next runtime from then on.
        self._closed = False
        self.cooling: CoolingCosts | None = None
        self.devices: DeviceCosts | None = None

    # --- basics ---------------------------------------------------------------------------------

    @property
    def tz(self) -> tzinfo:
        return dt_util.get_default_time_zone()

    @property
    def weeks(self) -> tuple[date | None, date | None]:
        first, second = [*self.memory.weeks, None, None][:2]
        return (
            date.fromisoformat(first) if first else None,
            date.fromisoformat(second) if second else None,
        )

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    def cooled_names(self) -> dict[str, str]:
        """The cooled rooms whose cooling costs are shown, id to name."""
        if self.cooling is None:
            return {}
        names = self.cooling.names()
        return {room: names.get(room, room) for room in self.cooling.rooms()}

    @callback
    def remove_stale_entities(self) -> None:
        """Drop registry entries of entities the applied configuration no longer has."""
        registry = er.async_get(self.hass)
        wanted = {(item.platform, item.key) for item in plan(self.config, self.cooled_names())}
        for registered in er.async_entries_for_config_entry(registry, self.entry.entry_id):
            if (registered.domain, registered.unique_id) not in wanted:
                registry.async_remove(registered.entity_id)

    @callback
    def refresh(self) -> None:
        """Compute the report again and show it."""
        if self.config is None:
            self.report = None
        else:
            now = dt_util.utcnow()
            today = now.astimezone(self.tz).date()
            if self._day not in (None, today):
                # The cooling's and the devices' figures are per day too. Their own pass is at a
                # time of day, which waits after the clock was put back (issue #255).
                if self.cooling is not None:
                    self.cooling.compute()
                if self.devices is not None:
                    self.devices.compute()
            self._day = today
            problems: list[str] = [
                say("answer_refused", name=self._name(radiator), reason=reason)
                for radiator, reason in self.memory.refused.items()
            ]
            if self._outdoor_problem:
                problems.append(self._outdoor_problem)
            if self._radio_problem:
                problems.append(self._radio_problem)
            if self.radio is not None:
                self._radio_shown = self.radio.problems(now, self.tz)
                problems.extend(self._radio_shown)
            if self.cooling is not None:
                problems += self.cooling.problems
            if self.devices is not None:
                # One price entity may serve both, whose problem is then told once.
                problems += [p for p in self.devices.problems if p not in problems]
            self.report = report.build(
                self.config,
                self.ledger,
                now,
                self.tz,
                weeks=self.weeks,
                extra_problems=problems,
                hours=self.counters.hours,
                cache=self._interval_cache,
                effects=self._effects,
                settled=(
                    hour_start(hour_key(self.counters.until)) if self.counters.until else None
                ),
            )
        for listener in list(self._listeners):
            listener()

    def _name(self, radiator_id: str) -> str:
        radiator = self.config.radiator(radiator_id) if self.config else None
        return radiator.name if radiator else radiator_id

    async def _save(self) -> None:
        if self._closed:
            return
        memory = self.memory
        await self.store.async_save(
            {
                "ledger": self.ledger.to_json(),
                "memory": {
                    "sent": memory.sent,
                    "asked": memory.asked,
                    "postponed": memory.postponed,
                    **({"unsent": memory.unsent} if memory.unsent else {}),
                    "refused": {key: str(reason) for key, reason in memory.refused.items()},
                    "refused_said": {
                        key: to_data(reason)
                        for key, reason in memory.refused.items()
                        if isinstance(reason, Said)
                    },
                    # The one request's list is not stored: an earlier release would read it as
                    # its own reminder and dismiss the request that still waits.
                    "shown": [] if memory.together else memory.shown,
                    "shown_month": memory.shown_month,
                    **({"together": memory.together} if memory.together else {}),
                    "references": memory.references,
                    "weeks": memory.weeks,
                },
            }
        )

    # --- start and stop -------------------------------------------------------------------------

    @callback
    def async_start(self) -> None:
        if self.config is None:
            return
        self._start_counters()
        if self.cooling is not None:
            self.cooling.start()
        if self.devices is not None:
            self.devices.start()
        self._unsubscribe.append(
            async_track_time_interval(self.hass, self._async_tick, REMINDER_CHECK_INTERVAL)
        )
        self._unsubscribe_answers = self.hass.bus.async_listen(
            MOBILE_APP_ACTION, self._async_on_action
        )
        # The problem sensor's messages are written in the setting's language.
        self._unsubscribe.append(
            async_track_state_change_event(self.hass, [SETTING], self._on_language)
        )
        if self.radio is not None:
            self._unsubscribe.append(
                mqtt.async_subscribe_connection_status(self.hass, self._on_mqtt_connection)
            )
        if self.hass.state is CoreState.running:
            self._start_in_background()
        else:
            self._wait_for_start()

    @callback
    def _wait_for_start(self) -> None:
        self._unsubscribe_started = self.hass.bus.async_listen_once(
            EVENT_HOMEASSISTANT_STARTED, self._on_started
        )

    @callback
    def _on_language(self, _event: Event[Any]) -> None:
        self.notify()

    @callback
    def _on_started(self, _event: Event) -> None:
        self._unsubscribe_started = None  # fired: nothing left to remove
        if self.hass.state is not CoreState.running:  # the event alone is no start: wait for it
            self._wait_for_start()
            return
        self._start_in_background()

    @callback
    def _start_in_background(self) -> None:
        """The start-up work as a background task of the entry: unloading the costs and stopping
        Home Assistant cancel it (issue #142)."""
        self.entry.async_create_background_task(self.hass, self._async_started(), f"{DOMAIN} start")

    async def _async_started(self) -> None:
        """The start-up work. A step that fails is logged and does not keep the others from
        running; the first failure then ends the task with it. It ends quietly when Home
        Assistant or its recorder stops meanwhile (``_stopping``): what it has not done, the
        next start does."""
        steps: list[Callable[[], Awaitable[None]]] = [self.async_rebuild_statistics]
        if self.cooling is not None:
            steps.append(self.cooling.async_sync)
        if self.devices is not None:
            steps.append(self.devices.async_sync)
        steps.append(self._async_tick)
        if self.radio is not None:
            steps.append(self._async_subscribe_radio)
        failures: list[Exception] = []
        for step in steps:
            try:
                await step()
            except Exception as err:  # raised below, after the other steps
                # A stopped recorder's executor refuses new jobs: "cannot schedule new futures
                # after shutdown".
                if isinstance(err, RuntimeError) and self._stopping():
                    _LOGGER.debug("The start-up work ended: Home Assistant or its recorder stops")
                    return
                _LOGGER.exception("The start-up step %s failed", step.__qualname__)
                failures.append(err)
        if failures:
            raise failures[0]

    # --- the allocators by radio (work package 30) ----------------------------------------------

    @callback
    def _on_mqtt_connection(self, connected: bool) -> None:
        """MQTT set up after the costs started: subscribed as soon as its client connects."""
        if connected and self._radio_problem is not None:
            self.entry.async_create_background_task(
                self.hass, self._async_subscribe_radio(), f"{DOMAIN} radio subscription"
            )

    def _has_stopped(self) -> bool:
        """``async_stop`` has begun. A call, so that it is asked anew after every ``await``."""
        return self._stopped

    async def _async_subscribe_radio(self) -> None:
        """Subscribe to wmbusmeters' telegrams and problems through Home Assistant's MQTT. Without
        it, or when a subscription fails, a problem, and another attempt when MQTT's client connects
        (``_on_mqtt_connection``) and at every check of the reminders (``_async_tick``), so that
        MQTT set up later needs no reload of the costs."""
        if self._radio_subscribing or self._has_stopped():
            return
        self._radio_subscribing = True
        try:
            await self._async_subscribe_radio_once()
        finally:
            self._radio_subscribing = False

    async def _async_subscribe_radio_once(self) -> None:
        assert self.radio is not None  # noqa: S101  (checked by the callers)

        @callback
        def on_message(message: Any) -> None:
            self.entry.async_create_background_task(
                self.hass,
                self._async_on_radio(message.topic, message.payload),
                f"{DOMAIN} radio",
            )

        try:
            available = "mqtt" in self.hass.config.components and (
                await mqtt.async_wait_for_mqtt_client(self.hass)
            )
            if self._has_stopped():
                return
            if not available:
                self._radio_problem = say("mqtt_missing")
                self.refresh()
                return
            self._radio_problem = None
            if not self._radio_topics:
                self.radio.listening_since = dt_util.utcnow()
            for topic in (radio.TELEGRAM_TOPIC, radio.PROBLEM_TOPIC):
                if topic not in self._radio_topics:  # a retry: only what is missing
                    unsubscribe = await mqtt.async_subscribe(self.hass, topic, on_message)
                    if self._has_stopped():  # stopped meanwhile: nothing else would take it back
                        unsubscribe()
                        return
                    self._unsubscribe.append(unsubscribe)
                    self._radio_topics.add(topic)
        except Exception:  # logged, shown as a problem and tried again; never raised to a caller
            _LOGGER.exception("Subscribing to the allocators' telegrams failed")
            self._radio_problem = say("radio_not_subscribed")
        self.refresh()

    async def _async_on_radio(self, topic: str, payload: str | bytes) -> None:
        serial = radio.serial_of(topic)
        if serial is None or self.radio is None or self.config is None:
            return
        async with self._radio_lock:
            before = self.radio.problems(dt_util.utcnow(), self.tz)
            if topic.startswith(f"{radio.TOPIC_PREFIX}/problem/"):
                now = dt_util.utcnow()
                self.radio.on_problem(serial, payload, now)
                if self.radio.problems(now, self.tz) != before:
                    self.refresh()
                return
            await self._async_on_telegram(serial, payload, before)

    async def _async_on_telegram(
        self, serial: str, payload: str | bytes, before: list[str]
    ) -> None:
        assert self.radio is not None  # noqa: S101  (checked by the caller)
        assert self.config is not None  # noqa: S101  (checked by the caller)
        now = dt_util.utcnow()
        decision = self.radio.on_telegram(serial, payload, self.ledger, now, self.tz)
        if decision is None or decision.held:
            if self.radio.problems(now, self.tz) != before:
                self.refresh()
            return
        radiator = decision.radiator.id
        changed = False
        if decision.complete is not None:
            completed = self.ledger.correct(
                self.config,
                radiator,
                now=now,
                tz=self.tz,
                reading_id=decision.complete.id,
                reference_value=decision.telegram.reference_value,
            )
            changed = completed.status != "refused"
        if decision.record:
            outcome = self.ledger.record(
                self.config,
                radiator,
                now,
                decision.telegram.current,
                radio.SOURCE,
                now=now,
                tz=self.tz,
                reference_value=decision.reference_value,
            )
            self.radio.refused(serial, outcome.reason if outcome.status == "refused" else None)
            changed = changed or outcome.status != "refused"
        if changed:
            await self._save()
            self.refresh()
            # Without clearing: the finer values of the hours before stay (rule K10).
            await self.async_write_statistics([radiator], clear=decision.complete is not None)
            await self._async_tick()
        elif self.radio.problems(now, self.tz) != before:
            self.refresh()
        self._add_finer(radiator, serial, now, decision.telegram.current)

    async def async_stop(self) -> None:
        self._stopped = True
        if self._unsubscribe_started is not None:
            self._unsubscribe_started()
            self._unsubscribe_started = None
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()
        # A request on its way to the phone is remembered before the next runtime asks. Its answer
        # is heard until then.
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(STOP_WAIT), self._tick_lock:
                pass
        if self._unsubscribe_answers is not None:
            self._unsubscribe_answers()
            self._unsubscribe_answers = None
        await self._save()
        self._closed = True
        if self.cooling is not None:
            await self.cooling.async_stop()
        if self.devices is not None:
            await self.devices.async_stop()
        if self.config is not None and self.weights_store is not None:
            self.counters.advance(dt_util.utcnow(), self._outdoor_at)
            await self.weights_store.async_save(self.counters.to_json())

    # --- the two counters (concept section 15.7) ------------------------------------------------

    def counted_rooms(self) -> list[str]:
        """The rooms the heating drives: those of heating.yaml with a radiator here."""
        if self.config is None:
            return []
        used = {radiator.room for radiator in self.config.radiators}
        return [room.id for room in self.config.rooms if not room.own and room.id in used]

    def outdoor_at(self, instant: datetime) -> tuple[float, bool]:
        """The outdoor temperature at an instant, as the heating weight takes it; the cooling's
        hours take it where the outdoor unit's own sensor has no number."""
        return self._outdoor_at(instant)

    def _outdoor_at(self, instant: datetime) -> tuple[float, bool]:
        """The outdoor temperature for the heating weight: the entity's while it has a number,
        else the table's value for the year and month (concept section 15.7)."""
        if self._outdoor is not None:
            return self._outdoor, True
        assert self.config is not None  # noqa: S101  (counters run only with a configuration)
        local = instant.astimezone(self.tz)
        return outdoor.hourly_temperature(self.config.outdoor, local.year, local.month)

    def _observed(self, room: str) -> Observed:
        """The room's state as the heating's entities show it now. While the reason or the room
        thermostat is unavailable or unknown (the FRITZ!Box or the heating unreachable), the last
        known reason and target hold: the thermostats keep the target they last received
        (requirement R9), as they do while Home Assistant is down."""
        names = heating_entities(room)
        before = self.counters.last.get(room, Observed())

        def state(entity_id: str) -> Any:
            found = self.hass.states.get(entity_id)
            return found.state if found is not None else None

        def number(entity_id: str, held: float | None) -> float | None:
            value = _number(state(entity_id))
            return held if value is None else value

        climate = self.hass.states.get(names["climate"])
        reason = state(names["reason"])
        if (
            reason in (None, "unknown", "unavailable")
            or climate is None
            or climate.state in ("unknown", "unavailable")
        ):
            reason, target = before.reason, before.target
        else:
            target = _number(climate.attributes.get("temperature"))
        return Observed(
            reason,
            target,
            number(names["comfort"], before.comfort),
            number(names["eco"], before.eco),
            number(AWAY_TEMPERATURE, before.away),
        )

    def _read_outdoor(self) -> None:
        """The outdoor entity's temperature in °C, or ``None`` (the table) with the reason as a
        problem when its unit or device class is not a temperature's (concept section 15.9)."""
        self._outdoor_problem = None
        entity = self.config.outdoor.entity if self.config else None
        found = self.hass.states.get(entity) if entity else None
        value = _number(found.state) if found is not None else None
        if found is None or value is None:
            self._outdoor = None
            return
        unit = found.attributes.get("unit_of_measurement")
        device_class = found.attributes.get("device_class")
        if device_class not in (None, "temperature"):
            self._outdoor_problem = say("outdoor_class", entity=entity, device_class=device_class)
            value = None
        elif unit == "°F":
            value = (value - 32) * 5 / 9
        elif unit != "°C":
            self._outdoor_problem = say(
                "outdoor_unit", entity=entity, unit=unit or say("unit_none")
            )
            value = None
        self._outdoor = value

    @callback
    def _start_counters(self) -> None:
        rooms = self.counted_rooms()
        now = dt_util.utcnow()
        self._read_outdoor()
        self.counters.start(rooms, now, self._outdoor_at)
        for room in rooms:
            self.counters.observe(room, self._observed(room), now, self._outdoor_at)
        watched = [
            *(entity for room in rooms for entity in heating_entities(room).values()),
            AWAY_TEMPERATURE,
        ]
        assert self.config is not None  # noqa: S101
        if self.config.outdoor.entity:
            watched.append(self.config.outdoor.entity)
        self._unsubscribe.append(
            async_track_state_change_event(self.hass, watched, self._on_heating_change)
        )
        self._unsubscribe.append(
            async_track_utc_time_change(self.hass, self._on_hour, minute=0, second=0)
        )
        self._save_weights()
        # The report was built before the counters caught up with the time since they were
        # stored: build it again, so that today is estimated at once, not from the next hour.
        # The catch-up may have added hours of past days, so the changes are asked anew.
        self._effects = report.Effects()
        self.refresh()

    @callback
    def _on_heating_change(self, event: Event[Any]) -> None:
        """A heating entity or the outdoor entity changed: count up to now with what held
        before, then take the new state."""
        now = dt_util.utcnow()
        entity_id = event.data.get("entity_id")
        if self.config is not None and entity_id == self.config.outdoor.entity:
            self.counters.advance(now, self._outdoor_at)
            problem = self._outdoor_problem
            self._read_outdoor()
            if problem != self._outdoor_problem:
                self.refresh()
            return
        for room in self.counted_rooms():
            if entity_id in heating_entities(room).values() or entity_id == AWAY_TEMPERATURE:
                self.counters.observe(room, self._observed(room), now, self._outdoor_at)

    @callback
    def _on_hour(self, now: datetime) -> None:
        """Every full hour: close the hour, store it and show the estimate anew."""
        self.counters.advance(now, self._outdoor_at)
        self._save_weights()
        self.refresh()

    @callback
    def _save_weights(self) -> None:
        if self.weights_store is not None:
            snapshot = self.counters.to_json()
            self.weights_store.async_delay_save(lambda: snapshot, WEIGHTS_SAVE_DELAY_SECONDS)

    # --- the month in numbers (work package 84) -------------------------------------------------

    @callback
    def async_month(self, month_asked: str | None) -> dict[str, Any]:
        """The answer of ``cave_costs.month``; changes nothing (rule K1)."""
        config = self._require_config()
        if self.report is None:
            self.refresh()
        assert self.report is not None  # noqa: S101  (refresh keeps it with a configuration)
        now = dt_util.utcnow()
        today = now.astimezone(self.tz).date()
        month_asked = month_asked or default_month(today)
        measured = self.devices.figures if self.devices is not None else {}
        cooled = self.cooling.figures if self.cooling is not None else {}
        refuse = None
        if month_asked > month_of(today):
            refuse = "month_future"
        elif month_asked < month.first_month(
            config, self.report.chains, measured, cooled, today, self.tz
        ):
            refuse = "month_before"
        if refuse is not None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key=refuse)
        return month.answer(
            config,
            self.report.chains,
            self.report.days,
            self.report.rough,
            measured,
            cooled,
            ranges(month_asked, today),
            today,
            self.tz,
            current(self.hass),
        )

    # --- the calculator (concept section 15.7, rule K9) -----------------------------------------

    @callback
    def async_calculate(self, question: Question) -> dict[str, Any]:
        """Answer the calculator's question; changes nothing but the answer shown (rule K1)."""
        config = self._require_config()
        now = dt_util.utcnow()
        if question.change == COOLING_TARGET:
            assert self.cooling is not None  # noqa: S101  (created with the runtime)
            self.answer = self.cooling.calculate(
                CoolingQuestion(question.amount, question.room, question.start, question.end)
            )
            for listener in list(self._listeners):
                listener()
            return self._answered()
        self.counters.advance(now, self._outdoor_at)
        if self.report is None:
            self.refresh()
        assert self.report is not None  # noqa: S101  (refresh keeps it with a configuration)
        hours = {room: self.counters.hours.get(room, {}) for room in self.counted_rooms()}
        found = calculator.calculate(
            config, self.report.chains, hours, question, now, self.tz, self.report.rough
        )
        self.answer = found.as_dict()
        for listener in list(self._listeners):
            listener()
        return self._answered()

    def _answered(self) -> dict[str, Any]:
        """The last answer as the service gives it: in the setting's language, like the
        sensor's attributes."""
        answer: dict[str, Any] = said_in(self.answer, current(self.hass))
        return answer

    @callback
    def notify(self) -> None:
        """Show what changed without computing the report again (the calculator's inputs)."""
        for listener in list(self._listeners):
            listener()

    def calculator_question(self) -> Question:
        return Question(
            self.calc_change, self.calc_amount, self.calc_room, self.calc_from, self.calc_to
        )

    # --- entering readings ----------------------------------------------------------------------

    def _require_config(self) -> CostsConfig:
        if self.config is None:
            raise ConfigError(["no cost configuration is applied (cave/costs.yaml)"])
        return self.config

    async def async_record(
        self,
        radiator: str,
        value: object,
        *,
        at: datetime | None = None,
        source: str = "dashboard",
        reference_value: object = None,
        check_value: str | None = None,
        asked_for: str | None = None,
    ) -> Outcome:
        config = self._require_config()
        outcome = self.ledger.record(
            config,
            radiator,
            at or dt_util.utcnow(),
            as_fraction(value),
            source,
            now=dt_util.utcnow(),
            tz=self.tz,
            reference_value=None if reference_value is None else as_fraction(reference_value),
            check_value=check_value,
            asked_for=asked_for,
        )
        await self._after(radiator, outcome)
        return outcome

    async def async_correct(
        self,
        radiator: str,
        *,
        reading_id: int | None = None,
        value: object = None,
        reference_value: object = None,
        source: str = "dashboard",
    ) -> Outcome:
        config = self._require_config()
        outcome = self.ledger.correct(
            config,
            radiator,
            now=dt_util.utcnow(),
            tz=self.tz,
            reading_id=reading_id,
            value=None if value is None else as_fraction(value),
            reference_value=None if reference_value is None else as_fraction(reference_value),
            source=source,
        )
        await self._after(radiator, outcome)
        return outcome

    async def async_confirm(self, radiator: str) -> Outcome:
        self._require_config()
        outcome = self.ledger.confirm(radiator, now=dt_util.utcnow())
        await self._after(radiator, outcome)
        return outcome

    async def async_record_monthly(self, month: str, units: object, kwh: object) -> None:
        self._require_config()
        self.ledger.record_monthly(
            month,
            None if units is None else as_fraction(units),
            None if kwh is None else as_fraction(kwh),
            now=dt_util.utcnow(),
        )
        await self._save()
        self.refresh()

    async def _after(self, radiator: str, outcome: Outcome) -> None:
        if outcome.status == "refused":
            return
        self.memory.refused.pop(radiator, None)
        await self._save()
        self.refresh()
        await self.async_write_statistics([radiator])
        await self._async_tick()

    async def async_set_week(self, which: int, value: date) -> None:
        self.memory.weeks[which] = value.isoformat()
        await self._save()
        self.refresh()

    # --- long-term statistics (rule K10) --------------------------------------------------------

    def _recording(self) -> bool:
        return "recorder" in self.hass.config.components and self.report is not None

    def _stopping(self) -> bool:
        """Home Assistant stops, or its recorder has been asked to stop: the recorder stops at
        Home Assistant's final write and then takes no more jobs (issue #142)."""
        if self.hass.is_stopping:
            return True
        if "recorder" not in self.hass.config.components:
            return False
        from homeassistant.components.recorder import get_instance

        # Set by the recorder's thread when it takes its stop task, before its executor stops.
        return bool(getattr(get_instance(self.hass), "stop_requested", False))

    async def async_write_statistics(self, radiators: list[str], *, clear: bool = True) -> None:
        """Write a radiator's statistics anew from the ledger: cleared, then every point. A new
        reading by radio adds its points without clearing, so that the finer values of the
        telegrams between the daily readings stay; a correction clears them with the rest."""
        if not self._recording():
            return
        from homeassistant.components.recorder import get_instance

        instance = get_instance(self.hass)
        await instance.async_db_ready
        for radiator in radiators:
            if clear:
                instance.async_clear_statistics([statistic_id(radiator)])
            self._add_statistics(radiator)

    def _add_finer(self, radiator: str, serial: str, at: datetime, value: Fraction) -> None:
        """A telegram's current value as the statistics' point of its hour: the units counted
        up to the newest reading plus what the display counted since (work package 30). A value
        below that reading's (a reference date passed) waits for the next reading, and so does
        the value of an allocator that did not take the newest reading (an exchange since): it
        counts from another start. A telegram held as the period before (``Decision.held``)
        never comes here."""
        if not self._recording() or self.config is None:
            return
        assert self.report is not None  # noqa: S101  (checked by _recording)
        active = self.ledger.active(radiator)
        found = self.config.radiator(radiator)
        taken = (
            found.device_on(active[-1].time.astimezone(self.tz).date())
            if found is not None and active
            else None
        )
        if taken is None or taken.serial != serial:
            return
        points = model.statistic_points(self.report.chains[radiator])
        if not points:
            return
        last = points[-1]
        hour = at.astimezone(last.hour.tzinfo).replace(minute=0, second=0, microsecond=0)
        if hour < last.hour or value < last.state:
            return
        self._write_points(radiator, [model.Point(hour, value, last.total + value - last.state)])

    def _add_statistics(self, radiator: str) -> None:
        assert self.report is not None  # noqa: S101  (checked by _recording)
        points = model.statistic_points(self.report.chains[radiator])
        if points:
            self._write_points(radiator, points)

    def _write_points(self, radiator: str, points: list[model.Point]) -> None:
        from homeassistant.components.recorder.models import (
            StatisticData,
            StatisticMeanType,
            StatisticMetaData,
        )
        from homeassistant.components.recorder.statistics import (
            async_add_external_statistics,
        )

        metadata = StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"{self._name(radiator)} units",
            source=DOMAIN,
            statistic_id=statistic_id(radiator),
            unit_class=None,
            unit_of_measurement="units",
        )
        async_add_external_statistics(
            self.hass,
            metadata,
            [
                StatisticData(start=point.hour, state=float(point.state), sum=float(point.total))
                for point in points
            ],
        )

    async def async_rebuild_statistics(self) -> None:
        """Write the statistics of every radiator whose statistics are missing (rule K10)."""
        if not self._recording() or self.config is None:
            return
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import (
            get_last_statistics,
        )

        instance = get_instance(self.hass)
        await instance.async_db_ready
        for radiator in self.config.radiators:
            identifier = statistic_id(radiator.id)
            found = await instance.async_add_executor_job(
                get_last_statistics, self.hass, 1, identifier, False, {"sum"}
            )
            if not found.get(identifier):
                self._add_statistics(radiator.id)

    # --- reminders (rule K11, concept section 15.3) ---------------------------------------------

    def notify_target(self) -> str | None:
        """The companion app's notify action in the helper, the only kind that carries actions."""
        if self.config is None or self.config.readings_by == "dashboard":
            return None
        state = self.hass.states.get(NOTIFY_HELPER)
        given = state.state.strip() if state is not None else ""
        if given in ("", "unknown", "unavailable"):
            return None
        full = given if "." in given else f"notify.{given}"
        return full if full.startswith("notify.mobile_app_") and len(full) > 18 else None

    async def _async_tick(self, _now: datetime | None = None) -> None:
        """Send what is due, take back what is answered; one check at a time."""
        try:
            async with self._tick_lock:
                await self._async_check_reminders()
        finally:  # reminders that fail do not keep the radio from being tried again
            await self._async_check_radio()

    async def _async_check_radio(self) -> None:
        """The radio's problems that come with time alone (an allocator unheard, or sending the
        period before, for a day), and, should ``_on_mqtt_connection`` not have succeeded, MQTT set
        up after the costs started: subscribed then, without a reload of the costs."""
        if self.radio is None:
            return
        if self._radio_problem is not None:
            await self._async_subscribe_radio()
        elif self.radio.problems(dt_util.utcnow(), self.tz) != self._radio_shown:
            self.refresh()

    async def _async_check_reminders(self) -> None:
        if self.config is None or self.report is None or self._has_stopped():
            return
        now = dt_util.utcnow()
        if now.astimezone(self.tz).date() != self._day:
            self.refresh()
        assert self.report is not None  # noqa: S101  (refresh keeps it with a configuration)
        due = report.due_radiators(self.config, self.ledger, now, self.tz)
        local = now.astimezone(self.tz)
        month = f"{local.year:04d}-{local.month:02d}"
        target = self.notify_target()
        changed = False
        if self.memory.together not in (None, month) and due:
            await self._async_remove_together()  # a new month asks anew
            changed = True
        if target is not None:
            summary = self._summary_set()
            new: list[str] = []
            for radiator in due:
                again = self.memory.postponed.get(radiator)
                if again is not None and datetime.fromisoformat(again) > now:
                    continue
                if again is None and self.memory.sent.get(radiator) == month:
                    continue
                # While the month's one request is out, it stands for every radiator, also one
                # that waits for a retry and with the summary's time emptied since (K11).
                out = self.memory.together == month
                if again is None and (summary or out):
                    if out or self._tries(radiator, month, now) is not None:
                        new.append(radiator)
                    continue
                changed |= await self._async_request(target, radiator, month, again, now)
                if self._has_stopped():
                    return  # the next runtime asks for the others; ``async_stop`` saves
            if new:
                changed |= await self._async_ask_together(new, month, now)
            for radiator in [r for r in self.memory.postponed if r not in due]:
                del self.memory.postponed[radiator]  # answered meanwhile
                changed = True
        for radiator, (failed_in, _attempts, _next) in list(self.memory.unsent.items()):
            if radiator not in due or failed_in != month:
                del self.memory.unsent[radiator]
                changed = True
        changed |= self._list_due(due, month, target, now)
        changed |= await self._async_keep_together()
        changed |= self._persistent_references(target)
        if changed:
            await self._save()

    async def _async_request(
        self, target: str, radiator: str, month: str, again: str | None, now: datetime
    ) -> bool:
        """One radiator's request (``again``: the postponement that ran out); whether what is
        remembered changed. A request that certainly did not leave is tried again, a few times
        with growing waits and only by day; one that may have arrived is never asked a second
        time, so no month asks twice (K11). Either way, one that is not tried again is listed in
        Home Assistant (``_list_due``)."""
        attempts = self._tries(radiator, month, now)
        if attempts is None:
            return False
        asked = self._was_asked(radiator, month)
        self._remember_asked(radiator, month)  # before it leaves: the answer may be quicker
        handed = await self._send_request(target, radiator, month, trace=not attempts)
        if handed is Handed.NO and not asked:
            self.memory.asked[radiator].remove(month)
        # "Later" pressed while it was on its way: asked again then, so nothing is marked.
        if self.memory.postponed.get(radiator) != again:
            return False
        attempts += 1
        if handed is Handed.NO and self._try_again(radiator, month, attempts, now):
            return True
        self.memory.sent[radiator] = month
        self.memory.postponed.pop(radiator, None)
        if handed is Handed.YES:
            self.memory.unsent.pop(radiator, None)
        else:
            self._give_up(radiator, month, attempts)
        return True

    def _tries(self, radiator: str, month: str, now: datetime) -> int | None:
        """How often the radiator's request of ``month`` has failed so far; ``None`` while the
        next try has to wait."""
        failed_in, attempts, retry = self.memory.unsent.get(radiator, (month, 0, None))
        if failed_in != month or retry is None:
            return 0  # a new month, or one given up and asked again since "Later"
        if (
            datetime.fromisoformat(retry) > now
            or not RETRY_FROM_HOUR <= now.astimezone(self.tz).hour < RETRY_BEFORE_HOUR
        ):
            return None
        return int(attempts)

    def _try_again(self, radiator: str, month: str, attempts: int, now: datetime) -> bool:
        """Note when a request that certainly did not leave is tried next; whether it is."""
        if attempts > len(RETRY_AFTER):
            return False
        following = (now + RETRY_AFTER[attempts - 1]).isoformat()
        self.memory.unsent[radiator] = [month, attempts, following]
        return True

    def _give_up(self, radiator: str, month: str, attempts: int) -> None:
        """Not sent again this month: ``_list_due`` lists it in Home Assistant."""
        self.memory.unsent[radiator] = [month, attempts, None]
        _LOGGER.warning(
            "The request for %s is not sent to the phone again this month; Home Assistant lists it",
            radiator,
        )

    def _list_due(self, due: list[str], month: str, target: str | None, now: datetime) -> bool:
        """The persistent reminder: every radiator due where no phone is asked, else those whose
        request failed for good. Whether what is remembered changed."""
        if self.memory.together is not None:
            return False
        if target is None:
            listed = due
        else:
            listed = [r for r in due if (kept := self.memory.unsent.get(r)) and kept[2] is None]
        # A failed request is shown again after a restart, which empties the notifications.
        unshown = target is not None and bool(listed) and not self._listed
        if (
            not unshown
            and listed == self.memory.shown
            and (not listed or self.memory.shown_month == month)
        ):
            return False
        self.memory.shown_month = month
        if listed:
            persistent_notification.async_create(
                self.hass,
                self._say(self._reminder_text(listed, now)),
                self._say(say("title_due")),
                REMINDER_ID,
            )
        else:
            persistent_notification.async_dismiss(self.hass, REMINDER_ID)
        self._listed = True
        self.memory.shown = list(listed)
        return True

    # --- one request for all readings (work package 100, step 3) --------------------------------

    def _summary_set(self) -> bool:
        """Whether the month's requests go as one message that can wait: the daily summary has
        its time, and the script that carries the message is there. During a start the script
        may not be there yet, so it counts as missing only once Home Assistant runs."""
        state = self.hass.states.get(SUMMARY_HELPER)
        return (
            state is not None
            and _SUMMARY_TIME.fullmatch(state.state) is not None
            and (
                self.hass.state is not CoreState.running
                or self.hass.services.has_service("script", NOTIFY_SCRIPT)
            )
        )

    async def _async_ask_together(self, radiators: list[str], month: str, now: datetime) -> bool:
        """Ask for ``radiators`` with the month's one message; whether that changed anything.
        While it is out, it stands for them too. A message the script did not take is tried
        again like a radiator's own request, and then listed in Home Assistant."""
        if self.memory.together is None:
            if self.hass.state is not CoreState.running:
                return False  # the script's copy may not be heard yet: the start's check sends it
            button = {"action": "URI", "title": self._say(say("enter_value")), "uri": VIEW_PATH}
            try:
                await self.hass.services.async_call(
                    "script",
                    NOTIFY_SCRIPT,
                    {
                        "title": self._say(say("title_due")),
                        "message": self._say(say("due_together")),
                        "notification_id": REMINDER_ID,
                        "tag": REMINDER_ID,
                        "actions": [button],
                        "later": True,
                    },
                    blocking=True,
                )
            except Exception:
                tries = {radiator: self._tries(radiator, month, now) or 0 for radiator in radiators}
                _LOGGER.warning(
                    "Sending the request for the readings failed", exc_info=not any(tries.values())
                )
                for radiator, attempts in tries.items():
                    if not self._try_again(radiator, month, attempts + 1, now):
                        self.memory.sent[radiator] = month
                        self._give_up(radiator, month, attempts + 1)
                return True
            self.memory.together = month
            self._listed = False
        for radiator in radiators:
            self.memory.sent[radiator] = month
            self.memory.unsent.pop(radiator, None)
            self._remember_asked(radiator, month)
        return True

    def _remember_asked(self, radiator: str, month: str) -> None:
        """The phone is asked for the radiator's reading of ``month``: its answer counts."""
        months = [m for m in self.memory.asked.get(radiator, []) if m != month]
        self.memory.asked[radiator] = [*months, month][-MONTHS_ASKED:]

    async def _async_keep_together(self) -> bool:
        """While the one request is out: its notification lists the radiators not yet read, and
        it is removed once all are."""
        sent_in = self.memory.together
        if sent_in is None or self.config is None or self.hass.state is not CoreState.running:
            return False
        unread: list[str] = []
        if (day := self.config.reminder.day) is not None:
            year, number = map(int, sent_in.split("-"))
            end = datetime.combine(date(year, number, day), time.max, tzinfo=self.tz)
            unread = report.due_radiators(self.config, self.ledger, end, self.tz)
        if not unread:
            await self._async_remove_together()
            return True
        if self._listed and unread == self.memory.shown:
            return False
        persistent_notification.async_create(
            self.hass,
            self._say(self._reminder_text(unread, dt_util.utcnow())),
            self._say(say("title_due")),
            REMINDER_ID,
        )
        self._listed = True
        self.memory.shown, self.memory.shown_month = unread, sent_in
        return True

    async def _async_remove_together(self) -> None:
        """Take the one request back: the notification, with it the copy that still waits for
        the daily summary, and the one on the phone."""
        persistent_notification.async_dismiss(self.hass, REMINDER_ID)
        if self.hass.services.has_service("script", CLEAR_SCRIPT):
            try:
                await self.hass.services.async_call(
                    "script", CLEAR_SCRIPT, {"tag": REMINDER_ID}, blocking=True
                )
            except Exception:  # the notification is gone; nothing else may stop for this
                _LOGGER.warning("Removing the request for the readings failed", exc_info=True)
        self.memory.together = None
        self.memory.shown, self.memory.shown_month = [], None

    def _persistent_references(self, target: str | None) -> bool:
        """Without a phone: one persistent request per radiator whose reference-date value is
        missing; taken back once it is entered."""
        assert self.report is not None  # noqa: S101
        needed = [
            radiator
            for radiator, shown in self.report.radiators.items()
            if shown.attributes.get("reference_value_needed")
        ]
        wanted = [] if target is not None else needed
        changed = False
        for radiator in self.memory.references:
            if radiator not in wanted:
                persistent_notification.async_dismiss(
                    self.hass, REFERENCE_ID.format(radiator=radiator)
                )
                changed = True
        for radiator in wanted:
            if radiator not in self.memory.references:
                days = Joined(
                    [
                        Date(date.fromisoformat(day))
                        for day in self.report.radiators[radiator].attributes[
                            "reference_value_needed"
                        ]
                    ]
                )
                persistent_notification.async_create(
                    self.hass,
                    self._say(
                        say(
                            "reference_persistent",
                            name=markdown_text(self._name(radiator)),
                            days=days,
                            path=VIEW_PATH,
                        )
                    ),
                    self._say(say("title_reference")),
                    REFERENCE_ID.format(radiator=radiator),
                )
                changed = True
        self.memory.references = wanted
        return changed

    def _old_reading(self, radiator: str, now: datetime) -> date | None:
        """The day of the radiator's last reading when that is more than a month ago (K10)."""
        latest = self.ledger.latest(radiator)
        if latest is not None and now - latest.time > timedelta(days=31):
            return latest.time.astimezone(self.tz).date()
        return None

    def _say(self, sentence: str) -> str:
        """A sentence in the setting's language, read as the message is made."""
        return written(sentence, current(self.hass))

    def _reminder_text(self, due: list[str], now: datetime) -> str:
        """The persistent reminder, which is read as Markdown."""
        names = {radiator: markdown_text(self._name(radiator)) for radiator in due}
        lines = [
            say("due_line_last", name=names[radiator], day=Date(day))
            if (day := self._old_reading(radiator, now))
            else say("due_line", name=names[radiator])
            for radiator in due
        ]
        return say("due", path=VIEW_PATH, lines=Joined(lines, "\n"))

    def _device_serial(self, radiator: str) -> str:
        assert self.config is not None  # noqa: S101
        found = self.config.radiator(radiator)
        device = found.device_on(dt_util.now(self.tz).date()) if found else None
        return device.serial if device else "?"

    async def _notify(
        self, target: str, title: str, message: str, data: dict[str, Any], *, trace: bool = True
    ) -> Handed:
        """Send a message to the phone, through ``cave_push`` where it is there, which repeats a
        push that fails (the phone app's action itself reports none). Not through
        ``script.cave_notify``, whose copy keeps no text field."""
        sent = {"title": self._say(title), "message": self._say(message), "data": data}
        domain, service = target.split(".", 1)
        pushed = self.hass.states.is_state(PUSH_READY, "on")
        if pushed:
            domain, service = PUSH_DOMAIN, PUSH_SEND
            sent = {"action": target, "data": sent}
        try:
            await self.hass.services.async_call(domain, service, sent, blocking=True)
        except Exception as err:  # a wrong helper or an app that went away must not stop anything
            _LOGGER.warning("Sending the reading request to %s failed", target, exc_info=trace)
            # A name that ``cave_push``'s schema refuses is refused before it has taken anything.
            if isinstance(err, ServiceNotFound | vol.Invalid):
                return Handed.NO
            # Any other error that cave_push lets through, it repeats itself.
            return Handed.YES if pushed else Handed.UNSURE
        return Handed.YES

    def _actions(self, radiator: str, month: str) -> list[dict[str, str]]:
        return [
            {
                "action": f"{ACTION_READING}{radiator}|{month}",
                "title": self._say(say("enter_value")),
                "behavior": "textInput",
                "textInputButtonTitle": self._say(say("save")),
                "textInputPlaceholder": self._say(say("current_value")),
            },
            {"action": f"{ACTION_LATER}{radiator}|{month}", "title": self._say(say("later"))},
        ]

    async def _send_request(
        self,
        target: str,
        radiator: str,
        month: str,
        why: str | None = None,
        *,
        trace: bool = True,
    ) -> Handed:
        message = say("request", name=self._name(radiator), serial=self._device_serial(radiator))
        if day := self._old_reading(radiator, dt_util.utcnow()):
            message = say("request_last", request=message, day=Date(day))
        if why:
            message = say("not_recorded", why=why, message=message)
        return await self._notify(
            target,
            say("title_reading"),
            message,
            {"tag": f"cave_costs_{radiator}", "actions": self._actions(radiator, month)},
            trace=trace,
        )

    def _was_asked(self, radiator: str, month: str) -> bool:
        """Whether the phone was asked for this radiator's reading of ``month``. An answer to that
        counts whenever it comes and as often as it comes: a second one is a further reading,
        which passes the same checks as one entered on the costs view."""
        return month in self.memory.asked.get(radiator, [])

    def _open_reference(self, radiator: str, reading_id: str) -> bool:
        """Whether this reading waits for its reference-date value. One that is completed is
        superseded by an entry of its own, so its number waits for nothing any more."""
        assert self.config is not None  # noqa: S101  (checked by the caller)
        found = self.config.radiator(radiator)
        assert found is not None  # noqa: S101  (checked by the caller)
        return _READING_ID.fullmatch(reading_id) is not None and int(reading_id) in {
            reading.id
            for _instant, reading in self.ledger.missing_reference_values(
                self.config, found, self.tz
            )
        }

    async def _async_on_action(self, event: Event) -> None:
        """An answer to a request on the phone. It counts for a request that was sent, and
        enters nothing else."""
        action = event.data.get("action")
        if not isinstance(action, str):
            return
        for prefix in (ACTION_READING, ACTION_LATER, ACTION_REFERENCE):
            if action.startswith(prefix):
                break
        else:
            return
        radiator, _sep, argument = action.removeprefix(prefix).partition("|")
        if self.config is None or self.config.radiator(radiator) is None:
            return
        target = self.notify_target()
        counts = self._open_reference if prefix == ACTION_REFERENCE else self._was_asked
        if not counts(radiator, argument):
            _LOGGER.info("%s: an answer from the phone to no request that was sent", radiator)
            if prefix != ACTION_LATER and target is not None:
                await self._notify(
                    target,
                    say("title_reading"),
                    say("not_asked", name=self._name(radiator)),
                    {"tag": f"cave_costs_{radiator}", "url": VIEW_PATH, "clickAction": VIEW_PATH},
                )
            return
        if prefix == ACTION_LATER:
            if radiator not in report.due_radiators(
                self.config, self.ledger, dt_util.utcnow(), self.tz
            ):
                return  # read meanwhile: nothing to ask again for
            self.memory.postponed[radiator] = (dt_util.utcnow() + POSTPONE).isoformat()
            await self._save()
            return
        value = parse_reply(event.data.get("reply_text"))
        typed = event.time_fired
        if value is None:
            outcome = Outcome(
                "refused", say("not_a_number", reply=_reply_shown(event.data.get("reply_text")))
            )
        elif prefix == ACTION_READING:
            outcome = await self.async_record(
                radiator, value, at=typed, source="phone", asked_for=argument
            )
        else:
            outcome = await self.async_correct(
                radiator, reading_id=int(argument), reference_value=value, source="phone"
            )
        await self._answer(target, radiator, prefix, argument, outcome)

    async def _answer(
        self, target: str | None, radiator: str, prefix: str, argument: str, outcome: Outcome
    ) -> None:
        """Tell the phone what became of the value: taken back, held, or refused and why."""
        if outcome.status == "refused":
            self.memory.refused[radiator] = outcome.reason
            await self._save()
            self.refresh()
            if target is None:
                return
            if prefix == ACTION_REFERENCE:
                await self._send_reference(target, radiator, argument, outcome.reason)
            else:
                await self._send_request(target, radiator, argument, outcome.reason)
            return
        if target is None:
            return
        await self._notify(
            target, "clear_notification", "clear_notification", {"tag": f"cave_costs_{radiator}"}
        )
        if outcome.status == "held":
            await self._notify(
                target,
                say("title_held"),
                say("held", name=self._name(radiator), reason=outcome.reason),
                {"tag": f"cave_costs_{radiator}", "url": VIEW_PATH, "clickAction": VIEW_PATH},
            )
        elif outcome.needs_reference and outcome.reading is not None:
            await self._send_reference(target, radiator, str(outcome.reading.id))

    async def _send_reference(
        self, target: str, radiator: str, reading_id: str, why: str | None = None
    ) -> None:
        message = say("reference", name=self._name(radiator))
        if why:
            message = say("not_recorded", why=why, message=message)
        await self._notify(
            target,
            say("title_reference"),
            message,
            {
                "tag": f"cave_costs_{radiator}",
                "actions": [
                    {
                        "action": f"{ACTION_REFERENCE}{radiator}|{reading_id}",
                        "title": self._say(say("enter_value")),
                        "behavior": "textInput",
                        "textInputButtonTitle": self._say(say("save")),
                        "textInputPlaceholder": self._say(say("reference_value")),
                    }
                ],
            },
        )
