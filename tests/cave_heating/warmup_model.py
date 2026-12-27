"""A room with a thermostat beside its radiator, round the real :class:`Correction`: for the tests
of the full target (work package 108), minute by minute and without Home Assistant.

The radiator is the simulator's (``cave_sim.room.DelayedRadiator``: hot water after 8 minutes, a
time constant of 12). The thermostat reads the room plus ``bias`` times the radiator's warmth, in
half degrees, opens over ``band`` below its target, and gets a command ``RADIO`` minutes after it
was sent. The figures are invented; they show the order of things, not a real flat's minutes.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final

from cave_sim.room import DelayedRadiator
from custom_components.cave_heating.correction import CLOSED_ABOVE, Correction, Hold
from custom_components.cave_heating.limits import Limits

MIN: Final = timedelta(minutes=1)
STEP: Final = timedelta(minutes=15)
STALE: Final = timedelta(hours=3)
FRITZ: Final = Limits(8.0, 28.0, 0.5)
START: Final = datetime(2027, 1, 4, tzinfo=UTC)  # midnight
DAY: Final = 24 * 60
MORNING: Final = 6 * 60
EVENING: Final = 22 * 60
RADIO: Final = 4
COMFORT: Final = 22.0
ECO: Final = 18.5
IDENTITY: Final = ("sensor.room", "climate.room")


def made(most: float, full: bool) -> Correction:
    correction = Correction(most, STEP)
    correction.set_full_warmup(full, IDENTITY)
    return correction


@dataclass
class Minute:
    """What one minute ended with."""

    room: float
    sent: float
    full: bool


@dataclass
class Model:
    bias: float = 7.0
    band: float = 1.0
    heat: float = 2.5  # K an hour with a hot radiator
    loss: float = 0.15  # an hour, of the difference to outdoors
    outdoors: float = 16.0
    room: float = 19.5
    most: float = 5.0
    full: bool = True
    held: float | None = None  # what held the room before the model begins
    comfort: float = COMFORT
    eco: float = ECO
    minute: int = 0
    commands: list[tuple[int, float]] = field(default_factory=list)
    minutes: list[Minute] = field(default_factory=list)
    sent: float = 0.0
    device: float = 0.0
    warmth: float = 0.0

    def __post_init__(self) -> None:
        self.radiator = DelayedRadiator()
        self.correction = made(self.most, self.full)
        if self.correction.full is not None:
            self.correction.full.held = self.held
        self.queue: list[tuple[int, float]] = []
        self.reported = START
        self.reading = round(self.room, 1)

    @property
    def now(self) -> datetime:
        return START + self.minute * MIN

    @property
    def thermostat(self) -> float:
        """What it reads beside the radiator."""
        return math.floor((self.room + self.bias * self.radiator.warmth) * 2 + 0.5) / 2

    def row(self) -> tuple[float, bool]:
        """Comfort from 6 to 22 o'clock, else eco: the target, and whether the row warms."""
        warms = MORNING <= self.minute % DAY < EVENING
        return (self.comfort, True) if warms else (self.eco, False)

    def control(self, target: float, warms: bool, *, away: bool = False) -> None:
        """What the server does in this minute."""
        stale = self.now - self.reported >= STALE
        added = self.correction.update(
            self.now,
            temperature=None if stale else self.reading,
            target=target,
            override_until=None,
            hold=Hold.THERMOSTATS if self.queue else None,
            limits=FRITZ,
            closed=self.thermostat >= self.device + CLOSED_ABOVE,
            reported=self.reported,
            setback=away,
            warms=warms,
        )
        wanted = target + added
        if wanted != self.sent:
            self.sent = wanted
            self.commands.append((self.minute, wanted))
            self.queue.append((self.minute + RADIO, wanted))

    def physics(self, *, window: bool = False) -> None:
        """The valve, the radiator and the room move on by a minute."""
        while self.queue and self.queue[0][0] <= self.minute:
            self.device = self.queue.pop(0)[1]
        opening = min(max((self.device - self.thermostat) / self.band, 0.0), 1.0)
        warmth = self.radiator.step(self.minute * 60.0, 60.0, opening, True)
        loss = self.loss + (1.5 if window else 0.0)
        settled = self.outdoors + self.heat * warmth / loss
        self.room = settled + (self.room - settled) * math.exp(-loss / 60)

    def run(
        self,
        minutes: int,
        *,
        away: float | None = None,
        reading: float | None = None,
        reads_low: float = 0.0,
        silent: bool = False,
        window: bool = False,
    ) -> list[Minute]:
        """``minutes`` on: by the schedule, or at the temperature ``away``. The room sensor
        reports each minute what the room has, less ``reads_low``, or always ``reading``, or
        nothing (``silent``)."""
        first = len(self.minutes)
        for _ in range(minutes):
            if not silent:
                self.reading = round(self.room - reads_low, 1) if reading is None else reading
                self.reported = self.now
            target, warms = self.row() if away is None else (away, False)
            self.control(target, warms, away=away is not None)
            self.physics(window=window)
            self.minutes.append(Minute(self.room, self.sent, self.correction.full_target))
            self.minute += 1
        return self.minutes[first:]

    def restart(self) -> None:
        """Home Assistant starts again, with what the state file held."""
        stored = json.loads(json.dumps(self.correction.to_dict()))
        self.correction = made(self.most, self.full)
        self.correction.restore(stored, self.now, STALE)


def minutes_to(day: list[Minute], below: float, target: float = COMFORT) -> int | None:
    """After how many minutes the room was within ``below`` of its target."""
    return next((i for i, minute in enumerate(day) if minute.room >= target - below), None)


def peak(day: list[Minute], target: float = COMFORT) -> float:
    return max(minute.room for minute in day) - target
