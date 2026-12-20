"""Rules B4 and B5 of concept section 18.3 through Home Assistant: what the remote's buttons do.

The automations are the ones ``tools/render_dashboard.py`` writes from the ``remote`` of the
applied ``lamps.yaml``, loaded through the include in the repository's ``configuration.yaml``, on
the simulated Shelly Plug M Gen3 that Home Assistant's real Shelly integration reaches; the
remote is the simulated Shelly BLU RC Button 4 ZB, encrypted with a key made for the test and
heard through Home Assistant's real Bluetooth and BTHome integrations
(``tests/devices/remote_rig.py``). Nothing here is written by hand for the test. Time is the
test's own, and every time is invented.

The file maps button 1's press to the living room lamp and button 2's to the winter garden lamp,
as the owner's does, and button 2's hold to the night light. A toggle is counted where it
arrives: the ``toggle`` calls through Home Assistant per lamp, and the relay commands the plug
received. Each test is a row of the device matrix (``tests/devices/capabilities.py``).
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from habluetooth import get_manager
from homeassistant.components.trace.const import DATA_TRACE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from tests.devices.capabilities import devices
from tests.devices.lamp_rig import GARDEN, GUEST, LIVING, NIGHT
from tests.devices.remote_rig import RemoteRig, button

# Real seconds: an automation that never ends (a wait that Home Assistant's test clock cannot
# time out) makes a test fail instead of holding the pipeline.
pytestmark = pytest.mark.timeout(120)


@pytest.fixture
def remote(hass: HomeAssistant, freezer: Any, simulated_home: Any) -> RemoteRig:
    return RemoteRig(hass, freezer, simulated_home)


def runs(rig: RemoteRig, automation_id: str) -> list[str | None]:
    """How each run of the automation of that id ended, oldest first, from its traces: what the
    owner reads in Home Assistant (``finished``, ``failed_conditions``, ...)."""
    buckets = rig.hass.data.get(DATA_TRACE, {}).get(f"automation.{automation_id}")
    if buckets is None:
        return []
    return [trace.as_short_dict()["script_execution"] for trace in buckets.runs.values()]


def stopped_at(rig: RemoteRig, automation_id: str) -> list[str]:
    """The conditions that came out false in the automation's last run, by their alias."""
    buckets = rig.hass.data[DATA_TRACE][f"automation.{automation_id}"]
    last = list(buckets.runs.values())[-1].as_extended_dict()
    conditions = last["config"]["conditions"]
    return [
        conditions[int(path.split("/")[1])]["alias"]
        for path, elements in last["trace"].items()
        if path.count("/") == 1
        and path.startswith("condition/")
        and elements[-1]["result"]["result"] is False
    ]


BUTTON_1 = "cave_remote_press_bthome_sensor_53b4_button_1"


# ------------------------------------------------------------------ a press does what is mapped
@pytest.mark.parametrize("device", devices("remote_toggles_its_lamp"))
async def test_remote_toggles_its_lamp(remote: RemoteRig, device: str) -> None:
    radio = await remote.start_remote()
    rig = remote
    lamps = (LIVING, GARDEN, NIGHT, GUEST)
    assert [rig.lamp(slug) for slug in lamps] == ["off"] * 4

    await radio.push(1)
    await rig.settle(lambda: rig.lamp(LIVING) == "on", "the living room lamp on")
    await radio.push(2)
    await rig.settle(lambda: rig.lamp(GARDEN) == "on", "the winter garden lamp on")
    await radio.push(2, "hold_press")
    await rig.settle(lambda: rig.lamp(NIGHT) == "on", "the night light on")
    assert rig.toggled(*lamps) == [1, 1, 1, 0]
    assert rig.commands(*lamps) == [1, 1, 1, 0]

    # Another kind of a mapped button, and the buttons the file leaves out, do nothing.
    await radio.push(1, "double_press")
    await radio.push(1, "long_press")
    await radio.push(2, "triple_press")
    await radio.push(3)
    await radio.push(4, "hold_press")
    await rig.advance(60)
    assert radio.event_type(4) == "hold_press"  # heard, and nothing mapped to it
    assert rig.toggled(*lamps) == [1, 1, 1, 0]
    assert rig.commands(*lamps) == [1, 1, 1, 0]

    # A toggle: the same button again switches its lamp off.
    await radio.push(1)
    await rig.settle(lambda: rig.lamp(LIVING) == "off", "the living room lamp off")
    assert rig.toggled(*lamps) == [2, 1, 1, 0]
    assert rig.commands(*lamps) == [2, 1, 1, 0]
    assert sum(rig.offs.values()) + sum(rig.ons.values()) == 0  # nothing but the toggles


# ---------------------------------------------------------------------- nothing acts later
@pytest.mark.parametrize(("device", "variant"), devices("remote_never_acts_later"))
async def test_remote_never_acts_later(remote: RemoteRig, device: str, variant: str) -> None:
    hass = remote.hass
    rig = remote
    if variant == "first-press":
        radio = await rig.start_remote(first_presses=False)
        assert hass.states.get(button(1)) is None
        # The press that makes the button's entity: Home Assistant writes it to the new entity
        # twice, a millisecond apart, and the automation's condition tells the second write by
        # its time (tools/lamps.py, CREATED_SECONDS).
        await radio.push(1)
        assert radio.event_type(1) == "press"
        await rig.advance(60)
        assert rig.toggled(LIVING) == [0]
        assert rig.lamp(LIVING) == "off"
        # The second write triggered it, and its first condition stopped it.
        assert runs(rig, BUTTON_1) == ["failed_conditions"]
        assert stopped_at(rig, BUTTON_1) == ["Not the press that created the button's entity"]
    else:
        radio = await rig.start_remote()
        await radio.push(1)
        await rig.settle(lambda: rig.lamp(LIVING) == "on", "the living room lamp on")
        assert rig.toggled(LIVING) == [1]
        if variant == "plain":
            # A plain advertisement from the encrypted remote's address: refused, with the repair.
            await radio.push(1, plain=True)
            assert radio.encryption_removed()
        elif variant == "automation-reload":
            # What `./cave apply` does after writing the automations.
            await rig.call("automation", "reload")
        elif variant == "entry-reload":
            # The remote's entry reloaded: its entities go through unavailable and come back with
            # the press they had; the last advertisement is replayed from Bluetooth's history.
            assert await hass.config_entries.async_reload(radio.entry.entry_id)
        else:
            # A start of Home Assistant: the remote's entities restored with the press they had,
            # and its last advertisement replayed from the Bluetooth history that was stored before
            # the start.
            assert await hass.config_entries.async_unload(radio.entry.entry_id)
            for number in range(1, 5):
                hass.states.async_remove(button(number))
            await hass.async_block_till_done()
            # The history is loaded at Bluetooth's start: every advertisement heard so far is
            # from before it (habluetooth's manager, as Home Assistant 2026.12.2 sets it).
            get_manager()._history_loaded_time = radio.clock
            await rig.call("automation", "reload")
            assert await hass.config_entries.async_setup(radio.entry.entry_id)
        await hass.async_block_till_done()
        await rig.advance(60)
        assert radio.event_type(1) == "press"
        assert rig.toggled(LIVING) == [1]
        assert rig.lamp(LIVING) == "on"
    assert rig.commands(LIVING) == [rig.toggled(LIVING)[0]]

    # The next press of the button acts, once.
    toggled = rig.toggled(LIVING)[0]
    await radio.push(1, after=5)
    await rig.settle(lambda: rig.toggled(LIVING) == [toggled + 1], "the next press")
    await rig.advance(60)
    assert rig.toggled(LIVING) == [toggled + 1]


# ------------------------------------------------------------- the clock set back
@pytest.mark.parametrize("device", devices("remote_clock_set_back"))
async def test_remote_clock_set_back(remote: RemoteRig, freezer: Any, device: str) -> None:
    """Home Assistant makes an event entity's state rise with every event, so after the clock is
    set back each press's state is the last one's plus a millisecond; the condition compares when
    the states were written, which follows the clock, and lets the press act."""
    radio = await remote.start_remote()
    rig = remote
    await radio.push(1)
    await rig.settle(lambda: rig.lamp(LIVING) == "on", "the living room lamp on")
    before = rig.hass.states.get(button(1))
    assert before is not None

    freezer.move_to(dt_util.utcnow() - timedelta(hours=1))  # the time server corrects the clock
    await radio.push(1)
    await rig.settle(lambda: rig.lamp(LIVING) == "off", "the living room lamp off")

    after = rig.hass.states.get(button(1))
    assert after is not None
    # The state rose by a millisecond only; the press acted all the same.
    assert dt_util.parse_datetime(after.state) - dt_util.parse_datetime(before.state) == timedelta(
        milliseconds=1
    )
    assert rig.toggled(LIVING) == [2]
    assert runs(rig, BUTTON_1)[-2:] == ["finished", "finished"]


# ----------------------------------------------------------------- a plug that is unavailable
@pytest.mark.parametrize("device", devices("remote_lamp_unavailable"))
async def test_remote_lamp_unavailable(remote: RemoteRig, device: str) -> None:
    radio = await remote.start_remote()
    rig = remote
    await rig.wifi(LIVING, False)
    before = runs(rig, BUTTON_1)

    await radio.push(1)
    await rig.advance(60)

    # The automation ran, and its condition stopped it: no toggle was sent, and the trace says so.
    assert runs(rig, BUTTON_1) == [*before, "failed_conditions"]
    assert stopped_at(rig, BUTTON_1) == ["Living room lamp: its plug is available"]
    assert rig.toggled(LIVING) == [0]
    assert rig.commands(LIVING) == [0]
    assert not rig.plug(LIVING).output

    await rig.wifi(LIVING, True)
    await radio.push(1)
    await rig.settle(lambda: rig.lamp(LIVING) == "on", "the living room lamp on")
    assert rig.toggled(LIVING) == [1]
    assert rig.commands(LIVING) == [1]


# ----------------------------------------------------------------- two presses, both act
@pytest.mark.parametrize(("device", "variant"), devices("remote_presses_in_quick_succession"))
async def test_remote_presses_in_quick_succession(
    remote: RemoteRig, freezer: Any, device: str, variant: str
) -> None:
    radio = await remote.start_remote()
    rig = remote
    plug = rig.plug(LIVING)
    first, second = radio.remote.press(1), radio.remote.press(1)
    held: list[Any] = []
    if variant == "reported-after-answer":
        # A plug that answers the command before it reports the relay's new state: the report is
        # held until the test lets it go. The simulated plug reports first, and Shelly does not
        # document the order.
        plug._notify_status = held.append  # type: ignore[method-assign]

    # The second press arrives while the first's toggle is still on its way to the plug.
    radio.send(first)
    freezer.tick(0.4)
    radio.send(second, after=0.4)
    if variant == "reported-after-answer":
        await spin(lambda: plug.set_commands == 1 and bool(held), "the first command answered")
        await spin(lambda: False, "a while", must=False)
        # The second press waits in the queue for the first's report: no second command yet.
        assert plug.set_commands == 1
        del plug._notify_status
        for changed in held:
            plug._notify_status(changed)
    await rig.settle(lambda: rig.toggled(LIVING) == [2], "both presses toggled")
    await rig.settle(lambda: plug.set_commands == 2, "both commands at the plug")
    await rig.advance(60)

    # On, then off from that state: the lamp is where it was, by two commands.
    assert rig.toggled(LIVING) == [2]
    assert rig.commands(LIVING) == [2]
    assert rig.lamp(LIVING) == "off"
    assert not plug.output


async def spin(condition: Any, what: str, *, must: bool = True, rounds: int = 500) -> None:
    """Let the event loop run, sockets included, without waiting for Home Assistant's tasks to
    end (``async_block_till_done`` would wait for the automation that waits for the report)."""
    for _ in range(rounds):
        if condition():
            return
        await asyncio.sleep(0)
    if must:
        raise AssertionError(f"{what}: not within {rounds} rounds of the event loop")
