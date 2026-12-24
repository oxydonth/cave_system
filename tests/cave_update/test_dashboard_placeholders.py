"""The generated dashboards that may be new have a file as soon as Home Assistant runs a release.

An update from a release without such a dashboard is run by the old release's ``cave``: nothing of
the new one runs before Home Assistant reads ``configuration.yaml`` but what Home Assistant loads.
"""

from __future__ import annotations

import errno
from pathlib import Path
from typing import IO, Any

import pytest
from homeassistant.components.lovelace.dashboard import ConfigNotFound, LovelaceYAML
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.cave_update import PLACEHOLDERS, _write_new

PLAN = "dashboards/floor_plan.yaml"
WALL = "dashboards/wall.yaml"
NEON = "dashboards/neon.yaml"
MONTH = "dashboards/month.yaml"
EXTRAS = "dashboards/extras.yaml"


async def _shown(hass: HomeAssistant, filename: str) -> str:
    """What Home Assistant serves for the YAML dashboard of ``filename``."""
    dashboard = LovelaceYAML(hass, "cave-test", {"mode": "yaml", "filename": filename})
    config = await dashboard.async_load(False)
    content: str = config["views"][0]["cards"][0]["content"]
    return content


async def _start(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "cave_update", {"cave_update": {}})
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("filename", "said"),
    [
        (PLAN, "With `cave/plan.yaml`"),
        (WALL, "With rooms in `cave/heating.yaml`"),
        (NEON, "With rooms in `cave/heating.yaml`"),
        (MONTH, "not made yet"),
        (EXTRAS, "not made yet"),
    ],
)
async def test_a_missing_file_is_made_so_that_the_dashboard_says_what_to_do(
    hass: HomeAssistant, hass_config_dir: str, filename: str, said: str
) -> None:
    (Path(hass_config_dir) / "dashboards").mkdir()
    with pytest.raises(ConfigNotFound):
        await _shown(hass, filename)

    await _start(hass)

    assert said in await _shown(hass, filename)


@pytest.mark.parametrize("there", ["the generated dashboard\n", ""])
async def test_a_file_that_is_there_is_left_alone_and_the_other_still_made(
    hass: HomeAssistant, hass_config_dir: str, there: str
) -> None:
    file = Path(hass_config_dir) / PLAN
    file.parent.mkdir()
    file.write_text(there)

    await _start(hass)

    assert file.read_text() == there
    assert (Path(hass_config_dir) / WALL).read_text() == PLACEHOLDERS[WALL]


async def test_a_link_in_a_files_place_is_not_followed(
    hass: HomeAssistant, hass_config_dir: str, tmp_path: Path
) -> None:
    file = Path(hass_config_dir) / PLAN
    file.parent.mkdir()
    target = tmp_path / "elsewhere"
    file.symlink_to(target)

    await _start(hass)

    assert not target.exists()


class _FullDisk:
    """A file that takes a few bytes and then no more."""

    def __init__(self, stream: IO[str]) -> None:
        self.stream = stream

    def __enter__(self) -> _FullDisk:
        return self

    def __exit__(self, *args: object) -> None:
        self.stream.close()

    def fileno(self) -> int:
        return self.stream.fileno()

    def write(self, text: str) -> int:
        self.stream.write(text[:10])
        raise OSError(errno.ENOSPC, "No space left on device")


async def test_a_write_that_fails_leaves_no_half_file_and_the_next_is_still_written(
    hass: HomeAssistant, hass_config_dir: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    dashboards = Path(hass_config_dir) / "dashboards"
    dashboards.mkdir()
    opened = Path.open

    def full_for_the_plan(path: Path, *args: Any, **kwargs: Any) -> Any:
        stream = opened(path, *args, **kwargs)
        return _FullDisk(stream) if path.name == "floor_plan.yaml" else stream

    monkeypatch.setattr(Path, "open", full_for_the_plan)

    await _start(hass)

    monkeypatch.undo()
    assert sorted(file.name for file in dashboards.iterdir()) == [
        "extras.yaml",
        "month.yaml",
        "neon.yaml",
        "wall.yaml",
    ]
    assert (Path(hass_config_dir) / WALL).read_text() == PLACEHOLDERS[WALL]


def test_a_file_the_generator_put_there_meanwhile_is_not_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "floor_plan.yaml"
    generated = tmp_path / "generated"
    generated.write_text("the generated dashboard")
    opened = Path.open

    class Replaced(_FullDisk):
        def write(self, text: str) -> int:
            generated.replace(target)
            return super().write(text)

    monkeypatch.setattr(Path, "open", lambda path, *a, **k: Replaced(opened(path, *a, **k)))
    _write_new(target, "a placeholder")

    monkeypatch.undo()
    assert target.read_text() == "the generated dashboard"


async def test_no_directory_is_made_and_the_integration_still_sets_up(
    hass: HomeAssistant, hass_config_dir: str
) -> None:
    await _start(hass)

    assert not (Path(hass_config_dir) / "dashboards").exists()
    assert hass.config_entries.async_entries("cave_update")
