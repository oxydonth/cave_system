"""Rule C11 (concept section 20.3) in a running Home Assistant with simulated time: a camera whose
motion entity is ``unavailable`` while nobody is home is told once, also next to rule C10. The
stand-in camera, its network trackers and the set-up are those of ``test_cameras_ha.py`` and
``test_camera_offline_ha.py``.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, State
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import mock_restore_cache

from tests.packages.test_camera_offline_ha import ATTIC, ENGLISH, TAG, TRACKER, House, one, two
from tests.packages.test_cameras_ha import (
    LANGUAGE,
    MOTION,
    PACKAGE,
    RECIPIENTS,
    automations,
    data,
    home,
    settle,
)
from tools import cameras

SILENT = "input_text.cave_camera_silent_told"
ATTIC_MOTION = "event.attic_motion"
MINE = cameras.silent_key(cameras.Camera("hall", "", "", ""))
SILENT_TAG = "cave_camera_silent_hall"
SAID = (
    "Hall camera cannot report movements at the moment. In Home Assistant, reload the camera's "
    "integration (Settings, Devices & services)."
)
GERMAN = (
    "Hall camera kann gerade keine Bewegungen melden. Lade in Home Assistant die Integration der "
    "Kamera neu (Einstellungen, Geräte & Dienste)."
)


@pytest.fixture
def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> House:
    return House(hass, freezer)


async def start(
    house: House,
    *,
    occupied: str = "off",
    motion: str | None = "unavailable",
    network: str | None = None,
    source: dict[str, Any] | None = None,
) -> None:
    """A running home whose motion entity changes to ``motion`` now; ``None`` removes it."""
    if network is not None:
        house.hass.states.async_set(TRACKER, network)
    await home(house, occupied=occupied, source=source or data())
    await motion_is(house, motion)


async def motion_is(house: House, state: str | None, entity: str = MOTION) -> None:
    if state is None:
        house.hass.states.async_remove(entity)
        await settle()
    else:
        await house.set(entity, state)


def helper(house: House) -> str:
    return str(house.hass.states.get(SILENT).state)  # type: ignore[union-attr]


async def test_a_camera_that_reports_nothing_for_15_minutes_is_told_once(house: House) -> None:
    await start(house)

    await house.minutes(14)
    assert house.sent == []
    await house.minutes(2)

    [message] = house.sent
    assert message["title"] == "Camera"
    assert message["message"] == SAID
    assert message["tag"] == message["notification_id"] == SILENT_TAG
    assert "actions" not in message
    assert "notify_service" not in message
    await house.minutes(180)
    assert len(house.sent) == 1
    assert house.cleared == []
    assert cameras.SILENT_MINUTES == 15


async def test_it_is_said_in_german_to_each_recipient(house: House) -> None:
    house.hass.states.async_set(LANGUAGE, "Deutsch")
    await start(house, source=data(recipients=RECIPIENTS))
    await house.minutes(20)

    assert [message["notify_service"] for message in house.sent] == RECIPIENTS
    assert {message["title"] for message in house.sent} == {"Kamera"}
    assert set(house.messages()) == {GERMAN}


@pytest.mark.parametrize("between", ["unknown", "2026-05-01T10:00:00+00:00", None])
async def test_a_shorter_break_starts_the_wait_again(house: House, between: str | None) -> None:
    await start(house)
    await house.minutes(14)
    await motion_is(house, between)
    await house.minutes(1)
    await motion_is(house, "unavailable")
    await house.minutes(14)

    assert house.sent == []
    await house.minutes(2)
    assert house.messages() == [SAID]


@pytest.mark.parametrize("state", ["unknown", "2026-05-01T10:00:00+00:00", None])
async def test_a_working_or_missing_entity_is_never_told(house: House, state: str | None) -> None:
    await start(house, motion=state)
    await house.minutes(60)

    assert house.sent == []
    assert house.cleared == []


@pytest.mark.parametrize("occupied", ["on", "unknown", "unavailable"])
async def test_nothing_is_said_while_somebody_may_be_home(house: House, occupied: str) -> None:
    await start(house, occupied=occupied)
    await house.minutes(60)

    assert house.sent == []


async def test_one_that_failed_before_everybody_left_is_told_when_the_home_is_empty(
    house: House,
) -> None:
    await start(house, occupied="on")
    await house.minutes(180)
    await house.occupied("off")
    await house.minutes(1)

    assert house.messages() == [SAID]


async def test_a_pause_holds_it_back_until_it_ends_and_does_not_tell_twice(house: House) -> None:
    await start(house, motion="unknown")
    await house.pause(True)
    await motion_is(house, "unavailable")
    await house.minutes(60)
    assert house.sent == []

    await house.pause(False)
    await house.minutes(2)
    assert len(house.sent) == 1
    await house.pause(True)
    await house.minutes(2)
    await house.pause(False)
    await house.minutes(30)

    assert len(house.sent) == 1


@pytest.mark.parametrize("helper_state", [None, "unavailable"])
async def test_without_its_memory_nothing_is_told(house: House, helper_state: str | None) -> None:
    """An update from a release without the helper, or one renamed or disabled."""
    await start(house)
    if helper_state is None:
        house.hass.states.async_remove(SILENT)
    else:
        house.hass.states.async_set(SILENT, helper_state)
    await house.minutes(40)

    assert house.sent == []
    assert house.cleared == []


@pytest.mark.parametrize("remembered", [MINE, f"{MINE}~"])
async def test_a_restart_after_it_was_told_does_not_tell_it_again(
    house: House, remembered: str
) -> None:
    mock_restore_cache(house.hass, [State(SILENT, remembered)])
    await start(house)
    await house.minutes(60)

    # With "~" it was told in an earlier absence, so this one is told.
    assert len(house.sent) == (0 if remembered == MINE else 1)


async def test_a_reload_keeps_the_wait_and_what_was_told(house: House) -> None:
    await start(house)
    package = load_yaml_dict(str(PACKAGE))

    async def reload() -> None:
        with patch(
            "homeassistant.config.load_yaml_config_file",
            return_value={**package, "automation": automations(data())},
        ):
            await house.hass.services.async_call("automation", "reload", blocking=True)
        await settle()

    await house.minutes(10)
    await reload()
    await house.minutes(6)
    assert len(house.sent) == 1
    await reload()
    await house.minutes(30)

    assert len(house.sent) == 1


@pytest.mark.parametrize("back", ["unknown", "2026-05-01T10:00:00+00:00"])
async def test_an_entity_that_is_back_takes_the_message_off_silently_and_is_told_again(
    house: House, back: str
) -> None:
    await start(house, source=data(recipients=RECIPIENTS))
    await house.minutes(20)
    await motion_is(house, back)
    await house.minutes(5)

    assert house.cleared == [
        {"notification_id": SILENT_TAG, "tag": SILENT_TAG, "notify_service": service}
        for service in RECIPIENTS
    ]
    assert len(house.sent) == 2
    assert helper(house) == ""

    await motion_is(house, "unavailable")
    await house.minutes(20)
    assert len(house.sent) == 4


async def test_a_missing_entity_does_not_count_as_back(house: House) -> None:
    await start(house)
    await house.minutes(20)
    await motion_is(house, None)
    await house.minutes(5)

    assert house.cleared == []
    assert helper(house) == MINE


async def test_still_silent_at_the_next_leaving_it_is_told_once_more(house: House) -> None:
    await start(house)
    await house.minutes(20)
    await house.occupied("on")
    await house.minutes(30)
    assert len(house.sent) == 1
    assert helper(house) == f"{MINE}~"
    assert house.cleared == []

    await house.occupied("off")
    await house.minutes(30)

    assert len(house.sent) == 2


async def test_two_cameras_that_fail_at_once_are_each_told_once_and_cleared_alone(
    house: House,
) -> None:
    both = data()
    both["cameras"].append(
        {
            "id": "attic",
            "name": "Attic camera",
            "motion": ATTIC_MOTION,
            "detection": "switch.attic_detection",
        }
    )
    await start(house, source=both)
    await motion_is(house, "unavailable", ATTIC_MOTION)
    await house.minutes(30)

    assert sorted(message["tag"] for message in house.sent) == [
        "cave_camera_silent_attic",
        SILENT_TAG,
    ]
    assert len(helper(house).split(",")) == 2

    await motion_is(house, "unknown")
    await house.minutes(3)

    assert [call["tag"] for call in house.cleared] == [SILENT_TAG]
    assert helper(house) == cameras.silent_key(cameras.Camera("attic", "", "", ""))
    assert len(house.sent) == 2


# ---- with rule C10 ----------------------------------------------------------------------------


async def test_off_the_network_only_c10_tells_until_the_camera_is_back(house: House) -> None:
    await start(house, network="not_home", source=one())
    await house.minutes(60)

    assert house.messages() == [ENGLISH]
    assert helper(house) != MINE

    # Back on the network, still silent: C10's message goes and C11's comes in the same minute.
    await house.network("home")
    await house.minutes(1)

    assert house.messages() == [ENGLISH, SAID]
    assert [call["tag"] for call in house.cleared] == [TAG]
    assert helper(house) == MINE
    assert house.told() == ""


@pytest.mark.parametrize("network", ["home", "unknown", "unavailable", None])
async def test_a_tracker_that_does_not_say_away_leaves_c11_to_tell(
    house: House, network: str | None
) -> None:
    await start(house, network=network, source=one())
    await house.minutes(20)

    assert house.messages() == [SAID]


async def test_one_camera_off_the_network_and_one_silent_are_each_told_in_the_same_minute(
    house: House,
) -> None:
    house.hass.states.async_set(ATTIC, "home")
    await start(house, motion="unknown", network="home", source=two())
    await house.network("not_home")
    await motion_is(house, "unavailable", ATTIC_MOTION)
    await house.minutes(20)

    assert sorted(message["tag"] for message in house.sent) == [
        TAG,
        "cave_camera_silent_attic",
    ]
    assert house.told() == "hall"
    assert helper(house) == cameras.silent_key(cameras.Camera("attic", "", "", ""))
