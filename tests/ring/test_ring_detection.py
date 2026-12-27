"""The motion detection through the installed ``ring`` integration (concept section 20.3, C1 to
C3): what Ring's servers are asked, and what happens when they refuse."""

from __future__ import annotations

from typing import Any

import pytest

from tests.ring.cloud import API, SETTINGS
from tests.ring.names import DETECTION, MOTION
from tests.ring.rig import RECIPIENTS, Ring
from tools import cameras

pytestmark = pytest.mark.usefixtures("freezer")

NOT_SET = "Hall: its motion detection could not be set. Look in the camera maker's app."
# The occupancy, and what the detection has to be then.
LEAVING_AND_COMING_HOME = [("off", True), ("on", False)]


async def at_home(ring: Ring, *, occupied: str = "on") -> None:
    """A camera whose detection is as wanted, and nothing asked of it since."""
    ring.cloud.detection = occupied == "off"
    await ring.start()
    await ring.automate(occupied=occupied)
    await ring.checked()
    assert ring.cloud.detection_requests() == []
    ring.cloud.calls.clear()


@pytest.mark.parametrize(("occupied", "wanted"), LEAVING_AND_COMING_HOME)
async def test_leaving_and_coming_home_ask_ring_for_exactly_the_one_setting(
    ring: Ring, occupied: str, wanted: bool
) -> None:
    await at_home(ring, occupied="on" if wanted else "off")

    await ring.occupied(occupied)
    await ring.checked()

    [call] = [call for call in ring.cloud.calls if call.method != "GET"]
    assert (call.method, call.host, call.path) == ("PATCH", API, SETTINGS)
    assert call.body == {"motion_settings": {"motion_detection_enabled": wanted}}
    assert ring.cloud.detection is wanted
    assert ring.state(DETECTION) == ("on" if wanted else "off")
    assert ring.sent == []


async def test_a_pause_asks_ring_to_switch_it_off_and_its_end_on_again(ring: Ring) -> None:
    await at_home(ring, occupied="off")

    await ring.pause(True)
    assert ring.cloud.detection_requests() == [False]
    await ring.pause(False)

    assert ring.cloud.detection_requests() == [False, True]


@pytest.mark.parametrize(("occupied", "wanted"), LEAVING_AND_COMING_HOME)
async def test_two_refusals_are_repeated_without_a_message(
    ring: Ring, occupied: str, wanted: bool
) -> None:
    before, after = ("off", "on") if wanted else ("on", "off")
    await at_home(ring, occupied="on" if wanted else "off")
    ring.cloud.next(SETTINGS, ring.cloud.status(503), ring.cloud.status(500))

    await ring.occupied(occupied)
    assert ring.cloud.detection_requests() == [wanted]
    assert ring.state(DETECTION) == before  # not claimed
    await ring.passes(seconds=cameras.CHECK_SECONDS + 1)
    assert ring.state(DETECTION) == before
    await ring.checked()

    assert ring.cloud.detection_requests() == [wanted] * 3
    assert ring.cloud.detection is wanted
    assert ring.state(DETECTION) == after
    assert ring.sent == []


@pytest.mark.parametrize(("occupied", "wanted"), LEAVING_AND_COMING_HOME)
@pytest.mark.parametrize("answer", ["error", "nothing", "accepted and not done"])
async def test_a_setting_ring_never_takes_is_told_once_and_not_shown_as_set(
    ring: Ring, answer: str, occupied: str, wanted: bool
) -> None:
    await at_home(ring, occupied="on" if wanted else "off")
    cloud = ring.cloud
    refusal = {
        "error": cloud.status(503),
        "nothing": cloud.silence(),
        "accepted and not done": cloud.status(200),
    }[answer]
    cloud.next(SETTINGS, *[refusal] * 20)

    await ring.occupied(occupied)
    # A request without an answer ends after ten seconds, before each reading.
    for _ in range(2 * cameras.TRIES):
        await ring.passes(seconds=11)
        await ring.passes(seconds=cameras.CHECK_SECONDS)
    await ring.minutes(2)

    assert cloud.detection_requests() == [wanted] * cameras.TRIES
    assert ring.state(DETECTION) == ("off" if wanted else "on")
    assert [message["notify_service"] for message in ring.sent] == RECIPIENTS
    assert set(ring.messages()) == {NOT_SET}


async def test_an_expired_login_is_renewed_on_the_way(ring: Ring) -> None:
    await at_home(ring)
    before: dict[str, Any] = dict(ring.entry.data["token"])
    ring.cloud.valid_tokens.clear()

    await ring.occupied("off")

    # Refused with 401, asked again with a new token, which Home Assistant keeps.
    first, second = ring.cloud.asked(SETTINGS)
    after = ring.entry.data["token"]
    assert (first.token, second.token) == (before["access_token"], after["access_token"])
    assert after["refresh_token"] != before["refresh_token"]
    assert ring.cloud.detection is True
    assert ring.state(DETECTION) == "on"


async def test_a_login_ring_has_ended_is_told_and_asked_for_again(ring: Ring) -> None:
    """Signed out in Ring's app (docs/cameras.md, "If something leaks")."""
    await at_home(ring)
    ring.cloud.valid_tokens.clear()
    ring.cloud.refuses_login = True

    await ring.occupied("off")
    await ring.checked()

    assert ring.state(DETECTION) == "unavailable"
    assert set(ring.messages()) == {NOT_SET}
    assert len(ring.sent) == len(RECIPIENTS)
    [flow] = ring.hass.config_entries.flow.async_progress()
    assert (flow["handler"], flow["context"]["source"]) == ("ring", "reauth")


async def test_without_the_setting_in_rings_answer_nothing_is_sent(ring: Ring) -> None:
    """The library leaves the change out and raises nothing (concept C3): switching on is found by
    the reading and told; "off" reads as reached although the camera may watch."""
    await at_home(ring)
    ring.cloud.tells_detection = False
    ring.cloud.detection = True
    await ring.minutes(2)

    await ring.occupied("off")
    await ring.checked()
    assert set(ring.messages()) == {NOT_SET}
    ring.sent.clear()
    await ring.occupied("on")
    await ring.checked()

    assert ring.cloud.detection_requests() == []
    assert ring.state(DETECTION) == "off"
    assert ring.sent == []


async def test_a_movement_right_before_the_detection_goes_off_is_not_told(ring: Ring) -> None:
    await at_home(ring, occupied="off")

    await ring.pushed()
    await ring.occupied("on")
    await ring.minutes(5)

    assert ring.cloud.detection_requests() == [False]
    assert "T" in ring.state(MOTION)
    assert ring.sent == []
