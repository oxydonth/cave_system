"""The lamps' remote, a Shelly BLU RC Button 4 ZB, through Home Assistant's real Bluetooth and
BTHome integrations (work package 65, concept sections 18.1, 18.2 and 18.3, B6).

The simulated remote (``cave_sim.bthome.remote``) builds its BTHome v2 advertisements, encrypted
with a key made for each test, and ``tests/devices/remote_rig.py`` hands them to Home Assistant's
Bluetooth manager in-process: the pipeline's runners have no Bluetooth. Each test is a row of the
device matrix (``tests/devices/capabilities.py``). Every address is in the range kept for
documentation, and every time is invented.
"""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from cave_sim.bthome.remote import ENCRYPTED, KINDS, Remote
from tests.devices.capabilities import devices
from tests.devices.remote_rig import ADDRESS, BATTERY, BTHOME, DEVICE, Radio, button, standalone


@pytest.fixture
async def radio(hass: HomeAssistant, freezer: Any, enable_bluetooth: None) -> Radio:
    """The remote added to Home Assistant with its key."""
    return await standalone(hass, freezer)


@pytest.fixture
def events(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Every ``bthome_ble_event`` the integration fires, as (button, kind), in order."""
    fired: list[tuple[str, str]] = []

    @callback  # in the event loop, in order: a plain function would run in the executor
    def record(event: Event[Any]) -> None:
        fired.append((event.data["event_class"], event.data["event_type"]))

    hass.bus.async_listen("bthome_ble_event", record)
    return fired


def reauthenticating(hass: HomeAssistant) -> bool:
    return any(
        flow["handler"] == BTHOME and flow["context"].get("source") == "reauth"
        for flow in hass.config_entries.flow.async_progress()
    )


# --------------------------------------------------------------------------- the entities
@pytest.mark.parametrize("device", devices("remote_entities"))
async def test_remote_entities(radio: Radio, hass: HomeAssistant, device: str) -> None:
    # The beacon: the battery, and no button yet.
    await radio.hear(radio.remote.beacon())
    assert radio.registered() == [
        BATTERY,
        f"sensor.{DEVICE}_packet_id",
        f"sensor.{DEVICE}_signal_strength",
    ]
    assert [hass.states.get(button(n)) for n in range(1, 5)] == [None] * 4

    # The first press of button 2 makes its entity, with that press as its first state.
    await radio.push(2, "long_press")
    assert hass.states.get(button(2)) is not None
    assert radio.event_type(2) == "long_press"
    assert [hass.states.get(button(n)) for n in (1, 3, 4)] == [None] * 3

    await radio.first_presses()
    assert radio.registered() == sorted(
        [
            *(button(n) for n in range(1, 5)),
            BATTERY,
            f"sensor.{DEVICE}_packet_id",
            f"sensor.{DEVICE}_signal_strength",
        ]
    )
    state = hass.states.get(button(1))
    assert state is not None
    assert state.attributes["device_class"] == "button"
    # Home Assistant's list of kinds includes hold_release, which the remote does not send.
    assert state.attributes["event_types"] == [*KINDS, "hold_release"]
    [entry] = dr.async_entries_for_config_entry(dr.async_get(hass), radio.entry.entry_id)
    assert entry.name == "BTHome sensor 53B4"
    assert (dr.CONNECTION_BLUETOOTH, ADDRESS) in entry.connections


@pytest.mark.parametrize("device", devices("remote_kinds_of_press"))
async def test_remote_kinds_of_press(
    radio: Radio, hass: HomeAssistant, events: list[tuple[str, str]], device: str
) -> None:
    await radio.first_presses()
    events.clear()
    for number in range(1, 5):
        for kind in KINDS:
            before = {n: hass.states.get(button(n)) for n in range(1, 5)}
            await radio.push(number, kind)

            assert radio.event_type(number) == kind
            assert events[-1] == (f"button_{number}", kind)
            for other in set(range(1, 5)) - {number}:
                assert hass.states.get(button(other)) == before[other]

    # One event per press: the three copies of each are one.
    assert len(events) == 4 * len(KINDS)


@pytest.mark.parametrize("device", devices("remote_battery_and_firmware"))
async def test_remote_battery_and_firmware(radio: Radio, hass: HomeAssistant, device: str) -> None:
    radio.remote.battery = 87
    await radio.hear(radio.remote.beacon())

    battery = hass.states.get(BATTERY)
    assert battery is not None
    assert (battery.state, battery.attributes["unit_of_measurement"]) == ("87", "%")
    # bthome-ble reads the beacon's firmware, but Home Assistant's BTHome integration writes the
    # device's version only at a press, from that packet, which has none: the device shows the
    # BTHome version, and the owner's checklist reads the firmware in Shelly's app.
    [entry] = dr.async_entries_for_config_entry(dr.async_get(hass), radio.entry.entry_id)
    assert entry.sw_version is None
    await radio.push(1)
    [entry] = dr.async_entries_for_config_entry(dr.async_get(hass), radio.entry.entry_id)
    assert entry.sw_version == "BTHome BLE v2 (encrypted)"

    radio.remote.battery = 19  # below the 20 % at which "Low battery" warns (section 18.4)
    await radio.advance(15 * 60)
    await radio.hear(radio.remote.beacon())
    battery = hass.states.get(BATTERY)
    assert battery is not None
    assert battery.state == "19"


# ------------------------------------------------------------------- one packet, one event
@pytest.mark.parametrize(("device", "variant"), devices("remote_repeated_packet"))
async def test_remote_repeated_packet(
    radio: Radio, events: list[tuple[str, str]], device: str, variant: str
) -> None:
    await radio.first_presses()
    events.clear()
    advertisement = await radio.push(1)  # heard three times within 1.5 s
    assert events == [("button_1", "press")]

    # The same packet again: within bthome-ble's 4 s by its packet id, later as the same data.
    await radio.hear(advertisement, after=2.0 if variant == "within-4-s" else 60.0)

    assert events == [("button_1", "press")]
    await radio.push(1)
    assert events == [("button_1", "press")] * 2


# ------------------------------------------------------------------------------ encryption
@pytest.mark.parametrize(("device", "variant"), devices("remote_encryption"))
async def test_remote_encryption(
    radio: Radio, hass: HomeAssistant, events: list[tuple[str, str]], device: str, variant: str
) -> None:
    await radio.first_presses()
    events.clear()
    assert radio.key is not None
    assert radio.remote.sent[-1].data[0] & ENCRYPTED  # what the remote sends

    if variant == "plain":
        # The encryption switched off in Shelly's app, or a forger without the key.
        await radio.push(1, plain=True)
        assert events == []
        assert radio.encryption_removed()
        # The remote encrypted again: its presses act, and the repair goes.
        await radio.push(1)
        assert events == [("button_1", "press")]
        assert not radio.encryption_removed()
    elif variant == "another-key":
        forger = Remote(ADDRESS, bytes(reversed(radio.key)), counter=radio.remote.counter + 10)
        for _ in range(2):
            await radio.hear(forger.press(1), after=1.0)
        assert events == []
        # Home Assistant asks for the key again, as when the remote got a new one (B6).
        await hass.async_block_till_done()
        assert reauthenticating(hass)
    else:
        radio.remote.counter = 1000
        await radio.push(1)
        assert events == [("button_1", "press")]
        # A packet recorded earlier, with its lower counter, is refused while Home Assistant runs.
        recorded = Remote(ADDRESS, radio.key, counter=499, packet_id=radio.remote.packet_id + 5)
        await radio.hear(recorded.press(2), after=1.0)
        assert events == [("button_1", "press")]
        # One with a counter below 100 is taken, as after a change of the battery: what B4 bounds.
        restarted = Remote(ADDRESS, radio.key, counter=0, packet_id=radio.remote.packet_id + 9)
        await radio.hear(restarted.press(2), after=5.0)
        assert events == [("button_1", "press"), ("button_2", "press")]


# ------------------------------------------------------------------------------ the flag
@pytest.mark.parametrize(("device", "variant"), devices("remote_sleepy_flag"))
async def test_remote_sleepy_flag(
    hass: HomeAssistant,
    freezer: Any,
    enable_bluetooth: None,
    events: list[tuple[str, str]],
    device: str,
    variant: str,
) -> None:
    radio = await standalone(hass, freezer, sleepy=variant == "sleepy")

    await radio.hear(radio.remote.beacon())
    assert radio.entry.data.get("sleepy_device", False) is (variant == "sleepy")
    assert radio.entry.runtime_data.sleepy_device is (variant == "sleepy")

    await radio.first_presses()
    events.clear()
    await radio.push(3, "double_press")
    assert events == [("button_3", "double_press")]
    state = hass.states.get(button(3))
    assert state is not None
    assert state.state != "unavailable"
