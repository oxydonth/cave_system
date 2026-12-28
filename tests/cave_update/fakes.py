"""A stand-in for the server's side of concept section 4.6: the files it writes, in their formats,
and the taking of a request."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

INSTALLED = "v2026.12.03.1"
LATEST = "v2026.12.03.2"


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def as_read(text: str) -> str:
    """The notes as Markdown shows them: a backslash before a sign is the sign itself."""
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text)


class FakeServer:
    """Writes ``release.json`` and ``last-request.json``, takes ``request.json``."""

    def __init__(self, root: Path, clock: Callable[[], datetime]) -> None:
        self.status = root / "status"
        self.request = root / "request"
        self.status.mkdir(parents=True)
        self.request.mkdir(mode=0o700)
        self.clock = clock
        self.taken: list[dict[str, Any]] = []

    # --- the release file
    def release(self, **changes: Any) -> dict[str, Any]:
        """Write a complete release file: a newer release offered, the button ready, no run;
        ``changes`` replace keys, ``button`` may be given as its state alone."""
        now = self.clock()
        data: dict[str, Any] = {
            "format": 1,
            "written": iso(now),
            "checked": iso(now),
            "installed": INSTALLED,
            "latest": LATEST,
            "failed": [],
            "notes": ["WP34: the update in Home Assistant (#74)", "Fix the *dashboard*"],
            "notes_url": f"https://github.com/oxydonth/cave_system/releases/tag/{LATEST}",
            "auto_update": False,
            "button": {"state": "ready", "concerned": []},
            "run": None,
            "restarts": ["homeassistant", "mosquitto"],
        }
        data.update(changes)
        if isinstance(data["button"], str):
            data["button"] = {"state": data["button"], "concerned": []}
        self.write_release_raw(json.dumps(data))
        return data

    def run(self, stage: str, *, since: datetime | None = None, ident: str | None = None) -> None:
        """A release file of an update under way at ``stage``."""
        self.release(
            run={
                "kind": "request" if ident else "nightly",
                "id": ident,
                "stage": stage,
                "since": iso(since or self.clock()),
            }
        )

    def write_release_raw(self, text: str) -> None:
        temporary = self.status / ".release.json.tmp"
        temporary.write_text(text, encoding="utf-8")
        temporary.rename(self.status / "release.json")

    def remove_release(self) -> None:
        (self.status / "release.json").unlink(missing_ok=True)

    # --- the last request
    def last(self, **fields: Any) -> dict[str, Any]:
        now = self.clock()
        data: dict[str, Any] = {
            "format": 1,
            "id": None,
            "kind": "install",
            "release": None,
            "taken": iso(now),
            "waiting": None,
            "outcome": "accepted",
            "message": "",
            "newer": None,
            "ended": None,
            "written": iso(now),
        }
        data.update(fields)
        (self.status / "last-request.json").write_text(json.dumps(data), encoding="utf-8")
        return data

    # --- the request
    @property
    def request_file(self) -> Path:
        return self.request / "request.json"

    def waiting(self) -> dict[str, Any] | None:
        """The request that waits, as written; ``None`` when none does."""
        try:
            raw = self.request_file.read_bytes()
        except FileNotFoundError:
            return None
        found: dict[str, Any] = json.loads(raw)
        return found

    def take(self) -> dict[str, Any]:
        """Take the waiting request as the request service does: one rename out of the
        directory; the request as written."""
        target = self.request.parent / f"taken-{len(self.taken)}.json"
        self.request_file.rename(target)
        request: dict[str, Any] = json.loads(target.read_bytes())
        self.taken.append(request)
        return request

    def answer(self, request: dict[str, Any], outcome: str, **fields: Any) -> dict[str, Any]:
        """The last request for ``request`` with ``outcome``."""
        final = outcome not in ("accepted", "checking")
        values: dict[str, Any] = {
            "id": request["id"],
            "kind": request["kind"],
            "release": request["release"],
            "outcome": outcome,
            "ended": iso(self.clock()) if final else None,
        }
        values.update(fields)
        return self.last(**values)

    def old_request(self, age: timedelta, now: datetime) -> Path:
        """A request left behind ``age`` ago, by its modification time."""
        self.request_file.write_text('{"format": 1}', encoding="utf-8")
        stamp = (now - age).timestamp()
        os.utime(self.request_file, (stamp, stamp))
        return self.request_file

    def files(self) -> list[str]:
        """Everything in the request directory."""
        return sorted(path.name for path in self.request.iterdir())
