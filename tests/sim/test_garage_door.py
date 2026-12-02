"""The garage door model: the opener's impulse sequence, travel, the contact and what goes wrong.

The sequence is Hörmann's (TR10A039-F, sections 1.3 and 6.3): each impulse starts the door
against the direction it last moved in, or stops a moving one. What the manual leaves open is
configurable; see ``sim/README.md``.
"""

import pytest

from cave_sim.clock import ManualClock
from cave_sim.shelly.door import GarageDoor

TRAVEL = 10.0


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def door(clock: ManualClock) -> GarageDoor:
    return GarageDoor(clock, travel_time=TRAVEL)


def test_a_closed_door_opens_on_an_impulse_and_is_open_after_the_travel_time(clock, door):
    assert door.state == "closed"
    assert door.contact_closed

    door.impulse("relay")
    assert door.state == "opening"
    assert not door.contact_closed  # it leaves closed at once

    clock.advance(TRAVEL - 0.1)
    assert door.state == "opening"
    clock.advance(0.1)
    assert door.state == "open"
    assert door.position == 1.0


def test_the_sequence_is_open_stop_close_stop_open(clock, door):
    seen = []
    for share in (0.3, 0.1, 0.1, 0.1, 0.1):
        door.impulse("relay")
        seen.append(door.state)
        clock.advance(TRAVEL * share)
    assert seen == ["opening", "stopped", "closing", "stopped", "opening"]
    assert door.position == pytest.approx(0.3)  # 0.3 up, 0.1 down, 0.1 up again


def test_a_stopped_door_goes_back_the_other_way_for_the_share_it_travelled(clock, door):
    door.impulse("relay")
    clock.advance(TRAVEL * 0.3)
    door.impulse("relay")  # stop at 30 %
    assert door.state == "stopped"
    assert door.position == pytest.approx(0.3)

    door.impulse("relay")  # closes again
    assert door.state == "closing"
    clock.advance(TRAVEL * 0.3 - 0.01)
    assert door.state == "closing"
    clock.advance(0.01)
    assert door.state == "closed"
    assert door.contact_closed


def test_an_open_door_closes_on_an_impulse(clock):
    door = GarageDoor(clock, travel_time=TRAVEL, position=1.0)
    assert door.state == "open"
    door.impulse("remote")
    assert door.state == "closing"
    clock.advance(TRAVEL)
    assert door.state == "closed"


def test_the_contact_is_closed_only_while_the_door_is_completely_closed(clock, door):
    changes = []
    door.on_contact_change(changes.append)
    door.impulse("relay")
    clock.advance(TRAVEL)
    door.impulse("relay")  # closing
    clock.advance(TRAVEL / 2)
    assert not door.contact_closed
    clock.advance(TRAVEL / 2)
    assert door.contact_closed
    assert changes == [False, True]


def test_the_remote_moves_the_door_and_the_impulses_are_counted_by_source(clock, door):
    door.impulse("remote")
    assert door.state == "opening"
    door.impulse("relay")
    assert door.impulses == {"relay": 1, "remote": 1}


def test_a_locked_door_does_not_move_and_the_impulse_is_used_up(clock, door):
    door.set_locked(True)
    door.impulse("relay")
    clock.advance(TRAVEL)
    assert door.state == "closed"
    assert door.contact_closed
    assert door.impulses["relay"] == 1

    door.set_locked(False)
    door.impulse("relay")
    assert door.state == "opening"  # nothing was remembered from the locked impulse


@pytest.mark.parametrize(
    ("fault", "closed_door_reads", "open_door_reads"),
    [
        ("none", True, False),
        ("wire_broken", False, False),
        ("stuck_closed", True, True),
        ("magnet_shifted", False, False),
    ],
)
def test_each_wrong_contact(clock, door, fault, closed_door_reads, open_door_reads):
    door.set_contact_fault(fault)
    assert door.contact_closed is closed_door_reads
    door.impulse("relay")
    clock.advance(TRAVEL)
    assert door.state == "open"
    assert door.contact_closed is open_door_reads


def test_a_wire_that_breaks_tells_the_listeners(door):
    changes = []
    door.on_contact_change(changes.append)
    door.set_contact_fault("wire_broken")
    door.set_contact_fault("none")
    assert changes == [False, True]


def test_an_unknown_contact_fault_is_refused(door):
    with pytest.raises(ValueError, match="contact must be one of"):
        door.set_contact_fault("loose")  # type: ignore[arg-type]


def test_a_power_cut_stops_the_door_where_it_is_and_impulses_do_nothing(clock, door):
    door.impulse("relay")
    clock.advance(TRAVEL / 2)
    door.set_power(False)
    clock.advance(TRAVEL)
    assert door.state == "stopped"
    assert door.position == pytest.approx(0.5)
    door.impulse("remote")
    assert door.state == "stopped"


@pytest.mark.parametrize(("opens", "expected"), [(True, "opening"), (False, "closing")])
def test_after_a_power_cut_the_first_impulse_opens_if_so_configured(clock, opens, expected):
    door = GarageDoor(clock, travel_time=TRAVEL, opens_after_power_cut=opens)
    door.impulse("relay")
    clock.advance(TRAVEL / 2)
    door.impulse("relay")  # stopped half open; the sequence would close next
    door.set_power(False)
    door.set_power(True)
    assert door.reference_lost

    door.impulse("relay")
    assert door.state == expected
    assert not door.reference_lost


def test_a_new_travel_time_applies_to_the_rest_of_a_travel(clock, door):
    door.impulse("relay")
    clock.advance(TRAVEL / 2)
    door.set_travel_time(TRAVEL * 2)
    clock.advance(TRAVEL * 0.9)
    assert door.state == "opening"
    clock.advance(TRAVEL * 0.1)
    assert door.state == "open"


def test_a_travel_time_must_be_positive(clock):
    with pytest.raises(ValueError, match="positive"):
        GarageDoor(clock, travel_time=0)


def test_a_travel_time_beyond_the_openers_run_time_limit_is_refused(clock, door):
    # TR10A039-F, section 13.1: the opener stops any travel after about 60 s.
    assert GarageDoor(clock, travel_time=60).travel_time == 60
    with pytest.raises(ValueError, match="run-time limit of 60 s"):
        GarageDoor(clock, travel_time=60.5)
    with pytest.raises(ValueError, match="run-time limit"):
        door.set_travel_time(90)
    assert door.travel_time == TRAVEL
