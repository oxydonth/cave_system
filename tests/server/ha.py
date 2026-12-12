"""Home Assistant as the rehearsal's part update-button talks to it, as an owner's browser would.

It runs with the Python of the Home Assistant container, which has aiohttp, and logs in with the
script token, an administrator's (the bootstrap made it):

    docker compose exec -T homeassistant python3 - COMMAND < ha.py

    state          update.cave_system's state and attributes, one JSON object
    notes          its full release notes (an administrator's, over the WebSocket API)
    install        update.install on update.cave_system; prints "done", or "error: " and why
    check          homeassistant.update_entity on it, as the frontend's "Check for updates" does
    press          the button "Check for updates"
    issues         cave_update's repair issues, one per line: the id and its placeholders (JSON)
    notifications  the messages of the persistent notifications, one JSON string per line

The exit status is 0 when Home Assistant did what was asked, 1 when it refused.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import aiohttp

URL = "http://127.0.0.1:8123"
TOKEN_FILE = Path("/config/.cave/token")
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
    answer = await ask(token, MESSAGES[command])
    if not answer.get("success"):
        say(f"error: {(answer.get('error') or {}).get('message')}")
        return 1
    result = answer.get("result")
    if command == "notes":
        # Since Home Assistant 2026.12 an object: the entity's notes, and messages shown above them.
        say((result or {}).get("release_notes") or "")
    elif command == "issues":
        for issue in (result or {}).get("issues", []):
            if issue.get("domain") == "cave_update":
                placeholders = issue.get("translation_placeholders") or {}
                say(f"{issue.get('issue_id')} {json.dumps(placeholders, sort_keys=True)}")
    elif command == "notifications":
        for notification in result or []:
            say(json.dumps(notification.get("message", "")))
    else:
        say("done")
    return 0


if __name__ == "__main__":
    script_token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    sys.exit(asyncio.run(main(sys.argv[1], script_token)))
