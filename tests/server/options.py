"""The home with options (tests/server/options/, options.sh): whether every optional file of the
table in ``ops/cave_ops/integrations.py`` is applied and loaded, and whether what its store held is
still there.

The rows come from that table, so that a new optional file is judged too: it needs a file in
``options/``, and an entry in ``MARKS`` if it is an integration, or in ``AUTOMATIONS`` if it is
none (test_options.py).

    python3 options.py files                     the files of options/, one name per line
    python3 options.py judge SNAPSHOT STATUS [--before SNAPSHOT] [--restored]
    python3 options.py changed BEFORE SNAPSHOT  exit 0 when the meter readings differ

``judge`` reads what ``ha.py options`` printed and what ``cave status`` printed, prints every
problem and exits 1 when there is one. With ``--before``, every mark is what it was then.
``--restored``: after ``cave restore``, which leaves the garage's arrival opening off.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "ops"))

from cave_ops import integrations  # noqa: E402

OPTIONS = HERE / "options"

Snapshot = dict[str, Any]


def _readings(stores: Snapshot) -> object:
    """Every reading of the radiator, so that one that came or went is seen."""
    found = stores["cave_costs.readings"]["ledger"]["readings"]
    return [item for item in found if item["radiator"] == "office_window"]


def _care(key: str, owner: str, entry: str) -> Callable[[Snapshot], object]:
    return lambda stores: stores[key]["care"][owner][entry]["since"]


# What tells that an integration's store is what it was: the value that ha.py's ``seed`` wrote, or
# for the parcels, cooling and laundry a moment the integration itself stored.
MARKS: dict[str, Callable[[Snapshot], object]] = {
    "costs": _readings,
    "garage": lambda stores: stores["cave_garage.arrival_opening"]["on"],
    "cooling": _care("cave_cooling.care", "office", "filter"),
    "laundry": _care("cave_laundry.care", "washing_machine", "drum"),
    "parcels": lambda stores: stores["cave_parcels"]["mailbox_since"],
    "bins": lambda stores: stores["cave_bins"]["evening"],
    "dwd": lambda stores: [event["start"] for event in stores["cave_dwd"]["events"]],
    "batteries": lambda stores: stores["cave_batteries"]["batteries"][
        "sensor.hallway_motion_battery"
    ]["days"],
}
# The rows without an integration: what shows that each is in effect. "automations": the generator
# made the file of its name, and Home Assistant runs each automation in it.
AUTOMATIONS = ("lamps", "cameras", "tv", "household")
# The floor plan's is its dashboard, which names the floor of options/plan.yaml.
PLAN_FLOOR = "Rehearsal floor"

# The bins' and the weather's marks are the values the rehearsal wrote; an empty one would pass a
# comparison with itself, so a mark has to be there.
NOTHING: tuple[object, ...] = (None, [], {}, "")


def mark(row: str, snapshot: Snapshot) -> object:
    """The row's mark in the snapshot's stores, or ``None`` without one."""
    # The runner's Python runs this file, so no syntax newer than 3.11.
    with contextlib.suppress(KeyError, IndexError, StopIteration, TypeError):
        return MARKS[row](snapshot["stores"])
    return None


def loaded(row: integrations.Integration, snapshot: Snapshot) -> list[str]:
    """What is missing of the row in Home Assistant and in the state directory."""
    problems = []
    file = snapshot["files"].get(row.name, {})
    if file.get("edited") is None or file.get("edited") != file.get("applied"):
        problems.append(f"{row.name}: the applied copy is not the edited file")
    if row.component is not None:
        states = snapshot["entries"].get(row.component)
        if states != ["loaded"]:
            problems.append(f"{row.name}: {row.component}'s config entry is {states}, not loaded")
        # Entities of an integration that did not start stay, as "unavailable".
        if not any(
            entity["platform"] == row.component and entity["state"] not in (None, "unavailable")
            for entity in snapshot["entities"]
        ):
            problems.append(f"{row.name}: no entity of {row.component} is available")
    elif row.key in AUTOMATIONS:
        running = {
            entity["unique_id"]
            for entity in snapshot["entities"]
            if entity["platform"] == "automation" and entity["state"] in ("on", "off")
        }
        made = snapshot["automations"].get(row.key, [])
        if not made:
            problems.append(f"{row.name}: the generator made no automation")
        problems += [
            f"{row.name}: Home Assistant does not run the automation {name}"
            for name in made
            if name not in running
        ]
    elif row.key == "plan":
        if PLAN_FLOOR not in snapshot["plan"]:
            problems.append(f"{row.name}: the floor plan's dashboard lacks its floor")
    else:
        problems.append(f"{row.name}: options.py knows no way to tell that it is in effect")
    return problems


def judge(
    snapshot: Snapshot, status: str, before: Snapshot | None = None, *, restored: bool = False
) -> list[str]:
    """Every problem of the home with options, empty when there is none."""
    problems = []
    for row in integrations.ROWS:
        problems += loaded(row, snapshot)
        # ``cave status`` has a line for the rows that say what stays without their file.
        line = rf"^{re.escape(row.name)}: +applied, no changes since"
        if row.stay is not None and not re.search(line, status, re.MULTILINE):
            problems.append(f"{row.name}: cave status does not say: applied, no changes since")
        if row.component is None:
            continue
        now = mark(row.key, snapshot)
        if restored and row.key == "garage":
            # cave backup leaves this file out, and without it the switch is off (13.4).
            if now is True:
                problems.append(f"{row.name}: arrival opening is still on after a restore")
        elif now in NOTHING:
            problems.append(f"{row.name}: the store has no mark")
        elif before is not None and now != mark(row.key, before):
            problems.append(
                f"{row.name}: the store's mark was {mark(row.key, before)!r} and is {now!r}"
            )
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="options.py")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("files")
    changed = commands.add_parser("changed")
    changed.add_argument("before", type=Path)
    changed.add_argument("snapshot", type=Path)
    judged = commands.add_parser("judge")
    judged.add_argument("snapshot", type=Path)
    judged.add_argument("status", type=Path)
    judged.add_argument("--before", type=Path)
    judged.add_argument("--restored", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "files":
        for row in integrations.ROWS:
            sys.stdout.write(f"{row.name}\n")
        return 0
    if args.command == "changed":
        before, now = (json.loads(path.read_text()) for path in (args.before, args.snapshot))
        return 0 if mark("costs", now) not in (mark("costs", before), *NOTHING) else 1
    before = None if args.before is None else json.loads(args.before.read_text())
    problems = judge(
        json.loads(args.snapshot.read_text()),
        args.status.read_text(),
        before,
        restored=args.restored,
    )
    count = f"{len(integrations.ROWS)} optional files, {len(problems)} problem(s)"
    sys.stdout.write("".join(f"{line}\n" for line in [*problems, count]))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
