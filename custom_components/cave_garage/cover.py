"""``cover.cave_garage_door``: the door, opened (and, with a light barrier, closed) by command.

Its state is what the contact says: ``closed``, or ``open`` for anything else (open, stopped on
the way or moving), ``opening`` or ``closing`` only while this system's own impulse is within
its travel time, and unknown while the contact is not known (concept section 13.2). Opening is
always offered; closing only with a light barrier (G9); stop never. A command that is refused
fails with its reason, which the dashboard shows as the frontend's message and the attribute
``last_refusal`` keeps.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.cover import CoverDeviceClass, CoverEntity, CoverEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import COVER_ENTITY, DEVICE_ID
from .entity import GarageEntity
from .language import current, written

if TYPE_CHECKING:
    from .runtime import CaveGarageConfigEntry, GarageRuntime

PARALLEL_UPDATES = 0

BLOCKED_BY = {"travel": "travel_time", "start": "start", "reconnected": "reconnected"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveGarageConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the door."""
    if entry.runtime_data is not None:
        async_add_entities([GarageDoorCover(entry.runtime_data)])


def _iso(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat()


class GarageDoorCover(GarageEntity, CoverEntity):
    """The garage door."""

    _attr_device_class = CoverDeviceClass.GARAGE
    _attr_name = None
    _attr_translation_key = "door"
    # What the file names, not a reading (for the notification package, which tells the phones
    # the door relies on from a guest's phone): the recorder leaves it out.
    _unrecorded_attributes = frozenset({"phones", "arrival_entity"})

    def __init__(self, runtime: GarageRuntime) -> None:
        """Set the entity ID and what is offered."""
        super().__init__(runtime, COVER_ENTITY, DEVICE_ID)
        features = CoverEntityFeature.OPEN
        if runtime.config.light_barrier:
            features |= CoverEntityFeature.CLOSE
        self._attr_supported_features = features

    @property
    def is_closed(self) -> bool | None:
        """What the contact says; ``None`` while it is not known."""
        return self.runtime.logic.is_closed

    @property
    def is_opening(self) -> bool | None:
        """Within the travel time of this system's own impulse to open."""
        return self.runtime.logic.moving(dt_util.utcnow().timestamp()) == "open"

    @property
    def is_closing(self) -> bool | None:
        """Within the travel time of this system's own impulse to close."""
        return self.runtime.logic.moving(dt_util.utcnow().timestamp()) == "close"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Why a command would wait, what was done last, what was refused last; the phones and
        the arrival entity of the file."""
        logic = self.runtime.logic
        now = dt_util.utcnow().timestamp()
        blocked = logic.blocked_until > now
        command = logic.last_command
        refusal = logic.last_refusal
        config = self.runtime.config
        return {
            "light_barrier": config.light_barrier,
            "phones": list(config.phones),
            "arrival_entity": config.arrival.entity if config.arrival is not None else None,
            "blocked_until": _iso(logic.blocked_until) if blocked else None,
            "blocked_by": BLOCKED_BY.get(logic.blocked_by) if blocked else None,
            "last_command": command.kind if command else None,
            "last_command_by": command.by if command else None,
            "last_command_at": _iso(command.at) if command else None,
            "last_refusal": (written(refusal.message, current(self.hass)) if refusal else None),
            "last_refusal_at": _iso(refusal.at) if refusal else None,
        }

    async def async_open_cover(self, **kwargs: Any) -> None:
        """Open, if the rules allow it now."""
        await self.runtime.async_command("open")

    async def async_close_cover(self, **kwargs: Any) -> None:
        """Close (only with a light barrier), if the rules allow it now."""
        await self.runtime.async_command("close")
