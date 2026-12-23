"""A movement right after a lamp of the lived-in look was switched (rule B21, concept section
18.3), in a running Home Assistant with simulated time. The camera is the stand-in of
tests/packages/test_cameras_ha.py.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config import merge_packages_config
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict

from tests.packages.helpers import _fail
from tests.packages.test_cameras_ha import (
    LANGUAGE,
    MOTION,
    OCCUPIED,
    PACKAGE,
    SWITCH,
    Camera,
    data,
    settle,
)
from tools import cameras, lamps

LAMPS = ("switch.desk", "light.hall")
SENTENCE = "A lamp was switched shortly before."


@pytest.fixture
def camera(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Camera:
    return Camera(hass, freezer)


async def home(
    camera: Camera, watched: tuple[str, ...] = LAMPS, source: dict[str, Any] | None = None
) -> None:
    hass = camera.hass
    hass.states.async_set(OCCUPIED, "off")
    camera.switch("on")
    hass.states.async_set(MOTION, "unknown")
    for entity in LAMPS:
        hass.states.async_set(entity, "off")
    heating = lamps.heating_of({"version": 1, "rooms": [], "presence": ["device_tracker.phone"]})
    found = cameras.automations(cameras.parse(source or data(), heating), watched)
    loaded: list[dict[str, Any]] = yaml.safe_load(cameras.render_automations(found))
    package = load_yaml_dict(str(PACKAGE))
    config = await merge_packages_config(hass, {}, {"cave_cameras": package}, _fail)
    assert await async_setup_component(hass, "input_boolean", config)
    assert await async_setup_component(hass, "automation", {"automation": loaded})
    # An hour: the lamps' first states are long ago.
    await camera.passes(hours=1)
    camera.sent.clear()


async def moved(camera: Camera) -> None:
    await camera.movement()
    await camera.passes(minutes=cameras.DEFAULT_WAIT, seconds=1)


def told(camera: Camera) -> list[tuple[str, str, bool]]:
    """Each message's tag, id and whether it has the lamp's sentence."""
    return [
        (sent["tag"], sent["notification_id"], sent["message"].endswith(SENTENCE))
        for sent in camera.sent
    ]


REAL = ("cave_camera_motion_hall", "cave_camera_motion_hall", False)
LAMP_SEEN = ("cave_camera_motion_hall-lamp", "cave_camera_motion_hall-lamp", True)


@pytest.mark.parametrize("lamp", LAMPS)
async def test_a_movement_after_a_lamp_is_told_beside_a_real_one(camera: Camera, lamp: str) -> None:
    await home(camera)
    await moved(camera)
    await camera.passes(minutes=cameras.DEFAULT_QUIET)

    await camera.set(lamp, "on")
    await camera.passes(seconds=10)
    await moved(camera)

    assert told(camera) == [REAL, LAMP_SEEN]
    real, lamp_seen = (sent["message"] for sent in camera.sent)
    for message in (real, lamp_seen):
        assert message.startswith("Hall camera saw a movement at ")
    assert real.endswith(".")
    assert lamp_seen.endswith(f". {SENTENCE}")
    await camera.passes(minutes=1)
    await moved(camera)  # the lamp's message began no quiet time

    assert told(camera) == [REAL, LAMP_SEEN, REAL]
    await moved(camera)  # a real one does
    assert len(camera.sent) == 3


@pytest.mark.parametrize(("seconds", "sentence"), [(59, True), (61, False)])
async def test_a_lamp_counts_for_a_minute(camera: Camera, seconds: int, sentence: bool) -> None:
    await home(camera)
    await camera.set(LAMPS[0], "on")
    camera.freezer.tick(seconds - 1)  # the movement itself comes a second later

    await moved(camera)

    assert told(camera) == [LAMP_SEEN if sentence else REAL]


async def test_a_lamp_switched_during_the_wait_adds_nothing(camera: Camera) -> None:
    await home(camera)
    await camera.movement()
    await camera.set(LAMPS[0], "on")
    await camera.passes(minutes=cameras.DEFAULT_WAIT, seconds=1)

    assert told(camera) == [REAL]


async def test_the_sentence_is_in_the_language_of_the_messages(camera: Camera) -> None:
    await home(camera)
    camera.hass.states.async_set(LANGUAGE, "Deutsch")
    await camera.set(LAMPS[0], "on")

    await moved(camera)

    [sent] = camera.sent
    assert sent["message"].endswith(" Kurz davor wurde eine Lampe geschaltet.")
    assert "Bewegung" in sent["message"]


async def test_a_lamp_that_is_not_there_is_no_error(camera: Camera) -> None:
    await home(camera, ("switch.nowhere", LAMPS[0]))

    await moved(camera)

    assert told(camera) == [REAL]
    assert camera.hass.states.get(SWITCH) is not None


async def test_no_cameras_message_replaces_another_cameras(camera: Camera) -> None:
    """A camera may be called as another one's lamp message would be."""
    source = data()
    source["cameras"].append(
        {
            "id": "hall_lamp",
            "name": "Hall lamp camera",
            "motion": "event.door_motion",
            "detection": "switch.door_detection",
        }
    )
    camera.hass.states.async_set("event.door_motion", "unknown")
    camera.hass.states.async_set("switch.door_detection", "on")
    await home(camera, source=source)
    await camera.set(LAMPS[0], "on")
    await moved(camera)

    camera.freezer.tick(cameras.LAMP_SECONDS)
    camera.hass.states.async_set(
        "event.door_motion", dt_util.utcnow().isoformat(), {"event_type": "motion"}
    )
    await settle()
    await camera.passes(minutes=cameras.DEFAULT_WAIT, seconds=1)

    first, second = (sent["tag"] for sent in camera.sent)
    assert first != second
