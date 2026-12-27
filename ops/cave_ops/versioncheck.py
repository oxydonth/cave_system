"""The version check of concept section 4.5, run by ``make versions`` (part of ``make check``).

Home Assistant's version appears in three places that must agree: ``homeassistant`` in
``uv.lock``, the image tag of the ``homeassistant`` service in ``compose.yaml`` and the hassfest
image tag in ``.github/workflows/ci.yml``. And the client libraries of Home Assistant's MQTT,
FRITZ!, Supervisor, Shelly, Met.no, Midea, BTHome, IMAP, DWD, Ring and FFmpeg integrations,
``paho-mqtt``, ``pyfritzhome``, ``fritzconnection``, ``aiohasupervisor``, ``aioshelly``,
``pymetno``, ``midea-local``, ``bthome-ble``, ``aioimaplib``, ``dwdwfsapi``, ``ring-doorbell``
and ``ha-ffmpeg`` (the last imported by the Ring integration, never run), and those of the
integrations the Shelly integration needs that are pinned by hand (Bluetooth's ``bleak`` and
``dbus-fast``, camera's and stream's ``pyturbojpeg`` and ``numpy``: ``CLIENT_LIBRARIES``), must
be locked at exactly the versions those integrations ask for (the test library does not install
them, so they are pinned by hand; the MQTT integration's config flow imports the Supervisor's),
whenever they are locked at all. The other libraries of Bluetooth, USB and infrared come pinned
from the test library's extras ``bluetooth`` and ``infrared``.
``CLIENT_LIBRARIES`` is the list of those pins by hand: tests/ops/test_versioncheck.py keeps it
equal to the pins in ``pyproject.toml`` and to Dependabot's ignore list.

And the image of the ``wmbusmeters`` service (work package 30) is pinned by tag and digest, at
``release-3.1.1`` or newer: the first release whose ``qcaloric`` driver decodes the QUNDIS
Q caloric 5.5 (concept section 15.3). Dependabot proposes newer ones; the decoding tests run on
them.

And every image of ``compose.yaml`` that a server pulls (Home Assistant, Mosquitto, Zigbee2MQTT
and wmbusmeters, ``PINNED_IMAGES``) is pinned by tag and digest (work package 53), so that the
image a server pulls is the image the security scan scanned, and no two of them share a digest.
Whether a digest is the tag's, and whether it names the multi-platform index (x86-64 and ARM64)
rather than one platform's image, cannot be told without asking the registry: ``make scan``
(``security/scan.py digests``) and the daily scan check that.

Run it with ``PYTHONPATH=ops python -m cave_ops.versioncheck``. Standard library only.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections.abc import Callable
from importlib import metadata
from pathlib import Path

# package -> the integration whose manifest says which version it needs
CLIENT_LIBRARIES = {
    "paho-mqtt": "mqtt",
    "pyfritzhome": "fritzbox",
    "fritzconnection": "fritz",
    "aiohasupervisor": "hassio",
    "aioshelly": "shelly",
    "pymetno": "met",
    "midea-local": "midea",
    "bthome-ble": "bthome",
    "aioimaplib": "imap",
    "dwdwfsapi": "dwd_weather_warnings",
    "ring-doorbell": "ring",
    # Imported by the Ring integration's camera platform; FFmpeg itself is never run.
    "ha-ffmpeg": "ffmpeg",
    # What the Shelly integration needs besides its own client and the test library's extras do
    # not pin: of its dependency Bluetooth, and of the camera platform it sets up for every
    # device (camera, with stream). See pyproject.toml.
    "bleak": "bluetooth",
    "dbus-fast": "bluetooth",
    "pyturbojpeg": "camera",
    "numpy": "stream",
}

_HA_IMAGE = re.compile(r"image:\s*ghcr\.io/home-assistant/home-assistant:([^\s@]+)")
_HASSFEST_IMAGE = re.compile(r"ghcr\.io/home-assistant/hassfest:([^\s@\"']+)")
_WMBUSMETERS_IMAGE = re.compile(r"image:\s*wmbusmeters/wmbusmeters(\S*)")
_WMBUSMETERS_PIN = re.compile(r":release-(\d+)\.(\d+)\.(\d+)@sha256:[0-9a-f]{64}")
WMBUSMETERS_MINIMUM = (3, 1, 1)
PINNED_IMAGES = (
    "ghcr.io/home-assistant/home-assistant",
    "eclipse-mosquitto",
    "ghcr.io/koenkk/zigbee2mqtt",
    "wmbusmeters/wmbusmeters",
)
_IMAGE_LINE = re.compile(r"^[ \t]*image:[ \t]*(\S+)", re.MULTILINE)
_DIGEST_PIN = re.compile(r"(?P<name>[^\s@]+):(?P<tag>[\w][\w.-]*)@sha256:(?P<digest>[0-9a-f]{64})")


def locked_versions(lock_text: str) -> dict[str, str]:
    """``{package name: version}`` from the text of a ``uv.lock``."""
    packages = tomllib.loads(lock_text).get("package", [])
    return {item["name"]: item["version"] for item in packages if "version" in item}


def _find_all(pattern: re.Pattern[str], text: str) -> list[str]:
    """Every tag the pattern finds: a second, stale occurrence must not hide behind the first."""
    return [match.group(1) for match in pattern.finditer(text)]


def installed_manifest_requirement(integration: str, library: str) -> str | None:
    """The version of ``library`` that the installed Home Assistant's ``integration`` requires."""
    try:
        manifest = metadata.distribution("homeassistant").locate_file(
            f"homeassistant/components/{integration}/manifest.json"
        )
    except metadata.PackageNotFoundError:
        return None
    path = Path(str(manifest))
    if not path.is_file():
        return None
    requirements: list[str] = json.loads(path.read_text(encoding="utf-8")).get("requirements", [])
    for requirement in requirements:
        name, _, version = requirement.partition("==")
        if name.partition("[")[0].strip().lower() == library:
            return version.strip()
    return None


def check(
    lock_text: str,
    compose_text: str,
    ci_text: str,
    requirement: Callable[[str, str], str | None] = installed_manifest_requirement,
) -> list[str]:
    """Return what is inconsistent, one line each; empty means all places agree."""
    problems: list[str] = []
    locked = locked_versions(lock_text)

    ha = locked.get("homeassistant")
    if ha is None:
        problems.append("uv.lock: homeassistant is not locked")
    else:
        for place, pattern, text in (
            ("compose.yaml image tag", _HA_IMAGE, compose_text),
            ("ci.yml hassfest image tag", _HASSFEST_IMAGE, ci_text),
        ):
            tags = _find_all(pattern, text)
            if not tags:
                problems.append(f"{place}: not found")
            problems.extend(
                f"{place} is {tag}, but uv.lock locks homeassistant {ha}"
                for tag in tags
                if tag != ha
            )

    for library, integration in CLIENT_LIBRARIES.items():
        if library not in locked:
            continue
        wanted = requirement(integration, library)
        if wanted is None:
            problems.append(
                f"{library} is locked at {locked[library]}, but the version Home Assistant's "
                f"{integration} integration asks for cannot be read (is homeassistant installed?)"
            )
        elif wanted != locked[library]:
            problems.append(
                f"{library} is locked at {locked[library]}, but Home Assistant's {integration} "
                f"integration asks for exactly {wanted}"
            )
    return problems


def check_wmbusmeters(compose_text: str) -> list[str]:
    """The wmbusmeters image: present, pinned by tag and digest, at 3.1.1 or newer."""
    found = _find_all(_WMBUSMETERS_IMAGE, compose_text)
    if not found:
        return ["compose.yaml: the wmbusmeters image is not found"]
    problems = []
    for reference in found:
        pin = _WMBUSMETERS_PIN.fullmatch(reference)
        if pin is None:
            problems.append(
                f"compose.yaml: wmbusmeters/wmbusmeters{reference} is not pinned as "
                ":release-<version>@sha256:<digest>"
            )
        elif tuple(int(part) for part in pin.groups()) < WMBUSMETERS_MINIMUM:
            problems.append(
                f"compose.yaml: wmbusmeters/wmbusmeters{reference} is older than release-3.1.1, "
                "whose qcaloric driver is the first to decode the Q caloric 5.5"
            )
    return problems


def _repository_of(reference: str) -> str:
    """``name`` of ``name:tag@digest``, ``name:tag``, ``name@digest`` or ``name``."""
    name = reference.split("@", 1)[0]
    return name.rsplit(":", 1)[0] if ":" in name.rsplit("/", 1)[-1] else name


def check_digests(compose_text: str) -> list[str]:
    """Each of ``PINNED_IMAGES`` is present and pinned as ``name:tag@sha256:<digest>``, and no
    digest is pinned for two different images or tags (a digest copied to the wrong line)."""
    problems: list[str] = []
    found: set[str] = set()
    pinned: dict[str, str] = {}
    for reference in _IMAGE_LINE.findall(compose_text):
        name = _repository_of(reference)
        if name not in PINNED_IMAGES:
            continue
        found.add(name)
        pin = _DIGEST_PIN.fullmatch(reference)
        if pin is None or pin["name"] != name:
            problems.append(
                f"compose.yaml: {reference} is not pinned as {name}:<tag>@sha256:<digest>"
            )
            continue
        image = f"{name}:{pin['tag']}"
        other = pinned.setdefault(pin["digest"], image)
        if other != image:
            problems.append(
                f"compose.yaml: {image} is pinned to the digest of {other}; "
                "two images or tags cannot share one"
            )
    problems.extend(
        f"compose.yaml: the image {name} is not found"
        for name in PINNED_IMAGES
        if name not in found
    )
    return problems


def check_repository(root: Path) -> list[str]:
    """``check``, ``check_wmbusmeters`` and ``check_digests`` applied to the files of the checkout
    at ``root``."""
    compose = (root / "compose.yaml").read_text(encoding="utf-8")
    return (
        check(
            (root / "uv.lock").read_text(encoding="utf-8"),
            compose,
            (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"),
        )
        + check_wmbusmeters(compose)
        + check_digests(compose)
    )


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    problems = check_repository(root)
    for problem in problems:
        print(f"version check: {problem}", file=sys.stderr)
    if not problems:
        print("version check: ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
