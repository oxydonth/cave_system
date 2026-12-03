"""The estimate's days and weeks as the entities show them (rule K7 with K2): a day with a part
that is not estimated has no figure, and says why."""

from __future__ import annotations

from datetime import UTC, date, datetime
from fractions import Fraction

from custom_components.cave_costs import report
from custom_components.cave_costs.ledger import Ledger

from .seasons import OFFSET, RADIATOR, ROOM, TZ, config, count, read, table_outdoor, winter

FEB_1 = datetime(2026, 2, 1, 10, tzinfo=TZ)
EVENING = datetime(2026, 2, 1, 20, tzinfo=TZ)


def monthly_until(cut: datetime) -> list[datetime]:
    return [t for t in read(winter()).times if t <= cut]


def test_without_a_factor_the_day_of_the_last_reading_has_no_figure() -> None:
    """No counter hours at all (the first months after installing): the intervals are spread by
    the table and there is no factor, so the evening of the reading's day is not estimated; the
    day shows no figure and names why, instead of its morning alone."""
    run = read(winter(), times=monthly_until(FEB_1))
    shown = report.build(run.config, run.ledger, EVENING, TZ, hours={})
    today = shown.units[("home", "today")]
    assert today.state is None
    assert any("has no estimate for all of 2026-02-01" in m for m in today.attributes["missing"])
    assert shown.units[("home", "this_week")].state is None  # 1 February is a Sunday
    # Yesterday lies wholly in an interval spread by the table: it has a figure.
    assert shown.units[("home", "yesterday")].state is not None
    days = shown.units[("home", "today")].attributes["days"]
    assert days[0] == {"day": "2026-02-01", "units": None, "how": []}


def test_a_room_of_its_own_has_no_figure_after_its_last_reading() -> None:
    cfg = config(
        rooms=[{"id": "hall", "name": "Flur"}],
        radiators=[
            {
                "id": RADIATOR,
                "name": "Flur",
                "room": "hall",
                "allocator": {"serial": "90000001", "from": "2020-10-01"},
            }
        ],
    )
    run = read(winter(), cfg, times=monthly_until(FEB_1))
    shown = report.build(run.config, run.ledger, EVENING, TZ, hours=run.hours)
    assert shown.units[("hall", "today")].state is None
    assert shown.units[("hall", "today")].attributes["missing"]


def test_hours_without_a_record_after_the_last_reading_leave_the_day_without_a_figure() -> None:
    season = winter()
    run = read(season, times=monthly_until(FEB_1))
    noon = datetime(2026, 2, 1, 12, tzinfo=TZ)
    hours = {ROOM: count(season, table_outdoor(run.config), until=noon).hours[ROOM]}
    shown = report.build(run.config, run.ledger, EVENING, TZ, hours=hours)
    assert shown.units[("home", "today")].state is None
    # With every hour up to the evening, the day is estimated: before the reading by
    # distribution, after it by the factor.
    full = {ROOM: count(season, table_outdoor(run.config), until=EVENING).hours[ROOM]}
    shown = report.build(run.config, run.ledger, EVENING, TZ, hours=full)
    assert shown.units[("home", "today")].state is not None
    assert shown.units[("home", "today")].attributes["kind"] == "estimated"


def test_the_edge_days_of_an_interval_with_unknown_units_have_no_figure() -> None:
    """The reading of 1 January without the reference-date value of 31 December: the interval
    from 1 December is unknown, so 1 January, half of which lies in it, has no figure."""
    season = winter()
    cfg = config(reference_date="12-31")
    ledger = Ledger()
    for instant, value in (
        (
            datetime(2025, 12, 1, 10, tzinfo=TZ),
            season.display(datetime(2025, 12, 1, 10, tzinfo=TZ), OFFSET),
        ),
        (datetime(2026, 1, 1, 10, tzinfo=TZ), 20),
        (datetime(2026, 1, 2, 10, tzinfo=TZ), 60),
    ):
        stored = instant.astimezone(UTC)
        ledger.record(cfg, RADIATOR, stored, Fraction(value), "dashboard", now=stored, tz=TZ)
    now = datetime(2026, 1, 2, 12, tzinfo=TZ)
    hours = {ROOM: count(season, table_outdoor(cfg), until=now).hours[ROOM]}
    shown = report.build(cfg, ledger, now, TZ, hours=hours)
    yesterday = shown.units[("home", "yesterday")]
    assert yesterday.state is None
    assert any("2026-01-01" in m for m in yesterday.attributes["missing"])
    assert shown.units[("home", "today")].state is not None
    days = {d["day"]: d["units"] for d in shown.units[("home", "today")].attributes["days"]}
    assert days["2026-01-01"] is None
    assert days["2025-12-31"] is None
    assert days["2026-01-02"] is not None
    assert date(2026, 1, 1) in shown.days[RADIATOR].unknown
