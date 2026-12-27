"""The indoor camera's rules in a running Home Assistant with simulated time (concept section 20.3,
C1 to C5): the helper of ``packages/cave_cameras.yaml`` and the automations the generator makes,
with a stand-in detection switch that records every call and a stand-in ``script.cave_notify`` that
records every message.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config import merge_packages_config
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import async_fire_time_changed, mock_restore_cache

from tests.packages.helpers import _fail
from tools import cameras, lamps
from tools.render_dashboard import camera_card, speaking

PACKAGE = Path(__file__).resolve().parents[2] / "homeassistant" / "packages" / "cave_cameras.yaml"
OCCUPIED = "binary_sensor.cave_home_occupied"
PAUSE = "input_boolean.cave_camera_pause"
LANGUAGE = "input_select.cave_message_language"
MOTION = "event.hall_motion"
SWITCH = "switch.hall_detection"
LIVE = "camera.hall_live"
RECIPIENTS = ["notify.mobile_app_one", "notify.mobile_app_two"]
ON = "switch.turn_on"
OFF = "switch.turn_off"


def data(**extra: Any) -> dict[str, Any]:
    camera = {
        "id": "hall",
        "name": "Hall camera",
        "motion": MOTION,
        "detection": SWITCH,
        "live": LIVE,
    }
    return {"version": 1, "cameras": [camera], **extra}


def automations(source: dict[str, Any]) -> list[dict[str, Any]]:
    heating = lamps.heating_of({"version": 1, "rooms": [], "presence": ["device_tracker.phone"]})
    found = cameras.automations(cameras.parse(source, heating))
    loaded: list[dict[str, Any]] = yaml.safe_load(cameras.render_automations(found))
    return loaded


async def settle() -> None:
    """Let the runs go on to their next wait; ``async_block_till_done`` would wait for them."""
    for _ in range(30):
        await asyncio.sleep(0)


class Camera:
    """The stand-in camera: its switch records every call. ``mode`` says what a call does:
    ``works`` sets the state, ``fails`` raises as Home Assistant's integration does, ``silent``
    leaves the state as it was."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.calls: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.modes: list[str] = []
        self.mode = "works"
        hass.services.async_register("switch", "turn_on", self._switch)
        hass.services.async_register("switch", "turn_off", self._switch)
        hass.services.async_register("script", "cave_notify", self._notify)

    async def _switch(self, call: ServiceCall) -> None:
        service = f"switch.{call.service}"
        self.calls.append(service)
        mode = self.modes.pop(0) if self.modes else self.mode
        if mode == "fails":
            raise HomeAssistantError("Ring does not answer")
        if mode == "works":
            self.switch("on" if call.service == "turn_on" else "off")

    async def _notify(self, call: ServiceCall) -> None:
        self.sent.append(dict(call.data))

    def switch(self, state: str) -> None:
        self.hass.states.async_set(SWITCH, state)

    async def set(self, entity: str, state: str) -> None:
        self.hass.states.async_set(entity, state)
        await settle()

    async def occupied(self, state: str) -> None:
        await self.set(OCCUPIED, state)

    async def pause(self, on: bool) -> None:
        await self.hass.services.async_call(
            "input_boolean", "turn_on" if on else "turn_off", {"entity_id": PAUSE}
        )
        await settle()

    async def passes(self, **delta: float) -> None:
        self.freezer.tick(timedelta(**delta))
        async_fire_time_changed(self.hass)
        await settle()

    async def checked(self) -> None:
        """Past every check a call can start."""
        for _ in range(cameras.TRIES + 1):
            await self.passes(seconds=cameras.CHECK_SECONDS + 1)

    async def movement(self, event_type: str = "motion") -> None:
        self.freezer.tick(timedelta(seconds=1))
        self.hass.states.async_set(MOTION, dt_util.utcnow().isoformat(), {"event_type": event_type})
        await settle()


@pytest.fixture
def camera(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Camera:
    return Camera(hass, freezer)


async def set_up(hass: HomeAssistant, source: dict[str, Any] | None = None) -> None:
    package = load_yaml_dict(str(PACKAGE))
    config = await merge_packages_config(hass, {}, {"cave_cameras": package}, _fail)
    assert await async_setup_component(hass, "input_boolean", config)
    assert await async_setup_component(hass, "input_text", config)
    assert await async_setup_component(
        hass, "automation", {"automation": automations(source or data())}
    )
    await settle()


async def home(
    camera: Camera,
    *,
    occupied: str = "on",
    switch: str = "on",
    source: dict[str, Any] | None = None,
) -> None:
    """A running home with the automations loaded, the camera not paused."""
    camera.hass.states.async_set(OCCUPIED, occupied)
    camera.switch(switch)
    camera.hass.states.async_set(MOTION, "unknown")
    await set_up(camera.hass, source)


# ---- C1: when the detection is set ------------------------------------------------------------


@pytest.mark.parametrize(
    ("states", "calls"),
    [
        (["on", "off"], [ON]),
        (["off", "on"], [OFF]),
        (["on", "unknown"], []),
        (["off", "unavailable"], []),
        (["unknown", "on"], [OFF]),
        (["unavailable", "off"], [ON]),
        (["on", "unavailable", "off"], [ON]),
        (["off", "unavailable", "on"], [OFF]),
    ],
)
async def test_each_change_of_the_occupancy_sets_what_is_wanted_and_nothing_else(
    camera: Camera, states: list[str], calls: list[str]
) -> None:
    await home(camera, occupied=states[0])
    for state in states[1:]:
        await camera.occupied(state)
    await camera.checked()

    assert camera.calls == calls
    assert camera.sent == []


async def test_the_helper_acts_at_once(camera: Camera) -> None:
    await home(camera, occupied="off")

    await camera.pause(True)
    assert camera.calls == [OFF]
    await camera.pause(False)
    assert camera.calls == [OFF, ON]


async def test_while_the_occupancy_is_unknown_only_a_pause_says_something(camera: Camera) -> None:
    await home(camera, occupied="unknown")

    await camera.pause(True)
    assert camera.calls == [OFF]
    await camera.pause(False)
    await camera.checked()

    assert camera.calls == [OFF]  # the end of the pause wants nothing


@pytest.mark.parametrize(
    ("occupied", "paused", "calls"),
    [
        ("on", False, [OFF]),
        ("on", True, [OFF]),
        ("off", False, [ON]),
        ("off", True, [OFF]),
        ("unknown", False, []),
        ("unknown", True, [OFF]),
        ("unavailable", False, []),
        ("unavailable", True, [OFF]),
    ],
)
async def test_a_start_sets_what_is_wanted_then(
    camera: Camera, occupied: str, paused: bool, calls: list[str]
) -> None:
    mock_restore_cache(camera.hass, [State(PAUSE, "on" if paused else "off")])
    camera.hass.set_state(CoreState.starting)
    await home(camera, occupied=occupied, switch="on")
    camera.calls.clear()

    camera.hass.set_state(CoreState.running)
    camera.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle()
    await camera.checked()

    assert camera.calls == calls


async def test_a_new_installation_is_not_paused(camera: Camera) -> None:
    await home(camera)

    assert camera.hass.states.get(PAUSE).state == "off"  # type: ignore[union-attr]


async def test_a_pause_outlives_a_restart(camera: Camera) -> None:
    mock_restore_cache(camera.hass, [State(PAUSE, "on")])
    await home(camera)

    assert camera.hass.states.get(PAUSE).state == "on"  # type: ignore[union-attr]


@pytest.mark.parametrize("gone", ["unavailable", "unknown"])
@pytest.mark.parametrize(("occupied", "calls"), [("off", [ON]), ("on", [OFF]), ("unknown", [])])
async def test_a_switch_that_comes_back_gets_what_is_wanted_then(
    camera: Camera, gone: str, occupied: str, calls: list[str]
) -> None:
    await home(camera, switch=gone, occupied="unknown")
    camera.hass.states.async_set(OCCUPIED, occupied)
    await settle()
    await camera.checked()
    camera.calls.clear()
    camera.sent.clear()
    camera.switch(gone)
    await camera.passes(hours=2)

    camera.switch("off" if occupied == "off" else "on")
    await settle()
    await camera.checked()

    assert camera.calls == calls


async def test_a_reload_of_the_automations_sets_what_is_wanted(camera: Camera) -> None:
    await home(camera, occupied="off", switch="off")
    package = load_yaml_dict(str(PACKAGE))
    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={**package, "automation": automations(data())},
    ):
        await camera.hass.services.async_call("automation", "reload", blocking=True)
    await settle()

    assert camera.calls == [ON]


# ---- C2 and C3: the check ----------------------------------------------------------------------


async def test_a_change_by_hand_after_the_check_stands_until_the_next_moment(
    camera: Camera,
) -> None:
    await home(camera)
    await camera.occupied("off")
    await camera.checked()
    camera.calls.clear()

    camera.switch("off")
    await camera.passes(hours=5)
    assert camera.calls == []
    assert camera.hass.states.get(SWITCH).state == "off"  # type: ignore[union-attr]

    await camera.occupied("on")
    await camera.occupied("off")
    assert camera.calls == [OFF, ON]


async def test_a_change_by_hand_within_the_check_is_undone(camera: Camera) -> None:
    await home(camera)
    await camera.occupied("off")
    camera.switch("off")

    await camera.checked()

    assert camera.calls == [ON, ON]
    assert camera.sent == []


async def test_a_call_that_fails_twice_is_repeated_and_then_works_without_a_message(
    camera: Camera, expected_errors: list[str]
) -> None:
    expected_errors.append(r"(?s).*Ring does not answer.*")
    await home(camera, switch="off")
    camera.modes = ["fails", "fails"]

    await camera.occupied("off")
    assert camera.calls == [ON]
    await camera.passes(seconds=cameras.CHECK_SECONDS - 1)
    assert camera.calls == [ON]  # read only after 90 seconds
    await camera.checked()

    assert camera.calls == [ON, ON, ON]
    assert camera.sent == []


async def test_a_call_left_out_silently_is_found_by_the_later_reading(camera: Camera) -> None:
    """The entity shows the new state at once, and Ring's next answer puts the old one back."""
    await home(camera, switch="off")
    await camera.occupied("off")
    assert camera.hass.states.get(SWITCH).state == "on"  # type: ignore[union-attr]
    camera.switch("off")

    await camera.passes(seconds=cameras.CHECK_SECONDS + 1)

    assert camera.calls == [ON, ON]


async def test_the_switch_is_read_after_90_seconds_not_before(camera: Camera) -> None:
    """The contract's number, written out: Ring is asked once a minute, so an earlier reading
    would still see the state the entity showed by itself."""
    await home(camera, switch="off")
    camera.mode = "silent"
    await camera.occupied("off")

    await camera.passes(seconds=61)
    await camera.passes(seconds=28)
    assert camera.calls == [ON]
    await camera.passes(seconds=2)

    assert camera.calls == [ON, ON]


async def test_a_switch_that_never_takes_gives_one_message_to_each_recipient(
    camera: Camera,
) -> None:
    await home(camera, switch="off", source=data(recipients=RECIPIENTS))
    camera.mode = "silent"

    await camera.occupied("off")
    for _ in range(3):
        await camera.passes(seconds=cameras.CHECK_SECONDS + 1)
    assert camera.sent == []
    await camera.checked()
    await camera.passes(hours=3)

    assert camera.calls == [ON] * 4
    assert [message["notify_service"] for message in camera.sent] == RECIPIENTS
    message = camera.sent[0]["message"]
    assert message == (
        "Hall camera: its motion detection could not be set. Look in the camera maker's app."
    )
    assert camera.sent[0]["tag"] == "cave_camera_detection_hall"


async def test_a_wanted_state_that_becomes_unknown_ends_the_check(camera: Camera) -> None:
    await home(camera, switch="off")
    camera.mode = "silent"
    await camera.occupied("off")
    await camera.occupied("unknown")

    await camera.checked()

    assert camera.calls == [ON]
    assert camera.sent == []


async def test_a_later_moment_takes_over_from_a_check_in_progress(camera: Camera) -> None:
    await home(camera, switch="off")
    camera.mode = "silent"
    await camera.occupied("off")
    camera.mode = "works"

    await camera.occupied("on")
    await camera.checked()

    assert camera.calls == [ON, OFF]
    assert camera.sent == []


# ---- C4 and C5: movements ----------------------------------------------------------------------


async def empty(camera: Camera, source: dict[str, Any] | None = None) -> None:
    await home(camera, occupied="off", source=source)


async def test_a_movement_is_told_once_after_the_wait(camera: Camera) -> None:
    await empty(camera)

    await camera.movement()
    seen = dt_util.as_local(dt_util.utcnow()).strftime("%H:%M")
    await camera.passes(seconds=119)
    assert camera.sent == []
    await camera.passes(seconds=2)

    [message] = camera.sent
    assert message["title"] == "Camera"
    assert message["message"] == f"Hall camera saw a movement at {seen}."
    assert message["tag"] == message["notification_id"] == "cave_camera_motion_hall"
    assert message["actions"] == [
        {"action": "URI", "title": "Open live picture", "uri": "/cave-heating/more"}
    ]
    assert "notify_service" not in message


async def test_the_message_is_in_german_and_goes_to_each_recipient_once(camera: Camera) -> None:
    camera.hass.states.async_set(LANGUAGE, "Deutsch")
    await empty(camera, data(recipients=RECIPIENTS))

    await camera.movement()
    seen = dt_util.as_local(dt_util.utcnow()).strftime("%H:%M")
    await camera.passes(minutes=3)

    assert [message["notify_service"] for message in camera.sent] == RECIPIENTS
    assert {message["title"] for message in camera.sent} == {"Kamera"}
    assert {message["message"] for message in camera.sent} == {
        f"Hall camera: Bewegung um {seen} Uhr."
    }
    assert camera.sent[0]["actions"][0]["title"] == "Live-Bild öffnen"


async def test_without_a_live_picture_there_is_no_button(camera: Camera) -> None:
    source = data(wait_for_arrival=0)
    del source["cameras"][0]["live"]
    await empty(camera, source)

    await camera.movement()
    await camera.passes(seconds=1)

    [message] = camera.sent
    assert "actions" not in message


@pytest.mark.parametrize(
    "meanwhile",
    [
        [(OCCUPIED, "on")],
        [(OCCUPIED, "on"), (OCCUPIED, "off")],
        [(OCCUPIED, "unknown")],
        [(PAUSE, "on")],
        [(PAUSE, "on"), (PAUSE, "off")],
    ],
    ids=["arrival", "arrival and gone again", "unknown", "paused", "paused and resumed"],
)
async def test_what_happens_during_the_wait_stops_the_message(
    camera: Camera, meanwhile: list[tuple[str, str]]
) -> None:
    await empty(camera)
    await camera.movement()
    for entity, state in meanwhile:
        await camera.passes(seconds=10)
        if entity == PAUSE:
            await camera.pause(state == "on")
        else:
            await camera.occupied(state)

    await camera.passes(minutes=5)

    assert camera.sent == []


@pytest.mark.parametrize("occupied", ["on", "unknown", "unavailable"])
async def test_a_movement_while_somebody_may_be_home_says_nothing(
    camera: Camera, occupied: str
) -> None:
    await home(camera, occupied=occupied)
    await camera.movement()
    # Also when the home is empty by the end of the wait: it was not at the movement.
    await camera.occupied("off")
    await camera.passes(minutes=5)

    assert camera.sent == []


async def test_a_movement_while_paused_says_nothing(camera: Camera) -> None:
    await empty(camera)
    await camera.pause(True)
    await camera.movement()
    await camera.pause(False)
    await camera.passes(minutes=5)

    assert camera.sent == []


async def test_ten_movements_give_one_message_and_one_after_quiet_for_another(
    camera: Camera,
) -> None:
    await empty(camera, data(quiet_for=10))
    for _ in range(10):
        await camera.movement()
        await camera.passes(seconds=20)
    assert len(camera.sent) == 1
    await camera.passes(minutes=7)
    await camera.movement()
    await camera.passes(minutes=2)
    assert len(camera.sent) == 1  # within ten minutes of the message

    await camera.passes(minutes=1)
    await camera.movement()
    await camera.passes(minutes=3)

    assert len(camera.sent) == 2


async def test_an_event_that_comes_back_from_unavailable_is_no_movement(camera: Camera) -> None:
    await empty(camera)
    await camera.set(MOTION, "unavailable")
    camera.hass.states.async_set(MOTION, "2026-01-01T10:00:00+00:00", {"event_type": "motion"})
    await settle()
    await camera.passes(minutes=15)

    assert camera.sent == []


async def test_an_event_restored_at_a_start_is_no_movement(camera: Camera) -> None:
    """Home Assistant's placeholder first, ``unavailable``, then the entity with its old state."""
    camera.hass.set_state(CoreState.starting)
    camera.hass.states.async_set(OCCUPIED, "off")
    camera.switch("on")
    camera.hass.states.async_set(MOTION, "unavailable", {"restored": True})
    await set_up(camera.hass)
    camera.hass.states.async_set(MOTION, "2026-01-01T10:00:00+00:00", {"event_type": "motion"})
    camera.hass.set_state(CoreState.running)
    camera.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle()
    await camera.passes(minutes=15)

    assert camera.sent == []


async def test_a_start_with_an_event_entity_that_never_fired_tells_the_first_movement(
    camera: Camera,
) -> None:
    await empty(camera)
    await camera.movement()
    await camera.passes(minutes=3)

    assert len(camera.sent) == 1


async def test_another_event_type_is_no_movement(camera: Camera) -> None:
    await empty(camera)
    await camera.movement("ding")
    await camera.passes(minutes=5)

    assert camera.sent == []


# ---- What the dashboard's card says -------------------------------------------------------------


@pytest.mark.parametrize(
    ("switch", "paused", "english", "german"),
    [
        ("on", "off", "watching", "beobachtet"),
        ("on", "on", "watching", "beobachtet"),
        ("off", "off", "not watching", "beobachtet nicht"),
        ("off", "on", "paused", "pausiert"),
        ("unavailable", "off", "not reachable", "nicht erreichbar"),
        ("unavailable", "on", "not reachable", "nicht erreichbar"),
    ],
)
async def test_the_card_says_what_the_detection_does(
    hass: HomeAssistant, switch: str, paused: str, english: str, german: str
) -> None:
    camera = cameras.Camera(
        id="hall", name="{{ 1 }} *Hall*", motion=MOTION, detection=SWITCH, live=LIVE
    )
    hass.states.async_set(SWITCH, switch)
    hass.states.async_set(PAUSE, paused)

    for language, words, tap in (
        ("en", english, "Tap for the live picture."),
        ("de", german, "Tippe für das Live-Bild."),
    ):
        with speaking(language):
            card = camera_card(camera)
        rendered = Template(card["content"], hass).async_render(parse_result=False)
        # The name is shown as written: neither a template nor Markdown.
        assert rendered.strip().splitlines() == [rf"**{{{{ 1 }}}} \*Hall\***: {words}", "", tap]


@pytest.mark.parametrize(
    ("tracker", "switch", "said"),
    [
        ("not_home", "on", "not reachable"),
        ("not_home", "off", "not reachable"),
        ("home", "on", "watching"),
        ("home", "off", "not watching"),
        ("unavailable", "on", "watching"),
        ("unknown", "on", "watching"),
    ],
)
async def test_the_card_says_not_reachable_for_a_camera_off_the_network(
    hass: HomeAssistant, tracker: str, switch: str, said: str
) -> None:
    camera = cameras.Camera(
        id="hall", name="Hall", motion=MOTION, detection=SWITCH, network="device_tracker.hall"
    )
    hass.states.async_set("device_tracker.hall", tracker)
    hass.states.async_set(SWITCH, switch)
    hass.states.async_set(PAUSE, "off")

    for language, expected in (("en", said), ("de", None)):
        with speaking(language):
            card = camera_card(camera)
        rendered = Template(card["content"], hass).async_render(parse_result=False).strip()
        if expected is None:
            assert ("nicht erreichbar" in rendered) == (said == "not reachable")
        else:
            assert rendered == f"**Hall**: {expected}"


async def test_a_name_that_holds_a_placeholder_does_not_break_the_card(
    hass: HomeAssistant,
) -> None:
    card = camera_card(
        cameras.Camera(id="hall", name="SWITCH NAME", motion=MOTION, detection=SWITCH)
    )
    hass.states.async_set(SWITCH, "on")

    rendered = Template(card["content"], hass).async_render(parse_result=False)

    assert rendered.strip() == "**SWITCH NAME**: watching"
