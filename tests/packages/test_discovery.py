"""Home Assistant looks for no device by UPnP or DHCP (homeassistant/configuration.yaml).

``ssdp`` and ``dhcp`` are not in the configuration's list (tests/ops/test_tracked_files.py). An
integration's manifest can bring another one with it, so this follows the dependencies of
everything the system and its guides set up, in the pinned Home Assistant.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

import homeassistant.components
import yaml

ROOT = Path(__file__).parents[2]
COMPONENTS = Path(homeassistant.components.__path__[0])
OWN = ROOT / "custom_components"

# What `cave bootstrap` and the guides set up in the UI: the integrations of the FRITZ!Box, the
# broker, the weather and its warnings, the Shelly devices, the air conditioner, the Bluetooth
# sensors and the remote, the parcels' mailbox, the camera, the TV, and the calendars.
SET_UP_IN_THE_UI = (
    "fritz",
    "fritzbox",
    "mqtt",
    "met",
    "dwd_weather_warnings",
    "shelly",
    "midea",
    "bluetooth",
    "bthome",
    "govee_ble",
    "xiaomi_ble",
    "esphome",
    "imap",
    "ring",
    "androidtv_remote",
    "local_calendar",
    "remote_calendar",
    "holiday",
    "workday",
)
LEFT_OUT = {"ssdp", "dhcp"}


class _Loader(yaml.SafeLoader):
    """Accepts Home Assistant's tags."""


_Loader.add_multi_constructor("!", lambda _loader, _suffix, _node: None)


def manifest(domain: str) -> dict[str, list[str]]:
    for place in (OWN, COMPONENTS):
        path = place / domain / "manifest.json"
        if path.is_file():
            found: dict[str, list[str]] = json.loads(path.read_text(encoding="utf-8"))
            return found
    raise AssertionError(f"Home Assistant has no integration {domain}")


def brought_in(domains: Iterable[str]) -> dict[str, str]:
    """Every integration that is loaded with ``domains``, and which one asked for it. An
    ``after_dependencies`` loads nothing: it only orders what is loaded anyway."""
    found: dict[str, str] = {}
    waiting = [(domain, "the list") for domain in domains]
    while waiting:
        domain, by = waiting.pop()
        if domain not in found:
            found[domain] = by
            waiting += [(needed, domain) for needed in manifest(domain).get("dependencies", ())]
    return found


def configured() -> set[str]:
    text = (ROOT / "homeassistant" / "configuration.yaml").read_text(encoding="utf-8")
    # `automation cave:` is a second list of the domain `automation`.
    keys = {str(key).split(" ")[0] for key in yaml.load(text, Loader=_Loader)}  # noqa: S506
    return keys - {"homeassistant"}


def test_no_integration_of_the_system_or_its_guides_brings_discovery_with_it() -> None:
    own = {path.parent.name for path in OWN.glob("*/manifest.json")}

    loaded = brought_in(configured() | own | set(SET_UP_IN_THE_UI))

    assert {"zeroconf", "network", "cave_heating", "fritz"} <= set(loaded)
    assert {domain: by for domain, by in loaded.items() if domain in LEFT_OUT} == {}


def test_one_that_does_is_found() -> None:
    """The check itself: Home Assistant's UPnP integration needs ``ssdp``."""
    assert brought_in(["upnp"])["ssdp"] == "upnp"
