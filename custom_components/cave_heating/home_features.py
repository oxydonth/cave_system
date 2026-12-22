"""The features of the whole home that implement :class:`features.Feature` (work package 57).

Each holds what ``runtime.py`` once held for it. ``runtime.py`` lists them in
``HeatingRuntime._features``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from .features import Feature
from .logic import AwayTracker, PresenceReadings, restored_start, someone_home
from .schema import Timing
from .values import moment

if TYPE_CHECKING:
    from .runtime import HeatingRuntime
    from .schema import HeatingConfig


class PresenceFeature(Feature[None]):
    """Who is at home (concept section 5.5): the readings of the presence entities and since
    when nobody is home. It always exists; its two keys are in the state file's ``home``.

    The controller tells it of each change of a presence entity, as it does for the other states
    it listens to.
    """

    name = "the presence"
    home_keys = ("nobody_home_since", "presence")
    host: HeatingRuntime

    def __init__(self, host: HeatingRuntime, home: Mapping[str, Any]) -> None:
        """``home`` is the state file's ``home`` as it was at the start."""
        super().__init__(host)
        now = dt_util.utcnow()
        self.away = AwayTracker(host.config.away_delay)
        # Restored, so that a restart neither restarts the away delay nor, while the trackers
        # are still loading, counts the home as occupied (concept section 5.5, start-up).
        # One stored by a clock that was ahead starts now (issue #169).
        nobody_since = moment(home.get("nobody_home_since"))
        self.away.nobody_home_since = (
            None
            if nobody_since is None
            else restored_start(nobody_since, now, "since when nobody is home")
        )
        grace = Timing().presence_unavailable_grace
        self.readings = host.restored_part(
            "the presence",
            lambda: PresenceReadings(grace),
            lambda presence: presence.restore(home.get("presence"), now),
        )

    def configure(self, config: HeatingConfig, now: datetime) -> None:
        self.away.delay = config.away_delay
        self.readings.grace = config.timing.presence_unavailable_grace

    def read_home(self, now: datetime) -> None:
        self.away.update(
            someone_home(
                self.readings.effective(entity_id, now) for entity_id in self.host.config.presence
            ),
            now,
        )

    def next_moments(self, now: datetime) -> Iterable[datetime | None]:
        return [self.away.next_deadline(now), self.readings.next_deadline(now)]

    def store_home(self) -> Mapping[str, Any]:
        since = self.away.nobody_home_since
        return {
            "nobody_home_since": since.isoformat() if since else None,
            "presence": self.host.part("the presence", self.readings.to_dict, "home", "presence"),
        }
