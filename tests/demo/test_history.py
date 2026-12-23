"""The invented book of days and list of runs that ``cave demo`` writes (work package 84) are what
the integrations read, about the rooms and machines of the demo home."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import yaml

from cave_ops.commands.demo import DEMO_HISTORY_DAYS, demo_book, demo_runs
from custom_components.cave_heating.book import RoomDay
from custom_components.cave_laundry.runs import Runs

DEMO = Path(__file__).resolve().parents[2] / "sim" / "demo"
TODAY = date(2027, 3, 10)


def ids(file: str, key: str) -> set[str]:
    return {entry["id"] for entry in yaml.safe_load((DEMO / file).read_text("utf-8"))[key]}


def test_the_book_covers_the_months_before_today_for_the_demos_rooms() -> None:
    book = demo_book(TODAY)

    days = sorted(book["days"])
    assert days[0] == (TODAY - timedelta(days=DEMO_HISTORY_DAYS)).isoformat()
    assert days[-1] == (TODAY - timedelta(days=1)).isoformat()
    assert len(days) == DEMO_HISTORY_DAYS
    assert set(book["rooms"]) == ids("heating.yaml", "rooms")
    for entry in book["days"].values():
        assert set(entry["rooms"]) == set(book["rooms"])
        for line in entry["rooms"].values():
            assert RoomDay.read(line).line() == line


def test_the_runs_are_of_the_demos_machines_and_readable() -> None:
    stored = demo_runs(TODAY)

    runs = Runs(Runs.read_since(stored))
    for line in stored["runs"]:
        runs.keep(line)

    assert {run.machine for run in runs.runs()} == ids("laundry.yaml", "machines")
    assert runs.since < (TODAY - timedelta(days=60)).isoformat()
