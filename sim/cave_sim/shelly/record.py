"""``python -m cave_sim.shelly.record``: record what a real Shelly 1 Gen4 answers, for the fixture.

From the repository root, on a machine in the same network as the Shelly::

    cd sim && CAVE_SHELLY_PASSWORD=... uv run python -m cave_sim.shelly.record \\
        --host 192.168.178.50 --password-env CAVE_SHELLY_PASSWORD

It asks the device what Home Assistant's Shelly integration asks when it sets the device up
(``Shelly.GetDeviceInfo``, ``Shelly.GetConfig``, ``Shelly.GetStatus``, ``Shelly.ListMethods``),
through ``aioshelly`` as the integration does, and writes ``fixtures/S4SW-001X16EU.json`` (or
``--output``) with ``source`` starting ``recorded:``. The simulator then answers with exactly that.

Nothing that identifies the device or the home enters the file:

* the device's MAC address (in every spelling: with or without colons or hyphens, upper or lower
  case), its ID and its name become the placeholders ``@MAC@``, ``@ID@`` and ``@NAME@``;
* the names the owner gave its components (the input, the switch, scripts) are removed;
* ``PRIVATE`` replaces by fixed invented values or ``null``: the Wi-Fi networks' names (the
  station's, the second station's, the access point's), the router's BSSID (its MAC address, which
  public Wi-Fi databases map to a street address), the device's addresses (IPv4, IPv6, Ethernet,
  static address, netmask, gateway, name server), the location (latitude and longitude; the time
  zone stays), the time server, the MQTT server, user, client ID and topic prefix, the outbound
  WebSocket server, the UDP addresses for debugging and RPC, the backup's link, and the free-form
  ``ui_data``.

The Shelly cloud's server (Shelly's own, the same for every device) and everything else stay.
``Shelly.GetDeviceInfo`` is asked without ``ident``, so the cloud key, batch and flags are not in
the recording at all. Read the file before committing it all the same.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import aiohttp
from aioshelly.common import ConnectionOptions
from aioshelly.rpc_device import RpcDevice

from cave_sim.shelly.device import FIXTURE_DIR, MODEL

# (section, dotted path) -> the value written instead of the device's own. Sections:
# device_info, config, status.
PRIVATE: Final[dict[tuple[str, str], Any]] = {
    ("config", "wifi.ap.ssid"): "@ID@",
    ("config", "wifi.sta.ssid"): "cave-demo",
    ("config", "wifi.sta.ip"): None,
    ("config", "wifi.sta.netmask"): None,
    ("config", "wifi.sta.gw"): None,
    ("config", "wifi.sta.nameserver"): None,
    ("config", "wifi.sta1.ssid"): None,
    ("config", "wifi.sta1.ip"): None,
    ("config", "wifi.sta1.netmask"): None,
    ("config", "wifi.sta1.gw"): None,
    ("config", "wifi.sta1.nameserver"): None,
    ("config", "sys.location.lat"): None,
    ("config", "sys.location.lon"): None,
    ("config", "sys.sntp.server"): None,
    ("config", "sys.ui_data"): {},
    ("config", "mqtt.server"): None,
    ("config", "mqtt.user"): None,
    ("config", "mqtt.client_id"): "@ID@",
    ("config", "mqtt.topic_prefix"): "@ID@",
    ("config", "ws.server"): None,
    ("config", "sys.debug.udp.addr"): None,
    ("config", "sys.rpc_udp.dst_addr"): None,
    ("config", "eth.ip"): None,
    ("config", "eth.netmask"): None,
    ("config", "eth.gw"): None,
    ("config", "eth.nameserver"): None,
    ("status", "wifi.sta_ip"): "192.0.2.10",
    ("status", "wifi.ssid"): "cave-demo",
    ("status", "wifi.bssid"): "02:00:00:00:00:01",
    ("status", "wifi.sta_ip6"): None,
    ("status", "eth.ip"): None,
    ("status", "eth.ip6"): None,
    ("status", "sys.backup.href"): None,
}


def _replace_path(data: dict[str, Any], path: str, value: Any) -> None:
    *parents, leaf = path.split(".")
    node: Any = data
    for key in parents:
        if not isinstance(node, dict) or key not in node:
            return
        node = node[key]
    if isinstance(node, dict) and leaf in node:
        node[leaf] = value


def scrub(recording: dict[str, Any]) -> dict[str, Any]:
    """The recording with the device's identity replaced by placeholders and invented values."""
    data = copy.deepcopy(recording)
    for (section, path), value in PRIVATE.items():
        if isinstance(data.get(section), dict):
            _replace_path(data[section], path, value)
    # The names the owner gave components (input:0, switch:0, script:1, ...). The device's own
    # name is sys.device.name, which becomes the placeholder below.
    for key, component in (data.get("config") or {}).items():
        if key != "sys" and isinstance(component, dict) and "name" in component:
            component["name"] = None
    info = data["device_info"]
    mac = str(info["mac"])
    device_id = str(info["id"])
    name = info.get("name")
    text = json.dumps(data)
    if isinstance(name, str) and name:
        text = text.replace(json.dumps(name), '"@NAME@"')
    text = text.replace(device_id, "@ID@")
    digits = mac.replace(":", "").replace("-", "")
    pairs = [digits[index : index + 2] for index in range(0, len(digits), 2)]
    for form in (":".join(pairs), "-".join(pairs), digits):
        for spelling in (form.upper(), form.lower()):
            text = text.replace(spelling, "@MAC@")
    return dict(json.loads(text))


async def record(host: str, port: int, password: str | None) -> dict[str, Any]:
    """Ask the device what Home Assistant asks when it sets it up."""
    options = ConnectionOptions(host, "admin" if password else None, password or None, port=port)
    async with aiohttp.ClientSession() as session:
        device = await RpcDevice.create(session, None, options)
        await device.initialize()
        try:
            methods = await device.methods_list()
            return {
                "device_info": await device.call_rpc("Shelly.GetDeviceInfo"),
                "config": await device.call_rpc("Shelly.GetConfig"),
                "status": await device.call_rpc("Shelly.GetStatus"),
                "methods": sorted(methods),
            }
        finally:
            await device.shutdown()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--host", required=True, help="the Shelly's address")
    parser.add_argument("--port", type=int, default=80)
    parser.add_argument(
        "--password-env",
        metavar="NAME",
        help="the environment variable that holds the device password, if it has one",
    )
    parser.add_argument("--output", type=Path, default=FIXTURE_DIR / f"{MODEL}.json")
    args = parser.parse_args(argv)
    password = os.environ.get(args.password_env, "") if args.password_env else ""
    recording = asyncio.run(record(args.host, args.port, password or None))
    if recording["device_info"].get("model") != MODEL:
        print(  # noqa: T201
            f"this is not a Shelly 1 Gen4 ({MODEL}): {recording['device_info'].get('model')}",
            file=sys.stderr,
        )
        return 1
    scrubbed = scrub(recording)
    fixture = {
        "source": (
            f"recorded: {datetime.now(tz=UTC).date().isoformat()}, firmware "
            f"{recording['device_info'].get('fw_id')}"
        ),
        **scrubbed,
    }
    args.output.write_text(json.dumps(fixture, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.output}; read it before committing it")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
