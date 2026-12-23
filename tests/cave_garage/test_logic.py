"""Rules G1 to G9 and every clause of the arrival rule (concept sections 13.3 and 13.4), on the
pure rules with simulated time. Every test counts the impulses exactly."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.cave_garage.logic import (
    NOTIFY_ARRIVAL,
    NOTIFY_OPEN,
    NOTIFY_PROBLEM,
    NOTIFY_UNREACHABLE,
    Contact,
    Notify,
    Presence,
    Refusal,
    Relay,
    Save,
    Stored,
)
from custom_components.cave_garage.schema import ArrivalConfig
from tests.cave_garage.rules import CAR, PHONE, T0, TRAVEL, Rig, garage_config


def refused(rig: Rig, kind: str) -> str:
    with pytest.raises(Refusal) as caught:
        rig.command(kind)  # type: ignore[arg-type]
    return caught.value.key


def barrier_rig(**kwargs: object) -> Rig:
    return Rig(garage_config(light_barrier=True), **kwargs)  # type: ignore[arg-type]


# --- G1: one impulse per command --------------------------------------------------------------


def test_g1_one_command_sends_one_impulse_and_the_relays_off() -> None:
    rig = Rig()
    rig.ready()
    rig.command("open")
    assert [(i.kind, i.by) for i in rig.impulses] == [("open", "person")]
    assert rig.relay_offs() == 0
    rig.advance(1)  # the Shelly's own off after one second
    assert rig.logic.relay is Relay.OFF
    assert rig.relay_offs() == 0
    rig.advance(1.5)  # then the system's, after the Shelly's should have come (G7)
    assert rig.relay_offs() == 1
    rig.advance(3600)
    assert len(rig.impulses) == 1
    assert not rig.logic.problem


def test_g1_no_further_impulse_for_the_travel_time_whoever_asks() -> None:
    rig = barrier_rig(arrival_opening=True)
    rig.ready()
    rig.command("open")
    rig.advance(TRAVEL - 1)
    assert refused(rig, "close") == "travel_time"
    assert refused(rig, "open") == "travel_time"
    assert len(rig.impulses) == 1
    rig.advance(1)
    rig.command("close")  # one travel time later, with a light barrier
    assert [i.kind for i in rig.impulses] == ["open", "close"]


def test_g1_the_arrival_rule_waits_for_the_travel_time_too() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    rig.advance(20)  # 10 s before the decision
    rig.command("open")
    rig.advance(10)  # the decision falls within the travel time of that impulse
    assert len(rig.impulses) == 1
    assert "a travel time was running" in rig.notified(NOTIFY_ARRIVAL)[-1].message


def test_g1_a_send_that_failed_counts_as_sent() -> None:
    rig = Rig()
    rig.ready()
    rig.relay_follows = False  # the call fails: nothing reaches the device
    rig.door_moves = False
    rig.command("open")
    rig.actions += rig.logic.impulse_failed(rig.now)
    assert refused(rig, "open") == "travel_time"
    assert len(rig.impulses) == 1
    # The check finds out that the door did not move (G2).
    rig.advance(10)
    assert rig.logic.problem


def test_g1_a_refused_command_is_not_kept_for_later() -> None:
    rig = Rig()
    rig.shelly()
    assert refused(rig, "open") == "starting"
    rig.started()
    rig.phone(True)
    assert refused(rig, "open") == "waiting"
    rig.advance(24 * 3600)
    assert rig.impulses == []


def test_g1_nothing_is_repeated_after_a_command_that_failed() -> None:
    rig = Rig()
    rig.ready()
    rig.door_moves = False
    rig.command("open")
    rig.advance(24 * 3600)
    assert len(rig.impulses) == 1


# --- G2: the contact decides, and a contact that disagrees stops everything -------------------


def test_g2_opening_only_for_a_closed_door() -> None:
    rig = Rig(door="open")
    rig.ready()
    assert refused(rig, "open") == "not_closed"
    assert rig.impulses == []


def test_g2_closing_only_for_a_door_that_is_not_closed() -> None:
    rig = barrier_rig()
    rig.ready()
    assert refused(rig, "close") == "closed"
    assert rig.impulses == []


def test_g2_a_door_that_does_not_leave_closed_raises_the_problem_and_stops_everything() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.door_moves = False  # locked by its bar
    rig.command("open")
    rig.advance(9)
    assert not rig.logic.problem
    rig.advance(1)  # open_check, 10 s
    assert rig.logic.problem
    assert "still said closed" in rig.logic.problem[0]
    assert "rule G2" in rig.notified(NOTIFY_PROBLEM)[-1].message
    assert any(isinstance(action, Save) for action in rig.actions)
    rig.advance(TRAVEL)
    assert refused(rig, "open") == "problem"
    # The arrival rule does not open either, and says why.
    rig.leave()
    rig.come_home()
    rig.advance(30)
    assert len(rig.impulses) == 1
    assert "has a problem" in rig.notified(NOTIFY_ARRIVAL)[-1].message
    # A person looked at the door and clears it: commands are carried out again.
    rig.clear()
    assert rig.dismissed(NOTIFY_PROBLEM) == 1
    rig.door_moves = True
    rig.command("open")
    assert len(rig.impulses) == 2


def test_g2_a_door_that_leaves_closed_in_time_raises_nothing() -> None:
    rig = Rig()
    rig.ready()
    rig.command("open")
    rig.advance(3600)
    assert not rig.logic.problem
    assert rig.notified(NOTIFY_PROBLEM) == []
    assert len(rig.impulses) == 1


def test_g2_a_door_not_closed_after_the_travel_time_raises_the_problem() -> None:
    rig = barrier_rig(door="open")
    rig.ready()
    rig.door_moves = False  # it was moving, and the impulse stopped it
    rig.command("close")
    rig.advance(TRAVEL - 1)
    assert not rig.logic.problem
    rig.advance(1)
    assert "did not say closed" in rig.logic.problem[0]
    assert len(rig.impulses) == 1


def test_g2_a_door_closed_after_the_travel_time_raises_nothing() -> None:
    rig = barrier_rig(door="open")
    rig.ready()
    rig.command("close")
    rig.advance(TRAVEL)
    assert rig.door == "closed"
    assert not rig.logic.problem
    assert len(rig.impulses) == 1


@pytest.mark.parametrize("kind", ["open", "close"])
def test_g2_a_contact_that_cannot_be_read_when_the_check_is_due_raises_the_problem(
    kind: str,
) -> None:
    rig = barrier_rig(door="closed" if kind == "open" else "open")
    rig.ready()
    rig.door_moves = False
    rig.command(kind)  # type: ignore[arg-type]
    rig.contact(Contact.UNKNOWN, available=False)
    rig.advance(TRAVEL)
    assert "could not be read" in rig.logic.problem[0]
    assert len(rig.impulses) == 1


def test_g2_a_standing_problem_outlasts_a_restart_until_cleared() -> None:
    rig = Rig()
    rig.ready()
    rig.door_moves = False
    rig.command("open")
    rig.advance(10)
    stored = rig.logic.stored()
    assert stored.problem
    again = Rig(stored=Stored.from_dict(stored.to_dict()), start=rig.now + 60)
    # The UI shows it again after the restart, without a second copy to the phone.
    assert [n.copy for n in again.notified(NOTIFY_PROBLEM)] == [False]
    again.ready()
    assert refused(again, "open") == "problem"
    again.clear()
    again.command("open")
    assert len(again.impulses) == 1


def test_g2_an_unreadable_stored_problem_still_counts() -> None:
    assert Stored.from_dict({"problem": "garbled"}).problem
    assert not Stored.from_dict({"problem": []}).problem
    assert not Stored.from_dict(None).problem


# --- G3: never closes by itself ---------------------------------------------------------------


def test_g3_nothing_but_a_persons_command_closes_the_door() -> None:
    rig = barrier_rig(arrival_opening=True, door="open")
    rig.ready()
    # Everything the system hears over hours, with the door open: arrivals, departures, the
    # contact, the relay, the Shelly gone and back, a restart's worth of start, the open alert.
    for _ in range(3):
        rig.leave()
        rig.come_home()
        rig.advance(600)
        rig.shelly_gone()
        rig.advance(600)
        rig.shelly()
        rig.advance(3600)
    rig.started()
    rig.advance(3 * 3600)
    assert [i for i in rig.impulses if i.kind == "close"] == []
    assert rig.notified(NOTIFY_OPEN)  # it says so, and that it does not close


# --- G4: opens by itself only on arrival ------------------------------------------------------


def test_g4_the_only_impulse_without_a_command_is_the_arrival_rules() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    # Everything but an arrival: a departure, the car, phones, the switch, the Shelly.
    rig.leave()
    rig.advance(3600)
    rig.phone(False)
    rig.phone(True)
    rig.switch(False)
    rig.switch(True)
    rig.shelly_gone()
    rig.advance(60)
    rig.shelly()
    rig.advance(3600)
    assert rig.impulses == []
    rig.come_home()
    rig.advance(30)
    assert [(i.kind, i.by) for i in rig.impulses] == [("open", "arrival")]


# --- G5: no state, no impulse -----------------------------------------------------------------


def test_g5_no_report_yet_means_no_impulse() -> None:
    rig = Rig()
    rig.started()
    rig.phone(True)
    rig.advance(TRAVEL * 3)
    assert refused(rig, "open") == "contact_unknown"
    assert rig.logic.is_closed is None
    assert len(rig.impulses) == 0


@pytest.mark.parametrize("what", ["contact unknown", "contact unavailable", "relay unavailable"])
def test_g5_an_unknown_or_unreachable_shelly_means_no_impulse(what: str) -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    if what == "contact unknown":
        rig.contact(Contact.UNKNOWN)
    elif what == "contact unavailable":
        rig.contact(Contact.UNKNOWN, available=False)
    else:
        rig.relay(Relay.UNKNOWN, available=False)
    assert refused(rig, "open") == "contact_unknown"
    rig.leave()
    rig.come_home()
    rig.advance(30)
    assert rig.impulses == []
    assert "cannot be read" in rig.notified(NOTIFY_ARRIVAL)[-1].message


# --- G6: a start sends nothing, and waits -----------------------------------------------------


def test_g6_after_a_start_nothing_for_one_travel_time() -> None:
    rig = Rig()
    rig.shelly()
    rig.phone(True)
    rig.advance(TRAVEL * 2)  # Home Assistant still starting: the wait counts from its start
    rig.started()
    assert refused(rig, "open") == "waiting"
    rig.advance(TRAVEL - 1)
    assert refused(rig, "open") == "waiting"
    rig.advance(1)
    rig.command("open")
    assert len(rig.impulses) == 1


def test_g6_after_the_shelly_was_unreachable_nothing_for_one_travel_time() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.shelly_gone()
    rig.advance(120)
    rig.shelly()
    assert refused(rig, "open") == "waiting"
    rig.advance(TRAVEL - 1)
    assert refused(rig, "open") == "waiting"
    rig.advance(1)
    # An arrival whose decision falls within that wait does not open, and says why.
    rig.leave()
    rig.come_home()
    rig.advance(15)
    rig.shelly_gone()
    rig.shelly()  # back 15 s before the decision: waits until 5 s after it
    rig.advance(15)
    assert rig.impulses == []
    assert "waiting one travel time" in rig.notified(NOTIFY_ARRIVAL)[-1].message
    rig.advance(TRAVEL)
    rig.command("open")
    assert len(rig.impulses) == 1


def test_g6_nothing_asked_before_a_start_is_carried_out_afterwards() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()  # an arrival pending its settle time ...
    stored = rig.logic.stored()
    # ... and Home Assistant restarts: the new start knows nothing of it.
    again = Rig(stored=stored, arrival_opening=True, start=rig.now + 5)
    again.shelly()
    again.started()
    again.arrival(Presence.HOME, live=False)
    again.condition(True)
    again.advance(3600)
    assert again.impulses == []


# --- G7: the Shelly does nothing of its own ---------------------------------------------------


def test_g7_a_relay_on_without_a_command_raises_the_problem() -> None:
    rig = Rig()
    rig.ready()
    rig.relay(Relay.ON)  # the input switched it (not detached), or a schedule did
    assert "without a command from this system" in rig.logic.problem[0]
    assert len(rig.notified(NOTIFY_PROBLEM)) == 1
    assert refused(rig, "open") == "problem"
    assert rig.impulses == []


def test_g7_a_relay_on_at_the_first_report_raises_the_problem() -> None:
    rig = Rig()
    rig.shelly(relay=Relay.ON)  # on when power returned
    assert rig.logic.problem
    assert len(rig.impulses) == 0


def test_g7_a_shelly_without_its_auto_off_raises_the_problem() -> None:
    """The system's own off comes 2.5 s after the on, when the Shelly's off after one second
    should have come: a relay still on then has no auto-off (G7). The off is sent all the same."""
    rig = Rig()
    rig.ready()
    rig.auto_off = False
    rig.command("open")
    rig.advance(2)
    assert not rig.logic.problem
    assert rig.logic.relay is Relay.ON
    rig.advance(0.5)
    assert "does not switch itself off after one second" in rig.logic.problem[0]
    assert rig.relay_offs() == 1
    assert rig.logic.relay is Relay.OFF  # the system's off switched it off
    assert len(rig.notified(NOTIFY_PROBLEM)) == 1
    assert len(rig.impulses) == 1


def test_g7_a_relay_on_for_longer_than_a_few_seconds_raises_the_problem() -> None:
    rig = Rig()
    rig.ready()
    rig.relay_follows = False
    rig.command("open")
    rig.relay(Relay.ON)  # this system's own on: no problem
    assert not rig.logic.problem
    rig.advance(2.5)  # no auto-off; the system's off goes out, but is lost
    assert rig.relay_offs() == 1
    assert "does not switch itself off" in rig.logic.problem[0]
    rig.advance(2.5)  # relay_on_max, 5 s: the off is sent again
    assert "stayed on for longer than 5 s" in rig.logic.problem[1]
    assert rig.relay_offs() == 2
    assert len(rig.impulses) == 1


def test_g7_a_relay_found_on_is_switched_off() -> None:
    """An off is no impulse: it frees the opener's input (G7)."""
    rig = Rig()
    rig.ready()
    rig.relay(Relay.ON)
    assert rig.logic.problem
    assert rig.relay_offs() == 1
    assert rig.impulses == []


def test_g5_a_relay_whose_state_is_not_known_means_no_impulse() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.relay(Relay.UNKNOWN)  # available, but its state unknown
    assert refused(rig, "open") == "contact_unknown"
    assert rig.impulses == []


def test_g2_a_check_due_at_the_instant_of_a_command_is_decided_first() -> None:
    """With a light barrier, a close at the very instant the previous close's check is due and
    its block ends: the check is decided before the command, so its problem stands (G1, G2)."""
    rig = barrier_rig(door="open")
    rig.ready()
    rig.door_moves = False
    rig.command("close")
    rig.advance(3)  # the pulse and both offs
    rig.now += TRAVEL - 3  # exactly the check's due time, before any tick
    assert refused(rig, "close") == "problem"
    assert "did not say closed" in rig.logic.problem[0]
    assert len(rig.impulses) == 1


def test_g2_a_short_travel_time_holds_the_open_check_to_it() -> None:
    """``travel_time: 5`` without ``open_check``: the check is due when the block ends, so a
    second command cannot come before it (13.5: at most travel_time)."""
    from custom_components.cave_garage.schema import parse

    config = parse(
        {
            "version": 1,
            "relay": "switch.garage",
            "contact": "binary_sensor.garage_input_0",
            "travel_time": 5,
            "phones": PHONE,
        }
    )
    assert config.open_check == timedelta(seconds=5)
    rig = Rig(config)
    rig.ready()
    rig.door_moves = False  # locked: the contact never leaves closed
    rig.command("open")
    for _ in range(4):
        rig.advance(1)
        assert refused(rig, "open") == "travel_time"
    rig.now += 1  # five seconds after the first, before any tick
    assert refused(rig, "open") == "problem"
    assert len(rig.impulses) == 1


def test_g2_a_check_interrupted_by_a_restart_goes_on() -> None:
    """A reload within the check: the check is stored with the impulse and decided after the
    start, once the contact reports or one travel time has passed."""
    rig = Rig()
    rig.ready()
    rig.door_moves = False
    rig.command("open")
    stored = Stored.from_dict(rig.logic.stored().to_dict())
    assert stored.check is not None
    again = Rig(stored=stored, start=rig.now + 3)
    again.ready()
    # Said truthfully: the check was interrupted, and what the door did then is not known.
    assert "was interrupted by a stop" in again.logic.problem[0]
    assert "the contact said closed" in again.logic.problem[0]
    assert again.impulses == []


def test_g2_an_unreadable_stored_check_is_a_problem() -> None:
    stored = Stored.from_dict({"check": "garbled"})
    assert stored.check is None
    assert "could not be read" in stored.problem[0]


def test_g7_this_systems_own_on_and_off_raise_nothing() -> None:
    rig = Rig()
    rig.ready()
    rig.command("open")
    rig.advance(3600)
    assert not rig.logic.problem
    assert len(rig.impulses) == 1


def test_g7_a_second_on_after_this_systems_impulse_is_not_its_own() -> None:
    rig = Rig()
    rig.ready()
    rig.command("open")
    rig.advance(1)
    rig.relay(Relay.ON)  # the input switched it again (in_mode follow, flip or activate)
    assert rig.logic.problem
    assert len(rig.impulses) == 1


# --- G8: it says what it did ------------------------------------------------------------------


def test_g8_the_door_not_closed_for_longer_than_the_configured_time_once_per_opening() -> None:
    rig = Rig()
    rig.ready()
    rig.contact(Contact.NOT_CLOSED)  # the remote opened it
    rig.advance(10 * 60 - 1)
    assert rig.notified(NOTIFY_OPEN) == []
    rig.advance(1)
    assert len(rig.notified(NOTIFY_OPEN)) == 1
    rig.advance(3 * 3600)
    assert len(rig.notified(NOTIFY_OPEN)) == 1
    rig.contact(Contact.CLOSED)
    assert rig.dismissed(NOTIFY_OPEN) == 1
    rig.contact(Contact.NOT_CLOSED)
    rig.advance(10 * 60)
    assert len(rig.notified(NOTIFY_OPEN)) == 2
    assert rig.impulses == []


def test_g8_the_open_door_counts_from_when_it_left_closed_across_a_restart() -> None:
    rig = Rig()
    rig.ready()
    rig.contact(Contact.NOT_CLOSED)
    left = rig.now
    rig.advance(6 * 60)
    stored = Stored.from_dict(rig.logic.stored().to_dict())
    assert stored.left_closed_at == left
    again = Rig(stored=stored, start=rig.now + 60, door="open")
    again.ready()  # the start's wait is one travel time; then 7 min 20 s since it left
    again.advance(left + 10 * 60 - again.now - 1)
    assert again.notified(NOTIFY_OPEN) == []
    again.advance(1)
    assert len(again.notified(NOTIFY_OPEN)) == 1
    # Sent before a restart: not sent again after it, only shown in the UI.
    third = Rig(
        stored=Stored.from_dict(again.logic.stored().to_dict()), start=again.now + 60, door="open"
    )
    assert [n.copy for n in third.notified(NOTIFY_OPEN)] == [False]
    third.ready()
    third.advance(3600)
    assert [n.copy for n in third.notified(NOTIFY_OPEN)] == [False]
    assert len(rig.impulses) == 0


def test_g8_the_shelly_unreachable_for_longer_than_the_configured_time() -> None:
    rig = Rig()
    rig.ready()
    rig.shelly_gone()
    rig.advance(10 * 60 - 1)
    assert rig.notified(NOTIFY_UNREACHABLE) == []
    rig.advance(1)
    assert len(rig.notified(NOTIFY_UNREACHABLE)) == 1
    rig.advance(3600)
    assert len(rig.notified(NOTIFY_UNREACHABLE)) == 1
    rig.shelly()
    assert rig.dismissed(NOTIFY_UNREACHABLE) == 1
    assert len(rig.impulses) == 0


def test_g8_the_arrival_rules_opening_is_always_notified() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    rig.advance(30)
    assert len(rig.impulses) == 1
    assert "opened because a phone arrived" in rig.notified(NOTIFY_ARRIVAL)[-1].message


def test_g8_notifications_carry_only_a_text() -> None:
    assert list(Notify.__dataclass_fields__) == ["key", "message", "copy"]


# --- G9: without sight, only with a light barrier ---------------------------------------------


def test_g9_without_a_light_barrier_closing_is_not_offered() -> None:
    rig = Rig(door="open")
    rig.ready()
    assert refused(rig, "close") == "no_close"
    assert rig.impulses == []


def test_g9_opening_by_command_only_while_a_named_phone_is_at_home() -> None:
    rig = Rig(garage_config(phones=(PHONE, "device_tracker.other")))
    rig.ready()
    rig.phone(False)
    assert refused(rig, "open") == "no_phone_home"
    rig.phone(True, "device_tracker.other")
    rig.command("open")
    assert len(rig.impulses) == 1


def test_g9_with_a_light_barrier_closing_is_offered_and_no_phone_is_needed() -> None:
    rig = Rig(garage_config(light_barrier=True, phones=()), door="open")
    rig.ready()
    rig.command("close")
    assert [i.kind for i in rig.impulses] == ["close"]


def test_g9_an_arrival_entity_of_a_kind_g9_refuses_opens_nothing() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.advance(15 * 60)
    rig.condition(True)
    rig.arrival(Presence.HOME, usable=False)
    rig.advance(30)
    assert rig.impulses == []
    assert rig.notified(NOTIFY_ARRIVAL) == []


# --- The arrival rule, clause by clause (13.4) ------------------------------------------------


def arrived(rig: Rig) -> None:
    rig.advance(30)


def test_arrival_opens_once_after_the_settle_time() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    rig.advance(29)
    assert rig.impulses == []
    rig.advance(1)
    assert len(rig.impulses) == 1
    rig.advance(3600)
    assert len(rig.impulses) == 1


def test_arrival_switched_off_opens_nothing_and_says_nothing() -> None:
    rig = Rig(arrival_opening=False)
    rig.ready()
    rig.leave()
    rig.come_home()
    arrived(rig)
    assert rig.impulses == []
    assert rig.notified(NOTIFY_ARRIVAL) == []


def test_arrival_switched_off_during_the_settle_time_opens_nothing() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    rig.advance(10)
    rig.switch(False)
    arrived(rig)
    assert rig.impulses == []


def test_arrival_after_a_short_absence_opens_nothing() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home(away=10 * 60 - 2)  # a short drop: less than away_for
    arrived(rig)
    assert rig.impulses == []


def test_arrival_after_exactly_the_away_time_opens() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home(away=10 * 60)
    arrived(rig)
    assert len(rig.impulses) == 1


def test_arrival_from_a_state_found_at_a_start_opens_nothing() -> None:
    rig = Rig(arrival_opening=True)
    rig.shelly()
    rig.started()
    rig.arrival(Presence.AWAY, live=False)  # away when Home Assistant started
    rig.advance(3600)
    rig.condition(True)
    rig.arrival(Presence.HOME)
    arrived(rig)
    assert rig.impulses == []


@pytest.mark.parametrize("before", ["from unknown", "unknown in between"])
def test_arrival_from_unknown_or_unavailable_opens_nothing(before: str) -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.advance(3600)
    rig.arrival(Presence.UNKNOWN)
    if before == "unknown in between":
        rig.advance(60)
        rig.arrival(Presence.AWAY)
        rig.advance(60)
    rig.condition(True)
    rig.arrival(Presence.HOME)
    arrived(rig)
    assert rig.impulses == []


def test_arrival_still_home_at_the_end_of_the_settle_time() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    rig.advance(10)
    rig.arrival(Presence.AWAY)  # drove on
    rig.advance(5)
    rig.arrival(Presence.HOME)  # back after a short drop: not an arrival
    arrived(rig)
    assert rig.impulses == []


def test_arrival_needs_every_condition_on() -> None:
    rig = Rig(
        garage_config(arrival=ArrivalConfig(entity=PHONE, conditions=(CAR, "switch.other"))),
        arrival_opening=True,
    )
    rig.ready()
    rig.leave()
    rig.condition(True, "switch.other")
    rig.come_home()
    rig.condition(False, "switch.other")
    arrived(rig)
    assert rig.impulses == []


def test_arrival_with_a_condition_that_is_off_opens_nothing() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave(car=False)
    rig.advance(15 * 60)
    rig.condition(False)
    rig.arrival(Presence.HOME)
    arrived(rig)
    assert rig.impulses == []


def test_arrival_with_a_stale_condition_opens_nothing() -> None:
    """The car was connected when the phone left; its end was never reported (13.4)."""
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave(car=True)
    rig.come_home(report_car=False)
    arrived(rig)
    assert rig.impulses == []
    assert rig.notified(NOTIFY_ARRIVAL) == []


def test_arrival_after_a_round_trip_opens_when_the_condition_is_reported_again() -> None:
    """The car stayed connected all the way; the app reported it again, unchanged."""
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave(car=True)
    rig.advance(15 * 60)
    rig.condition(True)  # unchanged, but reported: last_reported moves
    rig.advance(1)
    rig.arrival(Presence.HOME)
    arrived(rig)
    assert len(rig.impulses) == 1


@pytest.mark.parametrize("order", ["condition first", "arrival first"])
def test_arrival_and_condition_in_either_order(order: str) -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave(car=False)
    rig.advance(15 * 60)
    if order == "condition first":
        rig.condition(True)
        rig.advance(2)
        rig.arrival(Presence.HOME)
    else:
        rig.arrival(Presence.HOME)
        rig.advance(20)
        rig.condition(True)
    rig.advance(30)
    assert len(rig.impulses) == 1


def test_arrival_decides_once_what_becomes_true_afterwards_opens_nothing() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave(car=False)
    rig.advance(15 * 60)
    rig.arrival(Presence.HOME)
    rig.advance(30)  # decided: the condition was not on
    rig.condition(True)
    rig.switch(True)
    rig.advance(3600)
    assert rig.impulses == []


@pytest.mark.parametrize("door", ["not closed", "problem", "contact unknown"])
def test_arrival_with_the_door_not_ready_says_why(door: str) -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    if door == "not closed":
        rig.contact(Contact.NOT_CLOSED)
        expected = "not closed"
    elif door == "problem":
        rig.relay(Relay.ON)
        rig.relay(Relay.OFF)
        expected = "problem"
    else:
        rig.contact(Contact.UNKNOWN)
        expected = "cannot be read"
    rig.come_home()
    arrived(rig)
    assert rig.impulses == []
    assert expected in rig.notified(NOTIFY_ARRIVAL)[-1].message


def test_arrival_repeat_lock() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    arrived(rig)
    assert len(rig.impulses) == 1
    rig.contact(Contact.CLOSED)  # closed by the remote
    rig.door = "closed"
    rig.leave()
    rig.come_home(away=10 * 60 + 60)  # back within 30 min of the opening
    arrived(rig)
    assert len(rig.impulses) == 1
    assert "repeat lock" in rig.notified(NOTIFY_ARRIVAL)[-1].message
    rig.leave()
    rig.come_home(away=20 * 60)  # now more than 30 min after the opening
    arrived(rig)
    assert len(rig.impulses) == 2


def test_arrival_repeat_lock_outlasts_a_restart() -> None:
    rig = Rig(arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.come_home()
    arrived(rig)
    stored = Stored.from_dict(rig.logic.stored().to_dict())
    assert stored.last_arrival_open == rig.now
    again = Rig(stored=stored, arrival_opening=True, start=rig.now + 60)
    again.ready()
    again.leave()
    again.come_home(away=11 * 60)
    arrived(again)
    assert again.impulses == []
    assert "repeat lock" in again.notified(NOTIFY_ARRIVAL)[-1].message


def test_arrival_with_an_inaccurate_location_opens_nothing() -> None:
    rig = Rig(garage_config(light_barrier=True, phones=()), arrival_opening=True)
    rig.ready()
    rig.leave()
    rig.advance(15 * 60)
    rig.condition(True)
    rig.arrival(Presence.HOME, usable=False)  # the fix is worse than max_accuracy
    arrived(rig)
    assert rig.impulses == []


def test_arrival_is_not_tried_without_an_arrival_block() -> None:
    rig = Rig(garage_config(arrival=None), arrival_opening=True)
    rig.ready()
    rig.arrival(Presence.AWAY)
    rig.advance(3600)
    rig.arrival(Presence.HOME)
    rig.advance(3600)
    assert rig.impulses == []


# --- What the entities show -------------------------------------------------------------------


def test_moving_only_within_the_travel_time_of_this_systems_impulse() -> None:
    rig = Rig()
    rig.ready()
    assert rig.logic.moving(rig.now) is None
    rig.command("open")
    assert rig.logic.moving(rig.now) == "open"
    rig.advance(TRAVEL)
    assert rig.logic.moving(rig.now) is None
    assert rig.logic.is_closed is False
    assert len(rig.impulses) == 1


def test_a_refusal_is_kept_for_the_card() -> None:
    rig = Rig(door="open")
    rig.ready()
    refused(rig, "open")
    assert rig.logic.last_refusal is not None
    assert rig.logic.last_refusal.key == "not_closed"
    assert rig.logic.last_refusal.at == rig.now
    assert len(rig.impulses) == 0


def test_the_start_blocks_from_the_moment_the_rules_are_created() -> None:
    rig = Rig(start=T0)
    assert rig.logic.blocked_until == T0 + TRAVEL
    assert rig.logic.blocked_by == "start"
    assert len(rig.impulses) == 0


def test_a_travel_time_is_the_configured_one() -> None:
    rig = Rig(garage_config(travel_time=timedelta(seconds=45)))
    assert rig.logic.travel == 45
    assert len(rig.impulses) == 0


# --- Round 2 of the review --------------------------------------------------------------------


def test_g7_one_corrective_off_and_no_more_for_a_relay_that_switches_itself_on_again() -> None:
    """A Shelly with "automatic on" and no auto-off: every off would be followed by an on, an
    impulse of its own. The system sends its regular off after its impulse and no corrective
    off while the problem stands, so the opener gets two impulses, not one every second."""
    rig = Rig()
    rig.ready()
    rig.auto_off = False
    rig.auto_on = True
    rig.command("open")
    rig.advance(3600)
    assert len(rig.impulses) == 1  # the system's
    assert rig.relay_ons == 2  # the system's and the Shelly's own after the regular off
    assert rig.relay_offs() == 1  # the regular off after the impulse, nothing more
    assert rig.logic.problem


def test_g7_a_relay_found_on_gets_one_corrective_off_until_a_person_clears() -> None:
    rig = Rig()
    rig.ready()
    rig.auto_off = False
    rig.auto_on = True  # every off is answered by an on, an impulse of the Shelly's own
    rig.relay(Relay.ON)
    assert rig.relay_offs() == 1
    rig.advance(3600)
    assert rig.relay_offs() == 1
    assert rig.relay_ons == 1  # the on after the one corrective off; the relay stays on
    # A person looked and clears it: one corrective off is allowed again.
    rig.clear()
    rig.relay(Relay.OFF)
    rig.relay(Relay.ON)
    assert rig.relay_offs() == 2
    assert rig.impulses == []


def test_g7_the_auto_off_check_counts_from_the_relays_own_report() -> None:
    """A report of on that comes 1.6 s late, with the auto-off working, is no problem."""
    rig = Rig()
    rig.ready()
    rig.relay_follows = False
    rig.command("open")
    rig.contact(Contact.NOT_CLOSED)  # the door moves
    rig.advance(1.6)
    rig.relay(Relay.ON)  # this system's own on, reported late
    rig.advance(1)
    rig.relay(Relay.OFF)  # the Shelly's own off, one second after its on
    rig.advance(10)
    assert not rig.logic.problem
    assert rig.relay_offs() == 1  # the regular off, 2.5 s after the report of on
    assert len(rig.impulses) == 1


def test_g2_an_impulse_dropped_before_it_went_out_counts_as_sent_without_a_check() -> None:
    rig = Rig()
    rig.ready()
    rig.relay_follows = False  # the runtime holds the impulse back while its save is written
    rig.command("open")
    rig.actions += rig.logic.storage_failed(rig.now)  # meanwhile a problem arises
    assert not rig.logic.impulse_still_allowed()
    rig.actions += rig.logic.impulse_dropped(rig.now)
    assert rig.logic.check is None
    assert refused(rig, "open") in ("problem", "travel_time")
    rig.advance(60)
    assert len(rig.logic.problem) == 1  # no second, false problem from the check


def test_g2_a_state_that_cannot_be_stored_is_a_standing_problem() -> None:
    rig = Rig()
    rig.ready()
    rig.actions += rig.logic.storage_failed(rig.now)
    assert "cannot be stored" in rig.logic.problem[0]
    rig.actions += rig.logic.storage_failed(rig.now)
    assert len(rig.logic.problem) == 1
    assert refused(rig, "open") == "problem"
    assert rig.impulses == []


def test_g7_at_most_one_corrective_off_between_two_clearings() -> None:
    """A relay found on whose corrective off is lost stays on; at relay_on_max the problem
    grows, but no second corrective off is sent before a person clears the problem."""
    rig = Rig()
    rig.ready()
    rig.relay_follows = False  # the device does not act on the off: it is lost
    rig.relay(Relay.ON)
    assert rig.relay_offs() == 1
    rig.advance(3600)
    assert "stayed on for longer" in rig.logic.problem[-1]
    assert rig.relay_offs() == 1
    rig.clear()
    rig.relay(Relay.OFF)
    rig.relay(Relay.ON)
    assert rig.relay_offs() == 2
    assert rig.impulses == []


# --- A clock that was ahead when the state was stored (issue #255) ----------------------------

AHEAD = 5 * 3600


def test_g8_an_open_door_stored_by_a_clock_ahead_is_alerted_from_the_start() -> None:
    rig = Rig(stored=Stored(left_closed_at=T0 + AHEAD), door="open")
    rig.ready()
    rig.advance(10 * 60 - TRAVEL - 5)
    assert rig.notified(NOTIFY_OPEN) == []
    rig.advance(TRAVEL + 5)
    assert len(rig.notified(NOTIFY_OPEN)) == 1
    assert rig.impulses == []
    assert rig.relay_offs() == 0
    assert rig.relay_ons == 0


def test_g2_a_check_stored_by_a_clock_ahead_is_decided_after_the_start() -> None:
    rig = Rig(stored=Stored(check=("open", T0 + AHEAD, T0 + AHEAD + 10)))
    rig.ready()
    rig.advance(TRAVEL)
    assert "was interrupted by a stop" in rig.logic.problem[0]
    assert rig.impulses == []
    assert rig.relay_offs() == 0
    assert rig.relay_ons == 0
