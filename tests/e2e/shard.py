"""The scenarios in parts that run side by side, each on its own demo (``CAVE_E2E_SHARD``).

The pipeline runs the scenarios of ``test_scenarios.py`` in parallel jobs, each with a demo of its
own (``e2e.yml``). ``CAVE_E2E_SHARD=K/N`` keeps the K-th of N parts. The pipeline waits for the
longest part, so the parts are balanced by how long each scenario takes (``SECONDS``): the
longest scenario first, each to the part with the least time so far. The last part starts with
``LAST_PART_HEAD_START``, the dashboard check that runs before its scenarios. Within a part the
scenarios keep the order written.

Each scenario leaves the home as it found it, so any part of them runs as well as all of them;
together the N parts are every scenario, each exactly once, including those added later, without
a list to keep up to date: a scenario that ``SECONDS`` does not name counts ``DEFAULT_SECONDS``.
(With equal times and no head start the parts would be every N-th scenario, as they were
until December 2026.) Without the variable every scenario runs.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Final

VARIABLE = "CAVE_E2E_SHARD"

# How long each scenario takes on GitHub's runners, in whole seconds, its setup included: the list
# of durations at the end of each part's job log (pytest --durations), rounded; for a scenario
# whose time varies, about the mean (the summer mode's depend on where in a demo day they start,
# the room model takes a step a minute). x86-64 and ARM64 take the same but for that. Measured on
# 27 and 28 December 2026 in eight green runs on main, x86-64 (52161735512, 52164022764,
# 52171909423, 52176284971, 52190719889, 52200644497, 52208027261 and 52226779037). How
# long some scenarios wait depends on what ran before them in their part; the comments beside them
# say so. A name missing here, or a time that no longer fits, only unbalances the parts;
# tests/e2e/test_shard.py fails for a name that is no scenario.
SECONDS: Final[dict[str, float]] = {
    "test_the_demo_starts_with_both_families_under_control": 1,
    "test_every_optional_block_and_file_of_the_demo_is_loaded": 26,
    "test_schedule_moves_rooms_between_comfort_and_eco": 4,
    "test_an_open_window_pauses_the_room_and_closing_it_resumes": 9,
    "test_away_sets_back_every_room_and_coming_home_restores_them": 8,
    "test_guest_mode_keeps_the_home_occupied_after_everybody_has_left": 15,
    "test_boost_heats_for_its_duration_and_then_ends": 16,
    "test_the_room_sensor_feeds_the_thermostats": 1,
    "test_a_slow_fritz_thermostat_is_waited_for_not_resent_to": 42,
    "test_a_dial_turned_on_a_thermostat_becomes_the_rooms_override": 25,
    "test_a_zigbee_thermostat_that_goes_offline_is_brought_in_line_when_it_returns": 4,
    "test_a_fritz_thermostat_that_goes_offline_is_brought_in_line_when_it_returns": 13,
    "test_the_demos_garage_door_opens_through_home_assistant": 20,
    "test_leaving_now_switches_both_lamps_off_and_back_home_switches_none_on": 3,
    # The laundry's scenario runs both demo cycles (about three minutes) to their notifications,
    # which come 90 seconds after each end, seen up to a poll late.
    "test_both_machines_run_their_cycles_to_one_notification_each_and_are_emptied": 273,
    "test_the_demos_portasplit_cools_the_bedroom_through_home_assistant": 42,
    "test_the_arrival_rule_opens_once_and_not_twice": 153,
    # About 30 more straight after the arrival's scenario: it waits for the end of the repeat lock.
    "test_a_restart_of_home_assistant_sends_no_impulse[closed]": 34,
    "test_a_restart_of_home_assistant_sends_no_impulse[open]": 54,
    # The release file is read every 30 seconds: the first scenario of the update in a part waits
    # up to that long for it, about half of it counted with each of the four. A check is
    # asked for at most once a minute: after the check for updates in the same part, the user
    # who is not an administrator waits most of a minute, otherwise not at all.
    "test_the_update_entry_shows_the_servers_release_file": 13,
    "test_an_install_that_nobody_takes_ends_after_60_seconds": 72,
    "test_home_assistants_check_for_updates_writes_one_check_request": 15,
    "test_a_user_who_is_not_an_administrator_may_check_but_not_install": 20,
    "test_home_assistant_cannot_make_a_device_node": 1,
    "test_readings_from_the_dashboard_change_the_costs": 3,
    "test_the_estimate_and_the_calculator_on_the_demo": 1,
    "test_the_allocator_received_by_radio_reaches_the_costs": 1,
    "test_the_cooling_costs_on_the_demo": 1,
    "test_a_warm_spell_switches_the_heating_off_across_a_restart_and_a_cold_one_back_on": 283,
    # About 271 seconds, and up to 90 more when the demo or Home Assistant started shortly before
    # (as in all eight runs, hence the mean): it begins in the heating season, which is known only
    # after a demo day with values.
    "test_a_missing_outdoor_temperature_switches_nothing_off_and_a_hand_off_survives_the_cold": 320,
    "test_a_window_opened_in_the_living_room_shows_as_minutes_open": 230,
    "test_the_demos_air_conditioner_is_cooled_by_the_rules": 268,
    # About 48 seconds more straight after the scenario of the rules: the unit has just been
    # switched off and stays off for its min_off.
    "test_a_restart_of_home_assistant_sends_nothing_to_a_cooling_unit": 64,
    "test_the_pre_heat_switch_is_turned_on_and_off_by_a_service_call": 1,
}
# A scenario not measured yet: about what a scenario that waits for a rule's time takes.
DEFAULT_SECONDS: Final = 30.0
# The dashboard in a browser, before the scenarios of the last part (e2e.yml): the whole step of
# the job log, 276 to 303 s in the same runs, without the cards' own tests, which are in the job
# `home`. While they were in this step it took up to 13 minutes against the 75 seconds counted here,
# and the last part took twice as long as the others. So whatever is added to the step is counted
# here too.
LAST_PART_HEAD_START: Final = 291.0


def parse(spec: str) -> tuple[int, int]:
    """``"K/N"`` as ``(K, N)``, with 1 <= K <= N; anything else is an error."""
    match = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s*", spec)
    if not match:
        raise ValueError(f"{VARIABLE} must be K/N, such as 1/2; got {spec!r}")
    part, parts = int(match[1]), int(match[2])
    if not 1 <= part <= parts:
        raise ValueError(f"{VARIABLE}={spec}: the part must be from 1 to {parts}")
    return part, parts


def seconds(name: str) -> float:
    """How long the scenario ``name`` (with its parameters, as pytest names it) takes."""
    return SECONDS.get(name, DEFAULT_SECONDS)


def plan[T](
    items: Sequence[T], parts: int, weight: Callable[[T], float], head_start: float = 0.0
) -> list[set[int]]:
    """The indices of ``items`` in each of ``parts`` parts.

    The longest item first (the earlier of two equal ones first), each to the part with the
    least so far (the lower-numbered of two equal ones); the last part starts at ``head_start``.
    """
    loads = [0.0] * parts
    loads[-1] = head_start
    chosen: list[set[int]] = [set() for _ in range(parts)]
    for index in sorted(range(len(items)), key=lambda i: -weight(items[i])):
        part = min(range(parts), key=lambda p: loads[p])
        chosen[part].add(index)
        loads[part] += weight(items[index])
    return chosen


def select[T](
    items: Sequence[T],
    spec: str,
    weight: Callable[[T], float] = lambda _: 1.0,
    head_start: float = 0.0,
) -> tuple[list[T], list[T]]:
    """The items of part ``spec`` and the others, each in the order given."""
    part, parts = parse(spec)
    kept = plan(items, parts, weight, head_start)[part - 1]
    return (
        [item for index, item in enumerate(items) if index in kept],
        [item for index, item in enumerate(items) if index not in kept],
    )
