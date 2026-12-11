"""Thermostat link losses (work package 49, concept section 5.2), without Home Assistant.

A FRITZ! thermostat talks DECT to the FRITZ!Box, and Home Assistant marks it ``unavailable``
while the box reports it not connected. This counts how often each thermostat a room drives loses
its link, so that the owner can see whether one keeps dropping and needs a repeater.

- **A loss** starts when the thermostat goes from available to ``unavailable`` while Home
  Assistant runs and the thermostat's integration is loaded (``link_watch.py`` decides that and
  calls ``went_down``), and ends when it is available again. It counts once it has lasted
  ``MIN_LENGTH``; a shorter one is forgotten. Being unavailable for any other reason, at a start
  or while the integration is not loaded, is noted with ``unavailable`` and is never a loss.
- **The hub's losses.** When every other thermostat of the same group (the same config entry,
  such as one FRITZ!Box) also went unavailable, all of them within ``TOGETHER`` of each other,
  the box or the way to it failed, not the thermostat's radio: the loss is the hub's. A
  thermostat that was unavailable already ``BEFORE`` the loss's start (an empty battery, say) is
  left out of the group for it. Whether a loss is the hub's is decided ``TOGETHER`` after its
  start, when no thermostat of the group can still join it, and kept from then on. A thermostat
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

MIN_LENGTH: Final = timedelta(seconds=30)  # shorter is no loss
TOGETHER: Final = timedelta(minutes=1)  # the thermostats of a hub that dropped together
BEFORE: Final = 2 * TOGETHER  # a thermostat unavailable this long before is left out of it
WEEK: Final = timedelta(days=7)
MONTH: Final = timedelta(days=30)
# A loss too short to count is kept this long after its start, for the hub's decision of the
# others: theirs falls at most TOGETHER after their own start, which is within TOGETHER of it.
KEEP_SHORT: Final = 2 * TOGETHER


@dataclass(slots=True)
class Loss:
    """One thermostat's loss of its link."""

    entity_id: str
    start: datetime
    end: datetime | None = None  # None while it lasts
    hub: bool | None = None  # None until decided, TOGETHER after the start

    @property
    def counted(self) -> bool:
        """Decided, and either still lasting or at least ``MIN_LENGTH`` long."""
        return self.hub is not None and (self.end is None or self.end - self.start >= MIN_LENGTH)

    def to_dict(self) -> dict[str, Any]:
        """For the storage."""
        return {
            "entity_id": self.entity_id,
            "start": self.start.isoformat(),
            "end": self.end.isoformat() if self.end is not None else None,
            "hub": self.hub,
        }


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

    def _is_hub(self, loss: Loss) -> bool:
        """Every other thermostat of its group dropped, all of them within TOGETHER of each
        other; one that was unavailable already BEFORE the loss's start is left out."""
        group = self.groups.get(loss.entity_id)
        if group is None:
            return False
        others = [
            entity
            for entity, other_group in self.groups.items()
            if other_group == group and entity != loss.entity_id
        ]
        starts = [loss.start]
        for other in others:
            near = [
                item.start
                for item in self.losses
                if item.entity_id == other and abs(item.start - loss.start) <= TOGETHER
            ]
            if near:
                starts.append(min(near, key=lambda start: abs(start - loss.start)))
            elif not self._was_down(other, loss.start - BEFORE):
                return False
        return len(starts) > 1 and max(starts) - min(starts) <= TOGETHER

    def step(self, now: datetime) -> bool:
        """Decide what is due and forget what is too old; returns whether anything changed."""
        changed = False
        for loss in self.losses:
            if loss.hub is None and loss.start + TOGETHER <= now:
                loss.hub = self._is_hub(loss)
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
        return not loss.counted and loss.start + KEEP_SHORT <= now

    def next_moment(self, now: datetime) -> datetime | None:
        """When ``step`` next has something to do, or what is shown next changes."""
        moments: list[datetime] = []
        for loss in self.losses:
            if loss.hub is None:
                moments.append(loss.start + TOGETHER)
            elif loss.counted:
                moments.extend((loss.start + WEEK, loss.start + MONTH))
            elif loss.end is not None:
                moments.append(loss.start + KEEP_SHORT)
        future = [moment for moment in moments if moment > now]
        return min(future) if future else None

    # --- What is shown ----------------------------------------------------------------------

    def figures(self, entity_id: str, now: datetime) -> Figures:
        """The thermostat's figures at ``now``."""
        counted = [loss for loss in self.losses if loss.entity_id == entity_id and loss.counted]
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
