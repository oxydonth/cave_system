"""The "Dry air" hint's rules DA1 to DA10 (concept section 5.17), in the pure module.

Time is simulated in steps of half an hour from local midnight, so that every day's end, 08:00 and
21:00 are evaluated. Outdoors it is cold unless a test says otherwise, somebody is home, and no
room is held. The figures are invented.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating.dry_air import (
    KEY,
    Conditions,
    DryAir,
    DryAirConfig,
    Outcome,
    Reading,
    RoomSpec,
    humidity_of,
)
from custom_components.cave_heating.language import written
from custom_components.cave_heating.window_reminder import Button

ZONE = ZoneInfo("Europe/Berlin")
HALF = timedelta(minutes=30)
STALE = timedelta(hours=3)
START = date(2030, 1, 7)
COLD = Conditions(home=True, holiday=False, off=False, outdoor_mean=2.0)

type Humidity = float | Callable[[datetime], float | None] | None


def local(day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A local time on day ``day`` of the test, day 0 being Monday 7 January 2030."""
    when = datetime.combine(START + timedelta(days=day), datetime.min.time(), tzinfo=ZONE)
    return when.replace(hour=hour, minute=minute).astimezone(UTC)


def spec(room: str, sensor: str | None = None, *, heated: bool = True) -> RoomSpec:
    return RoomSpec(f"Room {room.upper()}", heated, sensor or f"sensor.{room}_humidity")


@dataclass
class Sim:
    """A hint of rooms A and B, driven through simulated time."""

    config: DryAirConfig
    rooms: tuple[str, ...] = ("a", "b")
    zone: ZoneInfo = ZONE
    now: datetime | None = None

    def __post_init__(self) -> None:
        self.now = self.now or local(0)
        self.dry = DryAir(self.config, self.zone, {r: spec(r) for r in self.rooms}, self.now)
        self.sent: list[tuple[datetime, str]] = []
        self.cleared: list[tuple[datetime, tuple[str, ...]]] = []
        self.last: Outcome = Outcome()
        self.heard: dict[str, tuple[float, datetime]] = {}

    def step(self, values: dict[str, Humidity], conditions: Conditions = COLD) -> Outcome:
        """One evaluation now; a room not in ``values``, or with None, reports nothing: its
        last reading counts until it is stale."""
        assert self.now is not None
        for room, value in values.items():
            found = value(self.now) if callable(value) else value
            if found is not None:
                self.heard[room] = (found, self.now)
        readings = {
            room: Reading(found, at + STALE)
            for room, (found, at) in self.heard.items()
            if self.now - at < STALE
        }
        outcome = self.dry.step(self.now, readings, conditions)
        if outcome.message is not None:
            self.sent.append((self.now, str(written(outcome.message.message, "en"))))
        if outcome.clear is not None:
            self.cleared.append((self.now, outcome.clear))
        self.last = outcome
        return outcome

    def until(
        self,
        end: datetime,
        conditions: Conditions | Callable[[datetime], Conditions] = COLD,
        **values: Humidity,
    ) -> None:
        """Evaluate every half hour up to and including ``end``."""
        assert self.now is not None
        while self.now < end:
            self.now = min(self.now + HALF, end)
            now_conditions = conditions(self.now) if callable(conditions) else conditions
            self.step(dict(values), now_conditions)

    def dry_on(self, day: int, **values: Humidity) -> list[str]:
        """The rooms dry at noon of ``day``."""
        self.until(local(day, 12), **values)
        return self.dry.dry()


def sim(**config: object) -> Sim:
    return Sim(DryAirConfig(**config))  # type: ignore[arg-type]


def by_day(
    *values: float | None, default: float | None = 50.0
) -> Callable[[datetime], float | None]:
    """A humidity of each local day; None is a day without a reading."""

    def found(now: datetime) -> float | None:
        index = (now.astimezone(ZONE).date() - START).days
        return values[index] if 0 <= index < len(values) else default

    return found


# --- DA2, DA3 --------------------------------------------------------------------------------


@pytest.mark.parametrize(("humidity", "dry"), [(34.9, ["a"]), (35.0, []), (34.999999999999, [])])
def test_three_days_below_the_limit_make_a_room_dry(humidity: float, dry: list[str]) -> None:
    home = sim()
    assert home.dry_on(3, a=humidity, b=50.0) == dry


def test_two_dry_days_are_not_enough() -> None:
    home = sim()
    assert home.dry_on(2, a=30.0) == []
    assert home.dry_on(3, a=30.0) == ["a"]


@pytest.mark.parametrize(
    ("humidity", "still"), [(37.9, True), (38.0, False), (37.9999999999999, False)]
)
def test_a_dry_room_stays_dry_until_three_points_above_the_limit(
    humidity: float, still: bool
) -> None:
    home = sim()
    assert home.dry_on(3, a=30.0) == ["a"]
    assert (
        home.dry_on(5, a=by_day(30, 30, 30, humidity, humidity, default=humidity)) == ["a"]
    ) is still


def test_a_dry_room_stays_dry_between_the_limit_and_the_limit_and_three() -> None:
    home = sim()
    assert home.dry_on(6, a=by_day(30, 30, 30, default=36.0)) == ["a"]


def test_half_an_hour_of_airing_does_not_make_a_dry_day() -> None:
    def humidity(now: datetime) -> float:
        when = now.astimezone(ZONE)
        return 15.0 if (when.hour, when.minute) == (9, 0) else 36.0

    home = sim()
    assert home.dry_on(5, a=humidity) == []
    assert home.dry.rooms["a"].days[START + timedelta(days=3)] == pytest.approx(35.56, abs=0.01)


def test_an_hours_shower_does_not_end_a_spell() -> None:
    def humidity(now: datetime) -> float:
        when = now.astimezone(ZONE)
        return 80.0 if when.hour == 7 and when.date() >= START + timedelta(days=3) else 34.0

    home = sim()
    assert home.dry_on(6, a=humidity) == ["a"]
    assert home.dry.rooms["a"].days[START + timedelta(days=4)] == pytest.approx(35.9, abs=0.1)


@pytest.mark.parametrize(("hours", "valid"), [(7, False), (5, True)])
def test_a_sensor_silent_beyond_its_staleness_leaves_the_day_out(hours: int, valid: bool) -> None:
    """Silent for ``sensor_stale`` and then ``hours`` more: that much of the day has no reading."""
    last = local(1, 6)

    def humidity(now: datetime) -> float | None:
        return None if last < now <= last + STALE + timedelta(hours=hours) - HALF else 30.0

    home = sim()
    home.until(local(2, 12), a=humidity)
    assert (home.dry.rooms["a"].days[START + timedelta(days=1)] is not None) is valid


@pytest.mark.parametrize("value", [0.0, 101.0, float("nan"), -3.0])
def test_a_humidity_out_of_range_is_no_reading(value: float) -> None:
    assert humidity_of(value) is None
    home = sim()
    assert home.dry_on(5, a=value) == []
    assert home.dry.rooms["a"].days[START + timedelta(days=1)] is None
    assert humidity_of(100.0) == 100.0


def test_a_day_that_is_not_valid_is_skipped() -> None:
    home = sim()
    # dry, missing, dry, dry: the three valid days among the last five are dry.
    assert home.dry_on(3, a=by_day(30, None, 30, 30)) == []
    assert home.dry_on(4, a=by_day(30, None, 30, 30)) == ["a"]


def test_a_day_with_no_entry_at_all_counts_by_its_date() -> None:
    home = sim()
    home.until(local(4, 0, 30), a=by_day(30, 50, 30, 30))
    state = home.dry.to_dict()
    del state["rooms"]["a"]["days"][(START + timedelta(days=1)).isoformat()]
    state["rooms"]["a"]["dry"] = False
    other = Sim(DryAirConfig(), now=home.now)
    other.dry.restore(state, home.now)
    assert other.dry_on(4, a=30.0) == ["a"]


def test_three_dry_days_of_which_one_is_six_days_old_do_not_count() -> None:
    home = sim()
    values = by_day(30, None, None, None, 30, 30, default=None)
    for day in range(1, 8):
        assert home.dry_on(day, a=values) == [], f"day {day}"


def test_yesterday_missing_is_not_judged() -> None:
    state = {
        "rooms": {
            "a": {
                "sensor": "sensor.a_humidity",
                "days": {(START + timedelta(days=d)).isoformat(): 30.0 for d in range(3)}
                | {(START + timedelta(days=3)).isoformat(): None},
            }
        }
    }
    home = Sim(DryAirConfig(), now=local(4, 1))
    home.dry.restore(state, local(4, 1))
    home.step({"a": 50.0})
    assert home.dry.dry() == []
    state["rooms"]["a"]["days"][(START + timedelta(days=3)).isoformat()] = 30.0
    home = Sim(DryAirConfig(), now=local(4, 1))
    home.dry.restore(state, local(4, 1))
    home.step({"a": 50.0})
    assert home.dry.dry() == ["a"]


def test_a_week_without_a_reading_ends_the_dry_state() -> None:
    home = sim()
    assert home.dry_on(3, a=30.0) == ["a"]
    assert home.dry_on(7, a=None) == ["a"], "some of the last five days are still valid"
    assert home.dry_on(9, a=None) == []


# --- DA9: restarts, the clock, the sensor ----------------------------------------------------


def restart(home: Sim, stopped: timedelta, *, config: DryAirConfig | None = None) -> Sim:
    """A stop at ``home.now`` and a start ``stopped`` later, with the state file as JSON."""
    assert home.now is not None
    home.dry.stop(home.now)
    stored = json.loads(json.dumps(home.dry.to_dict()))
    later = home.now + stopped
    again = Sim(config or home.config, home.rooms, now=later)
    again.dry.restore(stored, later)
    again.sent, again.cleared = home.sent, home.cleared
    return again


@pytest.mark.parametrize("day", [0, 1, 2])
def test_a_restart_on_any_day_of_the_count_changes_nothing(day: int) -> None:
    home = sim()
    home.until(local(day, 12), a=30.0)
    home = restart(home, timedelta(minutes=1))
    assert home.dry_on(2, a=30.0) == []
    assert home.dry_on(3, a=30.0) == ["a"]


def test_a_stop_of_seven_hours_leaves_its_day_out() -> None:
    home = sim()
    home.until(local(1, 8), a=30.0)
    home = restart(home, timedelta(hours=7))
    assert home.dry_on(3, a=30.0) == []
    assert home.dry.rooms["a"].days[START + timedelta(days=1)] is None
    assert home.dry_on(4, a=30.0) == ["a"]


def test_a_stop_of_five_hours_keeps_its_day() -> None:
    home = sim()
    home.until(local(1, 8), a=30.0)
    home = restart(home, timedelta(hours=5))
    assert home.dry_on(3, a=30.0) == ["a"]


@pytest.mark.parametrize(
    ("first", "hours", "silent", "valid"),
    [
        # The clocks go forward: 23 hours, of which 17.25 must have a reading.
        (date(2030, 3, 31), 23, 6, False),
        (date(2030, 3, 31), 23, 5, True),
        # They go back: 25 hours, of which 18.75 must.
        (date(2030, 10, 27), 25, 6, True),
        (date(2030, 10, 27), 25, 7, False),
    ],
)
def test_days_of_23_and_25_hours(first: date, hours: int, silent: int, valid: bool) -> None:
    start = datetime.combine(first, datetime.min.time(), tzinfo=ZONE).astimezone(UTC)
    home = Sim(DryAirConfig(), now=start - timedelta(days=1))
    hole = (start + timedelta(hours=4), start + timedelta(hours=4 + silent) + STALE - HALF)

    def humidity(now: datetime) -> float | None:
        return None if hole[0] < now <= hole[1] else 30.0

    end = start + timedelta(hours=hours + 1)
    home.until(end, a=humidity)
    assert home.dry.rooms["a"].days.keys() >= {first}
    assert (home.dry.rooms["a"].days[first] is not None) is valid


@pytest.mark.parametrize("first", [date(2030, 3, 28), date(2030, 10, 24)])
def test_a_message_goes_at_eight_on_the_days_the_clocks_change(first: date) -> None:
    start = datetime.combine(first, datetime.min.time(), tzinfo=ZONE).astimezone(UTC)
    home = Sim(DryAirConfig(), now=start)
    day = first + timedelta(days=3)
    eight = datetime.combine(day, datetime.min.time().replace(hour=8), tzinfo=ZONE).astimezone(UTC)
    home.until(eight - HALF, a=30.0)
    assert home.sent == []
    assert home.dry.next_deadline(home.now) == eight  # type: ignore[arg-type]
    home.until(eight, a=30.0)
    assert [at for at, _ in home.sent] == [eight]


def test_another_sensor_in_the_file_begins_anew() -> None:
    home = sim()
    assert home.dry_on(3, a=30.0) == ["a"]
    home.dry.configure(home.config, {"a": spec("a", "sensor.other")}, home.now)  # type: ignore[arg-type]
    assert home.dry.dry() == []
    assert home.dry.rooms["a"].days == {}
    state = home.dry.to_dict()
    state["rooms"]["a"]["days"] = {"2030-01-08": 30.0}
    state["rooms"]["a"]["dry"] = True
    other = Sim(DryAirConfig(), now=home.now)
    other.dry.restore(state, home.now)
    assert other.dry.dry() == [], "stored for another sensor"
    assert other.dry.rooms["a"].days == {}


def test_a_restored_state_that_cannot_be_read_is_left_out_a_value_at_a_time() -> None:
    home = sim()
    home.dry.restore(
        {
            "switch": "off",
            "told": 1,
            "last": {"date": "soon", "rooms": []},
            "stands": True,
            "rooms": {
                "a": {"sensor": "sensor.a_humidity", "days": {"x": 1, "2030-01-06": "y"}},
                "b": 3,
                "c": {},
            },
        },
        local(0, 9),
    )
    assert home.dry.switch_on is True
    assert home.dry.told is False
    assert home.dry.last is None
    assert home.dry.stands is False
    assert home.dry.rooms["a"].days == {date(2030, 1, 6): None}
    home.dry.restore(None, local(0, 9))


def test_a_date_ahead_of_the_clock_counts_as_today() -> None:
    home = Sim(DryAirConfig(), now=local(3, 9))
    home.dry.restore(
        {
            "last": {"date": "2031-01-01", "rooms": ["a"]},
            "stands": True,
            "sent_at": "2031-01-01T08:00:00+00:00",
            "rooms": {
                "a": {
                    "sensor": "sensor.a_humidity",
                    "days": {"2031-01-01": 30.0},
                    "dry": True,
                }
            },
        },
        home.now,
    )
    assert home.dry.shown() == {"date": "2030-01-10", "rooms": ["a"]}
    assert home.dry.rooms["a"].days == {}
    assert home.dry.next_deadline(home.now) <= local(4)  # type: ignore[operator]
    home.dry.rooms["a"].days = {date(2030, 1, 9): 30.0}
    assert home.dry.stands
    home.until(local(10, 8, 30), a=30.0)
    assert home.cleared == []
    home.until(local(10, 9), a=30.0)
    assert home.cleared[0][0] == local(10, 9), "seven days from the clock, not from 2031"


# --- DA4 -------------------------------------------------------------------------------------


def due(conditions: Conditions, **config: object) -> Sim:
    """Rooms A and B dry from day 3, evaluated up to noon of day 3 under ``conditions``."""
    home = sim(**config)
    home.until(local(3, 12), conditions, a=30.0, b=32.0)
    assert home.dry.dry() == ["a", "b"]
    return home


@pytest.mark.parametrize(
    ("conditions", "sent"),
    [
        (replace(COLD, outdoor_mean=9.9), True),
        (replace(COLD, outdoor_mean=10.0), False),
        (replace(COLD, outdoor_mean=9.999999999999), False),
        (replace(COLD, outdoor_mean=None), False),
        (replace(COLD, off=True), False),
        (replace(COLD, holiday=True), False),
        (replace(COLD, home=False), False),
        (replace(COLD, outdoor_mean=4.9, day_from=5.0), True),
        (replace(COLD, outdoor_mean=5.0, day_from=5.0), False),
        # ``day_from`` above 10 does not raise the limit.
        (replace(COLD, outdoor_mean=12.0, day_from=18.0), False),
        (replace(COLD, outdoor_mean=9.0, day_from=18.0), True),
    ],
)
def test_what_lets_a_message_go(conditions: Conditions, sent: bool) -> None:
    home = due(conditions)
    assert bool(home.sent) is sent
    assert home.dry.told is sent


# --- DA5 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("what", ["damp", "told"])
def test_a_held_room_is_not_named_and_the_other_is(what: str) -> None:
    home = due(replace(COLD, **{what: {"a"}}))
    ((_, text),) = home.sent
    assert "Room B about 32 %" in text
    assert "Room A" not in text
    assert home.dry.shown() == {"date": "2030-01-10", "rooms": ["b"]}


def test_when_every_dry_room_is_held_the_spell_stays_untold() -> None:
    home = due(replace(COLD, damp={"a"}, told={"b"}))
    assert home.sent == []
    assert not home.dry.told
    home.until(local(3, 13), replace(COLD, told={"b"}), a=30.0, b=32.0)
    ((_, text),) = home.sent
    assert "Room A about 30 %" in text


def test_a_dry_room_that_was_not_below_the_limit_yesterday_is_not_named() -> None:
    home = sim()
    values = by_day(30, 30, 30, default=36.0)
    home.until(local(4, 12), a=values, b=32.0)
    assert home.dry.dry() == ["a", "b"]
    home.sent.clear()
    home.dry.told = False
    home.dry.last = None
    home.dry.stands = False
    home.until(local(5, 8, 30), a=values, b=32.0)
    ((_, text),) = home.sent
    assert "Room B" in text
    assert "Room A" not in text


def test_if_no_dry_room_was_below_the_limit_yesterday_nothing_is_sent() -> None:
    home = sim()
    values = by_day(30, 30, 30, default=36.0)
    home.until(local(3, 7, 30), a=values)
    home.until(local(5, 20), replace(COLD, home=False), a=values)
    home.until(local(5, 21), a=values)
    assert home.sent == []
    assert not home.dry.told


# --- DA6 -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hour", "minute", "sent"), [(7, 59, False), (8, 0, True), (21, 0, True), (21, 1, False)]
)
def test_the_hours_a_message_may_go(hour: int, minute: int, sent: bool) -> None:
    home = sim()
    home.until(local(3, 7, 30), replace(COLD, home=False), a=30.0)
    home.now = local(3, hour, minute)
    home.step({"a": 30.0})
    assert bool(home.sent) is sent


def test_it_goes_at_eight_and_not_before() -> None:
    home = sim()
    home.until(local(4, 12), a=30.0)
    assert [at for at, _ in home.sent] == [local(3, 8)]


def test_it_goes_when_somebody_comes_home() -> None:
    home = sim()
    home.until(local(3, 10) - HALF, replace(COLD, home=False), a=30.0)
    assert home.sent == []
    home.until(local(3, 10), a=30.0)
    assert [at for at, _ in home.sent] == [local(3, 10)]


def test_one_message_a_spell_and_none_for_a_room_that_becomes_dry_later() -> None:
    home = sim()
    late = by_day(50, 50, 30, 30, 30, default=30.0)
    home.until(local(10, 12), a=30.0, b=late)
    assert home.dry.dry() == ["a", "b"]
    ((at, text),) = home.sent
    assert at == local(3, 8)
    assert "Room B" not in text


def test_two_rooms_dry_on_the_same_day_are_one_message() -> None:
    home = sim()
    home.until(local(6, 12), a=30.0, b=32.0)
    ((_, text),) = home.sent
    assert "Room A about 30 %, Room B about 32 %" in text


def test_fourteen_days_lie_between_two_messages_across_spells() -> None:
    home = sim()
    # Day 0 to 2 dry: the first message on day 3. Humid on days 4 and 5: the spell ends. Dry
    # again from day 6: dry from day 9, and the second message on day 17 = day 3 + 14.
    values = by_day(30, 30, 30, 30, 50, 50, default=30.0)
    home.until(local(17, 7, 30), a=values)
    assert home.dry.next_deadline(home.now) == local(17, 8)  # type: ignore[arg-type]
    home.until(local(30), a=values)
    assert [at for at, _ in home.sent] == [local(3, 8), local(17, 8)]


def test_the_wait_of_fourteen_days_survives_a_restart() -> None:
    home = sim()
    home.until(local(5, 12), a=by_day(30, 30, 30, 30, 50, default=30.0))
    home = restart(home, timedelta(minutes=5))
    home.until(local(17, 7, 30), a=by_day(30, 30, 30, 30, 50, default=30.0))
    assert len(home.sent) == 1
    home.until(local(17, 8), a=30.0)
    assert len(home.sent) == 2


def test_a_restart_never_sends_twice() -> None:
    home = sim()
    home.until(local(3, 9), a=30.0)
    assert len(home.sent) == 1
    home = restart(home, timedelta(minutes=5))
    home.until(local(6, 9), a=30.0)
    assert len(home.sent) == 1
    assert home.dry.stands


def test_the_state_of_a_message_says_stands_and_told_before_it_goes() -> None:
    home = sim()
    home.until(local(3, 8), a=30.0)
    stored = home.dry.to_dict()
    assert stored["told"] is True
    assert stored["stands"] is True
    assert stored["last"] == {"date": "2030-01-10", "rooms": ["a"]}


# --- DA7 -------------------------------------------------------------------------------------

EN = (
    "The air has been dry for days: Room A about 31 %, Room B about 33 %. When it is cold "
    "outside, air only briefly, with the window wide open: long airing makes the rooms drier. A "
    "degree cooler, or laundry drying in the room, raises the humidity a little."
)
DE = (
    "Seit Tagen ist die Luft trocken: Raum A etwa 31 %, Raum B etwa 33 %. Lüfte bei Kälte nur "
    "kurz und mit weit geöffnetem Fenster: Langes Lüften macht die Räume trockener. Ein Grad "
    "weniger oder Wäsche, die im Raum trocknet, erhöht die Feuchte etwas."
)


def test_the_words() -> None:
    home = sim()
    home.dry.configure(
        home.config,
        {"a": spec("a"), "b": spec("b", heated=False)},
        home.now,  # type: ignore[arg-type]
    )
    home.dry.rooms["a"].spec = RoomSpec("Room A", True, "sensor.a_humidity")
    home.until(local(3, 8), a=30.6, b=33.2)
    message = home.last.message
    assert message is not None
    assert (message.key, str(written(message.title, "en"))) == (KEY, "Dry air")
    assert str(written(message.title, "de")) == "Trockene Luft"
    assert str(written(message.message, "en")) == EN
    german = str(written(message.message, "de"))
    assert german == DE.replace("Raum A", "Room A").replace("Raum B", "Room B")
    (button,) = message.buttons
    assert button == Button("URI", button.title, "/cave-heating/room-a")
    assert str(written(button.title, "en")) == "Open dashboard"
    assert message.tv is False


def test_one_room_and_the_start_view_for_a_room_without_a_thermostat() -> None:
    home = Sim(DryAirConfig(), ("a",))
    home.dry.rooms["a"].spec = spec("a", heated=False)
    home.until(local(3, 8), a=31.4)
    message = home.last.message
    assert message is not None
    assert str(written(message.message, "en")).startswith(
        "The air has been dry for days: Room A about 31 %. When"
    )
    assert message.buttons[0].uri == "/cave-heating/rooms"


@pytest.mark.parametrize(
    ("count", "english", "german"),
    [
        (6, " 1 more room is dry too.", " Auch 1 weiterer Raum ist trocken."),
        (7, " 2 more rooms are dry too.", " Auch 2 weitere Räume sind trocken."),
    ],
)
def test_more_than_five_rooms_are_counted_driest_first(
    count: int, english: str, german: str
) -> None:
    names = tuple("abcdefg"[:count])
    home = Sim(DryAirConfig(), names)
    values: dict[str, Humidity] = {name: 34.0 - index for index, name in enumerate(names)}
    home.until(local(3, 8), **values)
    message = home.last.message
    assert message is not None
    text = str(written(message.message, "en"))
    # The driest is the last of the file.
    driest = "ABCDEFG"[:count][::-1][:5]
    assert re.findall(r"Room (\w)", text) == list(driest)
    assert english in text
    assert german in str(written(message.message, "de"))
    assert len(home.dry.shown()["rooms"]) == 5  # type: ignore[index]


# --- DA8 -------------------------------------------------------------------------------------


def told(**config: object) -> Sim:
    """Rooms A and B dry, the message for both sent on day 3 at 08:00."""
    home = sim(**config)
    home.until(local(3, 8), a=30.0, b=32.0)
    assert len(home.sent) == 1
    return home


@pytest.mark.parametrize(
    "conditions",
    [
        replace(COLD, told={"a"}),
        replace(COLD, told={"b"}),
        replace(COLD, off=True),
        replace(COLD, outdoor_mean=10.0),
    ],
)
def test_what_removes_the_message_once(conditions: Conditions) -> None:
    home = told()
    home.until(local(3, 9), conditions, a=30.0, b=32.0)
    assert [(at, to) for at, to in home.cleared] == [(local(3, 8, 30), ())]
    home.until(local(8, 12), a=30.0, b=32.0)
    assert len(home.sent) == 1, "not sent again in that spell"
    assert not home.dry.stands


@pytest.mark.parametrize(
    "conditions",
    [
        replace(COLD, damp={"a"}),
        replace(COLD, outdoor_mean=None),
        replace(COLD, home=False),
        replace(COLD, holiday=True),
    ],
)
def test_what_leaves_it_standing(conditions: Conditions) -> None:
    home = told()
    home.until(local(3, 12), conditions, a=30.0, b=32.0)
    assert home.cleared == []
    assert home.dry.stands


def test_a_named_room_no_longer_dry_removes_it() -> None:
    home = told()
    values = by_day(30, 30, 30, 50, default=50.0)
    home.until(local(4, 12), a=30.0, b=values)
    assert [at for at, _ in home.cleared] == [local(4)]


def test_a_room_not_named_that_is_told_removes_nothing() -> None:
    home = sim()
    home.until(local(3, 8), replace(COLD, damp={"b"}), a=30.0, b=32.0)
    home.until(local(3, 10), replace(COLD, told={"b"}), a=30.0, b=32.0)
    assert home.cleared == []


def test_a_named_room_that_left_the_file_removes_it() -> None:
    home = told()
    home.dry.configure(home.config, {"a": spec("a")}, home.now)  # type: ignore[arg-type]
    home.rooms = ("a",)
    home.until(local(3, 9), a=30.0)
    assert len(home.cleared) == 1


def test_changed_recipients_remove_the_copy_from_the_ones_that_got_it() -> None:
    home = told(recipients=("notify.mobile_app_old",))
    home.dry.configure(
        replace(home.config, recipients=("notify.mobile_app_new",)),
        {r: spec(r) for r in home.rooms},
        home.now,  # type: ignore[arg-type]
    )
    home.until(local(3, 9), a=30.0, b=32.0)
    assert [to for _, to in home.cleared] == [("notify.mobile_app_old",)]


def test_changed_recipients_across_a_restart_too() -> None:
    home = told(recipients=("notify.mobile_app_old",))
    home = restart(home, timedelta(minutes=5), config=DryAirConfig())
    home.until(home.now + HALF, a=30.0, b=32.0)  # type: ignore[operator]
    assert [to for _, to in home.cleared] == [("notify.mobile_app_old",)]


def test_the_switch_removes_it_and_the_days_go_on() -> None:
    home = told()
    assert home.dry.turn(False) == ()
    assert home.dry.turn(False) is None
    assert not home.dry.stands
    home.until(local(20), a=30.0, b=32.0)
    assert home.dry.dry() == ["a", "b"]
    assert home.cleared == []
    assert home.dry.turn(True) is None


def test_an_off_switch_sends_nothing_and_counts_the_days() -> None:
    home = sim()
    home.dry.switch_on = False
    home.until(local(5, 12), a=30.0)
    assert home.sent == []
    assert home.dry.dry() == ["a"]
    assert not home.dry.told


def test_it_stands_for_seven_days_at_most() -> None:
    home = told()
    assert home.dry.next_deadline(local(10, 7, 45)) == local(10, 8)
    home.until(local(10, 7, 30), a=30.0, b=32.0)
    assert home.cleared == []
    home.until(local(10, 8), a=30.0, b=32.0)
    assert [at for at, _ in home.cleared] == [local(10, 8)]


def test_after_a_restart_it_is_still_removed_and_never_shown_anew() -> None:
    home = told()
    home = restart(home, timedelta(minutes=10))
    home.until(local(3, 10), a=30.0, b=32.0)
    assert len(home.sent) == 1
    home.until(local(3, 11), replace(COLD, told={"a"}), a=30.0, b=32.0)
    assert len(home.cleared) == 1


# --- the deadlines ---------------------------------------------------------------------------


def test_the_next_deadline_is_midnight_eight_or_the_end() -> None:
    home = sim()
    assert home.dry.next_deadline(local(0, 12)) == local(1)
    home.until(local(3, 0, 30), a=30.0)
    assert home.dry.next_deadline(home.now) == local(3, 8)  # type: ignore[arg-type]
    home.until(local(3, 8), a=30.0)
    assert home.dry.next_deadline(local(3, 8)) == local(4), "told: eight does not matter"
    home.dry.turn(False)
    home.dry.told = False
    assert home.dry.next_deadline(local(3, 8, 30)) == local(4), "off: nor when off"
