"""Unit tests of mould.py and of row 4a of the decision table: rules M1 to M12 of concept
section 5.12.

The physics against published values: the dew point against the table of DIN 4108 and the
surface humidity at DIN 4108-2's design point. The guard with simulated time: the levels with
their hysteresis, the notification after ``high_for`` and its end, readings that go missing, the
protection from ``high_for`` of high until low, and what a restart and a reload keep. No Home
Assistant.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.cave_heating.logic import (
    RESTORED_TOLERANCE,
    Boost,
    HolidayTarget,
    HomeMode,
    Override,
    Preset,
    Reason,
    RoomMode,
    RoomState,
    decide,
    mould_row,
)
from custom_components.cave_heating.mould import (
    DWD_MEANS_1991_2020,
    Level,
    MouldConfig,
    MouldGuard,
    Risk,
    assess,
    assumed_outdoor,
    dew_point,
    level_of,
    saturation_pressure,
    surface_humidity,
    surface_temperature,
)
from custom_components.cave_heating.window_reminder import Button, Message
from tools.render_dashboard import DASHBOARD_URL, parse_home, room_path

T0 = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
HOLD = timedelta(hours=3)
TITLE = "Mould risk"
KEY = "mould_bedroom"

# --- The physics (M4) -------------------------------------------------------------------------

# The dew point in °C by air temperature (rows) and relative humidity (columns), "DIN 4108
# Tabelle 1" as Roos Fenster's guide "Taupunktberechnung" reproduces it (read on 7 December 2026,
# concept section 16).
DIN_HUMIDITIES = (30, 35, 40, 45, 50, 55, 60, 65)
DIN_DEW_POINTS = {
    30: (10.5, 12.9, 14.9, 16.8, 18.4, 20.0, 21.4, 22.7),
    29: (9.7, 12.0, 14.0, 15.9, 17.5, 19.0, 20.4, 21.7),
    28: (8.8, 11.1, 13.1, 15.0, 16.6, 18.1, 19.5, 20.8),
    27: (8.0, 10.2, 12.2, 14.1, 15.7, 17.2, 18.6, 19.9),
    26: (7.1, 9.4, 11.4, 13.2, 14.8, 16.3, 17.6, 18.9),
    25: (6.2, 8.5, 10.5, 12.2, 13.9, 15.3, 16.7, 18.0),
    24: (5.4, 7.6, 9.6, 11.3, 12.9, 14.4, 15.8, 17.0),
    23: (4.5, 6.7, 8.7, 10.4, 12.0, 13.5, 14.8, 16.1),
    22: (3.6, 5.9, 7.8, 9.5, 11.1, 12.5, 13.9, 15.1),
    21: (2.8, 5.0, 6.9, 8.6, 10.2, 11.6, 12.9, 14.2),
    20: (1.9, 4.1, 6.0, 7.7, 9.3, 10.7, 12.0, 13.2),
    19: (1.0, 3.2, 5.1, 6.8, 8.3, 9.8, 11.1, 12.3),
    18: (0.2, 2.3, 4.2, 5.9, 7.4, 8.8, 10.1, 11.3),
}
TABLE = [
    (temperature, humidity, expected)
    for temperature, row in DIN_DEW_POINTS.items()
    for humidity, expected in zip(DIN_HUMIDITIES, row, strict=True)
]


@pytest.mark.parametrize(("temperature", "humidity", "expected"), TABLE)
def test_the_dew_point_matches_the_table_of_din_4108(
    temperature: float, humidity: float, expected: float
) -> None:
    """The table is rounded to a tenth; the WMO's Magnus coefficients stay within 0.1 K of every
    one of its 104 values (0.075 K at most)."""
    assert dew_point(temperature, humidity) == pytest.approx(expected, abs=0.1)


def test_the_dew_point_of_saturated_air_is_its_temperature() -> None:
    for temperature in (-10.0, 0.0, 12.5, 25.0):
        assert dew_point(temperature, 100) == pytest.approx(temperature, abs=1e-9)


def test_the_saturation_pressure_is_the_wmo_formula() -> None:
    """At 0 °C the formula gives its constant, 6.112 hPa; it grows with the temperature."""
    assert saturation_pressure(0) == pytest.approx(6.112)
    assert saturation_pressure(20) == pytest.approx(23.37, abs=0.05)
    assert saturation_pressure(10) < saturation_pressure(20)


def test_din_4108_2_design_point() -> None:
    """DIN 4108-2 as the Umweltbundesamt's guide of 2005 cites it: 20 °C and 50 % in the room,
    -5 °C outside, a surface of 12.6 °C, and 80 % on it, the criterion for mould. A temperature
    factor of 0.70 gives 12.5 °C."""
    assert surface_temperature(20, -5, 0.70) == pytest.approx(12.5)
    assert surface_humidity(20, 50, 12.6) == pytest.approx(80.0, abs=0.2)
    assert surface_humidity(20, 50, 12.5) == pytest.approx(80.6, abs=0.1)


def test_the_surface_humidity_is_the_rooms_at_the_rooms_temperature_and_at_most_100() -> None:
    assert surface_humidity(20, 55, 20) == pytest.approx(55)
    assert surface_humidity(20, 60, 5) == 100.0
    assert surface_humidity(20, 60, 25) < 60


def test_surface_temperature_lies_between_outside_and_inside_by_the_factor() -> None:
    assert surface_temperature(20, 0, 0.70) == pytest.approx(14.0)
    assert surface_temperature(20, 0, 0.5) == pytest.approx(10.0)
    assert surface_temperature(20, 0, 1.0) == pytest.approx(20.0)


def test_on_a_day_warmer_than_the_room_the_wall_is_as_warm_as_the_room() -> None:
    assert surface_temperature(19, 18.9, 0.70) == pytest.approx(18.97)
    assert surface_temperature(19, 19, 0.70) == 19
    assert surface_temperature(19, 28, 0.70) == 19


@pytest.mark.parametrize(
    ("humidity", "level"),
    [(69, Level.LOW), (71, Level.ELEVATED), (79, Level.ELEVATED), (81, Level.HIGH)],
)
def test_a_damp_cool_room_is_not_called_dry_on_a_warm_day(humidity: float, level: Level) -> None:
    """A basement in summer: the surface's humidity is the room's, not less."""
    risk = assess(19, humidity, 28.0, month=7, factor=0.70)
    assert risk is not None
    assert risk.surface_humidity == pytest.approx(humidity)
    assert level_of(risk.surface_humidity, None) is level


def test_the_assumed_outdoor_temperature_is_the_months_mean_less_5_k() -> None:
    """M3: in January -4.1 °C, close to DIN 4108-2's -5 °C; every month 5 K below its mean."""
    assert assumed_outdoor(1) == pytest.approx(-4.1)
    assert assumed_outdoor(7) == pytest.approx(13.3)
    for month, mean in DWD_MEANS_1991_2020.items():
        assert assumed_outdoor(month) == pytest.approx(mean - 5)


def test_the_monthly_means_are_those_of_the_costs() -> None:
    """The same DWD table as cave_costs' built-in one, so the two cannot drift apart."""
    from custom_components.cave_costs.outdoor import DWD_MEANS_1991_2020 as COSTS

    assert sorted(DWD_MEANS_1991_2020) == list(range(1, 13))
    assert {month: float(mean) for month, mean in COSTS.items()} == DWD_MEANS_1991_2020


def test_assess_uses_the_outdoor_temperature_when_there_is_one() -> None:
    risk = assess(17.5, 64, 2.0, month=12, factor=0.70)
    assert risk is not None
    assert not risk.outdoor_assumed
    assert risk.outdoor == 2.0
    assert risk.surface_temperature == pytest.approx(12.85)
    assert risk.dew_point == pytest.approx(10.6, abs=0.05)
    assert risk.surface_humidity == pytest.approx(86.3, abs=0.05)


@pytest.mark.parametrize("outdoor", [None, -60.0, math.nan])
def test_assess_assumes_the_outdoor_temperature_without_a_usable_one(outdoor: float | None) -> None:
    risk = assess(20, 50, outdoor, month=1, factor=0.70)
    assert risk is not None
    assert risk.outdoor_assumed
    assert risk.outdoor == pytest.approx(-4.1)
    assert risk.surface_humidity == pytest.approx(79.2, abs=0.05)
    july = assess(20, 50, outdoor, month=7, factor=0.70)
    assert july is not None
    assert july.surface_humidity < risk.surface_humidity, "a warmer month, a warmer wall"


NOT_READINGS = [
    (None, 50.0),
    (20.0, None),
    (20.0, 0.0),
    (20.0, -5.0),
    (20.0, 100.5),
    (70.0, 50.0),
    (-50.0, 50.0),
    (math.nan, 50.0),
    (20.0, math.nan),
    (math.inf, 50.0),
]


@pytest.mark.parametrize(("temperature", "humidity"), NOT_READINGS)
def test_assess_needs_both_readings_and_takes_none_that_cannot_be(
    temperature: float | None, humidity: float | None
) -> None:
    assert assess(temperature, humidity, 2.0, month=12, factor=0.70) is None


def test_a_better_wall_has_a_lower_risk() -> None:
    poor = assess(19, 60, 0, month=12, factor=0.6)
    standard = assess(19, 60, 0, month=12, factor=0.70)
    good = assess(19, 60, 0, month=12, factor=0.9)
    assert poor is not None
    assert standard is not None
    assert good is not None
    assert poor.surface_humidity > standard.surface_humidity > good.surface_humidity


# --- The levels (M5) --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("surface", "previous", "expected"),
    [
        (80.0, None, Level.HIGH),
        (79.9, None, Level.ELEVATED),
        (70.0, None, Level.ELEVATED),
        (69.9, None, Level.LOW),
        (79.9, Level.LOW, Level.ELEVATED),
        (75.0, Level.HIGH, Level.HIGH),
        (74.9, Level.HIGH, Level.ELEVATED),
        (64.9, Level.HIGH, Level.LOW),
        (75.0, Level.ELEVATED, Level.ELEVATED),
        (65.0, Level.ELEVATED, Level.ELEVATED),
        (64.9, Level.ELEVATED, Level.LOW),
        (69.9, Level.LOW, Level.LOW),
        (100.0, Level.LOW, Level.HIGH),
    ],
)
def test_levels_with_their_hysteresis(
    surface: float, previous: Level | None, expected: Level
) -> None:
    assert level_of(surface, previous) is expected


# --- The guard --------------------------------------------------------------------------------


def risk(surface: float, *, assumed: bool = False) -> Risk:
    """A risk with the surface humidity given; the rest as in the bedroom of the examples."""
    return Risk(
        temperature=17.5,
        humidity=64.0,
        outdoor=2.0,
        outdoor_assumed=assumed,
        dew_point=10.61,
        surface_temperature=12.85,
        surface_humidity=surface,
    )


def guard(**config: Any) -> MouldGuard:
    return MouldGuard(MouldConfig(**config), {"bedroom": "Schlafzimmer"}, HOLD)


def feed(
    mould: MouldGuard, readings: list[Risk | None], every: timedelta, start: datetime = T0
) -> list[Message]:
    """Observe each reading in turn, ``every`` apart, stepping after each; all messages sent."""
    sent: list[Message] = []
    for index, reading in enumerate(readings):
        now = start + index * every
        mould.observe("bedroom", reading, now)
        sent += mould.step(now)
    return sent


OPEN = Button("URI", "Open dashboard", "/cave-heating/room-bedroom")
HIGH_TEXT = (
    "Schlafzimmer: risk of mould for 2 hours. On the coldest spot of its outer walls the humidity "
    "is about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, 2 °C outside). Air the room "
    "briefly with the window wide open, and heat it to at least 16 °C."
)


def test_the_notification_comes_after_two_hours_of_high_and_once() -> None:
    mould = guard()
    sent = feed(mould, [risk(86.3)] * 13, 10 * MIN)  # 06:00 to 08:00
    assert sent == [Message(KEY, TITLE, HIGH_TEXT, buttons=(OPEN,))]
    assert feed(mould, [risk(86.3)] * 6, 10 * MIN, T0 + 2 * HOUR) == [], "once"


def test_the_button_opens_the_page_the_dashboard_gives_the_room() -> None:
    """M7: the alert's link is the room's page as tools/render_dashboard.py names it."""
    (room,) = parse_home(
        {"version": 1, "rooms": [{"id": "bedroom", "name": "Schlafzimmer", "trvs": []}]}
    ).rooms
    assert OPEN.uri == f"{DASHBOARD_URL}/{room_path(room)}"


def test_a_shower_spike_sends_nothing() -> None:
    """High for an hour and 50 minutes, then the room is aired: no notification, and no "over"
    for one that was never sent."""
    mould = guard()
    sent = feed(mould, [risk(92)] * 12 + [risk(60)] * 12, 10 * MIN)
    assert sent == []
    assert mould.rooms["bedroom"].high_since is None


def test_the_end_is_told_once_the_level_is_no_longer_high() -> None:
    mould = guard()
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    later = T0 + 3 * HOUR
    assert feed(mould, [risk(78), risk(75)], 10 * MIN, later) == [], "still high: hysteresis"
    over = feed(mould, [risk(74.9)], MIN, later + HOUR)
    assert over == [
        Message(
            KEY,
            TITLE,
            "Schlafzimmer: the risk of mould is over. On the coldest spot of its outer walls the "
            "humidity is about 75 % now.",
        )
    ]
    assert over[0].copy, "pushed, as the notification was"
    assert feed(mould, [risk(70)] * 3, 10 * MIN, later + 2 * HOUR) == [], "once"


def test_a_reading_that_wavers_around_80_does_not_flap() -> None:
    """79 and 81 % in turn: high from the first 81 until a reading below 75, so the notification
    comes two hours after it, and no end is told while it wavers."""
    mould = guard()
    readings = [risk(81 if index % 2 == 0 else 79) for index in range(30)]
    sent = feed(mould, readings, 10 * MIN)
    assert [message.message is not None for message in sent] == [True]
    assert "for 2 hours." in str(sent[0].message)


def test_a_reading_below_75_before_the_time_starts_it_again() -> None:
    mould = guard()
    sent = feed(mould, [risk(85)] * 11 + [risk(74)] + [risk(85)] * 12, 10 * MIN)
    assert sent == [], "1:50 high, then not, then 1:50 again"
    sent = feed(mould, [risk(85)], MIN, T0 + 24 * 10 * MIN)
    assert len(sent) == 1


def test_readings_that_go_missing_do_not_interrupt_the_time() -> None:
    """M6: a room without readings keeps its level for up to ``sensor_stale`` after its last
    reading; the time high goes on, and the notification needs a present reading."""
    mould = guard()
    sent = feed(mould, [risk(85)] * 6 + [None] * 9, 10 * MIN)
    assert sent == [], "at 2:00 there is no reading"
    (message,) = feed(mould, [risk(85)], MIN, T0 + 150 * MIN)
    assert "risk of mould for 2 hours and 30 minutes." in str(message.message)


def test_a_level_without_readings_lapses_after_the_hold() -> None:
    mould = guard()
    mould.switch_on = True
    feed(mould, [risk(85)] * 13, 10 * MIN)  # high from T0, protected from two hours later
    last = T0 + 2 * HOUR
    mould.observe("bedroom", None, last + HOLD - MIN)
    assert mould.rooms["bedroom"].level is Level.HIGH
    assert mould.floor("bedroom", last + HOLD - MIN) == 16.0
    assert mould.floor("bedroom", last + HOLD) is None, "the hold ends on its own"
    mould.observe("bedroom", None, last + HOLD)
    room = mould.rooms["bedroom"]
    assert (room.level, room.high_since, room.needs_protection) == (None, None, False)
    again = last + 4 * HOUR
    feed(mould, [risk(85)], MIN, again)
    assert room.high_since == again, "begins anew"
    assert mould.floor("bedroom", again) is None, "and so does the time until the protection"


def test_a_lapse_keeps_a_notification_shown_until_a_reading_ends_it() -> None:
    mould = guard()
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    mould.observe("bedroom", None, T0 + 6 * HOUR)
    assert mould.rooms["bedroom"].alerted
    assert feed(mould, [risk(86.3)] * 14, 10 * MIN, T0 + 7 * HOUR) == [], "no second one"
    over = feed(mould, [risk(60)], MIN, T0 + 10 * HOUR)
    assert [message.message for message in over] == [
        "Schlafzimmer: the risk of mould is over. On the coldest spot of its outer walls the "
        "humidity is about 60 % now."
    ]


def test_the_texts_with_the_protection_on_an_assumed_outdoor_temperature_and_days() -> None:
    mould = guard(high_for=timedelta(days=1, minutes=5))
    mould.switch_on = True
    mould.protection_temperature = 17.5
    feed(mould, [risk(86.3, assumed=True)], MIN)
    (sent,) = mould.step(T0 + timedelta(days=1, minutes=5))
    assert sent.message == (
        "Schlafzimmer: risk of mould for 1 day and 5 minutes. On the coldest spot of its outer "
        "walls the humidity is about 86 % (17.5 °C and 64 % in the room, dew point 10.6 °C, an "
        "assumed 2 °C outside). Air the room briefly with the window wide open; the mould "
        "protection heats it to at least 17.5 °C until the risk is low."
    )


def test_a_configured_time_high() -> None:
    mould = guard(high_for=timedelta(minutes=30))
    sent = feed(mould, [risk(90)] * 4, 10 * MIN)
    assert len(sent) == 1
    assert "for 30 minutes." in str(sent[0].message)


# --- The protection (M9) ----------------------------------------------------------------------


def test_the_protection_applies_after_high_for_until_low_and_only_with_the_switch() -> None:
    """M9: a room needs protection once it has been high for ``high_for``, as the notification
    waits, so that a shower's spike raises nothing; then until it is low."""
    mould = guard()
    mould.switch_on = True
    feed(mould, [risk(78)] * 13, 10 * MIN)
    assert mould.floor("bedroom", T0 + 2 * HOUR) is None, "elevated for two hours: never high"
    spike = T0 + 3 * HOUR
    feed(mould, [risk(92)] * 12, 10 * MIN, spike)
    assert mould.floor("bedroom", spike + 110 * MIN) is None, "high for less than high_for"
    feed(mould, [risk(60)], MIN, spike + 2 * HOUR)
    assert mould.floor("bedroom", spike + 2 * HOUR) is None, "a spike: never protected"
    high = T0 + 6 * HOUR
    mould.switch_on = False
    feed(mould, [risk(82)] * 13, 10 * MIN, high)
    at = high + 2 * HOUR
    assert mould.floor("bedroom", at) is None, "the switch off"
    mould.switch_on = True
    assert mould.floor("bedroom", at) == 16.0, "high for high_for, and the switch on"
    for surface, protected in ((74, True), (66, True), (65, True), (64.9, False), (79, False)):
        mould.observe("bedroom", risk(surface), at + MIN)
        assert (mould.floor("bedroom", at + MIN) is not None) is protected, surface
    again = at + 2 * MIN
    feed(mould, [risk(80)] * 13, 10 * MIN, again)
    mould.protection_temperature = 18.0
    assert mould.floor("bedroom", again + 2 * HOUR) == 18.0
    assert mould.floor("living_room", again + 2 * HOUR) is None, "a room the guard does not cover"


def test_a_cool_damp_room_is_protected_on_a_day_warmer_than_it() -> None:
    """The wall is not taken as warmer than the room: a warm day does not hide the damp, and a
    warmer afternoon does not end the protection."""
    mould = guard()
    mould.switch_on = True
    mild = assess(14, 82, 22.0, month=5, factor=0.70)
    warm = assess(14, 82, 30.0, month=5, factor=0.70)
    assert mild is not None
    assert warm is not None
    feed(mould, [mild] * 13, 10 * MIN)
    assert mould.floor("bedroom", T0 + 2 * HOUR) == 16.0
    feed(mould, [warm] * 13, 10 * MIN, T0 + 2 * HOUR)
    assert mould.floor("bedroom", T0 + 4 * HOUR) == 16.0


def test_the_protection_falls_due_at_a_deadline_also_after_the_notification() -> None:
    """The time until the protection is a deadline of its own: a room whose notification is
    still shown, high again after its readings lapsed, asks to be woken when its protection
    falls due, though no second notification will come."""
    mould = guard()
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    room = mould.rooms["bedroom"]
    assert room.alerted
    assert room.needs_protection
    assert mould.next_deadline(T0 + 2 * HOUR) is None, "nothing more to fall due"
    mould.observe("bedroom", None, T0 + 2 * HOUR + HOLD)
    assert (room.level, room.alerted, room.needs_protection) == (None, True, False)
    back = T0 + 6 * HOUR
    feed(mould, [risk(86.3)], MIN, back)
    assert mould.next_deadline(back) == back + 2 * HOUR
    assert feed(mould, [risk(86.3)], MIN, back + 2 * HOUR) == [], "no second notification"
    assert room.needs_protection


def test_the_protection_never_begins_without_a_reading() -> None:
    mould = guard()
    mould.switch_on = True
    mould.observe("bedroom", None, T0)
    assert mould.floor("bedroom", T0) is None
    assert mould.shown("bedroom") is None


def test_what_the_sensor_shows() -> None:
    mould = guard()
    reading = assess(17.5, 64, 2.0, month=12, factor=0.70)
    mould.observe("bedroom", reading, T0)
    assert mould.shown("bedroom") == (
        "high",
        {
            "dew_point": 10.6,
            "surface_humidity": 86.3,
            "surface_temperature": 12.8,
            "temperature": 17.5,
            "humidity": 64,
            "outdoor": 2.0,
            "outdoor_assumed": False,
            "high_since": T0.isoformat(),
            "protection": False,
        },
    )
    mould.observe("bedroom", reading, T0 + 2 * HOUR)
    shown = mould.shown("bedroom")
    assert shown is not None
    assert shown[1]["protection"] is True, "after high_for"
    mould.observe("bedroom", None, T0 + 2 * HOUR + MIN)
    assert mould.shown("bedroom") is None, "unavailable without readings, even while held"
    assert mould.shown("living_room") is None


# --- Restart and reload (M8, M12) ------------------------------------------------------------


def test_the_state_file_keeps_the_switch_the_temperature_and_each_rooms_level() -> None:
    mould = guard()
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    mould.switch_on = True
    mould.protection_temperature = 17.0
    data = mould.to_dict()
    again = guard()
    again.restore(data, T0 + 2 * HOUR + MIN)
    assert again.to_dict() == data
    assert again.switch_on
    assert again.protection_temperature == 17.0
    room = again.rooms["bedroom"]
    assert (room.level, room.high_since, room.alerted, room.text) == (
        Level.HIGH,
        T0,
        True,
        HIGH_TEXT,
    )
    assert room.risk is None, "read again"
    assert again.floor("bedroom", T0 + 2 * HOUR + MIN) == 17.0, "held after a restart"


def test_readings_change_the_state_file_at_most_every_quarter_hour() -> None:
    """M12: the last reading's time is kept to the quarter hour, so a reading at every
    evaluation does not write the file each time; a change of level does."""
    mould = guard()
    mould.observe("bedroom", risk(60), T0 + MIN)
    first = mould.to_dict()
    assert first["rooms"]["bedroom"]["known_at"] == T0.isoformat()
    mould.observe("bedroom", risk(61), T0 + 14 * MIN)
    assert mould.to_dict() == first
    mould.observe("bedroom", risk(62), T0 + 15 * MIN)
    assert mould.to_dict()["rooms"]["bedroom"]["known_at"] == (T0 + 15 * MIN).isoformat()
    mould.observe("bedroom", risk(72), T0 + 16 * MIN)
    assert mould.to_dict()["rooms"]["bedroom"]["level"] == "elevated"


# Issue #188: a moment stored by a clock that was ahead. Both of the guard's stored moments are
# starts; it stores no end.
AHEAD = T0 + timedelta(days=3)


def _high(known_at: datetime, high_since: datetime, *, protected: bool) -> dict[str, Any]:
    """A state file whose bedroom is high, as a restart reads it."""
    return {
        "switch": True,
        "temperature": 16.0,
        "rooms": {
            "bedroom": {
                "level": "high",
                "known_at": known_at.isoformat(),
                "high_since": high_since.isoformat(),
                "alerted": False,
                "text": None,
                "needs_protection": protected,
            }
        },
    }


@pytest.mark.parametrize(
    ("moment", "kept"),
    [
        (T0 - 15 * MIN, True),
        (T0 + RESTORED_TOLERANCE, True),  # the boundary: a clock synchronised by a minute
        (T0 + RESTORED_TOLERANCE + timedelta(seconds=1), False),
        (AHEAD, False),
    ],
)
@pytest.mark.parametrize("name", ["known_at", "high_since"])
def test_a_restored_moment_ahead_of_now_counts_as_now(
    name: str, moment: datetime, kept: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """M12, issue #188: the time of the last reading and since when the level has been high are
    starts; one more than a minute ahead was stored by a clock that was ahead and counts as now."""
    moments = {"known_at": T0 - 15 * MIN, "high_since": T0 - HOUR} | {name: moment}
    mould = guard()
    mould.restore(_high(moments["known_at"], moments["high_since"], protected=False), T0)
    assert getattr(mould.rooms["bedroom"], name) == (moment if kept else T0)
    assert ("room bedroom:" in caplog.text) is not kept, "one warning names it"


def test_a_last_reading_stored_ahead_holds_the_level_for_hold_from_now_only() -> None:
    """Without the bound, a last reading three days ahead kept the protection on for three days
    without a reading."""
    mould = guard()
    mould.restore(_high(AHEAD, T0 - 3 * HOUR, protected=True), T0)
    mould.started(T0)
    assert mould.next_deadline(T0) == T0 + HOLD
    assert mould.floor("bedroom", T0 + HOLD - MIN) == 16.0
    assert mould.floor("bedroom", T0 + HOLD) is None


def test_a_high_level_stored_as_beginning_ahead_protects_after_high_for_from_now() -> None:
    """Without the bound, a level high since three days ahead held the notification and the
    protection back for three days and two hours."""
    mould = guard()
    mould.restore(_high(T0 - 15 * MIN, AHEAD, protected=False), T0)
    mould.started(T0)
    sent = feed(mould, [risk(86.3)] * 12, 10 * MIN)
    assert sent == []
    assert mould.floor("bedroom", T0 + 110 * MIN) is None
    sent = feed(mould, [risk(86.3)], 10 * MIN, start=T0 + 2 * HOUR)
    assert [message.key for message in sent] == [KEY]
    assert mould.floor("bedroom", T0 + 2 * HOUR) == 16.0


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        {"switch": "yes", "temperature": "warm", "rooms": []},
        {"temperature": float("nan")},
        {"temperature": True},
        {"rooms": {"bedroom": {"level": "purple", "known_at": "noon", "alerted": "yes"}}},
        {"rooms": {"bedroom": {"level": "low", "high_since": T0.isoformat(), "text": 5}}},
        {"rooms": {"bedroom": {"level": "low", "needs_protection": True}}},
        {"rooms": {"bedroom": {"known_at": "2026-12-07T06:00:00"}}},
        {"rooms": {"bedroom": None, "kitchen": {"level": "high"}}},
    ],
)
def test_a_state_file_that_cannot_be_read_loses_values_and_nothing_else(data: object) -> None:
    mould = guard()
    mould.restore(data, T0)
    assert not mould.switch_on
    assert mould.protection_temperature == 16.0
    room = mould.rooms["bedroom"]
    assert room.level in (None, Level.LOW)
    assert (room.known_at, room.high_since, room.alerted, room.text) == (None, None, False, None)
    assert not room.needs_protection
    assert list(mould.rooms) == ["bedroom"]


@pytest.mark.parametrize("temperature", [4.0, 31.0, 50])
def test_a_stored_temperature_is_kept_as_it_was(temperature: float) -> None:
    """Work package 48: what the thermostats accept limits it once they have reported, not the
    restore; 4 and 31 °C are offered in a home of 4 to 35 °C thermostats."""
    mould = guard()
    mould.restore({"temperature": temperature}, T0)
    assert mould.protection_temperature == temperature


def test_a_start_shows_the_notification_again_in_the_ui_only() -> None:
    mould = guard()
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    again = guard()
    again.restore(mould.to_dict(), T0 + 2 * HOUR + 5 * MIN)
    again.started(T0 + 2 * HOUR + 5 * MIN)
    assert again.step(T0 + 2 * HOUR + 5 * MIN) == [Message(KEY, TITLE, HIGH_TEXT, copy=False)]


def test_a_start_after_the_hold_forgets_the_level_but_not_the_notification() -> None:
    mould = guard()
    mould.switch_on = True
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    again = guard()
    again.restore(mould.to_dict(), T0 + 2 * HOUR + HOLD)
    again.started(T0 + 2 * HOUR + HOLD)
    room = again.rooms["bedroom"]
    assert (room.level, room.needs_protection, room.alerted) == (None, False, True)
    assert again.floor("bedroom", T0 + 2 * HOUR + HOLD) is None


def test_a_reload_that_leaves_a_room_out_removes_its_notification() -> None:
    mould = guard()
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    mould.configure(MouldConfig(), {"bedroom": "Schlafraum"}, HOLD)
    assert mould.rooms["bedroom"].alerted, "a room that stays keeps its state"
    assert mould.rooms["bedroom"].name == "Schlafraum"
    mould.configure(MouldConfig(), {"living_room": "Wohnzimmer"}, HOLD)
    assert mould.step(T0 + 3 * HOUR) == [Message(KEY, TITLE, None)]
    assert mould.covered() == ["living_room"]


def test_a_file_without_the_block_removes_every_notification_shown() -> None:
    mould = MouldGuard(MouldConfig(), {"bedroom": "Schlafzimmer", "bathroom": "Bad"}, HOLD)
    feed(mould, [risk(86.3)] * 13, 10 * MIN)
    assert mould.close() == [Message(KEY, TITLE, None)], "only the one that was shown"
    assert mould.rooms == {}


def test_the_next_deadline() -> None:
    mould = guard()
    assert mould.next_deadline(T0) is None
    mould.observe("bedroom", risk(85), T0)
    assert mould.next_deadline(T0) == T0 + 2 * HOUR
    mould.observe("bedroom", None, T0 + MIN)
    assert mould.next_deadline(T0 + MIN) == T0 + 2 * HOUR, "the earlier of the two"
    assert mould.next_deadline(T0 + 2 * HOUR) == T0 + HOLD, "then the hold's end"
    mould.observe("bedroom", None, T0 + HOLD)
    assert mould.next_deadline(T0 + HOLD) is None


# --- Row 4a of the decision table (section 5.3) -----------------------------------------------


def room_state(**fields: Any) -> RoomState:
    return RoomState(comfort=fields.pop("comfort", 21.0), eco=fields.pop("eco", 15.0), **fields)


def decision(floor: float | None, **inputs: Any) -> tuple[float, Preset, Reason, bool]:
    values: dict[str, Any] = {
        "home_mode": HomeMode.AUTO,
        "room": room_state(),
        "window_paused": False,
        "away": False,
        "schedule_is_on": False,
        "away_temperature": 12.0,
        "preheat": False,
    }
    values.update(inputs)
    result = decide(**values, mould_floor=floor)
    return result.target, result.preset, result.reason, result.heating


def test_row_4a_raises_eco_and_away_and_keeps_their_preset() -> None:
    assert decision(16.0) == (16.0, Preset.ECO, Reason.MOULD, True)
    assert decision(16.0, away=True) == (16.0, Preset.AWAY, Reason.MOULD, True)
    assert decision(None) == (15.0, Preset.ECO, Reason.ECO, True)


def test_row_4a_leaves_a_target_at_or_above_it_alone() -> None:
    assert decision(16.0, schedule_is_on=True) == (21.0, Preset.COMFORT, Reason.COMFORT, True)
    assert decision(16.0, preheat=True) == (21.0, Preset.COMFORT, Reason.PREHEAT, True)
    assert decision(15.0) == (15.0, Preset.ECO, Reason.ECO, True)
    low = room_state(comfort=15.5)
    assert decision(16.0, room=low, schedule_is_on=True) == (
        16.0,
        Preset.COMFORT,
        Reason.MOULD,
        True,
    ), "a comfort below it is raised too"


def test_a_boost_and_an_override_win_over_row_4a() -> None:
    until = T0 + HOUR
    boosted = room_state(hand=Boost(temperature=14.0, until=until))
    assert decision(16.0, room=boosted) == (14.0, Preset.BOOST, Reason.BOOST, True)
    overridden = room_state(hand=Override(until=until, target=13.0))
    assert decision(16.0, room=overridden, away=True) == (
        13.0,
        Preset.NONE,
        Reason.OVERRIDE,
        True,
    )


def test_rows_1_to_3_still_turn_the_radiators_off_and_show_row_4a() -> None:
    assert decision(16.0, home_mode=HomeMode.OFF) == (16.0, Preset.ECO, Reason.SUMMER, False)
    off = room_state(mode=RoomMode.OFF)
    assert decision(16.0, room=off) == (16.0, Preset.ECO, Reason.ROOM_OFF, False)
    assert decision(16.0, window_paused=True) == (16.0, Preset.ECO, Reason.WINDOW, False)


HOLIDAY = HolidayTarget(temperature=8.0)
WARMUP = HolidayTarget(temperature=None)


def test_row_4a_raises_the_holiday_and_leaves_its_warmup_alone() -> None:
    """Row 4a before rows 4b and 4c (section 5.11): the holiday's 8 °C is raised, with its preset
    ``away``; the warm-up's comfort temperature is above the floor."""
    assert decision(None, holiday=HOLIDAY) == (8.0, Preset.AWAY, Reason.HOLIDAY, True)
    assert decision(16.0, holiday=HOLIDAY) == (16.0, Preset.AWAY, Reason.MOULD, True)
    assert decision(16.0, holiday=HOLIDAY, away=True, schedule_is_on=True) == (
        16.0,
        Preset.AWAY,
        Reason.MOULD,
        True,
    ), "the holiday, not away or the schedule, is what is raised"
    warm = HolidayTarget(temperature=18.0)
    assert decision(16.0, holiday=warm) == (18.0, Preset.AWAY, Reason.HOLIDAY, True)
    assert decision(16.0, holiday=WARMUP) == (21.0, Preset.COMFORT, Reason.WARMUP, True)
    assert decision(None, holiday=WARMUP) == (21.0, Preset.COMFORT, Reason.WARMUP, True)
    cool = room_state(comfort=15.0)
    assert decision(16.0, room=cool, holiday=WARMUP) == (16.0, Preset.COMFORT, Reason.MOULD, True)


@pytest.mark.parametrize("holiday", [HOLIDAY, WARMUP])
def test_a_boost_and_an_override_win_over_the_holiday_and_row_4a(holiday: HolidayTarget) -> None:
    until = T0 + HOUR
    boosted = room_state(hand=Boost(temperature=14.0, until=until))
    assert decision(16.0, room=boosted, holiday=holiday) == (
        14.0,
        Preset.BOOST,
        Reason.BOOST,
        True,
    )
    overridden = room_state(hand=Override(until=until, target=13.0))
    assert decision(16.0, room=overridden, holiday=holiday) == (
        13.0,
        Preset.NONE,
        Reason.OVERRIDE,
        True,
    )


@pytest.mark.parametrize(
    ("holiday", "shown"),
    [(HOLIDAY, (16.0, Preset.AWAY)), (WARMUP, (21.0, Preset.COMFORT))],
)
def test_rows_1_to_3_still_turn_the_radiators_off_during_a_holiday_with_row_4a(
    holiday: HolidayTarget, shown: tuple[float, Preset]
) -> None:
    off = room_state(mode=RoomMode.OFF)
    assert decision(16.0, holiday=holiday, home_mode=HomeMode.OFF) == (
        *shown,
        Reason.SUMMER,
        False,
    )
    assert decision(16.0, holiday=holiday, room=off) == (*shown, Reason.ROOM_OFF, False)
    assert decision(16.0, holiday=holiday, window_paused=True) == (*shown, Reason.WINDOW, False)


@pytest.mark.parametrize("holiday", [None, HOLIDAY, WARMUP])
@pytest.mark.parametrize("away", [False, True])
@pytest.mark.parametrize("schedule", [False, True])
@pytest.mark.parametrize("preheat", [False, True])
@pytest.mark.parametrize("mode", list(HomeMode))
@pytest.mark.parametrize("window", [False, True])
def test_without_the_guard_every_decision_is_as_before(
    holiday: HolidayTarget | None,
    away: bool,
    schedule: bool,
    preheat: bool,
    mode: HomeMode,
    window: bool,
) -> None:
    """M12: no floor, no change, also during a holiday; the argument's default is None."""
    inputs: dict[str, Any] = {
        "home_mode": mode,
        "room": room_state(),
        "window_paused": window,
        "away": away,
        "schedule_is_on": schedule,
        "away_temperature": 12.0,
        "preheat": preheat,
        "holiday": holiday,
    }
    assert decide(**inputs, mould_floor=None) == decide(**inputs)
    assert decide(**inputs).reason is not Reason.MOULD


def test_mould_row_alone() -> None:
    assert mould_row((15.0, Preset.ECO, Reason.ECO), None) == (15.0, Preset.ECO, Reason.ECO)
    assert mould_row((15.0, Preset.ECO, Reason.ECO), 16.0) == (16.0, Preset.ECO, Reason.MOULD)
    assert mould_row((16.0, Preset.ECO, Reason.ECO), 16.0) == (16.0, Preset.ECO, Reason.ECO)
    assert mould_row((10.0, Preset.BOOST, Reason.BOOST), 16.0)[2] is Reason.BOOST
    assert mould_row((10.0, Preset.NONE, Reason.OVERRIDE), 16.0)[2] is Reason.OVERRIDE
