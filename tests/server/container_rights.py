#!/usr/bin/env python3
"""The rights the processes of running containers have, against what Compose asked Docker for.

    python3 container_rights.py CONTAINER...

test_compose_grants.py holds what the Compose files ask for; this asks the kernel what came of it,
in the pipeline (.github/actions/stack) and in the server rehearsal. For each container:

* it drops every capability and adds back named ones, and may gain none;
* no process in it has, or could get, another capability than those (CapEff and CapBnd of
  /proc/PID/status), and each has `NoNewPrivs`; one that is not root has none at all;
* its root file system is read-only when Compose says so;
* its log names no refused operation: a right that is missing shows there first, often without
  the service failing.

Standard library only: it runs on the server of the rehearsal (Python 3.11) as root, or as a user
of the group docker.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from typing import Any

# The capabilities the Compose files name, by their number (linux/capability.h).
BITS = {
    "CHOWN": 0,
    "DAC_OVERRIDE": 1,
    "FOWNER": 3,
    "SETGID": 6,
    "SETUID": 7,
    "NET_ADMIN": 12,
    "NET_RAW": 13,
}
REFUSED = re.compile(
    r"Permission denied|Operation not permitted|Read-only file system|\b(?:EACCES|EPERM|EROFS)\b",
    re.IGNORECASE,
)
# The broker's image gives all of /mosquitto to its user, the read-only mount of the checkout
# included, and goes on when that is refused; it did so with every right as well.
EXPECTED_REFUSAL = re.compile(r"^chown: /mosquitto/config\S*: Read-only file system$")
# Run in the container, whose processes and mounts it sees: one block per process, then the root.
LOOK = (
    'for s in /proc/[0-9]*/status; do cat "$s" 2>/dev/null && echo; done; '
    'echo ROOT; while read -r _ at _ options _; do if [ "$at" = / ]; then echo "$options"; fi; '
    "done < /proc/mounts"
)


def names(asked: list[str] | None) -> set[str]:
    """Docker's capability names, which it gives with or without `CAP_` by version."""
    return {name.upper().removeprefix("CAP_") for name in asked or []}


def problems(host_config: dict[str, Any], seen: str, log: str) -> list[str]:
    """What is wrong with a container: its `HostConfig`, what `LOOK` printed in it, its log."""
    found = []
    if "ALL" not in names(host_config.get("CapDrop")):
        found.append("it does not drop every capability")
    added = names(host_config.get("CapAdd"))
    if unknown := sorted(added - set(BITS)):
        return [*found, f"capabilities this check does not know: {', '.join(unknown)}"]
    allowed = sum(1 << BITS[name] for name in added)

    processes, _, root = seen.partition("ROOT\n")
    blocks = [block for block in processes.split("\n\n") if block.strip()]
    if not blocks:
        found.append("no process was seen")
    for block in blocks:
        status = dict(line.split(":", 1) for line in block.splitlines() if ":" in line)
        who = f"process {status['Pid'].strip()} ({status['Name'].strip()})"
        effective, bounding = int(status["CapEff"], 16), int(status["CapBnd"], 16)
        if bounding & ~allowed:
            found.append(f"{who} could get capabilities {bounding:#x}, allowed are {allowed:#x}")
        if effective & ~allowed:
            found.append(f"{who} has capabilities {effective:#x}, allowed are {allowed:#x}")
        if effective and status["Uid"].split()[1] != "0":
            found.append(f"{who} is not root and has capabilities {effective:#x}")
        if status["NoNewPrivs"].strip() != "1":
            found.append(f"{who} may gain privileges")

    read_only = "ro" in root.strip().split(",")
    if read_only != bool(host_config.get("ReadonlyRootfs")):
        found.append(f"its root file system is mounted {root.strip() or 'nowhere'}")
    found += [
        f"a refused operation in its log: {line.strip()}"
        for line in log.splitlines()
        if REFUSED.search(line) and not EXPECTED_REFUSAL.match(line.strip())
    ]
    return found


def docker(*arguments: str) -> str:
    done = subprocess.run(["docker", *arguments], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise SystemExit(f"docker {arguments[0]} failed: {done.stderr.strip()}")
    # A container's log is on both streams.
    return done.stdout + (done.stderr if arguments[0] == "logs" else "")


def main(containers: list[str]) -> int:
    if not containers:
        sys.stderr.write("no container named\n")
        return 2
    failed = 0
    for container in containers:
        (inspected,) = json.loads(docker("inspect", container))
        found = problems(
            inspected["HostConfig"],
            docker("exec", container, "sh", "-c", LOOK),
            docker("logs", container),
        )
        name = inspected["Name"].lstrip("/")
        added = ", ".join(sorted(names(inspected["HostConfig"].get("CapAdd")))) or "none"
        verdict = "WRONG" if found else "as asked"
        lines = [f"{name}: {verdict} (capabilities: {added})", *(f"  {text}" for text in found)]
        sys.stdout.write("\n".join(lines) + "\n")
        failed += bool(found)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
