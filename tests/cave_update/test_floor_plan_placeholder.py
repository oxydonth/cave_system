"""The floor plan's dashboard has a file as soon as Home Assistant runs this release.

An update from a release without that dashboard is run by the old release's ``cave``: nothing of
the new one runs before Home Assistant reads ``configuration.yaml`` but what Home Assistant loads.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.components.lovelace.dashboard import ConfigNotFound, LovelaceYAML
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.cave_update import PLAN_DASHBOARD


async def _shown(hass: HomeAssistant) -> str:
    """What Home Assistant serves for the dashboard ``cave-plan``."""
    dashboard = LovelaceYAML(hass, "cave-plan", {"mode": "yaml", "filename": PLAN_DASHBOARD})
    config = await dashboard.async_load(False)
    content: str = config["views"][0]["cards"][0]["content"]
    return content


async def _start(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "cave_update", {"cave_update": {}})
    await hass.async_block_till_done()


async def test_a_missing_file_is_made_so_that_the_entry_says_what_is_missing(
    hass: HomeAssistant, hass_config_dir: str
) -> None:
    (Path(hass_config_dir) / "dashboards").mkdir()
    with pytest.raises(ConfigNotFound):
        await _shown(hass)

    await _start(hass)

    assert "No floor plan yet." in await _shown(hass)


@pytest.mark.parametrize("there", ["the generated dashboard\n", ""])
async def test_a_file_that_is_there_is_left_alone(
    hass: HomeAssistant, hass_config_dir: str, there: str
) -> None:
    file = Path(hass_config_dir) / PLAN_DASHBOARD
    file.parent.mkdir()
    file.write_text(there)

    await _start(hass)

    assert file.read_text() == there


async def test_a_link_in_its_place_is_not_followed(
    hass: HomeAssistant, hass_config_dir: str, tmp_path: Path
) -> None:
    file = Path(hass_config_dir) / PLAN_DASHBOARD
    file.parent.mkdir()
    target = tmp_path / "elsewhere"
    file.symlink_to(target)

    await _start(hass)

    assert not target.exists()


async def test_a_file_that_cannot_be_written_stops_nothing(
    hass: HomeAssistant, hass_config_dir: str
) -> None:
    """No ``dashboards`` directory: the integration still sets up, and makes none."""
    await _start(hass)

    assert not (Path(hass_config_dir) / "dashboards").exists()
    assert hass.config_entries.async_entries("cave_update")
