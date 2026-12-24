"""A dryer's short run (concept section 17.3, L15), only with ``tell_short_run``: a run too short
to be one whose machine still is on. Times and powers are invented."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_mock_service

from custom_components.cave_laundry.logic import HOLD, StoredMachine
from custom_components.cave_laundry.schema import ConfigError, parse
from tests.cave_laundry.rig import T0, Rig, machine
from tests.cave_laundry.test_integration import (
    DRYER_POWER,
    FILE,
    Home,
    home,  # noqa: F401  (a fixture)
)

MIN = 60.0
STANDBY = 2.0


def dryer(*, tell: bool = True, **thresholds: Any) -> Rig:
    """A dryer behind a plug that reports within seconds."""
    config = replace(machine("dryer", 10.0, **thresholds), tell_short_run=tell)
    return Rig(config, refresh=10.0)


def run(
    rig: Rig,
    start: float,
    minutes: float = 40,
    *,
    standby: float = STANDBY,
    until: float = 10 * MIN,
) -> float:
    """A program of ``minutes``, then ``standby``, and time up to ``until`` after its end.
    Returns the end."""
    end = start + minutes * MIN
    rig.power(start, 2000.0)
    rig.power(end, standby)
    rig.at(end + until)
    return end


def messages(rig: Rig) -> list[str]:
    return [str(note.message) for _, note in rig.notifications()]


# --- L15: a run too short to be one -------------------------------------------------------------

CHECK = (
    "Trockner ended after 8 min. Either the laundry is dry already, or it stopped: check the "
    "door, the water container and the lint filter."
)
DRY = "Trockner ended after 8 min: the laundry is probably dry already."


def test_a_short_run_of_a_dryer_that_stays_on_is_told_once() -> None:
    rig = dryer()
    end = run(rig, T0, 8, until=5 * MIN - 1)
    assert messages(rig) == []
    rig.at(end + 3600)
    ((at, note),) = rig.notifications()
    assert at == end + 5 * MIN
    assert note.message == CHECK
    assert note.tv is True
    assert note.buttons == ()
    # No run: idle, and it is not listed and counts for nothing (L3, Y6).
    assert rig.state == "idle"
    assert rig.logic.run.finished is None
    assert rig.logic.duration() is None


@pytest.mark.parametrize(("after", "said"), [(5 * MIN, DRY), (3600, DRY), (3601, CHECK)])
def test_a_short_run_soon_after_a_done_one_is_probably_a_dry_load(after: float, said: str) -> None:
    rig = dryer()
    end = run(rig, T0)
    rig.actions.clear()
    run(rig, end + after, 8)
    assert messages(rig) == [said]
    # A second one in a row is still within the hour of the done run, or not.
    rig.actions.clear()
    run(rig, end + after + 20 * MIN, 8)
    assert messages(rig) == [CHECK if after + 20 * MIN > 3600 else DRY]


def test_the_end_of_the_done_run_outlasts_a_restart() -> None:
    rig = dryer()
    end = run(rig, T0)
    data = rig.logic.stored().to_dict()
    again = Rig(rig.config, refresh=10.0, stored=StoredMachine.from_dict(data, end + 20 * MIN))
    run(again, end + 20 * MIN, 8)
    assert messages(again) == [DRY]


def test_a_stopped_run_is_no_done_one() -> None:
    rig = dryer()
    run(rig, T0)
    rig.switch(T0 + 3600, True)
    rig.power(T0 + 3600, 2000.0)
    rig.switch(T0 + 3600 + 20 * MIN, False)
    rig.power(T0 + 3600 + 20 * MIN, 0.0)
    rig.at(T0 + 3600 + 30 * MIN)
    assert rig.state == "stopped"
    rig.switch(T0 + 3600 + 31 * MIN, True)
    rig.actions.clear()
    run(rig, T0 + 3600 + 32 * MIN, 8)
    assert messages(rig) == [CHECK]


def test_the_short_runs_message_goes_after_twelve_hours() -> None:
    rig = dryer()
    end = run(rig, T0, 8)
    told = end + 5 * MIN
    rig.at(told + HOLD - 1)
    assert rig.dismissed() == []
    rig.at(told + HOLD)
    assert rig.dismissed() == [told + HOLD]
    rig.power(told + HOLD + 3600, 2000.0)
    rig.at(told + HOLD + 3700)
    assert rig.dismissed() == [told + HOLD]


def test_without_the_key_a_short_run_says_nothing() -> None:
    rig = dryer(tell=False)
    run(rig, T0, 8)
    assert rig.state == "idle"
    assert messages(rig) == []


def test_the_next_run_withdraws_the_message() -> None:
    rig = dryer()
    run(rig, T0, 8)
    assert rig.dismissed() == []
    rig.power(T0 + 3600, 2000.0)
    rig.at(T0 + 3600 + MIN)
    assert rig.state == "running"
    assert rig.dismissed() == [T0 + 3600 + MIN]


def test_a_dryer_that_starts_again_before_the_message_is_due_says_nothing() -> None:
    """And the count begins anew: the message of a second stop counts from the first start."""
    rig = dryer(min_run=20 * MIN)
    rig.power(T0, 2000.0)
    rig.power(T0 + 5 * MIN, STANDBY)
    rig.power(T0 + 9 * MIN, 2000.0)
    rig.at(T0 + 11 * MIN)
    assert messages(rig) == []
    rig.power(T0 + 12 * MIN, STANDBY)
    rig.at(T0 + 17 * MIN - 1)
    assert messages(rig) == []
    rig.at(T0 + 17 * MIN)
    assert messages(rig)[0].startswith("Trockner ended after 12 min.")


@pytest.mark.parametrize("watts", [0.0, 0.4])
def test_a_dryer_switched_off_was_stopped_on_purpose(watts: float) -> None:
    rig = dryer(off_power=1.0)
    rig.power(T0, 2000.0)
    rig.power(T0 + 8 * MIN, watts)
    rig.at(T0 + 3600)
    assert rig.state == "idle"
    assert messages(rig) == []


@pytest.mark.parametrize("back_on", [False, True])
def test_a_plug_switched_off_says_nothing_of_a_short_run(back_on: bool) -> None:
    rig = dryer()
    rig.switch(T0 - 1, True)
    rig.power(T0, 2000.0)
    rig.at(T0 + 7 * MIN)
    rig.switch(T0 + 8 * MIN, False)
    rig.power(T0 + 8 * MIN, 0.0)
    if back_on:
        rig.switch(T0 + 9 * MIN, True)
    rig.at(T0 + 3600)
    assert rig.state == "idle"
    assert messages(rig) == []


def test_a_plug_already_off_when_the_run_is_judged_says_nothing() -> None:
    rig = dryer()
    rig.power(T0, 2000.0)
    rig.at(T0 + 7 * MIN)
    rig.power(T0 + 8 * MIN, STANDBY)
    rig.logic.live.switch_on = False
    rig.at(T0 + 3600)
    assert messages(rig) == []


def turning(rig: Rig, minutes: float, watts: float, first: float) -> None:
    """A program of ``minutes``, then a turn of five seconds a minute from ``first`` seconds after
    its end, up to twelve minutes after it, and time."""
    end = T0 + minutes * MIN
    rig.power(T0, 2000.0)
    rig.power(end, STANDBY)
    for number in range(12):
        rig.power(end + first + number * MIN, watts)
        rig.power(end + first + number * MIN + 5, STANDBY)
    rig.at(T0 + 3600)


@pytest.mark.parametrize("watts", [150.0, 450.0])
def test_a_short_run_is_told_whether_or_not_the_drum_turns_afterwards(watts: float) -> None:
    """A turn says nothing either way, also one above start_power. Before min_run each turn
    begins L3's waiting anew, so the length told is that up to the last turn before it."""
    rig = dryer()
    turning(rig, 3, watts, 40)
    assert messages(rig) == [CHECK.replace("8 min", "10 min")]


def test_turns_across_min_run_make_a_short_program_a_done_one() -> None:
    """The limit of the old rule: a turn that begins before min_run and ends after it."""
    rig = dryer()
    turning(rig, 3, 150.0, 57)
    assert messages(rig) == ["Trockner is done: 10 min, energy not known."]


def test_a_dryer_switched_off_gets_no_short_run_to_keep() -> None:
    """Nothing was told, so there is no message to withdraw."""
    rig = dryer(off_power=1.0)
    rig.power(T0, 2000.0)
    rig.power(T0 + 8 * MIN, 0.0)
    rig.at(T0 + 3600)
    assert rig.logic.run.short_told is None
    rig.power(T0 + 7200, 2000.0)
    rig.at(T0 + 7300)
    assert rig.dismissed() == []


def test_stored_moments_of_the_short_run_ahead_of_now_count_as_now() -> None:
    data = {**StoredMachine().to_dict(), "done_at": T0 + 500, "short_told": T0 + 900}
    stored = StoredMachine.from_dict(data, T0)
    assert (stored.done_at, stored.short_told) == (T0, T0)


@pytest.mark.parametrize("gap", [MIN, 2.5 * MIN])
def test_a_short_run_with_readings_missing_says_nothing(gap: float) -> None:
    """When it stood still is not known, and after a long gap the plug was away (L5, L6)."""
    rig = dryer()
    rig.power(T0, 2000.0)
    rig.power(T0 + 7 * MIN, None)
    rig.power(T0 + 7 * MIN + gap, STANDBY)
    rig.at(T0 + 3600)
    assert messages(rig) == []
    assert rig.state == "idle"


def test_a_short_run_during_which_the_plug_was_away_says_nothing() -> None:
    """Even when the program is heard drawing again afterwards (L6)."""
    rig = dryer()
    rig.power(T0, 2000.0)
    rig.power(T0 + MIN, None)
    rig.power(T0 + 4 * MIN, 1900.0)
    rig.power(T0 + 8 * MIN, STANDBY)
    rig.at(T0 + 3600)
    assert rig.state == "idle"
    assert messages(rig) == []


def test_nothing_ends_while_the_power_is_unknown() -> None:
    rig = dryer()
    rig.power(T0, 2000.0)
    rig.power(T0 + 8 * MIN, STANDBY)
    rig.power(T0 + 9 * MIN, None)
    rig.at(T0 + 3600)
    assert rig.state == "running"
    assert messages(rig) == []


def test_after_a_restart_a_short_run_says_nothing() -> None:
    rig = dryer()
    rig.power(T0, 2000.0)
    rig.at(T0 + 2 * MIN)
    data = rig.logic.stored().to_dict()
    again = Rig(rig.config, refresh=10.0, stored=StoredMachine.from_dict(data, T0 + 8 * MIN))
    again.power(T0 + 8 * MIN, STANDBY)
    again.at(T0 + 3600)
    assert messages(again) == []


def test_a_gap_before_the_program_draws_again_hides_nothing() -> None:
    rig = dryer()
    rig.power(T0, 2000.0)
    rig.power(T0 + 2 * MIN, None)
    rig.power(T0 + 2 * MIN + 30, 1900.0)
    rig.power(T0 + 8 * MIN, STANDBY)
    rig.at(T0 + 3600)
    assert messages(rig) == [CHECK]


def test_without_the_key_the_end_of_a_run_is_as_ever() -> None:
    rig = dryer(tell=False)
    run(rig, T0)
    assert rig.state == "done"
    assert messages(rig) == ["Trockner is done: 40 min, energy not known."]


# --- the file ------------------------------------------------------------------------------------


def _file(machine_id: str, value: object, **keys: Any) -> dict[str, Any]:
    entry = {"id": machine_id, "name": "M", "power": "sensor.m_power", "max_power": 3000}
    return {"version": 1, "refresh": 10, "machines": [{**entry, "tell_short_run": value, **keys}]}


def test_the_key_is_off_unless_given_and_a_dryers_only() -> None:
    assert parse(_file("dryer", True)).machines[0].tell_short_run is True
    assert parse(_file("dryer", False)).machines[0].tell_short_run is False
    assert parse(FILE).machines[1].tell_short_run is False
    for value, machine_id, says in (
        (True, "washing_machine", "is for a dryer only"),
        ("yes please", "dryer", "must be true or false"),
    ):
        with pytest.raises(ConfigError) as error:
            parse(_file(machine_id, value))
        (problem,) = error.value.errors
        assert 'Field "machines[0].tell_short_run"' in problem
        assert says in problem


def test_the_key_needs_a_start_after_longer_than_the_plugs_refresh() -> None:
    """A turn held for a refresh must not count as a run (L2)."""
    slow = {**_file("dryer", True), "refresh": "00:02:00"}
    for start_after in (None, "00:02:00"):
        entry = dict(slow["machines"][0])
        if start_after:
            entry["start_after"] = start_after
        with pytest.raises(ConfigError) as error:
            parse({**slow, "machines": [entry]})
        (problem,) = error.value.errors
        assert 'Field "machines[0].tell_short_run"' in problem
        assert "longer than refresh (120 seconds)" in problem
        assert problem.endswith('write for example start_after: "00:03:00".')
        assert ("(its default)" in problem) is (start_after is None)
    entry = {**slow["machines"][0], "start_after": "00:03:00"}
    assert parse({**slow, "machines": [entry]}).machines[0].tell_short_run is True
    # A washing machine is told once that the key is not for it.
    with pytest.raises(ConfigError) as error:
        parse({**_file("washing_machine", True), "refresh": "00:02:00"})
    (problem,) = error.value.errors
    assert "for a dryer only" in problem
    # Without the key, a slow plug needs nothing.
    entry = {**slow["machines"][0], "tell_short_run": False}
    assert parse({**slow, "machines": [entry]}).machines[0].tell_short_run is False


# --- in Home Assistant ---------------------------------------------------------------------------


async def test_a_short_run_is_told_and_is_no_run(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    hass_storage: dict[str, Any],
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    washer, tumbler = FILE["machines"]
    await home.start(
        {
            **FILE,
            "refresh": 10,
            "recipients": ["notify.mobile_app_one", "notify.mobile_app_two"],
            "machines": [washer, {**tumbler, "tell_short_run": True}],
        }
    )
    await home.power(2000.0, then=60, entity=DRYER_POWER)
    await home.tick(7 * MIN)
    await home.power(2.0, then=6 * MIN, entity=DRYER_POWER)

    sensor = "sensor.cave_laundry_dryer"
    assert [call.data["notify_service"] for call in sent] == [
        "notify.mobile_app_one",
        "notify.mobile_app_two",
    ]
    assert [call.data.get("tv", False) for call in sent] == [True, False]
    assert sent[0].data["message"].startswith("Trockner ended after 8 min.")
    assert "actions" not in sent[0].data
    assert home.state(sensor) == "idle"
    assert home.attribute(sensor, "duration") is None
    assert hass_storage.get("cave_laundry.runs", {}).get("data", {}).get("runs", []) == []
