"""The two counters per room of concept section 15.7: degree-hours and hours with radiators
wanted on, hour by hour, across restarts (work package 28)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from cave_sim import season
from custom_components.cave_costs import counters
from custom_components.cave_costs.counters import Counters, Observed
from custom_components.cave_heating.logic import Reason

ROOM = "living_room"
T0 = datetime(2026, 1, 10, 10, 0, tzinfo=UTC)


def outdoor(value: float = 1.0, real: bool = False) -> counters.OutdoorSource:
    return lambda _instant: (value, real)


def comfort(target: float = 21.0) -> Observed:
    return Observed("comfort", target, 21.0, 17.0, 15.0)


def test_an_hour_counts_the_target_minus_the_outdoor_temperature_while_wanted_on() -> None:
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, comfort(), T0, outdoor())
    found.observe(
        ROOM, Observed("window", 21.0, 21.0, 17.0, 15.0), T0 + timedelta(minutes=30), outdoor()
    )
    found.observe(
        ROOM, Observed("eco", 17.0, 21.0, 17.0, 15.0), T0 + timedelta(minutes=45), outdoor()
    )
    found.advance(T0 + timedelta(hours=2), outdoor())
    first = found.hours[ROOM][counters.hour_key(T0)]
    # Half an hour at 21 - 1, a quarter at the window (nothing), a quarter at 17 - 1.
    assert first.degree_hours == pytest.approx(0.5 * 20 + 0.25 * 16)
    assert first.on == pytest.approx(0.75)
    assert first.seen == pytest.approx(1.0)
    assert first.reason_hours("comfort") == (pytest.approx(0.5), pytest.approx(21.0))
    assert first.reason_hours("window") == (0.0, None)
    second = found.hours[ROOM][counters.hour_key(T0) + 1]
    assert second.degree_hours == pytest.approx(16.0)
    assert found.degree_hours(ROOM) == pytest.approx(14.0 + 16.0)
    assert found.heating_hours(ROOM) == pytest.approx(1.75)


@pytest.mark.parametrize("reason", ["summer", "room_off", "window", None])
def test_radiators_off_count_nothing(reason: str | None) -> None:
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, Observed(reason, 21.0, 21.0, 17.0, 15.0), T0, outdoor())
    found.advance(T0 + timedelta(hours=3), outdoor())
    assert found.degree_hours(ROOM) == 0
    assert found.heating_hours(ROOM) == 0


@pytest.mark.parametrize(
    "reason",
    ["comfort", "preheat", "eco", "away", "boost", "override", "mould", "holiday", "warmup"],
)
def test_every_reason_that_wants_the_radiators_on_counts(reason: str) -> None:
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, Observed(reason, 20.0), T0, outdoor())
    found.advance(T0 + timedelta(hours=2), outdoor(5.0))
    assert found.degree_hours(ROOM) == pytest.approx(2 * (20.0 - 5.0))
    assert found.heating_hours(ROOM) == pytest.approx(2.0)


def test_a_pre_heat_counts_at_its_target_beside_the_comfort_period() -> None:
    """Concept section 5.9: half an hour of pre-heat at the comfort target before the comfort
    period counts as wanted on, at its target, under its own reason."""
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, Observed("eco", 17.0, 21.0, 17.0, 15.0), T0, outdoor())
    found.observe(
        ROOM, Observed("preheat", 21.0, 21.0, 17.0, 15.0), T0 + timedelta(minutes=30), outdoor()
    )
    found.observe(ROOM, comfort(), T0 + timedelta(hours=1), outdoor())
    found.advance(T0 + timedelta(hours=2), outdoor())
    first = found.hours[ROOM][counters.hour_key(T0)]
    assert first.on == pytest.approx(1.0)
    assert first.degree_hours == pytest.approx(0.5 * 16 + 0.5 * 20)
    assert first.reason_hours("preheat") == (pytest.approx(0.5), pytest.approx(21.0))
    assert found.heating_hours(ROOM) == pytest.approx(2.0)


def test_a_target_below_the_outdoor_temperature_counts_no_degree_hours_but_its_hours() -> None:
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, comfort(15.0), T0, outdoor(18.0))
    found.advance(T0 + timedelta(hours=1), outdoor(18.0))
    assert found.degree_hours(ROOM) == 0
    assert found.heating_hours(ROOM) == pytest.approx(1.0)


def test_the_outdoor_temperature_is_taken_per_hour_and_its_kind_is_kept() -> None:
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, comfort(), T0, outdoor())

    def by_hour(instant: datetime) -> tuple[float, bool]:
        return (0.0, True) if instant < T0 + timedelta(hours=1) else (5.0, False)

    found.advance(T0 + timedelta(hours=2), by_hour)
    first, second = (found.hours[ROOM][counters.hour_key(T0) + i] for i in (0, 1))
    assert (first.outdoor, first.real) == (0.0, 1.0)
    assert (second.outdoor, second.real) == (5.0, 0.0)
    assert found.degree_hours(ROOM) == pytest.approx(21 + 16)


def continuous(until: datetime) -> Counters:
    """Comfort from 10:00, eco from 13:00 (when ``until`` reaches it)."""
    found = Counters()
    found.start([ROOM], T0, outdoor())
    found.observe(ROOM, comfort(), T0, outdoor())
    eco_at = T0 + timedelta(hours=3)
    if until > eco_at:
        found.observe(ROOM, Observed("eco", 17.0, 21.0, 17.0, 15.0), eco_at, outdoor())
    found.advance(until, outdoor())
    return found


def test_a_restart_neither_loses_nor_double_counts_an_hour() -> None:
    """Stored at 11:20, Home Assistant down until 12:40, then on to 14:00: the same as without
    the restart, because the thermostats kept their target meanwhile."""
    end = T0 + timedelta(hours=4)
    expected = continuous(end)
    before = Counters()
    before.start([ROOM], T0, outdoor())
    before.observe(ROOM, comfort(), T0, outdoor())
    before.advance(T0 + timedelta(hours=1, minutes=20), outdoor())
    stored = json.loads(json.dumps(before.to_json()))
    after = Counters.from_json(stored)
    assert after.degree_hours(ROOM) == pytest.approx(before.degree_hours(ROOM))
    after.start([ROOM], T0 + timedelta(hours=2, minutes=40), outdoor())
    after.observe(ROOM, Observed("eco", 17.0, 21.0, 17.0, 15.0), T0 + timedelta(hours=3), outdoor())
    after.advance(end, outdoor())
    assert after.degree_hours(ROOM) == pytest.approx(expected.degree_hours(ROOM))
    assert after.heating_hours(ROOM) == pytest.approx(expected.heating_hours(ROOM))
    for key, record in expected.hours[ROOM].items():
        assert after.hours[ROOM][key].degree_hours == pytest.approx(record.degree_hours, abs=1e-3)
        assert after.hours[ROOM][key].seen == pytest.approx(record.seen, abs=1e-4)


def test_starting_again_at_the_moment_stored_adds_nothing() -> None:
    found = continuous(T0 + timedelta(hours=2))
    again = Counters.from_json(json.loads(json.dumps(found.to_json())))
    again.start([ROOM], T0 + timedelta(hours=2), outdoor())
    again.advance(T0 + timedelta(hours=2), outdoor())
    assert again.degree_hours(ROOM) == pytest.approx(found.degree_hours(ROOM))
    assert again.heating_hours(ROOM) == pytest.approx(found.heating_hours(ROOM))


def test_time_does_not_run_backwards() -> None:
    found = continuous(T0 + timedelta(hours=2))
    total = found.degree_hours(ROOM)
    found.advance(T0 + timedelta(hours=1), outdoor())
    assert found.degree_hours(ROOM) == total
    assert found.until == T0 + timedelta(hours=2)


def test_a_new_room_begins_when_it_is_first_started() -> None:
    found = continuous(T0 + timedelta(hours=2))
    found.start([ROOM, "bedroom"], T0 + timedelta(hours=2), outdoor())
    assert found.first("bedroom") is None
    found.observe("bedroom", comfort(), T0 + timedelta(hours=2), outdoor())
    found.advance(T0 + timedelta(hours=3), outdoor())
    assert found.first("bedroom") == T0 + timedelta(hours=2)
    assert found.degree_hours("bedroom") == pytest.approx(20.0)


def test_an_hour_is_stored_as_one_short_line_and_read_back_the_same() -> None:
    """The storage holds plain strings, about 60 bytes an hour, so that a room-year is well under
    a megabyte and Home Assistant can encode it away from the event loop."""
    found = continuous(T0 + timedelta(hours=5))
    stored = found.to_json()
    lines = list(stored["hours"][ROOM].values())
    assert all(isinstance(line, str) for line in lines)
    assert max(len(line) for line in lines) < 100
    again = Counters.from_json(json.loads(json.dumps(stored)))
    for key, record in found.hours[ROOM].items():
        assert again.hours[ROOM][key].encode() == record.encode()
        assert again.hours[ROOM][key].reason_hours("comfort") == pytest.approx(
            record.reason_hours("comfort")
        )
    # A closed hour is encoded once; the hour still running is encoded anew.
    first = stored["hours"][ROOM][str(counters.hour_key(T0))]
    assert found.to_json()["hours"][ROOM][str(counters.hour_key(T0))] is first


def test_every_reason_of_the_heating_is_counted_or_left_out_by_name() -> None:
    """A new reason with the radiators wanted on would else be missing from the what-if."""
    left_out = {Reason.SUMMER, Reason.ROOM_OFF, Reason.WINDOW}

    assert {reason.value for reason in set(Reason) - left_out} == counters.WANTED_ON


def test_the_simulators_season_counts_the_same_reasons() -> None:
    """The costs' tests take their seasons from it. It has no pre-heat, mould protection or
    holiday."""
    not_simulated = {"preheat", "mould", "holiday", "warmup"}
    assert counters.WANTED_ON - not_simulated == season.WANTED_ON
