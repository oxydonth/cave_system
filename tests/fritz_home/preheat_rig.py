"""What the tests of the pre-heat on the FRITZ!-only home share (concept section 5.9).

A room acts only once it has learnt 8 warm-ups (P7), which takes two weeks in a home; the tests
start from a state file that holds them already (``preheat_helpers.learnt_state``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Final

import yaml
from homeassistant.util import dt as dt_util

from custom_components.cave_heating.const import STORAGE_KEY, STORAGE_VERSION
from custom_components.cave_heating.preheat import Basis, RoomSetup
from tests.cave_heating.preheat_helpers import Learnt, learnt_state
from tests.fritz_home.rig import HOME, FritzHome, Room, description, heating

RATE: Final = 20.0  # minutes per kelvin that every room learnt


def sensor(room: Room) -> str:
    return f"sensor.cave_{room.id}_preheat"


def still_home(tmp_path: Path, path: Path = HOME) -> Path:
    """The home of ``path`` with rooms whose air keeps its temperature."""
    raw = description(path)
    for room in raw["rooms"]:
        room["loss_per_hour"] = 0.0
        room["heating_per_hour"] = 0.0
    written = tmp_path / path.name
    written.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return written


def with_preheat(path: Path | None = None, **rooms: dict[str, Any]) -> dict[str, Any]:
    """The pairing guide's heating (the first example, or ``path``) with ``preheat: {}`` and the
    rooms' keys given; a key given as ``None`` is removed."""
    config = heating(path) if path is not None else heating()
    config["preheat"] = {}
    for entry in config["rooms"]:
        for key, value in rooms.get(entry["id"], {}).items():
            if value is None:
                entry.pop(key, None)
            else:
                entry[key] = value
    return config


def learnt(
    room: Room,
    *,
    room_sensor: str = "",
    rates: list[float] | None = None,
    told: bool = True,
) -> Learnt:
    """A room that learnt ``rates`` (8 times RATE) on its thermostats' reading, or on its room
    sensor's when it is given."""
    return Learnt(
        RoomSetup(
            room.name,
            Basis.ROOM_SENSOR if room_sensor else Basis.THERMOSTATS,
            True,
            (room_sensor, room.thermostat),
        ),
        rates if rates is not None else [RATE] * 8,
        told=told,
    )


def seeded(
    hass_storage: dict[str, Any], rooms: dict[Room, Learnt], *, switch: bool = True
) -> Callable[[FritzHome], Awaitable[None]]:
    """Before the heating starts, a state file in which the rooms have learnt and
    ``switch.cave_preheat`` is ``switch``."""

    async def seed(_home: FritzHome) -> None:
        hass_storage[STORAGE_KEY] = {
            "version": STORAGE_VERSION,
            "minor_version": 1,
            "key": STORAGE_KEY,
            "data": {
                "preheat": learnt_state(
                    {room.id: item for room, item in rooms.items()},
                    dt_util.utcnow(),
                    dt_util.get_default_time_zone(),
                    switch=switch,
                )
            },
        }

    return seed


def local(hour: int, minute: int = 0) -> datetime:
    """Today's ``hour:minute`` in Home Assistant's time zone."""
    return dt_util.now().replace(hour=hour, minute=minute, second=0, microsecond=0)


def iso(moment: datetime) -> str:
    """As the sensor shows a moment."""
    return moment.astimezone(dt_util.UTC).isoformat()


async def until(home: FritzHome, moment: datetime) -> None:
    """Advance to ``moment`` (to the second)."""
    await home.advance((moment - dt_util.now()).total_seconds())
