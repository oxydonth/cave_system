"""How far an update is, for the bar in Home Assistant (concept section 4.6, ``run.progress``).

A run says at each of its steps where the bar stands, where it stands when the step is done, and
how long the step usually takes; ``cave_update`` moves the bar between the two. The step's part of
the bar is its part of the time that is still ahead, so nothing has to be known about the whole
run at its start, no step takes the bar back, and a step that is left out costs no jump at the
end. Only a way back does: it says no progress, and the bar shows its stage.

The seconds are what the home's server took from 27 to 30 December 2026 (its journal), rounded.
They need not be right: only their proportions show, and on a slower machine every step is slower.
Nothing is decided on them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

FETCH = 5.0
"""The fetch of the tags and the choice."""
EXPORT = 5.0
"""The look at the running stack and the export of the release."""
PULL = 150.0
"""The pull when an image is not on the server yet: Home Assistant's is most of it."""
PULL_NOTHING = 3.0
"""The pull that only finds every image there."""
CONFIG = 45.0
"""Home Assistant's check of the configuration, with the copy it runs on."""
HEATING = 20.0
"""The heating's validator."""
INTEGRATION = 12.0
"""The validator of a file that an integration reads."""
GENERATOR = 3.0
"""The validator of a file that only the dashboard generator reads."""
SWITCH = 20.0
"""Stopping Home Assistant, the snapshot, the checkout and the start."""
HEALTHY = 95.0
"""Waiting until Home Assistant is healthy again."""
WITHOUT_RESTART = 2.0
"""Each of the last two when Home Assistant keeps running."""


@dataclass(frozen=True)
class Span:
    """One step's part of the bar, in percent, and how long the step usually takes."""

    start: float
    end: float
    since: float
    seconds: float

    def as_json(self, iso: str) -> dict[str, Any]:
        """The value of ``run.progress``; ``iso`` is ``since`` as the file writes times."""
        return {
            "from": round(self.start, 1),
            "to": round(self.end, 1),
            "since": iso,
            "seconds": round(self.seconds),
        }


def step(before: Span | None, seconds: float, left: float, now: float) -> Span:
    """The part of a step that begins ``now`` and usually takes ``seconds``, with ``left`` seconds
    of other steps after it: it begins where the step ``before`` it ends."""
    start = before.end if before is not None else 0.0
    return Span(start, start + (100.0 - start) * seconds / (seconds + left), now, seconds)


def validator(component: str | None) -> float:
    """The validator of an optional file (``integrations.Integration.component``)."""
    return GENERATOR if component is None else INTEGRATION


def validators(components: Iterable[str | None]) -> float:
    return sum(validator(component) for component in components)


def switching(restarts: bool) -> tuple[float, float]:
    """The switch and the wait for healthy, by whether Home Assistant is restarted."""
    return (SWITCH, HEALTHY) if restarts else (WITHOUT_RESTART, WITHOUT_RESTART)
