"""The rules of concept section 17.3 for one machine, without Home Assistant.

Every function takes the time (seconds since the Unix epoch) and the readings as arguments, and
answers with what is to be done (``Notify``, ``Dismiss``, ``Save``); ``runtime.py`` feeds Home
Assistant's states in and carries the answers out. All times count from the readings' changes,
never from polls: a reading that does not change is held, as a plug that refreshes its power only
every ``refresh`` seconds holds it (concept section 17.2).

* **L2 Running.** Idle (or done, or stopped), a machine is running once its power has been at or
  above ``start_power`` for ``start_after``. The run started when the power first reached
  ``start_power``, and its energy counts from the reading of that moment.
* **L3 Done.** A running machine waits for its end while its power is below ``stop_power``; the
  waiting began when it first fell below. Before the run has lasted ``min_run`` a reading at or
  above ``stop_power`` ends the waiting; after that, a rise ends it only once it has lasted longer
  than ``ignore_short``, so that a program's pause and a dryer's crease protection do not count.
  When the waiting has lasted ``stop_after``, the run has ended: the end is when the waiting began.
  A rise that is under way then and not yet longer than ``ignore_short`` does not hold that back
  while it stays below ``start_power`` (a dryer's crease protection delays no "done"); one at or
  above ``start_power`` may be the program going on after a pause shorter than ``stop_after``, so
  the end waits until the rise is over or has lasted longer than ``ignore_short``. A run that
  ends before ``min_run`` is no run: the machine is idle again and nothing is said (but see L15).
* **L4 Tell once.** A run that ended is done: one notification with its duration and energy, and
  the button "Emptied"; with ``remind_after``, the same again every ``remind_after`` until it is
  emptied, at most ``REMINDERS`` times. Done becomes idle when "Emptied" is pressed, when the next
  run starts, or ``HOLD`` after the end. With ``off_power``, a done or stopped machine that is
  switched off is idle too, as if emptied: its power has been below ``off_power`` for two
  refreshes, after a reading at or above it since the run was told (the one held at that moment
  counts). A machine that draws less from then on stays done: nobody has been there. An unknown
  reading counts as neither, and the two refreshes begin again after it.
* **L5 No guessing.** While the power is unknown nothing starts or ends, and the waiting of L3
  begins again when the power reads again. An energy counter that goes down during a run gives an
  unknown energy for it, never a negative one.
* **L6 Stopped is not done.** A run during which the plug's switch was off, or the power was
  unknown for longer than ``refresh`` and at least ``MIN_LOSS``, ends as ``stopped``: the
  notification says why. Only a change from a known reading to an unknown one is such a loss: a
  reading that is unknown when the rules start (Home Assistant starting) is not.
* **K13 to K15, the price.** Where a price entity is named, a run is priced when it ends, at
  the price of that moment (``PriceNow``); without one, or without its energy, it has no euros
  and ``not_priced`` says why, and the message is the one without a price. Without a price entity
  nothing of this happens.
* **L7 Restarts.** ``stored()`` and ``StoredMachine.from_dict`` keep the phase, the run's start,
  its energy at the start and what the run has seen, also whether an ended one was seen on
  (L4); L3's waiting and L4's two refreshes begin again after a restart.
* **L8 The plug's limit.** A power above ``max_power`` for two refreshes raises the problem, with
  one notification; it ends once the power has been at or below the limit for two refreshes.
  Nothing is switched (L1): this module has no action that could.
* **L15 A short run**, only with ``tell_short_run``. A run that ended before ``min_run``, whose
  dryer is still switched on, is told once. It stays no run: the machine is idle and nothing is
  listed (Y6). A dryer with a moisture sensor ends like this when the laundry is dry already, so
  the message never says that it broke off: begun within ``SOON`` of the end of a run that was
  done, it says the laundry is probably dry; else to check the dryer. Nothing is said after an
  unknown reading or a restart until the program is heard drawing ``start_power`` again: when the
  machine stood still is not known then. The message goes at the next run or ``HOLD`` after it was
  sent.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any, Final

from .const import EMPTIED_ACTION
from .language import Num
from .schema import MachineConfig
from .texts import say

_LOGGER = logging.getLogger(__name__)

# A done or stopped machine is idle again this long after its end (L4).
HOLD: Final = 12 * 3600.0
# At most this many reminders (L4).
REMINDERS: Final = 3
# A loss of the plug ends a run as stopped (L6) once it has lasted longer than a refresh, and at
# least this long: a plug that reports within seconds loses its Wi-Fi now and then for a minute or
# so (Home Assistant's Shelly integration tries again every 60 seconds), which hides no program's
# end; with a FRITZ!Box's refresh of two minutes it is the refresh.
MIN_LOSS: Final = 120.0
# A rise ends L3's waiting once it has lasted longer than ``ignore_short``: the moment after.
_AFTER: Final = 0.001
# L15: a short run begun this long after a done run at most is a "bit more, to be sure".
SOON: Final = 3600.0


class Phase(StrEnum):
    """A machine's phase; its sensor shows ``idle`` as unknown while the power is unknown."""

    IDLE = "idle"
    RUNNING = "running"
    DONE = "done"
    STOPPED = "stopped"


class Reason(StrEnum):
    """Why a run ended as ``stopped`` (L6)."""

    SWITCHED_OFF = "switched_off"
    UNREACHABLE = "unreachable"


@dataclass(frozen=True, slots=True)
class Notify:
    """Send a notification under ``key`` (``cave_laundry_<key>``), with buttons for the phone
    app as (action, title)."""

    key: str
    message: str
    buttons: tuple[tuple[str, str], ...] = ()
    tv: bool = False
    """Also shown on the TV while it is on (concept section 23.2, F14): a machine that is done or
    may have stopped, not a reminder and not an overload."""
    later: bool = False
    """It can wait for the daily summary (concept section 6)."""


@dataclass(frozen=True, slots=True)
class Dismiss:
    """Remove the notification under ``key`` from the UI."""

    key: str


@dataclass(frozen=True, slots=True)
class Save:
    """Store what outlasts a restart (L7)."""


type Action = Notify | Dismiss | Save


def _moment(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


@dataclass(slots=True)
class StoredMachine:
    """What outlasts a restart (L7): the phase and the current or last run."""

    phase: Phase = Phase.IDLE
    started: float | None = None
    energy_start: float | None = None  # kWh, the counter at the start
    energy_last: float | None = None  # kWh, the counter's last reading during the run
    energy_unknown: bool = False  # the counter went down during the run
    switched_off: bool = False  # the switch was off during the run
    lost_from: float | None = None  # the first loss longer than a refresh during the run
    lost_to: float | None = None
    lost_since: float | None = None  # a loss under way
    finished: float | None = None  # when the run ended: when L3's waiting began
    ended: float | None = None  # when that was decided and told
    energy: float | None = None  # kWh used by the run that ended
    euros: float | None = None  # what that cost, priced at its end (K14)
    not_priced: str | None = None  # why it has no euros, where a price is named
    reason: Reason | None = None
    reminders: int = 0
    seen_on: bool = False  # at or above off_power since the run ended
    done_at: float | None = None  # L15: the end of the last run, if it was done; kept
    short_told: float | None = None  # L15: when a short run's message, still there, was sent

    def to_dict(self) -> dict[str, Any]:
        """As stored: plain JSON values."""
        data = asdict(self)
        data["phase"] = self.phase.value
        data["reason"] = None if self.reason is None else self.reason.value
        return data

    @classmethod
    def from_dict(cls, data: object, now: float) -> StoredMachine:
        """Read what ``to_dict`` wrote. Raises ``ValueError`` for what cannot be read. A moment
        further ahead than now (a clock that was ahead) counts as now."""
        if not isinstance(data, dict):
            raise ValueError("a machine's stored state is not a mapping")
        result = cls(phase=Phase(data.get("phase", "idle")))
        for item in fields(cls):
            name = item.name
            if name in ("phase", "reason") or name not in data:
                continue
            value = data[name]
            if name in ("energy_unknown", "switched_off", "seen_on"):
                if not isinstance(value, bool):
                    raise ValueError(f"{name} is not true or false")
                setattr(result, name, value)
            elif name == "not_priced":
                if value is not None and not isinstance(value, str):
                    raise ValueError("not_priced is not a text")
                result.not_priced = value
            elif name == "reminders":
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ValueError("reminders is not a count")
                result.reminders = min(value, REMINDERS)
            elif value is not None:
                number = _moment(value)
                if number is None:
                    raise ValueError(f"{name} is not a number")
                setattr(result, name, number)
        if data.get("reason") is not None:
            result.reason = Reason(data["reason"])
        moments = ("started", "lost_from", "lost_to", "lost_since", "finished", "ended")
        for name in (*moments, "done_at", "short_told"):
            moment = getattr(result, name)
            if moment is not None and moment > now:
                setattr(result, name, now)
        if result.phase is not Phase.IDLE and result.started is None:
            raise ValueError("a run without its start")
        if result.phase in (Phase.DONE, Phase.STOPPED) and result.ended is None:
            raise ValueError("an ended run without its end")
        return result


def duration_text(seconds: float) -> str:
    """``1 h 42 min``, ``42 min``, ``2 h``: whole minutes, rounded."""
    minutes = max(round(seconds / 60), 0)
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return say("minutes", minutes=minutes)
    if minutes:
        return say("hours_minutes", hours=hours, minutes=minutes)
    return say("hours", hours=hours)


def energy_text(kwh: float | None) -> str:
    """``0.9 kWh``, or that it is not known."""
    return say("energy_unknown") if kwh is None else say("energy", kwh=Num(kwh, ".1f"))


type PriceNow = Callable[[], tuple[float | None, str | None]]
"""The electricity price of this moment in EUR/kWh, or ``None`` and why there is none."""


MAX_PRICE: Final = 100.0
"""EUR/kWh: a price beyond this either way is a fault of its source, not a tariff."""


def cost(kwh: float, price: float) -> float:
    """What ``kwh`` cost at ``price``, in euros, rounded once to cents, half up (K5)."""
    euros = Decimal(repr(round(kwh, 6))) * Decimal(repr(round(price, 6)))
    rounded = float(euros.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return rounded or 0.0  # never "-0.00"


def emptied_action(machine_id: str, ended: float) -> str:
    """The phone app's action of the button "Emptied" for the run that ended at ``ended``."""
    return f"{EMPTIED_ACTION}:{machine_id}|{int(ended)}"


@dataclass(slots=True)
class _Live:
    """What the rules follow between restarts and do not store."""

    watts: float | None = None
    energy_now: float | None = None
    switch_on: bool | None = None
    above_since: float | None = None  # L2: power at or above start_power since
    energy_candidate: float | None = None  # the counter when it reached start_power
    wait_since: float | None = None  # L3: below stop_power since
    rise_since: float | None = None  # L3: a rise after min_run under way since
    over_since: float | None = None  # L8: above max_power since
    under_since: float | None = None  # L8: at or below max_power since, while raised
    off_since: float | None = None  # L4: below off_power since, once seen on
    problem: bool = False
    problem_watts: float | None = None
    since: float | None = None  # when the phase began, for the dashboard
    witnessed: bool = False  # L15: the program was heard, and no reading missed since


class MachineLogic:
    """The rules for one machine and its plug."""

    def __init__(
        self,
        config: MachineConfig,
        refresh: float,
        stored: StoredMachine | None = None,
        format_time: Callable[[float], str] = lambda moment: f"{moment:.0f}",
        price: PriceNow | None = None,
    ) -> None:
        """Start from what was stored; L3's waiting begins anew (L7)."""
        self.config = config
        self.refresh = refresh
        self.loss_limit = max(refresh, MIN_LOSS)
        self.run = stored if stored is not None else StoredMachine()
        self.live = _Live()
        self._format_time = format_time
        self._price = price
        run = self.run
        if run.phase is Phase.RUNNING:
            self.live.since = run.started
        elif run.phase in (Phase.DONE, Phase.STOPPED):
            self.live.since = run.ended

    # --- what the entities show ---------------------------------------------------------------

    @property
    def key(self) -> str:
        """The key of the machine's notification."""
        return self.config.id

    @property
    def overload_key(self) -> str:
        """The key of L8's notification."""
        return f"{self.config.id}_overload"

    @property
    def state(self) -> str | None:
        """``idle``, ``running``, ``done`` or ``stopped``; ``None`` (unknown) while idle with an
        unknown power."""
        if self.run.phase is Phase.IDLE and self.live.watts is None:
            return None
        return self.run.phase.value

    @property
    def watts(self) -> float | None:
        """The power as last read."""
        return self.live.watts

    @property
    def problem(self) -> bool:
        """L8's problem stands."""
        return self.live.problem

    @property
    def problem_messages(self) -> list[str]:
        """What L8's problem is, for the problem sensor."""
        return [self._overload_message()] if self.live.problem else []

    @property
    def since(self) -> float | None:
        """When the current phase began, as far as it is known."""
        return self.live.since

    def duration(self) -> float | None:
        """The length of the last run that ended; ``None`` while one runs or none has."""
        run = self.run
        if run.phase is Phase.RUNNING or run.started is None or run.finished is None:
            return None
        return run.finished - run.started

    def running_for(self, now: float) -> float | None:
        """How long the current run has lasted, while it runs."""
        if self.run.phase is not Phase.RUNNING or self.run.started is None:
            return None
        return max(now - self.run.started, 0.0)

    def stored(self) -> StoredMachine:
        """What outlasts a restart (L7)."""
        return self.run

    # --- what is heard ------------------------------------------------------------------------

    def power(self, now: float, watts: float | None) -> list[Action]:
        """A new power reading in W, or ``None`` for an unknown one (L5)."""
        live, run, limits = self.live, self.run, self.config.thresholds
        actions: list[Action] = []
        if watts is None or not math.isfinite(watts):
            if live.watts is not None and run.phase is Phase.RUNNING and run.lost_since is None:
                run.lost_since = now  # a loss begins (L6)
                actions.append(Save())
            live.watts = None
            live.above_since = live.wait_since = live.rise_since = None
            live.over_since = live.under_since = live.off_since = None
            live.witnessed = False  # when the machine stands still may be missed (L15)
            return actions + self._evaluate(now)
        if run.lost_since is not None:
            long_loss = now - run.lost_since > self.loss_limit
            if run.phase is Phase.RUNNING and long_loss and run.lost_from is None:
                run.lost_from, run.lost_to = run.lost_since, now
            run.lost_since = None
            actions.append(Save())
        live.watts = watts
        if watts >= limits.start_power:
            live.witnessed = True
            if live.above_since is None:
                live.above_since = now
                live.energy_candidate = live.energy_now
        else:
            live.above_since = None
        if run.phase is Phase.RUNNING:
            if watts < limits.stop_power:
                if live.wait_since is None:
                    live.wait_since = now
                live.rise_since = None
            elif live.wait_since is not None and live.rise_since is None:
                if run.started is not None and now - run.started >= limits.min_run.total_seconds():
                    live.rise_since = now
                else:
                    live.wait_since = None
        if run.phase in (Phase.DONE, Phase.STOPPED) and limits.off_power is not None:
            if watts >= limits.off_power:
                live.off_since = None
                if not run.seen_on:
                    run.seen_on = True
                    actions.append(Save())
            elif run.seen_on and live.off_since is None:
                live.off_since = now
        if watts > self.config.max_power:
            live.under_since = None
            if live.over_since is None:
                live.over_since = now
        else:
            live.over_since = None
            if live.problem and live.under_since is None:
                live.under_since = now
        return actions + self._evaluate(now)

    def energy(self, now: float, kwh: float | None) -> list[Action]:
        """A new reading of the energy counter in kWh, or ``None`` for an unknown one."""
        if kwh is None or not math.isfinite(kwh):
            return []
        live, run = self.live, self.run
        actions: list[Action] = []
        if run.phase is Phase.RUNNING:
            if run.energy_last is not None and kwh < run.energy_last:
                run.energy_unknown = True  # the counter went down: reset or paired again (L5)
            run.energy_last = kwh
            actions.append(Save())
        live.energy_now = kwh
        return actions + self._evaluate(now)

    def switch(self, now: float, on: bool | None) -> list[Action]:
        """The plug's switch as last read; ``None`` for unknown. Read only (L1, L6)."""
        self.live.switch_on = on
        if on is False and self.run.phase is Phase.RUNNING and not self.run.switched_off:
            self.run.switched_off = True
            return [Save(), *self._evaluate(now)]
        return self._evaluate(now)

    def tick(self, now: float) -> list[Action]:
        """Time has passed: what falls due now."""
        return self._evaluate(now)

    def emptied(self, now: float) -> list[Action]:
        """ "Emptied", on the dashboard or the phone: a done or stopped machine is idle (L4)."""
        if self.run.phase not in (Phase.DONE, Phase.STOPPED):
            return []
        return self._idle(now)

    def press(self, now: float, action: str) -> list[Action] | None:
        """The phone app's button: ``None`` when ``action`` is not this machine's "Emptied" of
        the run that ended last, else what it does."""
        run = self.run
        if run.phase not in (Phase.DONE, Phase.STOPPED) or run.ended is None:
            return None
        if action != emptied_action(self.config.id, run.ended):
            return None
        return self._idle(now)

    def next_wakeup(self) -> float | None:
        """The next moment something may fall due without a new reading."""
        live, run, limits = self.live, self.run, self.config.thresholds
        moments: list[float] = []
        if not live.problem and live.over_since is not None:
            moments.append(live.over_since + 2 * self.refresh)
        if live.problem and live.under_since is not None:
            moments.append(live.under_since + 2 * self.refresh)
        if run.phase is Phase.RUNNING:
            if live.rise_since is not None:
                moments.append(live.rise_since + limits.ignore_short.total_seconds() + _AFTER)
            if live.wait_since is not None and not self._holding():
                moments.append(live.wait_since + limits.stop_after.total_seconds())
        elif live.above_since is not None:
            moments.append(live.above_since + limits.start_after.total_seconds())
        if run.short_told is not None:
            moments.append(run.short_told + HOLD)
        if run.phase in (Phase.DONE, Phase.STOPPED) and run.ended is not None:
            moments.append(run.ended + HOLD)
            if live.off_since is not None:
                moments.append(live.off_since + 2 * self.refresh)
            if self._reminder_due_at() is not None:
                moments.append(self._reminder_due_at())  # type: ignore[arg-type]
        return min(moments) if moments else None

    def _tell_short(self) -> bool:
        """L15: whether a run that ended before ``min_run`` is told."""
        live, run, off = self.live, self.run, self.config.thresholds.off_power
        return (
            self.config.tell_short_run
            and live.witnessed
            and not run.switched_off
            and live.switch_on is not False
            and run.lost_from is None
            and live.watts is not None
            and (off is None or live.watts >= off)
        )

    # --- the rules ----------------------------------------------------------------------------

    def _evaluate(self, now: float) -> list[Action]:
        live, run, limits = self.live, self.run, self.config.thresholds
        actions: list[Action] = []
        # L8
        if (
            not live.problem
            and live.over_since is not None
            and now - live.over_since >= 2 * self.refresh
        ):
            live.problem = True
            live.problem_watts = live.watts
            live.under_since = None
            actions.append(Notify(self.overload_key, self._overload_message()))
        elif (
            live.problem
            and live.under_since is not None
            and now - live.under_since >= 2 * self.refresh
        ):
            live.problem = False
            live.under_since = None
        if run.phase is Phase.RUNNING:
            # L3: a rise that lasted longer than ignore_short ends the waiting.
            if (
                live.rise_since is not None
                and now - live.rise_since > limits.ignore_short.total_seconds()
            ):
                live.wait_since = live.rise_since = None
            if (
                live.wait_since is not None
                and not self._holding()
                and now - live.wait_since >= limits.stop_after.total_seconds()
            ):
                actions += self._end(now)
        run = self.run  # L3 may have ended the run, or replaced it by none (min_run)
        # L2
        if (
            run.phase is not Phase.RUNNING
            and live.above_since is not None
            and now - live.above_since >= limits.start_after.total_seconds()
        ):
            actions += self._start(now)
            return actions  # a new run: nothing of L4 is due for it
        # L15
        if run.short_told is not None and now - run.short_told >= HOLD:
            run.short_told = None
            actions += [Dismiss(self.key), Save()]
        # L4
        if run.phase in (Phase.DONE, Phase.STOPPED) and run.ended is not None:
            if now - run.ended >= HOLD or (
                live.off_since is not None and now - live.off_since >= 2 * self.refresh
            ):
                actions += self._idle(now)
            elif (due := self._reminder_due_at()) is not None and now >= due:
                run.reminders += 1
                actions += [self._done_notification(reminder=True), Save()]
        return actions

    def _holding(self) -> bool:
        """A rise under way that is not yet longer than ``ignore_short`` and reaches
        ``start_power``, what L2 counts as a machine running: the end waits until the rise is
        over (then the end stands) or longer than ``ignore_short`` (then the program goes on).
        A rise below ``start_power``, as a dryer's crease protection, holds nothing back."""
        live = self.live
        return (
            live.rise_since is not None
            and live.watts is not None
            and live.watts >= self.config.thresholds.start_power
        )

    def _start(self, now: float) -> list[Action]:
        live, run = self.live, self.run
        actions: list[Action] = []
        if run.phase in (Phase.DONE, Phase.STOPPED) or run.short_told is not None:
            actions.append(Dismiss(self.key))
        started = live.above_since if live.above_since is not None else now
        self.run = StoredMachine(
            phase=Phase.RUNNING,
            started=started,
            energy_start=live.energy_candidate,
            energy_last=live.energy_now,
            switched_off=live.switch_on is False,
            done_at=run.done_at,
        )
        live.wait_since = live.rise_since = None
        live.since = started
        actions.append(Save())
        return actions

    def _end(self, now: float) -> list[Action]:
        live, run = self.live, self.run
        if run.started is None or live.wait_since is None:
            return []  # a run always has its start, and an end its waiting
        finished = live.wait_since
        live.wait_since = live.rise_since = None
        if finished - run.started < self.config.thresholds.min_run.total_seconds():
            return self._no_run(now, run, finished)
        run.finished = finished
        run.ended = now
        live.since = now
        energy = None
        if not run.energy_unknown and run.energy_start is not None and run.energy_last is not None:
            used = run.energy_last - run.energy_start
            energy = used if used >= 0 else None
        run.energy = energy
        self._price_run(run)
        if run.switched_off:
            run.reason = Reason.SWITCHED_OFF
        elif run.lost_from is not None:
            run.reason = Reason.UNREACHABLE
        run.phase = Phase.STOPPED if run.reason is not None else Phase.DONE
        run.done_at = finished if run.phase is Phase.DONE else None
        off_power = self.config.thresholds.off_power
        run.seen_on = off_power is not None and live.watts is not None and live.watts >= off_power
        live.off_since = None
        return [self._done_notification(reminder=False), Save()]

    def _no_run(self, now: float, run: StoredMachine, finished: float) -> list[Action]:
        """No run (L3): idle again, and nothing said but by L15."""
        tell = self._tell_short()
        self.run = StoredMachine(done_at=run.done_at, short_told=now if tell else None)
        self.live.since = now
        if not tell:
            return [Save()]
        started = run.started or 0.0
        soon = run.done_at is not None and 0 <= started - run.done_at <= SOON
        message = say(
            "short_dry" if soon else "short_check",
            name=self.config.name,
            ran=duration_text(finished - started),
        )
        return [Notify(self.key, message, tv=True), Save()]

    def _price_run(self, run: StoredMachine) -> None:
        """K13, K14: a run is priced once, at its end, at the price of that moment; without a
        price or without its energy it has no euros, never zero, and says why. A home that names
        no price entity has neither (K15)."""
        if self._price is None:
            return
        if run.energy is None:
            run.not_priced = "the energy of this run is not known"
            return
        try:
            price, why = self._price()
            if price is None:
                run.not_priced = why
            elif not abs(price) <= MAX_PRICE:
                run.not_priced = f"the price is implausible, beyond {MAX_PRICE:.0f} EUR/kWh"
            else:
                run.euros = cost(run.energy, price)
        except Exception:  # Whatever a price or a counter holds, the run must end.
            _LOGGER.exception("%s: the run could not be priced", self.config.name)
            run.not_priced = "the run could not be priced"

    def _idle(self, now: float) -> list[Action]:
        self.run.phase = Phase.IDLE
        self.run.reminders = 0
        self.live.since = now
        return [Dismiss(self.key), Save()]

    def _reminder_due_at(self) -> float | None:
        run = self.run
        remind = self.config.thresholds.remind_after
        if run.phase is not Phase.DONE or remind is None or run.ended is None:
            return None
        if run.reminders >= REMINDERS:
            return None
        return run.ended + (run.reminders + 1) * remind.total_seconds()

    # --- the texts ----------------------------------------------------------------------------

    def _done_notification(self, *, reminder: bool) -> Notify:
        run = self.run
        started, finished = run.started or 0.0, run.finished or 0.0
        name = self.config.name
        ran = duration_text(finished - started)
        energy = energy_text(run.energy)
        paid = None if run.euros is None else say("cost", euros=Num(run.euros, ".2f"))
        if run.phase is Phase.DONE:
            message = say("done", name=name, ran=ran, energy=energy, cost=paid)
            if reminder:
                message = say("reminder", done=message)
        elif run.reason is Reason.SWITCHED_OFF:
            message = say("stopped_switched_off", name=name, ran=ran, energy=energy, cost=paid)
        else:
            message = say(
                "stopped_unreachable",
                name=name,
                start=self._format_time(run.lost_from or 0.0),
                end=self._format_time(run.lost_to or 0.0),
                ran=ran,
                energy=energy,
                cost=paid,
            )
        ended = run.ended or 0.0
        buttons = ((emptied_action(self.config.id, ended), say("emptied")),)
        return Notify(self.key, message, buttons, tv=not reminder)

    def _overload_message(self) -> str:
        watts = self.live.problem_watts
        reading = None if watts is None else say("overload_reading", watts=Num(watts, "g"))
        return say(
            "overload",
            name=self.config.name,
            limit=Num(self.config.max_power, "g"),
            reading=reading,
        )
