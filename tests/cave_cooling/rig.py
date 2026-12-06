"""A pure test rig for ``custom_components.cave_cooling.logic``: one room, a unit that answers
commands as the simulated PortaSplit does, and simulated time.

The unit here is a small stand-in, not the simulator: it reports what Home Assistant's climate
entity would show after each command, polls every 30 seconds like the library, and can lose
commands, round or clamp targets, and be changed by a person. Every command the rules send is
recorded in ``commands``; every notification in ``notes``. The device tests
(``tests/devices/test_cooling_rules.py``) run the same rules on the real integration and the
simulated unit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from custom_components.cave_cooling.logic import (
    Action,
    Command,
    Dismiss,
    Environment,
    Heating,
    Notify,
    RoomLogic,
    Stored,
    Thermostat,
    UnitReport,
)
from custom_components.cave_cooling.schema import RoomConfig, Timing

UNIT = "climate.air_conditioner"
SWITCH = "switch.air_conditioner_outdoor_silent_mode"
SENSOR = "sensor.bedroom_temperature"
TRV = "climate.bedroom_radiator"
START = 1_800_000_000.0
POLL = 30.0
ALL_MODES = ("off", "auto", "cool", "dry", "heat", "fan_only")
FANS = ("silent", "low", "medium", "high", "full", "auto")


def minutes(value: float) -> float:
    return value * 60.0


@dataclass
class FakeUnit:
    """What the unit's climate entity shows, and how the unit takes commands."""

    mode: str = "off"
    target: float = 24.0
    current: float = 27.0
    fan: str = "auto"
    preset: str = "none"
    modes: tuple[str, ...] = ALL_MODES
    min_temp: float = 16.0
    max_temp: float = 30.0
    handling: str = "keep"  # keep, round_up, clamp
    clamp: tuple[float, float] = (16.0, 30.0)
    lose: bool = False  # every command is lost
    lose_next: int = 0  # this many commands are lost
    refuse: str | None = None  # Home Assistant refuses every command with this message
    reachable: bool = True
    received: list[Command] = field(default_factory=list)

    def report(self) -> UnitReport:
        if not self.reachable:
            return UnitReport(mode=None)
        return UnitReport(
            mode=self.mode,
            target=self.target,
            current=self.current,
            fan=self.fan,
            preset=self.preset,
            modes=self.modes,
            fan_modes=FANS,
            min_temp=self.min_temp,
            max_temp=self.max_temp,
        )

    def accept_target(self, value: float) -> float:
        if self.handling == "round_up":
            return float(math.ceil(value))
        if self.handling == "clamp":
            return min(max(value, self.clamp[0]), self.clamp[1])
        return value

    def apply(self, command: Command) -> bool:
        """Carry out a command; False if it was lost."""
        self.received.append(command)
        if self.lose or self.lose_next > 0:
            self.lose_next = max(0, self.lose_next - 1)
            return False
        data = command.data
        if command.service == "set_hvac_mode":
            self.mode = data["hvac_mode"]
        elif command.service == "set_temperature":
            self.target = self.accept_target(data["temperature"])
            if "hvac_mode" in data:
                self.mode = data["hvac_mode"]
        elif command.service == "set_fan_mode":
            self.fan = data["fan_mode"]
        return True


class Rig:
    """One cooled room with its rules, a unit, the heating and the environment."""

    def __init__(
        self,
        *,
        timing: Timing | None = None,
        stored: Stored | None = None,
        heating_room: str | None = None,
        silent_switch: bool = True,
        sensor: bool = False,
        schedule: bool = True,
        quiet_schedule: bool = True,
        target: float = 25.0,
        unit: FakeUnit | None = None,
    ) -> None:
        self.config = RoomConfig(
            id="bedroom",
            name="Bedroom",
            unit=UNIT,
            target=target,
            silent_switch=SWITCH if silent_switch else None,
            temperature_sensor=SENSOR if sensor else None,
            heating_room=heating_room,
            schedule="schedule.bedroom_cooling" if schedule else None,
            quiet_schedule="schedule.bedroom_quiet" if quiet_schedule else None,
            timing=timing or Timing(),
        )
        self.now = START
        self.logic = RoomLogic(
            self.config, stored, day_key=lambda t: str(int((t - START) // 86400))
        )
        self.unit = unit or FakeUnit()
        self.switch: bool | None = False if silent_switch else None
        self.env = Environment(silent_switch=self.switch)
        # The heating in summer: home mode off, the room's one thermostat confirmed off.
        self.thermostat = Thermostat(TRV, "ok", "off", None, 8.0, ("heat", "off"))
        self.heating_reason: str | None = "summer"
        self.home_mode: str | None = "off"
        self.commands: list[Command] = []
        self.notes: list[Notify] = []
        self.dismissed: list[str] = []
        self._next_poll = self.now + POLL
        self.deliver = True  # commands reach the unit and are reported at once

    # --- inputs -----------------------------------------------------------------------------

    def heating(self) -> Heating:
        return Heating(
            named=self.config.heating_room is not None,
            home_mode=self.home_mode,
            reason=self.heating_reason,
            thermostats=(self.thermostat,),
        )

    def set_env(self, **changes: Any) -> None:
        self.env = replace(self.env, **changes)
        self.evaluate()

    def set_thermostat(self, **changes: Any) -> None:
        self.thermostat = replace(self.thermostat, **changes)
        self.evaluate()

    def set_heating(self, *, home_mode: str | None = None, reason: str | None = None) -> None:
        self.home_mode = home_mode
        self.heating_reason = reason
        self.evaluate()

    # --- running ----------------------------------------------------------------------------

    def start(self) -> None:
        """Home Assistant starts: the first report, then started; the waiting time runs."""
        self.report()
        self.logic.home_assistant_started(self.now)
        self.evaluate()

    def report(self) -> None:
        self.handle(self.logic.unit_report(self.now, self.unit.report()))

    def evaluate(self) -> None:
        self.handle(self.logic.evaluate(self.now, self.env, self.heating()))

    def handle(self, actions: list[Action]) -> None:
        for action in actions:
            if isinstance(action, Notify):
                self.notes.append(action)
            elif isinstance(action, Dismiss):
                self.dismissed.append(action.key)
            elif isinstance(action, Command):
                self.commands.append(action)
                self.send(action)

    def send(self, command: Command) -> None:
        if self.unit.refuse is not None:
            self.logic.command_result(self.now, command, self.unit.refuse)
            return
        self.logic.command_result(self.now, command, None)
        if not self.deliver:
            return
        if command.domain == "switch":
            if self.unit.lose:
                return
            self.switch = command.service == "turn_on"
            self.env = replace(self.env, silent_switch=self.switch)
            self.logic.switch_report(self.now, self.switch)
            return
        if self.unit.apply(command):
            self.report()

    def advance(self, seconds: float, *, polls: bool = True) -> None:
        """Move time on, applying the rules at every wakeup and polling every 30 s."""
        end = self.now + seconds
        while True:
            times = [end]
            wake = self.logic.next_wakeup(self.now)
            if wake is not None:
                times.append(wake)
            if polls:
                times.append(self._next_poll)
            step = min(times)
            if step > end:
                break
            self.now = max(self.now, step)
            if polls and self.now >= self._next_poll:
                self._next_poll = self.now + POLL
                self.report()
            self.evaluate()
            if self.now >= end:
                break
        self.now = end

    def person(self, **changes: Any) -> None:
        """A change at the remote, the panel or the app: the system sees only the report."""
        for key, value in changes.items():
            setattr(self.unit, key, value)
        self.report()
        self.evaluate()

    # --- what happened ----------------------------------------------------------------------

    def kinds(self) -> list[str]:
        return [command.kind for command in self.commands]

    def note_keys(self) -> list[str]:
        return [note.key for note in self.notes]

    @property
    def reason(self) -> str:
        return str(self.logic.reason)


def demo_timing(**changes: Any) -> Timing:
    return replace(
        Timing(),
        **{k: timedelta(seconds=v) if isinstance(v, int) else v for k, v in changes.items()},
    )


def cooling_room(rig: Rig, current: float = 27.0) -> Rig:
    """A room that should cool: warm, someone home, schedule on, radiators off; started and
    past the start delay, so that the unit cools."""
    rig.unit.current = current
    rig.start()
    rig.advance(minutes(6))
    return rig
