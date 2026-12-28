"""A weather warning that was shown in Home Assistant's own notifications because the script did
not work (work package 119, mistake 4) is taken back and replaced like any other, also once the
real script works again. The integration is reloaded in between, as after a restart: only what it
stored is left to go by."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from tests.cave_dwd.rig import Home, at, service, warning
from tests.telling.test_record import add_package


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Iterator[Home]:
    with service() as weather:
        yield Home(hass, freezer, weather)


def storm(level: int, end: int) -> dict[str, Any]:
    return warning(52, level, at(1, 9), at(1, end))


def shown(hass: HomeAssistant) -> dict[str, str]:
    notices = persistent_notification._async_get_or_create_notifications(hass)
    return {key: found["message"] for key, found in notices.items()}


async def shown_without_the_script(home: Home) -> None:
    assert await async_setup_component(home.hass, "persistent_notification", {})
    await home.start(at(1, 8), stub=False)
    await home.poll(storm(2, 12))
    assert list(shown(home.hass)) == ["cave_dwd_storm"]


async def script_is_back(home: Home) -> None:
    await add_package(home.hass)
    assert await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.hass.async_block_till_done(wait_background_tasks=True)


async def test_the_scripts_removal_takes_it_back_once_the_script_is_there(home: Home) -> None:
    await shown_without_the_script(home)
    await script_is_back(home)

    await home.go(at(1, 12))

    assert shown(home.hass) == {}


async def test_told_again_by_the_script_it_stands_there_once(home: Home) -> None:
    await shown_without_the_script(home)
    await script_is_back(home)

    await home.poll(storm(3, 12))

    ((key, message),) = shown(home.hass).items()
    assert key == "cave_dwd_storm"
    assert message.startswith("Storm, severe weather")
