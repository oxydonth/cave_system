"""The runs that ended: rule Y6 of work package 84 (concept section 17.3).

Pure logic without Home Assistant, as ``logic.py``. A run is one line: the machine's id, the moment
it finished (whole seconds since the Unix epoch, which gives its local day and tells it from
every other run of the machine), its minutes, its kWh and its euros, each of the last two empty
where it is not known. No run is ever removed.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Run:
    """One run that ended, done or stopped."""

    machine: str
    finished: int
    minutes: int
    kwh: float | None
    euros: float | None

    @property
    def key(self) -> tuple[str, int]:
        """What tells a run from every other."""
        return self.machine, self.finished

    def line(self) -> str:
        """The run as stored."""
        kwh = "" if self.kwh is None else f"{self.kwh:.3f}"
        euros = "" if self.euros is None else f"{self.euros:.2f}"
        return f"{self.machine},{self.finished},{self.minutes},{kwh},{euros}"

    @classmethod
    def read(cls, line: object) -> Run:
        """A line as written. Raises ``ValueError`` for what cannot be read."""
        if not isinstance(line, str):
            raise ValueError("a run is not a line")
        machine, finished, minutes, kwh, euros = line.split(",")[:5]
        run = cls(machine, int(finished), int(minutes), _amount(kwh), _amount(euros))
        if not machine or run.finished < 0 or run.minutes < 0:
            raise ValueError("a run without its machine, its end or its length")
        return run


def _amount(text: str) -> float | None:
    if not text:
        return None
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("an amount is not a number")
    return value


class Runs:
    """The list of runs, in the order they were recorded, and the day the list began."""

    def __init__(self, since: str) -> None:
        """An empty list that begins on the local day ``since``."""
        self.since = since
        self.lines: list[str] = []
        self._keys: set[tuple[str, int]] = set()

    def add(self, run: Run) -> bool:
        """Record a run unless it is in the list already. Whether it was added."""
        if run.key in self._keys:
            return False
        self._keys.add(run.key)
        self.lines.append(run.line())
        return True

    def keep(self, line: object) -> None:
        """Take a stored line, unchanged. Raises ``ValueError`` for what cannot be read."""
        run = Run.read(line)
        self._keys.add(run.key)
        self.lines.append(str(line))

    def runs(self) -> list[Run]:
        """Every run."""
        return [Run.read(line) for line in self.lines]

    def to_dict(self) -> dict[str, object]:
        """As stored."""
        return {"since": self.since, "runs": list(self.lines)}

    @staticmethod
    def read_since(data: object) -> str:
        """The day the stored list began. Raises ``ValueError`` for what cannot be read."""
        if not isinstance(data, Mapping):
            raise ValueError("the list of runs is not a mapping")
        since = str(data["since"])
        date.fromisoformat(since)
        return since
