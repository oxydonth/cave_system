"""Ring or Google not reachable, and how it comes back (concept section 20.2; docs/cameras.md,
"The limits"): the installed ``ring`` integration with its push receiver."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import Template
from pytest_homeassistant.common import async_mock_service
from ring_doorbell.exceptions import RingTimeout

from tests.ring.cloud import SUBSCRIPTION
from tests.ring.names import CAMERA_NAME, DETECTION, LIVE, MOTION
from tests.ring.rig import RECIPIENTS, Ring
from tools import cameras
from tools.render_dashboard import camera_card, speaking

pytestmark = pytest.mark.usefixtures("freezer")


async def tells_a_movement(ring: Ring) -> bool:
    """Whether one movement now gives one message to each recipient."""
    ring.sent.clear()
    if ring.google.lines and not ring.google.line.closed:
        await ring.pushed()
    await ring.minutes(15)
    assert len(ring.sent) in (0, len(RECIPIENTS))
    return bool(ring.sent)


def card(hass: HomeAssistant) -> str:
    """What the dashboard's card says of the camera."""
    with speaking("en"):
        found = camera_card(
            cameras.Camera(id="hall", name=CAMERA_NAME, motion=MOTION, detection=DETECTION)
        )
    return str(Template(found["content"], hass).async_render(parse_result=False)).strip()


def unretrieved_is_fine(*kinds: type[Exception]) -> None:
    """Home Assistant only logs that the start of the push receiver raised one of ``kinds``; its
    test library makes an error of the test of it."""
    loop = asyncio.get_running_loop()
    others = loop.get_exception_handler()

    def handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        if not isinstance(context.get("exception"), kinds) and others is not None:
            others(loop, context)

    loop.set_exception_handler(handler)


async def test_ring_unreachable_at_the_start_is_tried_again_until_it_answers(ring: Ring) -> None:
    ring.cloud.detection = False
    ring.cloud.names.reachable = False
    await ring.start(loads=False)
    await ring.automate(occupied="off")
    assert ring.entry.state is ConfigEntryState.SETUP_RETRY
    await ring.minutes(10)
    assert ring.cloud.calls == []

    ring.cloud.names.reachable = True
    await ring.minutes(12)

    assert ring.entry.state is ConfigEntryState.LOADED
    # The switch came to life while the home is empty: set at once (C1).
    assert ring.cloud.detection_requests() == [True]
    assert await tells_a_movement(ring)


async def test_after_an_outage_of_the_internet_everything_comes_back_by_itself(
    ring: Ring,
) -> None:
    await ring.start()
    await ring.automate(occupied="on")
    await ring.checked()
    asked = len(ring.cloud.detection_requests())
    ring.cloud.names.reachable = ring.google.reachable = False
    ring.google.line.close()
    await ring.minutes(3)
    assert ring.state(DETECTION) == ring.state(LIVE) == "unavailable"
    assert card(ring.hass) == "**Hall**: not reachable"
    await ring.occupied("off")
    await ring.minutes(12)

    ring.cloud.names.reachable = ring.google.reachable = True
    await ring.minutes(10)

    assert ring.cloud.detection_requests()[asked:] == [True]
    assert card(ring.hass) == "**Hall**: watching"
    assert ring.google.logins == 2
    assert await tells_a_movement(ring)


async def test_a_push_connection_that_was_given_up_is_opened_again(ring: Ring) -> None:
    """After five tries firebase-messaging stops for good; ring-doorbell looks once a minute."""
    await ring.start()
    await ring.automate(occupied="off")
    ring.google.reachable = False
    ring.google.line.close()
    await ring.minutes(15)
    # The card says what the detection is set to.
    assert ring.state(MOTION) == "unknown"
    assert card(ring.hass) == "**Hall**: watching"

    ring.google.reachable = True
    await ring.minutes(3)

    assert ring.google.logins == 2
    assert await tells_a_movement(ring)


async def test_google_refusing_the_registration_is_tried_again(ring: Ring) -> None:
    ring.google.registers = False
    await ring.start()
    await ring.automate(occupied="off")
    await ring.minutes(6)
    assert ring.google.logins == 0

    ring.google.registers = True
    await ring.minutes(6)

    assert await tells_a_movement(ring)


async def test_the_subscription_of_the_pushes_is_renewed_twice_a_day(ring: Ring) -> None:
    await ring.start()
    await ring.automate(occupied="off")
    assert len(ring.cloud.asked(SUBSCRIPTION)) == 1

    await ring.leaps(hours=12)
    await ring.minutes(2)

    assert [
        call.body["device"]["push_notification_token"]
        for call in ring.cloud.calls
        if call.path == SUBSCRIPTION
    ] == ["invented-push-token"] * 2
    assert await tells_a_movement(ring)


@pytest.mark.parametrize("answer", ["error", "nothing", "no registration"])
async def test_after_a_failed_start_of_the_push_receiver_a_reload_is_needed(
    ring: Ring, answer: str
) -> None:
    """docs/cameras.md, "The limits": the motion entity stays unavailable until the integration is
    loaded anew, the card says so and rule C11 tells it. If this test fails because the integration
    tries again by itself, take that out of the guide."""
    cloud = ring.cloud
    if answer == "no registration":
        ring.google.registers = False
        ring.google.refusal = aiohttp.ClientConnectionError("invented")
    else:
        cloud.next(SUBSCRIPTION, cloud.status(503) if answer == "error" else cloud.silence())
    unretrieved_is_fine(RingTimeout, aiohttp.ClientConnectionError)
    await ring.start()
    ring.google.registers = True
    await ring.automate(occupied="off")
    await ring.minutes(30)

    assert len(cloud.asked(SUBSCRIPTION)) == (0 if answer == "no registration" else 1)
    assert ring.google.logins == 0
    assert ring.state(MOTION) == "unavailable"
    assert ring.state(DETECTION) == "on"
    assert card(ring.hass) == "**Hall**: reports nothing"
    assert ring.messages() == [
        "Hall cannot report movements at the moment. In Home Assistant, reload the camera's "
        "integration (Settings, Devices & services)."
    ] * len(RECIPIENTS)

    await ring.hass.config_entries.async_reload(ring.entry.entry_id)
    await ring.connected()

    assert ring.state(MOTION) == "unknown"
    assert await tells_a_movement(ring)


async def test_a_movement_counts_by_its_own_time_and_not_by_its_delivery(ring: Ring) -> None:
    """Told only when it arrives soon after it happened (docs/cameras.md, "The limits")."""
    await ring.start()
    await ring.automate(occupied="off")

    late = await ring.pushed(ago=181)
    await ring.minutes(5)
    assert ring.google.acknowledged == [late]
    assert ring.sent == []
    await ring.pushed(ago=170)
    await ring.minutes(5)

    assert len(ring.sent) == len(RECIPIENTS)


async def test_rings_cloud_away_at_a_reload_is_told_and_taken_back(ring: Ring) -> None:
    """docs/cameras.md part 4: the entities come back as unavailable, a reload cannot help, and
    Home Assistant tries again by itself."""
    cleared = async_mock_service(ring.hass, "script", "cave_notify_clear")
    await ring.start()
    await ring.automate(occupied="off")
    ring.cloud.names.reachable = False
    await ring.minutes(3)  # until no connection to the cloud is left open
    await ring.hass.config_entries.async_reload(ring.entry.entry_id)
    await ring.minutes(16)

    assert ring.entry.state is ConfigEntryState.SETUP_RETRY
    assert ring.state(MOTION) == "unavailable"
    assert any("cannot report movements" in message for message in ring.messages())
    assert cleared == []

    ring.cloud.names.reachable = True
    await ring.minutes(22)

    assert ring.entry.state is ConfigEntryState.LOADED
    assert ring.state(MOTION) == "unknown"
    assert cleared
