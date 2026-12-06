"""The learning pre-heat in Home Assistant, on the FRITZ!-only home (concept section 5.9).

The home of ``home.yaml`` with its fake FRITZ!Box and fake time, the heating of the pairing
guide on top, with ``preheat: {}``. A room acts only once it has learnt 8 warm-ups (P7), which
takes two weeks in a home; the tests start from a state file that holds them already
(``preheat_helpers.learnt_state``). The rooms' air neither cools nor warms by itself here
(``loss_per_hour`` and ``heating_per_hour`` 0), so that the start the pre-heat computes is known
to the minute: the FRITZ! thermostats show 19.0, 18.0 and 20.0 °C. The living room's comfort
period begins at 08:00, the bathroom's at 06:00.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.cave_heating.const import STORAGE_KEY, STORAGE_VERSION
from custom_components.cave_heating.preheat import Basis, RoomSetup
from tests.cave_heating.preheat_helpers import Learnt, learnt_state
from tests.fritz_home.rig import (
    BEDROOM,
    HOME,
    LIVING,
    FritzHome,
    Room,
    description,
    heating,
)

RATE: Final = 20.0  # minutes per kelvin that every room learnt
SWITCH: Final = "switch.cave_preheat"


def sensor(room: Room) -> str:
    return f"sensor.cave_{room.id}_preheat"


def identity(room: Room, temperature_sensor: str = "") -> tuple[str, ...]:
    return (temperature_sensor, room.thermostat)


def still_home(tmp_path: Path) -> Path:
    """``home.yaml`` with rooms whose air keeps its temperature."""
    raw = description(HOME)
    for room in raw["rooms"]:
        room["loss_per_hour"] = 0.0
        room["heating_per_hour"] = 0.0
    path = tmp_path / "home.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return path


def with_preheat(**rooms: dict[str, Any]) -> dict[str, Any]:
    """The pairing guide's heating with ``preheat: {}`` and the rooms' keys given."""
    config = heating()
    config["preheat"] = {}
    for entry in config["rooms"]:
        entry.update(rooms.get(entry["id"], {}))
    return config


def seeded(
    hass_storage: dict[str, Any],
    rooms: dict[Room, Basis | None],
    *,
    switch: bool = True,
) -> Any:
    """Before the heating starts, a state file in which each room has learnt RATE (on the
    thermostats' reading unless a basis is given) and ``switch.cave_preheat`` is ``switch``."""

    async def seed(_home: FritzHome) -> None:
        learnt = {
            room.id: Learnt(
                RoomSetup(
                    room.name,
                    basis or Basis.THERMOSTATS,
                    True,
                    identity(room),
                ),
                [RATE] * 8,
            )
            for room, basis in rooms.items()
        }
        hass_storage[STORAGE_KEY] = {
            "version": STORAGE_VERSION,
            "minor_version": 1,
            "key": STORAGE_KEY,
            "data": {
                "preheat": learnt_state(
                    learnt, dt_util.utcnow(), dt_util.get_default_time_zone(), switch=switch
                )
            },
        }

    return seed


def local(hour: int, minute: int = 0) -> datetime:
    """Today's ``hour:minute`` in Home Assistant's time zone."""
    return dt_util.now().replace(hour=hour, minute=minute, second=0, microsecond=0)


async def until(home: FritzHome, moment: datetime) -> None:
    """Advance to ``moment`` (to the second)."""
    await home.advance((moment - dt_util.now()).total_seconds())


async def test_pre_heat_starts_at_the_computed_minute_with_one_command(
    hass: HomeAssistant, home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """19.0 °C on the thermostat, 20 minutes per kelvin: 15 + 20 x 1.8 + 10 = 61 minutes before
    08:00 is 06:59. It sends the comfort target once, and nothing more at 08:00."""
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: None}),
        at=(6, 30),
    )
    await home.settle()
    assert home.state(SWITCH).state == "on"
    shown = home.state(sensor(LIVING))
    assert shown.state == "planned"
    assert shown.attributes["start"] == local(7).astimezone(dt_util.UTC).isoformat()
    home.mark_sent()
    await until(home, local(6, 58) + timedelta(seconds=59))
    assert home.at(LIVING) == (17.5, "eco", "eco")
    assert home.sent(LIVING) == []
    await until(home, local(6, 59) + timedelta(seconds=5))
    assert home.at(LIVING) == (21.0, "comfort", "preheat")
    assert home.state(sensor(LIVING)).state == "preheating"
    assert home.state(f"sensor.cave_{LIVING.id}_reason").state == "preheat"
    await until(home, local(8, 5))
    assert home.sent(LIVING) == [("target", 21.0)]
    assert home.at(LIVING) == (21.0, "comfort", "comfort")
    # The bedroom has learnt nothing: its comfort begins with its schedule.
    assert home.state(sensor(BEDROOM)).state == "learning"
