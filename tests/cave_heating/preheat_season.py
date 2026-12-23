"""The learning pre-heat against the simulator's room model (concept section 5.9, work package 38).

The rooms of one home run side by side through synthetic January days in steps of one minute
(``cave_sim.season.MinuteHome``), each driven as the controller drives a room: the real
``preheat.py`` is asked before each decision whether pre-heat runs (P2, P3), the real decision table
of ``logic.py`` decides (P1), and the room's reason, temperature and window are fed back after it
(P4, P5). The simulator knows the truth, so each morning says when the room really reached its
reach threshold, how that compares with the plain schedule, and with comfort forced at the earliest
start allowed (which says whether the room's true warm-up fits within ``max_lead`` and the
boiler's day at all).

A home is run in one of three ways: with pre-heat (``switch.cave_preheat`` on), with the plain
schedule (the switch off: the rooms learn and show and nothing starts early), and with comfort
forced from the earliest start allowed, the later of 05:00 and the comfort start less
``max_lead``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Final, Literal

from cave_sim.room import RoomParameters
from cave_sim.season import MinuteHome, MinuteRoom, MinuteSpec, Weather
from custom_components.cave_heating.logic import HomeMode, Reason, RoomState, decide
from custom_components.cave_heating.preheat import (
    Basis,
    Observation,
    Preheat,
    PreheatConfig,
    RoomSetup,
    Situation,
)
from custom_components.cave_heating.radiator_check import Reading
from custom_components.cave_heating.summer import Notification

COMFORT: Final = 21.0
ECO: Final = 17.5
OFF_TARGET: Final = 5.0  # what a thermostat that is wanted off regulates to
COMFORT_END: Final = time(23, 0)
BOILER_DAY: Final = (time(5, 0), time(23, 0))
FIRST: Final = date(2027, 1, 1)
JANUARY: Final = Weather(means={1: 0.9}, anomalies={(2027, 1): -1.0}, day_sigma=5.0)
SEEDS: Final = (3, 7, 11)


def january(seed: int, days: int = 31) -> Weather:
    """The acceptance's synthetic January; over 75 days the same mean in February and March."""
    months = {1: 0.9, 2: 0.9, 3: 0.9}
    anomalies = {(2027, month): -1.0 for month in months}
    if days <= 31:
        return replace(JANUARY, seed=seed)
    return Weather(means=months, anomalies=anomalies, day_sigma=5.0, seed=seed)


@dataclass(frozen=True)
class TestRoom:
    """A room of the home: its thermostat in the simulator, and how the heating sees it."""

    room: MinuteRoom
    basis: Basis
    acts: bool = True  # with a room sensor, or ``preheat: true``
    windows: frozenset[int] = frozenset()  # days (from 0) with a window open before comfort

    @property
    def id(self) -> str:
        return self.room.room_id


FED: Final = TestRoom(MinuteRoom("fed", regulates_on="air"), Basis.ROOM_SENSOR)
FRITZ_SENSOR: Final = TestRoom(MinuteRoom("fritz_sensor"), Basis.ROOM_SENSOR)
FRITZ_ALONE: Final = TestRoom(MinuteRoom("fritz_alone"), Basis.THERMOSTATS)
HOME_ROOMS: Final = (FED, FRITZ_SENSOR, FRITZ_ALONE)
# Days (from 0) of the acceptance's windows, and of the fourth room's stuck radiator.
WINDOW_DAYS: Final = frozenset({12, 17, 22})
STUCK_DAYS: Final = (20, 21)
STUCK_UNTIL: Final = time(6, 40)


def faulty(healthy: bool = False) -> TestRoom:
    """A fourth room like the FRITZ! room with a room sensor, whose radiator gives no heat until
    06:40 on two mornings in a row (a stuck valve pin), or the same room healthy."""
    stuck = {} if healthy else {FIRST + timedelta(days=day): STUCK_UNTIL for day in STUCK_DAYS}
    return TestRoom(MinuteRoom("faulty", no_heat_until=stuck), Basis.ROOM_SENSOR)


type Mode = Literal["preheat", "plain", "forced"]


@dataclass(frozen=True)
class Scenario:
    """One home through ``days`` days."""

    rooms: tuple[TestRoom, ...]
    comfort_start: time
    seed: int
    days: int = 31
    heat_hours: tuple[int, int] | None = None  # the ``preheat:`` block's, minutes after midnight
    mode: Mode = "preheat"
    max_lead: timedelta = timedelta(hours=2)
    outdoor: bool = True  # whether the heating sees an outdoor temperature
    parameters: RoomParameters | None = None  # how the rooms heat and lose heat
    boiler_day: tuple[time, time] | None = BOILER_DAY  # ``None``: heat around the clock
    night_share: float = 1.0  # the share of the heat before 06:00
    moved: tuple[int, time] | None = None  # from this day on, the schedule's comfort start

    def comfort_on(self, day: int) -> time:
        """When the schedule's comfort period begins on ``day`` (from 0)."""
        if self.moved is not None and day >= self.moved[0]:
            return self.moved[1]
        return self.comfort_start


@dataclass
class Morning:
    """What happened in one room on one day (from 0)."""

    day: int
    ready: bool  # the model was ready and not doubtful as the day began
    doubt: str | None
    threshold: float
    start: datetime | None = None  # when a pre-heat started
    probe: bool = False
    reached: datetime | None = None  # when the shown temperature reached the threshold
    late: float | None = None  # minutes after the comfort start; negative when early
    result: str | None = None  # what the morning's warm-up became
    no_heat: tuple[str, ...] = ()  # the no-heat times that applied as the day began
    heats_from: int | None = None
    own: tuple[int, int] | None = None  # the room's own no-heat time as it applied
    scatter: float | None = None
    rate: float | None = None


@dataclass
class Outcome:
    """Every room's mornings, the pre-heat at the end, and what it told."""

    scenario: Scenario
    mornings: dict[str, list[Morning]]
    preheat: Preheat
    notes: list[tuple[int, Notification]] = field(default_factory=list)
    home_times: list[tuple[int, tuple[int, int] | None]] = field(default_factory=list)


def _comfort_at(home: MinuteHome, day: date, at: time) -> datetime:
    return home.local(datetime.combine(day, at, tzinfo=home.spec.tz)).astimezone(home.now.tzinfo)


type Watch = Callable[[datetime, Preheat, Mapping[str, Reading]], None]


def run(scenario: Scenario, watch: Watch | None = None) -> Outcome:
    """Run the scenario minute by minute; see the module's documentation. ``watch`` is called
    once a minute with what the radiator check reads (work package 88)."""
    spec = MinuteSpec(
        rooms=tuple(room.room for room in scenario.rooms),
        start=FIRST,
        days=scenario.days,
        weather=january(scenario.seed, scenario.days),
        heat_hours=scenario.boiler_day,
        night_share=scenario.night_share,
    )
    if scenario.parameters is not None:
        spec = replace(spec, parameters=scenario.parameters)
    home = MinuteHome(spec)
    zone = spec.tz
    config = PreheatConfig(max_lead=scenario.max_lead, heat_hours=scenario.heat_hours)
    preheat = Preheat(config, zone)
    preheat.configure(
        config,
        {room.id: RoomSetup(room.id, room.basis, room.acts, (room.id,)) for room in scenario.rooms},
    )
    preheat.set_switch(scenario.mode == "preheat")
    states = {room.id: RoomState(comfort=COMFORT, eco=ECO) for room in scenario.rooms}
    mornings: dict[str, list[Morning]] = {room.id: [] for room in scenario.rooms}
    outcome = Outcome(scenario, mornings, preheat)
    windows: dict[str, tuple[datetime, datetime] | None] = {}
    today: dict[str, Morning] = {}
    forced_from = max(
        (datetime.combine(FIRST, scenario.comfort_start) - scenario.max_lead).time(),
        BOILER_DAY[0],
    )
    last_day: date | None = None
    lead = scenario.max_lead
    while home.now < home.end:
        local = home.local()
        day = local.date()
        index = (day - FIRST).days
        comfort_start = _comfort_at(home, day, scenario.comfort_on(index))
        if day != last_day:
            last_day = day
            preheat.day_check(home.now)
            if index >= 0:
                home_time = preheat.home_time()
                outcome.home_times.append((index, home_time[:2] if home_time else None))
            for room in scenario.rooms:
                learner = preheat.rooms[room.id]
                model = preheat.model(learner, home.now, COMFORT)
                morning = Morning(
                    index,
                    model.rate is not None and learner.doubt is None,
                    learner.doubt.value if learner.doubt else None,
                    preheat.threshold(learner, COMFORT),
                    no_heat=tuple(preheat.no_heat_shown(room.id, day)),
                    heats_from=preheat.heats_from(learner, day),
                    own=preheat.own_time(learner),
                    scatter=model.scatter if model.rate is not None else None,
                    rate=model.rate,
                )
                today[room.id] = morning
                if index >= 0:
                    mornings[room.id].append(morning)
                windows[room.id] = (
                    (comfort_start - timedelta(minutes=30), comfort_start - timedelta(minutes=15))
                    if index in room.windows
                    else None
                )
        minute = local.time()
        schedule_on = scenario.comfort_on(index) <= minute < COMFORT_END
        forced = scenario.mode == "forced" and index >= 0 and forced_from <= minute < COMFORT_END
        in_window = (
            comfort_start - lead - timedelta(minutes=1)
            <= home.now
            <= comfort_start + (timedelta(minutes=10))
        )
        for room in scenario.rooms:
            morning = today[room.id]
            window = windows[room.id]
            window_open = window is not None and window[0] <= home.now < window[1]
            home.set_window(room.id, window_open)
            if room.basis is Basis.ROOM_SENSOR:
                temperature = home.sensor(room.id)
            else:
                temperature = home.reading(room.id)
            runs = False
            learner = preheat.rooms[room.id]
            if in_window or learner.run is not None:
                next_comfort = (
                    comfort_start if home.now < comfort_start else comfort_start + timedelta(days=1)
                )
                runs = preheat.plan(
                    room.id,
                    home.now,
                    Situation(
                        schedule="on" if schedule_on else "off",
                        next_comfort=None if schedule_on else next_comfort,
                        temperature=temperature,
                        basis=room.basis,
                        comfort=COMFORT,
                    ),
                )
                if runs and morning.start is None and home.now < comfort_start:
                    morning.start = learner.run.started if learner.run else home.now
                    morning.probe = bool(learner.run and learner.run.probe)
            decision = decide(
                home_mode=HomeMode.AUTO,
                room=states[room.id],
                window_paused=window_open,
                away=False,
                schedule_is_on=schedule_on or forced,
                away_temperature=16.0,
                preheat=runs,
            )
            wanted = decision.target if decision.heating else OFF_TARGET
            home.want(room.id, wanted)
            if index < 0:
                continue  # the days before the first settle the rooms; nothing is recorded
            preheat.observe(
                room.id,
                home.now,
                Observation(
                    reason=decision.reason.value,
                    temperature=temperature,
                    basis=room.basis,
                    comfort=COMFORT,
                    window_open=window_open,
                    thermostats_ok=True,
                    confirmed=home.target(room.id) == wanted,
                    home_mode="auto",
                    outdoor=home.outdoor() if scenario.outdoor else None,
                    schedule_on=schedule_on,
                ),
            )
            if (
                morning.reached is None
                and home.now >= comfort_start - lead
                and temperature >= morning.threshold - 1e-9
                and (decision.reason in (Reason.PREHEAT, Reason.COMFORT))
            ):
                morning.reached = home.now
                morning.late = (home.now - comfort_start).total_seconds() / 60
            if morning.result is None and learner.warmups:
                last = learner.warmups[-1]
                if (
                    last.start.astimezone(zone).date() == day
                    and last.result is not None
                    and last.start <= comfort_start + timedelta(minutes=10)
                ):
                    morning.result = last.result
        if watch is not None and index >= 0:
            watch(
                home.now,
                preheat,
                {
                    room.id: Reading(
                        window_open=(w := windows[room.id]) is not None and w[0] <= home.now < w[1],
                        temperature=home.sensor(room.id)
                        if room.basis is Basis.ROOM_SENSOR
                        else home.reading(room.id),
                        thermostat=home.reading(room.id),
                        heard=home.now,
                    )
                    for room in scenario.rooms
                },
            )
        for note in preheat.take_notifications():
            outcome.notes.append((index, note))
        home.step()
    return outcome


def triple(scenario: Scenario) -> tuple[Outcome, Outcome, Outcome]:
    """The home with pre-heat, with the plain schedule, and with comfort forced early."""
    return (
        run(scenario),
        run(replace(scenario, mode="plain")),
        run(replace(scenario, mode="forced")),
    )


def first_ready(mornings: list[Morning]) -> int | None:
    return next((m.day for m in mornings if m.ready), None)


def fits(forced: Mapping[str, list[Morning]], room_id: str) -> set[int]:
    """The days on which the room's true warm-up fits: forced early, it was warm in time."""
    return {m.day for m in forced[room_id] if m.late is not None and m.late <= 0}


def clock_of(moment: datetime | None, home_zone: object = None) -> str | None:
    if moment is None:
        return None
    local = moment.astimezone(MinuteSpec((), FIRST, 1).tz)
    return f"{local.hour:02d}:{local.minute:02d}"


def minutes_of(moment: datetime) -> float:
    local = moment.astimezone(MinuteSpec((), FIRST, 1).tz)
    return local.hour * 60 + local.minute + local.second / 60
