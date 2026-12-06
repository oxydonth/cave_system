"""``compose.sim.yaml`` as the demo tests read it.

The overlay uses Compose's merge tag ``!reset`` (work package 30: wmbusmeters runs in the
simulated home whatever ``COMPOSE_PROFILES`` says), which ``yaml.safe_load`` refuses. The loader
here is a SafeLoader that reads ``!reset`` and ``!override`` as the plain values they tag.
"""

from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[2]


class ComposeLoader(yaml.SafeLoader):
    """SafeLoader that reads Compose's merge tags ``!reset`` and ``!override`` as plain values."""


def _untagged(loader: yaml.SafeLoader, node: yaml.Node) -> Any:
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_scalar(node)  # type: ignore[arg-type]


for _tag in ("!reset", "!override"):
    ComposeLoader.add_constructor(_tag, _untagged)


def load_compose_sim() -> Any:
    """The parsed ``compose.sim.yaml``."""
    text = (REPO / "compose.sim.yaml").read_text(encoding="utf-8")
    return yaml.load(text, Loader=ComposeLoader)  # noqa: S506 - a SafeLoader with two tags
