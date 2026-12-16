"""The include of the generated automations in ``homeassistant/configuration.yaml`` (concept
section 18.4): ``automation cave: !include_dir_merge_list cave/.automations``.

Home Assistant reads the repository's own file here, with its own loader, from a configuration
directory as ``./cave init`` makes it. A home without ``lamps.yaml``, as the owner's is when the
release with the lamps arrives, has no such directory, or an empty one: Home Assistant then has
no automation from it and logs nothing (this directory's ``no_logged_errors``). With lamps, the
automations are the ones the generator writes.
"""

import shutil
from pathlib import Path
from typing import Any

import pytest
from homeassistant.components.automation.const import DATA_COMPONENT
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from homeassistant import config as conf_util
from tools import render_dashboard

REPO = Path(__file__).resolve().parents[2]
GOLDEN = REPO / "tests" / "tools" / "golden" / "lamps"
# Home Assistant's own loader: the test library replaces it while a test runs.
REAL_LOADER = conf_util.load_yaml_config_file


@pytest.fixture
def hass_config_dir(tmp_path: Path) -> str:
    """A configuration directory of its own, with what `./cave init` puts there."""
    shutil.copyfile(REPO / "homeassistant" / "configuration.yaml", tmp_path / "configuration.yaml")
    (tmp_path / "automations.yaml").write_text("[]\n")
    (tmp_path / "scripts.yaml").write_text("{}\n")
    (tmp_path / "scenes.yaml").write_text("{}\n")
    return str(tmp_path)


async def configuration(hass: HomeAssistant) -> dict[str, Any]:
    """configuration.yaml as Home Assistant reads it at a start."""
    loaded: dict[str, Any] = await hass.async_add_executor_job(
        REAL_LOADER, hass.config.path("configuration.yaml")
    )
    return loaded


def loaded_ids(hass: HomeAssistant) -> list[str]:
    return sorted(str(entity.unique_id) for entity in hass.data[DATA_COMPONENT].entities)


async def test_a_home_without_lamps_has_no_directory_and_no_automation_from_it(
    hass: HomeAssistant,
) -> None:
    directory = Path(hass.config.path("cave", ".automations"))
    assert not await hass.async_add_executor_job(directory.exists)
    config = await configuration(hass)

    assert "automation cave" in config
    assert not config["automation cave"]  # nothing to merge
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    assert loaded_ids(hass) == []


async def test_an_empty_directory_gives_no_automation_either(hass: HomeAssistant) -> None:
    """What stays when the lamps are taken out."""
    directory = Path(hass.config.path("cave", ".automations"))
    await hass.async_add_executor_job(lambda: directory.mkdir(parents=True))
    config = await configuration(hass)

    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    assert loaded_ids(hass) == []


async def test_the_generators_automations_are_loaded_through_it(hass: HomeAssistant) -> None:
    directory = Path(hass.config.path("cave", ".automations"))
    status = render_dashboard.main(
        [
            str(GOLDEN / "heating.yaml"),
            hass.config.path("dashboards", "heating.yaml"),
            "--lamps",
            str(GOLDEN / "lamps.yaml"),
            "--automations",
            str(directory),
        ]
    )
    assert status == 0
    config = await configuration(hass)

    assert [item["id"] for item in config["automation cave"]] == [
        "cave_lamps_off_when_away",
        "cave_lamps_off_when_back_while_away",
    ]
    assert await async_setup_component(hass, "automation", config)
    await hass.async_block_till_done()
    assert loaded_ids(hass) == ["cave_lamps_off_when_away", "cave_lamps_off_when_back_while_away"]
    assert sorted(state.state for state in hass.states.async_all("automation")) == ["on", "on"]
