"""What compose.yaml and configuration.yaml give cave_update (concept section 4.6): the two
directories, the code, no device nodes, and the empty entry that enables it."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from custom_components.cave_update.const import REQUEST_DIR, STATUS_DIR

ROOT = Path(__file__).resolve().parents[2]


class Loader(yaml.SafeLoader):
    """SafeLoader that accepts Home Assistant's own tags."""


for tag in (
    "!include",
    "!include_dir_named",
    "!include_dir_merge_named",
    "!include_dir_merge_list",
    "!secret",
    "!env_var",
):
    Loader.add_constructor(tag, lambda loader, node: loader.construct_scalar(node))


def load(path: Path) -> Any:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)  # noqa: S506


def test_home_assistant_mounts_the_two_directories_and_the_integration() -> None:
    service = load(ROOT / "compose.yaml")["services"]["homeassistant"]
    volumes = service["volumes"]
    data = "${CAVE_DATA:?run ./cave init first}"
    assert f"{data}/.cave/update/status:{STATUS_DIR}:ro" in volumes
    assert f"{data}/.cave/update/request:{REQUEST_DIR}" in volumes
    assert "./custom_components/cave_update:/config/custom_components/cave_update:ro" in volumes
    # The request directory is the only one besides /config that the container can write.
    writable = [v for v in volumes if not v.endswith(":ro")]
    assert writable == [
        f"{data}/homeassistant:/config",
        f"{data}/.cave/update/request:{REQUEST_DIR}",
    ]


def test_home_assistant_cannot_make_device_nodes() -> None:
    service = load(ROOT / "compose.yaml")["services"]["homeassistant"]
    assert service["cap_drop"] == ["ALL"]
    assert "MKNOD" not in service["cap_add"]
    assert "privileged" not in service


def test_configuration_yaml_enables_cave_update_with_an_empty_entry() -> None:
    config = load(ROOT / "homeassistant" / "configuration.yaml")
    assert "cave_update" in config
    assert config["cave_update"] is None
