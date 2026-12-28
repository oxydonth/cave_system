"""The rehearsal's one verdict, over the machines it ran on (docs/operations.md, its rehearsal).

server-rehearsal.yml runs the parts on three machines side by side, each a job of its own: `updates`
the updates and restores, `button` the Install button and the repair, `watch` the watch; the setup
parts (SETUP_PARTS in lib.sh) on every one. The job named `server rehearsal` runs this over their
results. It passes only when

- the job `scope` and every machine's job succeeded; the watch's may have been skipped instead, but
  only for a reason `scope` gave and that holds: the input `parts` leaves the watch out, or a pull
  request changes nothing it tests (scope.py);
- every part of PARTS_IN_ORDER in lib.sh passed: a setup part on every machine that ran, any other
  on exactly one. A part of ON_DEMAND_PARTS may have been skipped instead, unless the run asked
  for it (the event ``schedule``, ``REHEARSAL_OLDER`` "true", or the input ``parts`` naming such a
  part). So a part that no job runs, or
  that two run, fails the run, also when every job is green. A part after the last one the input
  `parts` names may be missing.

    NEEDS='{"scope": ..., "updates": ..., ...}' python3 tests/server/verdict.py

``NEEDS`` is the workflow's ``toJSON(needs)``, with the output ``skip`` of ``scope`` and the output
``parts`` of each machine (summary.sh: "runner=PASS machine=PASS ..."); ``REHEARSAL_PARTS`` the
input, ``REHEARSAL_OLDER`` whether the run asked for the parts on demand and ``EVENT`` the event's
name. Writes a table into the job summary and the log. Standard
library only: the runner's own Python runs it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LIB = Path(__file__).resolve().parent / "lib.sh"
SCOPE = "scope"
MACHINES = ("updates", "button", "watch")
WATCH = "watch"
"""Both the part that a run may skip and the job of its machine."""
NOT_ASKED = "only the weekly run and a run on demand with older=true run it"


def parts_named(variable: str, lib: Path = LIB) -> list[str]:
    """The parts a variable of lib.sh lists."""
    [names] = re.findall(rf'^{variable}="([^"]*)"$', lib.read_text(encoding="utf-8"), re.M)
    return str(names).split()


def selected(part: str, wanted: str, order: Sequence[str]) -> bool:
    """Whether the input ``parts`` ("all", or the last part to run) includes the part, as
    ``selected`` in lib.sh decides it: a name that is no part leaves nothing out."""
    return wanted not in order or order.index(part) <= order.index(wanted)


@dataclass
class Verdict:
    """What is wrong (nothing, when the run is good), and a line per part for the summary."""

    problems: list[str]
    rows: list[tuple[str, str]]
    skipped: str  # why the watch did not run, or nothing
    not_asked: list[str]  # the parts on demand that the run did not ask for


def judge(
    needs: Mapping[str, Mapping[str, Any]],
    wanted: str,
    event: str,
    order: Sequence[str],
    setup: Sequence[str],
    on_demand: Sequence[str] = (),
    older: bool = False,
) -> Verdict:
    asked = older or event == "schedule" or wanted in on_demand
    not_asked: list[str] = []
    problems: list[str] = []
    results = {job: str(needs.get(job, {}).get("result", "missing")) for job in (SCOPE, *MACHINES)}
    reason = str(needs.get(SCOPE, {}).get("outputs", {}).get("skip", ""))
    left_out = not selected(WATCH, wanted, order)
    if reason and not left_out and event != "pull_request":
        problems.append(f"the watch was skipped on the event {event}, which always runs it")
        reason = ""
    for job, result in results.items():
        may_be_skipped = job == WATCH and bool(reason)
        if result != ("skipped" if may_be_skipped else "success"):
            problems.append(f"the job {job}: {result}")

    outcomes: dict[str, dict[str, str]] = {}
    for machine in MACHINES:
        if results[machine] == "skipped":
            continue
        said = str(needs.get(machine, {}).get("outputs", {}).get("parts", ""))
        outcomes[machine] = dict(entry.split("=", 1) for entry in said.split())
        for part in sorted(outcomes[machine].keys() - set(order)):
            problems.append(f"{part} on the machine {machine} is no part that lib.sh lists")

    rows: list[tuple[str, str]] = []
    for part in order:
        on = {machine: said[part] for machine, said in outcomes.items() if part in said}
        shown = ", ".join(f"{outcome} ({machine})" for machine, outcome in on.items())
        if not selected(part, wanted, order):
            rows.append((part, "left out by the input"))
            continue
        if part == WATCH and reason and not on:
            rows.append((part, "skipped"))
            continue
        if part in on_demand and not asked and list(on.values()) == ["SKIPPED"]:
            rows.append((part, "skipped"))
            not_asked.append(part)
            continue
        rows.append((part, shown or "ran in no job"))
        expected = set(outcomes) if part in setup else set(on)
        if not on:
            problems.append(f"the part {part} ran in no job")
        elif part not in setup and len(on) > 1:
            problems.append(f"the part {part} ran on more than one machine: {', '.join(on)}")
        for machine in sorted(expected - set(on)):
            problems.append(f"the setup part {part} did not run on the machine {machine}")
        problems += [
            f"the part {part} on the machine {machine}: {outcome}"
            for machine, outcome in on.items()
            if outcome != "PASS"
        ]
    return Verdict(problems, rows, reason, not_asked)


def render(verdict: Verdict) -> str:
    """The summary, as Markdown."""
    skipped = [("watch", verdict.skipped)] if verdict.skipped else []
    skipped += [(part, NOT_ASKED) for part in verdict.not_asked]
    if verdict.problems:
        title = "FAILED"
    else:
        names = ", ".join(part for part, _ in skipped)
        title = "passed" + (f" (skipped: {names})" if names else "")
    lines = [f"## Server rehearsal: {title}", "", "| Part | Outcome (machine) |", "|---|---|"]
    lines += [f"| {part} | {outcome} |" for part, outcome in verdict.rows]
    if skipped:
        lines += ["", "### Skipped", ""]
        lines += [f"- {part}: {reason}" for part, reason in skipped]
    if verdict.problems:
        lines += ["", "### Failed", ""]
        lines += [f"- {problem}" for problem in verdict.problems]
    lines += ["", "Each machine's own summary has its steps, checks and times."]
    return "\n".join(lines) + "\n"


def main() -> int:
    verdict = judge(
        json.loads(os.environ["NEEDS"]),
        os.environ.get("REHEARSAL_PARTS") or "all",
        os.environ["EVENT"],
        parts_named("PARTS_IN_ORDER"),
        parts_named("SETUP_PARTS"),
        parts_named("ON_DEMAND_PARTS"),
        os.environ.get("REHEARSAL_OLDER") == "true",
    )
    text = render(verdict)
    sys.stdout.write(text)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(text)
    return 1 if verdict.problems else 0


if __name__ == "__main__":
    sys.exit(main())
