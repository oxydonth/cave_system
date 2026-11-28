"""The FRITZ!Box of a home with FRITZ! thermostats only restarts, as after a FRITZ!OS update.

What Home Assistant's FRITZ!SmartHome integration does meanwhile is read in its source and pinned
against the fake box in ``tests/sim/test_fritzbox.py``; here, what the heating makes of it.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState

from tests.devices.rig import MIN, SEC
from tests.fritz_home.rig import (
    BATHROOM,
    BEDROOM,
    COMFORT,
    ECO,
    LIVING,
    PRESENCE,
    ROOMS,
    FritzHome,
    attention,
    with_package,
)

NOTHING: dict[str, list[tuple[str, object]]] = {room.id: [] for room in ROOMS}


async def test_the_box_restarting_and_each_thermostat_brought_in_line(home: FritzHome) -> None:
    """The box is down from 07:55 to 08:07, and 08:00 switches two rooms to comfort meanwhile.

    Every thermostat is unavailable to Home Assistant while the box is down, so each room, whose
    only thermostat it is, is unavailable, and its problem sensor names the thermostat. The
    controller does not even try to send to them (concept section 5.4). Afterwards each
    thermostat that differs from what its room wants gets one command, and the one that does not
    differ gets none.
    """
    await home.start_home(at=(7, 50))
    await home.settle()
    home.mark_sent()

    home.sim.home.configure_fritzbox(down=True)
    await home.advance(2 * MIN)
    calls = {room.id: len(home.controller_calls(room.thermostat)) for room in ROOMS}

    for room in ROOMS:
        assert home.state(room.thermostat).state == "unavailable"
        assert home.state(room.climate).state == "unavailable"
        assert home.thermostat_status(room) == "unavailable"
        state, messages = home.problem_of(room)
        assert state == "on"
        assert any(room.thermostat in message for message in messages), messages
    await home.advance(10 * MIN)  # 08:00 passes while the box is down
    # Anything else that makes the rooms be evaluated again, after the debounce, sends nothing
    # either: here a change of the presence entity's attributes.
    home.hass.states.async_set(PRESENCE, "home", {"probe": 1})
    await home.advance(1 * MIN)
    # The controller called no service for an unavailable thermostat. (What the fake box received
    # says nothing here: while it is down it receives nothing, whatever is sent.)
    assert {room.id: len(home.controller_calls(room.thermostat)) for room in ROOMS} == calls
    assert home.state(f"sensor.cave_{LIVING.id}_reason").state == "comfort"  # wanted, unsent

    home.sim.home.configure_fritzbox(down=False)
    # Home Assistant tries the set-up again after a delay that doubles from 5 s up to 10 minutes
    # (config_entries.py, SETUP_RETRY_MAX_WAIT), so after twelve minutes down the next try can be
    # ten minutes away.
    await home.advance(11 * MIN)

    for room in ROOMS:
        assert home.state(room.thermostat).state == "heat"
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    assert home.at(BEDROOM) == (COMFORT, "comfort", "comfort")
    assert home.at(BATHROOM) == (ECO, "eco", "eco")
    brought_in_line = {
        **NOTHING,
        LIVING.id: [("target", COMFORT)],
        BEDROOM.id: [("target", COMFORT)],
    }
    assert home.sent_everywhere() == brought_in_line
    await home.advance(30 * MIN)
    assert home.sent_everywhere() == brought_in_line
    for room in ROOMS:
        assert home.device_target(room) == home.at(room)[0]
        assert home.thermostat_status(room) == "ok"
        assert home.problem_of(room) == ("off", [])


async def test_a_command_sent_before_home_assistant_saw_the_box_go(home: FritzHome) -> None:
    """A command can meet the box down before the next poll shows it (up to 30 s): the request
    fails, the controller calls the thermostat blocked (concept section 5.5, any refusal), and it
    tries again as soon as the thermostat's availability changes, which the restart brings."""
    await home.start_home()
    await home.settle()
    home.mark_sent()

    home.sim.home.configure_fritzbox(down=True)
    await home.call("cave_heating", "boost", entity_id=BEDROOM.climate)
    await home.advance(5 * SEC)
    assert home.thermostat_status(BEDROOM) == "blocked"
    calls = len(home.controller_calls(BEDROOM.thermostat))
    assert calls >= 1  # the command that met the box down
    await home.advance(5 * MIN)
    assert home.thermostat_status(BEDROOM) == "unavailable"
    assert len(home.controller_calls(BEDROOM.thermostat)) == calls  # no retry while unavailable

    home.sim.home.configure_fritzbox(down=False)
    await home.advance(5 * MIN)

    assert home.sent_everywhere() == {**NOTHING, BEDROOM.id: [("target", 25.0)]}
    assert home.device_target(BEDROOM) == 25.0
    await home.advance(5 * MIN)
    assert home.thermostat_status(BEDROOM) == "ok"
    assert home.problem_of(BEDROOM) == ("off", [])


async def test_a_box_that_answers_with_errors_while_it_restarts_needs_a_reload(
    home: FritzHome,
) -> None:
    """The other way a restarting box may fail, not confirmed for a real one: it answers, with an
    error. Home Assistant then gives the integration up (setup_error) and never tries again
    (tests/sim/test_fritzbox.py), so the thermostats stay unavailable after the box is back.
    The rooms and the notifications say so; once the owner reloads FRITZ!SmartHome, the heating
    goes on by itself and brings each thermostat in line."""
    shown = await with_package(home)
    home.mark_sent()

    home.sim.home.configure_fritzbox(down=True, down_reply="error")
    await home.advance(5 * MIN)
    home.sim.home.configure_fritzbox(down=False)
    await home.advance(15 * MIN)

    assert home.entry_state() is ConfigEntryState.SETUP_ERROR
    for room in ROOMS:
        assert home.state(room.thermostat).state == "unavailable"
        assert home.state(room.climate).state == "unavailable"
        assert home.problem_of(room)[0] == "on"
    problems = attention(home, "problems")
    assert len(problems) == len(ROOMS)  # "Heating problem" after ten minutes, for every room
    assert attention(home, "unavailable") == {}  # a device only after an hour
    await home.advance(50 * MIN)
    unavailable = attention(home, "unavailable")
    assert sorted(text.split(" has been")[0] for text in unavailable.values()) == [
        "Bad Heizung",
        "Schlafzimmer Heizung",
        "Wohnzimmer Heizung",
    ]
    assert shown.titles != []

    entry = home.sim.fritz_entry
    assert entry is not None
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.advance(2 * MIN)

    assert home.entry_state() is ConfigEntryState.LOADED
    for room in ROOMS:
        assert home.state(room.thermostat).state == "heat"
        assert home.at(room) == (ECO, "eco", "eco")
    assert home.sent_everywhere() == NOTHING  # each already where its room wants it
    await home.advance(5 * MIN)
    for room in ROOMS:
        assert home.problem_of(room) == ("off", [])
    assert attention(home, "problems") == {}
    assert attention(home, "unavailable") == {}
