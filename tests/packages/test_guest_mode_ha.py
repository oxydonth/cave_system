"""Guest mode with the real automations (work package 103, G7 and the plan's table): the real
``cave_heating`` beside the automations the generators make for the lamps, the camera and the TV's
music, with stand-ins that record every call. Simulated time; every name and place is invented.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config import merge_packages_config
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from homeassistant.util.yaml import load_yaml_dict

from tests.cave_heating.fakes import FakeHome, async_fire_time_changed_exact, config, room
from tests.packages.helpers import _fail
from tests.packages.test_cameras_ha import PACKAGE as CAMERAS
from tests.packages.test_cameras_ha import data as camera_file
from tests.packages.test_tv_ha import LAMPS, PACKAGE
from tools import cameras, lamps, tv

MIN = timedelta(minutes=1)
ZONE = ZoneInfo("Europe/Berlin")
PHONE = "device_tracker.phone"
GUEST = "input_boolean.guest_mode"
TV, CAST = "media_player.tv", "media_player.cast"
DESK, HALL = "switch.desk", "switch.hall_lamp"
DETECTION = "switch.hall_detection"
OCCUPIED = "binary_sensor.cave_home_occupied"

HEATING = config(
    room("living_room", "climate.trv"),
    presence=[PHONE],
    guest_mode={"entity": GUEST},
    timing={"debounce": 0},
)
LAMP_FILE: dict[str, Any] = {
    "version": 1,
    "lamps": [
        {"id": "desk", "name": "Desk", "entity": DESK},
        {"id": "hall", "name": "Hall", "entity": HALL, "dusk": {"off_at": "23:00"}},
    ],
}
TV_FILE: dict[str, Any] = {
    "version": 1,
    "name": "TV",
    "tv": TV,
    "cast": CAST,
    "room": "living_room",
    "welcome": {"video": "example-id_", "from": "14:00", "until": "21:00", "volume": 30},
}


class Stand:
    """The plugs, the camera's switch and the TV: every call is recorded and obeyed."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, str]] = []
        for domain, services in (
            ("switch", ("turn_on", "turn_off")),
            ("media_player", ("turn_on", "turn_off", "volume_set", "play_media")),
        ):
            for service in services:
                hass.services.async_register(domain, service, self._call)

    async def _call(self, call: ServiceCall) -> None:
        targets = call.data["entity_id"]
        for entity in [targets] if isinstance(targets, str) else targets:
            self.calls.append((entity, call.service))
            if call.domain == "switch":
                self.hass.states.async_set(entity, "on" if call.service == "turn_on" else "off")

    def of(self, entity: str) -> list[str]:
        return [service for target, service in self.calls if target == entity]


async def settle() -> None:
    for _ in range(60):
        await asyncio.sleep(0)


async def set_up(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    *,
    at: int,
    guest: str,
    phone: str,
    file: dict[str, Any] = HEATING,
) -> tuple[FakeHome, Stand]:
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.config.latitude, hass.config.longitude = 50.0, 10.0
    freezer.move_to(datetime(2030, 1, 8, at, 0, tzinfo=ZONE))
    home = FakeHome(hass)
    await home.async_setup()
    await home.thermostat("climate.trv", target=21.0)
    stand = Stand(hass)
    home.set(PHONE, phone)
    home.set(GUEST, guest)
    for entity in (DESK, HALL, DETECTION, TV):
        home.set(entity, "off")
    home.set(CAST, "off", volume_level=0.95)
    home.set("event.hall_motion", "unknown")
    await home.start(file)

    heating = lamps.heating_of(file)
    household = tv.household_of(file)
    found = lamps.automations(lamps.parse(LAMP_FILE, heating))
    loaded = yaml.safe_load(lamps.render_automations(found))
    loaded += yaml.safe_load(
        cameras.render_automations(cameras.automations(cameras.parse(camera_file(), heating)))
    )
    loaded += yaml.safe_load(
        tv.render_automations(
            tv.automations(tv.parse(TV_FILE, household=household), household, (DESK, HALL), ())
        )
    )
    assert await async_setup_component(hass, "persistent_notification", {})
    packages = {
        "cave_tv": load_yaml_dict(str(PACKAGE)),
        "cave_lamps": load_yaml_dict(str(LAMPS)),
        "cave_cameras": load_yaml_dict(str(CAMERAS)),
    }
    merged = await merge_packages_config(hass, {}, packages, _fail)
    merged["automation guest"] = loaded
    for domain in ("input_boolean", "input_button", "input_text", "automation"):
        assert await async_setup_component(hass, domain, merged), domain
    await settle()
    await hass.services.async_call(
        "input_boolean", "turn_on", {"entity_id": "input_boolean.cave_tv_welcome"}, blocking=True
    )
    await settle()
    home.set(GUEST, guest)  # the real helpers were set up; the test's own stays as it was
    await settle()
    return home, stand


async def passes(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Simulated time in steps of 30 seconds; ``async_block_till_done`` would wait for the
    automations' waits."""
    for _ in range(int(delta / timedelta(seconds=30))):
        freezer.tick(timedelta(seconds=30))
        async_fire_time_changed_exact(hass)
        await settle()


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return True


@pytest.mark.parametrize("guest", ["on", "off"])
async def test_the_residents_leave(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, guest: str
) -> None:
    """With guest mode no lamp goes off, a plug that comes back stays on, the camera does not
    watch and the dusk lamp goes on. Without it, each of them does the opposite."""
    home, stand = await set_up(hass, freezer, at=12, guest=guest, phone="home")
    home.set(DESK, "on")
    await settle()
    stand.calls.clear()
    home.set(PHONE, "not_home")
    await passes(hass, freezer, 60 * MIN)
    home.set(DESK, "unavailable")
    await passes(hass, freezer, MIN)
    home.set(DESK, "on")
    await passes(hass, freezer, MIN)

    on = guest == "on"
    assert stand.of(DESK) == ([] if on else ["turn_off", "turn_off"])
    assert hass.states.get(DETECTION).state == ("off" if on else "on")  # type: ignore[union-attr]

    await passes(hass, freezer, timedelta(hours=5))
    assert stand.of(HALL).count("turn_on") == (1 if on else 0)


@pytest.mark.parametrize("who", ["guest mode", "a resident"])
async def test_switched_on_in_an_empty_home_in_the_evening(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, who: str
) -> None:
    """G7: it lights no lamp and starts no music; a resident's arrival does both."""
    home, stand = await set_up(hass, freezer, at=16, guest="off", phone="not_home")
    await passes(hass, freezer, timedelta(hours=2))
    assert hass.states.get(OCCUPIED).state == "off"  # type: ignore[union-attr]
    assert hass.states.get(DETECTION).state == "on"  # type: ignore[union-attr]
    home.set(HALL, "off")
    stand.calls.clear()

    home.set(GUEST if who == "guest mode" else PHONE, "on" if who == "guest mode" else "home")
    await passes(hass, freezer, MIN)

    assert hass.states.get(OCCUPIED).state == "on"  # type: ignore[union-attr]
    assert hass.states.get(DETECTION).state == "off"  # type: ignore[union-attr]
    arrived = who == "a resident"
    assert stand.of(HALL) == (["turn_on"] if arrived else [])
    assert ("turn_on" in stand.of(TV)) is arrived


@pytest.mark.parametrize("lost", ["removed", "unavailable"])
async def test_a_lost_helper_does_not_keep_the_residents_in_the_dark(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, lost: str
) -> None:
    home, stand = await set_up(hass, freezer, at=16, guest="off", phone="not_home")
    await passes(hass, freezer, timedelta(hours=2))
    if lost == "removed":
        hass.states.async_remove(GUEST)
    else:
        home.set(GUEST, "unavailable")
    await settle()
    home.set(HALL, "off")
    stand.calls.clear()

    home.set(PHONE, "home")
    await passes(hass, freezer, MIN)

    assert stand.of(HALL) == ["turn_on"]


async def test_an_arrival_after_guest_mode_has_ended_lights_the_lamp_and_starts_the_music(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    home, stand = await set_up(hass, freezer, at=16, guest="on", phone="home")
    home.set(PHONE, "not_home")
    await passes(hass, freezer, 30 * MIN)
    home.set(GUEST, "off")
    await passes(hass, freezer, timedelta(minutes=100))
    assert hass.states.get(OCCUPIED).state == "off"  # type: ignore[union-attr]
    home.set(HALL, "off")
    stand.calls.clear()

    home.set(PHONE, "home")
    await passes(hass, freezer, MIN)

    assert stand.of(HALL) == ["turn_on"]
    assert "turn_on" in stand.of(TV)


async def test_a_guest_alone_switches_the_tv_on_and_it_stays_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Guest mode and the TV in its room (concept section 23, F16) together."""
    home, stand = await set_up(hass, freezer, at=12, guest="on", phone="home")
    home.set(PHONE, "not_home")
    await passes(hass, freezer, 60 * MIN)
    stand.calls.clear()

    await hass.services.async_call(
        "input_button", "press", {"entity_id": "input_button.cave_tv_on"}, blocking=True
    )
    await settle()
    home.set(TV, "on")
    await passes(hass, freezer, 60 * MIN)

    assert stand.of(TV) == ["turn_on"]
