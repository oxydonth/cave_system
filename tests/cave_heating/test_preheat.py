"""The learning pre-heat's rules P1 to P12 (concept section 5.9) in simulated time.

The pure module ``preheat.py`` is driven as the runtime drives it: before a room's decision
``plan`` says whether pre-heat runs, ``logic.decide`` decides, and after it ``observe`` gets
what the room did. A toy room stands for the radiator: it stays at its start temperature until
the room heats, then rises ``rate`` minutes per kelvin from ``dead`` minutes after its heat
arrives, which a boiler's night (``boiler``) or a stuck radiator delays. Rooms that have learnt
already get their warm-ups made to measure (``preheat_helpers.made``). Every time is local time
in Berlin, which has the clock changes the last tests need.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Final
from unittest.mock import MagicMock, call
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_cooling.logic import Heating, radiators_off
from custom_components.cave_cooling.logic import Thermostat as CoolingThermostat
from custom_components.cave_heating import preheat as preheat_module
from custom_components.cave_heating.logic import (
    Boost,
    HomeMode,
    Override,
    Preset,
    Reason,
    RoomMode,
    RoomState,
    decide,
)
from custom_components.cave_heating.preheat import (
    BEHIND_MAX,
    DAY_MINUTES,
    GAP_MAX,
    PROOFS_KEPT,
    SAMPLES_KEPT,
    Basis,
    Because,
    Doubt,
    NoHeat,
    Observation,
    Preheat,
    PreheatConfig,
    Proof,
    Result,
    RoomSetup,
    Situation,
    State,
    Warmup,
    overlaps,
    parse_heat_hours,
)
from custom_components.cave_heating.room_features import PreheatFeature
from custom_components.cave_heating.runtime import PREHEAT_CHECKPOINT
from tests.cave_heating.preheat_helpers import made

ZONE: Final = ZoneInfo("Europe/Berlin")
DAY: Final = date(2027, 1, 11)  # a Monday in January
MIN: Final = timedelta(minutes=1)
COMFORT: Final = 21.0
ECO: Final = 17.5


def at(day: int, hour: int, minute: int = 0, *, base: date = DAY) -> datetime:
    """Local time on day ``day`` after ``base``."""
    return datetime.combine(base + timedelta(days=day), time(hour, minute), tzinfo=ZONE)


def hhmm(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    local = moment.astimezone(ZONE)
    return f"{local.hour:02d}:{local.minute:02d}"


@dataclass
class Toy:
    """A room's temperature: ``t0`` until it heats, then ``rate`` minutes per kelvin from
    ``dead`` minutes after the heat arrives, up to ``top``; shown in steps of 0.1 K on a room
    sensor and 0.5 K on the thermostats."""

    t0: float = 17.5
    rate: float = 20.0
    dead: float = 15.0
    basis: Basis = Basis.ROOM_SENSOR
    boiler: time | None = None  # no heat before this time of day
    stuck_until: time | None = None  # this radiator gives no heat before it
    top: float = 21.0
    since: datetime | None = None

    def temperature(self, now: datetime) -> float:
        if self.since is None:
            return self.t0
        start = self.since.astimezone(UTC)
        local = now.astimezone(ZONE).date()
        for limit in (self.boiler, self.stuck_until):
            if limit is not None:
                start = max(start, datetime.combine(local, limit, tzinfo=ZONE).astimezone(UTC))
        minutes = (now.astimezone(UTC) - start).total_seconds() / 60 - self.dead
        value = min(self.top, self.t0 + max(0.0, minutes) / self.rate)
        step = 0.1 if self.basis is Basis.ROOM_SENSOR else 0.5
        return round(math.floor(value / step + 1e-9) * step, 1)


@dataclass
class Minute:
    """What a test changes for one room in one minute; everything else is ordinary."""

    window: bool = False
    away: bool = False
    home_mode: HomeMode = HomeMode.AUTO
    ok: bool = True
    confirmed: bool | None = None  # None: confirmed while the room heats
    temperature: float | bool | None = True  # True: the toy's; None: not known
    basis: Basis | bool | None = True  # True: the toy's
    next_comfort: datetime | bool | None = True  # True: the schedule's
    schedule: str | bool | None = True  # True: on in the comfort period, else off
    outdoor: float | None = None


@dataclass
class Home:
    """Rooms that take part, driven a minute at a time."""

    config: PreheatConfig = field(default_factory=PreheatConfig)
    toys: dict[str, Toy] = field(default_factory=lambda: {"living": Toy()})
    acts: bool = True
    switch: bool = True
    check: timedelta = timedelta(minutes=5)
    preheat: Preheat = field(init=False)
    states: dict[str, RoomState] = field(init=False)
    trace: dict[str, list[tuple[datetime, str, float | None]]] = field(init=False)

    def __post_init__(self) -> None:
        self.preheat = Preheat(self.config, ZONE, self.check)
        self.preheat.configure(self.config, self.setups())
        self.preheat.set_switch(self.switch)
        self.states = {room: RoomState(comfort=COMFORT, eco=ECO) for room in self.toys}
        self.trace = {room: [] for room in self.toys}

    def setups(self) -> dict[str, RoomSetup]:
        return {
            room: RoomSetup(room, toy.basis, self.acts, (room,)) for room, toy in self.toys.items()
        }

    def learnt(self, room: str = "living", rates: list[float] | None = None, **kw: Any) -> None:
        """The room has learnt: 8 samples of ``rates`` (20 minutes per kelvin), one a day."""
        learner = self.preheat.rooms[room]
        toy = self.toys[room]
        for index, rate in enumerate(rates or [20.0] * 8):
            start = at(-30 + index, 7)
            warmup = made(start, rate, basis=toy.basis, **kw)
            learner.samples.append(warmup)
            learner.warmups.append(warmup)
            learner.history.append(Result.SAMPLE)
        learner.ready_told = True
        learner.revision += 1

    def run(
        self,
        start: datetime,
        end: datetime,
        comfort_start: datetime,
        *,
        period: timedelta = timedelta(hours=3),
        each: Callable[[datetime, str], Minute] | None = None,
        rooms: tuple[str, ...] | None = None,
    ) -> None:
        """Every minute from ``start`` to ``end``, with a comfort period from ``comfort_start``."""
        now = start
        while now < end:
            for room in rooms or tuple(self.toys):
                self.minute(room, now, comfort_start, period, each(now, room) if each else Minute())
            now += MIN

    def minute(
        self,
        room: str,
        now: datetime,
        comfort_start: datetime,
        period: timedelta,
        what: Minute,
    ) -> bool:
        toy = self.toys[room]
        state = self.states[room]
        in_period = comfort_start <= now < comfort_start + period
        schedule = ("on" if in_period else "off") if what.schedule is True else what.schedule
        next_comfort = (
            (comfort_start if now < comfort_start else comfort_start + timedelta(days=1))
            if what.next_comfort is True
            else what.next_comfort
        )
        temperature = toy.temperature(now) if what.temperature is True else what.temperature
        basis = toy.basis if what.basis is True else what.basis
        assert not isinstance(temperature, bool)
        assert not isinstance(basis, bool)
        assert not isinstance(next_comfort, bool)
        assert not isinstance(schedule, bool)
        state.expire(now)
        runs = self.preheat.plan(
            room,
            now,
            Situation(
                schedule=schedule,
                next_comfort=None if schedule != "off" else next_comfort,
                temperature=temperature,
                basis=basis,
                comfort=state.comfort,
                summer=what.home_mode is HomeMode.OFF,
                away=what.away or what.home_mode is HomeMode.AWAY,
                room_off=state.mode is RoomMode.OFF,
                override=isinstance(state.hand, Override),
            ),
        )
        decision = decide(
            home_mode=what.home_mode,
            room=state,
            window_paused=what.window,
            away=what.away or what.home_mode is HomeMode.AWAY,
            schedule_is_on=schedule == "on",
            away_temperature=16.0,
            preheat=runs,
        )
        heats = decision.heating and decision.target >= state.comfort
        if heats and toy.since is None:
            toy.since = now
        elif not heats:
            toy.since = None
        self.preheat.observe(
            room,
            now,
            Observation(
                reason=decision.reason.value,
                temperature=temperature,
                basis=basis,
                comfort=state.comfort,
                window_open=what.window,
                thermostats_ok=what.ok,
                confirmed=heats if what.confirmed is None else what.confirmed,
                home_mode=what.home_mode.value,
                outdoor=what.outdoor,
                schedule_on=schedule == "on",
            ),
        )
        self.trace[room].append((now, decision.reason.value, temperature))
        return runs

    def first(self, room: str, reason: str, since: datetime | None = None) -> datetime | None:
        """When the room's reason first became ``reason``."""
        return next(
            (
                moment
                for moment, seen, _t in self.trace[room]
                if seen == reason and (since is None or moment >= since)
            ),
            None,
        )

    def reasons(self, room: str, start: datetime, end: datetime) -> set[str]:
        return {seen for moment, seen, _t in self.trace[room] if start <= moment < end}

    def last(self, room: str = "living") -> Warmup:
        return self.preheat.rooms[room].warmups[-1]

    def plan(self, room: str = "living") -> Any:
        return self.preheat.rooms[room].plan

    def morning(self, day: int, comfort: tuple[int, int] = (7, 0), **kw: Any) -> datetime:
        """One morning from 03:00 to 11:00 with the comfort period from ``comfort``."""
        comfort_start = at(day, *comfort)
        self.preheat.day_check(at(day, 0))
        self.run(at(day, 3), at(day, 11), comfort_start, **kw)
        return comfort_start


# --- P1: the row of the decision table --------------------------------------------------------


def test_p1_pre_heat_is_a_row_between_away_and_the_schedule() -> None:
    room = RoomState(comfort=21.0, eco=17.5)

    def decided(**changes: Any) -> tuple[float, Preset, Reason, bool]:
        values: dict[str, Any] = {
            "home_mode": HomeMode.AUTO,
            "room": room,
            "window_paused": False,
            "away": False,
            "schedule_is_on": False,
            "away_temperature": 16.0,
            "preheat": True,
        }
        decision = decide(**(values | changes))
        return decision.target, decision.preset, decision.reason, decision.heating

    assert decided() == (21.0, Preset.COMFORT, Reason.PREHEAT, True)
    assert decided(preheat=False) == (17.5, Preset.ECO, Reason.ECO, True)
    assert decided(away=True) == (16.0, Preset.AWAY, Reason.AWAY, True)
    assert decided(schedule_is_on=True)[2] is Reason.PREHEAT  # runs only while the schedule is off
    assert decided(home_mode=HomeMode.OFF)[2:] == (Reason.SUMMER, False)
    assert decided(window_paused=True)[2:] == (Reason.WINDOW, False)
    room.mode = RoomMode.OFF
    assert decided()[2:] == (Reason.ROOM_OFF, False)
    room.mode = RoomMode.HEAT
    room.hand = Boost(25.0, at(0, 8))
    assert decided()[2] is Reason.BOOST
    room.hand = Override(at(0, 8), target=19.0)
    assert decided()[:3] == (19.0, Preset.NONE, Reason.OVERRIDE)
    # The comfort temperature it heats to is the room's own, as the schedule's.
    room.hand = None
    room.comfort = 22.5
    assert decided()[0] == 22.5


# --- P2: when it starts -----------------------------------------------------------------------


def test_p2_the_lead_is_dead_time_plus_rate_times_kelvin_plus_margin() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    comfort_start = at(0, 7)
    home.run(at(0, 3), at(0, 6), comfort_start)
    # 15 + 20 min/K x (20.8 - 18.8) K + 10 = 65 minutes before 07:00.
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:55"
    shown = home.preheat.attributes("living", at(0, 6))
    assert (shown["lead"], shown["start"]) == (65, at(0, 5, 55).astimezone(UTC).isoformat())
    assert shown["minutes_per_kelvin"] == 20.0
    home.run(at(0, 6), at(0, 9), comfort_start)
    assert home.reasons("living", at(0, 3), at(0, 5, 55)) == {Reason.ECO}
    assert home.reasons("living", at(0, 5, 55), comfort_start) == {Reason.PREHEAT}
    assert home.reasons("living", comfort_start, at(0, 9)) == {Reason.COMFORT}


def test_p2_the_plan_follows_the_temperature_and_shows_the_start() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    comfort_start = at(0, 7)
    home.run(at(0, 5), at(0, 5, 1), comfort_start)
    plan = home.plan()
    assert plan.state is State.PLANNED
    assert hhmm(plan.start) == "05:55"
    assert plan.lead == 65
    home.toys["living"].t0 = 18.3  # cooler: 10 minutes earlier
    home.run(at(0, 5, 1), at(0, 5, 2), comfort_start)
    assert hhmm(home.plan().start) == "05:45"


def test_p2_the_lead_is_cut_at_max_lead() -> None:
    home = Home(toys={"living": Toy(t0=16.0, rate=60.0)})
    home.learnt(rates=[60.0] * 8, t0=16.0)
    home.morning(0)
    # 15 + 60 x 4.8 + 10 = 313 minutes, cut at 2 hours.
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:00"
    assert home.preheat.rooms["living"].run is None
    assert home.last().preheat
    assert not home.last().on_time
    # Switched off, the sensor shows the start it would take: the cut one, 2 hours ahead.
    home = Home(toys={"living": Toy(t0=16.0, rate=60.0)}, switch=False)
    home.learnt(rates=[60.0] * 8, t0=16.0)
    home.run(at(0, 5), at(0, 5, 1), at(0, 7))
    plan = home.plan()
    assert (plan.state, hhmm(plan.start), plan.lead) == (State.OFF, "05:00", 120.0)


def test_p2_a_room_at_its_reach_threshold_needs_none() -> None:
    home = Home(toys={"living": Toy(t0=20.8)})
    home.learnt()
    home.run(at(0, 6), at(0, 7), at(0, 7))
    assert home.first("living", Reason.PREHEAT) is None
    plan = home.plan()
    assert (plan.state, plan.because) == (State.WAITING, Because.WARM)


def test_p2_a_comfort_start_beyond_max_lead_is_not_planned() -> None:
    home = Home(toys={"living": Toy(t0=17.0, rate=60.0)})
    home.learnt(rates=[60.0] * 8)
    home.run(at(0, 4, 50), at(0, 4, 59), at(0, 7))
    assert home.plan().state is State.WAITING
    assert home.plan().because is None
    assert home.preheat.next_deadline(at(0, 4, 58)) == at(0, 5)
    home.run(at(0, 5), at(0, 5, 1), at(0, 7))
    assert home.plan().state is State.PREHEATING


@pytest.mark.parametrize(
    ("heat_hours", "comfort", "expected", "because"),
    [
        ("05:00-23:00", (6, 0), "05:00", None),  # moves to the start of heat_hours
        ("06:30-23:00", (6, 30), None, Because.HEAT_HOURS),  # not before the comfort start
    ],
)
def test_p2_a_start_before_heat_hours_moves_to_its_start_or_is_dropped(
    heat_hours: str, comfort: tuple[int, int], expected: str | None, because: str | None
) -> None:
    home = Home(
        config=PreheatConfig(heat_hours=parse_heat_hours(heat_hours)),
        toys={"living": Toy(t0=17.0)},
    )
    home.learnt()
    comfort_start = at(0, *comfort)
    home.run(at(0, 3), comfort_start, comfort_start)
    assert hhmm(home.first("living", Reason.PREHEAT)) == expected
    if because is not None:
        assert (home.plan().state, home.plan().because) == (State.WAITING, because)


def test_p2_a_start_in_a_no_heat_time_moves_to_its_end_or_is_dropped() -> None:
    home = Home(toys={"living": Toy(t0=17.0)})
    home.learnt()
    learner = home.preheat.rooms["living"]
    learner.own = NoHeat(4 * 60, 5 * 60, DAY, DAY + timedelta(days=14))
    home.run(at(0, 3), at(0, 7), at(0, 7))
    # 15 + 20 x 3.8 + 10 = 101 minutes before 07:00 is 05:19: outside it, unmoved.
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:19"
    home = Home(toys={"living": Toy(t0=17.0)})
    home.learnt()
    home.preheat.rooms["living"].own = NoHeat(4 * 60, 5 * 60, DAY, DAY + timedelta(days=14))
    home.run(at(0, 3), at(0, 6), at(0, 6))
    # For 06:00 that is 04:19, inside it: it moves to 05:00.
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:00"
    earliest = home.preheat.attributes("living", at(0, 5, 30))["earliest_start"]
    assert datetime.fromisoformat(earliest) == at(0, 5)
    home = Home(toys={"living": Toy(t0=17.0)})
    home.learnt()
    home.preheat.rooms["living"].own = NoHeat(4 * 60, 6 * 60 + 30, DAY, DAY + timedelta(days=14))
    home.run(at(0, 3), at(0, 6), at(0, 6))
    assert home.first("living", Reason.PREHEAT) is None
    assert (home.plan().state, home.plan().because) == (State.WAITING, Because.NO_HEAT)


def test_p2_it_runs_on_when_the_room_is_warm_before_the_comfort_start() -> None:
    home = Home(toys={"living": Toy(t0=18.8, rate=10.0)})
    home.learnt()  # it learnt 20 min/K, the room is quicker today
    comfort_start = home.morning(0)
    started = home.first("living", Reason.PREHEAT)
    assert started is not None
    assert hhmm(started) == "05:55"
    assert home.reasons("living", started, comfort_start) == {Reason.PREHEAT}
    assert home.reasons("living", comfort_start, at(0, 10)) == {Reason.COMFORT}


def test_p2_it_ends_at_the_comfort_start_plus_preheat_check_whatever_the_schedule_shows() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()

    def still_off(now: datetime, _room: str) -> Minute:
        # A missed change: the schedule still shows off, its next_event the start just passed.
        if now >= at(0, 7):
            return Minute(schedule="off", next_comfort=at(0, 7))
        return Minute()

    home.run(at(0, 5), at(0, 7, 10), at(0, 7), each=still_off)
    assert home.reasons("living", at(0, 6), at(0, 7, 5)) == {Reason.PREHEAT}
    assert home.reasons("living", at(0, 7, 5), at(0, 7, 10)) == {Reason.ECO}


def test_p2_the_controller_is_asked_back_every_preheat_check_within_max_lead() -> None:
    home = Home(toys={"living": Toy(t0=17.0)}, check=timedelta(minutes=2))
    home.learnt()
    home.run(at(0, 3), at(0, 3, 1), at(0, 7))
    assert home.preheat.next_deadline(at(0, 3, 1)) == at(0, 5)  # max_lead before 07:00
    home.run(at(0, 5), at(0, 5, 1), at(0, 7))
    assert home.preheat.next_deadline(at(0, 5, 1)) == at(0, 5, 3)
    home.run(at(0, 5, 19), at(0, 5, 20), at(0, 7))
    assert home.plan().state is State.PREHEATING
    assert home.preheat.next_deadline(at(0, 5, 20)) == at(0, 5, 22)
    home.run(at(0, 7, 5), at(0, 7, 6), at(0, 7))
    # After the comfort start: the end at the comfort start plus preheat_check stays a deadline.
    learner = home.preheat.rooms["living"]
    assert learner.run is None


# --- P3: what prevents it or ends it ------------------------------------------------------------


CONDITIONS: Final[dict[str, Callable[[Home], Minute]]] = {
    "summer": lambda _home: Minute(home_mode=HomeMode.OFF),
    "away mode": lambda _home: Minute(home_mode=HomeMode.AWAY),
    "nobody home": lambda _home: Minute(away=True),
}


@pytest.mark.parametrize("condition", sorted(CONDITIONS))
def test_p3_the_home_mode_and_presence_prevent_and_end_it(condition: str) -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    make = CONDITIONS[condition]
    home.run(at(0, 5), at(0, 5, 30), at(0, 7), each=lambda _n, _r: make(home))
    assert home.first("living", Reason.PREHEAT) is None
    assert home.plan().state is State.WAITING
    assert home.plan().because in (Because.SUMMER, Because.AWAY)
    home.run(at(0, 5, 30), at(0, 6), at(0, 7))
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:55"
    home.run(at(0, 6), at(0, 6, 10), at(0, 7), each=lambda _n, _r: make(home))
    assert Reason.PREHEAT not in home.reasons("living", at(0, 6), at(0, 6, 10))
    assert home.preheat.rooms["living"].run is None


def test_p3_someone_coming_home_within_the_lead_lets_it_start_then() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(
        at(0, 5),
        at(0, 7),
        at(0, 7),
        each=lambda now, _r: Minute(away=now < at(0, 6, 20)),
    )
    assert hhmm(home.first("living", Reason.PREHEAT)) == "06:20"
    # Held back by presence, it was not on time: it cannot count towards late (P8).
    assert not home.last().on_time if home.preheat.rooms["living"].warmups else True
    assert home.preheat.rooms["living"].held_back == at(0, 7)


def test_p3_a_room_switched_off_prevents_and_ends_it() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.states["living"].mode = RoomMode.OFF
    home.run(at(0, 5), at(0, 6), at(0, 7))
    assert home.first("living", Reason.PREHEAT) is None
    assert home.plan().because == Because.ROOM_OFF
    home.states["living"].mode = RoomMode.HEAT
    home.run(at(0, 6), at(0, 6, 10), at(0, 7))
    assert hhmm(home.first("living", Reason.PREHEAT)) == "06:00"
    home.states["living"].mode = RoomMode.OFF
    home.run(at(0, 6, 10), at(0, 6, 11), at(0, 7))
    assert home.preheat.rooms["living"].run is None


def test_p3_an_override_holds_it_off_until_that_comfort_start_has_passed() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    assert home.preheat.rooms["living"].run is not None
    # Eco chosen by hand: the override ends the pre-heat ...
    home.states["living"].set_override(
        at(0, 6), timedelta(hours=6), away=False, preset=Preset.ECO, schedule=False
    )
    home.run(at(0, 6), at(0, 6, 30), at(0, 7))
    assert home.reasons("living", at(0, 6), at(0, 6, 30)) == {Reason.OVERRIDE}
    # ... and holds it off until 07:00 even once the override is gone.
    home.states["living"].hand = None
    home.run(at(0, 6, 30), at(0, 7), at(0, 7))
    assert home.reasons("living", at(0, 6, 30), at(0, 7)) == {Reason.ECO}
    assert (home.plan().state, home.plan().because) == (State.WAITING, Because.HAND)
    assert home.last().result == Result.REASON
    # The next morning it starts again.
    home.toys["living"].since = None
    home.run(at(1, 5), at(1, 7), at(1, 7))
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "05:55"


def test_p3_an_override_that_ended_before_the_lead_holds_nothing() -> None:
    """Eco chosen by hand at 23:00 for half an hour, long before the lead of 07:00 began: the
    morning's pre-heat starts as P2 says. Only an override in effect within max_lead holds it
    off (above)."""
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.states["living"].set_override(
        at(-1, 23), timedelta(minutes=30), away=False, preset=Preset.ECO, schedule=False
    )
    home.run(at(-1, 22, 50), at(0, 6, 30), at(0, 7))
    assert home.reasons("living", at(-1, 23), at(-1, 23, 30)) == {Reason.OVERRIDE}
    assert home.preheat.rooms["living"].held_for is None
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:55"


def test_p3_switching_it_off_prevents_and_ends_it_while_it_goes_on_learning() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    assert home.preheat.rooms["living"].run is not None
    home.preheat.set_switch(False)
    home.run(at(0, 6), at(0, 9), at(0, 7))
    assert home.reasons("living", at(0, 6), at(0, 7)) == {Reason.ECO}
    # Off: it shows what it would have done.
    home.toys["living"].since = None
    home.run(at(1, 5), at(1, 5, 1), at(1, 7))
    plan = home.plan()
    assert (plan.state, hhmm(plan.start)) == (State.OFF, "05:55")
    # The plain schedule's warm-up is recorded.
    home.run(at(1, 5, 1), at(1, 9), at(1, 7))
    assert home.last().result == Result.SAMPLE
    assert not home.last().preheat


def test_p3_a_schedule_edited_beyond_max_lead_or_without_next_event_ends_it() -> None:
    for moved in (at(0, 9, 30), None):
        home = Home(toys={"living": Toy(t0=18.8)})
        home.learnt()
        home.run(at(0, 5), at(0, 6), at(0, 7))
        assert home.preheat.rooms["living"].run is not None
        home.run(
            at(0, 6), at(0, 6, 5), at(0, 7), each=lambda _n, _r, m=moved: Minute(next_comfort=m)
        )
        assert home.preheat.rooms["living"].run is None
        assert home.reasons("living", at(0, 6), at(0, 6, 5)) == {Reason.ECO}


def test_p3_a_schedule_moved_within_max_lead_keeps_it_for_the_new_start() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    home.run(at(0, 6), at(0, 6, 5), at(0, 7), each=lambda _n, _r: Minute(next_comfort=at(0, 7, 30)))
    learner = home.preheat.rooms["living"]
    assert learner.run is not None
    assert learner.run.comfort_start == at(0, 7, 30)


def test_p3_a_boost_holds_nothing_off() -> None:
    """A boost during a pre-heat wins while it lasts, and the pre-heat runs on after it; one
    that ends before the start lets it start when it is due."""
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    home.states["living"].hand = Boost(25.0, at(0, 6, 10))
    home.run(at(0, 6), at(0, 7), at(0, 7))
    assert home.reasons("living", at(0, 6), at(0, 6, 10)) == {Reason.BOOST}
    assert home.reasons("living", at(0, 6, 10), at(0, 7)) == {Reason.PREHEAT}
    # A radiator slow enough that the boost does not warm the room before it ends.
    home = Home(toys={"living": Toy(t0=18.8, dead=60.0)})
    home.learnt()
    home.states["living"].hand = Boost(25.0, at(0, 5, 50))
    home.run(at(0, 5, 30), at(0, 7), at(0, 7))
    assert home.reasons("living", at(0, 5, 30), at(0, 5, 50)) == {Reason.BOOST}
    assert home.reasons("living", at(0, 5, 50), at(0, 5, 55)) == {Reason.ECO}
    assert home.reasons("living", at(0, 5, 55), at(0, 7)) == {Reason.PREHEAT}


def test_p3_a_window_pause_ends_nothing() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(
        at(0, 5),
        at(0, 7),
        at(0, 7),
        each=lambda now, _r: Minute(window=at(0, 6) <= now < at(0, 6, 15)),
    )
    assert home.reasons("living", at(0, 6), at(0, 6, 15)) == {Reason.WINDOW}
    assert home.reasons("living", at(0, 6, 15), at(0, 7)) == {Reason.PREHEAT}
    assert home.preheat.rooms["living"].warmups[-1].result == Result.WINDOW


def test_p3_no_start_without_the_temperature_or_on_another_basis_but_one_runs_on() -> None:
    for what, because in (
        (Minute(temperature=None), Because.NO_TEMPERATURE),
        (Minute(basis=Basis.THERMOSTATS), Because.BASIS),
    ):
        home = Home(toys={"living": Toy(t0=18.8)})
        home.learnt()
        home.run(at(0, 5), at(0, 6, 30), at(0, 7), each=lambda _n, _r, w=what: w)
        assert home.first("living", Reason.PREHEAT) is None
        assert (home.plan().state, home.plan().because) == (State.WAITING, because)
        home = Home(toys={"living": Toy(t0=18.8)})
        home.learnt()
        home.run(at(0, 5), at(0, 6), at(0, 7))
        home.run(at(0, 6), at(0, 6, 30), at(0, 7), each=lambda _n, _r, w=what: w)
        assert home.reasons("living", at(0, 6), at(0, 6, 30)) == {Reason.PREHEAT}


def test_p3_a_pre_heat_that_ends_before_the_comfort_start_returns_the_room_to_eco() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    home.preheat.set_switch(False)
    home.run(at(0, 6), at(0, 6, 1), at(0, 7))
    assert home.trace["living"][-1][1] == Reason.ECO
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    home.run(at(0, 6), at(0, 6, 1), at(0, 7), each=lambda _n, _r: Minute(next_comfort=at(0, 10)))
    assert home.trace["living"][-1][1] == Reason.ECO


# --- P4: a warm-up ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("basis", "t0", "begins"),
    [
        (Basis.ROOM_SENSOR, 19.8, True),  # 1.0 K below 20.8: min_rise
        (Basis.ROOM_SENSOR, 19.9, False),
        (Basis.THERMOSTATS, 19.0, True),  # 1.8 K: at least min_rise + 0.5 K
        (Basis.THERMOSTATS, 19.5, False),  # 1.3 K is enough on a room sensor, not here
    ],
)
def test_p4_a_warm_up_needs_min_rise_and_half_a_kelvin_more_on_the_thermostats(
    basis: Basis, t0: float, begins: bool
) -> None:
    home = Home(toys={"living": Toy(t0=t0, basis=basis)})
    home.morning(0)
    assert bool(home.preheat.rooms["living"].warmups) is begins


def test_p4_a_warm_up_begins_at_eco_to_comfort_and_ends_when_reached() -> None:
    home = Home(toys={"living": Toy(t0=18.0, rate=20.0)})
    comfort_start = home.morning(0)
    warmup = home.last()
    assert warmup.start == comfort_start
    assert warmup.comfort_start == comfort_start
    assert (warmup.t0, warmup.comfort, warmup.basis) == (18.0, 21.0, Basis.ROOM_SENSOR)
    assert not warmup.preheat
    # 20.8 is reached 15 + 2.8 x 20 = 71 minutes after the start.
    assert warmup.reached == comfort_start + timedelta(minutes=71)
    assert warmup.result == Result.SAMPLE
    # Each 0.1 K above its start: the minute it was first reached.
    assert warmup.steps[1] == 17 * 60
    assert warmup.steps[28] == 71 * 60
    # Its rate: (71 - 15) / 2.8 = 20 minutes per kelvin.
    assert warmup.rate(20.8, 15.0) == pytest.approx(20.0)


def test_p4_someone_coming_home_begins_a_warm_up_without_a_comfort_start() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.run(
        at(0, 6, 30),
        at(0, 10),
        at(0, 7),
        each=lambda now, _r: Minute(away=now < at(0, 7, 30)),
    )
    warmup = home.last()
    assert warmup.start == at(0, 7, 30)
    assert warmup.came_home
    assert warmup.comfort_start is None


def test_p4_not_reached_after_four_hours() -> None:
    home = Home(toys={"living": Toy(t0=18.0, top=20.5)})
    comfort_start = at(0, 7)
    home.run(at(0, 6, 50), at(0, 11, 5), comfort_start, period=timedelta(hours=6))
    warmup = home.last()
    assert warmup.result == Result.NOT_REACHED
    assert warmup.ended == comfort_start + timedelta(hours=4)
    assert warmup.reached is None


def test_p4_the_first_rise_is_timed_from_the_thermostats_confirmation() -> None:
    """A FRITZ! thermostat that confirms the comfort target 20 minutes late, and whose radiator
    then warms as usual, is not a night without heat (P6)."""
    home = Home(toys={"living": Toy(t0=17.5, dead=35.0)})
    home.learnt()  # usual first rise: 15 + 20 x 0.5 = 25 minutes
    comfort_start = at(0, 7)
    home.run(
        at(0, 5),
        at(0, 9),
        comfort_start,
        each=lambda now, _r: Minute(confirmed=now >= at(0, 5, 49)),
    )
    warmup = home.last()
    started = home.first("living", Reason.PREHEAT)
    assert started == at(0, 5, 29)  # 15 + 20 x 3.3 + 10 = 91 minutes
    assert warmup.confirmed == at(0, 5, 49)
    assert warmup.first_rise_minutes() == pytest.approx(25.0)
    assert warmup.result == Result.SAMPLE


def settle_days(home: Home, settled: float, days: int, *, comfort: float = COMFORT) -> None:
    """``days`` days with a comfort period from 07:00 to 23:00 in which the room settles at
    ``settled`` from 2 hours after its start, from day 0 or the day the room counts: the clock
    never goes back to a day already counted."""
    toy = home.toys["living"]
    counted = home.preheat.rooms["living"].day
    first = 0 if counted is None else (counted - DAY).days
    for day in range(first, first + days):
        home.states["living"].comfort = comfort
        toy.t0, toy.top, toy.since = settled, settled, None
        home.preheat.day_check(at(day, 0))
        home.run(at(day, 6, 50), at(day, 23, 10), at(day, 7), period=timedelta(hours=16))
    home.preheat.day_check(at(first + days, 0))


def test_p4_the_reach_level_is_comfort_less_the_shortfall_of_the_last_7_settled_days() -> None:
    home = Home(toys={"living": Toy()})
    learner = home.preheat.rooms["living"]
    settle_days(home, 20.7, 2)
    # Until 3 such days exist the shortfall is 0: judged at the comfort temperature less 0.2 K.
    assert learner.shortfalls == [0.3, 0.3]
    assert home.preheat.reach_level(learner, COMFORT) == COMFORT
    assert home.preheat.threshold(learner, COMFORT) == pytest.approx(20.8)
    settle_days(home, 20.7, 1)
    assert home.preheat.reach_level(learner, COMFORT) == pytest.approx(20.7)
    # A changed comfort temperature moves it by the same amount.
    assert home.preheat.reach_level(learner, 22.0) == pytest.approx(21.7)
    # The median of the last 7 days.
    for settled in (20.5, 20.5, 20.5, 20.5, 20.5):
        settle_days(home, settled, 1)
    assert learner.shortfalls == [0.3, 0.3, 0.5, 0.5, 0.5, 0.5, 0.5]
    assert home.preheat.reach_level(learner, COMFORT) == pytest.approx(20.5)


def test_p4_a_day_counts_only_with_an_hour_of_settled_comfort() -> None:
    home = Home(toys={"living": Toy(t0=20.5, top=20.5)})
    learner = home.preheat.rooms["living"]
    for day in range(3):
        home.preheat.day_check(at(day, 0))
        # 07:00 to 09:59: settled from 09:00, under an hour.
        home.run(at(day, 6, 50), at(day, 10, 10), at(day, 7), period=timedelta(minutes=179))
    home.preheat.day_check(at(3, 0))
    assert learner.shortfalls == []
    # A window open meanwhile does not count either.
    home = Home(toys={"living": Toy(t0=20.5, top=20.5)})
    learner = home.preheat.rooms["living"]
    home.preheat.day_check(at(0, 0))
    home.run(
        at(0, 6, 50),
        at(0, 12, 10),
        at(0, 7),
        period=timedelta(hours=5),
        each=lambda now, _r: Minute(window=now >= at(0, 9, 30)),
    )
    home.preheat.day_check(at(1, 0))
    assert learner.shortfalls == []


def test_p4_only_readings_on_the_room_s_basis_count_for_its_shortfall() -> None:
    """A room on its room sensor whose sensor was stale for a whole comfort period: the
    thermostats' reading, 1.5 K below comfort, counts nothing towards its shortfall."""
    shortfalls: list[list[float]] = []
    for basis in (Basis.THERMOSTATS, Basis.ROOM_SENSOR):
        home = Home(toys={"living": Toy(t0=19.5, top=19.5)})
        home.preheat.day_check(at(0, 0))
        home.run(
            at(0, 6, 50),
            at(0, 23, 10),
            at(0, 7),
            period=timedelta(hours=16),
            each=lambda _now, _r, basis=basis: Minute(basis=basis),
        )
        home.preheat.day_check(at(1, 0))
        shortfalls.append(home.preheat.rooms["living"].shortfalls)
    assert shortfalls == [[], [1.5]]


def test_p4_after_its_end_a_warm_up_records_nothing_once_a_window_is_open() -> None:
    """A warm-up that reached a threshold 0.5 K low goes on recording up to the comfort
    temperature less 0.2 K, so that a higher reach level judges it again; a window opened before
    its pause begins (the reason still ``comfort``) ends that."""
    preheat = bare()
    learner = preheat.rooms["living"]
    learner.shortfalls = [0.5] * 3  # reach level 20.5, threshold 20.3

    def seen(
        now: datetime, temperature: float, *, window: bool = False, why: str = "comfort"
    ) -> None:
        preheat.observe(
            "living",
            now,
            Observation(
                why,
                temperature,
                Basis.ROOM_SENSOR,
                COMFORT,
                window,
                True,
                True,
                "auto",
                None,
                False,
            ),
        )

    seen(at(0, 6, 59), 18.0, why="eco")
    seen(at(0, 7), 18.0)
    seen(at(0, 8), 20.3)
    warmup = learner.warmups[-1]
    assert warmup.reached is not None
    assert warmup.tracking
    seen(at(0, 8, 5), 20.5, window=True)
    seen(at(0, 8, 10), 20.8)
    assert not warmup.tracking
    assert warmup.minutes_to(20.5) is None
    assert warmup.minutes_to(20.3) == 60


def test_p4_a_shortfall_over_a_kelvin_is_judged_at_one_kelvin_and_is_doubtful() -> None:
    home = Home(toys={"living": Toy()})
    home.learnt()
    learner = home.preheat.rooms["living"]
    settle_days(home, 19.8, 3)
    assert home.preheat.shortfall(learner) == pytest.approx(1.2)
    assert home.preheat.reach_level(learner, COMFORT) == pytest.approx(20.0)
    assert learner.doubt is Doubt.LOW_LEVEL


def test_p4_a_stored_warm_up_is_judged_again_when_the_reach_level_changes() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    learner = home.preheat.rooms["living"]
    # Judged at a reach level 0.5 K below comfort, it ends at 20.3 °C, 61 minutes in.
    learner.shortfalls = [0.5, 0.5, 0.5]
    comfort_start = home.morning(0, period=timedelta(hours=4))
    warmup = home.last()
    assert warmup.reached == comfort_start + timedelta(minutes=61)
    # It went on recording after its end, up to the comfort temperature less 0.2 K.
    assert warmup.minutes_to(20.8) == 71
    assert warmup.minutes_to(20.5) == 65
    assert home.preheat.model(learner, comfort_start).samples == 1
    learner.shortfalls = [0.3, 0.3, 0.3]
    learner.revision += 1
    # (65 - 15) / 2.5 = 20 at the new threshold as at the old one, from other minutes.
    assert warmup.rate(home.preheat.threshold(learner, COMFORT), 15.0) == pytest.approx(20.0)
    assert home.preheat.threshold(learner, COMFORT) == pytest.approx(20.5)


def test_p4_a_changed_dead_time_changes_every_rate() -> None:
    home = Home(toys={"living": Toy()})
    home.learnt()
    learner = home.preheat.rooms["living"]
    assert home.preheat.model(learner, at(0, 5), COMFORT).rate == pytest.approx(20.0)
    config = PreheatConfig(dead_time=timedelta(minutes=25))
    home.preheat.configure(config, home.setups())
    # Each made warm-up took 15 + 20 x rise minutes: (15 + 20 x 3.3 - 25) / 3.3.
    expected = (15 + 20 * 3.3 - 25) / 3.3
    assert home.preheat.model(learner, at(0, 5), COMFORT).rate == pytest.approx(expected, abs=0.01)


def faster(preheat: Preheat, on: bool, slow: int, fast: int) -> Any:
    """The model of a room with ``slow`` warm-ups of 60 minutes a kelvin and ``fast`` later ones
    of 20 in which the full target was sent; ``on``: the room's ``full_warmup`` now."""
    setup = RoomSetup("Living", Basis.ROOM_SENSOR, True, ("a",), full_warmup=on)
    preheat.configure(PreheatConfig(), {"living": setup})
    room = preheat.rooms["living"]
    if not room.samples:
        for index in range(slow + fast):
            sample = made(at(index, 7), 60.0 if index < slow else 20.0)
            sample.full = index >= slow
            room.samples.append(sample)
    return preheat.model(room, at(slow + fast, 12), COMFORT)


def test_p7_the_full_target_switched_off_again_counts_only_warm_ups_without_it() -> None:
    """Work package 108: those with it are faster, and would start the room too late. With it on
    all count, the slower ones too: that starts it too early at first, never too late."""
    preheat = Preheat(PreheatConfig(), ZONE)
    assert faster(preheat, True, 8, 9).rate < 60.0
    # The same warm-ups, right after the key was taken away: nothing of the old model is kept.
    assert faster(preheat, False, 8, 9).rate == pytest.approx(60.0)


def test_p7_until_enough_warm_ups_without_the_full_target_are_known_all_count() -> None:
    model = faster(Preheat(PreheatConfig(), ZONE), False, 7, 8)
    assert model.rate is not None
    assert model.rate < 60.0


def test_p11_a_warm_up_keeps_whether_the_full_target_was_sent() -> None:
    warmup = made(at(0, 7), 30.0)
    assert "full" not in warmup.to_dict()  # the file of a home without it stays as it was
    warmup.full = True
    restored = Warmup.from_dict(json.loads(json.dumps(warmup.to_dict())))
    assert restored is not None
    assert restored.full


def test_p4_the_outdoor_mean_needs_three_quarters_of_the_warm_up() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.morning(0, each=lambda _n, _r: Minute(outdoor=-4.0))
    assert home.last().outdoor() == pytest.approx(-4.0)
    home = Home(toys={"living": Toy(t0=18.0)})
    home.morning(0, each=lambda now, _r: Minute(outdoor=-4.0 if now < at(0, 7, 43) else None))
    assert home.last().outdoor() is None  # 43 of 71 minutes
    home = Home(toys={"living": Toy(t0=18.0)})
    home.morning(0, each=lambda now, _r: Minute(outdoor=-4.0 if now < at(0, 7, 54) else None))
    assert home.last().outdoor() == pytest.approx(-4.0)  # 54 of 71 minutes


# --- P5: what is discarded ----------------------------------------------------------------------


def window_at(start: datetime, end: datetime) -> Callable[[datetime, str], Minute]:
    return lambda now, _r: Minute(window=start <= now < end)


@pytest.mark.parametrize(
    ("each", "result"),
    [
        (window_at(at(0, 6, 35), at(0, 6, 40)), Result.WINDOW),  # within 30 minutes before
        (window_at(at(0, 6, 20), at(0, 6, 25)), Result.SAMPLE),  # 35 minutes before
        (window_at(at(0, 7, 30), at(0, 7, 31)), Result.WINDOW),  # in it
        (lambda _n, _r: Minute(outdoor=1.0), Result.SAMPLE),
        (lambda now, _r: Minute(ok=now != at(0, 7, 20)), Result.THERMOSTAT),
        (
            lambda now, _r: Minute(basis=Basis.THERMOSTATS if now == at(0, 7, 20) else True),
            Result.TEMPERATURE,
        ),
        (
            lambda now, _r: Minute(
                temperature=None if at(0, 7, 20) <= now < at(0, 7, 31) else True
            ),
            Result.TEMPERATURE,
        ),  # 11 minutes not known
        (
            lambda now, _r: Minute(
                temperature=None if at(0, 7, 20) <= now < at(0, 7, 30) else True
            ),
            Result.SAMPLE,
        ),  # 10 minutes not known
    ],
)
def test_p5_each_cause_on_its_own(each: Callable[[datetime, str], Minute], result: str) -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.morning(0, each=each)
    assert home.last().result == result


def test_p5_reason_a_boost_or_the_end_of_the_comfort_period_before_it_ended() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.states["living"].hand = None
    home.run(at(0, 6, 50), at(0, 7, 20), at(0, 7))
    home.states["living"].hand = Boost(25.0, at(0, 7, 50))
    home.run(at(0, 7, 20), at(0, 9), at(0, 7))
    assert home.last().result == Result.REASON
    home = Home(toys={"living": Toy(t0=18.0)})
    home.morning(0, period=timedelta(minutes=50))
    assert home.last().result == Result.REASON


def test_p5_comfort_changed() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.run(at(0, 6, 50), at(0, 7, 20), at(0, 7))
    home.states["living"].comfort = 21.5
    home.run(at(0, 7, 20), at(0, 11, 30), at(0, 7), period=timedelta(hours=6))
    assert home.last().result == Result.COMFORT_CHANGED


def test_p5_stopped_and_still_starting() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.run(at(0, 6, 50), at(0, 7, 20), at(0, 7))
    home.preheat.stop(at(0, 7, 20))
    assert home.last().result == Result.STOPPED
    home = Home(toys={"living": Toy(t0=18.0)})
    home.preheat.started = False
    home.run(at(0, 6, 50), at(0, 7, 5), at(0, 7))
    home.preheat.started = True
    home.run(at(0, 7, 5), at(0, 10), at(0, 7))
    assert home.preheat.rooms["living"].warmups == []


def test_p5_home_mode_heat_hours_and_rate() -> None:
    preheat = Preheat(PreheatConfig(), ZONE)
    preheat.configure(PreheatConfig(), {"living": RoomSetup("living", Basis.ROOM_SENSOR, True, ())})

    def observe(now: datetime, reason: str, temperature: float, mode: str = "auto") -> None:
        preheat.observe(
            "living",
            now,
            Observation(
                reason,
                temperature,
                Basis.ROOM_SENSOR,
                COMFORT,
                False,
                True,
                True,
                mode,
                None,
                reason == "comfort",
            ),
        )

    observe(at(0, 6, 59), "eco", 18.0)
    observe(at(0, 7), "comfort", 18.0)
    observe(at(0, 7, 30), "comfort", 19.0, "away")
    observe(at(0, 8, 30), "comfort", 21.0)
    assert preheat.rooms["living"].warmups[-1].result == Result.HOME_MODE
    hours = Preheat(PreheatConfig(heat_hours=(5 * 60, 23 * 60)), ZONE)
    hours.configure(hours.config, {"living": RoomSetup("living", Basis.ROOM_SENSOR, True, ())})
    preheat = hours
    observe(at(0, 4, 29), "eco", 18.0)
    observe(at(0, 4, 30), "comfort", 18.0)
    observe(at(0, 6), "comfort", 21.0)
    assert preheat.rooms["living"].warmups[-1].result == Result.HEAT_HOURS
    # Reached 3 minutes after its start with dead_time 15: a rate below 1 minute per kelvin.
    observe(at(1, 6, 59), "eco", 18.0)
    observe(at(1, 7), "comfort", 18.0)
    observe(at(1, 7, 3), "comfort", 21.0)
    assert preheat.rooms["living"].warmups[-1].result == Result.RATE
    # With min_rise 0.5: half a kelvin in 200 minutes is (200 - 15) / 0.5 = 370 per kelvin.
    slow = Preheat(PreheatConfig(min_rise=0.5), ZONE)
    slow.configure(slow.config, {"living": RoomSetup("living", Basis.ROOM_SENSOR, True, ())})
    preheat = slow
    observe(at(2, 6, 59), "eco", 20.3)
    observe(at(2, 7), "comfort", 20.3)
    observe(at(2, 8, 40), "comfort", 20.3)
    observe(at(2, 10, 20), "comfort", 20.8)
    assert preheat.rooms["living"].warmups[-1].result == Result.RATE


def test_p5_the_first_cause_in_its_order_is_kept() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.run(
        at(0, 6, 50),
        at(0, 7, 10),
        at(0, 7),
        each=lambda now, _r: Minute(window=now == at(0, 7, 3), ok=now != at(0, 7, 2)),
    )
    home.states["living"].hand = Boost(25.0, at(0, 7, 50))
    home.run(at(0, 7, 10), at(0, 9), at(0, 7))
    warmup = home.last()
    assert {Result.WINDOW, Result.REASON, Result.THERMOSTAT} <= warmup.flags
    assert warmup.result == Result.WINDOW


def test_p5_a_warm_up_begun_when_someone_came_home_inside_a_no_heat_time() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.learnt()
    home.preheat.rooms["living"].own = NoHeat(4 * 60, 5 * 60, DAY, DAY + timedelta(days=14))
    home.run(at(0, 3), at(0, 8), at(0, 4), each=lambda now, _r: Minute(away=now < at(0, 4, 30)))
    warmup = home.last()
    assert warmup.came_home
    assert warmup.result == Result.NO_HEAT_TIME


# --- P6: the boiler's night, learnt -------------------------------------------------------------

SIX: Final = (6, 0)


def night_home(*rooms: str, boiler: time | None = time(5, 0), **toy: Any) -> Home:
    """Rooms that learnt 20 minutes per kelvin (usual first rise 25 minutes) at 17.0 °C, so that
    for 06:00 they start at 04:19, in a home whose boiler heats from ``boiler``."""
    toys = {room: Toy(t0=17.0, boiler=boiler, **toy) for room in rooms or ("living",)}
    home = Home(toys=toys)
    for room in toys:
        home.learnt(room)
    return home


def test_p6_a_late_pre_heat_finds_the_no_heat_time() -> None:
    home = night_home()
    home.morning(0, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT)) == "04:19"
    warmup = home.last()
    # First rise at 05:25, 66 minutes after the confirmation; the usual is 25.
    assert warmup.first_rise_minutes() == pytest.approx(66.0)
    assert warmup.result == Result.NO_HEAT
    own = home.preheat.rooms["living"].own
    assert own is not None
    # From max_lead before 06:00, rounded down, to its heat arrival, 04:19 + 66 - 25, rounded up.
    assert (own.start, own.end) == (4 * 60, 5 * 60)
    assert warmup not in home.preheat.rooms["living"].samples
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    # The next morning it starts at its end, and that warm-up is a sample.
    home.morning(1, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "05:00"
    assert home.last().result == Result.SAMPLE
    # A boiler that starts at 05:02: 04:19 + 68 - 25 is 05:02, rounded up to 05:05.
    home = night_home(boiler=time(5, 2))
    home.morning(0, SIX)
    own = home.preheat.rooms["living"].own
    assert own is not None
    assert (own.start, own.end) == (4 * 60, 5 * 60 + 5)


def test_p6_a_later_late_warm_up_sets_the_end() -> None:
    home = night_home()
    home.morning(0, SIX)
    home.toys["living"].boiler = time(5, 30)
    home.morning(1, SIX)
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:30"]


def test_p6_the_samples_a_pre_heat_began_inside_it_become_no_heat() -> None:
    home = night_home()
    learner = home.preheat.rooms["living"]
    inside_it = made(at(-3, 4, 30), 20.0, preheat=True, comfort_start=at(-3, 6))
    outside = made(at(-2, 5, 10), 20.0, preheat=True, comfort_start=at(-2, 6))
    learner.samples += [inside_it, outside]
    home.morning(0, SIX)
    assert inside_it not in learner.samples
    assert inside_it.result == Result.NO_HEAT
    assert outside in learner.samples


def test_p6_a_warm_up_another_cause_discards_is_never_no_heat() -> None:
    home = night_home()
    home.morning(0, SIX, each=lambda now, _r: Minute(window=now == at(0, 4, 50)))
    assert home.last().result == Result.WINDOW
    assert home.preheat.rooms["living"].own is None
    # A window open at 04:00, 19 minutes before the pre-heat: it runs on and rises late.
    home = night_home()
    home.morning(0, SIX, each=lambda now, _r: Minute(window=now == at(0, 4)))
    warmup = home.last()
    assert warmup.first_rise_minutes() == pytest.approx(66.0)
    assert warmup.result == Result.WINDOW
    assert home.preheat.rooms["living"].own is None


def test_p6_an_end_at_or_after_the_comfort_start_takes_effect_on_the_second_morning() -> None:
    home = night_home(boiler=time(6, 30))
    home.morning(0, SIX)
    assert home.last().result == Result.NO_HEAT
    # One odd morning: none applies, not even one cut at the comfort start.
    assert home.preheat.no_heat_shown("living", DAY) == []
    home.morning(1, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "04:19"
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-06:30"]
    home.morning(2, SIX)
    assert home.first("living", Reason.PREHEAT, at(2, 0)) is None
    assert home.plan().because is None or home.preheat.rooms["living"].warmups


def test_p6_a_long_end_leaves_the_time_as_it_was_until_a_second_morning() -> None:
    home = night_home()
    home.morning(0, SIX)
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    home.toys["living"].boiler = time(6, 30)
    home.morning(1, SIX)
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    # A late warm-up showed the time, if with a longer end: it does not give way for 28 days.
    own = home.preheat.rooms["living"].own
    assert own is not None
    assert (own.last_shown, own.late_shown) == (DAY, DAY + timedelta(days=1))
    home.morning(2, SIX)
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-06:30"]


def test_p6_a_heat_arrival_inside_a_no_heat_time_ends_it_there_from_any_room() -> None:
    home = night_home("living", "office", boiler=None)
    home.preheat.set_switch(False)
    learner = home.preheat.rooms["living"]
    learner.own = NoHeat(4 * 60, 5 * 60 + 30, at(-1, 0).date(), DAY + timedelta(days=13))
    # The office's comfort begins at 05:00; its radiator heats at once and its first rise
    # comes as usual: heat at 05:00 + 25 - 25 = 05:00.
    home.run(at(0, 4, 50), at(0, 7), at(0, 5), rooms=("office",))
    assert home.last("office").start == at(0, 5)
    assert home.last("office").result == Result.SAMPLE
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    # The room's own warm-up proves the same: one begun at 04:30 (its comfort start) with heat.
    home = night_home(boiler=None)
    home.preheat.set_switch(False)
    home.preheat.rooms["living"].own = NoHeat(
        4 * 60, 5 * 60 + 30, at(-1, 0).date(), DAY + timedelta(days=13)
    )
    home.run(at(0, 4, 20), at(0, 7), at(0, 4, 30))
    assert home.last().start == at(0, 4, 30)
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-04:30"]


def test_p6_a_heat_arrival_at_or_before_its_start_forgets_it() -> None:
    home = night_home("living", "office", boiler=None)
    home.preheat.set_switch(False)
    home.preheat.rooms["living"].own = NoHeat(
        4 * 60, 5 * 60, at(-1, 0).date(), DAY + timedelta(days=13)
    )
    home.toys["office"].dead = 5.0  # quicker than it learnt: first rise after 15 minutes
    home.run(at(0, 3, 30), at(0, 6), at(0, 4, 5), rooms=("office",))
    # Begun at 04:05, its heat arrived at 04:05 + 15 - 25, rounded up: 03:55, before 04:00.
    assert home.last("office").start == at(0, 4, 5)
    assert home.last("office").result == Result.SAMPLE
    assert home.preheat.no_heat_shown("living", DAY) == []
    assert home.preheat.own_time(home.preheat.rooms["living"]) is None


def test_p6_one_room_s_no_heat_time_applies_to_no_other_room() -> None:
    """A stuck radiator in the living room; the office's comfort begins at 07:30, so its heat
    arrivals (about 05:50) lie outside the living room's time and end nothing of it."""
    home = night_home("living", "office", boiler=None)
    home.toys["living"].stuck_until = time(5, 0)
    for day in range(3):
        home.morning(day, SIX, rooms=("living",))
        home.morning(day, (7, 30), rooms=("office",))
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    assert home.preheat.no_heat_shown("office", DAY) == []
    assert home.preheat.home_time() is None
    # A room that found none starts where P2 says, also inside the living room's time.
    home.toys["office"].since = None
    home.run(at(3, 3), at(3, 6), at(3, 6), rooms=("office",))
    assert hhmm(home.first("office", Reason.PREHEAT, at(3, 0))) == "04:19"


def test_p6_two_rooms_make_the_home_s_no_heat_time_for_a_third_that_found_none() -> None:
    home = night_home("living", "office", "hall")
    today = DAY
    home.preheat.rooms["living"].own = NoHeat(4 * 60, 5 * 60 + 10, today, today + timedelta(14))
    home.preheat.rooms["office"].own = NoHeat(4 * 60 + 30, 5 * 60, today, today + timedelta(14))
    home_time = home.preheat.home_time()
    assert home_time is not None
    assert home_time[:2] == (4 * 60, 5 * 60)  # the earliest start to the earliest end
    assert home.preheat.no_heat_shown("hall", today) == ["04:00-05:00"]
    home.run(at(0, 3), at(0, 6), at(0, 6), rooms=("hall",))
    assert hhmm(home.first("hall", Reason.PREHEAT)) == "05:00"


def test_p6_a_probe_14_days_after_the_last_late_rise_starts_30_minutes_before_the_end() -> None:
    home = night_home()
    home.morning(0, SIX)  # finds 04:00-05:00
    for day in range(1, 14):
        home.morning(day, SIX)
        assert hhmm(home.first("living", Reason.PREHEAT, at(day, 0))) == "05:00", day
    home.morning(14, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(14, 0))) == "04:30"
    probe = home.last()
    assert probe.probe
    # It rose late: no_heat, the end set again, and the next probe 14 days later.
    assert probe.result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    own = home.preheat.rooms["living"].own
    assert own is not None
    assert own.probe_due == DAY + timedelta(days=28)
    home.morning(15, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(15, 0))) == "05:00"


def test_p6_a_probe_that_rises_in_time_ends_the_time_and_probes_again_the_next_morning() -> None:
    home = night_home()
    home.morning(0, SIX)  # finds 04:00-05:00
    learner = home.preheat.rooms["living"]
    assert learner.own is not None
    learner.own.probe_due = DAY + timedelta(days=1)
    home.toys["living"].boiler = time(4, 30)  # the boiler starts earlier now
    home.morning(1, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "04:30"
    assert home.last().probe
    assert home.last().result == Result.SAMPLE
    # Its heat arrival, 04:30, ends the time; the next morning probes again.
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-04:30"]
    assert learner.own.probe_due == DAY + timedelta(days=2)
    home.toys["living"].boiler = time(4, 0)
    home.morning(2, SIX)
    # Up to 30 minutes before the end, or the start P2 computes when that is later.
    assert hhmm(home.first("living", Reason.PREHEAT, at(2, 0))) == "04:19"
    assert home.last().probe
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-04:20"]


def test_p6_the_owner_is_told_when_it_first_applies_and_when_it_moves_15_minutes() -> None:
    home = night_home("living", "office", "hall")
    home.morning(0, SIX, rooms=("living",))
    notes = home.preheat.take_notifications()
    assert [note.message.split(". ")[-1] for note in notes] == ["living: from 05:00."]
    assert notes[0].key == "preheat"
    # A probe that rose late at 04:55: the end moves by a 5-minute step, which is not told.
    learner = home.preheat.rooms["living"]
    assert learner.own is not None
    learner.own.probe_due = DAY + timedelta(days=1)
    home.toys["living"].boiler = time(4, 55)
    home.morning(1, SIX, rooms=("living",))
    assert home.last().probe
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-04:55"]
    assert home.preheat.take_notifications() == []
    # The office finds one too: the home's applies to all three, told in one message, without
    # the living room, for which it moved by 5 minutes only.
    home.morning(2, SIX, rooms=("office",))
    notes = home.preheat.take_notifications()
    assert len(notes) == 1
    assert "office: from 05:00" in notes[0].message
    assert "hall: from 04:55" in notes[0].message
    assert "living" not in notes[0].message
    home.toys["living"].boiler = time(5, 30)
    home.toys["office"].boiler = time(5, 30)
    home.morning(3, SIX, rooms=("living", "office"))
    # Two warm-ups, two changes: the living room's moves its own time, the office's then the
    # home's, which concerns the office and the hall alike and comes as one message.
    first, second = home.preheat.take_notifications()
    assert first.message.endswith("living: now from 05:30 (was 05:00).")  # as last told
    assert second.message.endswith(
        "office: now from 05:30 (was 05:00); hall: now from 05:30 (was 04:55)."
    )


def test_p6_the_usual_first_rise_comes_from_comfort_starts_and_is_never_below_dead_time() -> None:
    home = Home(toys={"living": Toy(basis=Basis.THERMOSTATS)})
    learner = home.preheat.rooms["living"]
    assert home.preheat.usual_first_rise(learner) == 15.0  # dead_time while fewer than 3
    for day in range(3):
        learner.samples.append(made(at(-day - 1, 7), 20.0, basis=Basis.THERMOSTATS, first_rise=5.0))
    # A reading in steps of 0.5 K can take its first step within minutes: never below 15.
    assert home.preheat.usual_first_rise(learner) == 15.0
    thermostats = Basis.THERMOSTATS
    learner.samples = [
        made(at(-d - 1, 7), 20.0, basis=thermostats, first_rise=40.0) for d in range(3)
    ]
    learner.samples += [
        made(
            at(-d - 5, 4, 30),
            20.0,
            basis=thermostats,
            first_rise=90.0,
            preheat=True,
            comfort_start=at(-d - 5, 6),
        )
        for d in range(5)
    ]
    assert home.preheat.usual_first_rise(learner) == 40.0
    after = made(
        at(-20, 5), 20.0, basis=thermostats, first_rise=10.0, preheat=True, comfort_start=at(-20, 6)
    )
    after.after_no_heat = True
    learner.samples += [after] * 3
    assert home.preheat.usual_first_rise(learner) == 25.0  # median of 40 x 3 and 10 x 3


def test_p6_a_late_rise_at_the_comfort_start_is_a_sample_and_a_slow_radiator_finds_none() -> None:
    home = night_home(boiler=time(6, 30))
    home.preheat.set_switch(False)
    home.morning(0, SIX)
    assert home.last().result == Result.SAMPLE
    assert home.preheat.rooms["living"].own is None
    # A radiator whose first rise always takes an hour, in a home whose boiler heats.
    home = Home(toys={"living": Toy(t0=17.0, dead=50.0)})
    learner = home.preheat.rooms["living"]
    learner.samples = [made(at(-d - 1, 7), 20.0, first_rise=60.0) for d in range(8)]
    learner.revision += 1
    home.morning(0, SIX)
    assert home.first("living", Reason.PREHEAT) is not None
    assert home.last().result == Result.SAMPLE
    assert learner.own is None


def test_p6_a_slow_radiator_finds_no_no_heat_time_after_twice_the_samples_kept() -> None:
    """The usual first rise comes from warm-ups the schedule began; once pre-heat acts, every new
    sample is a pre-heat, and after 60 of them none of those is left. The usual first rise then
    stays as it was last found, so that a radiator that always takes an hour to rise, in a home
    whose boiler heats around the clock, never finds a no-heat time."""
    home = Home(toys={"living": Toy(t0=17.5, dead=50.0)})
    home.learnt(first_rise=60.0)
    learner = home.preheat.rooms["living"]
    days = 2 * SAMPLES_KEPT + 5
    results = set()
    for day in range(days):
        home.morning(day)
        results.add(home.last().result)
        assert learner.own is None, day
    assert results == {Result.SAMPLE}
    assert len(learner.samples) == SAMPLES_KEPT
    assert all(sample.preheat for sample in learner.samples)
    assert home.preheat.usual_first_rise(learner) == pytest.approx(60.0)
    assert home.first("living", Reason.PREHEAT, at(days - 1, 0)) is not None
    notes = home.preheat.take_notifications()
    assert not any("give no heat" in note.message for note in notes)


def evening_without_heat(home: Home, day: int, until: time = time(16, 40)) -> None:
    """A pre-heat of the living room for 17:00, begun at 15:19, whose radiator gives no heat
    until ``until`` (air in it, say)."""
    toy = home.toys["living"]
    toy.since, toy.stuck_until = None, until
    home.run(at(day, 14), at(day, 20), at(day, 17), rooms=("living",))
    toy.stuck_until = None


def test_p6_a_no_heat_warm_up_at_another_time_of_day_changes_no_no_heat_time() -> None:
    """One evening without heat in a room whose no-heat time is the boiler's night: it is
    ``no_heat``, but it neither stretches the night's time to the evening nor takes the morning's
    samples with it."""
    home = night_home()
    home.morning(0, SIX)  # finds 04:00-05:00
    home.morning(1, SIX)  # a sample, begun at 05:00
    learner = home.preheat.rooms["living"]
    samples = len(learner.samples)
    evening_without_heat(home, 1)
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 14))) == "15:19"
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    assert len(learner.samples) == samples
    home.morning(2, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(2, 0))) == "05:00"
    # A late morning without heat until 07:40, for 08:30: from 06:30 to its heat arrival, within
    # 6 hours of the night's time but apart from it, so it changes it neither.
    toy = home.toys["living"]
    toy.since, toy.stuck_until = None, time(7, 40)
    home.run(at(3, 6), at(3, 10, 30), at(3, 8, 30))
    toy.stuck_until = None
    assert hhmm(home.first("living", Reason.PREHEAT, at(3, 6))) == "06:49"
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY + timedelta(days=3)) == ["04:00-05:00"]


def pending_since_an_evening(home: Home) -> None:
    """An evening whose heat came at 17:30, after its comfort start: a time that applies to
    nothing until a second evening shows one."""
    evening_without_heat(home, 0, until=time(17, 30))
    assert home.last().result == Result.NO_HEAT
    own = home.preheat.rooms["living"].own
    assert own is not None
    assert (own.start, own.end, own.long_end) == (15 * 60, None, 17 * 60 + 30)


def forgotten_since_an_afternoon(home: Home) -> None:
    """A time from 15:00 to 16:40, not due for a probe for weeks, that heat shown from its start
    has forgotten."""
    home.preheat.rooms["living"].own = NoHeat(15 * 60, 16 * 60 + 40, DAY, DAY + timedelta(60))
    home.preheat.proofs.append(Proof(DAY, 15 * 60, 14 * 60 + 55))


@pytest.mark.parametrize("before", [pending_since_an_evening, forgotten_since_an_afternoon])
def test_p6_a_time_that_applies_to_nothing_gives_way_to_one_two_mornings_show(
    before: Callable[[Home], None],
) -> None:
    """Issue #106. The room's time applies to nothing, and a no_heat warm-up at another time of
    day left it as it was: the boiler's night, which every morning then showed, was never
    learnt. Now the first morning's time is kept as the room's other time, and the second
    morning's, which overlaps it, takes the room's time's place."""
    home = night_home()
    before(home)
    learner = home.preheat.rooms["living"]
    assert home.preheat.own_time(learner) is None
    assert home.preheat.no_heat_shown("living", DAY) == []
    home.morning(1, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "04:19"
    assert home.last().result == Result.NO_HEAT
    # One morning: kept as the room's other time, which applies to nothing.
    assert home.preheat.no_heat_shown("living", DAY) == []
    assert learner.other is not None
    assert (learner.other.start, learner.other.end) == (4 * 60, 5 * 60)
    home.morning(2, SIX)
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    assert learner.other is None
    assert learner.own is not None
    assert learner.own.probe_due == DAY + timedelta(days=16)
    home.morning(3, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(3, 0))) == "05:00"
    assert home.last().result == Result.SAMPLE


def test_p6_the_other_time_that_takes_the_place_is_told_and_takes_its_samples() -> None:
    """The second morning's heat came after the comfort start: the other time still takes the
    place of the room's, which applied to nothing, with the end the first morning showed. The
    owner is told, and the samples a pre-heat began inside it leave the model, as when a room
    finds its first no-heat time."""
    home = night_home()
    pending_since_an_evening(home)
    learner = home.preheat.rooms["living"]
    inside_it = made(at(-3, 4, 30), 20.0, preheat=True, comfort_start=at(-3, 6))
    learner.samples.append(inside_it)
    home.preheat.take_notifications()
    home.morning(1, SIX)
    assert home.preheat.take_notifications() == []
    assert inside_it in learner.samples
    home.toys["living"].boiler = time(6, 30)
    home.morning(2, SIX)
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]
    assert learner.own is not None
    assert learner.own.long_end == 6 * 60 + 30  # shown once: it takes effect on a second morning
    (note,) = home.preheat.take_notifications()
    assert note.message.endswith("living: from 05:00.")
    assert inside_it not in learner.samples
    assert inside_it.result == Result.NO_HEAT


def test_p6_a_time_no_probe_reaches_gives_way_28_days_after_a_late_warm_up_showed_it() -> None:
    """Issue #106, the reviewer's first run. An evening without heat before the boiler's night
    was found leaves the living room 15:00 to 16:40; from then on it is pre-heated in the
    mornings only, and that time's probe never comes. Every morning in the boiler's night is
    no_heat and gives no sample, and the office's night makes no home's time with it. Once no
    late warm-up has shown the evening's time for 28 days, the night the mornings show takes its
    place: the living room learns its mornings again, and the home has its night."""
    home = night_home("living", "office")
    evening_without_heat(home, 0)
    living = home.preheat.rooms["living"]
    assert home.preheat.no_heat_shown("living", DAY) == ["15:00-16:40"]
    assert living.own is not None
    assert living.own.late_shown == DAY
    samples = len(living.samples)
    home.preheat.take_notifications()
    for day in range(1, 28):
        home.morning(day, SIX)
        today = DAY + timedelta(days=day)
        assert home.last("living").result == Result.NO_HEAT, day
        assert home.preheat.no_heat_shown("living", today) == ["15:00-16:40"], day
        assert home.preheat.no_heat_shown("office", today) == ["04:00-05:00"], day
    assert home.preheat.home_time() is None
    assert len(living.samples) == samples
    home.preheat.take_notifications()
    home.morning(28, SIX)  # 28 days after the evening that showed it
    assert home.last("living").result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY + timedelta(days=28)) == ["04:00-05:00"]
    home_time = home.preheat.home_time()
    assert home_time is not None
    assert home_time[:2] == (4 * 60, 5 * 60)
    (note,) = home.preheat.take_notifications()
    assert note.message.endswith("living: now from 05:00 (was 16:40).")
    home.morning(29, SIX)
    assert hhmm(home.first("living", Reason.PREHEAT, at(29, 0))) == "05:00"
    assert home.last("living").result == Result.SAMPLE
    assert len(living.samples) == samples + 1


def test_p6_a_time_whose_probes_rise_in_time_gives_way_28_days_after_it_was_shown_late() -> None:
    """Issue #106 with the room pre-heated every evening too (the review of #112). From day 14
    the evening's probes rise in time and cut the time to a stub of 20 minutes, which every later
    probe, rising in time at its end, would show again for ever. A probe that rose in time shows
    heat, not the time: 28 days after the one evening that rose late, the boiler's night takes
    its place, and the mornings are samples again."""
    home = night_home()
    evening_without_heat(home, 0)
    living = home.preheat.rooms["living"]

    def day_of(day: int) -> None:
        home.morning(day, SIX)
        morning = home.last()
        home.run(at(day, 14), at(day, 20), at(day, 17))
        evening = home.last()
        assert evening.start >= at(day, 14)
        assert evening.result == Result.SAMPLE, day
        if day < 28:
            assert morning.result == Result.NO_HEAT, day

    for day in range(1, 28):
        day_of(day)
        assert living.own is not None
        assert (living.own.start, living.own.late_shown) == (15 * 60, DAY), day
    # The probes found heat: the time is a stub, and its probe is not due for two weeks.
    assert home.preheat.no_heat_shown("living", DAY + timedelta(days=27)) == ["15:00-15:20"]
    assert living.own.probe_due > DAY + timedelta(days=28)
    day_of(28)
    assert home.preheat.no_heat_shown("living", DAY + timedelta(days=28)) == ["04:00-05:00"]
    day_of(29)
    assert hhmm(home.first("living", Reason.PREHEAT, at(29, 0))) == "05:00"
    assert home.preheat.rooms["living"].warmups[-2].result == Result.SAMPLE


@pytest.mark.parametrize(
    ("days", "stored", "gives_way"),
    [(27, True, False), (28, True, True), (27, False, False), (28, False, True)],
    ids=["27 days", "28 days", "27 days, old file", "28 days, old file"],
)
def test_p6_a_time_gives_way_only_28_days_after_a_late_warm_up_showed_it(
    days: int, stored: bool, gives_way: bool
) -> None:
    """The boiler's night, last shown by a late warm-up ``days`` days before the second of two
    evenings without heat, and shortened by a heat arrival since (which sets ``last_shown``):
    it gives way to the evenings' time on the 28th day. A state file from before that day was
    kept counts from ``last_shown``."""
    home = night_home()
    learner = home.preheat.rooms["living"]
    late = DAY + timedelta(days=1 - days)
    if stored:
        learner.own = NoHeat(4 * 60, 5 * 60, DAY, DAY + timedelta(days=1), late_shown=late)
    else:
        learner.own = NoHeat(4 * 60, 5 * 60, late, DAY + timedelta(days=60))
    evening_without_heat(home, 0)
    evening_without_heat(home, 1)
    assert home.last().result == Result.NO_HEAT
    shown = home.preheat.no_heat_shown("living", DAY + timedelta(days=1))
    assert shown == (["15:00-16:40"] if gives_way else ["04:00-05:00"])


def test_p6_a_time_a_late_warm_up_showed_lately_gives_way_to_no_other() -> None:
    """The boiler's night, found this morning, and two evenings without heat at the same time
    of day: the night stays the room's time, and the evenings' is only its other time."""
    home = night_home()
    home.morning(0, SIX)  # finds 04:00-05:00
    for day in (1, 2):
        evening_without_heat(home, day)
        assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY + timedelta(days=2)) == ["04:00-05:00"]
    other = home.preheat.rooms["living"].other
    assert other is not None
    assert (other.start, other.end) == (15 * 60, 16 * 60 + 40)
    # A morning that shows the night again forgets the other time.
    learner = home.preheat.rooms["living"]
    assert learner.own is not None
    learner.own.probe_due = DAY + timedelta(days=3)
    home.morning(3, SIX)
    assert home.last().probe
    assert home.last().result == Result.NO_HEAT
    assert learner.other is None


def a_later_morning_without_heat(home: Home, day: int) -> None:
    """A pre-heat for 08:30, begun at 06:49, whose radiator gives no heat until 07:40: a time
    from 06:30 to 07:40, apart from both the night's and the evening's."""
    toy = home.toys["living"]
    toy.since, toy.stuck_until = None, time(7, 40)
    home.run(at(day, 6), at(day, 10, 30), at(day, 8, 30), rooms=("living",))
    toy.stuck_until = None
    assert home.last().result == Result.NO_HEAT


def test_p6_a_warm_up_at_a_third_time_of_day_becomes_the_other_time() -> None:
    """The room's time applies to nothing, and one morning showed the night: a no_heat warm-up
    at a third time of day shows neither the room's time nor the other time a second time. It
    leaves the room's time as it was and becomes the other time itself."""
    home = night_home()
    pending_since_an_evening(home)
    home.morning(1, SIX)
    learner = home.preheat.rooms["living"]
    own = copy.deepcopy(learner.own)
    a_later_morning_without_heat(home, 2)
    assert learner.own == own
    assert home.preheat.no_heat_shown("living", DAY) == []
    assert learner.other is not None
    assert (learner.other.start, learner.other.end) == (6 * 60 + 30, 7 * 60 + 40)


def test_p6_a_second_showing_counts_only_within_14_days_of_the_first() -> None:
    """One morning shows the night, and the next no_heat morning comes 15 days later: it starts
    over as the other time, and only the morning after it, within 14 days, takes the place of
    the room's time. So two odd evenings months apart move nothing."""
    home = night_home()
    pending_since_an_evening(home)
    home.morning(1, SIX)
    learner = home.preheat.rooms["living"]
    assert learner.other is not None
    home.morning(16, SIX)
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == []
    assert learner.other is not None
    assert learner.other.last_shown == DAY + timedelta(days=16)
    home.morning(30, SIX)  # 14 days later: still counts
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]


def test_p6_a_room_whose_time_was_forgotten_takes_its_other_time_on_a_second_showing() -> None:
    """The room's own heat arrival at its time's start forgot its time, while a morning had
    shown a time with heat only after the comfort start, kept as its other time. The next such
    morning shows it a second time: it applies at once, as a room's time shown on two mornings
    does, rather than starting over as one shown on one."""
    home = night_home(boiler=time(6, 30))
    learner = home.preheat.rooms["living"]
    learner.own = None
    learner.other = NoHeat(4 * 60, None, DAY, DAY + timedelta(days=14), long_end=6 * 60 + 30)
    home.morning(1, SIX)
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-06:30"]
    assert learner.other is None


def test_p6_a_no_heat_time_grows_no_longer_than_one_warm_up_can_show() -> None:
    """From 01:00 to 04:30, and two mornings whose heat came at 07:10: joined, the time would
    last 6 hours 10 minutes, longer than max_lead and the 4 hours of a warm-up; it stays as it
    was."""
    home = night_home(boiler=time(7, 10))
    learner = home.preheat.rooms["living"]
    learner.own = NoHeat(60, 4 * 60 + 30, DAY, DAY + timedelta(days=14))
    for day in (0, 1):
        home.morning(day, SIX)
        assert hhmm(home.first("living", Reason.PREHEAT, at(day, 0))) == "04:30"
        assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["01:00-04:30"]
    # Heat at 05:50 instead: joined, 4 hours 50 minutes, more than a warm-up's 4 hours but within
    # max_lead and them together: it grows.
    home = night_home(boiler=time(5, 50))
    home.preheat.rooms["living"].own = NoHeat(60, 4 * 60 + 30, DAY, DAY + timedelta(days=14))
    home.morning(0, SIX)
    assert home.last().result == Result.NO_HEAT
    assert home.preheat.no_heat_shown("living", DAY) == ["01:00-05:50"]


def test_p6_the_home_s_time_comes_from_rooms_whose_times_overlap_in_any_order() -> None:
    owns = {
        "a": (4 * 60, 5 * 60),  # the boiler's night
        "b": (15 * 60, 16 * 60 + 40),  # air in one radiator one evening
        "c": (4 * 60 + 30, 5 * 60 + 15),
        "e": (5 * 60 + 10, 6 * 60),  # overlaps c's, not a's: c's group of three wins
    }
    found = set()
    for order in itertools.permutations((*owns, "d")):
        home = night_home(*order)
        for room, (start, end) in owns.items():
            home.preheat.rooms[room].own = NoHeat(start, end, DAY, DAY + timedelta(days=14))
        found.add(home.preheat.home_time())
    assert found == {(4 * 60, 5 * 60, DAY)}
    # A morning's time and an evening's make none.
    for order in itertools.permutations(("a", "b", "d")):
        home = night_home(*order)
        for room in ("a", "b"):
            start, end = owns[room]
            home.preheat.rooms[room].own = NoHeat(start, end, DAY, DAY + timedelta(days=14))
        assert home.preheat.home_time() is None
        assert home.preheat.no_heat_shown("d", DAY) == []


def test_p6_the_home_s_time_comes_from_the_most_rooms_whose_times_overlap() -> None:
    """Two rooms' times overlap early, three rooms' later: the three make the home's time, from
    the earliest start to the earliest end among them, in any order of the rooms."""
    owns = {
        "a": (4 * 60, 4 * 60 + 30),
        "b": (4 * 60 + 20, 5 * 60),
        "c": (5 * 60 + 30, 6 * 60 + 30),
        "d": (5 * 60 + 40, 6 * 60 + 20),
        "e": (6 * 60, 6 * 60 + 40),
    }
    found = set()
    for order in itertools.permutations(owns):
        home = night_home(*order)
        for room, (start, end) in owns.items():
            home.preheat.rooms[room].own = NoHeat(start, end, DAY, DAY + timedelta(days=14))
        found.add(home.preheat.home_time())
    assert found == {(5 * 60 + 30, 6 * 60 + 20, DAY)}


def test_p6_times_that_touch_overlap() -> None:
    """A room's time that ends as another's begins: together they make the home's time."""
    for first, second in (("a", "b"), ("b", "a")):
        home = night_home(first, second, "d")
        home.preheat.rooms["a"].own = NoHeat(4 * 60, 5 * 60, DAY, DAY + timedelta(days=14))
        home.preheat.rooms["b"].own = NoHeat(5 * 60, 5 * 60 + 30, DAY, DAY + timedelta(days=14))
        assert home.preheat.home_time() == (4 * 60, 5 * 60, DAY)
    assert overlaps(4 * 60, 5 * 60, 5 * 60, 5 * 60 + 30)
    assert overlaps(5 * 60, 5 * 60 + 30, 4 * 60, 5 * 60)
    assert not overlaps(4 * 60, 5 * 60, 5 * 60 + 5, 5 * 60 + 30)
    assert not overlaps(5 * 60 + 5, 5 * 60 + 30, 4 * 60, 5 * 60)


def test_p6_a_probe_of_a_time_shorter_than_30_minutes_moves_nothing_outside_it() -> None:
    """A no-heat time from 04:45 to 05:00, due for a probe: an evening pre-heat starts as P2
    says (16:49 lies more than half a day after the 04:30 that a probe's limit would be, which
    once moved it to the next morning, past its comfort start), and a morning's start inside the
    time is a probe there."""
    home = night_home()
    learner = home.preheat.rooms["living"]
    learner.own = NoHeat(4 * 60 + 45, 5 * 60, DAY - timedelta(days=20), DAY - timedelta(days=6))
    home.run(at(0, 15, 30), at(0, 18, 30), at(0, 18, 30))
    assert hhmm(home.first("living", Reason.PREHEAT)) == "16:49"
    home.morning(1, (6, 30))
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "04:49"
    assert home.last().probe


def test_p6_a_probe_that_p5_discards_lets_the_next_pre_heat_probe_again() -> None:
    """Nobody home for two minutes during a probe: the pre-heat ends and its warm-up shows
    nothing. Back home, the room probes again at once, before the end of the time, rather than
    waiting for it."""
    home = night_home()
    home.morning(0, SIX)  # finds 04:00-05:00
    learner = home.preheat.rooms["living"]
    assert learner.own is not None
    learner.own.probe_due = DAY + timedelta(days=1)
    home.toys["living"].since = None
    home.morning(1, SIX, each=lambda now, _r: Minute(away=at(1, 4, 31) <= now < at(1, 4, 33)))
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 0))) == "04:30"
    assert hhmm(home.first("living", Reason.PREHEAT, at(1, 4, 33))) == "04:33"
    again = home.last()
    assert again.start == at(1, 4, 33)
    assert again.probe


def test_p6_a_probe_of_the_home_s_time_that_shows_its_end_again_waits_14_days() -> None:
    """The hall, which found none, probes the home's time from 04:45; its heat arrives at 05:00,
    the end: the time is shown again, and the next morning it starts at the end."""
    home = night_home("living", "office", "hall")
    for room in ("living", "office"):
        home.preheat.rooms[room].own = NoHeat(
            4 * 60, 5 * 60, DAY - timedelta(days=14), DAY + timedelta(days=60)
        )
    home.toys["hall"].t0 = 18.3  # 75 minutes before 06:00: 04:45
    home.morning(0, SIX, rooms=("hall",))
    assert hhmm(home.first("hall", Reason.PREHEAT)) == "04:45"
    assert home.last("hall").probe
    assert home.last("hall").result == Result.SAMPLE
    assert home.preheat.home_next == DAY + timedelta(days=14)
    home.toys["hall"].since = None
    home.morning(1, SIX, rooms=("hall",))
    assert hhmm(home.first("hall", Reason.PREHEAT, at(1, 0))) == "05:00"


def test_p6_the_heat_arrivals_kept_are_those_since_a_time_was_last_shown_at_most_1000() -> None:
    preheat = bare()
    preheat.rooms["living"].usual = 71.0  # so that each warm-up's first rise is in time
    quick(preheat, at(0, 7))
    quick(preheat, at(1, 7))
    # Without a no-heat time none is older than the newest day: none could end one.
    assert [proof.day for proof in preheat.proofs] == [DAY + timedelta(days=1)]
    preheat.rooms["living"].own = NoHeat(60, 120, DAY, DAY + timedelta(days=14))
    quick(preheat, at(2, 7))
    assert [proof.day for proof in preheat.proofs] == [
        DAY + timedelta(days=1),
        DAY + timedelta(days=2),
    ]
    # The room's other time counts too (it may take the room's time's place, P6): shown on day
    # 1, it keeps day 1's while the room's own time was shown on day 2.
    learner = preheat.rooms["living"]
    learner.own = NoHeat(60, 120, DAY + timedelta(days=2), DAY + timedelta(days=16))
    learner.other = NoHeat(180, 240, DAY + timedelta(days=1), DAY + timedelta(days=15))
    quick(preheat, at(2, 12))
    assert [proof.day for proof in preheat.proofs] == [
        DAY + timedelta(days=1),
        DAY + timedelta(days=2),
        DAY + timedelta(days=2),
    ]
    learner.own, learner.other = NoHeat(60, 120, DAY, DAY + timedelta(days=14)), None
    preheat.proofs = [Proof(DAY, 60.0, 60)] * PROOFS_KEPT
    quick(preheat, at(3, 7))
    assert len(preheat.proofs) == PROOFS_KEPT
    assert preheat.proofs[-1].day == DAY + timedelta(days=3)


# --- P7: the model ------------------------------------------------------------------------------


def quick(
    preheat: Preheat,
    start: datetime,
    *,
    room: str = "living",
    minutes: float | None = 71.0,
    t0: float = 18.0,
    reason: str = "comfort",
    window: bool = False,
) -> Warmup:
    """A warm-up from eco at ``t0``, reaching 20.8 after ``minutes`` (or never), recorded with
    a handful of observations."""

    def observe(now: datetime, why: str, temperature: float, open_: bool = False) -> None:
        preheat.observe(
            room,
            now,
            # Outside a comfort period: no settled day moves the reach level meanwhile.
            Observation(
                why, temperature, Basis.ROOM_SENSOR, COMFORT, open_, True, True, "auto", None, False
            ),
        )

    observe(start - MIN, "eco", t0)
    observe(start, reason, t0, window)
    # Still at t0 every hour, as the controller reads every room at least once an hour.
    end = start + (timedelta(hours=4) if minutes is None else timedelta(minutes=minutes))
    for hour in itertools.count(1):
        if start + timedelta(hours=hour) >= end:
            break
        observe(start + timedelta(hours=hour), reason, t0)
    if minutes is None:
        observe(start + timedelta(hours=4, minutes=1), reason, 20.0)
    else:
        observe(start + timedelta(minutes=minutes), reason, 20.8)
    observe(start + timedelta(hours=4, minutes=2), "eco", t0)
    return preheat.rooms[room].warmups[-1]


def bare(min_samples: int = 8) -> Preheat:
    config = PreheatConfig(min_samples=min_samples)
    preheat = Preheat(config, ZONE)
    preheat.configure(config, {"living": RoomSetup("living", Basis.ROOM_SENSOR, True, ())})
    return preheat


def rate_minutes(rate: float) -> float:
    """The minutes to 20.8 from 18.0 at ``rate`` minutes per kelvin."""
    return 15 + rate * 2.8


def test_p7_ready_at_min_samples_and_not_one_before() -> None:
    preheat = bare()
    learner = preheat.rooms["living"]
    for day in range(7):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    assert preheat.model(learner, at(7, 0), COMFORT).rate is None
    quick(preheat, at(7, 7), minutes=rate_minutes(20.0))
    assert preheat.model(learner, at(8, 0), COMFORT).rate == pytest.approx(20.0)
    three = bare(3)
    for day in range(3):
        quick(three, at(day, 7), minutes=rate_minutes(20.0))
    assert three.model(three.rooms["living"], at(3, 0), COMFORT).rate == pytest.approx(20.0)


def test_p7_the_outlier_rule_leaves_out_one_wild_sample() -> None:
    preheat = bare()
    rates = [18.0, 19.0, 20.0, 20.0, 21.0, 22.0, 19.5, 25.0]
    for day, rate in enumerate(rates):
        quick(preheat, at(day, 7), minutes=rate_minutes(rate))
    learner = preheat.rooms["living"]
    without = preheat.model(learner, at(9, 0), COMFORT).rate
    assert without == pytest.approx(20.0, abs=0.05), "the median of the eight, not their mean"
    wild = quick(preheat, at(8, 7), minutes=rate_minutes(70.0))
    model = preheat.model(learner, at(9, 0), COMFORT)
    assert id(wild) in model.outliers
    assert model.samples == 8
    assert without is not None
    assert model.rate == pytest.approx(without, abs=1.0)
    assert preheat.attributes("living", at(9, 0))["warmups"][-1]["result"] == "outlier"


def test_p7_only_samples_on_the_room_s_basis_count() -> None:
    """Warm-ups on the thermostats' reading, recorded while the room sensor was stale, are kept
    and shown, but a room on its sensor learns nothing from them (P4, P7)."""
    home = Home(toys={"living": Toy(t0=18.8)})
    learner = home.preheat.rooms["living"]
    for index in range(8):
        warmup = made(at(-30 + index, 7), 20.0, basis=Basis.THERMOSTATS)
        learner.samples.append(warmup)
        learner.warmups.append(warmup)
    learner.revision += 1
    model = home.preheat.model(learner, at(0, 0), COMFORT)
    assert (model.samples, model.rate) == (0, None)
    home.run(at(0, 5), at(0, 7), at(0, 7))
    assert home.first("living", Reason.PREHEAT) is None
    assert home.plan().state is State.LEARNING


def test_p7_a_rate_out_of_p5_s_range_leaves_the_model_and_the_plan_never_fails() -> None:
    """Samples whose rate, judged again at the reach level now, lies below 1 minute per kelvin
    (here below zero: the room passed the threshold before dead_time) are no part of the model,
    as P5 would not have taken them; a model of them would give a lead below zero."""
    home = Home(config=PreheatConfig(margin=timedelta(0)), toys={"living": Toy(t0=14.0)})
    learner = home.preheat.rooms["living"]
    learner.samples = [made(at(-d - 1, 7), 1.0, dead=0.0) for d in range(8)]
    learner.revision += 1
    assert learner.samples[0].rate(20.8, 15.0) == pytest.approx(-3.5, abs=0.1)
    assert home.preheat.model(learner, at(0, 0), COMFORT).samples == 0
    home.run(at(0, 5), at(0, 7), at(0, 7))
    assert home.plan().state is State.LEARNING


def test_p7_the_floor_keeps_a_ninth_sample_that_differs_by_a_minute() -> None:
    preheat = bare()
    for day in range(8):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    ninth = quick(preheat, at(8, 7), minutes=rate_minutes(21.0))
    model = preheat.model(preheat.rooms["living"], at(9, 0), COMFORT)
    assert id(ninth) not in model.outliers
    assert model.samples == 9


def test_p7_sixty_samples_are_kept_none_older_than_a_year() -> None:
    preheat = bare()
    learner = preheat.rooms["living"]
    for day in range(70):
        quick(preheat, at(day - 400, 7), minutes=rate_minutes(20.0))
    assert len(learner.samples) == 60
    # Those older than a year leave the model.
    model = preheat.model(learner, at(0, 7), COMFORT)
    assert model.samples == len(
        [s for s in learner.samples if at(0, 7) - s.start <= timedelta(365)]
    )
    assert model.samples < 60
    quick(preheat, at(0, 7), minutes=rate_minutes(20.0))
    assert all(at(0, 12) - sample.start <= timedelta(days=365) for sample in learner.samples)


# --- P8: doubtful -------------------------------------------------------------------------------


def test_p8_scatter_is_judged_after_the_outliers() -> None:
    preheat = bare()
    for day, rate in enumerate([10.0, 30.0, 12.0, 28.0, 14.0, 26.0, 11.0, 29.0]):
        quick(preheat, at(day, 7), minutes=rate_minutes(rate))
    learner = preheat.rooms["living"]
    assert learner.doubt is Doubt.SCATTER
    even = bare()
    for day, rate in enumerate([20.0, 20.5, 19.5, 20.0, 21.0, 19.0, 20.0, 20.0, 70.0]):
        quick(even, at(day, 7), minutes=rate_minutes(rate))
    assert even.rooms["living"].doubt is None


def test_p8_not_reached_counts_over_the_last_12() -> None:
    preheat = bare()
    for day in range(8):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    learner = preheat.rooms["living"]
    for day in range(8, 12):
        quick(preheat, at(day, 7), minutes=None)
    # 4 of the last 12: a third, not more.
    assert learner.history[-12:].count(Result.NOT_REACHED) == 4
    assert learner.doubt is None
    quick(preheat, at(12, 7), minutes=None)
    assert learner.doubt is Doubt.NOT_REACHED
    # Discarded warm-ups do not count among the 12.
    for day in range(13, 20):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0), window=True)
    assert learner.doubt is Doubt.NOT_REACHED
    # Seven samples later 5 of the last 12 are still not reached; the eighth leaves 4.
    for day in range(20, 27):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    assert learner.doubt is Doubt.NOT_REACHED
    quick(preheat, at(27, 7), minutes=rate_minutes(20.0))
    assert learner.doubt is None


def late_morning(home: Home, day: int, **kw: Any) -> None:
    """A pre-heat started on time at 05:55, in a room slower than it learnt: warm at 07:40."""
    home.toys["living"].since = None
    home.morning(day, **kw)


def test_p8_late_is_set_by_three_late_pre_heats_and_cleared_by_three_new_samples() -> None:
    home = Home(toys={"living": Toy(t0=18.8, rate=45.0)})
    home.learnt()
    learner = home.preheat.rooms["living"]
    for day in range(2):
        late_morning(home, day)
        assert learner.doubt is None
    late_morning(home, 2)
    # Each of the last three started at 05:55 and reached 20.8 at 07:40.
    assert home.last().on_time
    assert learner.doubt is Doubt.LATE
    late_morning(home, 3)
    assert home.first("living", Reason.PREHEAT, at(3, 0)) is None  # the plain schedule
    assert home.plan().state is State.DOUBTFUL
    late_morning(home, 4)
    late_morning(home, 5)
    assert learner.doubt is None


def test_p8_a_late_pre_heat_with_a_window_or_held_back_by_presence_does_not_count() -> None:
    home = Home(toys={"living": Toy(t0=18.8, rate=45.0)})
    home.learnt()
    learner = home.preheat.rooms["living"]
    late_morning(home, 0)
    late_morning(home, 1, each=lambda now, _r: Minute(window=at(1, 6) <= now < at(1, 6, 5)))
    assert home.last().result == Result.WINDOW
    late_morning(home, 2, each=lambda now, _r: Minute(away=now < at(2, 6)))
    assert not home.last().on_time
    assert learner.doubt is None
    late_morning(home, 3)
    late_morning(home, 4)
    assert learner.doubt is Doubt.LATE


def test_p8_a_pre_heat_started_late_does_not_count_towards_late() -> None:
    """The switch turned on at 06:10, 15 minutes after the start P2 computed, three mornings in a
    row, in a room slower than it learnt: each comes late, none was started on time."""
    home = Home(toys={"living": Toy(t0=18.8, rate=45.0)}, switch=False)
    home.learnt()
    learner = home.preheat.rooms["living"]
    for day in range(3):
        home.toys["living"].since = None
        home.preheat.set_switch(False)
        home.preheat.day_check(at(day, 0))
        home.run(at(day, 3), at(day, 6, 10), at(day, 7))
        home.preheat.set_switch(True)
        home.run(at(day, 6, 10), at(day, 11), at(day, 7))
        assert hhmm(home.first("living", Reason.PREHEAT, at(day, 0))) == "06:10"
        assert home.last().result == Result.SAMPLE
        assert not home.last().on_time
    assert learner.doubt is None


def test_p8_low_level_is_told_once_with_the_shortfall_and_clears_at_one_kelvin() -> None:
    home = Home(toys={"living": Toy()})
    home.learnt()
    home.preheat.take_notifications()
    learner = home.preheat.rooms["living"]
    settle_days(home, 19.8, 3)
    assert learner.doubt is Doubt.LOW_LEVEL
    notes = home.preheat.take_notifications()
    assert len(notes) == 1
    assert "doubtful (low_level)" in notes[0].message
    assert "settles 1.2 K below" in notes[0].message
    settle_days(home, 19.8, 1)
    assert home.preheat.take_notifications() == []
    settle_days(home, 20.0, 4)  # the median of the last 7 days: 1.0 K
    assert home.preheat.shortfall(learner) == pytest.approx(1.0)
    assert learner.doubt is None
    notes = home.preheat.take_notifications()
    assert [note.message for note in notes] == [
        "living: pre-heat is ready again; its warm-ups predict it once more."
    ]


def test_p8_each_cause_is_checked_every_day() -> None:
    """Samples that age past a year leave the model with no warm-up in between."""
    preheat = bare()
    for day in range(8):
        quick(preheat, at(day - 360, 7), minutes=rate_minutes(20.0))
    learner = preheat.rooms["living"]
    preheat.day_check(at(0, 0))
    assert preheat.ready("living", at(0, 0))
    preheat.day_check(at(6, 0))
    assert preheat.model(learner, at(6, 0), COMFORT).rate is None
    # A third settled day 1.2 K short, completed at midnight: low_level with no warm-up.
    preheat = bare()
    for day in range(8):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    learner = preheat.rooms["living"]
    assert learner.doubt is None
    learner.shortfalls = [1.2, 1.2]
    learner.day = at(8, 0).date()
    learner.day_hist = {12: 7200.0}
    preheat.day_check(at(9, 0))
    assert learner.shortfalls == [1.2, 1.2, 1.2]
    assert learner.doubt is Doubt.LOW_LEVEL
    assert not preheat.ready("living", at(9, 0))


# --- P9: it says what it did ------------------------------------------------------------------


def test_p9_the_sensor_s_states() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.run(at(0, 6), at(0, 6, 1), at(0, 7))
    assert home.plan().state is State.LEARNING
    home.learnt()
    home.run(at(0, 6, 1), at(0, 6, 2), at(0, 7))
    assert home.plan().state is State.PREHEATING
    home.preheat.set_switch(False)
    home.run(at(0, 6, 2), at(0, 6, 3), at(0, 7))
    assert (home.plan().state, hhmm(home.plan().start)) == (State.OFF, "05:55")
    home.preheat.rooms["living"].late = True
    home.preheat.judge(at(0, 6, 3))
    home.run(at(0, 6, 3), at(0, 6, 4), at(0, 7))
    assert (home.plan().state, home.plan().because) == (State.DOUBTFUL, Doubt.LATE)
    # Switched off, also with no comfort start within max_lead: off, not waiting.
    home = Home(toys={"living": Toy(t0=18.8)}, switch=False)
    home.learnt()
    home.run(at(0, 4), at(0, 4, 1), at(0, 7))
    assert home.plan().state is State.OFF


def test_p9_the_sensor_s_attributes() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.preheat.rooms["living"].own = NoHeat(4 * 60, 5 * 60, DAY, DAY + timedelta(days=14))
    home.morning(0, each=lambda _n, _r: Minute(outdoor=-3.0))
    home.run(at(1, 5, 30), at(1, 5, 31), at(1, 7))
    shown = home.preheat.attributes("living", at(1, 5, 31))
    assert set(shown) == {
        "basis",
        "samples",
        "minutes_per_kelvin",
        "reach_level",
        "no_heat",
        "earliest_start",
        "next_comfort",
        "start",
        "lead",
        "because",
        "warmups",
    }
    assert shown["basis"] == "room_sensor"
    assert shown["samples"] == 9
    assert shown["minutes_per_kelvin"] == 20.0
    assert shown["reach_level"] == 21.0
    assert shown["no_heat"] == ["04:00-05:00"]
    assert datetime.fromisoformat(shown["earliest_start"]) == at(1, 5)
    assert datetime.fromisoformat(shown["next_comfort"]) == at(1, 7)
    assert datetime.fromisoformat(shown["start"]) == at(1, 5, 55)
    assert shown["lead"] == 65
    assert shown["because"] is None
    last = shown["warmups"][-1]
    assert last == {
        "start": at(0, 5, 55).astimezone(UTC).isoformat(),
        "comfort_start": at(0, 7).astimezone(UTC).isoformat(),
        "reached": at(0, 6, 50).astimezone(UTC).isoformat(),
        "minutes": 55,
        "late": -10,
        "outdoor": -3.0,
        "basis": "room_sensor",
        "result": "sample",
    }
    assert len(shown["warmups"]) == 9


def test_p9_the_start_is_shown_rounded_to_five_minutes() -> None:
    home = Home(toys={"living": Toy(t0=17.0)})
    home.learnt()
    home.run(at(0, 5), at(0, 5, 1), at(0, 7))
    assert hhmm(home.plan().start) == "05:19"
    shown = home.preheat.attributes("living", at(0, 5, 1))
    assert datetime.fromisoformat(shown["start"]) == at(0, 5, 20)


def test_p9_ready_doubtful_and_ready_again_are_told_once_each() -> None:
    preheat = bare()
    for day in range(7):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    assert preheat.take_notifications() == []
    quick(preheat, at(7, 7), minutes=rate_minutes(20.0))
    (ready,) = preheat.take_notifications()
    assert ready.key == "preheat"
    assert ready.message.startswith(
        "living: pre-heat has learnt the room from 8 warm-ups, about 20 minutes per kelvin. "
        "For its usual rise of 2.8 K it starts 81 minutes before the comfort period."
    )
    assert "switched off" in ready.message
    for day in range(8, 13):
        quick(preheat, at(day, 7), minutes=None)
    (doubtful,) = preheat.take_notifications()
    assert "doubtful (not_reached)" in doubtful.message
    quick(preheat, at(13, 7), minutes=None)
    assert preheat.take_notifications() == []
    for day in range(14, 26):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    notes = preheat.take_notifications()
    assert [note.message for note in notes] == [
        "living: pre-heat is ready again; its warm-ups predict it once more."
    ]
    preheat.day_check(at(27, 0))
    assert preheat.take_notifications() == []


def test_p9_a_doubt_that_holds_when_the_model_becomes_ready_is_told_once() -> None:
    """A FRITZ! thermostat with a room sensor and no offset: the room settles 1.4 K below comfort
    from the start, so it is ``low_level`` the moment it has learnt. That is told once, with the
    shortfall; once its offset is set, it is told that it has learnt, not that it is ready
    again."""
    preheat = bare()
    learner = preheat.rooms["living"]
    learner.shortfalls = [1.4] * 3
    for day in range(8):
        quick(preheat, at(day, 7), minutes=rate_minutes(20.0))
    assert learner.doubt is Doubt.LOW_LEVEL
    (doubtful,) = preheat.take_notifications()
    assert "doubtful (low_level)" in doubtful.message
    assert "settles 1.4 K below" in doubtful.message
    preheat.day_check(at(9, 0))
    assert preheat.take_notifications() == []
    learner.shortfalls = [0.3] * 3
    learner.revision += 1
    preheat.day_check(at(10, 0))
    (ready,) = preheat.take_notifications()
    assert ready.message.startswith("living: pre-heat has learnt the room from 8 warm-ups")
    preheat.day_check(at(11, 0))
    assert preheat.take_notifications() == []


def test_p9_neither_a_pre_heat_nor_a_probe_is_told() -> None:
    home = night_home()
    home.morning(0, SIX)  # finds the no-heat time: told
    home.preheat.take_notifications()
    learner = home.preheat.rooms["living"]
    assert learner.own is not None
    learner.own.probe_due = DAY + timedelta(days=2)
    for day in (1, 2, 3):
        home.morning(day, SIX)
    assert home.last().result == Result.SAMPLE
    assert any(warmup.probe for warmup in learner.warmups)
    assert home.preheat.take_notifications() == []


# --- P10: switching it off, rooms that take no part ------------------------------------------


def test_p10_a_room_without_a_room_sensor_learns_and_shows_but_is_not_pre_heated() -> None:
    home = Home(toys={"living": Toy(t0=18.0, basis=Basis.THERMOSTATS)}, acts=False)
    home.learnt()
    home.morning(0)
    assert home.first("living", Reason.PREHEAT) is None
    assert home.last().result == Result.SAMPLE
    home.run(at(1, 6), at(1, 6, 1), at(1, 7))
    plan = home.plan()
    assert (plan.state, plan.because) == (State.WAITING, Because.NO_ROOM_SENSOR)
    assert hhmm(plan.start) == "05:39"  # 15 + 20 x 2.8 + 10 minutes before 07:00, shown
    with_true = Home(toys={"living": Toy(t0=18.0, basis=Basis.THERMOSTATS)}, acts=True)
    with_true.learnt()
    with_true.morning(0)
    assert hhmm(with_true.first("living", Reason.PREHEAT)) == "05:39"


def test_p10_a_room_left_out_forgets_what_it_learnt() -> None:
    home = Home(toys={"living": Toy(), "office": Toy()})
    home.learnt("living")
    home.learnt("office")
    setups = home.setups()
    home.preheat.configure(home.config, {"office": setups["office"]})
    assert set(home.preheat.rooms) == {"office"}
    home.preheat.configure(home.config, setups)
    assert home.preheat.rooms["living"].samples == []
    assert len(home.preheat.rooms["office"].samples) == 8


# --- P11: across a restart and a reload --------------------------------------------------------


def restarted(home: Home, now: datetime, setups: dict[str, RoomSetup] | None = None) -> Preheat:
    """A new pre-heat from the state file the old one wrote."""
    stored = home.preheat.to_dict()
    preheat = Preheat(home.config, ZONE)
    preheat.configure(home.config, setups or home.setups())
    preheat.restore(stored, now)
    return preheat


def test_p11_a_restart_keeps_what_was_learnt() -> None:
    home = night_home("living", "office")
    home.morning(0, SIX)
    home.preheat.rooms["office"].late = True
    home.preheat.rooms["office"].since_late = 2
    home.preheat.judge(at(0, 12))
    before = home.preheat
    after = restarted(home, at(0, 12))
    for room in ("living", "office"):
        old, new = before.rooms[room], after.rooms[room]
        assert new.warmups == old.warmups
        assert [w.start for w in new.samples] == [w.start for w in old.samples]
        assert new.history == old.history
        assert new.shortfalls == old.shortfalls
        assert new.own == old.own
        assert (new.late, new.since_late, new.doubt) == (old.late, old.since_late, old.doubt)
        assert (new.ready_told, new.doubt_told, new.told_end) == (
            old.ready_told,
            old.doubt_told,
            old.told_end,
        )
        assert after.model(new, at(1, 0), COMFORT) == before.model(old, at(1, 0), COMFORT)
    assert after.proofs == before.proofs
    assert after.switch_on is True
    assert after.no_heat_shown("living", DAY) == ["04:00-05:00"]
    assert after.take_notifications() == []


def test_p11_a_pre_heat_that_ran_runs_on_and_its_warm_up_is_discarded() -> None:
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(at(0, 5), at(0, 6), at(0, 7))
    assert home.preheat.rooms["living"].running is not None
    home.preheat.stop(at(0, 6))
    assert home.last().result == Result.STOPPED
    home.preheat.rooms["living"].running = None
    after = restarted(home, at(0, 6, 5))
    run = after.rooms["living"].run
    assert run is not None
    assert run.comfort_start == at(0, 7)
    # Its comfort start has passed: none runs on.
    assert restarted(home, at(0, 7, 1)).rooms["living"].run is None


def test_p11_a_warm_up_that_ran_at_the_stop_is_discarded_at_the_start() -> None:
    home = Home(toys={"living": Toy(t0=18.0)})
    home.run(at(0, 6, 50), at(0, 7, 20), at(0, 7))  # Home Assistant stopped without a word
    after = restarted(home, at(0, 7, 30))
    assert after.rooms["living"].warmups[-1].result == Result.STOPPED
    assert after.rooms["living"].running is None


def test_p11_another_sensor_or_radiator_forgets_the_room_and_changed_values_keep_it() -> None:
    home = night_home("living", "office")
    home.morning(0, SIX)
    setups = home.setups()
    setups["living"] = RoomSetup("living", Basis.ROOM_SENSOR, True, ("sensor.new", "living"))
    after = restarted(home, at(0, 12), setups)
    assert after.rooms["living"].samples == []
    assert after.rooms["living"].own is None
    assert len(after.rooms["office"].samples) == 8  # its morning was no_heat
    # A reload with other values of the preheat block keeps it all.
    other = PreheatConfig(max_lead=timedelta(hours=3), min_rise=1.5)
    home.preheat.configure(other, home.setups())
    assert len(home.preheat.rooms["living"].samples) == 8
    assert home.preheat.rooms["living"].own is not None
    home.preheat.configure(other, setups)
    assert home.preheat.rooms["living"].samples == []


def test_p11_the_usual_first_rise_is_kept_when_no_sample_it_came_from_is() -> None:
    home = Home(toys={"living": Toy(t0=17.5, dead=50.0)})
    home.learnt(first_rise=60.0)
    learner = home.preheat.rooms["living"]
    assert home.preheat.usual_first_rise(learner) == pytest.approx(60.0)
    learner.samples = [
        made(at(-d - 1, 5, 30), 30.0, preheat=True, comfort_start=at(-d - 1, 7), first_rise=60.0)
        for d in range(8)
    ]
    after = restarted(home, at(0, 0))
    assert after.usual_first_rise(after.rooms["living"]) == pytest.approx(60.0)


def test_p11_a_restart_keeps_an_override_s_hold_and_a_window_just_closed() -> None:
    # Eco by hand at 05:30 for 10 minutes, within max_lead of 07:00: held until 07:00.
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.states["living"].set_override(
        at(0, 5, 30), timedelta(minutes=10), away=False, preset=Preset.ECO, schedule=False
    )
    home.run(at(0, 5, 20), at(0, 5, 45), at(0, 7))
    home.preheat = restarted(home, at(0, 5, 45))
    home.run(at(0, 5, 45), at(0, 7), at(0, 7))
    assert home.first("living", Reason.PREHEAT) is None
    assert (home.plan().state, home.plan().because) == (State.WAITING, Because.HAND)
    # A window open until 05:29: the warm-up begun at 05:55 is within its 30 minutes.
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    home.run(
        at(0, 5, 20), at(0, 5, 45), at(0, 7), each=lambda now, _r: Minute(window=now < at(0, 5, 30))
    )
    home.preheat = restarted(home, at(0, 5, 45))
    home.run(at(0, 5, 45), at(0, 9), at(0, 7))
    assert hhmm(home.first("living", Reason.PREHEAT)) == "05:55"
    assert home.last().result == Result.WINDOW


def test_p11_a_restart_keeps_when_the_comfort_period_began() -> None:
    """Restarted at 09:30 in a comfort period that began at 07:00 and lasts until 10:40: its
    settled time counts from 09:00 (P4), 100 minutes, not from 2 hours after the restart."""
    home = Home(toys={"living": Toy(t0=20.5, top=20.5)})
    home.preheat.day_check(at(0, 0))
    period = timedelta(hours=3, minutes=40)
    home.run(at(0, 6, 50), at(0, 9, 30), at(0, 7), period=period)
    home.preheat = restarted(home, at(0, 9, 30))
    home.run(at(0, 9, 30), at(0, 10, 50), at(0, 7), period=period)
    home.preheat.day_check(at(1, 0))
    assert home.preheat.rooms["living"].shortfalls == [0.5]


def test_p11_a_restart_keeps_the_room_s_other_no_heat_time() -> None:
    """The time a no_heat warm-up showed at another time of day than the room's is kept across a
    restart, so that the morning after it still takes the place of a time that applies to
    nothing (P6)."""
    home = night_home()
    pending_since_an_evening(home)
    home.morning(1, SIX)
    other = home.preheat.rooms["living"].other
    assert other is not None
    home.preheat = restarted(home, at(1, 12))
    assert home.preheat.rooms["living"].other == other
    home.morning(2, SIX)
    assert home.preheat.no_heat_shown("living", DAY) == ["04:00-05:00"]


# The pre-heat's part of a state file as work package 38 (#98) wrote it, before a room kept its
# other no-heat time: two rooms that found the boiler's night, 9 samples each, a pre-heat and its
# warm-up running at 05:10 on day 2.
WP38_STATE: Final = Path(__file__).with_name("fixtures") / "preheat" / "wp38_state.json"


def test_p11_a_state_file_written_before_the_other_time_was_kept_loads_whole() -> None:
    """What the rooms learnt before this change loads as it was: every warm-up and sample, the
    no-heat times and the home's, the usual first rise, what was told; the pre-heat that ran
    runs on. The room's other time is empty, and the next checkpoint writes it so."""
    stored = json.loads(WP38_STATE.read_text(encoding="utf-8"))
    home = night_home("living", "office")
    after = Preheat(home.config, ZONE)
    after.configure(home.config, home.setups())
    after.restore(stored, at(2, 5, 15))
    assert after.switch_on
    assert len(after.proofs) == len(stored["proofs"]) > 0
    for room_id, room in after.rooms.items():
        old = stored["rooms"][room_id]
        assert "other" not in old
        assert room.other is None
        assert [sample.start for sample in room.samples] == [
            datetime.fromisoformat(start) for start in old["sample_starts"]
        ]
        assert len(room.samples) == 9
        assert room.own is not None
        assert room.own.to_dict() == {**old["own"], "late_shown": None}
        assert room.own.shown_late() == date.fromisoformat(old["own"]["last_shown"])
        assert room.history == old["history"]
        assert room.shortfalls == old["shortfalls"]
        assert (room.usual, room.told_end, room.ready_told) == (25.0, 5 * 60, True)
        assert room.run is not None
        assert room.run.comfort_start == at(2, 6)
        assert room.warmups[-1].start == at(2, 5)
        assert room.warmups[-1].result == Result.STOPPED
        assert after.model(room, at(2, 5, 15), COMFORT).rate is not None  # ready
        assert room.doubt is None
    assert after.home_time() == (4 * 60, 5 * 60, DAY)
    written = after.to_dict()
    assert [room["other"] for room in written["rooms"].values()] == [None, None]
    again = Preheat(home.config, ZONE)
    again.configure(home.config, home.setups())
    again.restore(written, at(2, 5, 16))
    assert again.to_dict() == written


def test_p11_an_unreadable_state_file_is_left_alone() -> None:
    preheat = bare()
    for data in (
        None,
        [],
        {"rooms": []},
        {"rooms": {"living": []}},
        {"rooms": {"living": {"warmups": [{"start": 1}]}}},
    ):
        preheat.restore(data, at(0, 0))
    assert preheat.rooms["living"].warmups == []
    preheat.restore(
        {"switch": True, "rooms": {"living": {"identity": [], "warmups": [None, {"x": 1}]}}},
        at(0, 0),
    )
    assert preheat.switch_on
    assert preheat.rooms["living"].warmups == []


def test_p11_a_restore_keeps_the_newest_1000_heat_arrivals_and_60_samples() -> None:
    home = Home()
    rates = [20.0 + index / 100 for index in range(SAMPLES_KEPT + 10)]
    home.learnt(rates=rates)
    home.preheat.proofs = [
        Proof(DAY - timedelta(days=1), float(index % DAY_MINUTES), 300)
        for index in range(PROOFS_KEPT + 100)
    ]
    stored = home.preheat.to_dict()
    assert len(stored["proofs"]) == PROOFS_KEPT + 100
    assert len(stored["rooms"]["living"]["sample_starts"]) == SAMPLES_KEPT + 10
    after = restarted(home, at(SAMPLES_KEPT + 10, 0))
    assert [proof.begun for proof in after.proofs] == [
        float(index % DAY_MINUTES) for index in range(100, PROOFS_KEPT + 100)
    ]
    samples = after.rooms["living"].samples
    assert [sample.start for sample in samples] == [
        warmup.start for warmup in home.preheat.rooms["living"].samples[10:]
    ]


def test_p11_a_window_and_a_comfort_period_after_the_start_are_left_out() -> None:
    """A window closed and a comfort period begun after the restart, as a clock ahead could have
    written them: left out, so that no warm-up is spoilt by a window that never was. A warm-up
    begun after it is kept (the clock may be behind instead), unless its year cannot be real."""
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    stored = home.preheat.to_dict()
    living = stored["rooms"]["living"]
    future = at(400, 0).isoformat()
    living["window_at"] = future
    living["comfort_since"] = future
    living["warmups"].append(made(at(400, 5), 20.0).to_dict())
    living["warmups"].append(made(datetime(3000, 1, 1, 5, tzinfo=UTC), 20.0).to_dict())
    after = Preheat(home.config, ZONE)
    after.configure(home.config, home.setups())
    after.restore(stored, at(0, 0))
    room = after.rooms["living"]
    assert (room.window_at, room.comfort_since) == (None, None)
    assert [warmup.start for warmup in room.warmups][-2:] == [at(-23, 7), at(400, 5)]
    home.preheat = after
    home.run(at(0, 5, 30), at(0, 7, 30), at(0, 7))
    assert home.last().result == Result.SAMPLE


# An observation of the living room in its comfort period, around its temperature.
COMFORT_AT: Final = ("comfort",)
ROOM_AND_COMFORT: Final = (Basis.ROOM_SENSOR, COMFORT, False, True, True, "auto", None, True)


def clock_behind(home: Home, now: datetime) -> Preheat:
    """The pre-heat started at ``now``, from what it stored, as after a boot with the clock
    behind."""
    after = Preheat(home.config, ZONE)
    after.configure(home.config, home.setups())
    after.restore(home.preheat.to_dict(), now)
    return after


@pytest.mark.parametrize(
    "now",
    [at(1, 12), datetime(2015, 1, 1, tzinfo=UTC)],
    ids=["three days behind", "a clock reset to 2015"],
)
def test_p11_a_start_with_the_clock_behind_forgets_no_warm_up(now: datetime) -> None:
    """Issue #108. A server without a clock battery can start Home Assistant before its time is
    synced. Warm-ups that began after that moment were once left out as not real, and the next
    checkpoint stored the room without them: three days behind cost three of its samples, 2015
    all. Now they are kept, the checkpoint writes them back, and once the clock is right the
    room is as ready as before."""
    home = Home()
    home.learnt()
    for day in (2, 3, 4):
        home.morning(day)
        assert home.last().result == Result.SAMPLE
    before = home.preheat.rooms["living"]
    after = clock_behind(home, now)
    room = after.rooms["living"]
    assert [w.start for w in room.warmups] == [w.start for w in before.warmups]
    assert [w.start for w in room.samples] == [w.start for w in before.samples]
    assert len(room.samples) == 11
    # The next checkpoint stores what a start with the clock right stores.
    right = restarted(home, at(5, 0)).to_dict()["rooms"]["living"]
    stored = after.to_dict()["rooms"]["living"]
    assert stored["warmups"] == right["warmups"]
    assert stored["sample_starts"] == right["sample_starts"]
    assert after.model(room, at(5, 0), COMFORT) == home.preheat.model(before, at(5, 0), COMFORT)
    home.preheat = after
    home.morning(5)
    assert home.first("living", Reason.PREHEAT, at(5, 0)) is not None
    assert home.last().result == Result.SAMPLE


def test_p11_a_reading_before_a_warm_up_s_start_records_nothing() -> None:
    """A clock behind, or stepped back while a warm-up runs, gives a reading from before the
    warm-up's start: it records no step, which would be a negative time and a wrong rate. A
    stored warm-up still recording its steps (P4) stops."""
    home = Home(toys={"living": Toy(t0=17.5)})
    home.learnt()
    home.morning(0)
    learner = home.preheat.rooms["living"]
    last = learner.warmups[-1]
    last.tracking = True
    last.steps = {step: seconds for step, seconds in last.steps.items() if step <= 25}
    steps = dict(last.steps)
    after = clock_behind(home, at(-1, 12))
    stored = after.rooms["living"].warmups[-1]
    assert stored.tracking
    after.observe("living", at(-1, 12), Observation(*COMFORT_AT, 20.5, *ROOM_AND_COMFORT))
    assert stored.steps == steps
    assert not stored.tracking
    # A clock stepped back by an hour while a warm-up runs.
    home = Home(toys={"living": Toy(t0=17.5)})
    home.run(at(0, 6, 50), at(0, 7, 30), at(0, 7))
    running = home.preheat.rooms["living"].running
    assert running is not None
    recorded = dict(running.steps)
    assert len(recorded) == 7  # 0.7 K since 07:15
    home.preheat.observe("living", at(0, 6, 30), Observation(*COMFORT_AT, 19.5, *ROOM_AND_COMFORT))
    assert running.steps == recorded


# A reading of the living room in its comfort period, 1.5 K below its comfort temperature.
COLD: Final = Observation(*COMFORT_AT, 19.5, *ROOM_AND_COMFORT)


def jump_after_a_start_behind(behind: datetime) -> Preheat:
    """Issue #115: the room settled at its comfort temperature from 09:00 to 12:00, Home
    Assistant starts with the clock at ``behind`` and reads the room 1.5 K low, and the clock
    is synced to 12:10, the true time; ten readings each side."""
    home = Home(toys={"living": Toy(t0=COMFORT, top=COMFORT)})
    home.learnt()
    home.preheat.day_check(at(0, 0))
    home.run(at(0, 6, 50), at(0, 12), at(0, 7), period=timedelta(hours=16))
    after = clock_behind(home, behind)
    for moment in (behind, at(0, 12, 10)):
        for minute in range(10):
            after.observe("living", moment + minute * MIN, COLD)
    after.day_check(at(0, 12, 20))
    return after


BEHIND: Final = (at(-3, 12), datetime(2015, 1, 1, tzinfo=UTC))
BEHIND_IDS: Final = ("three days behind", "a clock reset to 2015")


@pytest.mark.parametrize("behind", BEHIND, ids=BEHIND_IDS)
def test_p11_a_clock_that_jumps_forward_after_a_start_behind_counts_no_gap(
    behind: datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #115, 1. Counted, the gap from the clock behind to the synced time was settled
    comfort at the last reading: from midnight to 12:10 of the day of the stop, 1.5 K low, the
    day's median. A gap longer than ``GAP_MAX`` counts nothing: the day of the stop completes
    with its own 3 hours at the comfort temperature."""
    monkeypatch.setattr(preheat_module, "GAP_MAX", timedelta.max)
    counting = jump_after_a_start_behind(behind)
    counting.day_check(at(1, 0))
    assert counting.rooms["living"].shortfalls == [1.5]
    monkeypatch.undo()
    after = jump_after_a_start_behind(behind)
    living = after.rooms["living"]
    # Nothing tells how long the comfort period has run: it counts from the reading after the gap.
    assert living.comfort_since == at(0, 12, 10)
    after.day_check(at(1, 0))
    assert living.shortfalls == [0.0]
    assert living.doubt is None
    assert after.take_notifications() == []


@pytest.mark.parametrize("behind", BEHIND, ids=BEHIND_IDS)
def test_p11_a_start_with_the_clock_behind_completes_the_day_of_the_stop_once(
    behind: datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #122, 1. The reading with the clock behind once completed the day of the stop at
    once, with its 3 hours at the comfort temperature (0.0), and the rest of that day, settled
    1.5 K low from 14:10 to 18:10, completed it a second time (1.5): one day, two of the last 7.
    Now a reading on a day before the one being counted completes nothing, and the day
    completes once, at midnight, with all its settled time: 4 hours 1.5 K low, 3 at comfort."""
    monkeypatch.setattr(preheat_module, "BEHIND_MAX", timedelta(0))
    twice = jump_after_a_start_behind(behind)
    for minute in range(0, 6 * 60, 10):
        twice.observe("living", at(0, 12, 20) + minute * MIN, COLD)
    twice.day_check(at(1, 0))
    assert twice.rooms["living"].shortfalls == [0.0, 1.5]
    monkeypatch.undo()
    after = jump_after_a_start_behind(behind)
    living = after.rooms["living"]
    assert living.shortfalls == []
    assert living.day == at(0, 0).date()
    for minute in range(0, 6 * 60, 10):
        after.observe("living", at(0, 12, 20) + minute * MIN, COLD)
    after.day_check(at(1, 0))
    assert living.shortfalls == [1.5]


def test_p11_a_clock_behind_for_a_day_is_taken_as_right() -> None:
    """A clock that was ahead (here by five days) and is then set right stays behind the day
    being counted until the true day comes: the rule above would count nothing for five days.
    After ``BEHIND_MAX`` (a day) behind it, the day being counted completes, and the clock's
    day counts from then on."""
    assert timedelta(days=1) == BEHIND_MAX
    preheat = Home().preheat
    preheat.day_check(at(5, 0))
    for minute in range(7 * 60, 12 * 60 + 10, 10):
        preheat.observe(
            "living", at(5, 0) + minute * MIN, Observation(*COMFORT_AT, 20.5, *ROOM_AND_COMFORT)
        )
    living = preheat.rooms["living"]
    assert living.day == at(5, 0).date()
    for hour in range(7, 24):
        preheat.observe("living", at(0, hour), COLD)
    preheat.day_check(at(1, 0))
    assert (living.shortfalls, living.day, living.day_hist) == (
        [],
        at(5, 0).date(),
        {5: 3 * 3600.0},
    )
    for hour in range(0, 24):
        preheat.observe("living", at(1, hour), COLD)
    assert living.shortfalls == [0.5]
    assert living.day == at(1, 0).date()
    preheat.day_check(at(2, 0))
    # Day 1 from 07:00, the first reading a day after the first one behind: 16 hours 1.5 K low.
    assert living.shortfalls == [0.5, 1.5]
    assert living.behind_since is None
    # Stepped back further while behind: the day behind counts from the step.
    preheat = Home().preheat
    preheat.day_check(at(5, 0))
    for moment in (at(0, 7), at(-1, 7), at(0, 6, 59)):
        preheat.observe("living", moment, COLD)
    assert preheat.rooms["living"].day == at(5, 0).date()
    preheat.observe("living", at(0, 7), COLD)
    assert preheat.rooms["living"].day == at(0, 0).date()


def test_p4_an_hour_between_two_readings_counts() -> None:
    """A quiet comfort period brings a reading only at the controller's hourly checkpoint: that
    time counts in full, so the bound on a gap must lie above an hour."""
    assert PREHEAT_CHECKPOINT < GAP_MAX
    preheat = Home().preheat
    preheat.day_check(at(0, 0))
    for hour in range(7, 23):
        preheat.observe("living", at(0, hour), Observation(*COMFORT_AT, 20.5, *ROOM_AND_COMFORT))
    preheat.day_check(at(1, 0))
    assert preheat.rooms["living"].shortfalls == [0.5]


def test_p5_a_gap_while_a_warm_up_runs_discards_it() -> None:
    """A clock that jumps forward by three hours, or a host that sleeps as long, while a
    warm-up runs: counted, it would end not reached at 4 hours and count against the room
    (P8). It is discarded as ``stopped``, and no warm-up begins at the reading after the gap."""
    home = Home()
    home.run(at(0, 6, 50), at(0, 7, 30), at(0, 7))
    assert home.preheat.rooms["living"].running is not None
    home.run(at(0, 10, 30), at(0, 11), at(0, 7), period=timedelta(hours=8))
    living = home.preheat.rooms["living"]
    assert living.running is None
    assert [warmup.result for warmup in living.warmups] == [Result.STOPPED]
    assert living.warmups[0].ended == at(0, 7, 29)
    assert living.history == []
    # Read last at eco before 07:00 and next in comfort at 09:30: the comfort period began in the
    # gap, and the room warmed meanwhile as far as anyone knows, so no warm-up begins.
    home = Home()
    home.run(at(0, 6, 30), at(0, 6, 40), at(0, 7))
    home.run(at(0, 9, 30), at(0, 9, 40), at(0, 7))
    living = home.preheat.rooms["living"]
    assert (living.running, living.warmups) == (None, [])


def stepped_back(home: Home) -> Warmup:
    """The living room warms up from 07:00, 20 minutes per kelvin after 15 minutes; at 07:30
    the clock steps back by 20 minutes and runs on from there until 09:00, true time."""
    home.run(at(0, 6, 50), at(0, 7, 30), at(0, 7))
    toy = home.toys["living"]
    true = at(0, 7, 30)
    while true < at(0, 9):
        home.minute(
            "living",
            true - 20 * MIN,
            at(0, 7),
            timedelta(hours=3),
            Minute(temperature=toy.temperature(true)),
        )
        true += MIN
    return home.last()


def test_p5_a_clock_stepped_back_while_a_warm_up_runs_discards_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Issue #115, 2. Timed against a clock stepped back, the warm-up reached its threshold 20
    minutes sooner than it did: 13.9 minutes per kelvin for the room's true 20, the reviewer's
    number. A reading before the room's last one discards the warm-up as ``stopped``."""
    monkeypatch.setattr(Preheat, "_jumped", lambda _self, _room, _last_at: None)
    home = Home()
    timed = stepped_back(home)
    assert timed.result == Result.SAMPLE
    assert timed.rate(20.8, 15.0) == pytest.approx(13.9, abs=0.05)
    monkeypatch.undo()
    home = Home()
    discarded = stepped_back(home)
    living = home.preheat.rooms["living"]
    assert (discarded.result, discarded.ended) == (Result.STOPPED, at(0, 7, 29))
    assert living.running is None
    assert living.samples == []
    assert living.history == []
    # A warm-up that ended and still records its steps (P4) records none after a step back.
    home = Home()
    home.morning(0)
    last = home.last()
    last.tracking = True
    last.steps = {step: seconds for step, seconds in last.steps.items() if step <= 25}
    steps = dict(last.steps)
    home.preheat.observe("living", at(0, 10), Observation(*COMFORT_AT, 20.9, *ROOM_AND_COMFORT))
    assert last.steps == steps
    assert not last.tracking


def test_p11_a_restart_after_days_down_counts_nothing_of_them() -> None:
    """Home Assistant down for three days: nothing of that time counts. The day of the stop
    completes with what it counted, the days between have no settled comfort, and the
    comfort period that ran at the stop runs on, because its thermostats kept its target."""
    home = Home(toys={"living": Toy(t0=COMFORT, top=COMFORT)})
    home.preheat.day_check(at(0, 0))
    home.run(at(0, 6, 50), at(0, 12), at(0, 7), period=timedelta(hours=16))
    after = restarted(home, at(3, 12))
    for minute in range(90):
        after.observe("living", at(3, 12) + minute * MIN, COLD)
    after.day_check(at(4, 0))
    assert after.rooms["living"].shortfalls == [0.0, 1.5]


def test_p11_a_warm_up_at_the_stop_that_cannot_be_judged_lets_its_room_learn_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = night_home("living", "office")
    home.morning(0, SIX)
    home.toys["living"].since = None
    home.run(at(1, 4), at(1, 5, 30), at(1, 6), rooms=("living",))
    assert home.preheat.rooms["living"].running is not None
    stored = home.preheat.to_dict()
    office = len(home.preheat.rooms["office"].samples)

    def failing(*_args: Any, **_kwargs: Any) -> None:
        raise ValueError("unforeseen")

    monkeypatch.setattr(Preheat, "_end", failing)
    after = Preheat(home.config, ZONE)
    after.configure(home.config, home.setups())
    after.restore(stored, at(1, 5, 35))
    assert after.rooms["living"].samples == []
    assert len(after.rooms["office"].samples) == office > 0


def test_p11_a_room_whose_state_cannot_be_read_at_all_learns_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reading the living room's state fails in a way nothing foresaw: it learns again, the
    office keeps its own, and the restore raises nothing."""
    home = night_home("living", "office")
    home.morning(0, SIX)
    stored = home.preheat.to_dict()
    read = Preheat._restore_room

    def failing(self: Preheat, room: Any, item: Any, now: datetime) -> Any:
        if room.setup.name == "living":
            raise ValueError("unforeseen")
        return read(self, room, item, now)

    monkeypatch.setattr(Preheat, "_restore_room", failing)
    after = Preheat(home.config, ZONE)
    after.configure(home.config, home.setups())
    after.restore(stored, at(0, 12))
    assert after.rooms["living"].samples == []
    assert after.rooms["living"].own is None
    assert len(after.rooms["office"].samples) == len(home.preheat.rooms["office"].samples) > 0


# Values a state file may hold where it should not: of every kind.
WRONG: Final[tuple[object, ...]] = (
    None,
    "x",
    -1,
    10**12,
    2.5,
    math.nan,
    True,
    [],
    [None, "x", 3],
    {"x": 1},
    10**400,
    -1e308,
    "9999-12-31",
    "9999-12-31T23:59:59+00:00",
    "0001-01-01T00:00:00+14:00",
)


def spoilt(
    data: object, where: tuple[object, ...] = ()
) -> Iterator[tuple[tuple[object, ...], object]]:
    """``data`` with one value in it, anywhere, replaced by each wrong value in turn; of a list
    only its first two items."""
    for wrong in WRONG:
        yield where, wrong
    if isinstance(data, dict):
        for key, value in data.items():
            for inner, changed in spoilt(value, (*where, key)):
                yield inner, {**data, key: changed}
    elif isinstance(data, list):
        for index, value in enumerate(data[:2]):
            for inner, changed in spoilt(value, (*where, index)):
                yield inner, [*data[:index], changed, *data[index + 1 :]]


def test_p11_a_state_file_wrong_anywhere_never_stops_it_and_keeps_what_it_can_read() -> None:
    """Every value of a state file, in turn, replaced by a wrong one: the restore raises
    nothing, the pre-heat then plans, records, shows and stores, and a room keeps its samples
    unless the wrong value was one of them or the room's identity."""
    home = night_home("living", "office")
    home.morning(0, SIX)
    home.run(at(1, 4), at(1, 5, 30), at(1, 6))
    assert home.preheat.rooms["living"].run is not None
    assert home.preheat.rooms["living"].own is not None
    stored = home.preheat.to_dict()
    kept = {room_id: len(room.samples) for room_id, room in home.preheat.rooms.items()}
    learnt = {"identity", "warmups", "samples", "sample_starts"}
    tried = 0
    for where, data in spoilt(stored):
        tried += 1
        preheat = Preheat(home.config, ZONE)
        preheat.configure(home.config, home.setups())
        preheat.restore(data, at(1, 5, 30))
        for room_id, room in preheat.rooms.items():
            touched = where in ((), ("rooms",), ("rooms", room_id)) or (
                where[:2] == ("rooms", room_id) and where[2] in learnt
            )
            if not touched:
                assert len(room.samples) == kept[room_id], where
        restarted = Home(toys=copy.deepcopy(home.toys), config=home.config)
        restarted.preheat = preheat
        restarted.run(at(1, 5, 30), at(1, 5, 33), at(1, 6))
        for room_id in preheat.rooms:
            preheat.attributes(room_id, at(1, 5, 33))
        preheat.next_deadline(at(1, 5, 33))
        preheat.day_check(at(2, 0))
        preheat.take_notifications()
        again = Preheat(home.config, ZONE)
        again.configure(home.config, home.setups())
        again.restore(preheat.to_dict(), at(1, 5, 33))
    assert tried > 1000


# --- P12: nothing new leaves the home ----------------------------------------------------------


def test_p12_the_pure_module_reads_and_sends_nothing() -> None:
    """It imports nothing that could reach a network or Home Assistant."""
    import ast
    from pathlib import Path

    import custom_components.cave_heating.preheat as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {
        "__future__",
        "collections",
        "dataclasses",
        "datetime",
        "enum",
        "math",
        "statistics",
        "typing",
    }


# --- The two clock changes ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("base", "comfort", "start", "hours"),
    [
        # The 23-hour day: 02:00 becomes 03:00. 03:30 less 65 minutes is 01:25.
        (date(2027, 3, 28), (3, 30), "01:25", 23),
        # The 25-hour day: 03:00 becomes 02:00. 03:00 less 65 minutes is the first 02:55.
        (date(2027, 10, 31), (3, 0), "02:55", 25),
    ],
)
def test_clock_changes_a_comfort_start_in_the_23_and_the_25_hour_day(
    base: date, comfort: tuple[int, int], start: str, hours: int
) -> None:
    day = datetime.combine(base, time(0), tzinfo=ZONE)
    assert (
        datetime.combine(base + timedelta(days=1), time(0), tzinfo=ZONE).astimezone(UTC)
        - day.astimezone(UTC)
    ) == timedelta(hours=hours)
    home = Home(toys={"living": Toy(t0=18.8)})
    home.learnt()
    comfort_start = at(0, *comfort, base=base)
    begin = (comfort_start.astimezone(UTC) - timedelta(hours=2, minutes=30)).astimezone(ZONE)
    now = begin
    while now < comfort_start.astimezone(UTC) + timedelta(hours=2):
        home.minute("living", now.astimezone(ZONE), comfort_start, timedelta(hours=3), Minute())
        now = (now.astimezone(UTC) + MIN).astimezone(ZONE)
    started = home.first("living", Reason.PREHEAT)
    assert started is not None
    assert hhmm(started) == start
    # 65 minutes of real time before the comfort start, whatever the clock shows.
    assert comfort_start.astimezone(UTC) - started.astimezone(UTC) == timedelta(minutes=65)
    warmup = home.last()
    # Compared in UTC: a local time in the repeated hour is never equal across zones (PEP 495).
    assert warmup.start == started.astimezone(UTC)
    assert warmup.minutes_to(20.8) == 55
    assert warmup.result == Result.SAMPLE


# --- What the cooling reads of it ---------------------------------------------------------------


def test_the_coolings_c1_counts_a_room_in_pre_heat_as_heating() -> None:
    """Concept section 14.4, C1, unchanged: a heating room whose reason is ``preheat`` has its
    radiators wanted on, so the room it warms does not cool, however its thermostats stand."""
    off = CoolingThermostat("climate.wohnzimmer", "ok", "off", None, 8.0, ("heat", "off"))
    check = radiators_off(Heating(True, "auto", Reason.PREHEAT.value, (off,)))
    assert not check.holds
    assert check.why == "the heating is not switched off"


def test_what_the_pre_heat_tells_can_wait_for_the_daily_summary() -> None:
    """Work package 100: the rooms follow their schedules meanwhile."""
    host, preheat = MagicMock(), MagicMock()
    host.started = True
    preheat.zone = UTC
    preheat.take_notifications.return_value = ["ready", "no heat"]
    feature = PreheatFeature.__new__(PreheatFeature)
    feature.host, feature.instance, feature.day = host, preheat, None
    feature.checkpoint, feature.mark = datetime(2030, 1, 7, tzinfo=UTC), preheat.mark()

    feature.after_rooms(datetime(2030, 1, 7, tzinfo=UTC), away=False)

    assert host.notify.call_args_list == [
        call("ready", later=True),
        call("no heat", later=True),
    ]
