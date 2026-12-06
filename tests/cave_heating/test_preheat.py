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

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_cooling.logic import Heating, radiators_off
from custom_components.cave_cooling.logic import Thermostat as CoolingThermostat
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
    Basis,
    Because,
    Doubt,
    NoHeat,
    Observation,
    Preheat,
    PreheatConfig,
    Result,
    RoomSetup,
    Situation,
    State,
    Warmup,
    parse_heat_hours,
)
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
                switch_on=self.preheat.switch_on,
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
    ``settled`` from 2 hours after its start."""
    toy = home.toys["living"]
    for day in range(days):
        home.states["living"].comfort = comfort
        toy.t0, toy.top, toy.since = settled, settled, None
        home.preheat.day_check(at(day, 0))
        home.run(at(day, 6, 50), at(day, 23, 10), at(day, 7), period=timedelta(hours=16))
    home.preheat.day_check(at(days, 0))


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
    assert "preheat" in check.why
