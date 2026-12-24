"""The summer hints' rules (concept section 5.15, E1 to E17), without Home Assistant.

The home of these tests is in Europe/Berlin in July 2027. Room A and Room B are living rooms,
the Cellar is marked ``damp_in_summer``. A test gives the module the readings of a moment and
moves the clock in steps, as the controller's timer would.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from custom_components.cave_heating import summer_hints
from custom_components.cave_heating.summer_hints import (
    DampRoom,
    Inputs,
    Outcome,
    Room,
    SummerHints,
    SummerHintsConfig,
    Unit,
    judge_damp,
)
from custom_components.cave_heating.window_reminder import Message

ZONE = ZoneInfo("Europe/Berlin")
MIN = timedelta(minutes=1)
DAY = timedelta(days=1)
HINTS = "summer_windows"


def at(hour: int, minute: int = 0, day: int = 12, month: int = 7) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=ZONE)


def room(name: str = "a", temperature: float | None = 26.4, **fields: Any) -> Room:
    return Room(f"room_{name}", f"Room {name.upper()}", temperature, **fields)


def inputs(
    sensor: float | None = 21.5,
    rooms: tuple[Room, ...] = (room("a", 26.4), room("b", 25.2)),
    **fields: Any,
) -> Inputs:
    fields.setdefault("warm_day", True)
    return Inputs(sensor=sensor, rooms=rooms, **fields)


def hints(**config: Any) -> SummerHints:
    return SummerHints(SummerHintsConfig(**config), ZONE)


class Run:
    """A clock that steps the module every minute and keeps what it asked for."""

    def __init__(self, module: SummerHints, start: datetime) -> None:
        self.module = module
        self.now = start
        self.messages: list[tuple[datetime, Message]] = []
        self.cleared: list[tuple[datetime, str]] = []
        self.outcome = Outcome()

    def step(self, given: Inputs) -> Outcome:
        self.outcome = self.module.step(self.now, given)
        self.messages += [(self.now, message) for message in self.outcome.messages]
        self.cleared += [(self.now, key) for key in self.outcome.clear]
        return self.outcome

    def until(self, end: datetime, given: Inputs) -> Run:
        while self.now <= end:
            self.step(given)
            self.now += MIN
        return self

    def texts(self) -> list[str]:
        return [str(message.message) for _, message in self.messages]

    def times(self) -> list[datetime]:
        return [moment for moment, _ in self.messages]


def german(message: Message) -> str:
    return message.message.in_("de")  # type: ignore[union-attr]


def run(start: datetime, **config: Any) -> Run:
    return Run(hints(**config), start)


# --- E3: the evening hint -------------------------------------------------------------------


def test_the_evening_hint_names_the_warm_rooms_warmest_first_after_15_minutes() -> None:
    clock = run(at(18, 0))
    given = inputs(rooms=(room("b", 25.2), room("a", 26.4), room("c", 24.9)))
    clock.until(at(18, 14), given)
    assert clock.texts() == [], "the comparison has not held for 15 minutes"
    clock.until(at(18, 16), given)
    assert clock.times() == [at(18, 15)]
    assert clock.texts() == [
        "The outdoor sensor reads 21.5 °C, cooler than in Room A (26.4 °C) and Room B "
        "(25.2 °C). Open the windows to let the warmth out."
    ]
    assert german(clock.messages[0][1]) == (
        "Der Außenfühler zeigt 21,5 °C, das ist kühler als in Room A (26,4 °C) und Room B "
        "(25,2 °C). Öffne die Fenster, damit die Wärme hinauszieht."
    )
    assert clock.messages[0][1].key == HINTS


def test_with_two_sources_it_says_how_cool_it_is_by_the_warmer_one() -> None:
    clock = run(at(19), weather="weather.x").until(at(19, 20), inputs(weather=20.0))
    assert clock.texts()[0].startswith("It is cooler outside (21.5 °C) than in Room A")


@pytest.mark.parametrize(
    ("temperature", "outdoor", "told"),
    [
        (25.0, 23.0, True),  # both limits met exactly
        (24.9, 20.0, False),  # below room_from
        (25.0, 23.1, False),  # not 2 K cooler
        (26.0, 24.0, True),
        (26.0, 24.1, False),
    ],
)
def test_each_limit_of_the_evening_hint(temperature: float, outdoor: float, told: bool) -> None:
    clock = run(at(19)).until(at(19, 30), inputs(outdoor, rooms=(room("a", temperature),)))
    assert bool(clock.messages) is told


def test_a_comparison_that_breaks_after_14_minutes_starts_again() -> None:
    clock = run(at(19))
    warm, cool = inputs(30.0), inputs()
    clock.until(at(19, 14), cool).until(at(19, 15), warm)
    assert clock.messages == []
    clock.until(at(19, 40), cool)
    assert clock.times() == [at(19, 31)]


def test_it_is_sent_within_the_evening_and_never_after_it() -> None:
    late = run(at(22, 15)).until(at(22, 45), inputs())
    assert late.times() == [at(22, 30)]
    cold_late = run(at(22, 45)).until(at(23, 59), inputs())
    assert cold_late.messages == []
    early = run(at(17, 0)).until(at(18, 5), inputs())
    assert early.times() == [at(18, 0)], "what held before 18:00 counts"


def test_at_most_five_rooms_and_the_number_of_the_others() -> None:
    rooms = tuple(room(name, 30.0 - index / 10) for index, name in enumerate("abcdefg"))
    clock = run(at(19)).until(at(19, 20), inputs(rooms=rooms))
    assert "Room E (29.6 °C) and 2 more rooms. Open" in clock.texts()[0]
    assert "Room F" not in clock.texts()[0]
    assert german(clock.messages[0][1]).count("und 2 weiteren Räumen") == 1


def test_a_room_with_an_open_contact_is_not_named_but_a_guess_is() -> None:
    rooms = (room("a", open="contact"), room("b", open="guess"))
    clock = run(at(19)).until(at(19, 20), inputs(rooms=rooms))
    assert "Room A" not in clock.texts()[0]
    assert "Room B" in clock.texts()[0]
    only = run(at(19)).until(at(19, 20), inputs(rooms=(rooms[0],)))
    assert only.messages == []


def test_a_room_without_a_fresh_reading_is_not_named() -> None:
    clock = run(at(19)).until(at(19, 20), inputs(rooms=(room("a", None), room("b", 26.0))))
    assert "Room A" not in clock.texts()[0]
    assert "all rooms" not in clock.texts()[0]


# --- E2, E12, E13 ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields",
    [{"warm_day": False}, {"home": False}, {"holiday": True}, {"sensor": None}],
)
def test_nothing_is_sent_without_a_warm_day_somebody_home_or_a_reading(
    fields: dict[str, Any],
) -> None:
    given = replace(inputs(), **fields)
    clock = run(at(19)).until(at(21), given)
    assert clock.messages == []


def test_the_first_arrival_within_the_hours_gets_the_hint_judged_anew() -> None:
    clock = run(at(19)).until(at(19, 30), inputs(home=False))
    clock.until(at(19, 40), inputs())
    assert clock.times() == [at(19, 31)]


def test_an_arrival_after_the_hours_gets_nothing() -> None:
    clock = run(at(19)).until(at(22, 30), inputs(home=False))
    clock.until(at(23, 0), inputs())
    assert clock.messages == []


# --- E5: a sensor in the sun -----------------------------------------------------------------


def sunny_morning(weather: float | None) -> Run:
    """The outdoor sensor reads 8 K too high from 07:00 to 10:00; really it is 21 °C outside,
    the rooms are 24 °C and windows open."""
    rooms = (room("a", 24.0, open="contact"),)
    clock = run(at(6, 30), weather="weather.x")
    clock.until(at(6, 59), inputs(21.0, rooms, weather=weather))
    clock.until(at(10, 0), inputs(29.0, rooms, weather=weather))
    return clock


def test_with_the_weather_the_sun_on_the_sensor_sends_no_hint_to_close() -> None:
    assert sunny_morning(21.0).messages == []


def test_without_the_weather_the_hint_comes_and_says_what_the_sensor_reads() -> None:
    clock = sunny_morning(None)
    assert clock.times() == [at(7, 15)]
    assert clock.texts()[0].startswith("The outdoor sensor reads 29 °C, now warmer than in")


def test_with_either_source_missing_the_other_decides() -> None:
    only_weather = run(at(19)).until(at(19, 20), inputs(None, weather=21.0))
    assert only_weather.texts()[0].startswith("It is cooler outside (21 °C)")
    only_sensor = run(at(19), weather="weather.x").until(at(19, 20), inputs(21.0, weather=None))
    assert only_sensor.texts()[0].startswith("The outdoor sensor reads 21 °C")
    both_missing = run(at(19)).until(at(19, 20), inputs(None, weather=None))
    assert both_missing.messages == []


def test_a_weather_entity_as_outdoor_temperature_is_not_called_a_sensor() -> None:
    clock = run(at(19)).until(at(19, 20), inputs(probe=False))
    assert clock.texts()[0].startswith("It is cooler outside")


def test_one_source_that_is_not_cooler_holds_the_evening_hint() -> None:
    clock = run(at(19)).until(at(20), inputs(21.0, weather=25.0))
    assert clock.messages == []


# --- E6 --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("minutes", "told"), [(29, False), (31, True)])
def test_a_unit_that_stopped_holds_the_hint_for_30_minutes(minutes: int, told: bool) -> None:
    clock = run(at(18, 30)).until(at(19, 0), inputs(cooling=True))
    assert clock.messages == [], "nothing while it cools"
    stopped = clock.now  # the first step that sees it no longer cool
    clock.until(stopped + minutes * MIN, inputs())
    assert bool(clock.messages) is told
    if told:
        assert clock.times() == [stopped + 30 * MIN]


@pytest.mark.parametrize("fields", [{"warning": True}, {"cold": True}])
def test_a_warning_or_a_cold_window_reminder_holds_the_evening_hint(
    fields: dict[str, Any],
) -> None:
    clock = run(at(19)).until(at(21), replace(inputs(), **fields))
    assert clock.messages == []
    clock.until(at(21, 30), inputs())
    assert len(clock.messages) == 1, "and it goes once that is over"


# --- E17: night air instead of cooling --------------------------------------------------------

NIGHT_AIR = (
    "The outdoor sensor reads 21.5 °C, cooler than in Room A (26.4 °C), Room B (25.2 °C) and "
    "Room C (24 °C). Switch the cooling off on the dashboard first, then open the windows. "
    "That saves electricity."
)
NIGHT_AIR_DE = (
    "Der Außenfühler zeigt 21,5 °C, das ist kühler als in Room A (26,4 °C), Room B (25,2 °C) und "
    "Room C (24 °C). Schalte zuerst die Kühlung im Dashboard aus und öffne dann die Fenster. "
    "Das spart Strom."
)
NOT_KNOWN = " How humid it is outside is not known."


def cooled(
    temperature: float | None = 24.0, name: str = "c", cooling: bool = True, on: bool = True
) -> Unit:
    return Unit(f"room_{name}", f"Room {name.upper()}", temperature, cooling, on)


def with_units(*units: Unit, **fields: Any) -> Inputs:
    units = units or (cooled(),)
    fields.setdefault("humidity", 60.0)  # at 21.5 °C a dew point of 13.5 °C
    return inputs(units=units, cooling=any(unit.cooling for unit in units), **fields)


def alone(temperature: float | None, outdoor: float = 18.0, **fields: Any) -> Inputs:
    """The usual case: the only room is the cooled one, far below ``room_from``."""
    return with_units(
        cooled(temperature, "a"),
        rooms=(room("a", temperature, open="contact", cooling=True),),
        sensor=outdoor,
        **fields,
    )


def test_while_a_unit_cools_the_hint_says_to_stop_it_first() -> None:
    clock = run(at(19)).until(at(19, 14), with_units())
    assert clock.messages == [], "the 15 minutes hold here too"
    clock.until(at(21), with_units())
    assert clock.times() == [at(19, 15)]
    assert clock.texts() == [NIGHT_AIR]
    assert german(clock.messages[0][1]) == NIGHT_AIR_DE
    assert clock.messages[0][1].key == HINTS
    assert clock.module.last["evening"]["result"] == "sent_night_air"


def test_with_two_sources_the_night_air_hint_says_how_cool_it_is() -> None:
    clock = run(at(19), weather="weather.x").until(at(19, 20), with_units(weather=20.0))
    assert clock.texts()[0].startswith("It is cooler outside (21.5 °C) than in Room A")
    assert german(clock.messages[0][1]).startswith("Draußen ist es kühler (21,5 °C) als in")


def test_a_cooled_room_needs_no_room_from() -> None:
    clock = run(at(19)).until(at(21), alone(23.0))
    assert clock.texts() == [
        "The outdoor sensor reads 18 °C, cooler than in Room A (23 °C). Switch the cooling off "
        "on the dashboard first, then open the windows. That saves electricity."
    ]
    assert german(clock.messages[0][1]) == (
        "Der Außenfühler zeigt 18 °C, das ist kühler als in Room A (23 °C). Schalte zuerst die "
        "Kühlung im Dashboard aus und öffne dann die Fenster. Das spart Strom."
    )


@pytest.mark.parametrize("language", ["en", "de"])
@pytest.mark.parametrize(("temperature", "told"), [(21.9, False), (22.0, True), (22.1, True)])
def test_a_cooled_room_counts_from_22_degrees(
    language: str, temperature: float, told: bool
) -> None:
    clock = run(at(19)).until(at(21), alone(temperature))
    assert bool(clock.messages) is told
    if told:
        said = clock.messages[0][1].message.in_(language)  # type: ignore[union-attr]
        number = f"{temperature:g}".replace(".", "," if language == "de" else ".")
        assert f"Room A ({number} °C)" in said
    else:
        assert clock.module.last["evening"]["result"] == "no_room"


@pytest.mark.parametrize(("outdoor", "told"), [(20.9, True), (21.0, True), (21.1, False)])
def test_outside_must_be_cooler_than_the_cooled_room(outdoor: float, told: bool) -> None:
    clock = run(at(19)).until(at(21), alone(23.0, outdoor))
    assert bool(clock.messages) is told
    if not told:
        assert clock.module.last["evening"]["result"] == "cooling"


def test_other_warm_rooms_still_need_room_from() -> None:
    rooms = (room("b", 24.9), room("d", 25.0))
    clock = run(at(19)).until(at(21), with_units(cooled(23.0), rooms=rooms, sensor=18.0))
    assert "than in Room D (25 °C) and Room C (23 °C). Switch" in clock.texts()[0]


def test_a_cooled_room_is_named_once_and_despite_the_window_at_the_hose() -> None:
    hose = (room("a", 26.4, open="contact", cooling=True), room("b", 25.2, open="contact"))
    clock = run(at(19)).until(at(19, 20), with_units(cooled(26.4, "a"), rooms=hose))
    assert "than in Room A (26.4 °C). Switch" in clock.texts()[0]
    other_id = Unit("cooled", "Room A", 26.4, True)
    again = run(at(19)).until(at(19, 20), with_units(other_id, rooms=(room("a", 26.4),)))
    assert "than in Room A (26.4 °C). Switch" in again.texts()[0]


@pytest.mark.parametrize("fields", [{"weather": 22.1}, {"sensor": None, "weather": None}])
def test_both_sources_must_be_cooler_than_the_cooled_room(fields: dict[str, Any]) -> None:
    clock = run(at(19), weather="weather.x").until(at(21), with_units(**fields))
    assert clock.messages == []


def test_a_cooled_room_without_a_temperature_keeps_the_hint_silent() -> None:
    clock = run(at(19)).until(at(21), with_units(cooled(None)))
    assert clock.messages == []


def test_every_cooled_room_must_be_warmer_and_a_unit_that_did_not_cool_does_not_count() -> None:
    both = run(at(19)).until(at(21), with_units(cooled(), cooled(22.0, "d")))
    assert both.messages == [], "one cooled room is cooler than the air outside would make it"
    idle = run(at(19)).until(at(21), with_units(cooled(), cooled(22.0, "d", cooling=False)))
    assert idle.texts() == [NIGHT_AIR]
    two = run(at(19)).until(at(21), with_units(cooled(), cooled(25.0, "d")))
    assert "Room D (25 °C) and Room C (24 °C). Switch" in two.texts()[0]
    assert len(two.messages) == 1, "one message for several units"


def test_the_cooled_rooms_comparison_holds_15_minutes_unbroken() -> None:
    clock = run(at(19))
    clock.until(at(19, 13), with_units())
    clock.step(with_units(cooled(23.0)))
    clock.now += MIN
    broken = clock.now
    clock.until(at(19, 40), with_units())
    assert clock.times() == [broken + 15 * MIN]


@pytest.mark.parametrize(("minutes", "night_air"), [(14, True), (15, False), (16, False)])
def test_a_unit_that_rests_counts_for_30_minutes(minutes: int, night_air: bool) -> None:
    clock = run(at(18, 30)).until(at(18, 40), with_units(sensor=25.0))
    stopped = clock.now
    clock.until(stopped + (minutes - 1) * MIN, with_units(cooled(cooling=False), sensor=25.0))
    assert clock.messages == []
    clock.until(stopped + 60 * MIN, with_units(cooled(cooling=False)))
    assert clock.times() == [stopped + (minutes + 15) * MIN]
    assert ("Switch the cooling off on the dashboard first" in clock.texts()[0]) is night_air


def test_a_restart_keeps_which_unit_rests() -> None:
    first = run(at(18, 30)).until(at(18, 40), with_units(sensor=25.0))
    restarted = run(at(18, 41))
    restarted.module.restore(first.module.to_dict(), at(18, 41))
    restarted.until(at(19, 30), with_units(cooled(cooling=False)))
    assert restarted.times() == [at(18, 56)]
    assert restarted.texts() == [NIGHT_AIR]


@pytest.mark.parametrize(("minutes", "told"), [(29, False), (31, True)])
def test_a_unit_switched_off_before_the_hint_leaves_the_plain_one(minutes: int, told: bool) -> None:
    clock = run(at(18, 30)).until(at(18, 40), with_units(cooled(22.0)))
    assert clock.messages == []
    stopped = clock.now
    clock.until(stopped + minutes * MIN, with_units(cooled(22.0, cooling=False, on=False)))
    assert bool(clock.messages) is told
    if told:
        assert clock.texts()[0].endswith("Open the windows to let the warmth out.")


def test_the_night_air_hint_stays_while_the_unit_stops_and_starts() -> None:
    clock = run(at(19)).until(at(19, 20), with_units())
    clock.until(at(19, 30), with_units(cooled(cooling=False)))
    clock.until(at(23), with_units())
    assert len(clock.messages) == 1, "one a day"
    assert clock.cleared == []


def test_the_night_air_hint_stays_after_a_restart_too() -> None:
    first = run(at(19)).until(at(19, 20), with_units())
    restarted = run(at(19, 21))
    restarted.module.restore(first.module.to_dict(), at(19, 21))
    restarted.until(at(21), with_units())
    assert restarted.messages == []
    assert restarted.cleared == []


def test_the_night_air_hint_goes_when_it_is_warmer_outside_or_a_storm_comes() -> None:
    warmer = run(at(19)).until(at(19, 20), alone(23.0))
    warmer.until(at(20), alone(23.0, 23.1))
    assert [key for _, key in warmer.cleared] == [HINTS]
    storm = run(at(19)).until(at(19, 20), with_units())
    storm.until(at(19, 22), with_units(warning=True))
    assert [key for _, key in storm.cleared] == [HINTS]


def test_a_cooling_unit_still_takes_back_the_plain_hint() -> None:
    clock = run(at(19)).until(at(19, 20), inputs())
    clock.until(at(21), with_units())
    assert [key for _, key in clock.cleared] == [HINTS]
    assert len(clock.messages) == 1, "and no second message that day"


# Outdoor 21.5 °C: 70 % is a dew point of 15.9 °C, 72 % of 16.3 °C.
@pytest.mark.parametrize(("humidity", "told"), [(70.0, True), (72.0, False), (95.0, False)])
def test_humid_air_outside_keeps_it_silent(humidity: float, told: bool) -> None:
    clock = run(at(19)).until(at(21), with_units(humidity=humidity))
    assert bool(clock.messages) is told
    if not told:
        assert clock.module.last["evening"]["result"] == "humid_outside"


@pytest.mark.parametrize(("dew", "told"), [(15.99, True), (16.0, False), (16.01, False)])
def test_the_limit_of_the_humidity(monkeypatch: pytest.MonkeyPatch, dew: float, told: bool) -> None:
    monkeypatch.setattr(summer_hints, "outdoor_dew_point", lambda *_: dew)
    clock = run(at(19)).until(at(21), with_units())
    assert bool(clock.messages) is told


def test_humidity_does_not_touch_the_plain_hint() -> None:
    clock = run(at(19)).until(at(19, 20), inputs(humidity=95.0))
    assert len(clock.messages) == 1
    assert NOT_KNOWN not in clock.texts()[0]


@pytest.mark.parametrize("fields", [{"humidity": None}, {"sensor": None, "weather": 21.5}])
def test_without_a_humidity_or_the_sensor_it_says_that_it_is_not_known(
    fields: dict[str, Any],
) -> None:
    clock = run(at(19), weather="weather.x").until(at(19, 20), with_units(**fields))
    assert clock.texts()[0].endswith("That saves electricity." + NOT_KNOWN)
    assert german(clock.messages[0][1]).endswith(
        "Das spart Strom. Wie feucht es draußen ist, ist nicht bekannt."
    )


@pytest.mark.parametrize(
    "fields",
    [
        {"warm_day": False},
        {"home": False},
        {"holiday": True},
        {"warning": True},
        {"cold": True},
    ],
)
def test_what_holds_the_evening_hint_holds_this_one(fields: dict[str, Any]) -> None:
    clock = run(at(19)).until(at(21), with_units(**fields))
    assert clock.messages == []


@pytest.mark.parametrize("moment", [at(17, 30), at(22, 31)])
def test_it_keeps_the_evenings_hours(moment: datetime) -> None:
    clock = run(moment).until(moment + 25 * MIN, with_units())
    assert clock.messages == []


def test_switched_off_no_night_air_hint() -> None:
    clock = run(at(19))
    clock.module.turn(False)
    clock.until(at(21), with_units())
    assert clock.messages == []


def test_a_unit_switched_off_as_it_gets_cool_leaves_the_plain_hint_after_30_minutes() -> None:
    clock = run(at(18, 30)).until(at(18, 40), with_units(sensor=25.0))
    off = clock.now
    clock.until(off + 29 * MIN, with_units(cooled(cooling=False, on=False)))
    assert clock.messages == []
    clock.until(off + 31 * MIN, with_units(cooled(cooling=False, on=False)))
    assert clock.times() == [off + 30 * MIN]
    assert clock.texts()[0].endswith("Open the windows to let the warmth out.")


# Outdoor 21.5 °C: 72 % is a dew point of 16.3 °C.
@pytest.mark.parametrize(("day", "told"), [(12, False), (13, True)])
def test_after_a_unit_cooled_that_day_humid_air_holds_the_plain_hint_too(
    day: int, told: bool
) -> None:
    off = with_units(cooled(cooling=False, on=False), sensor=28.0)
    clock = run(at(15)).until(at(15, 10), with_units(sensor=28.0)).until(at(15, 20), off)
    clock.now = at(19, day=day)
    clock.until(at(21, day=day), with_units(cooled(cooling=False, on=False), humidity=72.0))
    assert bool(clock.messages) is told


def test_after_a_unit_cooled_that_day_dry_air_brings_the_plain_hint() -> None:
    clock = run(at(15)).until(at(15, 10), with_units(sensor=28.0))
    clock.now = at(19)
    clock.until(at(21), with_units(cooled(cooling=False, on=False), humidity=60.0))
    assert clock.texts()[0].endswith("Open the windows to let the warmth out.")


def test_a_sent_hint_stays_when_the_air_turns_humid() -> None:
    clock = run(at(19)).until(at(19, 20), with_units())
    clock.until(at(21), with_units(humidity=95.0))
    assert len(clock.messages) == 1
    assert clock.cleared == []


def test_the_night_air_hint_goes_by_the_units_own_temperature() -> None:
    clock = run(at(19)).until(at(19, 20), with_units(cooled(23.0), rooms=(), sensor=18.0))
    assert len(clock.messages) == 1
    clock.until(at(20), with_units(cooled(23.0), rooms=(), sensor=23.1))
    assert [key for _, key in clock.cleared] == [HINTS]


@pytest.mark.parametrize("unit_temperature", [None, 23.0])
def test_a_unit_that_loses_its_temperature_leaves_the_rooms_own_to_take_the_hint_back(
    unit_temperature: float | None,
) -> None:
    clock = run(at(19)).until(at(19, 20), alone(23.0))
    later = with_units(cooled(unit_temperature, "a"), rooms=(room("a", 23.0),), sensor=26.0)
    clock.until(at(19, 35), later)
    assert clock.cleared == []
    clock.until(at(19, 37), later)
    assert clock.cleared == [(at(19, 36), HINTS)]


def test_a_unit_the_hint_does_not_name_takes_no_heating_rooms_reading_away() -> None:
    resting = Unit("other", "Room A", 27.0, False)
    units = (cooled(27.0), resting)
    rooms = (room("a", 25.2),)
    clock = run(at(19)).until(at(19, 20), with_units(*units, rooms=rooms))
    assert "Room A (25.2 °C)" in clock.texts()[0]
    clock.until(at(20), with_units(*units, rooms=rooms, sensor=26.0))
    assert [key for _, key in clock.cleared] == [HINTS]


def test_a_cooled_room_goes_by_its_unit_not_by_its_heating_rooms_other_reading() -> None:
    unit = Unit("cooled", "Room A", 24.0, True)
    clock = run(at(19)).until(at(19, 20), with_units(unit, rooms=(room("a", 22.0),), sensor=18.0))
    assert clock.module.evening_rooms == ("cooled", "room_a")
    clock.until(at(20), with_units(unit, rooms=(room("a", 22.0),), sensor=23.0))
    assert clock.cleared == [], "warmer than the heating sensor, not than the cooled room"


def test_a_cooled_room_beyond_the_five_named_still_reaches_the_morning_hint() -> None:
    unit = Unit("cooled", "Room Z", 24.0, True)
    rooms = (*(room(name, 27.0) for name in "abcde"), room("z", 24.0))
    clock = run(at(19)).until(at(19, 20), with_units(unit, rooms=rooms, sensor=18.0))
    assert "Room Z (24" not in clock.texts()[0]
    assert "room_z" in clock.module.evening_rooms


def test_the_next_evenings_plain_hint_goes_again_when_a_unit_cools() -> None:
    clock = run(at(19)).until(at(19, 20), with_units())
    clock.until(at(19, 21), inputs())
    clock.now = at(19, day=13)
    clock.until(at(19, 20, day=13), inputs())
    assert len(clock.messages) == 2
    clock.until(at(19, 30, day=13), with_units())
    assert clock.cleared[-1][0] == at(19, 21, day=13)


def test_the_morning_hint_finds_the_cooled_room_under_its_heating_id() -> None:
    unit = Unit("cooled", "Room A", 26.4, True)
    clock = run(at(19)).until(at(19, 20), with_units(unit, rooms=(room("a", 26.4),)))
    assert clock.module.evening_rooms == ("cooled", "room_a")
    clock.now = at(8, day=13)
    clock.until(at(9, day=13), inputs(27.0, (room("a", 24.0),)))
    assert "Perhaps still open: Room A." in clock.texts()[-1]


# --- E4: the morning hint --------------------------------------------------------------------


def morning_rooms(**a: Any) -> tuple[Room, ...]:
    return (
        room("a", 24.1, **({"open": "contact"} | a)),
        room("b", 24.5, open="guess"),
    )


def test_the_morning_hint_states_contacts_and_calls_the_rest_perhaps() -> None:
    clock = run(at(8)).until(at(8, 30), inputs(24.6, morning_rooms()))
    assert clock.times() == [at(8, 15)]
    assert clock.texts() == [
        "The outdoor sensor reads 24.6 °C, now warmer than in Room A (24.1 °C). "
        "Close the windows: Room A. Perhaps still open: Room B."
    ]
    assert german(clock.messages[0][1]) == (
        "Der Außenfühler zeigt 24,6 °C, das ist jetzt wärmer als in Room A (24,1 °C). "
        "Schließe die Fenster: Room A. Vielleicht noch offen: Room B."
    )


@pytest.mark.parametrize("source", ["guess", "detection"])
def test_a_window_without_a_contact_is_never_stated_as_open(source: str) -> None:
    rooms = (room("a", 24.0, open=source),)
    clock = run(at(8)).until(at(8, 30), inputs(25.0, rooms))
    assert "Close the windows" not in clock.texts()[0]
    assert clock.texts()[0].endswith("Perhaps still open: Room A.")


def test_a_window_a_contact_says_is_closed_is_not_concerned() -> None:
    rooms = (room("a", 24.0, closed=True),)
    clock = run(at(8)).until(at(9), inputs(27.0, rooms))
    assert clock.messages == []


def test_a_room_named_the_evening_before_without_a_source_is_perhaps_open() -> None:
    clock = run(at(19, day=11)).until(at(19, 20, day=11), inputs())
    assert len(clock.messages) == 1
    clock.now = at(8)
    clock.until(at(8, 30), inputs(27.0, (room("a", 24.0), room("b", 24.5))))
    assert clock.texts()[-1] == (
        "The outdoor sensor reads 27 °C, now warmer than in Room A (24 °C). "
        "Perhaps still open: Room A and Room B."
    )


def test_a_room_named_two_evenings_ago_is_not_concerned() -> None:
    clock = run(at(19, day=10)).until(at(19, 20, day=10), inputs())
    clock.now = at(8, day=12)
    clock.until(at(9, day=12), inputs(27.0, (room("a", 24.0),)))
    assert len(clock.messages) == 1, "only the evening hint of the 10th"


@pytest.mark.parametrize(("temperature", "told"), [(21.9, False), (22.0, True)])
def test_below_22_degrees_the_warmth_is_welcome(temperature: float, told: bool) -> None:
    rooms = (room("a", temperature, open="contact"),)
    clock = run(at(8)).until(at(9), inputs(26.0, rooms))
    assert bool(clock.messages) is told


def test_it_must_be_warmer_outside_than_the_coolest_concerned_room() -> None:
    rooms = morning_rooms()
    for outdoor, told in ((24.1, False), (24.2, True)):
        clock = run(at(8)).until(at(9), inputs(outdoor, rooms))
        assert bool(clock.messages) is told, outdoor


def test_both_sources_must_be_warmer() -> None:
    clock = run(at(8)).until(at(9), inputs(27.0, morning_rooms(), weather=23.0))
    assert clock.messages == []


def test_a_room_whose_unit_cools_is_left_out() -> None:
    rooms = morning_rooms(cooling=True)
    clock = run(at(8)).until(at(9), inputs(27.0, rooms))
    assert "Room A" not in clock.texts()[0]


def test_the_morning_hint_waits_an_hour_after_airing() -> None:
    clock = run(at(8)).until(at(9, 30), inputs(27.0, morning_rooms(), airing_sent=at(8, 5)))
    assert clock.times() == [at(9, 5)]


def test_the_morning_hint_says_the_airing_reminder_is_not_to_judge() -> None:
    clock = run(at(8))
    clock.until(at(8, 14), inputs(27.0, morning_rooms()))
    assert clock.outcome.warm_outside is False
    clock.until(at(8, 20), inputs(27.0, morning_rooms()))
    assert clock.outcome.warm_outside is True


# --- E15: the evening hint goes ---------------------------------------------------------------


def test_the_evening_hint_is_removed_once_it_is_warmer_outside() -> None:
    clock = run(at(19)).until(at(19, 20), inputs())
    clock.until(at(20), inputs(25.3, (room("a", 26.4), room("b", 25.2))))
    assert [key for _, key in clock.cleared] == [HINTS]
    assert clock.cleared[0][0] == at(19, 36), "the same 15 minutes as for a hint"


def test_the_evening_hint_is_removed_at_the_end_of_the_next_morning_at_the_latest() -> None:
    clock = run(at(19)).until(at(19, 20), inputs())
    clock.until(at(12, 30, day=13), inputs(15.0))
    assert clock.cleared == [(at(12, 0, day=13), HINTS)]


def test_a_morning_hint_replaces_the_evening_hint_and_nothing_is_removed() -> None:
    clock = run(at(19, day=11)).until(at(19, 20, day=11), inputs())
    clock.now = at(8)
    clock.until(at(13), inputs(27.0, (room("a", 24.0),)))
    assert clock.cleared == []


# --- E11, E14 ---------------------------------------------------------------------------------


def test_one_message_of_each_kind_a_day() -> None:
    clock = run(at(19))
    clock.until(at(19, 20), inputs()).until(at(19, 40), inputs(30.0))
    clock.until(at(22), inputs())
    assert len(clock.messages) == 1
    clock.now = at(19, day=13)
    clock.until(at(19, 20, day=13), inputs())
    assert len(clock.messages) == 2


@pytest.mark.parametrize("day", [28, 31])  # 2027-03-28 and 2027-10-31: the clock changes
def test_the_days_of_the_clock_change_send_once(day: int) -> None:
    month = 3 if day == 28 else 10
    clock = run(at(1, day=day, month=month))
    clock.until(at(23, day=day, month=month), inputs())
    assert len(clock.messages) == 1


@pytest.mark.parametrize("moment", [at(18, 5), at(18, 30), at(23)])
def test_a_restart_before_during_and_after_the_hint_sends_exactly_one(moment: datetime) -> None:
    first = run(at(18)).until(moment, inputs())
    restarted = run(moment + MIN)
    restarted.module.restore(first.module.to_dict(), moment + MIN)
    restarted.until(at(23, 30), inputs())
    assert len(first.messages) + len(restarted.messages) == 1


def test_a_restart_begins_the_15_minutes_anew() -> None:
    first = run(at(18, 0)).until(at(18, 10), inputs())
    restarted = run(at(18, 11))
    restarted.module.restore(first.module.to_dict(), at(18, 11))
    restarted.until(at(19), inputs())
    assert restarted.times() == [at(18, 26)]


def test_a_stored_date_ahead_of_the_clock_counts_as_today() -> None:
    module = hints()
    module.restore({"evening_sent": "2028-01-01"}, at(12))
    clock = Run(module, at(19)).until(at(20), inputs())
    assert clock.messages == [], "no second one today"
    clock.now = at(19, day=13)
    clock.until(at(20, day=13), inputs())
    assert len(clock.messages) == 1, "and the next day is not held back"


@pytest.mark.parametrize(
    "stored",
    [None, [], {"switch": 1, "damp": {"a": "x"}, "pending": 5, "cooled_at": "x", "last": 3}],
)
def test_a_damaged_state_is_left_out_value_by_value(stored: object) -> None:
    module = hints()
    module.restore(stored, at(12))
    assert module.switch_on
    assert module.damp == {}
    assert module.cooled_at is None


def test_switched_off_nothing_is_sent() -> None:
    clock = run(at(19))
    clock.module.turn(False)
    clock.until(at(22), inputs())
    assert clock.messages == []


# --- E8, E9: the basement ---------------------------------------------------------------------

# Dew points by the guard's formula (mould.dew_point): 17 °C/70 % inside is 11.5 °C.


@pytest.mark.parametrize(
    ("outdoor", "humidity", "why", "damp"),
    [
        (28.0, 60.0, "damper", True),  # dew point 19.6 against 11.5
        (12.0, 100.0, None, True),  # 12.0: between room + 1.0 and the wall's 15.0, above room
        (30.0, 20.0, None, False),  # a dry hot day: 4.6, far below
        (16.0, 90.0, "wall", True),  # 14.4: below room + 1.0 = 12.5? no, above it
    ],
)
def test_airing_brings_damp_in(
    outdoor: float, humidity: float, why: str | None, damp: bool
) -> None:
    judged = judge_damp(None, 17.0, 70.0, outdoor, humidity, 2.0)
    assert judged is not None
    assert judged.damp is damp
    if outdoor == 16.0:
        assert judged.why == "damper"


def test_only_the_wall_decides_when_the_air_outside_is_hardly_damper() -> None:
    # 20 °C and 90 % inside: dew point 18.3; the wall at 18.0; outside at 19.0 is not yet damper.
    judged = judge_damp(None, 20.0, 90.0, 19.0, 100.0, 2.0)
    assert judged is not None
    assert judged.damp
    assert judged.why == "wall"


def test_both_limits_and_the_way_back() -> None:
    # 20 °C and 50 %: dew point 9.3; damper from 10.3, the wall at 18.
    def judged(previous: bool | None, outdoor_dew: float) -> bool:
        result = judge_damp(previous, 20.0, 50.0, outdoor_dew, 100.0, 2.0)
        assert result is not None
        return result.damp

    assert judged(False, 10.4) is True
    assert judged(False, 10.2) is False, "between the limits the last state holds"
    assert judged(True, 10.2) is True
    assert judged(True, 9.2) is False, "at or below the room's own dew point"
    assert judged(None, 10.0) is True, "with none stored it is on"


def test_air_drier_than_the_rooms_takes_damp_with_it_however_cold_the_walls() -> None:
    # 17 °C and 92 % inside: dew point 15.7, the wall assumed at 15.0; outside 15.3.
    for previous in (None, True, False):
        judged = judge_damp(previous, 17.0, 92.0, 15.3, 100.0, 2.0)
        assert judged is not None
        assert not judged.damp


def test_a_hot_day_does_not_make_the_wall_warmer_than_the_room() -> None:
    # 17 °C inside, 30 °C outside: the wall stays at 15 °C, so a dew point of 15.9 settles there.
    judged = judge_damp(False, 17.0, 90.0, 30.0, 42.6, 2.0)
    assert judged is not None
    assert judged.damp
    assert judged.why == "wall"
    assert judged.outdoor >= 15.0 > judged.outdoor - 1.0


@pytest.mark.parametrize(
    "missing",
    [
        (None, 70.0, 28.0, 60.0),
        (17.0, None, 28.0, 60.0),
        (17.0, 70.0, None, 60.0),
        (17.0, 70.0, 28.0, None),
        (17.0, 0.0, 28.0, 60.0),
        (17.0, 70.0, 99.0, 60.0),
    ],
)
def test_a_missing_reading_is_not_known(missing: tuple[Any, ...]) -> None:
    assert judge_damp(True, *missing, 2.0) is None


# --- E10: the basement's messages ---------------------------------------------------------------

CELLAR_DRY = DampRoom("cellar", "Cellar", 17.0, 70.0)  # dew point 11.5, wall 15


def damp_inputs(dry: bool = False, **fields: Any) -> Inputs:
    cellar = fields.pop("cellar", CELLAR_DRY)
    sensor, humidity = (20.0, 30.0) if dry else (28.0, 60.0)
    return Inputs(sensor=sensor, humidity=humidity, damp=(cellar,), **fields)


def test_the_change_to_damp_is_told_once_with_both_dew_points() -> None:
    clock = run(at(9)).until(at(9, 5), damp_inputs(dry=True))
    clock.until(at(10), damp_inputs())
    assert clock.texts() == [
        "Better not air Cellar for now: the air outside is damper (dew point 19.5 °C) than the "
        "air in it (11.5 °C). The dashboard shows when airing does no harm again."
    ]
    assert clock.messages[0][1].key == "damp_cellar"
    assert "Cellar: Jetzt lieber nicht lüften." in german(clock.messages[0][1])


def test_damp_from_the_start_is_no_change() -> None:
    clock = run(at(9)).until(at(10), damp_inputs())
    assert clock.messages == []


def test_a_change_at_night_is_told_at_7_if_it_still_holds() -> None:
    clock = run(at(21, 30)).until(at(21, 40), damp_inputs(dry=True))
    clock.until(at(7, 30, day=13), damp_inputs())
    assert clock.times() == [at(7, 0, day=13)]
    gone = run(at(21, 30)).until(at(21, 40), damp_inputs(dry=True))
    gone.until(at(3, day=13), damp_inputs()).until(at(8, day=13), damp_inputs(dry=True))
    assert gone.messages == []


@pytest.mark.parametrize("hour", [6, 21])
def test_no_damp_message_outside_7_to_21(hour: int) -> None:
    start = at(hour, 1 if hour == 21 else 30)
    clock = run(start).until(start + 5 * MIN, damp_inputs(dry=True))
    clock.until(start + 20 * MIN, damp_inputs())
    assert clock.messages == []


def test_the_change_is_told_at_most_once_in_seven_days() -> None:
    clock = run(at(9, day=1))
    for day in (1, 2, 8, 9):
        clock.now = at(9, day=day)
        clock.until(at(9, 2, day=day), damp_inputs(dry=True))
        clock.until(at(9, 10, day=day), damp_inputs())
    assert [moment.day for moment in clock.times()] == [1, 8]


def test_an_open_window_is_told_once_a_day_and_stated_only_from_a_contact() -> None:
    contact = replace(CELLAR_DRY, open="contact")
    clock = run(at(9)).until(at(12), damp_inputs(cellar=contact))
    assert clock.texts() == [
        "A window in Cellar is open and airing brings damp in: the air outside is damper (dew "
        "point 19.5 °C) than the air in it (11.5 °C). Close the window."
    ]
    maybe = run(at(9)).until(at(12), damp_inputs(cellar=replace(CELLAR_DRY, open="guess")))
    assert "may be open" in maybe.texts()[0]
    assert "is open" not in maybe.texts()[0].replace("if it is open", "")
    assert "Vielleicht ist ein Fenster offen" in german(maybe.messages[0][1])


def test_where_only_the_wall_decides_the_air_outside_is_not_called_damper() -> None:
    cellar = DampRoom("cellar", "Cellar", 20.0, 90.0, open="contact")
    clock = run(at(9)).until(at(9, 2), Inputs(sensor=19.0, humidity=100.0, damp=(cellar,)))
    assert "probably settle on the walls" in clock.texts()[0]
    assert "damper" not in clock.texts()[0]


def test_both_at_once_send_only_the_open_window_and_it_counts_as_both() -> None:
    clock = run(at(9)).until(at(9, 5), damp_inputs(dry=True))
    clock.until(at(10), damp_inputs(cellar=replace(CELLAR_DRY, open="contact")))
    assert len(clock.messages) == 1
    assert "A window in Cellar is open" in clock.texts()[0]
    clock.until(at(10, 10), damp_inputs())
    assert len(clock.messages) == 1
    assert clock.module.damp_sent
    assert clock.module.window_sent


def test_nobody_home_a_holiday_or_the_switch_send_no_damp_message() -> None:
    for fields in ({"home": False}, {"holiday": True}):
        clock = run(at(9)).until(at(9, 5), damp_inputs(dry=True))
        clock.until(at(10), damp_inputs(**fields))
        assert clock.messages == [], fields
        clock.until(at(10, 2), damp_inputs())
        assert len(clock.messages) == 1, "told at the first arrival"
    off = run(at(9)).until(at(9, 5), damp_inputs(dry=True))
    off.module.turn(False)
    off.until(at(10), damp_inputs())
    assert off.messages == []
    assert off.module.now_damp == {"cellar": True}


def test_nothing_is_told_when_it_ends_and_nothing_without_a_reading() -> None:
    clock = run(at(9)).until(at(9, 5), damp_inputs()).until(at(10), damp_inputs(dry=True))
    assert clock.messages == []
    silent = run(at(9)).until(at(9, 5), damp_inputs(dry=True))
    silent.until(at(10), replace(damp_inputs(), humidity=None))
    assert silent.messages == []
    assert silent.module.now_damp == {}
    assert silent.module.damp == {"cellar": False}, "the last state is kept"


def test_a_restart_after_the_damp_message_sends_no_second_one() -> None:
    first = run(at(9)).until(at(9, 5), damp_inputs(dry=True)).until(at(9, 10), damp_inputs())
    restarted = run(at(9, 11))
    restarted.module.restore(first.module.to_dict(), at(9, 11))
    restarted.until(at(12), damp_inputs())
    assert len(first.messages) == 1
    assert restarted.messages == []


# --- E15: a message that is no longer true goes ------------------------------------------------


def told_damp(cellar: DampRoom = CELLAR_DRY) -> Run:
    clock = run(at(9)).until(at(9, 5), damp_inputs(dry=True))
    return clock.until(at(9, 10), damp_inputs(cellar=cellar))


def cellar_window(window: str | None) -> DampRoom:
    return replace(CELLAR_DRY, open=window, watched=True)


@pytest.mark.parametrize("window", [None, "contact"])
def test_the_damp_message_goes_when_airing_does_no_harm_again(window: str | None) -> None:
    clock = told_damp(cellar_window(window))
    clock.until(at(9, 30), damp_inputs(dry=True, cellar=cellar_window(window)))
    assert [key for _, key in clock.cleared] == ["damp_cellar"]


def test_the_message_of_an_open_window_goes_when_it_is_closed() -> None:
    clock = told_damp(cellar_window("contact"))
    silent = replace(CELLAR_DRY, watched=False)
    clock.until(at(9, 20), damp_inputs(cellar=silent))
    assert clock.cleared == [], "no source says anything of the window"
    clock.until(at(9, 30), damp_inputs(cellar=cellar_window(None)))
    assert [key for _, key in clock.cleared] == ["damp_cellar"]


def test_the_message_of_the_change_stays_while_it_is_damp() -> None:
    clock = told_damp(cellar_window(None))
    clock.until(at(20), damp_inputs(cellar=cellar_window(None)))
    assert len(clock.messages) == 1
    assert clock.cleared == []


def test_a_message_that_stood_before_a_restart_still_goes() -> None:
    first = told_damp()
    restarted = run(at(9, 11))
    restarted.module.restore(first.module.to_dict(), at(9, 11))
    restarted.until(at(9, 30), damp_inputs(dry=True))
    assert [key for _, key in restarted.cleared] == ["damp_cellar"]


def test_a_room_that_loses_its_mark_loses_its_message() -> None:
    clock = told_damp()
    clock.module.configure(SummerHintsConfig(), set())
    clock.until(at(9, 20), Inputs(sensor=20.0))
    assert [key for _, key in clock.cleared] == ["damp_cellar"]


def test_the_damp_message_goes_only_after_15_minutes_of_no_harm() -> None:
    clock = told_damp(cellar_window(None))
    clock.until(at(9, 20), damp_inputs(dry=True, cellar=cellar_window(None)))
    clock.until(at(9, 40), damp_inputs(cellar=cellar_window(None)))
    assert clock.cleared == [], "damp again within the 15 minutes"
    start = clock.now
    clock.until(start + 20 * MIN, damp_inputs(dry=True, cellar=cellar_window(None)))
    assert clock.cleared == [(start + 15 * MIN, "damp_cellar")]


DEAD = Inputs(sensor=None, damp=(replace(CELLAR_DRY, temperature=None, humidity=None),))


@pytest.mark.parametrize(
    ("window", "end"), [("contact", at(0, 0, day=13)), (None, at(0, 0, day=19))]
)
def test_a_damp_rooms_message_ends_also_with_dead_sensors_and_after_a_restart(
    window: str | None, end: datetime
) -> None:
    """A window's message at the end of its day, the change's 7 days after it was sent."""
    first = told_damp(replace(CELLAR_DRY, open=window))
    assert len(first.messages) == 1
    for start in (first, restarted_at(first, at(9, 11))):
        module = start.module
        module.step(start.now, DEAD)
        deadlines = []
        moment = start.now
        while (moment := module.next_deadline(moment)) is not None and moment <= end:
            deadlines.append(moment)
        assert end in deadlines
        start.now = end - 2 * MIN
        start.until(end - MIN, DEAD)
        assert start.cleared == []
        start.until(end + MIN, DEAD)
        assert start.cleared == [(end, "damp_cellar")]


@pytest.mark.parametrize("field", ["damp_sent", "morning_sent", "cooled_at"])
def test_a_clock_back_while_running_clamps_every_stored_moment(field: str) -> None:
    module = hints()
    ahead = at(9).replace(year=2028)
    module.damp_sent = {"cellar": ahead.date()}
    module.morning_sent = ahead.date()
    module.cooled_at = ahead
    module.step(at(9), Inputs(sensor=20.0))
    expected = {
        "damp_sent": {"cellar": at(9).date()},
        "morning_sent": at(9).date(),
        "cooled_at": at(9),
    }
    assert getattr(module, field) == expected[field]


def told_morning(temperature: float = 24.0) -> Run:
    clock = run(at(8))
    return clock.until(at(8, 30), inputs(25.0, (room("a", temperature, open="contact"),)))


def test_the_morning_hint_goes_once_it_is_no_longer_warmer_outside_for_15_minutes() -> None:
    clock = told_morning()
    cooler = inputs(23.0, (room("a", 24.0, open="contact"),))
    clock.until(at(17, 0), inputs(29.0, (room("a", 24.0),)))
    assert clock.cleared == []
    clock.now = at(20)
    clock.until(at(20, 14), cooler)
    assert clock.cleared == []
    clock.until(at(20, 16), cooler)
    assert clock.cleared == [(at(20, 15), HINTS)]


def test_the_morning_hint_goes_at_the_latest_at_the_end_of_the_day() -> None:
    clock = told_morning()
    clock.now = at(23, 58)
    clock.until(at(0, 2, day=13), inputs(None, (room("a", None),)))
    assert clock.cleared == [(at(0, 0, day=13), HINTS)]


def test_after_a_restart_the_morning_hint_still_goes() -> None:
    first = told_morning()
    restarted = run(at(20))
    restarted.module.restore(first.module.to_dict(), at(20))
    restarted.until(at(20, 20), inputs(23.0, (room("a", 24.0),)))
    assert [key for _, key in restarted.cleared] == [HINTS]


def test_a_new_evening_hint_is_not_removed_as_the_morning_one() -> None:
    clock = told_morning()
    clock.module.morning_sent = at(8).date()
    clock.now = at(18)
    clock.until(at(23), inputs(21.0))
    assert len(clock.messages) == 2
    assert clock.cleared == []


def test_a_warmer_room_with_an_open_window_may_stay_open() -> None:
    rooms = (room("a", 22.1, open="contact"), room("b", 28.0, open="contact"))
    clock = run(at(8)).until(at(8, 30), inputs(22.5, rooms))
    assert clock.texts() == [
        "The outdoor sensor reads 22.5 °C, now warmer than in Room A (22.1 °C). Close the "
        "windows: Room A. Open windows in Room B can stay open until it is warmer outside than "
        "inside there."
    ]
    assert "Offene Fenster in Room B können offen bleiben" in german(clock.messages[0][1])


def test_the_morning_hint_is_not_lost_to_an_airing_late_in_the_morning() -> None:
    rooms = (room("a", 24.0, open="contact"),)
    clock = run(at(11, 5))
    clock.until(at(13), inputs(27.0, rooms, airing_sent=at(11, 5)))
    assert clock.times() == [at(12, 5)]
    late = run(at(15)).until(at(17), inputs(27.0, rooms, airing_sent=at(15)))
    assert late.messages == [], "an airing after the morning does not move its end"


def test_a_clock_that_ran_ahead_holds_back_nothing_once_it_is_right_again() -> None:
    clock = run(at(19, day=12).replace(year=2028)).until(
        at(19, 30, day=12).replace(year=2028), inputs()
    )
    assert len(clock.messages) == 1
    clock.now = at(19, day=13)
    clock.until(at(19, 30, day=13), inputs())
    assert len(clock.messages) == 1, "counted as today's"
    clock.now = at(19, day=14)
    clock.until(at(19, 30, day=14), inputs())
    assert len(clock.messages) == 2


# --- E14: what a restart keeps ------------------------------------------------------------------


def restarted_at(first: Run, moment: datetime) -> Run:
    again = run(moment)
    again.module.restore(first.module.to_dict(), moment)
    return again


def test_a_restart_sends_the_open_window_no_second_time_that_day() -> None:
    first = told_damp(cellar_window("contact"))
    again = restarted_at(first, at(9, 11))
    again.until(at(12), damp_inputs(cellar=cellar_window("contact")))
    assert again.messages == []


def test_a_restart_keeps_a_change_to_damp_that_waits_for_7() -> None:
    first = run(at(21, 30)).until(at(21, 40), damp_inputs(dry=True))
    first.until(at(22), damp_inputs())
    again = restarted_at(first, at(22, 1))
    again.until(at(7, 30, day=13), damp_inputs())
    assert again.times() == [at(7, 0, day=13)]


def test_a_restart_keeps_that_the_evening_hint_stands() -> None:
    first = run(at(19)).until(at(19, 20), inputs())
    again = restarted_at(first, at(19, 21))
    again.until(at(19, 40), inputs(27.0))
    assert [key for _, key in again.cleared] == [HINTS]


def test_a_restart_overnight_keeps_the_rooms_of_the_evening_hint() -> None:
    first = run(at(19)).until(at(19, 20), inputs(rooms=(room("a", 26.4),)))
    again = restarted_at(first, at(8, day=13))
    again.until(at(8, 30, day=13), inputs(28.0, (room("a", 24.0),)))
    assert "Perhaps still open: Room A." in again.texts()[0]


def test_a_restart_keeps_when_a_unit_last_cooled() -> None:
    first = run(at(18)).until(at(18, 30), inputs(cooling=True))
    again = restarted_at(first, at(18, 31))
    again.until(at(19, 30), inputs())
    assert again.times() == [at(19, 0)]


def test_the_wall_alone_turns_damp_on_only_half_a_kelvin_above_the_room() -> None:
    def judged(outdoor_dew: float, previous: bool) -> bool:
        # 17 °C and 92 % inside: dew point 15.7, the wall assumed at 15.0.
        result = judge_damp(previous, 17.0, 92.0, outdoor_dew, 100.0, 2.0)
        assert result is not None
        return result.damp

    assert judged(16.3, False) is True
    assert judged(15.8, False) is False, "within 0.5 K the last state holds"
    assert judged(15.8, True) is True
    assert judged(15.6, True) is False, "no damper than the room's: no harm"


# --- a simulated week ----------------------------------------------------------------------------


def outdoor_at(day_type: str, moment: datetime) -> float:
    hour = moment.hour + moment.minute / 60
    night, noon = {"hot": (17.0, 31.0), "cool": (11.0, 17.0), "front": (13.0, 19.0)}[day_type]
    # Coolest at 05:00, warmest at 15:00.
    if 5 <= hour <= 15:
        return night + (noon - night) * (hour - 5) / 10
    return noon - (noon - night) * ((hour - 15) % 24) / 14


def week(days: list[str], room_temperature: float, means: list[float]) -> list[tuple[int, str]]:
    """The hints of a week, by day and kind; the day before the week is cool."""
    module = hints()
    told: list[tuple[int, str]] = []
    moment = at(0, day=5)
    while moment < at(0, day=5 + len(days)):
        index = moment.day - 5
        previous = means[index - 1] if index else 12.0
        rooms = (room("a", room_temperature),)
        given = inputs(outdoor_at(days[index], moment), rooms, warm_day=previous >= 18.0)
        for message in module.step(moment, given).messages:
            kind = "close" if "warmer" in str(message.message) else "open"
            told.append((index, kind))
        moment += 5 * MIN
    return told


def test_the_week_of_a_hot_spell_tells_on_the_days_worked_out_by_hand() -> None:
    days = ["cool", "hot", "hot", "hot", "hot", "hot", "front"]
    means = [13.0, 23.0, 23.0, 23.0, 23.0, 23.0, 15.0]
    # Open in the evenings after a warm day: days 2 to 6 (day 1 follows the cool day). Close in
    # the mornings after an evening hint of a warm day: days 3, 4 and 5 (on day 6 it never gets
    # warmer outside than the room's 26 °C).
    assert week(days, 26.0, means) == [
        (2, "open"),
        (3, "close"),
        (3, "open"),
        (4, "close"),
        (4, "open"),
        (5, "close"),
        (5, "open"),
        (6, "open"),
    ]


def test_a_week_of_winter_with_an_overheated_room_tells_nothing() -> None:
    assert week(["cool"] * 7, 28.0, [2.0] * 7) == []


def test_a_clock_set_back_begins_the_15_minutes_anew() -> None:
    clock = run(at(19))
    clock.step(inputs())
    clock.now = at(18)
    clock.until(at(18, 20), inputs())
    assert clock.times() == [at(18, 15)]


def test_between_the_limits_an_open_window_of_a_damp_room_is_not_told_of() -> None:
    def cellar(humidity: float, window: str | None) -> tuple[DampRoom, ...]:
        return (DampRoom("cellar", "Cellar", 17.0, humidity, open=window, heated=False),)

    clock = run(at(10))
    clock.step(inputs(16.0, rooms=(), damp=cellar(70.0, None), humidity=80.0))
    assert clock.module.damp == {"cellar": True}
    # Outside 11.8 °C dew point against 11.5 °C inside and 15 °C wall: neither limit.
    between = inputs(15.2, rooms=(), damp=cellar(70.0, "contact"), humidity=80.0)
    judged = judge_damp(True, 17.0, 70.0, 15.2, 80.0, 2.0)
    assert judged is not None
    assert (judged.why, judged.damp) == (None, True)
    clock.now = at(10, day=20)
    clock.until(at(10, 5, day=20), between)
    assert clock.messages == []


def test_a_switch_that_was_off_stays_off_after_a_restart() -> None:
    before = hints()
    before.turn(False)
    after = hints()
    after.restore(before.to_dict(), at(12))
    assert after.switch_on is False


@pytest.mark.parametrize("moment", [at(8, 5), at(8, 15), at(9)])
def test_a_restart_before_during_and_after_the_morning_hint_sends_exactly_one(
    moment: datetime,
) -> None:
    given = inputs(25.0, (room("a", 24.0, open="contact"),))
    first = run(at(8)).until(moment, given)
    again = restarted_at(first, moment + MIN)
    again.until(at(11), given)
    assert len(first.messages) + len(again.messages) == 1
