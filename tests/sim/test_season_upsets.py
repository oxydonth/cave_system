"""What a real home adds to a simulated season and to invented homes (work package 89): the sun,
a building that is not the same every week and habits, all off unless asked for."""

from __future__ import annotations

from datetime import date

from cave_sim.season import DailyRoom, SeasonSpec, Upsets, daily_heat, simulate

START = date(2027, 1, 1)


def heat(upsets: Upsets) -> list[float]:
    return [hour.heat for hour in simulate(SeasonSpec(START, 14, upsets=upsets)).hours]


def test_a_season_is_as_before_unless_upsets_are_asked_for() -> None:
    plain = [hour.heat for hour in simulate(SeasonSpec(START, 14)).hours]
    assert heat(Upsets()) == plain
    assert heat(Upsets(seed=9)) == plain


def test_the_sun_saves_heat_and_the_weekly_ups_and_downs_move_it() -> None:
    plain = sum(heat(Upsets()))
    assert sum(heat(Upsets(sun=4.0))) < plain * 0.95
    for upsets in (Upsets(building=0.2), Upsets(habits=0.2), Upsets(daily=0.2)):
        assert heat(upsets) != heat(Upsets())
        assert heat(upsets) == heat(upsets)


def test_invented_homes_follow_the_weather_and_save_from_the_change_on() -> None:
    rooms = [DailyRoom("living_room", loss=2.0, sun=1.0), DailyRoom("kitchen", sun=0.0)]
    outdoor = [0.0, 10.0, 20.0, 0.0]
    quiet = daily_heat(rooms, outdoor, Upsets())
    assert quiet == {"living_room": [36.0, 16.0, 0.0, 36.0], "kitchen": [18.0, 8.0, 0.0, 18.0]}
    saved = daily_heat(rooms, outdoor, Upsets(), less={"kitchen": (3, 0.5)})
    assert saved["kitchen"] == [18.0, 8.0, 0.0, 9.0]
    assert saved["living_room"] == quiet["living_room"]
    sunny = daily_heat(rooms, outdoor, Upsets(sun=4.0))
    assert sum(sunny["living_room"]) < sum(quiet["living_room"])
    assert sunny["kitchen"] == quiet["kitchen"]
