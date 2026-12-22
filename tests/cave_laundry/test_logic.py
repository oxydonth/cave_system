"""The rules of concept section 17.3 in the pure module (``logic.py``), on the simulator's scripted
cycles seen through a box that refreshes every two minutes, and on hand-made readings."""

from __future__ import annotations

from dataclasses import replace

import pytest

from cave_sim.fritz.cycles import (
    DRYER,
    DRYER_CREASE_END,
    DRYER_PROGRAM_END,
    WASHING_MACHINE,
    WASHING_MACHINE_DELAYED,
    WASHING_MACHINE_END,
    Cycle,
)
from custom_components.cave_laundry.logic import (
    HOLD,
    MIN_LOSS,
    REMINDERS,
    Dismiss,
    MachineLogic,
    Notify,
    Phase,
    Reason,
    Save,
    StoredMachine,
    duration_text,
    emptied_action,
)
from tests.cave_laundry.rig import T0, Rig, energy_seen, machine, seen

MIN = 60.0
REFRESH = 120.0
POLL = 30.0
# Every alignment of the box's refresh and Home Assistant's poll with the cycle's start.
PHASES = [(box, poll) for box in range(0, 120, 20) for poll in (0, 10, 25)]


def _washer(box_phase: float, poll_phase: float, *, delayed: bool = False) -> Rig:
    cycle = WASHING_MACHINE_DELAYED if delayed else WASHING_MACHINE
    rig = Rig()
    start = T0 + 3600
    readings = seen(cycle, start, start + 3 * 3600, box_phase=box_phase, poll_phase=poll_phase)
    rig.play(readings)
    rig.at(start + 3 * 3600)
    return rig


# --- L2 and L3 on the scripted cycles ----------------------------------------------------------


@pytest.mark.parametrize(("box_phase", "poll_phase"), PHASES)
def test_a_washing_machine_cycle_is_done_once_after_its_end(
    box_phase: float, poll_phase: float
) -> None:
    """Its pauses of up to four minutes end no run; it is done stop_after after its end, as one
    notification with its duration and energy."""
    start = T0 + 3600
    rig = _washer(box_phase, poll_phase)
    done = rig.notifications()
    assert len(done) == 1, done
    moment, note = done[0]
    run = rig.logic.run
    assert run.phase is Phase.DONE
    assert run.started is not None
    assert run.finished is not None
    # Seen up to a refresh and a poll late.
    assert start <= run.started <= start + REFRESH + POLL
    assert start + WASHING_MACHINE_END <= run.finished <= start + WASHING_MACHINE_END + 150
    assert moment == run.finished + 10 * MIN
    assert note.message.startswith("Waschmaschine is done: 1 h ")
    assert note.buttons == ((emptied_action("washing_machine", moment), "Emptied"),)


@pytest.mark.parametrize(("box_phase", "poll_phase"), PHASES[::4])
def test_a_delayed_start_starts_the_run_when_the_program_starts(
    box_phase: float, poll_phase: float
) -> None:
    """Waiting at 1.5 W with its display on is below start_power: the run starts with the
    program, 30 minutes later, and its duration does not count the wait."""
    start = T0 + 3600
    rig = _washer(box_phase, poll_phase, delayed=True)
    run = rig.logic.run
    assert run.started is not None
    assert start + 1800 <= run.started <= start + 1800 + REFRESH + POLL
    assert len(rig.notifications()) == 1


@pytest.mark.parametrize(("box_phase", "poll_phase"), PHASES)
def test_the_dryers_crease_protection_starts_no_run_and_delays_no_done(
    box_phase: float, poll_phase: float
) -> None:
    """After the program the drum turns at 150 W every five minutes for two hours, each turn
    seen for a refresh or not at all: done comes stop_after after the program's end as seen, and
    no turn starts a run or a second notification."""
    start = T0 + 3600
    rig = Rig(machine("dryer"))
    readings = seen(
        DRYER, start, start + DRYER_CREASE_END + 3600, box_phase=box_phase, poll_phase=poll_phase
    )
    rig.play(readings)
    rig.at(start + DRYER_CREASE_END + 3600)
    done = rig.notifications()
    assert len(done) == 1, done
    run = rig.logic.run
    assert run.finished is not None
    end_seen = next(moment for moment, watts in readings if moment > start + 3000 and watts < 5.0)
    assert run.finished == end_seen
    assert done[0][0] == end_seen + 5 * MIN
    assert rig.state == "done"
    assert rig.dismissed() == []


def test_some_alignments_see_the_crease_protections_turns() -> None:
    """The test above sees the turns in some alignments of the refresh, as a real box would."""
    start = T0 + 3600
    turns = [
        sum(
            1
            for moment, watts in seen(
                DRYER, start, start + DRYER_CREASE_END, box_phase=box, poll_phase=poll
            )
            if watts == 150.0 and moment > start + DRYER_PROGRAM_END
        )
        for box, poll in PHASES
    ]
    assert max(turns) >= 10
    assert min(turns) == 0


def test_a_crease_turn_seen_at_the_moment_done_falls_due_does_not_delay_it() -> None:
    """Rule L3: a rise after min_run that is not yet longer than ignore_short does not hold the
    end back."""
    rig = Rig(machine("dryer"))
    rig.power(T0, 2000.0)
    rig.power(T0 + 60 * MIN, 1.0)
    rig.power(T0 + 64 * MIN, 150.0)  # seen for a refresh, across the end at 65 minutes
    rig.at(T0 + 65 * MIN)
    assert rig.state == "done"
    assert [moment for moment, _ in rig.notifications()] == [T0 + 65 * MIN]


def test_a_pause_shorter_than_stop_after_ends_no_run() -> None:
    """Also when the program goes on in the last second of stop_after: a rise that reaches
    start_power holds the end back until it is longer than ignore_short."""
    rig = Rig()
    rig.power(T0, 200.0)
    rig.power(T0 + 20 * MIN, 2.0)
    rig.at(T0 + 29 * MIN)
    assert rig.state == "running"
    rig.power(T0 + 29 * MIN + 59, 250.0)
    # Woken at the moment stop_after is reached (another machine's timer, for one): still running.
    rig.logic.tick(T0 + 30 * MIN)
    assert rig.state == "running"
    rig.power(T0 + 50 * MIN, 0.8)
    rig.at(T0 + 59 * MIN)
    assert rig.notifications() == []
    rig.at(T0 + 60 * MIN)
    assert len(rig.notifications()) == 1
    assert "50 min" in rig.notifications()[0][1].message


def test_a_rise_longer_than_ignore_short_ends_the_waiting() -> None:
    """After min_run a rise that lasts longer than ignore_short is the program going on: the
    waiting begins anew when the power falls again."""
    rig = Rig(machine("dryer"))
    rig.power(T0, 2000.0)
    rig.power(T0 + 30 * MIN, 1.0)
    rig.power(T0 + 31 * MIN, 150.0)
    rig.power(T0 + 35 * MIN, 1.0)  # four minutes: longer than ignore_short's three
    rig.at(T0 + 40 * MIN - 1)
    assert rig.state == "running"
    rig.at(T0 + 40 * MIN)
    assert rig.state == "done"
    assert rig.logic.run.finished == T0 + 35 * MIN


def test_before_min_run_any_rise_ends_the_waiting() -> None:
    rig = Rig(machine("dryer", min_run=30 * MIN))
    rig.power(T0, 2000.0)
    rig.power(T0 + 5 * MIN, 1.0)
    rig.power(T0 + 7 * MIN, 400.0)  # before min_run: not ignored, however short
    rig.power(T0 + 8 * MIN, 1.0)
    rig.at(T0 + 12 * MIN)
    assert rig.state == "running"


def test_a_run_shorter_than_min_run_notifies_nothing() -> None:
    rig = Rig()
    rig.power(T0, 200.0)
    rig.power(T0 + 9 * MIN, 0.5)
    rig.at(T0 + 30 * MIN)
    assert rig.state == "idle"
    assert rig.notifications() == []
    assert Notify not in rig.kinds()


def test_a_reading_shorter_than_start_after_starts_nothing() -> None:
    rig = Rig(machine(start_after=3 * MIN))
    rig.power(T0, 500.0)
    rig.power(T0 + 2 * MIN, 0.5)
    rig.at(T0 + 10 * MIN)
    assert rig.state == "idle"
    rig.power(T0 + 11 * MIN, 500.0)
    rig.at(T0 + 14 * MIN)
    assert rig.state == "running"
    assert rig.logic.run.started == T0 + 11 * MIN


# --- L5 and L6 --------------------------------------------------------------------------------


def test_a_loss_shorter_than_a_refresh_neither_ends_nor_starts_a_run() -> None:
    rig = Rig()
    rig.power(T0, 200.0)
    rig.power(T0 + 20 * MIN, None)
    rig.at(T0 + 20 * MIN + 100)
    assert rig.state == "running"
    rig.power(T0 + 20 * MIN + 100, 0.5)
    rig.at(T0 + 40 * MIN)
    assert rig.state == "done", "not stopped: the loss was shorter than a refresh"
    assert "is done" in rig.notifications()[0][1].message
    # While idle, a loss starts nothing either.
    rig.power(T0 + 50 * MIN, None)
    rig.at(T0 + 60 * MIN)
    assert rig.state == "done"


def test_the_waiting_begins_again_when_the_power_reads_again() -> None:
    """Rule L5: nothing ends while the power is unknown; L3 counts from the next reading."""
    rig = Rig()
    rig.power(T0, 200.0)
    rig.power(T0 + 20 * MIN, 0.5)
    rig.power(T0 + 25 * MIN, None)
    rig.at(T0 + 40 * MIN)
    assert rig.state == "running"
    rig.power(T0 + 40 * MIN, 0.5)
    rig.at(T0 + 49 * MIN)
    assert rig.state == "running"
    rig.at(T0 + 50 * MIN)
    assert rig.state == "stopped"


def test_a_loss_longer_than_a_refresh_ends_the_run_as_stopped() -> None:
    rig = Rig()
    rig.power(T0, 200.0)
    rig.power(T0 + 20 * MIN, None)
    rig.power(T0 + 20 * MIN + REFRESH + 1, 200.0)
    rig.power(T0 + 40 * MIN, 0.5)
    rig.at(T0 + 50 * MIN)
    assert rig.state == "stopped"
    assert rig.logic.run.reason is Reason.UNREACHABLE
    ((moment, note),) = rig.notifications()
    assert moment == T0 + 50 * MIN
    assert note.message == (
        "Waschmaschine may have stopped before its program ended: its plug could not be reached "
        "from 00:20 to 00:22, and a power cut cannot be told from a lost connection. "
        "It ran 40 min, energy not known."
    )
    assert note.buttons == ((emptied_action("washing_machine", moment), "Emptied"),)


def test_an_unknown_power_at_the_start_is_no_loss() -> None:
    """Home Assistant starting shows the plug as unknown until it has read it: that is no loss
    of the plug (L6), whatever it takes."""
    rig = Rig(stored=StoredMachine(phase=Phase.RUNNING, started=T0))
    rig.power(T0 + 20 * MIN, None)
    rig.power(T0 + 30 * MIN, 0.5)
    rig.at(T0 + 40 * MIN)
    assert rig.state == "done"


def test_a_plug_switched_off_during_a_run_ends_it_as_stopped() -> None:
    rig = Rig()
    rig.switch(T0, True)
    rig.power(T0, 200.0)
    rig.switch(T0 + 30 * MIN, False)
    rig.power(T0 + 31 * MIN, 0.0)
    rig.at(T0 + 41 * MIN)
    assert rig.state == "stopped"
    assert rig.logic.run.reason is Reason.SWITCHED_OFF
    note = rig.notifications()[0][1]
    assert "its plug was switched off during the run. It ran 31 min" in note.message


def test_an_energy_counter_that_goes_down_gives_an_unknown_energy() -> None:
    rig = Rig()
    rig.energy(T0 - MIN, 0.5)
    rig.power(T0, 200.0)
    rig.energy(T0 + 10 * MIN, 0.8)
    rig.energy(T0 + 20 * MIN, 0.1)  # reset, or paired again
    rig.energy(T0 + 30 * MIN, 1.2)  # above the start again: 0.7 kWh would look plausible
    rig.power(T0 + 40 * MIN, 0.5)
    rig.at(T0 + 50 * MIN)
    assert rig.logic.run.energy is None
    assert rig.notifications()[0][1].message == "Waschmaschine is done: 40 min, energy not known."


def test_the_energy_counts_from_the_reading_when_the_power_reached_start_power() -> None:
    start = T0 + 3600
    rig = Rig()
    readings = seen(WASHING_MACHINE, start, start + 2 * 3600)
    moments = sorted({moment for moment, _ in readings} | {start + 7200})
    rig.energy(start - 3 * MIN, energy_seen(WASHING_MACHINE, start, start - 3 * MIN))
    for moment in moments:
        rig.energy(moment, energy_seen(WASHING_MACHINE, start, moment))
        rig.power(moment, dict(readings).get(moment, rig.logic.watts))
    used = rig.logic.run.energy
    assert used is not None
    assert used == pytest.approx(WASHING_MACHINE.energy_wh(0, WASHING_MACHINE_END) / 1000, abs=0.01)
    assert "0.7 kWh" in rig.notifications()[0][1].message


# --- L7 ---------------------------------------------------------------------------------------


def test_a_restart_during_a_run_keeps_its_start_and_its_energy() -> None:
    rig = Rig()
    rig.energy(T0 - MIN, 12.0)
    rig.power(T0, 2000.0)
    rig.energy(T0 + 20 * MIN, 12.5)
    data = rig.logic.stored().to_dict()
    # Home Assistant stops, and starts again 15 minutes later.
    restored = StoredMachine.from_dict(data, T0 + 35 * MIN)
    again = Rig(stored=restored, now=T0 + 35 * MIN)
    assert again.state == "running"
    again.energy(T0 + 35 * MIN, 12.8)
    again.power(T0 + 35 * MIN, 0.5)
    again.at(T0 + 45 * MIN)
    assert again.state == "done"
    assert again.logic.run.started == T0
    assert again.notifications()[0][1].message == "Waschmaschine is done: 35 min, 0.8 kWh."


def test_after_a_restart_the_waiting_begins_again() -> None:
    restored = StoredMachine.from_dict(
        StoredMachine(phase=Phase.RUNNING, started=T0).to_dict(), T0 + 30 * MIN
    )
    rig = Rig(stored=restored, now=T0 + 30 * MIN)
    rig.power(T0 + 30 * MIN, 0.5)
    rig.at(T0 + 39 * MIN)
    assert rig.state == "running"
    rig.at(T0 + 40 * MIN)
    assert rig.state == "done"


def test_a_done_machine_stays_done_across_a_restart_with_its_reminders() -> None:
    rig = Rig(machine(remind_after=30 * MIN))
    rig.power(T0, 200.0)
    rig.power(T0 + 30 * MIN, 0.5)
    rig.at(T0 + 70 * MIN)  # done at 40, reminded at 70
    data = rig.logic.stored().to_dict()
    again = Rig(machine(remind_after=30 * MIN), stored=StoredMachine.from_dict(data, T0 + 80 * MIN))
    again.power(T0 + 80 * MIN, 0.5)
    assert again.state == "done"
    again.at(T0 + 200 * MIN)
    assert [moment for moment, _ in again.notifications()] == [T0 + 100 * MIN, T0 + 130 * MIN]


def test_stored_moments_ahead_of_now_count_as_now_and_damage_is_refused() -> None:
    data = StoredMachine(phase=Phase.RUNNING, started=T0 + 3600, energy_start=1.0).to_dict()
    assert StoredMachine.from_dict(data, T0).started == T0
    with pytest.raises(ValueError, match="boiling"):
        StoredMachine.from_dict({"phase": "boiling"}, T0)
    with pytest.raises(ValueError, match="without its start"):
        StoredMachine.from_dict({"phase": "running"}, T0)
    with pytest.raises(ValueError, match="without its end"):
        StoredMachine.from_dict({"phase": "done", "started": T0}, T0)
    with pytest.raises(ValueError, match="not a number"):
        StoredMachine.from_dict({"phase": "idle", "started": "yesterday"}, T0)


# --- L4 ---------------------------------------------------------------------------------------


def _done(rig: Rig) -> float:
    rig.power(T0, 200.0)
    rig.power(T0 + 30 * MIN, 0.5)
    rig.at(T0 + 40 * MIN)
    assert rig.state == "done"
    return T0 + 40 * MIN


def test_without_remind_after_there_is_no_reminder_and_done_is_idle_after_twelve_hours() -> None:
    rig = Rig()
    ended = _done(rig)
    rig.at(ended + HOLD - 1)
    assert len(rig.notifications()) == 1
    assert rig.state == "done"
    rig.at(ended + HOLD)
    assert rig.state == "idle"
    assert rig.dismissed() == [ended + HOLD]


def test_reminders_repeat_at_most_three_times() -> None:
    rig = Rig(machine(remind_after=20 * MIN))
    ended = _done(rig)
    rig.at(ended + 5 * 3600)
    moments = [moment for moment, _ in rig.notifications()]
    assert moments == [ended + k * 20 * MIN for k in range(REMINDERS + 1)]
    assert all(note.message.startswith("Reminder: ") for _, note in rig.notifications()[1:])


def test_emptied_ends_the_reminders_and_removes_the_notification() -> None:
    rig = Rig(machine(remind_after=20 * MIN))
    ended = _done(rig)
    rig.at(ended + 25 * MIN)
    assert rig.logic.emptied(ended + 25 * MIN) == [Dismiss("washing_machine"), Save()]
    rig.at(ended + 5 * 3600)
    assert len(rig.notifications()) == 2
    assert rig.state == "idle"
    assert rig.logic.emptied(ended + 6 * 3600) == []


def test_the_phone_button_empties_only_the_run_it_was_sent_for() -> None:
    rig = Rig()
    ended = _done(rig)
    assert rig.logic.press(ended, emptied_action("washing_machine", ended - 1)) is None
    assert rig.logic.press(ended, emptied_action("dryer", ended)) is None
    assert rig.logic.press(ended, "CAVE_HEATING_WINDOW_STOP:bath|1") is None
    assert rig.logic.press(ended, emptied_action("washing_machine", ended)) == [
        Dismiss("washing_machine"),
        Save(),
    ]
    assert rig.state == "idle"


def test_the_next_run_makes_a_done_machine_running_and_removes_its_notification() -> None:
    rig = Rig()
    ended = _done(rig)
    rig.power(ended + 60 * MIN, 200.0)
    rig.at(ended + 62 * MIN)
    assert rig.state == "running"
    assert rig.dismissed() == [ended + 61 * MIN]
    assert rig.logic.run.reminders == 0
    assert rig.logic.run.energy is None


def test_an_idle_machine_with_an_unknown_power_shows_unknown() -> None:
    rig = Rig()
    assert rig.state is None
    rig.power(T0, 0.5)
    assert rig.state == "idle"
    rig.power(T0 + MIN, None)
    assert rig.state is None


# --- L8 ---------------------------------------------------------------------------------------


def test_a_power_above_the_limit_for_two_refreshes_raises_the_problem_and_nothing_else() -> None:
    rig = Rig(replace(machine(), max_power=2300.0))
    rig.power(T0, 2450.0)
    rig.logic.tick(T0 + REFRESH + 1)  # woken by something else after one refresh: not yet
    assert not rig.logic.problem
    rig.at(T0 + 2 * REFRESH - 1)
    assert not rig.logic.problem
    rig.at(T0 + 2 * REFRESH)
    assert rig.logic.problem
    overload = rig.notifications("washing_machine_overload")
    assert len(overload) == 1
    assert "carries more than its limit of 2300 W (2450 W)" in overload[0][1].message
    # Within the limit for less than two refreshes keeps it, two refreshes end it.
    rig.power(T0 + 5 * MIN, 1500.0)
    rig.power(T0 + 8 * MIN, 2400.0)
    rig.power(T0 + 9 * MIN, 1500.0)
    rig.at(T0 + 9 * MIN + 2 * REFRESH - 1)
    assert rig.logic.problem
    rig.at(T0 + 9 * MIN + 2 * REFRESH)
    assert not rig.logic.problem
    assert len(rig.notifications("washing_machine_overload")) == 1
    # Rule L1: the rules only tell and store; nothing of theirs can switch a plug.
    assert rig.kinds() <= {Notify, Dismiss, Save}


def test_the_texts() -> None:
    assert duration_text(102 * MIN) == "1 h 42 min"
    assert duration_text(42 * MIN) == "42 min"
    assert duration_text(120 * MIN) == "2 h"
    assert duration_text(29) == "0 min"


def test_a_new_machine_starts_idle_with_nothing_due() -> None:
    logic = MachineLogic(machine(), REFRESH)
    assert logic.next_wakeup() is None
    assert logic.stored() == StoredMachine()


# --- A fast plug and a slow one (review of #204) -----------------------------------------------

# A wash in drum turns: water at 150 W, heating at 2 kW for 15 minutes, then 30 minutes of turns
# of 15 seconds at 150 W with stops of 5 seconds at 2 W between them, then standby.
TURNS = Cycle(
    "turns",
    tuple(
        [(0.0, 150.0), (60.0, 2000.0)]
        + [
            (960.0 + 20 * k + offset, watts)
            for k in range(90)
            for offset, watts in ((0, 150.0), (15, 2.0))
        ]
        + [(960.0 + 20 * 90, 0.8)]
    ),
)
TURNS_END = 960.0 + 20 * 90 - 5  # the last turn's end: the waiting begins at its stop
# A plug on Wi-Fi reports its power at once: Home Assistant is pushed every change.
FAST, PUSH = 10.0, 1.0


@pytest.mark.parametrize(("refresh", "poll"), [(FAST, PUSH), (REFRESH, POLL)])
def test_drum_turns_with_short_stops_end_no_run_with_either_plug(
    refresh: float, poll: float
) -> None:
    """With the defaults for the plug's refresh, every turn the plug shows ends L3's waiting: the
    machine is done once, after the last turn, not in the middle of the wash, and starts no second
    run. With a fast plug the turns are seen as they are; with a FRITZ!Box most fall between two
    refreshes."""
    start = T0 + 3600
    for box in (0.0, 3.0, 7.0):
        rig = Rig(machine(refresh=refresh), refresh=refresh)
        rig.play(seen(TURNS, start, start + 3 * 3600, refresh=refresh, poll=poll, box_phase=box))
        rig.at(start + 3 * 3600)
        told = rig.notifications()
        assert len(told) == 1, (refresh, box, [moment - start for moment, _ in told])
        assert told[0][0] - start >= TURNS_END + rig.config.thresholds.stop_after.total_seconds()
        assert rig.state == "done"


def test_the_fast_plugs_defaults_are_derived_from_its_refresh() -> None:
    """Half a refresh for the washing machine, shorter than its turns; for the dryer a turn of
    its crease protection held for a refresh, with stop_after longer."""
    washer, dryer = machine(refresh=FAST), machine("dryer", refresh=FAST)
    assert washer.thresholds.ignore_short.total_seconds() == 5
    assert washer.thresholds.stop_after.total_seconds() == 600
    assert dryer.thresholds.ignore_short.total_seconds() == 70
    assert dryer.thresholds.stop_after.total_seconds() == 300
    assert machine(refresh=REFRESH).thresholds == machine().thresholds  # the FRITZ!Box's


@pytest.mark.parametrize(("box", "poll"), [(0.0, 0.0), (3.0, 0.5), (7.0, 0.2)])
def test_the_dryers_crease_protection_with_a_fast_plug(box: float, poll: float) -> None:
    """Every turn is seen, for 20 seconds: none starts a run or holds the end back."""
    start = T0 + 3600
    rig = Rig(machine("dryer", refresh=FAST), refresh=FAST)
    readings = seen(
        DRYER,
        start,
        start + DRYER_CREASE_END + 600,
        refresh=FAST,
        poll=PUSH,
        box_phase=box,
        poll_phase=poll,
    )
    assert sum(watts == 150.0 for _, watts in readings) >= 20
    rig.play(readings)
    rig.at(start + DRYER_CREASE_END + 600)
    ((moment, _),) = rig.notifications()
    assert moment - start <= DRYER_PROGRAM_END + 300 + FAST + PUSH


def test_a_short_wifi_gap_of_a_fast_plug_ends_no_run_and_a_long_one_stops_it() -> None:
    """Rule L6 with a fast plug: a reconnect of a minute or so is no loss (at least MIN_LOSS);
    one longer than that ends the run as stopped."""
    short = Rig(machine(refresh=FAST), refresh=FAST)
    short.power(T0, 200.0)
    short.power(T0 + 20 * MIN, None)
    short.power(T0 + 20 * MIN + 75, 200.0)  # Home Assistant tries again every 60 seconds
    short.power(T0 + 40 * MIN, 0.5)
    short.at(T0 + 51 * MIN)
    assert short.state == "done"
    long = Rig(machine(refresh=FAST), refresh=FAST)
    long.power(T0, 200.0)
    long.power(T0 + 20 * MIN, None)
    long.power(T0 + 20 * MIN + MIN_LOSS + 1, 200.0)
    long.power(T0 + 40 * MIN, 0.5)
    long.at(T0 + 51 * MIN)
    assert long.state == "stopped"
    assert long.logic.run.reason is Reason.UNREACHABLE


def test_the_twelve_hours_and_a_new_start_falling_due_together_start_the_run() -> None:
    """A late wake-up (a server that was suspended) at which the done machine's 12 hours have
    passed and a new run has lasted start_after: the new run runs, and only the old notification
    is removed."""
    rig = Rig()
    ended = _done(rig)
    rig.logic.power(ended + HOLD - 30, 2000.0)
    actions = rig.logic.tick(ended + HOLD + 40)
    assert rig.state == "running"
    assert rig.logic.run.started == ended + HOLD - 30
    assert actions.count(Dismiss("washing_machine")) == 1


# --- L4: switched off (off_power) -------------------------------------------------------------

# Two refreshes of the default plug.
TWICE = 2 * REFRESH


def _finished(rig: Rig, on: float = 2.0) -> float:
    """A run whose machine stays on at ``on`` W; the moment it is told done."""
    rig.power(T0, 200.0)
    rig.power(T0 + 30 * MIN, on)
    rig.at(T0 + 40 * MIN)
    assert rig.state == "done"
    return T0 + 40 * MIN


def _off(**thresholds: float) -> Rig:
    return Rig(machine(off_power=1.0, **thresholds))


def test_a_machine_switched_off_is_idle_after_two_refreshes_and_reminds_no_more() -> None:
    rig = _off(remind_after=20 * MIN)
    ended = _finished(rig)
    rig.power(ended + 5 * MIN, 0.0)
    rig.at(ended + 5 * MIN + TWICE - 1)
    # Woken before that (another machine's timer, for one): one refresh is not enough.
    assert rig.logic.tick(ended + 5 * MIN + TWICE - 1) == []
    assert rig.state == "done"
    assert rig.dismissed() == []
    rig.at(ended + 5 * MIN + TWICE)
    assert rig.state == "idle"
    assert rig.logic.since == ended + 5 * MIN + TWICE
    assert rig.dismissed() == [ended + 5 * MIN + TWICE]
    rig.at(ended + HOLD + 3600)
    assert len(rig.notifications()) == 1
    assert rig.dismissed() == [ended + 5 * MIN + TWICE]


def test_a_reading_at_off_power_is_on_and_one_short_dip_does_nothing() -> None:
    rig = _off()
    ended = _finished(rig, on=1.0)
    rig.power(ended + 5 * MIN, 0.0)
    rig.power(ended + 5 * MIN + TWICE - 1, 1.0)
    rig.at(ended + 60 * MIN)
    assert rig.state == "done"
    # The two refreshes count from the next fall, not from the dip.
    rig.power(ended + 60 * MIN, 0.0)
    rig.at(ended + 60 * MIN + TWICE - 1)
    assert rig.state == "done"
    rig.at(ended + 60 * MIN + TWICE)
    assert rig.state == "idle"


@pytest.mark.parametrize("on", [0.0, 0.9])
def test_a_machine_below_off_power_from_the_moment_it_is_done_stays_done(on: float) -> None:
    rig = _off()
    ended = _finished(rig, on=on)
    rig.power(ended + 5 * MIN, 0.0)
    rig.at(ended + 3 * 3600)
    assert rig.state == "done"
    assert rig.dismissed() == []


def test_a_machine_on_only_until_it_is_told_done_stays_done() -> None:
    """A machine that switches itself off within stop_after: nobody was told yet."""
    rig = _off()
    rig.power(T0, 200.0)
    rig.power(T0 + 30 * MIN, 2.0)
    rig.power(T0 + 35 * MIN, 0.0)
    rig.at(T0 + 3 * 3600)
    assert rig.state == "done"
    assert rig.dismissed() == []


def test_switched_on_again_after_done_and_off_is_idle() -> None:
    rig = _off()
    ended = _finished(rig, on=0.0)
    rig.power(ended + 10 * MIN, 2.0)
    rig.power(ended + 11 * MIN, 0.0)
    rig.at(ended + 11 * MIN + TWICE)
    assert rig.state == "idle"


def test_an_unknown_reading_is_neither_off_nor_on() -> None:
    rig = _off()
    ended = _finished(rig, on=0.0)
    rig.power(ended + MIN, None)
    rig.power(ended + 2 * MIN, 0.0)
    rig.at(ended + 30 * MIN)
    assert rig.state == "done"  # nothing seen on

    rig = _off()
    ended = _finished(rig)
    rig.power(ended + MIN, None)
    rig.at(ended + 30 * MIN)
    assert rig.state == "done"  # unknown is not off
    rig.power(ended + 30 * MIN, 0.0)
    rig.power(ended + 31 * MIN, None)
    rig.at(ended + 60 * MIN)
    assert rig.state == "done"
    rig.power(ended + 60 * MIN, 0.0)  # the two refreshes begin again
    rig.at(ended + 60 * MIN + TWICE - 1)
    assert rig.state == "done"
    rig.at(ended + 60 * MIN + TWICE)
    assert rig.state == "idle"


def test_a_stopped_machine_that_is_switched_off_is_idle_too() -> None:
    rig = _off()
    rig.power(T0, 200.0)
    rig.switch(T0 + MIN, False)
    rig.switch(T0 + 2 * MIN, True)
    rig.power(T0 + 30 * MIN, 2.0)
    rig.at(T0 + 40 * MIN)
    assert rig.state == "stopped"
    rig.power(T0 + 45 * MIN, 0.0)
    rig.at(T0 + 45 * MIN + TWICE)
    assert rig.state == "idle"


def test_a_new_run_starts_over() -> None:
    """Neither what was seen on nor a fall under way reaches the next run."""
    rig = _off()
    ended = _finished(rig)
    rig.power(ended + MIN, 0.0)
    rig.power(ended + 2 * MIN, 200.0)  # the next run, before two refreshes
    rig.at(ended + 3 * MIN)
    assert rig.state == "running"
    rig.power(ended + 30 * MIN, 0.0)  # switches itself off at its end
    rig.at(ended + 3 * 3600)
    assert rig.state == "done"
    assert len(rig.notifications()) == 2


def test_the_run_after_a_machine_was_switched_off_starts_over() -> None:
    rig = _off()
    ended = _finished(rig)
    rig.power(ended + MIN, 0.0)
    rig.at(ended + 10 * MIN)
    assert rig.state == "idle"
    rig.power(ended + 20 * MIN, 200.0)
    rig.power(ended + 50 * MIN, 0.0)  # switches itself off at its end
    rig.at(ended + 3 * 3600)
    assert rig.state == "done"


def _restarted(rig: Rig, at: float, data: dict[str, object] | None = None) -> Rig:
    data = rig.logic.stored().to_dict() if data is None else data
    return Rig(machine(off_power=1.0), stored=StoredMachine.from_dict(data, at), now=at)


def test_a_restart_keeps_that_it_was_seen_on_and_begins_the_two_refreshes_again() -> None:
    rig = _off()
    ended = _finished(rig)
    rig.power(ended + MIN, 0.0)
    again = _restarted(rig, ended + 30 * MIN)
    again.power(ended + 30 * MIN, 0.0)
    again.at(ended + 30 * MIN + TWICE - 1)
    assert again.state == "done"
    again.at(ended + 30 * MIN + TWICE)
    assert again.state == "idle"


def test_a_restart_does_not_make_up_a_machine_seen_on() -> None:
    rig = _off()
    ended = _finished(rig, on=0.0)
    again = _restarted(rig, ended + MIN)
    again.power(ended + MIN, 0.0)
    again.at(ended + 3 * 3600)
    assert again.state == "done"


def test_a_reading_seen_on_is_saved_and_state_stored_without_it_loads() -> None:
    rig = _off()
    ended = _finished(rig, on=0.0)
    saves = rig.saves()
    rig.power(ended + MIN, 2.0)
    assert rig.saves() == saves + 1
    assert _restarted(rig, ended + 2 * MIN).logic.run.seen_on

    data = rig.logic.stored().to_dict()
    del data["seen_on"]
    old = _restarted(rig, ended + 2 * MIN, data)
    old.power(ended + 2 * MIN, 0.0)
    old.at(ended + 3 * 3600)
    assert old.state == "done"
    with pytest.raises(ValueError, match="seen_on"):
        StoredMachine.from_dict({**data, "seen_on": 1}, ended)


def test_without_off_power_switching_off_changes_nothing() -> None:
    rig = Rig()
    ended = _finished(rig)
    rig.power(ended + MIN, 0.0)
    rig.at(ended + HOLD - 1)
    assert rig.state == "done"
    assert rig.dismissed() == []
    assert not rig.logic.run.seen_on
