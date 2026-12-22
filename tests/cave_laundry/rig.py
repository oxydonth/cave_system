"""A machine's rules driven by readings as Home Assistant sees them (``logic.py``).

``seen`` turns a scripted cycle (``cave_sim.fritz.cycles``) into the power readings Home
Assistant gets: the plug's box takes a reading every ``refresh`` seconds, Home Assistant asks every
``poll`` seconds and sees the box's last reading, and a state change is written only when the
value changes. ``Rig`` feeds readings and lets time pass, carrying out every moment the rules ask
to be woken at, in order.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import timedelta
from typing import Any

from cave_sim.fritz.cycles import Cycle
from custom_components.cave_laundry.logic import (
    Action,
    Dismiss,
    MachineLogic,
    Notify,
    Save,
    StoredMachine,
)
from custom_components.cave_laundry.schema import MachineConfig, defaults

# An invented moment, 2026-01-01T00:00:00Z; the tests count from it.
T0 = 1_767_225_600.0


def machine(
    kind: str = "washing_machine", refresh: float = 120.0, **thresholds: Any
) -> MachineConfig:
    """A machine of ``kind`` with its defaults for a plug that refreshes every ``refresh``
    seconds, some of them changed (durations in seconds)."""
    values = {
        key: timedelta(seconds=value)
        if isinstance(value, int | float)
        and key
        not in (
            "start_power",
            "stop_power",
            "off_power",
        )
        else value
        for key, value in thresholds.items()
    }
    return MachineConfig(
        id=kind,
        name="Waschmaschine" if kind == "washing_machine" else "Trockner",
        kind=kind,
        power=f"sensor.{kind}_power",
        energy=f"sensor.{kind}_energy",
        switch=f"switch.{kind}",
        max_power=3680.0,
        thresholds=replace(defaults(kind, timedelta(seconds=refresh)), **values),
    )


def seen(
    cycle: Cycle,
    start: float,
    until: float,
    *,
    refresh: float = 120.0,
    poll: float = 30.0,
    box_phase: float = 0.0,
    poll_phase: float = 0.0,
    standby: float = 0.5,
) -> list[tuple[float, float]]:
    """The power readings Home Assistant sees, as (moment, watts) changes, for ``cycle`` started
    at ``start``, from ``start - refresh`` to ``until``; before ``start`` the machine draws
    ``standby``."""

    def actual(moment: float) -> float:
        return standby if moment < start else cycle.power(moment - start)

    changes: list[tuple[float, float]] = []
    last: float | None = None
    moment = start - refresh + poll_phase
    while moment <= until:
        sample = box_phase + ((moment - box_phase) // refresh) * refresh
        value = round(actual(sample), 3)
        if value != last:
            changes.append((moment, value))
            last = value
        moment += poll
    return changes


def energy_seen(
    cycle: Cycle, start: float, at: float, *, refresh: float = 120.0, box_phase: float = 0.0
) -> float:
    """The counter's reading in kWh at ``at``: the box's last refresh, in whole Wh."""
    sample = box_phase + ((at - box_phase) // refresh) * refresh
    return int(cycle.energy_wh(0.0, max(sample - start, 0.0))) / 1000


class Rig:
    """One machine's rules, with time."""

    def __init__(
        self,
        config: MachineConfig | None = None,
        *,
        refresh: float = 120.0,
        stored: StoredMachine | None = None,
        now: float = T0,
    ) -> None:
        self.config = config or machine()
        self.refresh = refresh
        self.logic = MachineLogic(self.config, refresh, stored, format_time=self.clock)
        self.now = now
        self.actions: list[tuple[float, Action]] = []

    @staticmethod
    def clock(moment: float) -> str:
        """The time of day as the notification shows it: minutes after T0, to keep it simple."""
        minutes = int((moment - T0) // 60)
        return f"{minutes // 60:02d}:{minutes % 60:02d}"

    def _take(self, moment: float, actions: list[Action]) -> None:
        self.actions += [(moment, action) for action in actions]

    def at(self, moment: float) -> None:
        """Let time pass up to ``moment``, waking the rules when they ask."""
        while True:
            wakeup = self.logic.next_wakeup()
            if wakeup is None or wakeup > moment:
                break
            self.now = max(self.now, wakeup)
            self._take(self.now, self.logic.tick(self.now))
        self.now = max(self.now, moment)

    def power(self, moment: float, watts: float | None) -> None:
        self.at(moment)
        self._take(moment, self.logic.power(moment, watts))

    def energy(self, moment: float, kwh: float | None) -> None:
        self.at(moment)
        self._take(moment, self.logic.energy(moment, kwh))

    def switch(self, moment: float, on: bool | None) -> None:
        self.at(moment)
        self._take(moment, self.logic.switch(moment, on))

    def play(self, readings: Iterable[tuple[float, float | None]]) -> None:
        for moment, watts in readings:
            self.power(moment, watts)

    def notifications(self, key: str | None = None) -> list[tuple[float, Notify]]:
        wanted = key or self.config.id
        return [
            (moment, action)
            for moment, action in self.actions
            if isinstance(action, Notify) and action.key == wanted
        ]

    def dismissed(self) -> list[float]:
        return [moment for moment, action in self.actions if isinstance(action, Dismiss)]

    def kinds(self) -> set[type]:
        return {type(action) for _, action in self.actions}

    @property
    def state(self) -> str | None:
        return self.logic.state

    def saves(self) -> int:
        return sum(isinstance(action, Save) for _, action in self.actions)
