"""cave_garage on the simulated Shelly 1 Gen4 through Home Assistant's real Shelly integration
(work package 22): the rules of concept section 13.3 again, and what only the device can show.

Each test is a row of the device matrix (``tests/devices/capabilities.py``). Each counts the
impulses where they arrive, at the simulated door, and says what the door did and that the system
stopped after it (G2).
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir

import custom_components.cave_garage  # noqa: F401  (import-time side effect, see conftest)
from cave_sim.shelly.device import ShellySettings
from custom_components.cave_garage.schema import ConfigError, parse
from tests.devices.capabilities import devices
from tests.devices.garage_rig import (
    CAR,
    CONFIG_TRAVEL,
    COVER,
    NO_BARRIER,
    PHONE,
    PROBLEM,
    ROUTER,
    SWITCH,
    WITH_BARRIER,
    GarageRig,
)
from tests.devices.test_garage_door import SAFE, TRAVEL


@pytest.fixture
def garage(hass: HomeAssistant, freezer: Any, simulated_home: Any) -> GarageRig:
    return GarageRig(hass, freezer, simulated_home)


async def refused(rig: GarageRig, kind: str = "open") -> str:
    with pytest.raises(ServiceValidationError) as caught:
        await rig.command(kind)
    return str(caught.value.translation_key).removeprefix("refused_")


# --- A command, through the real integration --------------------------------------------------


@pytest.mark.parametrize("device", devices("garage_command_opens_the_door"))
async def test_garage_command_opens_the_door(garage: GarageRig, device: str) -> None:
    rig = await garage.start()
    assert rig.state(COVER) == "closed"
    await rig.command("open")
    await rig.settle(lambda: rig.state(COVER) == "opening", "opening")
    assert rig.impulses == 1
    await rig.advance(2)
    # The relay's off: the Shelly's own after one second, then this system's at 2.5 s (G7).
    assert rig.shelly.output is False
    assert (rig.ons, rig.offs) == (1, 0)
    await rig.advance(1)
    assert (rig.ons, rig.offs) == (1, 1)
    assert rig.shelly.set_commands == 2
    await rig.advance(TRAVEL)
    assert rig.door.state == "open"
    assert rig.state(COVER) == "open"
    # G1: within the travel time a second command is refused; G2: opening an open door too.
    assert await refused(rig) == "not_closed"
    assert rig.impulses == 1
    assert rig.state(PROBLEM) == "off"


# --- Rule G7: each wrong setting of the Shelly ------------------------------------------------

WRONG_SETTINGS: dict[str, ShellySettings] = {
    "button-input": ShellySettings(input_type="button"),
    "inverted": ShellySettings(input_invert=True),
    "follow": ShellySettings(in_mode="follow"),
    "flip": ShellySettings(in_mode="flip"),
    "activate": ShellySettings(in_mode="activate"),
    "initial-on": ShellySettings(initial_state="on"),
    "initial-on-held": ShellySettings(initial_state="on", auto_off=False),
    "match-input": ShellySettings(initial_state="match_input"),
    "restore-last": ShellySettings(initial_state="restore_last"),
    "no-auto-off": ShellySettings(auto_off=False),
}


async def changed_on_the_device(rig: GarageRig, settings: ShellySettings) -> None:
    """The owner changes a setting in the device's page. The integration reloads its entry 60 s
    later; the system then waits one travel time (G6)."""
    rig.sim.home.configure_shelly(settings)
    await rig.advance(62)
    if settings.input_type == "button":
        await rig.advance(CONFIG_TRAVEL + 1)
    else:
        await rig.until_ready()


@pytest.mark.parametrize(("device", "setting"), devices("garage_wrong_setting"))
async def test_garage_wrong_setting(garage: GarageRig, device: str, setting: str) -> None:
    # The owner's door: no light barrier. An inverted input with one is below.
    rig = await garage.start(WITH_BARRIER if setting != "inverted" else NO_BARRIER)
    await changed_on_the_device(rig, WRONG_SETTINGS[setting])
    if setting == "button-input":
        # No sensor for a button input: the contact is not known, nothing is sent (G5).
        assert rig.hass.states.get("binary_sensor.garage_input_0") is None
        assert rig.state(COVER) == "unknown"
        assert await refused(rig) == "contact_unknown"
        assert rig.impulses == 0
    elif setting == "inverted":
        # The closed door reads as not closed: opening is refused, an arrival does not open and
        # says why, and after ten minutes the system says that the door has not been closed,
        # while it is: the owner is told that the contact reads the wrong way (G8).
        assert rig.door.state == "closed"
        assert rig.state(COVER) == "open"
        assert await refused(rig) == "not_closed"
        await rig.advance(10 * 60, step=30)
        assert len(rig.messages("open")) == 1
        assert rig.impulses == 0
    elif setting in ("initial-on", "initial-on-held", "match-input"):
        # Power cut and back with the door closed: the relay switches on by itself ("on", or
        # "match input" with the contact's circuit closed), the opener gets an impulse that this
        # system did not send.
        rig.sim.home.set_shelly_power(False)
        await rig.advance(5)
        rig.sim.home.set_shelly_power(True)
        await rig.advance(TRAVEL + 1)
        assert rig.impulses == 1  # the Shelly's own
        assert rig.door.state == "open"
        await rig.advance(60, step=2)
        await rig.settle(lambda: rig.state(COVER) == "open", "back, with the door open")
        if setting == "initial-on-held":
            # Held on: Home Assistant sees the relay on when it connects again (G7); the system
            # raises the problem and switches it off, which is no impulse.
            await rig.settle(lambda: rig.state(PROBLEM) == "on", "the problem")
            assert "without a command from this system" in rig.attribute(PROBLEM, "messages")[0]
            await rig.settle(lambda: rig.shelly.output is False, "the relay switched off")
            assert (rig.ons, rig.offs) == (0, 1)
        else:
            # On for one second at the Shelly's start, while Home Assistant was not connected:
            # the relay is never seen on. The system sees only the open door, and says so after
            # the configured time (G8). This is why the guide has the owner try the setting on
            # the table (concept 13.3, G7). "match input" is the simulated device's assumed
            # factory value (sim/README.md).
            assert rig.state(PROBLEM) == "off"
            await rig.advance(10 * 60, step=30)
            assert len(rig.messages("open")) == 1
            assert (rig.ons, rig.offs) == (0, 0)
        assert rig.impulses == 1
    elif setting == "restore-last":
        # A power cut with the relay off gives nothing.
        rig.sim.home.set_shelly_power(False)
        await rig.advance(5)
        rig.sim.home.set_shelly_power(True)
        await rig.advance(61, step=1)
        await rig.until_ready()
        assert rig.impulses == 0
        # A power cut within a pulse gives a second impulse when power returns, which the
        # system does not see: the Shelly switches the relay on at its start and off a second
        # later, before Home Assistant is connected again. Here it stops the opening door.
        await rig.command("open")
        rig.sim.home.set_shelly_power(False)  # within the second the relay is on
        await rig.advance(3)
        rig.sim.home.set_shelly_power(True)
        await rig.advance(2)
        assert rig.impulses == 2
        assert rig.door.state == "stopped"
        await rig.advance(61, step=1)
        await rig.settle(lambda: rig.state(COVER) == "open", "back, with the door on the way")
        assert rig.state(PROBLEM) == "off"
        assert rig.ons == 1
    elif setting == "no-auto-off":
        # The relay does not switch itself off. The system's own off comes 2.5 s after the on,
        # when the Shelly's should have come: it sees the relay still on, raises the problem
        # and switches it off (G7).
        await rig.command("open")
        await rig.advance(2)
        assert rig.shelly.output is True
        assert rig.state(PROBLEM) == "off"
        await rig.advance(1)
        await rig.settle(lambda: rig.state(PROBLEM) == "on", "the problem")
        assert "does not switch itself off" in rig.attribute(PROBLEM, "messages")[0]
        assert rig.shelly.output is False
        assert (rig.ons, rig.offs) == (1, 1)
        assert rig.impulses == 1
    else:
        # The input drives the relay: a change of the contact switches it on, an impulse this
        # system did not send. Home Assistant sees the relay on and the problem stands.
        await rig.command("open")
        await rig.advance(CONFIG_TRAVEL)
        rig.sim.home.garage_remote()  # closed by the remote: the input goes on
        await rig.advance(TRAVEL)
        await rig.settle(lambda: rig.state(PROBLEM) == "on", "the problem")
        assert "without a command from this system" in rig.attribute(PROBLEM, "messages")[0]
        assert rig.impulses >= 2  # the system's one, and the Shelly's own
        assert rig.ons == 1  # the system's impulse, nothing more
        assert await refused(rig, "close") == "problem"
        await rig.advance(600, step=10)
        assert rig.ons == 1


# --- Unreachable and back (G5, G6, G8) --------------------------------------------------------


@pytest.mark.parametrize(("device", "variant"), devices("garage_unreachable_and_back"))
async def test_garage_unreachable_and_back(garage: GarageRig, device: str, variant: str) -> None:
    rig = await garage.start()
    cut = rig.sim.home.set_shelly_wifi if variant == "wifi" else rig.sim.home.set_shelly_power
    cut(False)
    await rig.settle(lambda: rig.state(COVER) == "unknown", "unknown")
    assert await refused(rig) == "contact_unknown"
    # Meanwhile the remote opens and closes the door; G8 after two minutes.
    rig.sim.home.garage_remote()
    await rig.advance(120, step=5)
    assert len(rig.messages("unreachable")) == 1
    cut(True)
    await rig.advance(60, step=5)
    await rig.settle(lambda: rig.state(COVER) == "open", "back")
    # G6: it cannot know what happened meanwhile, so it waits one travel time.
    assert rig.attribute(COVER, "blocked_by") == "reconnected"
    assert await refused(rig) == "waiting"
    await rig.advance(CONFIG_TRAVEL)
    assert await refused(rig) == "not_closed"
    assert rig.impulses == 0
    assert rig.shelly.set_commands == 0


# --- A command as the connection drops (G1, G2) -----------------------------------------------


@pytest.mark.parametrize(("device", "variant"), devices("garage_command_as_connection_drops"))
async def test_garage_command_as_connection_drops(
    garage: GarageRig, device: str, variant: str
) -> None:
    rig = await garage.start()
    rig.sim.home.drop_next_shelly_command(variant.replace("-", "_"))
    with pytest.raises(HomeAssistantError) as caught:
        await rig.command("open")
    assert caught.value.translation_key == "impulse_failed"
    # It counts as sent: nothing more for the travel time, whatever the door did (G1).
    assert rig.impulses == (1 if variant == "executed" else 0)
    await rig.advance(5)
    with pytest.raises(ServiceValidationError):
        await rig.command("open")
    await rig.advance(CONFIG_TRAVEL)
    if variant == "executed":
        assert rig.door.state == "open"
        assert rig.state(PROBLEM) == "off"
    else:
        # The door did not move: the check finds it and stops everything (G2).
        assert rig.door.state == "closed"
        assert rig.state(PROBLEM) == "on"
    assert rig.impulses == (1 if variant == "executed" else 0)


# --- Power lost and back (G6) -----------------------------------------------------------------


@pytest.mark.parametrize(("device", "variant"), devices("garage_power_lost_and_back"))
async def test_garage_power_lost_and_back(garage: GarageRig, device: str, variant: str) -> None:
    rig = await garage.start(door_open=variant == "door-open")
    rig.sim.home.set_opener_power(False)
    await rig.advance(30, step=5)
    rig.sim.home.set_opener_power(True)
    await rig.advance(61, step=1)
    await rig.advance(CONFIG_TRAVEL + 5)
    # Nothing was sent by the start of the Shelly, the opener or the system.
    assert rig.impulses == 0
    assert rig.door.reference_lost  # the opener's next impulse would open (Kein Referenzpunkt)
    assert rig.state(PROBLEM) == "off"


# --- The remote behind the system's back ------------------------------------------------------


@pytest.mark.parametrize("device", devices("garage_remote_behind_the_systems_back"))
async def test_garage_remote_behind_the_systems_back(garage: GarageRig, device: str) -> None:
    rig = await garage.start()
    rig.sim.home.garage_remote()
    await rig.settle(lambda: rig.state(COVER) == "open", "open")
    assert await refused(rig) == "not_closed"
    await rig.advance(10 * 60, step=30)
    assert len(rig.messages("open")) == 1  # G8: not closed for longer than ten minutes
    rig.sim.home.garage_remote()  # closed again by the remote
    await rig.advance(TRAVEL)
    assert rig.state(COVER) == "closed"
    assert rig.impulses == 0
    assert rig.state(PROBLEM) == "off"


# --- The locked door (G2) ---------------------------------------------------------------------


@pytest.mark.parametrize("device", devices("garage_locked_door"))
async def test_garage_locked_door(garage: GarageRig, device: str) -> None:
    rig = await garage.start()
    rig.sim.home.configure_garage_door(locked=True)
    await rig.command("open")
    await rig.advance(6)
    assert rig.door.state == "closed"  # what the door did: nothing
    assert rig.state(PROBLEM) == "on"
    assert "still said closed" in rig.attribute(PROBLEM, "messages")[0]
    assert "rule G2" in rig.messages("problem")[0]
    rig.sim.home.configure_garage_door(locked=False)
    await rig.advance(CONFIG_TRAVEL)
    assert await refused(rig) == "problem"  # stopped until a person clears it
    assert rig.impulses == 1
    await rig.hass.services.async_call("cave_garage", "clear_problem", blocking=True)
    await rig.command("open")
    assert rig.impulses == 2


# --- Each wrong contact (G2) ------------------------------------------------------------------


@pytest.mark.parametrize(("device", "fault"), devices("garage_wrong_contact"))
async def test_garage_wrong_contact(garage: GarageRig, device: str, fault: str) -> None:
    rig = await garage.start(WITH_BARRIER)
    if fault == "stuck-closed":
        rig.sim.home.garage_remote()  # the door is open, the contact says closed
        await rig.advance(TRAVEL)
    rig.sim.home.configure_garage_door(contact=fault.replace("-", "_"))  # type: ignore[arg-type]
    await rig.advance(1)
    if fault == "stuck-closed":
        assert rig.state(COVER) == "closed"
        await rig.command("open")  # meant to open, it closes the open door (13.2)
        await rig.advance(6)
        assert rig.door.state == "closing"
    else:
        # Wire broken or magnet shifted: a closed door reads as not closed.
        assert rig.state(COVER) == "open"
        assert await refused(rig) == "not_closed"
        assert rig.impulses == 0
        await rig.command("close")  # meant to close, it opens the closed door
        await rig.advance(CONFIG_TRAVEL)
        assert rig.door.state == "open"
    assert rig.state(PROBLEM) == "on"
    assert rig.impulses == 1
    assert await refused(rig, "close") == "problem"
    await rig.advance(3600, step=60)
    assert rig.impulses == 1


# --- Rule G9 without a light barrier ----------------------------------------------------------


@pytest.mark.parametrize("device", devices("garage_without_light_barrier"))
async def test_garage_without_light_barrier(garage: GarageRig, device: str) -> None:
    rig = await garage.start(NO_BARRIER)
    hass = rig.hass
    # Closing is not offered.
    assert rig.attribute(COVER, "supported_features") == 1
    with pytest.raises(HomeAssistantError):
        await rig.command("close")
    # A command is refused while no named phone is at home.
    hass.states.async_set(PHONE, "not_home", ROUTER)
    assert await refused(rig) == "no_phone_home"
    # A location tracker is refused, and so is a person entity (by the validator).
    hass.states.async_set(PHONE, "home", {"source_type": "gps", "gps_accuracy": 5})
    await hass.async_block_till_done()
    assert await refused(rig) == "no_phone_home"
    assert ir.async_get(hass).async_get_issue("cave_garage", f"refused_kind_{PHONE}")
    with pytest.raises(ConfigError) as caught:
        parse({**NO_BARRIER, "phones": ["person.max"]})
    assert "person entity" in caught.value.errors[0]
    assert rig.impulses == 0
    # An arrival and a phone at home from the router's tracker: the door opens once.
    hass.states.async_set(PHONE, "home", ROUTER)
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    hass.states.async_set(CAR, "on")
    hass.states.async_set(PHONE, "not_home", ROUTER)
    await rig.advance(120, step=10)
    hass.states.async_set(CAR, "on")  # reported again on the way home
    hass.states.async_set(PHONE, "home", ROUTER)
    await rig.advance(3)
    assert rig.impulses == 1
    await rig.advance(TRAVEL)
    assert rig.door.state == "open"
    assert "opened because a phone arrived" in rig.messages("arrival")[0]
    await rig.advance(3600, step=60)
    assert rig.impulses == 1


# --- A restart sends nothing (G6) -------------------------------------------------------------


@pytest.mark.parametrize(("device", "variant"), devices("garage_restart_sends_nothing"))
async def test_garage_restart_sends_nothing(garage: GarageRig, device: str, variant: str) -> None:
    rig = await garage.start(door_open=variant == "door-open")
    await rig.hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    # The phone is home, the car connected: everything an arrival needs, but no arrival.
    rig.hass.states.async_set(CAR, "on")
    # A restart of the integration (Home Assistant's own restart is end to end, tests/e2e): a
    # changed applied copy, which the reload restarts the controller for.
    rig.write({**NO_BARRIER, "open_alert_after": 300})
    await rig.hass.services.async_call("cave_garage", "reload", blocking=True)
    await rig.hass.async_block_till_done()
    assert await refused(rig) in ("waiting", "not_closed")
    await rig.advance(600, step=10)
    assert rig.impulses == 0
    assert rig.state(COVER) == ("open" if variant == "door-open" else "closed")
    assert rig.state(SWITCH) == "on"  # stored
    assert SAFE.initial_state == "off"


@pytest.mark.parametrize("device", devices("garage_inverted_input_with_a_light_barrier"))
async def test_garage_inverted_input_with_a_light_barrier(garage: GarageRig, device: str) -> None:
    """A limit, not a rule kept: an inverted input reads every state the wrong way round, and the
    contact then agrees with every command. With a light barrier one command to close opens
    the closed door, and the check after it (G2) sees a closed door. The person who closes by
    command sees the door (G9), and the guide has the owner try the setting on the table."""
    rig = await garage.start(WITH_BARRIER)
    await changed_on_the_device(rig, ShellySettings(input_invert=True))
    await rig.command("close")
    await rig.advance(CONFIG_TRAVEL)
    assert rig.door.state == "open"
    assert rig.state(COVER) == "closed"
    assert rig.state(PROBLEM) == "off"
    assert rig.impulses == 1
