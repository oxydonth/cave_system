"""``driver.py`` under random sequences: it never waits for nothing (concept section 5.5).

A thermostat that is not settled has to have a moment at which the driver acts again, or it would
stay as it is until the room's target happens to change. The sequences mix what a home does: calls
that are taken, refused or get no answer, reports that come early, late or never, the dial, new
targets, a hold, a lost thermostat and a clock that is changed. The room is played as
``HeatingRuntime`` does it: hand changes are collected for ``manual_settle``, and meanwhile
nothing is sent.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.cave_heating.clock_step import ClockStep
from custom_components.cave_heating.driver import (
    Command,
    Phase,
    Report,
    Status,
    ThermostatDriver,
    Want,
)
from custom_components.cave_heating.schema import Timing

T0 = datetime(2026, 11, 16, 8, 0, tzinfo=UTC)
SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
TARGETS = (5.0, 16.0, 19.0, 20.0, 21.0, 22.0)


def settled(driver: ThermostatDriver) -> bool:
    """Nothing is on its way, nothing is shown, and the thermostat has what is wanted."""
    return (
        driver.phase is Phase.OK
        and driver.matches()
        and not driver.queue
        and not driver.disagreeing
        and driver.trouble is None
    )


class Play:
    """One thermostat, its driver and its room. ``real`` is the time that passes; the clock the
    driver reads is ``ahead`` of it."""

    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        # With a small budget some thermostats come to be taken for one that disagrees.
        self.timing = self.rng.choice(
            [Timing(), Timing(command_budget_per_hour=2, budget_exhausted_hours=1)]
        )
        self.real = T0
        self.ahead = timedelta(0)
        self.modes = self.rng.choice([("heat", "off"), ("heat", "off"), ("heat",)])
        self.mode, self.target = "heat", 20.0
        self.present = True
        self.calm = False  # the device answers and reports as it should
        self.want = Want(heat=True, target=21.0)
        self.settle: datetime | None = None
        self.other: float | None = None  # what the room's other thermostat was turned to
        self.stepped: tuple[datetime, timedelta] | None = None  # not noticed yet
        self.later: list[tuple[datetime, Callable[[], None]]] = []
        self.log: list[str] = [f"seed {seed}"]
        self.driver = ThermostatDriver(
            "climate.t", self.timing, slow=self.rng.random() < 0.5, now=self.now
        )
        self.report()

    @property
    def now(self) -> datetime:
        return self.real + self.ahead

    # --- the device ---------------------------------------------------------------------------

    def report(self) -> None:
        """The thermostat's state reaches the driver."""
        shown = Report(
            mode=self.mode,
            target=self.target if self.mode == "heat" else None,
            current=20.0,
            modes=self.modes,
            min_temp=5.0,
            max_temp=30.0,
            step=0.5,
        )
        outcome = self.driver.on_report(
            shown if self.present else None, self.now, adopt=self.want.heat
        )
        if outcome.hand_target is not None:
            self.settle, self.other = self.now + self.timing.manual_settle, None
        self.evaluate()

    def take(self, command: Command) -> None:
        """The thermostat takes a command, and reports it."""
        if not self.present:
            return
        self.mode = command.data.get("hvac_mode", self.mode)
        if command.target is not None:
            self.target = command.target
        self.report()

    def call(self, command: Command) -> None:
        """A command's call: how it ends, and when the thermostat has it, if ever."""
        chance = self.rng.random()
        arrives: timedelta | None = self.rng.choice([SEC, 30 * SEC, 4 * MIN, 12 * MIN, 25 * MIN])
        if self.calm:
            how, arrives = "taken", SEC
        elif chance < 0.45:
            how = "taken"
            if self.rng.random() < 0.3:
                arrives = None
        elif chance < 0.6:
            how, arrives = "refused", None
        else:
            how = "no answer"
            if self.rng.random() < 0.7:
                arrives = None
        self.log.append(f"{self.now:%d %H:%M:%S} {command.data} {how}, arrives {arrives}")

        def ends() -> None:
            if how == "taken":
                self.driver.on_answered()
            elif how == "refused":
                self.driver.on_refused(self.now, "refused", command)
            else:
                self.driver.on_no_answer(self.now, command)
            self.evaluate()

        self.later.append((self.real + self.rng.choice([0, 1, 20]) * SEC, ends))
        if arrives is not None:
            self.later.append((self.real + arrives, lambda: self.take(command)))

    # --- the room -----------------------------------------------------------------------------

    def evaluate(self) -> None:
        if self.settle is not None and self.now >= self.settle:
            self.settle = None
            report = self.driver.report
            if self.other is not None:
                if self.want.heat:
                    self.want = Want(heat=True, target=self.other)
            elif (
                self.want.heat
                and not self.driver.held(self.now)
                and self.driver.available
                and report is not None
                and report.mode == "heat"
                and report.target is not None
                and not self.driver.matches()
            ):
                self.want = Want(heat=True, target=report.target)
            self.driver.reconcile(self.now)
        self.driver.set_want(self.want, self.now)
        command = self.driver.tick(self.now, may_send=self.settle is None)
        if command is not None:
            self.call(command)
        self.check()

    def check(self) -> None:
        """Whatever is not settled has a moment ahead at which the driver acts, at most an hour
        away: the longest wait is the command budget's. A hand change that is being collected is
        the room's to finish."""
        driver = self.driver
        if self.settle is not None or not driver.available or driver.held(self.now):
            return
        if settled(driver):
            return
        moment = driver.next_deadline(self.now)
        assert moment is not None, self.told()
        # Until the check notices that the clock was changed, a moment may be further ahead.
        assert self.stepped is not None or moment - self.now <= HOUR, self.told()

    def told(self) -> str:
        shown = self.driver.diagnostics(self.now)
        return "\n".join(
            [self.log[0], *self.log[-25:], f"{self.now:%d %H:%M:%S} {self.mode} {shown}"]
        )

    # --- time ---------------------------------------------------------------------------------

    def pass_time(self, duration: timedelta) -> None:
        """Everything that falls due on the way happens at its time."""
        end = self.real + duration
        while True:
            timers = [self.driver.next_deadline(self.now), self.settle]
            due = [max(at - self.ahead, self.real) for at in timers if at is not None]
            due += [at for at, _ in self.later]
            if not due or min(due) > end:
                break
            self.real = max(self.real, min(due))
            ready = [item for item in self.later if item[0] <= self.real]
            self.later = [item for item in self.later if item[0] > self.real]
            for _, happen in ready:
                happen()
            self.evaluate()
        self.real = end
        self.evaluate()

    def set_clock(self, by: timedelta) -> None:
        self.notice()
        self.ahead += by
        self.stepped = (self.real, max(-by, timedelta(0)))

    def notice(self) -> None:
        """The check that runs every minute sees that the clock was changed."""
        if self.stepped is None:
            return
        (at, back), self.stepped = self.stepped, None
        step = ClockStep(now=self.now, back=back, unseen=self.real - at)
        self.driver.clock_stepped(step)
        self.settle = step.end(self.settle)
        self.evaluate()

    def wait(self) -> timedelta:
        """How long nothing else happens: often until just before the driver acts by itself."""
        moment = self.driver.next_deadline(self.now)
        if moment is not None and self.rng.random() < 0.4:
            return max(moment - self.now - self.rng.choice([1, 15, 40]) * SEC, timedelta(0))
        return self.rng.choice([0, 1, 15, 40, 60, 290]) * SEC + self.rng.choice([0, 0, 5, 30]) * MIN

    # --- what happens -------------------------------------------------------------------------

    def act(self) -> None:
        rng = self.rng
        what = rng.choice(
            [
                *("dial", "dial", "off", "target", "target", "want off", "hold", "release"),
                *("gone", "back", "clock", "repeat", "other dial", "other dial"),
            ]
        )
        self.log.append(f"{self.now:%d %H:%M:%S} {what}")
        if what == "dial" and self.present:
            self.mode, self.target = "heat", rng.choice(TARGETS)
            self.report()
        elif what == "off" and self.present and "off" in self.modes:
            self.mode = "off"
            self.report()
        elif what == "other dial" and self.want.heat:
            self.settle = self.now + self.timing.manual_settle
            self.other = rng.choice(TARGETS)
            self.evaluate()
        elif what in ("target", "want off"):
            self.want = Want(heat=what == "target", target=rng.choice(TARGETS))
            self.evaluate()
        elif what == "hold":
            self.settle = None
            self.driver.hold(self.now, rng.choice([MIN, 15 * MIN]))
            self.evaluate()
        elif what == "release":
            self.driver.release(self.now)
            self.evaluate()
        elif what in ("gone", "back"):
            self.present = what == "back"
            self.report()
        elif what == "clock":
            self.set_clock(rng.choice([-HOUR, -8 * MIN, 5 * MIN, 13 * HOUR]))
        elif what == "repeat":
            self.report()


def play(seed: int) -> None:
    """One sequence, then a device that answers and reports as it should."""
    game = Play(seed)
    for _ in range(40):
        game.act()
        game.pass_time(game.wait())
        game.notice()
    game.calm = game.present = True
    game.report()
    game.pass_time(8 * HOUR)
    assert settled(game.driver), game.told()
    assert game.driver.status(game.now) is Status.OK
    assert game.driver.problem(game.now) is None
    assert game.mode == ("heat" if game.want.heat or "off" not in game.modes else "off")
    if game.mode == "heat":
        assert game.target == (game.want.target if game.want.heat else 5.0), game.told()


@pytest.mark.parametrize("block", range(8))
def test_a_driver_always_has_a_moment_to_act_and_ends_at_what_is_wanted(block: int) -> None:
    for seed in range(block * 100, block * 100 + 100):
        play(seed)
