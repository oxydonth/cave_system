"""Thermostat link losses (work package 49, concept section 5.2), without Home Assistant.

A FRITZ! thermostat talks DECT to the FRITZ!Box, and Home Assistant marks it ``unavailable``
while the box reports it not connected. This counts how often each thermostat a room drives loses
its link, so that the owner can see whether one keeps dropping and needs a repeater.

- **A loss** starts when the thermostat goes from available to ``unavailable`` while Home
  Assistant runs and the thermostat's integration is loaded (``link_watch.py`` decides that and
  calls ``went_down``), and ends when it is available again. It counts once it has lasted
  ``MIN_LENGTH``, while it lasts too; a shorter one is forgotten. ``MIN_LENGTH`` is longer than
  one poll of FRITZ!SmartHome (30 seconds), so that a thermostat missing from a single poll is no
  loss. Being unavailable for any other reason, at a start, while the integration is not loaded,
  or without a state at all (a disabled or missing entity), is noted with ``unavailable`` and is
  never a loss.
- **The hub's losses.** The losses of one group (the same config entry, such as one FRITZ!Box)
  form clusters: a drop within ``TOGETHER`` of the previous drop of the cluster belongs to it, so
  a cluster can grow for as long as the drops keep coming. A second drop of a thermostat already
  in the cluster belongs to it but does not extend it, so that one thermostat that keeps dropping
  cannot hold the decision up. When the cluster holds at least two thermostats and every other
  thermostat of the group was down already at its first drop (an empty battery, an own loss that
  lasts, or no state), the box or the way to it failed, not the thermostats' radio: each loss of
  the cluster is the hub's. This is decided ``TOGETHER`` after the cluster's last drop, when no
  thermostat can still join it, for all its losses at once, and kept from then on. A thermostat
  alone in its group, or without one, has no hub losses: nothing could tell them apart. A loss
  that starts as the thermostat's integration stops (``link_watch.py``) is the hub's at once.
- **Across a restart** a loss that has not ended stays open, kept with the rest in the storage of
  ``link_watch.py``, and ends when the thermostat is seen available again: it counts once, with
  the time Home Assistant was stopped in its length.
- **What is shown** per thermostat: the thermostat's own losses that started in the last 7 and 30
  days, the hub's in the last 7, the minutes of its own losses of the last 7 days that have ended,
  and its last own loss's start and minutes (none while it lasts). Losses older than 30 days are
  forgotten, except one that still lasts.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

# Shorter is no loss: more than one FRITZ!SmartHome poll (30 seconds), so that a thermostat seen
# unavailable at a single poll does not count by the chance of where the polls fall.
MIN_LENGTH: Final = timedelta(seconds=45)
TOGETHER: Final = timedelta(minutes=1)  # a drop this close to a cluster's previous one joins it
WEEK: Final = timedelta(days=7)
MONTH: Final = timedelta(days=30)
# A loss too short to count is kept this long after its start, and in any case until its own
# cluster is decided. A later cluster needs it only while it lasts (``_was_down``): one that began
# before it ended and is decided within this time still sees its thermostat as down; one decided
# later (after a long chain of drops) no longer does, and takes that thermostat as up.
KEEP_SHORT: Final = 2 * TOGETHER


@dataclass(slots=True)
class Loss:
    """One thermostat's loss of its link."""

    entity_id: str
    start: datetime
    end: datetime | None = None  # None while it lasts
    hub: bool | None = None  # None until its cluster is decided

    def counts(self, now: datetime) -> bool:
        """Decided, and at least ``MIN_LENGTH`` long, or lasting that long by ``now``."""
        end = self.end if self.end is not None else now
        return self.hub is not None and end - self.start >= MIN_LENGTH

    def to_dict(self) -> dict[str, Any]:
        """For the storage."""
        return {
            "entity_id": self.entity_id,
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end is not None else None,
            "hub": self.hub,
        }


@dataclass(slots=True)
class _Cluster:
    """Losses of one group that dropped together; see the module's description."""

    losses: list[Loss]
    entities: set[str]
    last: datetime  # the drop that last extended it


@dataclass(frozen=True, slots=True)
class Figures:
    """What a thermostat's, or a room's, losses add up to."""

    losses_7_days: int = 0
    losses_30_days: int = 0
    hub_losses: int = 0  # in the last 7 days
    minutes_7_days: float = 0.0  # of the own losses of the last 7 days that have ended
    last_start: datetime | None = None
    last_minutes: float | None = None  # None while the last loss lasts, or without one

    def attributes(self) -> dict[str, Any]:
        """As the sensor's attributes show them."""
        return {
            "losses_7_days": self.losses_7_days,
            "losses_30_days": self.losses_30_days,
            "hub_losses": self.hub_losses,
            "minutes_7_days": self.minutes_7_days,
            "last_start": self.last_start.isoformat() if self.last_start else None,
            "last_minutes": self.last_minutes,
        }


def combined(figures: Iterable[Figures]) -> Figures:
    """A room's figures: the sums of its thermostats', and the latest of their last losses."""
    items = list(figures)
    last = max(
        (item for item in items if item.last_start is not None),
        key=lambda item: item.last_start or datetime.min,
        default=None,
    )
    return Figures(
        losses_7_days=sum(item.losses_7_days for item in items),
        losses_30_days=sum(item.losses_30_days for item in items),
        hub_losses=sum(item.hub_losses for item in items),
        minutes_7_days=round(sum(item.minutes_7_days for item in items), 1),
        last_start=last.last_start if last is not None else None,
        last_minutes=last.last_minutes if last is not None else None,
    )


def _minutes(length: timedelta) -> float:
    return round(length.total_seconds() / 60, 1)


def _datetime(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


class LinkLog:
    """Every watched thermostat's losses of the last 30 days, and the one that lasts."""

    def __init__(self, losses: Iterable[Loss] = ()) -> None:
        """Start with the losses kept from before."""
        self.losses: list[Loss] = sorted(losses, key=lambda loss: loss.start)
        # Thermostat -> its group (its config entry), None for one without.
        self.groups: dict[str, str | None] = {}
        # Thermostats seen unavailable without a loss, and since when.
        self._down: dict[str, datetime] = {}

    # --- Kept across restarts ---------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """For the storage."""
        return {"losses": [loss.to_dict() for loss in self.losses]}

    @classmethod
    def from_dict(cls, data: object) -> LinkLog:
        """What ``to_dict`` wrote; anything it cannot read is left out."""
        raw = data.get("losses") if isinstance(data, Mapping) else None
        losses: list[Loss] = []
        for item in raw if isinstance(raw, list) else ():
            if not isinstance(item, Mapping):
                continue
            entity_id = item.get("entity_id")
            start = _datetime(item.get("start"))
            end = _datetime(item.get("end"))
            hub = item.get("hub")
            if not isinstance(entity_id, str) or start is None:
                continue
            if item.get("end") is not None and (end is None or end < start):
                continue
            losses.append(Loss(entity_id, start, end, hub if isinstance(hub, bool) else None))
        return cls(losses)

    # --- What is watched --------------------------------------------------------------------

    def configure(self, groups: Mapping[str, str | None]) -> bool:
        """Watch these thermostats, in these groups; forget the losses of any other.

        Returns whether a loss was forgotten.
        """
        self.groups = dict(groups)
        self._down = {entity: since for entity, since in self._down.items() if entity in groups}
        kept = [loss for loss in self.losses if loss.entity_id in groups]
        changed = len(kept) != len(self.losses)
        self.losses = kept
        return changed

    def _open(self, entity_id: str) -> Loss | None:
        for loss in self.losses:
            if loss.entity_id == entity_id and loss.end is None:
                return loss
        return None

    # --- What the thermostats do ------------------------------------------------------------

    def went_down(self, entity_id: str, now: datetime, *, hub: bool | None = None) -> bool:
        """The thermostat went from available to unavailable while losses are counted.

        ``hub`` True: the hub's for certain (its integration stopped), not decided later.
        """
        if entity_id not in self.groups or self._open(entity_id) is not None:
            return False
        self._down.pop(entity_id, None)
        self.losses.append(Loss(entity_id, now, hub=hub))
        return True

    def unavailable(self, entity_id: str, now: datetime) -> None:
        """The thermostat is unavailable, and that is no loss (at a start, say)."""
        if entity_id in self.groups and self._open(entity_id) is None:
            self._down.setdefault(entity_id, now)

    def available(self, entity_id: str, now: datetime) -> bool:
        """The thermostat is available: a loss that lasted ends now."""
        self._down.pop(entity_id, None)
        loss = self._open(entity_id)
        if loss is None:
            return False
        loss.end = max(now, loss.start)
        return True

    # --- Deciding and forgetting ------------------------------------------------------------

    def _was_down(self, entity_id: str, at: datetime) -> bool:
        since = self._down.get(entity_id)
        if since is not None and since <= at:
            return True
        return any(
            loss.entity_id == entity_id and loss.start <= at and (loss.end is None or loss.end > at)
            for loss in self.losses
        )

    def _clusters(self) -> list[_Cluster]:
        """Every group's losses in clusters; a thermostat without a group forms its own."""
        by_group: dict[str, list[Loss]] = {}
        for loss in self.losses:
            group = self.groups.get(loss.entity_id)
            key = group if group is not None else f"entity:{loss.entity_id}"
            by_group.setdefault(key, []).append(loss)
        clusters: list[_Cluster] = []
        for losses in by_group.values():
            current: _Cluster | None = None
            for loss in sorted(losses, key=lambda item: item.start):
                if current is not None and loss.start - current.last <= TOGETHER:
                    current.losses.append(loss)
                    if loss.entity_id not in current.entities:
                        current.entities.add(loss.entity_id)
                        current.last = loss.start
                else:
                    current = _Cluster([loss], {loss.entity_id}, loss.start)
                    clusters.append(current)
        return clusters

    def _is_hub(self, cluster: _Cluster) -> bool:
        """At least two thermostats dropped, and every other one of their group was down
        already at the cluster's first drop."""
        group = self.groups.get(cluster.losses[0].entity_id)
        if group is None or len(cluster.entities) < 2:
            return False
        first = cluster.losses[0].start
        return all(
            self._was_down(entity, first)
            for entity, other_group in self.groups.items()
            if other_group == group and entity not in cluster.entities
        )

    def step(self, now: datetime) -> bool:
        """Decide what is due and forget what is too old; returns whether anything changed."""
        changed = False
        for cluster in self._clusters():
            undecided = [loss for loss in cluster.losses if loss.hub is None]
            if not undecided or cluster.last + TOGETHER > now:
                continue
            hub = self._is_hub(cluster)
            for loss in undecided:
                loss.hub = hub
            changed = True
        kept = [loss for loss in self.losses if not self._forgotten(loss, now)]
        if len(kept) != len(self.losses):
            self.losses = kept
            changed = True
        return changed

    @staticmethod
    def _forgotten(loss: Loss, now: datetime) -> bool:
        if loss.end is None or loss.hub is None:
            return False
        if loss.start <= now - MONTH:
            return True
        return not loss.counts(now) and loss.start + KEEP_SHORT <= now

    def next_moment(self, now: datetime) -> datetime | None:
        """When ``step`` next has something to do, or what is shown next changes."""
        moments = [
            cluster.last + TOGETHER
            for cluster in self._clusters()
            if any(loss.hub is None for loss in cluster.losses)
        ]
        for loss in self.losses:
            if loss.hub is None:
                continue
            if loss.end is None or loss.end - loss.start >= MIN_LENGTH:
                moments.extend((loss.start + MIN_LENGTH, loss.start + WEEK, loss.start + MONTH))
            else:
                moments.append(loss.start + KEEP_SHORT)
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    # --- What is shown ----------------------------------------------------------------------

    def figures(self, entity_id: str, now: datetime) -> Figures:
        """The thermostat's figures at ``now``."""
        counted = [loss for loss in self.losses if loss.entity_id == entity_id and loss.counts(now)]
        own = [loss for loss in counted if not loss.hub]
        week = [loss for loss in own if loss.start > now - WEEK]
        last = max(own, key=lambda loss: loss.start, default=None)
        ended = timedelta()
        for loss in week:
            if loss.end is not None:
                ended += loss.end - loss.start
        return Figures(
            losses_7_days=len(week),
            losses_30_days=sum(1 for loss in own if loss.start > now - MONTH),
            hub_losses=sum(1 for loss in counted if loss.hub and loss.start > now - WEEK),
            minutes_7_days=_minutes(ended),
            last_start=last.start if last is not None else None,
            last_minutes=(
                _minutes(last.end - last.start)
                if last is not None and last.end is not None
                else None
            ),
        )
