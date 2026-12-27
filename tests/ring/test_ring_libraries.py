"""The camera's libraries are those of the pinned Home Assistant (work package 115).

``make versions`` holds the two that a manifest names, ``ring-doorbell`` and ``ha-ffmpeg``. What
these need themselves no manifest names: Home Assistant's image installs them under its own list of
constraints, and pyproject.toml repeats what that list says of them (``constraint-dependencies``).
"""

from __future__ import annotations

from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

import homeassistant

ROOTS = ("ring-doorbell", "ha-ffmpeg")
# Of cryptography, which the whole suite and the simulator use, not of the camera: locked newer than
# Home Assistant's list has it since before the camera's libraries came.
NOT_COMPARED = {"cffi"}


def needed() -> set[str]:
    """The camera's libraries and all they need, as installed."""
    found: set[str] = set()
    pending = list(ROOTS)
    while pending:
        name = canonicalize_name(pending.pop())
        if name in found:
            continue
        found.add(name)
        for text in metadata.requires(name) or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return found


def test_what_the_camera_libraries_need_is_what_home_assistant_installs() -> None:
    constraints = Path(homeassistant.__file__).with_name("package_constraints.txt")
    wanted: dict[str, Requirement] = {}
    for line in constraints.read_text(encoding="utf-8").splitlines():
        if text := line.partition("#")[0].strip():
            requirement = Requirement(text)
            wanted[canonicalize_name(requirement.name)] = requirement
    libraries = needed()

    assert {"firebase-messaging", "http-ece", "protobuf", "oauthlib"} <= libraries
    different = {
        name: (metadata.version(name), str(wanted[name].specifier))
        for name in (libraries & set(wanted)) - NOT_COMPARED
        if not wanted[name].specifier.contains(metadata.version(name), prereleases=True)
    }
    assert different == {}
