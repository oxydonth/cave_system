"""docs/cameras.md names the entities that Home Assistant's Ring integration really makes.

``tests/ring/test_ring_entities.py`` holds ``tests/ring/names.py`` to the integration; this holds
the guide to the same names, since only the tests of this directory read Markdown.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from tests.ring import names

GUIDE = Path(__file__).parents[2] / "docs" / "cameras.md"


def test_the_guide_names_the_entities_the_integration_makes() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    found = re.search(
        r'For a camera named "([^"]+)" they are\s+([^.]*\.[^.]*\.[^.]*\.[^.]*)\.', text
    )
    assert found is not None

    assert found[1] == names.CAMERA_NAME
    assert re.findall(r"`([^`]+)`", found[2]) == [names.MOTION, names.DETECTION, names.LIVE]


def test_the_guides_file_uses_the_same_entities() -> None:
    # The file itself begins with its version; the other block is a part of plan.yaml.
    [block] = re.findall(r"```yaml\n(version:.*?)```", GUIDE.read_text(encoding="utf-8"), re.DOTALL)
    [camera] = yaml.safe_load(block)["cameras"]

    assert [camera[key] for key in ("motion", "detection", "live")] == [
        names.MOTION,
        names.DETECTION,
        names.LIVE,
    ]
