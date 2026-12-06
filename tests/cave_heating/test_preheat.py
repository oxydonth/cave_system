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
        start = self.since
        local = now.astimezone(ZONE).date()
        for limit in (self.boiler, self.stuck_until):
            if limit is not None:
                start = max(start, datetime.combine(local, limit, tzinfo=ZONE))
        minutes = (now - start).total_seconds() / 60 - self.dead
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
    comfort_start = home.morning(0, period=timedelta(hours=4))
    warmup = home.last()
    # It went on recording after its end, up to the comfort temperature less 0.2 K.
    assert warmup.minutes_to(20.8) == 71
    assert warmup.minutes_to(20.5) == 65
    learner = home.preheat.rooms["living"]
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
    home.morning(0, each=lambda now, _r: Minute(outdoor=-4.0 if now < at(0, 7, 30) else None))
    assert home.last().outdoor() is None  # 30 of 71 minutes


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
