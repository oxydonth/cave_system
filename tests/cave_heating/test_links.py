"""Work package 49: what a thermostat's link loss is and how it is counted (``links.py``).

Pure, without Home Assistant; ``test_link_losses_ha.py`` drives the same through Home Assistant.
The dates are invented.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.cave_heating.links import Figures, LinkLog, combined

T0 = datetime(2031, 2, 3, 4, 5, tzinfo=UTC)
SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
DAY = timedelta(days=1)
BED = "climate.bedroom"
LIVING = "climate.living_room"
KITCHEN = "climate.kitchen"
OTHER = "climate.other_hub"
BOX = "entry:fritzbox"


def log_of(*entities: str, group: str | None = BOX) -> LinkLog:
    log = LinkLog()
    log.configure(dict.fromkeys(entities, group))
    return log


def lose(log: LinkLog, entity: str, start: datetime, length: timedelta | None) -> None:
    """One loss of ``length`` (None: it lasts), decided as it would be by the timer."""
    assert log.went_down(entity, start)
    if length is not None:
        log.available(entity, start + length)


def test_a_single_loss_is_counted_with_its_length() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, 12 * MIN)
    log.step(T0 + 12 * MIN)
    figures = log.figures(BED, T0 + 13 * MIN)
    assert figures == Figures(
        losses_7_days=1,
        losses_30_days=1,
        hub_losses=0,
        minutes_7_days=12.0,
        last_start=T0,
        last_minutes=12.0,
    )
    assert log.figures(LIVING, T0 + 13 * MIN) == Figures()


def test_a_loss_counts_while_it_lasts_without_minutes_yet() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, None)
    log.step(T0 + MIN)
    figures = log.figures(BED, T0 + 3 * MIN)
    assert (figures.losses_7_days, figures.minutes_7_days, figures.last_minutes) == (1, 0.0, None)
    assert figures.last_start == T0
    log.available(BED, T0 + 3 * MIN)
    assert log.figures(BED, T0 + 3 * MIN).last_minutes == 3.0


def test_a_loss_counts_only_once_its_group_is_decided() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, None)
    log.step(T0 + 59 * SEC)
    assert log.figures(BED, T0 + 59 * SEC).losses_7_days == 0
    assert log.next_moment(T0 + 59 * SEC) == T0 + MIN
    log.step(T0 + MIN)
    assert log.figures(BED, T0 + MIN).losses_7_days == 1


def test_a_loss_under_45_seconds_is_not_counted_and_forgotten() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, 44 * SEC)
    log.step(T0 + MIN)
    assert log.figures(BED, T0 + MIN) == Figures()
    log.step(T0 + 2 * MIN)
    assert log.losses == []


def test_a_loss_of_exactly_45_seconds_is_counted() -> None:
    """More than one FRITZ!SmartHome poll of 30 seconds."""
    log = log_of(BED, LIVING)
    lose(log, BED, T0, 45 * SEC)
    log.step(T0 + MIN)
    assert log.figures(BED, T0 + MIN).losses_7_days == 1
    assert log.figures(BED, T0 + MIN).last_minutes == 0.8


def test_a_lasting_loss_counts_only_once_it_has_lasted_45_seconds() -> None:
    """A loss that is the hub's from its start (its integration stopped) is not shown before
    it has lasted the minimum, so that a reload of seconds shows nothing."""
    log = log_of(BED, LIVING)
    assert log.went_down(BED, T0, hub=True)
    log.step(T0)
    assert log.figures(BED, T0 + 44 * SEC).hub_losses == 0
    assert log.next_moment(T0) == T0 + 45 * SEC, "the sensor is told when it starts to count"
    assert log.figures(BED, T0 + 45 * SEC).hub_losses == 1
    log.available(BED, T0 + 50 * SEC)
    assert log.figures(BED, T0 + 50 * SEC).hub_losses == 1, "and keeps counting once it ended"
    assert log.went_down(LIVING, T0 + 5 * MIN, hub=True)
    log.available(LIVING, T0 + 5 * MIN + 3 * SEC)
    for moment in (T0 + 5 * MIN, T0 + 5 * MIN + 2 * SEC, T0 + 5 * MIN + 3 * SEC, T0 + 8 * MIN):
        assert log.figures(LIVING, moment).hub_losses == 0, moment


def test_all_thermostats_of_one_hub_dropping_together_are_the_hubs_losses() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 20 * SEC, 5 * MIN)
    lose(log, KITCHEN, T0 + 60 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    for entity in (BED, LIVING, KITCHEN):
        figures = log.figures(entity, T0 + 10 * MIN)
        assert (figures.losses_7_days, figures.hub_losses) == (0, 1), entity
        assert figures.last_start is None


def test_drops_each_within_a_minute_of_the_one_before_count_together() -> None:
    """The hub's, although the first and the last are more than a minute apart; decided a
    minute after the last, when no thermostat can still join them."""
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 50 * SEC, 5 * MIN)
    lose(log, KITCHEN, T0 + 100 * SEC, 5 * MIN)
    log.step(T0 + 159 * SEC)
    assert log.figures(BED, T0 + 159 * SEC) == Figures(), "not decided while one could join"
    assert log.next_moment(T0 + 159 * SEC) == T0 + 160 * SEC
    log.step(T0 + 160 * SEC)
    for entity in (BED, LIVING, KITCHEN):
        figures = log.figures(entity, T0 + 160 * SEC)
        assert (figures.losses_7_days, figures.hub_losses) == (0, 1), entity


def test_a_thermostat_down_on_its_own_before_the_box_fails_is_left_out() -> None:
    """One thermostat drops on its own, the box fails 90 seconds later: the first loss is the
    thermostat's, the later ones the hub's."""
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, None)
    lose(log, LIVING, T0 + 90 * SEC, 5 * MIN)
    lose(log, KITCHEN, T0 + 95 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert [
        (log.figures(e, T0 + 10 * MIN).losses_7_days, log.figures(e, T0 + 10 * MIN).hub_losses)
        for e in (BED, LIVING, KITCHEN)
    ] == [(1, 0), (0, 1), (0, 1)]


def test_a_thermostat_that_keeps_dropping_does_not_hold_up_the_decision() -> None:
    """Its second drop belongs to the drops it is among but does not lengthen them: a FRITZ!
    thermostat that drops at every second poll of 30 seconds would otherwise keep every loss of
    its box undecided for as long as it does."""
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 10 * MIN)
    for minute in range(10):
        lose(log, KITCHEN, T0 + minute * MIN, 30 * SEC)
        log.step(T0 + minute * MIN + 30 * SEC)
    assert log.figures(BED, T0 + 2 * MIN).losses_7_days == 1
    assert log.figures(BED, T0 + 2 * MIN).hub_losses == 0
    assert log.figures(KITCHEN, T0 + 10 * MIN) == Figures(), "each drop too short to count"


def test_a_thermostat_that_drops_more_than_a_minute_apart_has_its_own_loss() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 20 * SEC, 5 * MIN)
    lose(log, KITCHEN, T0 + 81 * SEC, 5 * MIN)  # 61 seconds after the one before
    log.step(T0 + 10 * MIN)
    assert [log.figures(e, T0 + 10 * MIN).losses_7_days for e in (BED, LIVING, KITCHEN)] == [
        1,
        1,
        1,
    ]


def test_two_of_three_dropping_together_are_their_own_losses() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 5 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert log.figures(BED, T0 + 10 * MIN).losses_7_days == 1
    assert log.figures(LIVING, T0 + 10 * MIN).hub_losses == 0


def test_a_thermostat_already_down_does_not_keep_the_others_from_the_hub() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    log.unavailable(KITCHEN, T0 - DAY)  # an empty battery, unavailable since a start
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 5 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert log.figures(BED, T0 + 10 * MIN).hub_losses == 1
    assert log.figures(LIVING, T0 + 10 * MIN).hub_losses == 1


def test_a_thermostat_alone_in_its_group_or_without_one_has_no_hub_losses() -> None:
    log = LinkLog()
    log.configure({BED: BOX, LIVING: None, OTHER: "entry:zigbee"})
    for entity in (BED, LIVING, OTHER):
        lose(log, entity, T0, 5 * MIN)
    log.step(T0 + 10 * MIN)
    for entity in (BED, LIVING, OTHER):
        assert log.figures(entity, T0 + 10 * MIN).losses_7_days == 1, entity


def test_the_7_and_30_day_windows() -> None:
    log = log_of(BED, LIVING)
    now = T0 + 40 * DAY
    for days_ago in (35, 29, 8, 6, 1):
        start = now - days_ago * DAY
        lose(log, BED, start, 3 * MIN)
        log.step(start + 3 * MIN)
    log.step(now)
    figures = log.figures(BED, now)
    assert (figures.losses_7_days, figures.losses_30_days) == (2, 4)
    assert figures.minutes_7_days == 6.0
    assert figures.last_start == now - DAY
    assert len(log.losses) == 4, "the loss of 35 days ago is forgotten"
    assert log.next_moment(now) == now + DAY, "the loss of 6 days ago leaves the 7 days then"
    log.step(now + DAY)
    assert log.figures(BED, now + DAY).losses_7_days == 1


def test_the_hubs_losses_count_7_days() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert log.figures(BED, T0 + 7 * DAY - SEC).hub_losses == 1
    assert log.figures(BED, T0 + 7 * DAY).hub_losses == 0


def test_the_losses_are_kept_across_a_restart() -> None:
    """The thermostats' own losses and the hub's, each as it was decided."""
    log = log_of(BED, LIVING)
    lose(log, BED, T0 - DAY, 5 * MIN)
    lose(log, LIVING, T0 - DAY, 5 * MIN)
    lose(log, BED, T0, 4 * MIN)
    lose(log, LIVING, T0 + 10 * MIN, None)
    log.step(T0 + 12 * MIN)
    restored = LinkLog.from_dict(log.to_dict())
    restored.configure(dict.fromkeys((BED, LIVING), BOX))
    restored.step(T0 + 12 * MIN)
    later = T0 + 20 * MIN
    assert restored.figures(BED, later) == log.figures(BED, later)
    assert restored.figures(LIVING, later) == log.figures(LIVING, later)
    figures = restored.figures(BED, later)
    assert (figures.losses_7_days, figures.hub_losses) == (1, 1)


def test_a_loss_that_spans_a_restart_counts_once() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, None)
    log.step(T0 + MIN)
    restored = LinkLog.from_dict(log.to_dict())
    restored.configure(dict.fromkeys((BED, LIVING), BOX))
    # At the start it is unavailable again, then it comes back.
    restored.unavailable(BED, T0 + 5 * MIN)
    assert not restored.went_down(BED, T0 + 6 * MIN), "the loss that lasts is not opened twice"
    restored.available(BED, T0 + 8 * MIN)
    restored.step(T0 + 9 * MIN)
    figures = restored.figures(BED, T0 + 9 * MIN)
    assert (figures.losses_7_days, figures.last_start, figures.last_minutes) == (1, T0, 8.0)


def test_an_undecided_loss_is_decided_after_a_restart() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, None)
    restored = LinkLog.from_dict(log.to_dict())
    restored.configure(dict.fromkeys((BED, LIVING), BOX))
    restored.step(T0 + 5 * MIN)
    assert restored.figures(BED, T0 + 5 * MIN).losses_7_days == 1


def test_a_thermostat_the_file_no_longer_names_is_forgotten() -> None:
    log = log_of(BED, LIVING)
    lose(log, BED, T0, 4 * MIN)
    assert log.configure({LIVING: BOX})
    assert log.losses == []
    assert not log.went_down(BED, T0 + DAY), "nor watched"


def test_what_cannot_be_read_is_left_out() -> None:
    good = {"entity_id": BED, "start": T0.isoformat(), "end": None, "hub": False}
    data = {
        "losses": [
            good,
            "nonsense",
            {"entity_id": BED, "start": "yesterday"},
            {"entity_id": BED, "start": T0.isoformat(), "end": (T0 - MIN).isoformat()},
            {"entity_id": 3, "start": T0.isoformat()},
            {"entity_id": BED, "start": "2031-02-03T04:05:00"},  # no time zone
        ]
    }
    assert LinkLog.from_dict(data).to_dict() == {"losses": [good]}
    assert LinkLog.from_dict(None).losses == []
    assert LinkLog.from_dict({"losses": "x"}).losses == []


def test_a_room_adds_up_its_thermostats() -> None:
    first = Figures(1, 2, 1, 3.0, T0, 3.0)
    second = Figures(2, 2, 0, 4.5, T0 + DAY, None)
    assert combined([first, second]) == Figures(3, 4, 1, 7.5, T0 + DAY, None)
    assert combined([]) == Figures()


def test_a_thermostat_whose_own_loss_lasts_is_left_out_of_a_later_hub_loss() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, KITCHEN, T0 - 3 * MIN, None)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 5 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert log.figures(KITCHEN, T0 + 10 * MIN).losses_7_days == 1
    assert [log.figures(e, T0 + 10 * MIN).hub_losses for e in (BED, LIVING)] == [1, 1]


def test_a_thermostat_down_only_after_the_first_drop_is_not_left_out() -> None:
    """The kitchen's thermostat is up when the bedroom's drops and is noted unavailable (without
    a loss) only 30 seconds later: it did not drop with them, so their losses are their own."""
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 5 * MIN)
    log.unavailable(KITCHEN, T0 + 30 * SEC)
    lose(log, LIVING, T0 + 50 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert [log.figures(e, T0 + 10 * MIN).losses_7_days for e in (BED, LIVING)] == [1, 1]
    assert [log.figures(e, T0 + 10 * MIN).hub_losses for e in (BED, LIVING)] == [0, 0]


def test_an_own_loss_that_ended_before_the_drops_is_not_down() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, KITCHEN, T0 - 5 * MIN, 2 * MIN)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + 5 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    assert [log.figures(e, T0 + 10 * MIN).losses_7_days for e in (BED, LIVING)] == [1, 1]
    assert [log.figures(e, T0 + 10 * MIN).hub_losses for e in (BED, LIVING)] == [0, 0]


def test_a_second_drop_joins_the_drops_it_is_among() -> None:
    """The bedroom's thermostat drops, comes back and drops again among the others: the second
    drop belongs to the same drops, which the kitchen's then joins, so all are the hub's."""
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 20 * SEC)
    lose(log, LIVING, T0 + 10 * SEC, 5 * MIN)
    lose(log, BED, T0 + 40 * SEC, 5 * MIN)
    lose(log, KITCHEN, T0 + 50 * SEC, 5 * MIN)
    log.step(T0 + 10 * MIN)
    for entity in (BED, LIVING, KITCHEN):
        figures = log.figures(entity, T0 + 10 * MIN)
        assert (figures.losses_7_days, figures.hub_losses) == (0, 1), entity


def test_a_drop_exactly_a_minute_after_the_one_before_joins_it() -> None:
    log = log_of(BED, LIVING, KITCHEN)
    lose(log, BED, T0, 5 * MIN)
    lose(log, LIVING, T0 + MIN, 5 * MIN)
    lose(log, KITCHEN, T0 + 2 * MIN, 5 * MIN)
    log.step(T0 + 10 * MIN)
    for entity in (BED, LIVING, KITCHEN):
        figures = log.figures(entity, T0 + 10 * MIN)
        assert (figures.losses_7_days, figures.hub_losses) == (0, 1), entity
