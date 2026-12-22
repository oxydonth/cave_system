"""cave_cooling on the simulated PortaSplit through Home Assistant's real Midea integration, beside
cave_heating on the simulated FRITZ! thermostat (work package 25): the rules of concept section
14.3 again, and what only the device can show.

Each test is a row of the device matrix (``tests/devices/capabilities.py``). Each says exactly
what the unit received (``rig.received()``: every command message the Midea library sent it,
lost or not) and, where it matters, which services the system called (``rig.system_calls()``).
A person acts on the simulated unit, never through Home Assistant, as at the real remote.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

import custom_components.cave_cooling  # noqa: F401  (import-time side effect, see conftest)
from tests.devices.capabilities import PORTASPLIT, PORTASPLIT_COOL, devices
from tests.devices.cooling_rig import (
    COOL_PROBLEM,
    COOLED,
    QUIET,
    REASON,
    RESUME,
    SILENT,
    UNIT,
    CoolingRig,
)
from tests.devices.midea_link import ConnectionAttempts
from tests.devices.rig import FRITZ_302, HOME_MODE, HOUR, MIN, SEC, SENSOR_ID, TEMPERATURE

TRV = FRITZ_302.climate
OUTDOOR = "sensor.outdoor_temperature"
START = ("on", "cool", 24.0, "auto")
STOP = ("off", "cool", 24.0, "auto")
# The simulator's variant of each unit in the matrix (cave_sim.midea.unit, VARIANT_MODES).
VARIANTS = {PORTASPLIT: "portasplit", PORTASPLIT_COOL: "portasplit_cool"}


@pytest.fixture
def cooling(
    hass: HomeAssistant,
    freezer: Any,
    simulated_home: Any,
    midea_attempts: ConnectionAttempts,
    device: str,
) -> CoolingRig:
    """The rig for the test's variant of the unit (``device``, a row of the matrix)."""
    return CoolingRig(
        hass, freezer, simulated_home, attempts=midea_attempts, variant=VARIANTS[device]
    )


async def until(rig: CoolingRig, condition: Callable[[], bool], what: str, limit: float) -> float:
    """Advance in steps of 10 s until ``condition`` holds; return the time it took."""
    waited = 0.0
    while not condition():
        if waited >= limit:
            raise AssertionError(f"{what} did not happen within {limit} s")
        await rig.advance(10 * SEC)
        waited += 10
    return waited


async def cooling_now(rig: CoolingRig, **start: Any) -> None:
    """Started in summer with a warm room, past the waiting time and the start delay: cooling."""
    await rig.start_cooling(FRITZ_302, **start)
    await until(rig, lambda: rig.reason() == "cooling", "cooling", 3 * MIN)
    assert rig.received() == [START]


def trv_off(rig: CoolingRig) -> bool:
    return rig.state(TRV).state == "off"


async def no_cooling_until_the_thermostat_reports_off(rig: CoolingRig, limit: float) -> None:
    """C1: while the thermostat's own entity is not off, the unit gets nothing; then it cools.
    The reason is ``heating``, or ``starting`` while C8's waiting time after cave_cooling's start
    still runs (it comes first among the reasons): the summer mode may switch the home mode off
    within that time."""
    while not trv_off(rig):
        assert rig.received() == [], f"sent while the thermostat is {rig.state(TRV).state}"
        assert rig.reason() in ("heating", "starting")
        await rig.advance(10 * SEC)
        limit -= 10
        assert limit > 0, "the thermostat never reported off"
    await until(rig, lambda: rig.reason() == "cooling", "cooling", 2 * MIN)
    assert rig.received() == [START]


# --- The unit's entities ----------------------------------------------------------------------


@pytest.mark.parametrize("device", devices("cooling_unit_entities"))
async def test_cooling_unit_entities(cooling: CoolingRig, device: str) -> None:
    """The entities cave_cooling relies on, as Home Assistant's Midea integration makes them."""
    await cooling.start_cooling(FRITZ_302)
    unit = cooling.state(UNIT)
    assert unit.state == "off"
    assert set(unit.attributes["hvac_modes"]) >= {"off", "cool"}
    assert unit.attributes["min_temp"] == 16
    assert unit.attributes["max_temp"] == 30
    assert "silent" in unit.attributes["fan_modes"]
    assert cooling.state(SILENT).state == "off"
    for entity in (COOLED, REASON, COOL_PROBLEM, RESUME):
        assert cooling.hass.states.get(entity) is not None, entity
    assert cooling.state(COOLED).attributes["source"] == UNIT
    assert cooling.received() == []


# --- C1 against the heating's real entities ---------------------------------------------------


@pytest.mark.parametrize(("device", "case"), devices("cooling_c1_heating_entities"))
async def test_cooling_c1_heating_entities(cooling: CoolingRig, device: str, case: str) -> None:
    """C1 with cave_heating's own entities: the home mode switched off and back, the heating room
    switched off and on, and the heating room in auto. Cooling starts only when the FRITZ!
    thermostat's entity reports off, and ends at once, before min_run, when C1 stops holding."""
    rig = cooling
    extra: dict[str, Any] = {}
    if case == "summer-mode":
        # Work package 32's summer mode, with days of 60 s: one warm day sets the home mode off.
        rig.hass.states.async_set(
            OUTDOOR, "22.0", {"unit_of_measurement": "°C", "device_class": "temperature"}
        )
        extra = {
            "outdoor_temperature": OUTDOOR,
            "summer": {"summer_days": 1, "heating_days": 1},
            "timing": {"summer_day": 60},
        }
    await rig.start_cooling(FRITZ_302, home_mode="auto", heating_extra=extra)
    if case != "summer-mode":
        await rig.advance(3 * MIN)
        assert rig.received() == []
        assert rig.reason() == "heating"
        assert len(rig.messages_of("heating")) == 1
        assert rig.state(TRV).state == "heat"
    if case == "room-in-auto":
        await rig.advance(2 * HOUR)
        assert rig.received() == []
        assert len(rig.messages_of("heating")) == 1, "once a day"
        assert rig.state(COOL_PROBLEM).state == "off", "the heating in auto is no problem"
        return
    if case == "home-mode-off-and-back":
        await rig.home_mode("off")
    elif case == "room-off":
        await rig.room_off()
    else:
        await until(
            rig, lambda: rig.state(HOME_MODE).state == "off", "the summer mode's off", 10 * MIN
        )
        assert rig.state(HOME_MODE).attributes["set_by"] == "summer"
    await no_cooling_until_the_thermostat_reports_off(rig, 30 * MIN)
    await rig.advance(30 * SEC)
    if case == "room-off":
        await rig.room_on()
    else:
        await rig.home_mode("auto")
    await rig.settle()
    assert rig.received() == [START, STOP]
    assert rig.reason() == "heating"
    assert rig.unit_mode() == "off"


@pytest.mark.parametrize(("device", "case"), devices("cooling_c1_off_not_yet_confirmed"))
async def test_cooling_c1_off_not_yet_confirmed(
    cooling: CoolingRig, device: str, case: str
) -> None:
    """C1: the home mode went off, but the thermostat is not off yet: its command is pending, or
    still in the heating's debounce, or held back by the heating's command budget. In the last
    two the problem sensor already says ``ok``; the thermostat's own entity keeps the room from
    cooling until it reports off."""
    rig = cooling
    timing: dict[str, Any] = {}
    fritzbox: dict[str, Any] = {}
    if case == "pending":
        # The box shows the thermostat's change five minutes late, as it may (concept 5.5).
        fritzbox = {"report_delay": 300}
    elif case == "debounce":
        timing = {"debounce": 120}
    else:
        timing = {"command_budget_per_hour": 1}
    await rig.start_cooling(FRITZ_302, home_mode="auto", heating_timing=timing, fritzbox=fritzbox)
    await rig.advance(3 * MIN)
    if case == "budget":
        # The thermostat's one command of the hour: a new comfort temperature.
        await rig.set_comfort(22.0)
        await rig.confirm_heating()
    rig.mark()
    await rig.home_mode("off")
    await rig.advance(60 * SEC)
    assert rig.state(TRV).state == "heat"
    expected = {"pending": "pending", "debounce": "ok", "budget": "ok"}[case]
    assert rig.status(FRITZ_302) == expected
    assert rig.state("sensor.cave_living_room_reason").state == "summer"
    limit = 30 * MIN if case != "budget" else 2 * HOUR
    await no_cooling_until_the_thermostat_reports_off(rig, limit)
    assert rig.commands(FRITZ_302) == [("mode", "off")]


@pytest.mark.parametrize(("device", "case"), devices("cooling_c1_thermostat_attention"))
async def test_cooling_c1_thermostat_attention(cooling: CoolingRig, device: str, case: str) -> None:
    """C1 and C12: a thermostat that is blocked (its key lock refuses the off command) or
    unavailable in summer keeps the room from cooling, and the notification names it."""
    rig = cooling
    if case == "blocked":
        await rig.start_cooling(FRITZ_302, home_mode="auto")
        home = rig.sim.home
        await rig.device(lambda: home.set_fritz_lock(FRITZ_302.device_id, lock=True))
        await rig.home_mode("off")
        await rig.advance(3 * MIN)
        assert rig.status(FRITZ_302) == "blocked"
        assert rig.received() == []
    else:
        await cooling_now(rig)
        home = rig.sim.home
        await rig.device(lambda: home.set_online(FRITZ_302.device_id, False))
        await rig.advance(10 * SEC)
        assert rig.status(FRITZ_302) == "unavailable"
        assert rig.received() == [START, STOP], "C1 ends the cooling at once"
    assert rig.reason() == "heating"
    (message,) = rig.messages_of("thermostats")
    assert TRV in message
    assert case in message
    assert rig.state(COOL_PROBLEM).state == "on"
    await rig.advance(1 * HOUR)
    assert len(rig.messages_of("thermostats")) == 1
    assert rig.received() == ([] if case == "blocked" else [START, STOP])


# --- C9: a person at the remote ---------------------------------------------------------------


@pytest.mark.parametrize(("device", "case"), devices("cooling_remote_change"))
async def test_cooling_remote_change(cooling: CoolingRig, device: str, case: str) -> None:
    """C9: a change of target or power at the remote is an override; the system sends nothing
    until the resume button. A change of fan mode is not."""
    rig = cooling
    await cooling_now(rig)
    await rig.advance(3 * MIN)
    if case == "fan":
        await rig.remote(fan="high")
        await rig.advance(30 * MIN)
        assert rig.reason() == "cooling"
        assert rig.state(UNIT).attributes["fan_mode"] == "high"
        assert rig.received() == [START]
        return
    if case == "target":
        await rig.remote(target=20)
    else:
        await rig.remote(power=False)
        assert len(rig.messages_of("stopped")) == 1
    assert rig.reason() == "override"
    await rig.advance(20 * MIN)
    assert rig.received() == [START]
    await rig.call("button", "press", entity_id=RESUME)
    await rig.advance(30 * SEC)
    back = ("on", "cool", 24.0, "auto")
    assert rig.received() == [START, back]
    assert rig.reason() == "cooling"


# --- What the unit does by itself -------------------------------------------------------------


@pytest.mark.parametrize(("device", "case"), devices("cooling_tank_full"))
async def test_cooling_tank_full(cooling: CoolingRig, device: str, case: str) -> None:
    """The tank fills and the unit stops. Reporting off, it looks like a person (C9, C12): an
    override and a notification that the tank may be full. Reporting as before, the system cannot
    know (concept 14.2): nothing changes and nothing is sent."""
    rig = cooling
    await cooling_now(rig, unit={"settings": {"tank_full_report": case}})
    await rig.advance(3 * MIN)
    rig.unit.set_tank_full(True)
    await rig.advance(1 * MIN)
    assert not rig.unit.compressor
    if case == "off":
        assert rig.unit_mode() == "off"
        assert rig.reason() == "override"
        (message,) = rig.messages_of("stopped")
        assert "tank" in message
    else:
        assert rig.unit_mode() == "cool"
        assert rig.reason() == "cooling"
        assert rig.messages_of("stopped") == []
    # Within override_max: nothing. (After it, the system tries to start the unit again, which
    # a full tank refuses; that is C10's unconfirmed command, tested in-process.)
    await rig.advance(25 * MIN)
    assert rig.received() == [START], rig.received()


@pytest.mark.parametrize(("device", "case"), devices("cooling_power_lost_and_back"))
async def test_cooling_power_lost_and_back(cooling: CoolingRig, device: str, case: str) -> None:
    """C8 and C11: the unit's power lost for half an hour and back. Nothing is sent while it is
    gone; the problem and the notification follow the grace. Back off, it is started again after
    the waiting time and min_off, with one command; back as before, it matches and gets nothing."""
    rig = cooling
    await cooling_now(rig, unit={"settings": {"after_power": case}})
    await rig.advance(3 * MIN)
    rig.unit.set_powered(False)
    await until(rig, lambda: rig.unit_mode() == "unavailable", "unavailable", 5 * MIN)
    assert rig.reason() == "unreachable"
    await rig.advance(30 * MIN)
    assert rig.state(COOL_PROBLEM).state == "on"
    assert len(rig.messages_of("unreachable")) == 1
    assert rig.received() == [START]
    rig.unit.set_powered(True)
    await until(rig, lambda: rig.unit_mode() != "unavailable", "back", 15 * MIN)
    assert len(rig.messages_of("unreachable")) == 2
    await rig.advance(5 * MIN)
    assert rig.reason() == "cooling"
    assert rig.messages_of("stopped") == [], "no hand change in the waiting time"
    assert rig.received() == ([START, START] if case == "off" else [START]), rig.received()
    assert rig.state(COOL_PROBLEM).state == "off"


@pytest.mark.parametrize(("device", "case"), devices("cooling_wifi_lost"))
async def test_cooling_wifi_lost(cooling: CoolingRig, device: str, case: str) -> None:
    """C8: the unit's Wi-Fi gone without a word for a minute or an hour. A minute passes unseen or
    within the grace; an hour is notified, and back. The unit keeps cooling meanwhile, so nothing
    is sent before or after."""
    rig = cooling
    await cooling_now(rig)
    await rig.advance(3 * MIN)
    rig.unit.set_network("silent")
    await rig.advance(1 * MIN if case == "minute" else 1 * HOUR)
    rig.unit.set_network("online")
    await until(rig, lambda: rig.unit_mode() == "cool", "back", 15 * MIN)
    await rig.advance(5 * MIN)
    assert rig.received() == [START], rig.received()
    assert rig.reason() == "cooling"
    assert len(rig.messages_of("unreachable")) == (0 if case == "minute" else 2)
    assert rig.messages_of("stopped") == []


@pytest.mark.parametrize("device", devices("cooling_quick_commands_kept_apart"))
async def test_cooling_quick_commands_kept_apart(cooling: CoolingRig, device: str) -> None:
    """C10 and core issue 195799: a unit that loses a command following another within 2 s. The
    start, the silent fan and the silent switch of quiet hours that begin with it are sent
    command_spacing apart, so none is lost and none is sent twice."""
    rig = cooling
    await rig.start_cooling(FRITZ_302, unit={"settings": {"lose_quick_commands": True}})
    await rig.call("input_boolean", "turn_on", entity_id=QUIET)
    await until(rig, lambda: len(rig.received()) >= 3, "three commands", 4 * MIN)
    await rig.advance(5 * MIN)
    assert rig.received() == [START, ("on", "cool", 24.0, "silent"), ("silent", True)]
    # The system calls them command_spacing (5 s) apart; the library delivers the fan command a
    # moment late, so at the unit they arrive at least the unit's quick window (2 s) apart.
    times = [command.time for command in rig.unit.commands]
    assert all(later - earlier > 2 for earlier, later in itertools.pairwise(times))


@pytest.mark.parametrize("device", devices("cooling_protection_after_a_stop"))
async def test_cooling_protection_after_a_stop(cooling: CoolingRig, device: str) -> None:
    """C5 beside the unit's own protection: away, the unit stops; home again, it is started after
    min_off with one command, which it confirms at once while its compressor waits out its own
    three minutes. No resend, no override."""
    rig = cooling
    await cooling_now(rig)
    await rig.advance(3 * MIN)
    await rig.call("input_boolean", "turn_off", entity_id="input_boolean.someone_home")
    await until(rig, lambda: rig.reason() == "away", "away", 5 * MIN)
    await until(rig, lambda: rig.unit_mode() == "off", "stopped", 1 * MIN)
    assert rig.received() == [START, STOP]
    await rig.call("input_boolean", "turn_on", entity_id="input_boolean.someone_home")
    # min_off (60 s) counts from the stop, which was moments ago.
    await rig.advance(40 * SEC)
    assert rig.received() == [START, STOP]
    assert rig.reason() == "protection"
    await until(rig, lambda: len(rig.received()) == 3, "started again", 5 * MIN)
    assert rig.unit_mode() == "cool"
    assert not rig.unit.compressor, "the unit's own protection holds the compressor"
    await rig.advance(5 * MIN)
    assert rig.unit.compressor
    assert rig.received() == [START, STOP, START]
    assert rig.reason() == "cooling"


@pytest.mark.parametrize(("device", "case"), devices("cooling_quiet_hours"))
async def test_cooling_quiet_hours(cooling: CoolingRig, device: str, case: str) -> None:
    """C6: quiet hours set the silent fan and, where the unit has it, the outdoor unit's silent
    switch, once; when they end, the fan the unit had and the switch off."""
    rig = cooling
    switch = case == "with-switch"
    config = rig.cooling_config()
    if not switch:
        # A unit without the outdoor silent mode: the room names no switch. (Home Assistant's
        # Midea integration shows the switch anyway; turning it on would do nothing.)
        del config["rooms"][0]["silent_switch"]
    await cooling_now(rig, cooling=config, unit={"settings": {"out_silent": switch}})
    await rig.advance(3 * MIN)
    await rig.call("input_boolean", "turn_on", entity_id=QUIET)
    await rig.advance(1 * MIN)
    quiet = [("on", "cool", 24.0, "silent")] + ([("silent", True)] if switch else [])
    assert rig.received() == [START, *quiet], rig.received()
    assert rig.unit.state.out_silent is switch
    await rig.advance(1 * HOUR)
    assert rig.received() == [START, *quiet]
    await rig.call("input_boolean", "turn_off", entity_id=QUIET)
    await rig.advance(1 * MIN)
    loud = [("on", "cool", 24.0, "auto")] + ([("silent", False)] if switch else [])
    assert rig.received() == [START, *quiet, *loud]
    assert rig.unit.state.out_silent is False


@pytest.mark.parametrize(("device", "case"), devices("cooling_target_adjusted_by_the_unit"))
async def test_cooling_target_adjusted_by_the_unit(
    cooling: CoolingRig, device: str, case: str
) -> None:
    """C10: a unit that rounds 23.5 up to 24, or clamps 23 to 24. The report within 1 K is the
    confirmation: no override, no resend, and the room shows what the unit keeps."""
    rig = cooling
    if case == "round-up":
        config = rig.cooling_config(timing={"unit_step": 0.5}, target=24.5)
        settings: dict[str, Any] = {"target_handling": "round_up"}
        sent = 23.5
    else:
        # The unit's capabilities carry its range, so Home Assistant's entity offers 24 to 30
        # and the system clamps before it sends: what reaches the unit is already 24.
        config = rig.cooling_config(target=24.0)
        settings = {"target_handling": "clamp", "target_range": [24.0, 30.0]}
        sent = 24.0
    await rig.start_cooling(FRITZ_302, cooling=config, unit={"settings": settings})
    await until(rig, lambda: rig.unit_mode() == "cool", "cooling", 3 * MIN)
    await rig.advance(1 * HOUR)
    assert rig.received() == [("on", "cool", sent, "auto")], rig.received()
    assert rig.state(UNIT).attributes["temperature"] == 24.0
    attributes = rig.state(COOLED).attributes
    assert (attributes["unit_target"], attributes["unit_reported_target"]) == (sent, 24.0)
    assert rig.reason() == "cooling"
    assert rig.state(COOL_PROBLEM).attributes["unit"] == "ok"


@pytest.mark.parametrize(("device", "case"), devices("cooling_preset_at_the_remote"))
async def test_cooling_preset_at_the_remote(cooling: CoolingRig, device: str, case: str) -> None:
    """C4 and C9: ECO or sleep switched on at the remote changes the target the unit reports; that
    is no override, and while the preset is on the system sends no target, also after the cooling
    target changed in the UI."""
    rig = cooling
    await rig.start_cooling(FRITZ_302, cooling=rig.cooling_config(target=24.0))
    await until(rig, lambda: rig.unit_mode() == "cool", "cooling", 3 * MIN)
    start = ("on", "cool", 23.0, "auto")
    assert rig.received() == [start]
    await rig.remote(preset=case)
    # The unit raises its target at exactly two hours; Home Assistant sees it at its next query.
    await rig.advance(2 * HOUR + 1 * MIN if case == "sleep" else 1 * MIN)
    assert rig.received() == [start], rig.received()
    reported = 25.0 if case == "sleep" else 24.0
    assert rig.state(UNIT).attributes["temperature"] == reported
    assert rig.state(UNIT).attributes["preset_mode"] == case
    assert rig.reason() == "cooling"
    await rig.call("climate", "set_temperature", entity_id=COOLED, temperature=23.0)
    await rig.advance(10 * MIN)
    assert rig.received() == [start]
    assert rig.reason() == "cooling"


@pytest.mark.parametrize("device", devices("cooling_unit_without_cool"))
async def test_cooling_unit_without_cool(cooling: CoolingRig, device: str) -> None:
    """Concept 14.5: a unit whose entity stops offering cool (Midea AC LAN issue 1008) raises the
    problem; cooling ends and nothing else is sent."""
    rig = cooling
    await cooling_now(rig)
    await rig.advance(3 * MIN)
    rig.configure_unit(capability_modes=["heat", "auto"])
    await until(
        rig, lambda: "cool" not in rig.state(UNIT).attributes["hvac_modes"], "no cool", 2 * MIN
    )
    await rig.advance(1 * MIN)
    assert rig.reason() == "cannot_cool"
    assert rig.state(COOL_PROBLEM).state == "on"
    assert any("cool" in m for m in rig.state(COOL_PROBLEM).attributes["messages"])
    await rig.advance(30 * MIN)
    assert rig.received() == [START, STOP]


@pytest.mark.parametrize("device", devices("cooling_room_sensor_stale"))
async def test_cooling_room_sensor_stale(cooling: CoolingRig, device: str) -> None:
    """C3: the room sensor decides while it is fresh; silent for longer than sensor_stale, the
    unit's own reading takes over, the problem sensor says so and one notification goes out."""
    rig = cooling
    config = rig.cooling_config(temperature_sensor=TEMPERATURE, timing={"sensor_stale": 600})
    await cooling_now(rig, cooling=config, sensor=True)
    assert rig.state(COOLED).attributes["source"] == TEMPERATURE
    rig.sim.home.set_silent(SENSOR_ID, True)
    await until(
        rig, lambda: rig.state(COOLED).attributes["source"] == UNIT, "the unit decides", 20 * MIN
    )
    assert rig.state(COOL_PROBLEM).state == "on"
    assert len(rig.messages_of("sensor")) == 1
    assert rig.received() == [START]


@pytest.mark.parametrize("device", devices("cooling_reload_sends_nothing"))
async def test_cooling_reload_sends_nothing(cooling: CoolingRig, device: str) -> None:
    """C11: cave_cooling reloaded while the unit cools under an override and a protection time:
    nothing is sent, the override and the start's protection are kept."""
    rig = cooling
    await cooling_now(rig)
    await rig.remote(target=22)
    until_before = rig.state(COOLED).attributes["override_until"]
    entry = rig.hass.config_entries.async_entries("cave_cooling")[0]
    assert await rig.hass.config_entries.async_reload(entry.entry_id)
    await rig.advance(5 * MIN)
    assert rig.reason() == "override"
    assert rig.state(COOLED).attributes["override_until"] == until_before
    assert rig.received() == [START]
