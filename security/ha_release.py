"""Says when a Home Assistant newer than the pinned one is out (docs/operations.md, "A new Home
Assistant").

    python3 -m security.ha_release

Run by .github/workflows/security-scan.yml: of its daily runs those of a Monday, and a run on
demand. It compares the version compose.yaml pins with
the newest release of Home Assistant on GitHub and keeps one issue of this repository (whose name
gh takes from ``GH_REPO``) that says so: opened, updated when a newer one still is out, and closed
when the pin has caught up. It raises no version. Standard library and ``gh`` only.

Nothing from outside reaches a shell or the issue: ``gh`` is started with a list of arguments, and
a release's tag is used only when it is a version and nothing else.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "home-assistant/core"
TITLE = "Home Assistant: a release newer than the pinned one"
# The workflow's token writes as this bot: gh takes the first name in a search, and prints the
# second as the login of an issue's author.
AUTHOR = "github-actions[bot]"
AUTHOR_LOGIN = "app/github-actions"

# A release of Home Assistant: year, month, patch. ASCII digits only.
VERSION = re.compile(r"20[0-9]{2}\.(?:[1-9]|1[0-2])\.(?:0|[1-9][0-9]?)")
PINNED = re.compile(r"ghcr\.io/home-assistant/home-assistant:([0-9.]+)@")

type Gh = Callable[[Sequence[str]], str]


class Unusable(Exception):
    """A version that cannot be read; the message holds nothing of what was read."""


def parse(text: str) -> tuple[int, ...]:
    """``text`` as a version that can be compared: ``2026.9.1`` comes before ``2026.10.0``."""
    if not VERSION.fullmatch(text):
        raise Unusable("not a version of Home Assistant (year.month.patch)")
    return tuple(int(part) for part in text.split("."))


def pinned_version(compose: str) -> str:
    found = PINNED.findall(compose)
    if len(found) != 1:
        raise Unusable("compose.yaml does not pin one image of Home Assistant")
    parse(found[0])
    return str(found[0])


def body(pinned: str, newest: str) -> str:
    return (
        f"Home Assistant {newest} is out; this repository pins {pinned}.\n\n"
        f"Release notes: https://github.com/{UPSTREAM}/releases/tag/{newest}\n\n"
        "No version is raised by itself. A bump is one pull request: the places are listed in "
        "CLAUDE.md, and `make versions` holds them together. Written by the security scan "
        '(docs/operations.md, "A new Home Assistant"), which closes this issue once the pin '
        "has caught up.\n"
    )


def gh(arguments: Sequence[str]) -> str:
    done = subprocess.run(  # noqa: S603  (a list, no shell; every part is fixed or a version)
        ["gh", *arguments],  # noqa: S607  (the runner's gh)
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return done.stdout


def is_ours(issue: dict[str, Any]) -> bool:
    """The issue this job keeps. Anybody may open one with the same title, and the list gh was
    asked for is not relied on to leave theirs out."""
    author = issue["author"]
    by_the_bot = bool(author["is_bot"]) and author["login"] == AUTHOR_LOGIN
    return bool(issue["title"] == TITLE) and by_the_bot


def run(run_gh: Gh, pinned: str) -> str:
    """Bring the issue up to date; returns what was done."""
    newest = run_gh(["api", f"repos/{UPSTREAM}/releases/latest", "--jq", ".tag_name"]).strip()
    wanted = ["--state", "all", "--author", AUTHOR, "--limit", "100"]
    listed = run_gh(["issue", "list", *wanted, "--json", "number,title,state,body,author"])
    ours = [issue for issue in json.loads(listed) if is_ours(issue)]
    is_open = next((issue for issue in ours if issue["state"] == "OPEN"), None)
    if parse(newest) <= parse(pinned):
        if is_open is None:
            return f"Up to date: {pinned} is pinned."
        run_gh(["issue", "close", str(is_open["number"]), "--comment", f"{pinned} is pinned now."])
        return "The pin has caught up; the issue is closed."
    text = body(pinned, newest)
    if is_open is not None:
        # GitHub keeps a body edited on the web with CR LF.
        if is_open["body"].replace("\r\n", "\n").strip() == text.strip():
            return f"The issue already names {newest}."
        run_gh(["issue", "edit", str(is_open["number"]), "--body", text])
        return f"The issue now names {newest}."
    # One closed by hand for this release is not opened again.
    if any(f"Home Assistant {newest} is out" in issue["body"] for issue in ours):
        return f"An issue for {newest} was closed; no new one."
    run_gh(["issue", "create", "--title", TITLE, "--body", text])
    return f"Opened an issue: {newest} is out."


def due(event: str, today: date) -> bool:
    """Whether this run asks: the scan of main runs every day, and Monday is often enough."""
    return event != "schedule" or today.weekday() == 0


def main() -> int:
    if not due(os.environ.get("GITHUB_EVENT_NAME", ""), datetime.now(UTC).date()):
        sys.stdout.write("The daily scan asks for a newer Home Assistant on Mondays.\n")
        return 0
    try:
        said = run(gh, pinned_version((ROOT / "compose.yaml").read_text(encoding="utf-8")))
    except Unusable as error:
        sys.stderr.write(f"Home Assistant's version was not compared: {error}.\n")
        return 1
    except (OSError, subprocess.SubprocessError) as error:
        said_by_gh = " ".join(str(getattr(error, "stderr", None) or error).split())
        sys.stderr.write(f"Home Assistant's version was not compared: gh failed: {said_by_gh}\n")
        return 1
    sys.stdout.write(said + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
