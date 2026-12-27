"""Rule C10 (concept section 20.3) in a running Home Assistant with simulated time: a camera that is
off the network while nobody is home is told once. The stand-in camera and the set-up are those of
``test_cameras_ha.py``.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant, ServiceCall, State
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import mock_restore_cache

from tests.packages.test_cameras_ha import (
    LANGUAGE,
    OCCUPIED,
    PACKAGE,
    RECIPIENTS,
    Camera,
    automations,
    data,
    home,
    settle,
)
from tools import cameras

TRACKER = "device_tracker.hall_camera"
ATTIC = "device_tracker.attic_camera"
TOLD = "input_text.cave_camera_told"
TAG = "cave_camera_offline_hall"
ENGLISH = "Hall camera is not reachable. Check its power and Wi-Fi."


def one(**extra: Any) -> dict[str, Any]:
    found = data(**extra)
    found["cameras"][0]["network"] = TRACKER
    return found


def two(**extra: Any) -> dict[str, Any]:
    found = one(**extra)
    found["cameras"].append(
        {
            "id": "attic",
            "name": "Attic camera",
            "motion": "event.attic_motion",
            "detection": "switch.attic_detection",
            "network": ATTIC,
        }
    )
    return found


class House(Camera):
    """The stand-in camera with the network trackers and a record of the cleared messages."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        super().__init__(hass, freezer)
        self.cleared: list[dict[str, Any]] = []
        hass.services.async_register("script", "cave_notify_clear", self._clear)

    async def _clear(self, call: ServiceCall) -> None:
        self.cleared.append(dict(call.data))

    async def minutes(self, count: int) -> None:
        """Minute by minute, as the automation looks once a minute."""
        for _ in range(count):
            await self.passes(minutes=1)

    async def network(self, state: str, entity: str = TRACKER) -> None:
        await self.set(entity, state)

    def told(self) -> str:
        return str(self.hass.states.get(TOLD).state)  # type: ignore[union-attr]

    def messages(self) -> list[str]:
        return [str(message["message"]) for message in self.sent]


@pytest.fixture
def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> House:
    return House(hass, freezer)


async def start(
    house: House,
    *,
    occupied: str = "off",
    network: str | None = "home",
    source: dict[str, Any] | None = None,
) -> None:
    if network is not None:
        house.hass.states.async_set(TRACKER, network)
    await home(house, occupied=occupied, source=source or one())


async def test_a_camera_off_the_network_is_told_once_after_15_minutes(house: House) -> None:
    await start(house)
    await house.network("not_home")

    await house.minutes(14)
    assert house.sent == []
    await house.minutes(2)

    [message] = house.sent
    assert message["title"] == "Camera"
    assert message["message"] == ENGLISH
    assert message["tag"] == message["notification_id"] == TAG
    assert "actions" not in message
    assert "notify_service" not in message
    await house.minutes(180)
    assert len(house.sent) == 1
    assert house.cleared == []


@pytest.mark.parametrize("helper", [None, "unavailable"])
async def test_without_its_memory_nothing_is_told(house: House, helper: str | None) -> None:
    """Renamed, disabled or not loaded yet: else it would come every minute."""
    await start(house)
    if helper is None:
        house.hass.states.async_remove(TOLD)
    else:
        house.hass.states.async_set(TOLD, helper)
    await house.network("not_home")
    await house.minutes(40)

    assert house.sent == []


async def test_an_attribute_of_the_tracker_does_not_start_the_wait_again(house: House) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(10)
    house.hass.states.async_set(TRACKER, "not_home", {"ip": "192.0.2.7"})
    await house.minutes(6)

    assert house.messages() == [ENGLISH]


async def test_the_waiting_time_is_15_minutes() -> None:
    assert cameras.OFFLINE_MINUTES == 15


async def test_it_is_said_in_german_to_each_recipient(house: House) -> None:
    house.hass.states.async_set(LANGUAGE, "Deutsch")
    await start(house, source=one(recipients=RECIPIENTS))
    await house.network("not_home")
    await house.minutes(20)

    assert [message["notify_service"] for message in house.sent] == RECIPIENTS
    assert {message["title"] for message in house.sent} == {"Kamera"}
    assert set(house.messages()) == {"Hall camera ist nicht erreichbar. Prüfe Strom und WLAN."}


async def test_two_cameras_gone_at_once_are_each_told_once_and_cleared_alone(
    house: House,
) -> None:
    house.hass.states.async_set(ATTIC, "home")
    await start(house, source=two())
    house.hass.states.async_set(TRACKER, "not_home")
    house.hass.states.async_set(ATTIC, "not_home")
    await house.minutes(30)

    assert sorted(message["tag"] for message in house.sent) == [
        "cave_camera_offline_attic",
        TAG,
    ]
    assert sorted(house.told().split(",")) == ["attic", "hall"]

    await house.network("home")
    await house.minutes(3)

    assert [call["tag"] for call in house.cleared] == [TAG]
    assert house.told() == "attic"
    assert len(house.sent) == 2


async def test_one_unplugged_before_everybody_left_is_told_when_the_home_is_empty(
    house: House,
) -> None:
    await start(house, occupied="on")
    await house.network("not_home")
    await house.minutes(180)
    assert house.sent == []

    await house.occupied("off")
    await house.minutes(1)

    assert house.messages() == [ENGLISH]


@pytest.mark.parametrize("occupied", ["on", "unknown", "unavailable"])
async def test_nothing_is_said_while_somebody_may_be_home(house: House, occupied: str) -> None:
    """Guest mode keeps the sensor ``on``."""
    await start(house, occupied=occupied)
    await house.network("not_home")
    await house.minutes(60)

    assert house.sent == []


async def test_a_pause_holds_it_back_until_it_ends_and_does_not_tell_twice(house: House) -> None:
    await start(house)
    await house.pause(True)
    await house.network("not_home")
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


async def test_an_arrival_during_the_wait_means_no_message(house: House) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(10)
    await house.occupied("on")
    await house.minutes(30)

    assert house.sent == []


@pytest.mark.parametrize("between", ["home", "unavailable", "unknown"])
async def test_a_break_shorter_than_the_wait_starts_it_again(house: House, between: str) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(14)
    await house.network(between)
    await house.minutes(1)
    await house.network("not_home")
    await house.minutes(14)

    assert house.sent == []
    await house.minutes(2)
    assert len(house.sent) == 1


@pytest.mark.parametrize("state", ["unknown", "unavailable", None])
async def test_unknown_unavailable_and_missing_say_nothing(house: House, state: str | None) -> None:
    await start(house, network=state)
    await house.minutes(60)

    assert house.sent == []
    assert house.cleared == []


async def test_a_router_restart_says_nothing(house: House) -> None:
    house.hass.states.async_set(ATTIC, "home")
    await start(house, source=two())
    for state, minutes in (("unavailable", 4), ("not_home", 6), ("home", 30)):
        house.hass.states.async_set(TRACKER, state)
        house.hass.states.async_set(ATTIC, state)
        await house.minutes(minutes)

    assert house.sent == []
    assert house.cleared == []


async def test_a_restart_during_the_wait_waits_anew_and_then_tells(house: House) -> None:
    """After a start the tracker's last change is the start."""
    await start(house, network="not_home")
    await house.minutes(14)
    assert house.sent == []
    await house.minutes(2)

    assert house.messages() == [ENGLISH]


@pytest.mark.parametrize("remembered", ["hall", "hall~"])
async def test_a_restart_after_it_was_told_does_not_tell_it_again(
    house: House, remembered: str
) -> None:
    mock_restore_cache(house.hass, [State(TOLD, remembered)])
    await start(house, network="not_home")
    await house.minutes(60)

    # "hall~" was told in an earlier absence, so this one is told.
    assert len(house.sent) == (0 if remembered == "hall" else 1)


async def test_a_reload_keeps_the_wait_and_what_was_told(house: House) -> None:
    await start(house)
    await house.network("not_home")
    package = load_yaml_dict(str(PACKAGE))

    async def reload() -> None:
        with patch(
            "homeassistant.config.load_yaml_config_file",
            return_value={**package, "automation": automations(one())},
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


async def test_a_camera_that_is_back_takes_the_message_off_silently_and_is_told_again(
    house: House,
) -> None:
    await start(house, source=one(recipients=RECIPIENTS))
    await house.network("not_home")
    await house.minutes(20)
    await house.network("home")
    await house.minutes(5)

    assert house.cleared == [
        {"notification_id": TAG, "tag": TAG, "notify_service": service} for service in RECIPIENTS
    ]
    assert len(house.sent) == 2
    assert house.told() == ""

    await house.network("not_home")
    await house.minutes(20)
    assert len(house.sent) == 4


async def test_back_from_unavailable_clears_what_was_told(house: House) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(20)
    await house.network("unavailable")
    await house.minutes(5)
    assert house.cleared == []
    await house.network("home")
    await house.minutes(2)

    assert len(house.cleared) == 1


async def test_still_gone_at_the_next_leaving_it_is_told_once_more(house: House) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(20)
    await house.occupied("on")
    await house.minutes(30)
    assert len(house.sent) == 1
    assert house.told() == "hall~"
    assert house.cleared == []

    await house.occupied("off")
    await house.minutes(30)

    assert len(house.sent) == 2


async def test_one_that_returns_while_somebody_is_home_is_cleared(house: House) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(20)
    await house.occupied("on")
    await house.minutes(2)
    await house.network("home")
    await house.minutes(3)

    assert [call["tag"] for call in house.cleared] == [TAG]
    assert house.told() == ""


async def test_a_camera_that_was_never_told_is_not_cleared(house: House) -> None:
    await start(house)
    await house.network("not_home")
    await house.minutes(5)
    await house.network("home")
    await house.minutes(5)

    assert house.cleared == []


async def test_entries_of_cameras_that_are_gone_are_dropped(house: House) -> None:
    mock_restore_cache(house.hass, [State(TOLD, "cellar,cellar~")])
    await start(house)
    await house.network("not_home")
    await house.minutes(20)

    assert house.told() == "hall"


async def test_occupancy_of_the_package_is_what_counts(house: House) -> None:
    await start(house, occupied="on")
    await house.network("not_home")
    await house.minutes(20)
    await house.set(OCCUPIED, "off")
    await house.minutes(1)

    assert len(house.sent) == 1
