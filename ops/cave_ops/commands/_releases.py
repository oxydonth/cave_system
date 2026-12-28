"""Release tags ``vYYYY.MM.DD.N``: parsing, ordering, and planning the next one.

Used by ``update`` and ``status`` to compare releases, and by the pipeline's release job
(``.github/workflows/release.yml``), which runs

    PYTHONPATH=ops python3 -m cave_ops.commands._releases plan --head SHA --date YYYY-MM-DD

in a full clone and appends the printed ``tag=`` and ``reason=`` lines to ``$GITHUB_OUTPUT``. An
empty ``tag`` means: create nothing. The decision is ``plan_release``; the rest only asks Git.

The date in a tag orders the releases, so a tag dated ahead would stand above every release made
until that day. ``newest`` and ``split_ahead`` therefore leave out one dated more than a day
ahead of the clock, and the release job stops, naming it, while there is one.
"""

from __future__ import annotations

import argparse
import datetime
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

TAG_PATTERN = "v*"
_TAG = re.compile(r"^v(\d{4})\.(\d{2})\.(\d{2})\.([1-9]\d{0,8})$")


@dataclass(frozen=True, order=True)
class Version:
    """A release, ordered by date and then by its number on that day."""

    year: int
    month: int
    day: int
    number: int

    @property
    def tag(self) -> str:
        return f"v{self.year:04d}.{self.month:02d}.{self.day:02d}.{self.number}"

    def __str__(self) -> str:
        return self.tag


def parse_tag(name: str) -> Version | None:
    """The version of a release tag, or ``None`` for any other tag."""
    match = _TAG.fullmatch(name.strip())
    if match is None:
        return None
    year, month, day, number = (int(part) for part in match.groups())
    try:
        datetime.date(year, month, day)
    except ValueError:
        return None
    return Version(year, month, day, number)


def releases(names: Iterable[str]) -> list[Version]:
    """The release tags among ``names``, oldest first."""
    return sorted(version for version in map(parse_tag, names) if version is not None)


def day(now: float) -> datetime.date:
    """The day of ``now`` (seconds since the epoch) in UTC, as the tags are dated."""
    return datetime.datetime.fromtimestamp(now, datetime.UTC).date()


def dated_ahead(version: Version, today: datetime.date) -> bool:
    """Whether ``version`` is dated more than a day ahead of ``today``. One day is allowed: the
    clocks of the pipeline and of a server may stand on two sides of midnight."""
    dated = datetime.date(version.year, version.month, version.day)
    return (dated - today).days > 1


def split_ahead(names: Iterable[str], today: datetime.date) -> tuple[list[Version], list[Version]]:
    """The release tags among ``names``, oldest first, and apart from them those dated ahead
    (``dated_ahead``), which no server installs or compares with."""
    found = releases(names)
    return (
        [version for version in found if not dated_ahead(version, today)],
        [version for version in found if dated_ahead(version, today)],
    )


def newest(names: Iterable[str], today: datetime.date) -> Version | None:
    """The newest release among ``names`` that is not dated ahead of ``today``."""
    found, _ahead = split_ahead(names, today)
    return found[-1] if found else None


STEPS_FILE = "ops/update-steps.txt"
"""The releases that an update must not jump over, in each release from the first that has it."""


def steps(text: str) -> list[Version]:
    """The releases that ``STEPS_FILE`` names, oldest first: the first word of each line. A line
    that begins with anything else says nothing here and holds nothing back: what jumps over a
    step because of it is still checked before the switch and rolled back after it, while a server
    that installed nothing would have no way on by itself."""
    return releases(line.split(" ", 1)[0] for line in text.splitlines())


def reachable(
    newer: Sequence[Version], installed: Version | None, listed: Iterable[Version]
) -> list[Version]:
    """Those of ``newer`` (newest first) that an update may install without jumping over a release
    of ``listed``: all of them, or up to the oldest that is not passed yet. The oldest release
    after it takes its place when it is not among ``newer`` (withdrawn, or its tag is dated
    ahead)."""
    for step in sorted(listed):
        if installed is not None and step <= installed:
            continue
        behind = [version for version in newer if version >= step]
        if behind:
            return [version for version in newer if version <= behind[-1]]
    return list(newer)


OVER_UNHEALTHY = "unhealthy"
"""``failed[tag]["over"]``: the release failed while the installed one was not healthy either, which
says little about it."""


def installable(
    newer: Sequence[Version], failed: Mapping[str, Mapping[str, str]], *, force: bool = False
) -> Version | None:
    """The release an update installs of ``newer`` (the releases on main newer than the installed
    one, newest first, as far as ``reachable`` lets it go): the newest that has not failed, which
    skips one that failed but still installs a release between it and the installed one; with
    ``force`` the newest. ``None`` when there is none. A release that failed over one that is not
    healthy (``OVER_UNHEALTHY``) ends the search: the ones before it would be tried night after
    night on a stack that needs a repair, each with a stop, so only a release newer than it is. The
    one rule of ``cave update``, of a request to install and of the release file (``failed`` is the
    record's, by tag)."""
    if force:
        return newer[0] if newer else None
    for version in newer:
        if version.tag not in failed:
            return version
        if failed[version.tag].get("over") == OVER_UNHEALTHY:
            return None
    return None


def next_tag(existing: Iterable[str], today: datetime.date) -> str:
    """The tag of the next release made on ``today``: ``.1``, or one more than the day's highest."""
    numbers = [
        v.number
        for v in releases(existing)
        if (v.year, v.month, v.day) == (today.year, today.month, today.day)
    ]
    return Version(today.year, today.month, today.day, max(numbers, default=0) + 1).tag


class DatedAhead(Exception):
    """There are release tags dated ahead: nothing is released until they are gone."""


@dataclass(frozen=True)
class ReleasePlan:
    """What the release job does: create ``tag``, or nothing (``tag`` is ``None``) and why."""

    tag: str | None
    reason: str


def plan_release(
    head: str,
    tags: Mapping[str, str],
    today: datetime.date,
    contains: Callable[[str, str], bool],
) -> ReleasePlan:
    """Decide the release for commit ``head``.

    ``tags`` maps every tag name to the commit it points at. ``contains(newer, older)`` says
    whether commit ``newer`` has ``older`` in its history. Nothing is released when ``head``
    already has a release tag, or when the newest release already contains ``head`` (a later
    commit's run finished first; releasing ``head`` then would give older code a newer tag).
    Raises ``DatedAhead`` while there is a tag dated more than a day ahead of ``today``: every
    release would be made below it.
    """
    _good, ahead = split_ahead(tags, today)
    if ahead:
        one = len(ahead) == 1
        raise DatedAhead(
            f"{'the release tag' if one else 'the release tags'} "
            f"{', '.join(version.tag for version in ahead)} {'is' if one else 'are'} dated more "
            f"than a day ahead of today, {today}. No release is made while there is such a tag: "
            "the date in a tag orders the releases. Delete the tag and its release "
            '(docs/operations.md, "Withdrawing a bad release"), then run this job again.'
        )
    versions = {v: commit for name, commit in tags.items() if (v := parse_tag(name)) is not None}
    released = sorted(v for v, commit in versions.items() if commit == head)
    if released:
        return ReleasePlan(None, f"{head} is already released as {released[-1]}")
    if versions:
        latest = max(versions)
        if contains(versions[latest], head):
            return ReleasePlan(None, f"{head} is already part of the newer release {latest}")
    tag = next_tag(tags, today)
    return ReleasePlan(tag, f"{head} becomes {tag}")


# ---------------------------------------------------------------------------- command line (CI)
def _git(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    # Only in the pipeline (release.yml): git from the runner's PATH, the arguments a list built
    # here from constants, commit ids and tag names, never a shell.
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)  # noqa: S603, S607


def _tag_commits() -> dict[str, str]:
    """Every tag with the commit it points at, peeling annotated tags."""
    done = _git(
        ["tag", "--list", TAG_PATTERN, "--format=%(refname:short) %(objectname) %(*objectname)"]
    )
    if done.returncode != 0:
        raise SystemExit(f"git tag failed: {done.stderr.strip()}")
    commits: dict[str, str] = {}
    for line in done.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            commits[parts[0]] = parts[2] if len(parts) == 3 else parts[1]
    return commits


def _contains(newer: str, older: str) -> bool:
    return _git(["merge-base", "--is-ancestor", older, newer]).returncode == 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m cave_ops.commands._releases")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="print the tag the release job creates, if any")
    plan.add_argument("--head", required=True, help="the commit to release")
    plan.add_argument("--date", required=True, help="today, YYYY-MM-DD (UTC)")
    args = parser.parse_args(argv)

    head = _git(["rev-parse", "--verify", f"{args.head}^{{commit}}"])
    if head.returncode != 0:
        raise SystemExit(f"unknown commit {args.head}: {head.stderr.strip()}")
    try:
        result = plan_release(
            head.stdout.strip(),
            _tag_commits(),
            datetime.date.fromisoformat(args.date),
            _contains,
        )
    except DatedAhead as error:
        # As GitHub's annotation, so that the run's page shows it, not only the step's log.
        raise SystemExit(f"::error title=Nothing is released::{error}") from error
    sys.stdout.write(f"tag={result.tag or ''}\nreason={result.reason}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
