"""Home Assistant as the rehearsal talks to it, as an owner's browser would.

It runs with the Python of the Home Assistant container, which has aiohttp, and logs in with the
script token, an administrator's (the bootstrap made it):

    docker compose exec -T homeassistant python3 - COMMAND < ha.py

    state          update.cave_system's state and attributes, one JSON object
    notes          its full release notes as Markdown shows them (an administrator's, over the
                   WebSocket API)
    install        update.install on update.cave_system; prints "done", or "error: " and why
    check          homeassistant.update_entity on it, as the frontend's "Check for updates" does
    press          the button "Check for updates"
    issues         cave_update's repair issues, one per line: the id and its placeholders (JSON)
    notifications  the messages of the persistent notifications, one JSON string per line
    seed           the values the home with options has to keep (SERVICES, STATES, STORES)
    options        what there is of the home with options, one JSON object (options.py judges it)
    later          a later meter reading (LATER), for a restore to take away

The exit status is 0 when Home Assistant did what was asked, 1 when it refused.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import aiohttp
import yaml

URL = "http://127.0.0.1:8123"
CONFIG = Path("/config")
TOKEN_FILE = CONFIG / ".cave" / "token"
ENTITY = "update.cave_system"
BUTTON = "button.cave_system_check_for_updates"

MESSAGES: dict[str, dict[str, Any]] = {
    "notes": {"type": "update/release_notes", "entity_id": ENTITY},
    "install": {
        "type": "call_service",
        "domain": "update",
        "service": "install",
        "target": {"entity_id": ENTITY},
    },
    "check": {
        "type": "call_service",
        "domain": "homeassistant",
        "service": "update_entity",
        "target": {"entity_id": ENTITY},
    },
    "press": {
        "type": "call_service",
        "domain": "button",
        "service": "press",
        "target": {"entity_id": BUTTON},
    },
    "issues": {"type": "repairs/list_issues"},
    "notifications": {"type": "persistent_notification/get"},
}


# What the rehearsal writes before the updates, one recognisable value per optional file that has a
# store (tests/server/options.py, MARKS, reads them back). Through the integrations' own actions
# where there is one.
SERVICES: list[tuple[str, str, dict[str, Any]]] = [
    ("cave_costs", "record_reading", {"radiator": "office_window", "value": 1234}),
    ("switch", "turn_on", {"entity_id": "switch.cave_garage_arrival_opening"}),
]
# Recorded after a backup and before the way back, so that a restore which left the live stores as
# they were would show.
LATER: tuple[str, str, dict[str, Any]] = (
    "cave_costs",
    "record_reading",
    {"radiator": "office_window", "value": 1235},
)
# A battery that no device reports: the forecast keeps its reading.
STATES: dict[str, tuple[str, dict[str, str]]] = {
    "sensor.hallway_motion_battery": ("73", {"device_class": "battery", "unit_of_measurement": "%"})
}
# The bins and the weather warnings store only what they have sent, and nothing makes them send
# here without a phone, a calendar or the weather service; so their store files are written, in
# their own format, and Home Assistant is restarted to read them (options.sh). The date is past
# and the event far ahead, so that neither is forgotten as out of date. Parcels, cooling and
# laundry need nothing here: each stores a moment of its own that a lost store would begin anew
# (since when the mailbox is unreachable, since when a care counts).
STORES: dict[str, dict[str, Any]] = {
    "cave_bins": {
        "evening": "2020-01-01",
        "running_out": None,
        "last_day": None,
        "running_out_on": None,
        "last_day_on": None,
    },
    "cave_dwd": {
        "events": [
            {
                "kind": "storm",
                "sent": 3,
                **dict.fromkeys(("start", "told_start", "told_peak"), "2099-01-01T00:00:00+00:00"),
                **dict.fromkeys(("end", "told_end"), "2099-01-02T00:00:00+00:00"),
                "severe_at": None,
                "slot": 1,
                "gone": None,
                "missing": 0,
                "unsure": False,
            }
        ]
    },
}


def write_stores(config: Path) -> None:
    for key, data in STORES.items():
        stored = {"version": 1, "minor_version": 1, "key": key, "data": data}
        (config / ".storage" / key).write_text(json.dumps(stored), encoding="utf-8")


def _digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def files_of(config: Path) -> dict[str, Any]:
    """What the configuration directory holds of the optional files: each file's checksum as
    edited and as applied, the data of every store of a cave integration, the ids of each file of
    generated automations, and the floor plan's dashboard."""
    cave = config / "cave"
    names = {path.name for folder in (cave, cave / ".applied") for path in folder.glob("*.yaml")}
    plan = config / "dashboards" / "floor_plan.yaml"
    return {
        "files": {
            name: {"edited": _digest(cave / name), "applied": _digest(cave / ".applied" / name)}
            for name in sorted(names)
        },
        "stores": {
            path.name: json.loads(path.read_text(encoding="utf-8"))["data"]
            for path in sorted((config / ".storage").glob("cave_*"))
        },
        "automations": {
            path.stem: [item["id"] for item in yaml.safe_load(path.read_text(encoding="utf-8"))]
            for path in sorted((cave / ".automations").glob("*.yaml"))
        },
        "plan": plan.read_text(encoding="utf-8") if plan.is_file() else "",
    }


async def result_of(token: str, message: dict[str, Any]) -> Any:
    answer = await ask(token, message)
    if not answer.get("success"):
        raise SystemExit(f"error: {(answer.get('error') or {}).get('message')}")
    return answer.get("result")


async def options(token: str) -> dict[str, Any]:
    """The files, and what Home Assistant has loaded of them: each cave integration's config
    entries, and every entity with its platform, unique id and state."""
    entries = await result_of(token, {"type": "config_entries/get"})
    registry = await result_of(token, {"type": "config/entity_registry/list"})
    states = {
        state["entity_id"]: state["state"]
        for state in await result_of(token, {"type": "get_states"})
    }
    loaded: dict[str, list[str]] = {}
    for entry in entries:
        loaded.setdefault(entry["domain"], []).append(entry["state"])
    return {
        **files_of(CONFIG),
        "entries": {domain: found for domain, found in loaded.items() if domain.startswith("cave")},
        "entities": [
            {
                "platform": entity["platform"],
                "unique_id": entity["unique_id"],
                "state": states.get(entity["entity_id"]),
            }
            for entity in registry
            if entity["platform"].startswith("cave") or entity["platform"] == "automation"
        ],
    }


async def call(token: str, domain: str, service: str, data: dict[str, Any]) -> None:
    await result_of(
        token,
        {"type": "call_service", "domain": domain, "service": service, "service_data": data},
    )


async def seed(token: str) -> None:
    for domain, service, data in SERVICES:
        await call(token, domain, service, data)
    for entity_id, (state, attributes) in STATES.items():
        await post_state(token, entity_id, {"state": state, "attributes": attributes})
    write_stores(CONFIG)


async def post_state(token: str, entity_id: str, body: dict[str, Any]) -> None:
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        aiohttp.ClientSession(headers=headers) as session,
        session.post(f"{URL}/api/states/{entity_id}", json=body) as response,
    ):
        response.raise_for_status()


async def ask(token: str, message: dict[str, Any]) -> dict[str, Any]:
    timeout = aiohttp.ClientTimeout(total=180)
    async with (
        aiohttp.ClientSession(timeout=timeout) as session,
        session.ws_connect(f"{URL}/api/websocket") as ws,
    ):
        await ws.receive_json()  # auth_required
        await ws.send_json({"type": "auth", "access_token": token})
        if (await ws.receive_json()).get("type") != "auth_ok":
            raise SystemExit("error: the script token was not accepted")
        await ws.send_json({"id": 1, **message})
        while True:
            answer: dict[str, Any] = await ws.receive_json()
            if answer.get("id") == 1 and answer.get("type") == "result":
                return answer


def as_read(text: str) -> str:
    """As Markdown shows it: a sign with a backslash before it, which the reader never sees."""
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text)


def say(text: object) -> None:
    sys.stdout.write(f"{text}\n")


async def main(command: str, token: str) -> int:
    if command == "state":
        headers = {"Authorization": f"Bearer {token}"}
        async with (
            aiohttp.ClientSession(headers=headers) as session,
            session.get(f"{URL}/api/states/{ENTITY}") as response,
        ):
            say(json.dumps(await response.json(), sort_keys=True))
            return 0 if response.status == 200 else 1
    if command == "options":
        say(json.dumps(await options(token), sort_keys=True))
        return 0
    if command == "later":
        await call(token, *LATER)
        say("done")
        return 0
    if command == "seed":
        await seed(token)
        say("done")
        return 0
    answer = await ask(token, MESSAGES[command])
    if not answer.get("success"):
        say(f"error: {(answer.get('error') or {}).get('message')}")
        return 1
    result = answer.get("result")
    if command == "notes":
        # Since Home Assistant 2026.12 an object: the entity's notes, and messages shown above them.
        say(as_read((result or {}).get("release_notes") or ""))
    elif command == "issues":
        for issue in (result or {}).get("issues", []):
            if issue.get("domain") == "cave_update":
                placeholders = issue.get("translation_placeholders") or {}
                say(f"{issue.get('issue_id')} {json.dumps(placeholders, sort_keys=True)}")
    elif command == "notifications":
        for notification in result or []:
            say(json.dumps(as_read(notification.get("message", ""))))
    else:
        say("done")
    return 0


if __name__ == "__main__":
    script_token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    sys.exit(asyncio.run(main(sys.argv[1], script_token)))
