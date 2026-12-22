"""The order in which archives go to make room, and those that never do (work package 78, V9):
what a clock that was wrong does to them. The files are in ``maintenance/``."""

from __future__ import annotations

from cave_ops import retention
from cave_ops.retention import Archive

DAY = 86400
NOW = retention.stamp("20261215T030000Z") or 0.0


def archive(days: float, *, written: float | None = None) -> Archive:
    """One named ``days`` ago (negative: ahead), its file written then or ``written`` days ago."""
    at = NOW - days * DAY
    stem = retention.datetime.datetime.fromtimestamp(at, retention.datetime.UTC).strftime(
        "%Y%m%dT%H%M%SZ"
    )
    return Archive(stem, stem, at if written is None else NOW - written * DAY, 4096)


def names(archives: list[Archive]) -> list[str]:
    return [a.name for a in archives]


def test_what_is_dated_ahead_goes_last_and_is_not_one_of_the_three():
    old = [archive(d) for d in (50, 40, 30, 20, 10)]
    ahead = archive(-365)
    fetched = archive(200, written=1)
    dropped = archive(300)
    every = [ahead, fetched, dropped, *old]
    wanted = {a.name for a in every} - {dropped.name}

    assert names(retention.never_for_room(every, wanted, NOW, frozenset())) == names(old[:1:-1])
    assert names(retention.room_order(every, wanted, NOW, frozenset())) == names(
        [dropped, old[0], old[1], fetched, ahead]
    )


def test_a_file_written_by_a_clock_ahead_counts_as_dated_ahead():
    wrong = archive(20, written=-30)
    every = [wrong, *[archive(d) for d in (19, 18, 17, 16)]]
    wanted = {a.name for a in every}

    assert names(retention.room_order(every, wanted, NOW, frozenset()))[-1] == wrong.name


def test_where_every_one_is_dated_ahead_the_three_newest_still_stay():
    """A clock that is far behind, before the first time sync."""
    every = [archive(-d) for d in (400, 401, 402, 403, 404)]
    wanted = {a.name for a in every}

    assert names(retention.room_order(every, wanted, NOW, frozenset())) == names(every[:2])


def test_the_newest_good_one_never_goes_for_room_however_old():
    every = [archive(d) for d in (90, 40, 30, 20, 10)]
    good = frozenset({every[0].name})
    wanted = {a.name for a in every}

    assert names(retention.room_order(every, wanted, NOW, good)) == [every[1].name]


def test_fewer_than_three_stay_where_fewer_are_kept():
    every = [archive(d) for d in (90, 40, 30)]

    left = retention.room_order(every, {every[2].name}, NOW, frozenset())

    assert names(left) == names(every[:2])


def test_the_names_dated_ahead_count_for_no_week():
    stems = [a.stem for a in (archive(20), archive(13), archive(6), archive(-365))]

    assert retention.kept(stems, 0, 0, NOW, weeks=2) == {stems[1], stems[2], stems[3]}


def test_the_same_week_number_of_two_years_is_two_weeks():
    stems = [archive(7 * week).stem for week in range(60)]

    assert retention.kept(stems, 0, 0, NOW, weeks=60) == set(stems)
