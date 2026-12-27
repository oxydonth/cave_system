"""What the installed ``ring`` integration makes of an indoor camera, and its login (work package
115): the entities docs/cameras.md tells an owner to write into ``cameras.yaml``."""

from __future__ import annotations

import pytest
from homeassistant.components.camera import CameraEntityFeature
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from tests.ring.cloud import CAMERA_MAC, PASSWORD, SECOND_FACTOR, USERNAME
from tests.ring.names import DETECTION, LIVE, MOTION
from tests.ring.rig import Ring

# Every entity of an indoor camera (2nd generation), and whether it is on from the start.
ENTITIES = {
    MOTION: True,
    DETECTION: True,
    LIVE: True,
    "siren.hall_siren": True,
    "number.hall_volume": True,
    "sensor.hall_battery": True,
    "sensor.hall_last_activity": True,
    "sensor.hall_wi_fi_signal_category": False,
    "sensor.hall_signal_strength": False,
}
WITH_A_SUBSCRIPTION = {"camera.hall_last_recording": False, "sensor.hall_last_recording": False}


@pytest.mark.parametrize("subscription", [False, True])
async def test_the_camera_has_the_entities_the_guide_names(
    hass: HomeAssistant, ring: Ring, subscription: bool
) -> None:
    ring.cloud.subscription = subscription
    await ring.start()

    entities = er.async_entries_for_config_entry(er.async_get(hass), ring.entry.entry_id)
    assert {entity.entity_id: entity.disabled_by is None for entity in entities} == (
        ENTITIES | (WITH_A_SUBSCRIPTION if subscription else {})
    )
    [device] = dr.async_entries_for_config_entry(dr.async_get(hass), ring.entry.entry_id)
    assert (device.name, device.model) == ("Hall", "Indoor Cam (2nd Gen)")
    # The address the router lists the camera under: what `network` is looked up by.
    assert (dr.CONNECTION_NETWORK_MAC, dr.format_mac(CAMERA_MAC)) in device.connections


async def test_the_three_entities_are_of_the_kind_cameras_yaml_asks_for(
    hass: HomeAssistant, ring: Ring
) -> None:
    await ring.start()

    motion = hass.states.get(MOTION)
    assert motion is not None
    assert motion.state == "unknown"  # reachable, and nothing seen yet
    # `motion_type` of cameras.yaml is `motion` by default.
    assert motion.attributes["event_types"] == ["motion"]
    assert ring.state(DETECTION) == "on"
    live = hass.states.get(LIVE)
    assert live is not None
    assert live.attributes["supported_features"] == CameraEntityFeature.STREAM


async def test_the_detection_shows_what_the_camera_is_set_to(ring: Ring, freezer: object) -> None:
    ring.cloud.detection = False
    await ring.start()
    assert ring.state(DETECTION) == "off"

    ring.cloud.detection = True  # in Ring's app
    await ring.minutes(2)
    assert ring.state(DETECTION) == "on"


async def test_the_login_with_the_second_factor(hass: HomeAssistant, ring: Ring) -> None:
    """Part 2 of the guide, step 3."""
    form = await hass.config_entries.flow.async_init("ring", context={"source": SOURCE_USER})
    asked = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    assert (asked["type"], asked["step_id"]) == (FlowResultType.FORM, "2fa")

    done = await hass.config_entries.flow.async_configure(asked["flow_id"], {"2fa": SECOND_FACTOR})
    await ring.connected()

    assert done["type"] is FlowResultType.CREATE_ENTRY
    ring.entry = done["result"]
    assert ring.state(DETECTION) == "on"
    # What a backup holds: the token, not the password (docs/cameras.md, "If something leaks").
    assert ring.entry.data["token"]["access_token"] in ring.cloud.valid_tokens
    assert PASSWORD not in repr(ring.entry.data)
    # One device in the account's list, so that signing it out ends all of it.
    assert {call.hardware for call in ring.cloud.calls} == {ring.entry.data["device_id"]}


async def test_a_wrong_second_factor_adds_nothing(hass: HomeAssistant, ring: Ring) -> None:
    form = await hass.config_entries.flow.async_init("ring", context={"source": SOURCE_USER})
    asked = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"username": USERNAME, "password": PASSWORD}
    )
    again = await hass.config_entries.flow.async_configure(asked["flow_id"], {"2fa": "000000"})

    assert (again["type"], again["step_id"]) == (FlowResultType.FORM, "2fa")
    assert hass.config_entries.async_entries("ring") == []
    assert ring.cloud.valid_tokens == set()
