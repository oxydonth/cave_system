"""A day in an invented home, as state changes with their times (work package 78).

13 rooms, 6 of them with a Bluetooth thermometer that advertises every 12 seconds, 20 devices the
router tracks, the router's throughput and 183 other entities: plugs, further sensors, contacts
and switches. The rooms' thermostat, temperature and mould risk are written as cave_heating
writes them: by its own ``Snapshot`` (rule V1), or with ``held=False`` at every reading, as the
release before wrote them. The same seed gives the same day.
"""

import math
import random
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from custom_components.cave_heating.entity import Snapshot, View
from custom_components.cave_heating.sensor import _MouldRisk

DAY = 86400
ADVERTISEMENT = 12  # seconds
# What the mould sensor's class keeps out of the database.
UNRECORDED = _MouldRisk._unrecorded_attributes
MODES = ["heat", "off"]
PRESETS = ["comfort", "eco", "away", "boost", "none"]


@dataclass(frozen=True, slots=True)
class Change:
    at: float  # seconds after the day's start
    entity_id: str
    state: str
    attributes: dict[str, Any]
    unrecorded: frozenset[str] | None = None


def sensor(unit: str, device_class: str, name: str) -> dict[str, Any]:
    return {
        "state_class": "measurement",
        "unit_of_measurement": unit,
        "device_class": device_class,
        "friendly_name": name,
    }


def _times(rng: random.Random, every: float) -> Iterator[float]:
    at = rng.uniform(0, every)
    while at < DAY:
        yield at
        at += every * rng.uniform(0.9, 1.1)


def _climate(room: str, view: View) -> Change:
    attributes = {
        "hvac_modes": MODES,
        "min_temp": 8.0,
        "max_temp": 28.0,
        "target_temp_step": 0.5,
        "preset_modes": PRESETS,
        "current_temperature": round(view.temperature or 0.0, 1),
        "temperature": view.fixed["target"],
        "current_humidity": view.humidity,
        "preset_mode": view.fixed["preset"],
        "reason": "schedule",
        "override_until": None,
        "boost_until": None,
        "friendly_name": f"Room {room}",
        "supported_features": 401,
    }
    return Change(0, f"climate.cave_{room}", "heat", attributes)


def _mould(room: str, view: View) -> Change:
    attributes = {
        **view.derived,
        "temperature": view.temperature,
        "humidity": view.humidity,
        **view.fixed["attributes"],
        "device_class": "enum",
        "options": ["low", "elevated", "high"],
        "friendly_name": f"Room {room} Mould risk",
    }
    return Change(0, f"sensor.cave_{room}_mould_risk", "low", attributes, UNRECORDED)


def _room_views(hour: float, temperature: float, humidity: float) -> dict[str, View]:
    comfort = 6 <= hour < 22
    climate = {
        "target": 21.0 if comfort else 17.0,
        "preset": "comfort" if comfort else "eco",
    }
    mould = {"attributes": {"outdoor_assumed": False, "high_since": None, "protection": False}}
    derived = {
        "dew_point": round(temperature - (100 - humidity) / 5, 1),
        "surface_humidity": round(humidity * 1.25, 1),
        "surface_temperature": round(temperature - 3.2, 1),
        "outdoor": 3.0,
    }
    return {
        "climate": View(climate, temperature, humidity),
        "temperature": View({}, temperature),
        "mould": View(mould, temperature, humidity, derived),
    }


def _room_changes(room: str, views: dict[str, View]) -> Iterator[Change]:
    yield _climate(room, views["climate"])
    yield Change(
        0,
        f"sensor.cave_{room}_temperature",
        str(round(views["temperature"].temperature or 0.0, 1)),
        sensor("°C", "temperature", f"Room {room} Temperature"),
    )
    yield _mould(room, views["mould"])


def _thermometer_room(rng: random.Random, number: int, *, held: bool) -> Iterator[Change]:
    """A room with a Bluetooth thermometer: its own four sensors, and the room's entities."""
    room = f"room_{number}"
    name = f"Thermometer {number}"
    start = datetime(2026, 1, 1, tzinfo=UTC)
    snapshot = Snapshot()
    pending: datetime | None = None
    views: dict[str, View] = {}
    temperature_noise, humidity_noise, signal = 0.0, 0.0, -70

    def written(at: float, now: datetime) -> Iterator[Change]:
        nonlocal pending
        shown = views
        if held:
            taken, pending = snapshot.offer(views, now)
            if not taken:
                return
            shown = snapshot.views
        for change in _room_changes(room, shown):
            yield Change(at, change.entity_id, change.state, change.attributes, change.unrecorded)

    for at in _times(rng, ADVERTISEMENT):
        if pending is not None and pending <= start + timedelta(seconds=at):
            yield from written((pending - start).total_seconds(), pending)
        hour = at / 3600
        if rng.random() < 0.35:
            temperature_noise = rng.choice((-0.1, 0.0, 0.1))
        if rng.random() < 0.7:
            humidity_noise = rng.choice((-0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3))
        if rng.random() < 0.75:
            signal = rng.randint(-82, -58)
        wave = math.sin(2 * math.pi * (hour + number) / 24)
        temperature = round(20.0 + 1.5 * wave + temperature_noise, 1)
        humidity = round(48.0 + 4.0 * wave + humidity_noise, 1)
        base = f"sensor.{room}_thermometer"
        yield Change(
            at,
            f"{base}_temperature",
            str(temperature),
            sensor("°C", "temperature", f"{name} Temperature"),
        )
        yield Change(
            at, f"{base}_humidity", str(humidity), sensor("%", "humidity", f"{name} Humidity")
        )
        yield Change(at, f"{base}_battery", "87", sensor("%", "battery", f"{name} Battery"))
        yield Change(
            at,
            f"{base}_signal_strength",
            str(signal),
            sensor("dBm", "signal_strength", f"{name} Signal strength"),
        )
        views.update(_room_views(hour, temperature, humidity))
        yield from written(at, start + timedelta(seconds=at))


def _thermostat_room(rng: random.Random, number: int) -> Iterator[Change]:
    """A room that only its thermostat measures: a reading every ten minutes."""
    room = f"room_{number}"
    for at in _times(rng, 600):
        temperature = round(20.0 + rng.choice((-0.5, 0.0, 0.5)), 1)
        for change in _room_changes(room, _room_views(at / 3600, temperature, 50.0)):
            if change.entity_id.endswith("_mould_risk"):
                continue
            yield Change(at, change.entity_id, change.state, change.attributes)


def _others(rng: random.Random) -> Iterator[Change]:
    for number in range(20):
        for at in _times(rng, 120):
            yield Change(
                at,
                f"device_tracker.device_{number}",
                "home",
                {
                    "source_type": "router",
                    "ip": f"192.0.2.{number + 10}",
                    "last_time_reachable": int(at),
                    "friendly_name": f"Device {number}",
                },
            )
    for name in ("download", "upload", "link_download", "link_upload"):
        for at in _times(rng, 30):
            yield Change(
                at,
                f"sensor.router_{name}_throughput",
                str(round(rng.uniform(0, 4000), 1)),
                sensor("kB/s", "data_rate", f"Router {name} throughput"),
            )
    for number in range(30):  # plugs
        for at in _times(rng, 180):
            yield Change(
                at,
                f"sensor.plug_{number}_power",
                str(round(rng.uniform(0, 90), 1)),
                sensor("W", "power", f"Plug {number} Power"),
            )
    for number in range(50):  # further sensors
        for at in _times(rng, 900):
            yield Change(
                at,
                f"sensor.further_{number}",
                str(round(rng.uniform(10, 30), 1)),
                sensor("°C", "temperature", f"Further {number}"),
            )
    for number in range(53):  # contacts
        for index, at in enumerate(_times(rng, 2900)):
            yield Change(
                at,
                f"binary_sensor.contact_{number}",
                "on" if index % 2 else "off",
                {"device_class": "opening", "friendly_name": f"Contact {number}"},
            )
    for number in range(50):  # switches, rarely used
        for index, at in enumerate(_times(rng, 17000)):
            yield Change(
                at,
                f"switch.socket_{number}",
                "on" if index % 2 else "off",
                {"friendly_name": f"Socket {number}"},
            )


def day(*, held: bool = True, seed: int = 78) -> list[Change]:
    """The day's changes in the order of their time."""
    rng = random.Random(seed)
    changes: list[Change] = []
    for number in range(1, 7):
        changes += _thermometer_room(random.Random(seed + number), number, held=held)
    for number in range(7, 14):
        changes += _thermostat_room(rng, number)
    changes += _others(rng)
    return sorted(changes, key=lambda change: change.at)
