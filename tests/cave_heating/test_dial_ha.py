"""A turn at the dial of a thermostat that shows a corrected target (concept sections 5.5 and
5.13, work package 113; decided by the owner on 27 December 2026): it counts from what the
thermostat showed, so that a turn down makes the room cooler and a turn up warmer.

The living room is wanted at 21 °C. Its thermostat takes 8 to 28 °C, as a FRITZ! one.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_heating.const import DOMAIN
from custom_components.cave_heating.correction import Correction
from custom_components.cave_heating.limits import Limits
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.test_correction_ha import (
    LIVING,
    MIN,
    SEC,
    SENSOR,
    TRV,
    attributes,
    begin,
    steps,
    targets,
)
from tests.cave_heating.test_full_warmup_ha import remember

SECOND = "climate.wohnzimmer_heizung_2"


async def corrected(
    home: FakeHome, freezer: FrozenDateTimeFactory, offset: float = 5.0, **fields: Any
) -> FakeThermostat:
    """The living room at 19 °C, its thermostat sent and showing 21 °C and ``offset``."""
    trv = await begin(home, freezer, sensor_correction_max=5.0, **fields)
    await steps(home, freezer, 1)
    await correct(home, freezer, offset)
    assert trv.target_temperature == 21.0 + offset
    assert room_target(home) == 21.0
    trv.commands.clear()
    return trv


async def correct(home: FakeHome, freezer: FrozenDateTimeFactory, offset: float) -> None:
    correction = home.runtime().rooms["living_room"].correction
    assert correction is not None
    correction.offset = offset
    home.runtime().evaluate()
    await home.advance(freezer, 5 * SEC)


async def turn(
    home: FakeHome, freezer: FrozenDateTimeFactory, trv: FakeThermostat, dial: float
) -> None:
    """A turn at the dial, and the time it takes to settle."""
    trv.turn_dial(dial)
    await home.advance(freezer, 50 * SEC)


async def set_app(hass: HomeAssistant, value: float) -> None:
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": value}, blocking=True
    )


def room_target(home: FakeHome) -> float:
    return float(attributes(home)["temperature"])


@pytest.mark.parametrize(
    ("offset", "dial", "wanted"),
    [
        (5.0, 24.0, 19.0),
        (5.0, 28.0 - 0.5, 22.5),
        (5.0, 25.5, 20.5),
        (2.0, 26.0, 24.0),
        (2.0, 14.0, 12.0),
        # The thermostat warmer than the room sensor says: a negative correction.
        (-2.0, 21.0, 23.0),
        (-2.0, 17.0, 19.0),
        (0.0, 19.0, 19.0),
    ],
)
async def test_a_turn_counts_from_what_the_thermostat_showed(
    home: FakeHome, freezer: FrozenDateTimeFactory, offset: float, dial: float, wanted: float
) -> None:
    trv = await corrected(home, freezer, offset)
    await turn(home, freezer, trv, dial)
    shown = attributes(home)
    assert (shown["temperature"], shown["reason"]) == (wanted, "override")
    assert shown["sensor_correction"] == offset
    # The display stays where it was turned to, and nothing is sent.
    await home.advance(freezer, 5 * MIN)
    assert (trv.target_temperature, targets(trv)) == (dial, [])
    assert room_target(home) == wanted


async def test_turns_one_after_another(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    trv = await corrected(home, freezer)
    for dial in (25.5, 23.0, 24.0):  # in one go
        trv.turn_dial(dial)
        await home.advance(freezer, 20 * SEC)
    assert room_target(home) == 21.0, "still settling"
    await home.advance(freezer, 30 * SEC)
    assert room_target(home) == 19.0
    for dial, wanted in ((25.0, 20.0), (22.0, 17.0), (27.0, 22.0)):  # each settled
        await turn(home, freezer, trv, dial)
        assert room_target(home) == wanted
    assert targets(trv) == []


async def test_a_turn_through_what_is_wanted_meanwhile_still_counts_from_the_start(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The correction moves while the dial is being turned, and the dial passes the new value."""
    trv = await corrected(home, freezer)
    trv.turn_dial(25.0)
    await home.advance(freezer, SEC)
    await correct(home, freezer, 3.0)
    trv.turn_dial(24.0)
    await home.advance(freezer, SEC)
    await turn(home, freezer, trv, 23.0)
    assert room_target(home) == 18.0


async def test_a_turn_back_to_what_was_shown_changes_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    trv.turn_dial(23.0)
    await home.advance(freezer, 10 * SEC)
    await turn(home, freezer, trv, 26.0)
    assert (room_target(home), attributes(home)["reason"]) == (21.0, "comfort")
    assert targets(trv) == []


async def test_a_late_echo_of_an_own_command_is_no_turn(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    trv.delay = 4 * MIN
    for offset in (4.0, 3.0):
        await correct(home, freezer, offset)
    assert targets(trv) == [25.0, 24.0]
    await home.advance(freezer, 10 * MIN)
    assert trv.target_temperature == 24.0
    assert (room_target(home), attributes(home)["reason"]) == (21.0, "comfort")
    # And what it shows now is what the next turn counts from.
    await turn(home, freezer, trv, 25.0)
    assert room_target(home) == 22.0


@pytest.mark.parametrize("arrives", [False, True])
async def test_a_turn_while_a_command_is_on_its_way_counts_from_what_was_shown(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, arrives: bool
) -> None:
    """26 °C stood for 21 °C when the dial was turned, whatever is on its way."""
    trv = await corrected(home, freezer)
    trv.delay, trv.deaf = 2 * MIN, not arrives
    await set_app(hass, 17.0)
    await correct(home, freezer, 3.0)
    assert targets(trv)[-1] == 20.0
    await turn(home, freezer, trv, 24.0)
    assert room_target(home) == 19.0
    trv.delay, trv.deaf = timedelta(0), False
    # The command arrives after the turn: the thermostat is brought back to where it was turned.
    await home.advance(freezer, 6 * MIN)
    assert (room_target(home), trv.target_temperature) == (19.0, 24.0)


async def test_a_command_that_arrives_while_the_turn_settles_is_not_read_as_a_turn(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """22 °C shown, 26 °C on its way for the same 21 °C: it replaces what was turned."""
    trv = await corrected(home, freezer, 1.0)
    trv.delay = 15 * SEC
    await correct(home, freezer, 5.0)
    trv.turn_dial(20.0)
    await home.advance(freezer, 20 * SEC)
    assert trv.target_temperature == 26.0
    await home.advance(freezer, MIN)
    assert (room_target(home), attributes(home)["reason"]) == (21.0, "comfort")
    await turn(home, freezer, trv, 24.0)
    assert room_target(home) == 19.0


async def test_a_new_room_target_shown_by_the_same_figure(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """21 °C and 5 K, then 22 °C and 4 K: nothing is sent, and a turn counts from the 22 °C."""
    trv = await corrected(home, freezer)
    correction = home.runtime().rooms["living_room"].correction
    assert correction is not None
    correction.offset = 4.0
    await set_app(hass, 22.0)
    await home.advance(freezer, 5 * SEC)
    assert (room_target(home), targets(trv)) == (22.0, [])
    await turn(home, freezer, trv, 24.0)
    assert room_target(home) == 20.0


async def test_a_thermostat_that_was_away_counts_from_the_correction_wanted_now(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """It came back with another target and has not answered: what it showed is not known."""
    trv = await corrected(home, freezer)
    trv.set_available(False)
    await home.advance(freezer, SEC)
    await correct(home, freezer, 3.0)
    trv.deaf = True
    trv._attr_native_target_temperature = 23.0
    trv.set_available(True)
    await home.advance(freezer, 6 * MIN)
    await turn(home, freezer, trv, 25.0)
    assert room_target(home) == 22.0


async def test_a_turn_between_two_commands_counts_from_the_one_that_arrived(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    trv.deaf = True
    await correct(home, freezer, 3.0)
    await correct(home, freezer, 1.0)
    trv.turn_dial(24.0)  # the first of the two arrives, by itself
    await home.advance(freezer, SEC)
    await turn(home, freezer, trv, 25.0)
    assert room_target(home) == 22.0


async def test_a_turn_of_a_thermostat_that_refuses_is_the_moment_to_try_again(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """As before: never adopted (concept section 5.5)."""
    trv = await corrected(home, freezer)
    trv.refuse = "Summer mode active"
    await correct(home, freezer, 4.0)
    trv.refuse = None
    trv.commands.clear()
    await turn(home, freezer, trv, 23.0)
    assert (room_target(home), attributes(home)["reason"]) == (21.0, "comfort")
    assert targets(trv) == [25.0]


async def test_a_target_clamped_at_the_maximum_shows_less_correction(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """26 °C and 5 K are 28 °C at the thermostat: a turn to 27 °C asks for 1 K less."""
    trv = await corrected(home, freezer)
    await set_app(hass, 26.0)
    await home.advance(freezer, 5 * SEC)
    assert trv.target_temperature == 28.0
    trv.commands.clear()
    await turn(home, freezer, trv, 27.0)
    assert room_target(home) == 25.0
    assert attributes(home)["sensor_correction"] == 2.0
    assert (trv.target_temperature, targets(trv)) == (27.0, []), "not back to 28 °C"


async def test_the_room_target_stays_within_what_the_thermostat_takes(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    await turn(home, freezer, trv, 10.0)
    assert room_target(home) == 8.0
    assert (trv.target_temperature, targets(trv)) == (10.0, [])
    await turn(home, freezer, trv, 13.0)
    assert room_target(home) == 8.0, "5 K less than the 13 °C shown"
    await turn(home, freezer, trv, 14.0)
    assert room_target(home) == 9.0


THERE_AND_BACK = [
    [(8.0, 8.0), (26.0, 21.0)],
    [(10.0, 8.0), (26.0, 21.0)],
    [(8.0, 8.0), (12.0, 8.0), (14.0, 9.0), (8.0, 8.0), (28.0, 23.0), (26.0, 21.0)],
    [(28.0, 23.0), (27.5, 22.5), (28.0, 23.0), (26.0, 21.0)],
    [(25.0, 20.0), (23.0, 18.0), (25.0, 20.0), (26.0, 21.0)],
]
BELOW = [
    [(28.0, 28.0), (19.0, 21.0)],
    [(8.0, 10.0), (27.0, 28.0), (25.0, 27.0), (19.0, 21.0)],
]


@pytest.mark.parametrize("settled", [False, True])
@pytest.mark.parametrize(
    ("offset", "full", "turns"),
    [(5.0, full, turns) for turns in THERE_AND_BACK for full in (False, True)]
    + [(-2.0, False, turns) for turns in BELOW],
)
async def test_there_and_back_is_where_it_was(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    offset: float,
    turns: list[tuple[float, float]],
    full: bool,
    settled: bool,
) -> None:
    """Neither the lowest nor the highest figure is special: 8 °C and 28 °C count as any."""
    if full:
        trv = await warming(home, freezer)
    else:
        trv = await corrected(home, freezer, offset)
    shown = trv.target_temperature
    for dial, wanted in turns:
        if settled:
            await turn(home, freezer, trv, dial)
            if not full:  # there the display falls once the room is warm enough
                assert (room_target(home), trv.target_temperature) == (wanted, dial)
        else:
            trv.turn_dial(dial)
            await home.advance(freezer, 2 * SEC)
    await home.advance(freezer, MIN)
    assert (room_target(home), trv.target_temperature) == (21.0, shown)
    assert targets(trv) == [] or (full and settled)


async def test_click_by_click_to_both_ends_and_back(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    dial = 26.0
    for end in (28.0, 8.0, 26.0):
        while dial != end:
            dial += 0.5 if end > dial else -0.5
            trv.turn_dial(dial)
            await home.advance(freezer, SEC)
        await home.advance(freezer, 50 * SEC)
        assert room_target(home) == max(dial - 5.0, 8.0)
    assert targets(trv) == []


@pytest.mark.parametrize("full", [False, True])
@pytest.mark.parametrize("down", [8.0, 10.0])
async def test_a_restart_between_there_and_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, down: float, full: bool
) -> None:
    trv = await (warming if full else corrected)(home, freezer)
    await turn(home, freezer, trv, down)
    await restart(hass, home, freezer)
    await home.advance(freezer, 6 * MIN)  # until then no report is a turn (section 5.5)
    assert (room_target(home), trv.target_temperature) == (8.0, down)
    await turn(home, freezer, trv, 26.0)
    assert (room_target(home), trv.target_temperature) == (21.0, 26.0)


async def test_a_room_at_the_maximum_as_the_warm_up_leaves_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """22 °C and 6 K are 28 °C, the highest figure: half a degree down and up again."""
    trv = await begin(home, freezer, sensor_correction_max=6.0)
    await steps(home, freezer, 1)
    await set_app(hass, 22.0)
    await correct(home, freezer, 6.0)
    assert trv.target_temperature == 28.0
    for dial, wanted in ((27.5, 21.5), (28.0, 22.0)):
        await turn(home, freezer, trv, dial)
        assert (room_target(home), trv.target_temperature) == (wanted, dial)


@pytest.mark.parametrize("back", [25.0, 26.0])
async def test_a_turn_down_that_ends_the_warm_up_can_be_taken_back(
    home: FakeHome, freezer: FrozenDateTimeFactory, back: float
) -> None:
    """The display falls with the full target, and the old figure is not 26 °C for the room."""
    trv = await warming(home, freezer)
    await reading(home, freezer, 20.0)
    await turn(home, freezer, trv, 25.0)
    await home.advance(freezer, 5 * SEC)
    assert room_target(home) == 20.0
    assert trv.target_temperature is not None
    assert trv.target_temperature < 25.0
    await turn(home, freezer, trv, back)
    assert (room_target(home), trv.target_temperature) == (21.0, back)


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("full", [False, True])
def test_any_turns_that_end_at_the_first_figure_end_at_the_first_target(
    seed: int, full: bool
) -> None:
    """Any order of figures from 8 to 28 °C, with a state file read in between; and never a room
    target beyond what the thermostat takes."""
    limits, now = Limits(8.0, 28.0, 0.5), datetime(2027, 1, 4, 10, tzinfo=UTC)
    rng = random.Random(seed)
    correction = Correction(5.0, timedelta(minutes=15))
    correction.set_full_warmup(full, ("sensor", "trv"))
    first = target = float(rng.randint(18, 24))
    correction.offset = rng.randint(2 if full else -10, 10) / 2
    correction.checked = now
    if correction.full is not None:
        correction.full.held = 1.0

    def update(until: datetime | None) -> float:
        return correction.update(
            now,
            temperature=first - 1.0,
            target=target,
            override_until=until,
            hold=None,
            limits=limits,
            warms=True if until is None else None,
        )

    shown = start = first + update(None)
    for count in range(1, 60):
        dial = start if count % 5 == 0 else rng.randint(16, 56) / 2
        if dial == shown:
            continue
        until = now + timedelta(hours=6, seconds=count)
        distance = shown - target + correction.hidden
        meant = correction.meant(dial, distance, target)
        before, target = target, limits.fit(meant)
        correction.turned(
            until,
            dial=dial,
            meant=meant,
            target=target,
            before=before,
            distance=distance,
            limits=limits,
        )
        shown = target + update(until)
        assert 8.0 <= target <= 28.0
        if dial == start:
            assert target == first
        elif not full:
            assert (shown, target) == (dial, limits.fit(dial - (start - first)))
        stored = json.loads(json.dumps(correction.to_dict()))
        correction = Correction(5.0, timedelta(minutes=15))
        correction.set_full_warmup(full, ("sensor", "trv"))
        correction.restore(stored, now, timedelta(hours=3))


async def test_the_correction_goes_on_after_a_turn_and_is_never_read_as_another(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer, 2.0)
    await turn(home, freezer, trv, 24.0)
    assert room_target(home) == 22.0
    await steps(home, freezer, 3)
    assert targets(trv) == [24.5, 25.0]
    assert room_target(home) == 22.0
    await turn(home, freezer, trv, 24.0)
    assert room_target(home) == 21.0, "from the 25 °C shown now"
    await hass.services.async_call(DOMAIN, "resume_schedule", {"entity_id": LIVING}, blocking=True)
    await home.advance(freezer, 5 * SEC)
    assert (room_target(home), attributes(home)["reason"]) == (21.0, "comfort")
    assert trv.target_temperature == 24.0


async def test_the_correction_that_moves_while_the_turn_settles_changes_nothing(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """24 °C stands for 19 °C also when the system would now show the same for 21 °C."""
    trv = await corrected(home, freezer)
    trv.turn_dial(24.0)
    await home.advance(freezer, 10 * SEC)
    await correct(home, freezer, 3.0)
    await home.advance(freezer, 50 * SEC)
    assert room_target(home) == 19.0
    assert (trv.target_temperature, targets(trv)) == (24.0, [])


async def test_a_room_sensor_lost_after_the_turn_leaves_the_target_alone(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    await turn(home, freezer, trv, 24.0)
    home.set(SENSOR, "unavailable")
    await home.advance(freezer, 40 * MIN)
    assert (room_target(home), trv.target_temperature) == (19.0, 19.0)
    await turn(home, freezer, trv, 22.0)
    assert room_target(home) == 22.0


async def test_a_boost_an_away_home_and_an_open_window(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    window = "binary_sensor.window"
    home.set(window, "off")
    trv = await corrected(home, freezer, 2.0, windows=[window])
    await hass.services.async_call(
        DOMAIN, "boost", {"entity_id": LIVING, "temperature": 24}, blocking=True
    )
    await home.advance(freezer, 5 * SEC)
    assert trv.target_temperature == 26.0
    await turn(home, freezer, trv, 25.0)
    assert (room_target(home), attributes(home)["reason"]) == (23.0, "override")
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_home_mode", "option": "away"},
        blocking=True,
    )
    await home.advance(freezer, 5 * SEC)
    assert (room_target(home), trv.target_temperature) == (16.0, 18.0)
    await correct(home, freezer, 1.0)
    trv.commands.clear()
    await turn(home, freezer, trv, 19.0)
    assert (room_target(home), trv.target_temperature, targets(trv)) == (18.0, 19.0, [])
    home.set(window, "on")
    await home.advance(freezer, 5 * MIN)
    assert trv.hvac_mode == "off"
    trv.report(mode="heat", target=25.0)
    await home.advance(freezer, MIN)
    assert room_target(home) == 18.0, "nothing is adopted while a window is open"
    assert trv.hvac_mode == "off"


async def two(
    home: FakeHome, freezer: FrozenDateTimeFactory, highest: float
) -> tuple[FakeThermostat, FakeThermostat]:
    """A second thermostat, which takes up to ``highest``, in the living room at 21 °C and 5 K."""
    second = await home.thermostat(SECOND, target=21.0, min_temp=5.0, max_temp=highest)
    fields = {"temperature_sensor": SENSOR, "sensor_correction": True, "sensor_correction_max": 5.0}
    trv = await home.thermostat(TRV, target=21.0, min_temp=8.0, max_temp=28.0)
    home.set(SENSOR, "19.0", unit_of_measurement="°C")
    await home.start(config(room("living_room", TRV, SECOND, **fields)))
    await steps(home, freezer, 1)
    await correct(home, freezer, 5.0)
    return trv, second


async def test_the_other_thermostat_of_the_room_follows(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv, second = await two(home, freezer, 24.0)
    assert (trv.target_temperature, second.target_temperature) == (24.0, 24.0)
    await turn(home, freezer, second, 22.0)
    assert room_target(home) == 19.0
    assert (trv.target_temperature, second.target_temperature) == (22.0, 22.0)


async def test_of_two_dials_the_last_counts_from_what_it_showed_itself(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The second has not got the last command: 26 °C there, 24 °C at the first."""
    trv, second = await two(home, freezer, 28.0)
    second.deaf = True
    await correct(home, freezer, 3.0)
    assert (trv.target_temperature, second.target_temperature) == (24.0, 26.0)
    trv.turn_dial(22.0)
    await home.advance(freezer, SEC)
    await turn(home, freezer, second, 25.0)
    assert room_target(home) == 20.0


async def test_a_command_that_arrives_at_the_other_thermostat_changes_no_turn(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv, second = await two(home, freezer, 28.0)
    trv.deaf, second.delay = True, 15 * SEC
    await correct(home, freezer, 3.0)
    trv.turn_dial(25.0)
    await home.advance(freezer, 20 * SEC)
    assert second.target_temperature == 24.0
    await home.advance(freezer, 30 * SEC)
    assert room_target(home) == 20.0
    await home.advance(freezer, 20 * SEC)  # the second follows, late as well
    assert second.target_temperature == 25.0


async def test_the_rooms_own_entity_sets_the_rooms_target(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    await set_app(hass, 22.0)
    await home.advance(freezer, 5 * SEC)
    assert (room_target(home), targets(trv)) == (22.0, [27.0])


# --- a restart ------------------------------------------------------------------------------------


async def restart(hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 5 * SEC)


async def test_a_turn_after_a_restart_counts_from_what_is_shown(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await corrected(home, freezer)
    await turn(home, freezer, trv, 24.0)
    await restart(hass, home, freezer)
    assert (room_target(home), targets(trv)) == (19.0, [])
    await home.advance(freezer, 6 * MIN)  # until then no report is a turn (section 5.5)
    await turn(home, freezer, trv, 25.0)
    assert room_target(home) == 20.0


async def test_a_turn_before_the_first_answer_after_a_restart_takes_the_correction_wanted_now(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """What the thermostat showed is not known then. The correction is the likely part of it, and
    taking none would heat the room by it."""
    trv = await corrected(home, freezer)
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)
    trv.report(target=23.0)
    trv.deaf = True
    assert await hass.config_entries.async_setup(entry.entry_id)
    await home.advance(freezer, 6 * MIN)
    assert home.runtime().rooms["living_room"].drivers[0].shown_correction is None
    await turn(home, freezer, trv, 24.0)
    assert room_target(home) == 19.0


# --- the full target of a warm-up (work package 108) ----------------------------------------------


async def warming(home: FakeHome, freezer: FrozenDateTimeFactory, **fields: Any) -> FakeThermostat:
    """A warm-up at the full target: 21 °C and 5 K, the room at 18 °C."""
    trv = await begin(home, freezer, 18.0, full_warmup=True, sensor_correction_max=5.0, **fields)
    remember(home, held=1.0)
    for _ in range(6):  # until then no report is a turn (section 5.5)
        await reading(home, freezer, 18.0)
    assert attributes(home)["sensor_correction_state"] == "full"
    assert targets(trv) == [26.0]
    trv.commands.clear()
    return trv


async def reading(home: FakeHome, freezer: FrozenDateTimeFactory, value: float) -> None:
    home.set(SENSOR, str(value), unit_of_measurement="°C")
    await home.advance(freezer, MIN)


@pytest.mark.parametrize(("dial", "wanted"), [(24.0, 19.0), (27.5, 22.5)])
async def test_a_warm_up_goes_on_while_the_room_is_colder_than_the_new_target(
    home: FakeHome, freezer: FrozenDateTimeFactory, dial: float, wanted: float
) -> None:
    trv = await warming(home, freezer)
    await turn(home, freezer, trv, dial)
    await steps(home, freezer, 2, reading=18.1)
    assert room_target(home) == wanted
    assert attributes(home)["sensor_correction_state"] == "full"
    assert (trv.target_temperature, targets(trv)) == (dial, [])
    # It ends as any other does, with the room at its target, and none begins in the override.
    await reading(home, freezer, wanted)
    assert attributes(home)["sensor_correction_state"] != "full"
    assert targets(trv)[-1] < dial
    await steps(home, freezer, 5, reading=wanted - 2)
    assert attributes(home)["sensor_correction_state"] != "full"


@pytest.mark.parametrize("dial", [23.0, 21.5])
async def test_a_turn_below_the_rooms_temperature_ends_the_warm_up(
    home: FakeHome, freezer: FrozenDateTimeFactory, dial: float
) -> None:
    trv = await warming(home, freezer)
    await turn(home, freezer, trv, dial)
    await home.advance(freezer, 5 * SEC)
    assert room_target(home) == dial - 5.0
    assert attributes(home)["sensor_correction_state"] != "full"
    assert targets(trv)
    assert targets(trv)[-1] < dial


async def test_a_warm_up_taken_up_again_at_the_dial_goes_on_after_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Turned down to end it, a restart, and turned back: the state file has to know the sensor's
    report again, or the next restart ends the warm-up and the display falls."""
    trv = await warming(home, freezer)
    await turn(home, freezer, trv, 22.5)
    await reading(home, freezer, 18.0)
    assert attributes(home)["sensor_correction_state"] != "full"
    await restart(hass, home, freezer)
    for _ in range(6):  # until then no report is a turn (section 5.5)
        await reading(home, freezer, 18.0)
    await turn(home, freezer, trv, 26.0)
    assert (room_target(home), attributes(home)["sensor_correction_state"]) == (21.0, "full")
    trv.commands.clear()
    await restart(hass, home, freezer)
    assert (room_target(home), attributes(home)["sensor_correction_state"]) == (21.0, "full")
    await reading(home, freezer, 18.1)
    assert (trv.target_temperature, targets(trv)) == (26.0, [])


async def test_a_warm_up_near_the_maximum_ends_and_the_display_stays(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """24 °C and 5 K are 28 °C at the thermostat: turned to 27 °C the full 5 K would show 28 °C
    again, as if the turn had been undone."""
    trv = await warming(home, freezer)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.cave_living_room_comfort_temperature", "value": 24.0},
        blocking=True,
    )
    await home.advance(freezer, 5 * SEC)
    assert trv.target_temperature == 28.0
    trv.commands.clear()
    await turn(home, freezer, trv, 27.0)
    assert room_target(home) == 23.0
    assert attributes(home)["sensor_correction"] == 4.0
    assert (trv.target_temperature, targets(trv)) == (27.0, [])


async def test_a_restart_and_a_target_set_in_the_app_after_the_turn(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    trv = await warming(home, freezer)
    await turn(home, freezer, trv, 24.0)
    await restart(hass, home, freezer)
    await reading(home, freezer, 18.1)
    assert attributes(home)["sensor_correction_state"] == "full"
    assert (trv.target_temperature, targets(trv)) == (24.0, [])
    await set_app(hass, 19.0)  # an override of its own, meant on the room sensor
    await home.advance(freezer, 5 * SEC)
    assert attributes(home)["sensor_correction_state"] != "full"


async def test_an_open_window_ends_the_warm_up_that_goes_on_after_the_turn(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    window = "binary_sensor.window"
    home.set(window, "off")
    trv = await warming(home, freezer, windows=[window])
    await turn(home, freezer, trv, 24.0)
    home.set(window, "on")
    await home.advance(freezer, 5 * MIN)
    assert trv.hvac_mode == "off"
    home.set(window, "off")
    for _ in range(5):
        await reading(home, freezer, 17.9)
    assert (room_target(home), trv.hvac_mode) == (19.0, "heat")
    assert attributes(home)["sensor_correction_state"] != "full"
