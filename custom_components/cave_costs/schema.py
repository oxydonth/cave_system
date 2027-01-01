"""The format of costs.yaml: loading and validation (concept section 15.9).

This module imports nothing from Home Assistant, so the validator (``validate.py``) can use it
in a container where Home Assistant is not running, and the integration applies exactly the same
rules. Every message names the radiator, room or bill and the field it is about.

Numbers are kept exactly: a value written as ``0.0842`` is the fraction 842/10000, not the
binary float nearest to it, so that euros can be summed to the cent (rule K5).

The rooms a radiator may belong to are the rooms of the applied ``heating.yaml`` (its ``rooms``,
``id`` and ``name``, the contract of concept section 5.1) and the rooms the cost configuration
declares as rooms of its own. Nothing else of the heating's file is read.

The cooling's part (``cooling``, work package 29) names cooled rooms by their ``id`` in the
cooling's own file (concept section 14.5). The validator is given the rooms of the
``cooling.yaml`` that ``./cave apply`` applies with the costs (``cooled``) and refuses a room that
is not one of them. The integration does not refuse it: it checks each room against the applied
``cooling.yaml`` when it loads, and a room that is not one turns the problem sensor on
(``cooling_rooms`` reads that file's ids and names).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, Final, Literal

import yaml

from .const import BASE, HOME

CURRENT_VERSION: Final = 1

# A room or radiator id becomes part of entity IDs, so it follows the rule of their object part.
_ID: Final = re.compile(r"^(?!.*__)[a-z0-9](?:[a-z0-9_]*[a-z0-9])?$")
# A wireless M-Bus identification number, as the allocator sends it (work package 30).
_RADIO_SERIAL: Final = re.compile(r"^[0-9]{8}$")
# An AES-128 key, as the metering company gives it: 32 hexadecimal digits.
_RADIO_KEY: Final = re.compile(r"^[0-9A-Fa-f]{32}$")
_MONTH_DAY: Final = re.compile(r"^(\d{1,2})-(\d{1,2})$")
_YEAR_MONTH: Final = re.compile(r"^(\d{4})-(\d{2})$")
_TIME: Final = re.compile(r"^(\d{1,2}):(\d{2})$")
# A leap year, so that 02-29 is recognised as a day that exists only in some years.
_LEAP: Final = 2024

type Scale = Literal["unit", "product"]
SCALES: Final = ("unit", "product")
PRICE_SOURCES: Final = ("landlord", "metering_company")
READINGS_BY: Final = ("notification", "dashboard")
# The wmbusmeters drivers the radio path knows (concept section 15.3): QUNDIS Q caloric.
RADIO_DRIVERS: Final = ("qcaloric",)
DEFAULT_CONSUMPTION_SHARE: Final = Fraction(7, 10)
DEFAULT_MAX_UNITS_PER_DAY: Final = Fraction(200)


@dataclass(frozen=True, slots=True)
class Room:
    """A room that radiators belong to: one of the heating's, or one of the costs' own."""

    id: str
    name: str
    area: Fraction | None = None
    own: bool = False
    """Declared here and not a room of heating.yaml: a radiator without a thermostat."""
    follows_away: bool = True
    """The heating room's ``follows_away`` (concept section 5.1): ``False`` keeps it on its
    schedule while the home is away, so days away change nothing in it (15.7)."""


@dataclass(frozen=True, slots=True)
class Device:
    """One allocator on a radiator, from its start until the next exchange."""

    serial: str
    start: date
    start_value: Fraction
    index: int
    final_value: Fraction | None = None
    """Its value when it was exchanged; ``None`` for the allocator in service."""
    end: date | None = None
    """The day of the exchange that ended it (the new device starts that day)."""
    key: str | None = field(default=None, repr=False)
    """Its radio key (32 hexadecimal digits), if it encrypts: a secret, never shown."""


@dataclass(frozen=True, slots=True)
class Exchange:
    """An allocator replaced (rule K3): the old device's final value, the new one's start."""

    day: date
    final_value: Fraction
    serial: str
    start_value: Fraction
    key: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class Rating:
    """The scale and rating factor over a range of days, each of which may be unknown."""

    start: date
    end: date | None
    scale: Scale | None
    factor: Fraction | None

    def covers(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)

    @property
    def known(self) -> bool:
        """Whether displayed units can be turned into rated units (rule K5)."""
        return self.scale == "product" or (self.scale == "unit" and self.factor is not None)

    def rated(self, units: Fraction) -> Fraction | None:
        """Displayed units as rated units, or ``None`` while scale or factor is unknown."""
        if self.scale == "product":
            return units
        if self.scale == "unit" and self.factor is not None:
            return units * self.factor
        return None


UNKNOWN_RATING_START: Final = date(1, 1, 1)


@dataclass(frozen=True, slots=True)
class Radiator:
    """A radiator, its allocators over time and their ratings."""

    id: str
    name: str
    room: str
    serial: str
    start: date
    start_value: Fraction = Fraction(0)
    exchanges: tuple[Exchange, ...] = ()
    ratings: tuple[Rating, ...] = ()
    key: str | None = field(default=None, repr=False)
    """The first allocator's radio key, if any (work package 30)."""

    @property
    def devices(self) -> tuple[Device, ...]:
        """The allocators in order: the first, then one per exchange."""
        devices: list[Device] = []
        serial, start, start_value, key = self.serial, self.start, self.start_value, self.key
        for index, exchange in enumerate(self.exchanges):
            devices.append(
                Device(
                    serial, start, start_value, index, exchange.final_value, exchange.day, key=key
                )
            )
            serial, start, start_value = exchange.serial, exchange.day, exchange.start_value
            key = exchange.key
        devices.append(Device(serial, start, start_value, len(self.exchanges), key=key))
        return tuple(devices)

    def device_by_serial(self, serial: str) -> Device | None:
        """The allocator with this serial number, if it is one of this radiator's."""
        for device in self.devices:
            if device.serial == serial:
                return device
        return None

    def device_on(self, day: date) -> Device | None:
        """The allocator in service on ``day`` (an exchange's day belongs to the new one)."""
        found: Device | None = None
        for device in self.devices:
            if device.start <= day:
                found = device
        return found

    def rating_on(self, day: date) -> Rating:
        """The rating valid on ``day``; unknown where none is configured."""
        for rating in self.ratings:
            if rating.covers(day):
                return rating
        return Rating(UNKNOWN_RATING_START, None, None, None)


@dataclass(frozen=True, slots=True)
class BillAllocator:
    """One line of the bill's table of allocators."""

    serial: str
    rated_units: Fraction
    tolerance: Fraction
    """Half a unit of the last digit the bill prints (rule K6)."""
    reading: Fraction | None = None
    factor: Fraction | None = None


@dataclass(frozen=True, slots=True)
class Bill:
    """The heating part of one yearly bill (concept section 15.1)."""

    start: date
    end: date
    price_per_unit: Fraction
    base_share: Fraction
    heating_total: Fraction
    allocators: tuple[BillAllocator, ...] = ()

    def covers(self, day: date) -> bool:
        return self.start <= day <= self.end

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


@dataclass(frozen=True, slots=True)
class Price:
    """A price per unit without a bill, from the landlord or the metering company (rule K4)."""

    start: date
    end: date | None
    price_per_unit: Fraction
    source: str

    def covers(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)


@dataclass(frozen=True, slots=True)
class Advance:
    """The monthly heating advance payment, for the rough scale of rule K5."""

    monthly: Fraction
    consumption_share: Fraction = DEFAULT_CONSUMPTION_SHARE
    includes_hot_water: bool = False


@dataclass(frozen=True, slots=True)
class MonthValue:
    """The real value of one year and month: a mean temperature or DWD's degree-days."""

    mean: Fraction | None = None
    degree_days: Fraction | None = None


@dataclass(frozen=True, slots=True)
class Outdoor:
    """The outdoor temperature table of concept section 15.4: overrides of the built-in means."""

    means: Mapping[int, Fraction] = field(default_factory=dict)
    months: Mapping[tuple[int, int], MonthValue] = field(default_factory=dict)
    entity: str | None = None
    """An entity whose state is the outdoor temperature in °C, used for the heating weight while
    it has a number (concept section 15.7); the table otherwise."""


@dataclass(frozen=True, slots=True)
class CoolingRoom:
    """A cooled room whose unit's electricity is counted (rule K8)."""

    room: str
    """The ``id`` of a cooled room of ``cooling.yaml``."""
    energy: str
    """The unit's energy counter: a ``total_increasing`` sensor in kWh or Wh, Home Assistant's
    Midea integration's ``total_energy_consumption``, or a metering plug's."""
    rated_input: Fraction
    """The unit's rated power input in kW (its rating plate or manual): the bound of rule K8."""
    outdoor: str | None = None
    """The outdoor unit's temperature sensor, for the calculator's cooling weight."""


@dataclass(frozen=True, slots=True)
class EnergyPrice:
    """The electricity price per kWh over a range of days (rule K4)."""

    start: date
    end: date | None
    price_per_kwh: Fraction

    def covers(self, day: date) -> bool:
        return self.start <= day and (self.end is None or day <= self.end)


DEFAULT_MARGIN: Final = Fraction(3, 2)


@dataclass(frozen=True, slots=True)
class Cooling:
    """The cooling's costs: its rooms, the electricity price and the counter's checklist date."""

    rooms: tuple[CoolingRoom, ...]
    prices: tuple[EnergyPrice, ...] = ()
    price_entity: str | None = None
    verified: date | None = None
    """The day the hardware acceptance checklist compared the counter with a meter: hours from
    then on are *read*, those before *unverified* (rule K2)."""
    margin: Fraction = DEFAULT_MARGIN

    @property
    def priced(self) -> bool:
        return bool(self.prices) or self.price_entity is not None

    def room(self, room_id: str) -> CoolingRoom | None:
        for room in self.rooms:
            if room.room == room_id:
                return room
        return None


@dataclass(frozen=True, slots=True)
class ElectricDevice:
    """A device whose plug's energy counter is counted and priced (rule K12)."""

    id: str
    name: str
    energy: str
    """The plug's ``total_increasing`` counter, a sensor in kWh or Wh."""
    max_power: Fraction
    """The most the device draws, in W: the bound of rule K8's plausibility."""


@dataclass(frozen=True, slots=True)
class Electricity:
    """The measured devices and their electricity price, which is separate from the cooling's."""

    devices: tuple[ElectricDevice, ...]
    prices: tuple[EnergyPrice, ...] = ()
    price_entity: str | None = None

    @property
    def priced(self) -> bool:
        return bool(self.prices) or self.price_entity is not None


@dataclass(frozen=True, slots=True)
class Reminder:
    """When the readings are asked for (rule K11): a day of each month, or never."""

    day: int | None = 1
    at: time = time(9, 0)


@dataclass(frozen=True, slots=True)
class Radio:
    """The allocators are received by radio through wmbusmeters (work package 30)."""

    driver: str = "qcaloric"


@dataclass(frozen=True, slots=True)
class Change:
    """A change the owner made and asks about (rule K17): a thermostat on a radiator, a lower
    temperature, a new schedule."""

    day: date
    what: str
    """One line in the owner's words; a page shows it as it was typed."""
    rooms: tuple[str, ...] = ()
    """The rooms it was made in; none for the whole flat."""


@dataclass(frozen=True, slots=True)
class CostsConfig:
    """The whole cost configuration."""

    reference_date: tuple[int, int]
    radiators: tuple[Radiator, ...]
    rooms: tuple[Room, ...]
    version: int = CURRENT_VERSION
    bills: tuple[Bill, ...] = ()
    prices: tuple[Price, ...] = ()
    advance: Advance | None = None
    outdoor: Outdoor = field(default_factory=Outdoor)
    reminder: Reminder = field(default_factory=Reminder)
    readings_by: str = "notification"
    max_units_per_day: Fraction = DEFAULT_MAX_UNITS_PER_DAY
    radio: Radio | None = None
    cooling: Cooling | None = None
    electricity: Electricity | None = None
    changes: tuple[Change, ...] = ()
    """The owner's changes, the earliest first (rule K17)."""
    display_restarts: bool = True
    """Whether the displays start again from zero after the reference date (concept 15.2)."""

    def radiator(self, radiator_id: str) -> Radiator | None:
        for radiator in self.radiators:
            if radiator.id == radiator_id:
                return radiator
        return None

    def room(self, room_id: str) -> Room | None:
        for room in self.rooms:
            if room.id == room_id:
                return room
        return None

    def is_reference_date(self, day: date) -> bool:
        return (day.month, day.day) == self.reference_date

    @property
    def areas_known(self) -> bool:
        """Whether every room has a floor area, so the base share is spread over rooms (K5)."""
        return bool(self.rooms) and all(room.area is not None for room in self.rooms)


def _sentence(text: str) -> str:
    """One complete sentence on one line: capitalised, single-spaced, ending with a full stop."""
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else f"{text}."


class ConfigError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = [_sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


# --- Reading files ----------------------------------------------------------------------------


class _StrictLoader(yaml.SafeLoader):
    """YAML as PyYAML reads it, but a key that appears twice is an error, not silently lost."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        self.flatten_mapping(node)
        seen: set[Any] = set()
        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if isinstance(key, str | int | float | bool | date) and key in seen:
                raise yaml.constructor.ConstructorError(
                    "while reading a mapping",
                    node.start_mark,
                    f"found the key {key!r} twice",
                    key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _construct_float(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> Any:
    """A float as the exact decimal written in the file, so that no digit is lost."""
    text = str(loader.construct_scalar(node)).replace("_", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        # .inf and .nan: kept as floats, and refused by the validators as not finite.
        return float(text.lower().replace(".inf", "inf").replace(".nan", "nan"))


_StrictLoader.add_constructor("tag:yaml.org,2002:float", _construct_float)


def read_file(path: Path) -> object:
    """Parse the file as YAML. Raises ConfigError for a missing, unreadable or broken file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as err:
        raise ConfigError([f"the file {path} does not exist"]) from err
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError([f"the file {path} cannot be read: {err}"]) from err
    try:
        return yaml.load(text, Loader=_StrictLoader)  # noqa: S506  (a SafeLoader subclass)
    except RecursionError as err:
        raise ConfigError(["the file is nested too deeply to be read"]) from err
    except ValueError as err:
        raise ConfigError([f"the file contains a value that cannot be read: {err}"]) from err
    except yaml.MarkedYAMLError as err:
        where = ""
        if err.problem_mark is not None:
            where = f" (line {err.problem_mark.line + 1}, column {err.problem_mark.column + 1})"
        problem = " ".join(part for part in (err.context, err.problem) if part)
        raise ConfigError([f"the file is not valid YAML: {problem}{where}"]) from err
    except yaml.YAMLError as err:
        raise ConfigError([f"the file is not valid YAML: {err}"]) from err


def heating_rooms(data: object) -> dict[str, str]:
    """The rooms of a parsed ``heating.yaml``: id to name. Anything else of it is not read."""
    rooms: dict[str, str] = {}
    raw = data.get("rooms") if isinstance(data, dict) else None
    for room in raw if isinstance(raw, list) else []:
        if isinstance(room, dict) and isinstance(room.get("id"), str):
            name = room.get("name")
            rooms[room["id"]] = name.strip() if isinstance(name, str) else room["id"]
    return rooms


def rooms_not_following_away(data: object) -> frozenset[str]:
    """The rooms of a parsed ``heating.yaml`` with ``follows_away: false`` (concept section
    5.1), which keep their schedule while the home is away."""
    raw = data.get("rooms") if isinstance(data, dict) else None
    return frozenset(
        room["id"]
        for room in (raw if isinstance(raw, list) else [])
        if isinstance(room, dict)
        and isinstance(room.get("id"), str)
        and room.get("follows_away") is False
    )


def with_follows_away(config: CostsConfig, heating: object) -> CostsConfig:
    """``config`` with each room's ``follows_away`` from the parsed ``heating.yaml``."""
    kept = rooms_not_following_away(heating)
    return replace(
        config,
        rooms=tuple(replace(room, follows_away=room.id not in kept) for room in config.rooms),
    )


def cooling_rooms(data: object) -> dict[str, str]:
    """The cooled rooms of a parsed ``cooling.yaml``: id to name (concept section 14.5)."""
    return heating_rooms(data)


def load_heating_rooms(path: Path) -> dict[str, str]:
    """The rooms of the ``heating.yaml`` at ``path``. A file that cannot be read raises
    ConfigError with the same words as for the cost configuration itself."""
    return heating_rooms(read_file(path))


def load_file(path: Path, rooms: Mapping[str, str]) -> CostsConfig:
    """Read and validate a costs.yaml against the heating's ``rooms`` (id to name)."""
    return parse_data(read_file(path), rooms)


def parse_data(
    data: object, rooms: Mapping[str, str], cooled: Mapping[str, str] | None = None
) -> CostsConfig:
    """Validate a parsed costs.yaml against the heating's ``rooms`` and, when given, the cooled
    rooms of the ``cooling.yaml`` applied with it (``cooled``, id to name; empty for none)."""
    try:
        return parse(data, rooms, cooled)
    except (OverflowError, RecursionError, ValueError, ArithmeticError) as err:
        raise ConfigError([f"the file contains a value that cannot be used: {err}"]) from err


# --- Validation -------------------------------------------------------------------------------


class _Collector:
    """Collects problems, each prefixed with what it belongs to."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self._where: str | None = None

    @contextmanager
    def where(self, label: str) -> Iterator[None]:
        previous, self._where = self._where, label
        try:
            yield
        finally:
            self._where = previous

    def add(self, path: str, message: str) -> None:
        parts = [self._where] if self._where is not None else []
        if path:
            parts.append(f'field "{path}"')
        self.errors.append(f"{', '.join(parts)}: {message}")


def _describe(value: object) -> str:
    """A value as a message shows it: a text in double quotes, and one with a line break or
    another character that does not print as Python writes it, so that ``\\n`` is seen."""
    if isinstance(value, str) and value.isprintable():
        return f'"{value}"'
    if isinstance(value, Decimal):
        return str(value)
    return repr(value)


def _number(value: object) -> Fraction | None:
    """An exact number, or ``None`` for anything that is not a finite number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | Fraction):
        return Fraction(value)
    if isinstance(value, Decimal):
        return Fraction(value) if value.is_finite() else None
    if isinstance(value, float):
        return Fraction(Decimal(repr(value))) if math.isfinite(value) else None
    if isinstance(value, str):
        try:
            parsed = Decimal(value.strip())
        except InvalidOperation:
            return None
        return Fraction(parsed) if parsed.is_finite() else None
    return None


def _last_digit(value: object) -> Fraction:
    """One unit of the last digit written: ``"1382.10"`` gives 1/100, ``812`` gives 1."""
    text = value if isinstance(value, str) else str(value)
    try:
        exponent = Decimal(text.strip()).as_tuple().exponent
    except InvalidOperation:
        return Fraction(1)
    return Fraction(10) ** exponent if isinstance(exponent, int) else Fraction(1)


def _amount(
    err: _Collector, path: str, value: object, *, what: str, positive: bool = False
) -> Fraction | None:
    number = _number(value)
    if number is None:
        err.add(path, f"must be {what}, but is {_describe(value)}")
        return None
    if number < 0 or (positive and number == 0):
        bound = "above 0" if positive else "0 or more"
        err.add(path, f"must be {bound}, but is {_describe(value)}")
        return None
    return number


def _optional_amount(
    err: _Collector, path: str, value: object, *, what: str, positive: bool = False
) -> Fraction | None:
    """``None`` (left unknown) is valid; anything else must be an amount."""
    if value is None:
        return None
    return _amount(err, path, value, what=what, positive=positive)


def _date(err: _Collector, path: str, value: object) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    err.add(path, f"must be a date such as 2026-01-31, but is {_describe(value)}")
    return None


def _text(
    err: _Collector, path: str, value: object, *, what: str = "a non-empty text"
) -> str | None:
    if not isinstance(value, str) or not value.strip():
        err.add(path, f"must be {what}, but is {_describe(value)}")
        return None
    return value.strip()


def _id(err: _Collector, path: str, value: object) -> str | None:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        err.add(
            path,
            "must be lower-case ASCII letters, digits and single underscores, starting and "
            f"ending with a letter or digit, but is {_describe(value)}",
        )
        return None
    return value


def _serial(err: _Collector, path: str, value: object) -> str | None:
    if isinstance(value, int) and not isinstance(value, bool):
        err.add(
            path,
            f'must be the serial number in quotes, as on the display (for example "{value}"), '
            "so that no leading zero is lost",
        )
        return None
    return _text(err, path, value, what="the serial number in quotes, as on the display")


def _mapping(err: _Collector, path: str, value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        err.add(path, f"must be a mapping of keys to values, but is {_describe(value)}")
        return None
    return value


def _list(err: _Collector, path: str, value: object) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        err.add(path, f"must be a list, but is {_describe(value)}")
        return []
    return value


def _unknown_keys(err: _Collector, prefix: str, data: Mapping[str, Any], known: set[str]) -> None:
    for key in data:
        if key not in known:
            path = f"{prefix}{key}" if prefix else str(key)
            hint = ", ".join(sorted(known))
            err.add(path, f"is not a known field; the known fields are: {hint}")


def _required(err: _Collector, data: Mapping[str, Any], prefix: str, key: str) -> bool:
    if key not in data:
        err.add(f"{prefix}{key}", "is required")
        return False
    return True


def _reference_date(err: _Collector, value: object) -> tuple[int, int] | None:
    match = _MONTH_DAY.fullmatch(value.strip()) if isinstance(value, str) else None
    if match is None:
        err.add(
            "reference_date",
            f'must be a day of the year as "MM-DD", such as "12-31", but is {_describe(value)}',
        )
        return None
    month, day = int(match.group(1)), int(match.group(2))
    try:
        date(_LEAP, month, day)
    except ValueError:
        err.add("reference_date", f"{_describe(value)} is not a day of the year")
        return None
    if (month, day) == (2, 29):
        err.add("reference_date", '"02-29" is not a day of every year; use "02-28" or "03-01"')
        return None
    return month, day


# --- Radiators --------------------------------------------------------------------------------

_RADIATOR_KEYS: Final = {"id", "name", "room", "allocator", "exchanges", "ratings"}
_ALLOCATOR_KEYS: Final = {"serial", "from", "start_value", "key"}
_EXCHANGE_KEYS: Final = {"date", "final_value", "serial", "start_value", "key"}


def _key(err: _Collector, path: str, value: object) -> str | None:
    """A radio key. The message never repeats the value: a key is a secret (work package 30)."""
    if isinstance(value, str) and _RADIO_KEY.fullmatch(value):
        return value.upper()
    err.add(
        path,
        "must be the allocator's key as 32 hexadecimal digits (0-9, A-F) in quotes; the value "
        "is not shown here because a key is a secret",
    )
    return None


_RATING_KEYS: Final = {"from", "to", "scale", "factor"}


def _rating(err: _Collector, path: str, value: object) -> Rating | None:
    data = _mapping(err, path, value)
    if data is None:
        return None
    _unknown_keys(err, f"{path}.", data, _RATING_KEYS)
    start = (
        _date(err, f"{path}.from", data.get("from"))
        if _required(err, data, f"{path}.", "from")
        else None
    )
    end = _date(err, f"{path}.to", data["to"]) if data.get("to") is not None else None
    scale: Scale | None = None
    raw_scale = data.get("scale")
    if raw_scale is not None:
        if raw_scale not in SCALES:
            err.add(
                f"{path}.scale",
                'must be "unit", "product" or left out while unknown, '
                f"but is {_describe(raw_scale)}",
            )
        else:
            scale = raw_scale
    factor = _optional_amount(
        err,
        f"{path}.factor",
        data.get("factor"),
        what="a rating factor such as 1.12",
        positive=True,
    )
    if factor is not None and scale == "product":
        err.add(
            f"{path}.factor",
            "is not used in the product scale, whose display shows rated units already; leave it "
            "out or set the scale to unit",
        )
    if start is None:
        return None
    if end is not None and end < start:
        err.add(f"{path}.to", f"{end} is before the range's start {start}")
        return None
    return Rating(start, end, scale, factor)


def _check_ratings(err: _Collector, ratings: list[tuple[int, Rating]], radiator: Radiator) -> None:
    """Ranges of validity: from the first device's start, without overlap or gap, each beginning
    at the start of a device (the first, or the one an exchange brought), the last one open."""
    starts = {device.start for device in radiator.devices}
    ordered = sorted(ratings, key=lambda item: item[1].start)
    for position, (index, rating) in enumerate(ordered):
        path = f"ratings[{index}]"
        if rating.start not in starts:
            err.add(
                f"{path}.from",
                f"{rating.start} is neither the start of the radiator's first allocator "
                f"({radiator.start}) nor the date of one of its exchanges; a scale or factor is "
                "valid from the device's start, not from the day it became known",
            )
        if position == 0:
            if rating.start > radiator.start:
                err.add(
                    f"{path}.from",
                    f"leaves a gap: the first range must begin when the first allocator starts "
                    f"({radiator.start}), but begins on {rating.start}",
                )
        else:
            previous_index, previous = ordered[position - 1]
            if previous.end is None or previous.end >= rating.start:
                err.add(
                    f"{path}.from",
                    f"overlaps ratings[{previous_index}], which runs "
                    f"{'without end' if previous.end is None else f'to {previous.end}'}",
                )
            elif previous.end + timedelta(days=1) < rating.start:
                err.add(
                    f"{path}.from",
                    f"leaves a gap after ratings[{previous_index}], which ends on {previous.end}",
                )
        if position == len(ordered) - 1 and rating.end is not None:
            err.add(
                f"{path}.to",
                "leaves a gap after it; the last range has no end (leave out `to`), so that every "
                "day of the allocator in service has its scale and factor, known or not",
            )


def _radiator(err: _Collector, index: int, value: object) -> Radiator | None:
    path = f"radiators[{index}]"
    raw_id = value.get("id") if isinstance(value, dict) else None
    label = (
        f'radiator "{raw_id}" ({path})'
        if isinstance(raw_id, str)
        else f"radiator {index + 1} ({path})"
    )
    with err.where(label):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _RADIATOR_KEYS)
        radiator_id = _id(err, "id", data.get("id")) if _required(err, data, "", "id") else None
        name = data.get("name")
        if name is not None:
            name = _text(err, "name", name)
        room = _id(err, "room", data.get("room")) if _required(err, data, "", "room") else None

        allocator = (
            _mapping(err, "allocator", data.get("allocator"))
            if _required(err, data, "", "allocator")
            else None
        )
        serial: str | None = None
        start: date | None = None
        start_value: Fraction | None = Fraction(0)
        first_key: str | None = None
        if allocator is not None:
            _unknown_keys(err, "allocator.", allocator, _ALLOCATOR_KEYS)
            if _required(err, allocator, "allocator.", "serial"):
                serial = _serial(err, "allocator.serial", allocator["serial"])
            if _required(err, allocator, "allocator.", "from"):
                start = _date(err, "allocator.from", allocator["from"])
            if allocator.get("start_value") is not None:
                start_value = _amount(
                    err, "allocator.start_value", allocator["start_value"], what="a display value"
                )
            if "key" in allocator:
                first_key = _key(err, "allocator.key", allocator["key"])

        exchanges: list[Exchange] = []
        raw_exchanges = _list(err, "exchanges", data.get("exchanges"))
        for ex_index, raw in enumerate(raw_exchanges):
            ex_path = f"exchanges[{ex_index}]"
            ex = _mapping(err, ex_path, raw)
            if ex is None:
                continue
            _unknown_keys(err, f"{ex_path}.", ex, _EXCHANGE_KEYS)
            day = (
                _date(err, f"{ex_path}.date", ex.get("date"))
                if _required(err, ex, f"{ex_path}.", "date")
                else None
            )
            final = (
                _amount(
                    err,
                    f"{ex_path}.final_value",
                    ex.get("final_value"),
                    what="the old allocator's final value",
                )
                if _required(err, ex, f"{ex_path}.", "final_value")
                else None
            )
            new_serial = (
                _serial(err, f"{ex_path}.serial", ex.get("serial"))
                if _required(err, ex, f"{ex_path}.", "serial")
                else None
            )
            new_start = Fraction(0)
            if ex.get("start_value") is not None:
                checked = _amount(
                    err, f"{ex_path}.start_value", ex["start_value"], what="a display value"
                )
                new_start = checked if checked is not None else new_start
            new_key = _key(err, f"{ex_path}.key", ex["key"]) if "key" in ex else None
            if day is not None and final is not None and new_serial is not None:
                exchanges.append(Exchange(day, final, new_serial, new_start, key=new_key))

        if start is not None:
            previous_day = start
            previous_label = f"the first allocator's start ({start})"
            for ex_index, exchange in enumerate(exchanges):
                if exchange.day < start:
                    err.add(
                        f"exchanges[{ex_index}].date",
                        f"{exchange.day} lies outside the allocators' date ranges: before the "
                        f"first allocator starts on {start}",
                    )
                elif exchange.day == previous_day:
                    err.add(
                        f"exchanges[{ex_index}].date",
                        f"puts two allocators on the radiator on the same day, {exchange.day}: "
                        f"{previous_label} and this exchange",
                    )
                elif exchange.day < previous_day:
                    err.add(
                        f"exchanges[{ex_index}].date",
                        f"{exchange.day} lies outside the allocators' date ranges: before "
                        f"{previous_label}; list the exchanges in the order they happened",
                    )
                previous_day = max(previous_day, exchange.day)
                previous_label = f"exchanges[{ex_index}] ({exchange.day})"

        if (
            radiator_id is None
            or room is None
            or serial is None
            or start is None
            or start_value is None
        ):
            return None
        if len(exchanges) != len(raw_exchanges):
            return None
        radiator = Radiator(
            id=radiator_id,
            name=name or radiator_id,
            room=room,
            serial=serial,
            start=start,
            start_value=start_value,
            exchanges=tuple(exchanges),
            key=first_key,
        )
        ratings: list[tuple[int, Rating]] = []
        raw_ratings = _list(err, "ratings", data.get("ratings"))
        for rating_index, raw in enumerate(raw_ratings):
            rating = _rating(err, f"ratings[{rating_index}]", raw)
            if rating is not None:
                ratings.append((rating_index, rating))
        if len(ratings) == len(raw_ratings) and ratings:
            _check_ratings(err, ratings, radiator)
        ordered = tuple(rating for _, rating in sorted(ratings, key=lambda item: item[1].start))
        return Radiator(
            id=radiator.id,
            name=radiator.name,
            room=radiator.room,
            serial=radiator.serial,
            start=radiator.start,
            start_value=radiator.start_value,
            exchanges=radiator.exchanges,
            ratings=ordered,
            key=radiator.key,
        )


# --- Rooms ------------------------------------------------------------------------------------

_ROOM_KEYS: Final = {"id", "name", "area"}


def _rooms(err: _Collector, value: object, heating: Mapping[str, str]) -> dict[str, Room]:
    rooms: dict[str, Room] = {}
    for index, raw in enumerate(_list(err, "rooms", value)):
        path = f"rooms[{index}]"
        raw_id = raw.get("id") if isinstance(raw, dict) else None
        label = (
            f'room "{raw_id}" ({path})' if isinstance(raw_id, str) else f"room {index + 1} ({path})"
        )
        with err.where(label):
            data = _mapping(err, "", raw)
            if data is None:
                continue
            _unknown_keys(err, "", data, _ROOM_KEYS)
            room_id = _id(err, "id", data.get("id")) if _required(err, data, "", "id") else None
            area = _optional_amount(
                err, "area", data.get("area"), what="a floor area in square metres", positive=True
            )
            name: str | None = None
            if data.get("name") is not None:
                name = _text(err, "name", data["name"])
            if room_id is None:
                continue
            if room_id in (HOME, BASE):
                err.add("id", f'"{room_id}" is reserved for the whole flat; choose another id')
                continue
            if room_id in rooms:
                err.add("id", f'"{room_id}" is listed twice')
                continue
            own = room_id not in heating
            if own and name is None:
                err.add(
                    "name",
                    f'is required: "{room_id}" is not a room of the applied heating.yaml, so it is '
                    "a room of its own here and needs a name",
                )
                continue
            rooms[room_id] = Room(room_id, name or heating.get(room_id, room_id), area, own)
    return rooms


# --- Bills and prices -------------------------------------------------------------------------

_BILL_KEYS: Final = {"from", "to", "price_per_unit", "base_share", "heating_total", "allocators"}
_BILL_ALLOCATOR_KEYS: Final = {"serial", "rated_units", "reading", "factor"}
_PRICE_KEYS: Final = {"from", "to", "price_per_unit", "source"}


def _bill(
    err: _Collector, index: int, value: object, reference: tuple[int, int] | None
) -> Bill | None:
    path = f"bills[{index}]"
    with err.where(f"bill {index + 1} ({path})"):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _BILL_KEYS)
        start = _date(err, "from", data.get("from")) if _required(err, data, "", "from") else None
        end = _date(err, "to", data.get("to")) if _required(err, data, "", "to") else None
        price = (
            _amount(
                err,
                "price_per_unit",
                data.get("price_per_unit"),
                what="the price per unit in euros",
                positive=True,
            )
            if _required(err, data, "", "price_per_unit")
            else None
        )
        base = (
            _amount(
                err, "base_share", data.get("base_share"), what="the flat's base share in euros"
            )
            if _required(err, data, "", "base_share")
            else None
        )
        total = (
            _amount(
                err,
                "heating_total",
                data.get("heating_total"),
                what="the heating part's total in euros, hot water excluded",
            )
            if _required(err, data, "", "heating_total")
            else None
        )
        allocators: list[BillAllocator] = []
        raw_allocators = _list(err, "allocators", data.get("allocators"))
        seen: set[str] = set()
        for a_index, raw in enumerate(raw_allocators):
            a_path = f"allocators[{a_index}]"
            line = _mapping(err, a_path, raw)
            if line is None:
                continue
            _unknown_keys(err, f"{a_path}.", line, _BILL_ALLOCATOR_KEYS)
            serial = (
                _serial(err, f"{a_path}.serial", line.get("serial"))
                if _required(err, line, f"{a_path}.", "serial")
                else None
            )
            units = (
                _amount(
                    err,
                    f"{a_path}.rated_units",
                    line.get("rated_units"),
                    what="the rated units the bill prints",
                )
                if _required(err, line, f"{a_path}.", "rated_units")
                else None
            )
            reading = _optional_amount(
                err, f"{a_path}.reading", line.get("reading"), what="the reading the bill prints"
            )
            factor = _optional_amount(
                err,
                f"{a_path}.factor",
                line.get("factor"),
                what="the rating factor the bill prints",
                positive=True,
            )
            if serial is not None and serial in seen:
                err.add(f"{a_path}.serial", f'"{serial}" is listed twice')
                continue
            if serial is not None and units is not None:
                seen.add(serial)
                allocators.append(
                    BillAllocator(
                        serial, units, _last_digit(line["rated_units"]) / 2, reading, factor
                    )
                )
        if start is None or end is None:
            return None
        if end < start:
            err.add("to", f"{end} is before the period's start {start}")
            return None
        if reference is not None and (end.month, end.day) != reference:
            err.add(
                "to",
                f"{end} is not a reference date: a billing period ends on the reference date "
                f"({reference[0]:02d}-{reference[1]:02d})",
            )
        if price is None or base is None or total is None:
            return None
        return Bill(start, end, price, base, total, tuple(allocators))


def _price(err: _Collector, index: int, value: object) -> Price | None:
    path = f"prices[{index}]"
    with err.where(f"price {index + 1} ({path})"):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _PRICE_KEYS)
        start = _date(err, "from", data.get("from")) if _required(err, data, "", "from") else None
        end = _date(err, "to", data["to"]) if data.get("to") is not None else None
        price = (
            _amount(
                err,
                "price_per_unit",
                data.get("price_per_unit"),
                what="the price per unit in euros",
                positive=True,
            )
            if _required(err, data, "", "price_per_unit")
            else None
        )
        source = data.get("source")
        if not _required(err, data, "", "source"):
            source = None
        elif source not in PRICE_SOURCES:
            err.add(
                "source", f'must be "landlord" or "metering_company", but is {_describe(source)}'
            )
            source = None
        if start is None or price is None or source is None:
            return None
        if end is not None and end < start:
            err.add("to", f"{end} is before the range's start {start}")
            return None
        return Price(start, end, price, source)


def _check_bills(err: _Collector, bills: list[tuple[int, Bill]]) -> None:
    ordered = sorted(bills, key=lambda item: item[1].start)
    for position in range(1, len(ordered)):
        previous_index, previous = ordered[position - 1]
        index, bill = ordered[position]
        if bill.start <= previous.end:
            with err.where(f"bill {index + 1} (bills[{index}])"):
                err.add(
                    "from",
                    f"its period {bill.start} to {bill.end} overlaps the period of "
                    f"bills[{previous_index}] ({previous.start} to {previous.end})",
                )


def _check_prices(err: _Collector, prices: list[tuple[int, Price]]) -> None:
    ordered = sorted(prices, key=lambda item: item[1].start)
    for position, (index, price) in enumerate(ordered):
        with err.where(f"price {index + 1} (prices[{index}])"):
            if position > 0:
                previous_index, previous = ordered[position - 1]
                if previous.end is None or previous.end >= price.start:
                    err.add(
                        "from",
                        f"its range overlaps prices[{previous_index}], which runs "
                        f"{'without end' if previous.end is None else f'to {previous.end}'}",
                    )
                elif previous.end + timedelta(days=1) < price.start:
                    err.add(
                        "from",
                        f"leaves a gap after prices[{previous_index}], which ends on "
                        f"{previous.end}: no price would apply from "
                        f"{previous.end + timedelta(days=1)} to {price.start - timedelta(days=1)}",
                    )


def _check_bill_serials(
    err: _Collector, bills: list[tuple[int, Bill]], radiators: list[Radiator]
) -> None:
    """Each bill line names an allocator that was in service during the bill's period."""
    devices = {
        device.serial: (radiator, device) for radiator in radiators for device in radiator.devices
    }
    for index, bill in bills:
        for a_index, line in enumerate(bill.allocators):
            with err.where(f"bill {index + 1} (bills[{index}])"):
                found = devices.get(line.serial)
                if found is None:
                    err.add(
                        f"allocators[{a_index}].serial",
                        f'"{line.serial}" is not an allocator of any radiator',
                    )
                    continue
                _radiator, device = found
                if device.start > bill.end or (device.end is not None and device.end < bill.start):
                    err.add(
                        f"allocators[{a_index}].serial",
                        f'"{line.serial}" was not in service during the bill\'s period',
                    )


# --- The rest ---------------------------------------------------------------------------------

_ADVANCE_KEYS: Final = {"monthly", "consumption_share", "includes_hot_water"}
_OUTDOOR_KEYS: Final = {"means", "months", "entity"}
_ENTITY_ID: Final = re.compile(r"^(sensor|input_number|number)\.[a-z0-9_]+$")
_MONTH_VALUE_KEYS: Final = {"mean", "degree_days"}
_REMINDER_KEYS: Final = {"day", "time"}
_READINGS_KEYS: Final = {"by", "max_units_per_day"}
_COOLING_KEYS: Final = {"rooms", "prices", "price_entity", "verified", "margin"}
_COOLING_ROOM_KEYS: Final = {"room", "energy", "rated_input", "outdoor_temperature"}
_ENERGY_PRICE_KEYS: Final = {"from", "to", "price_per_kwh"}
_SENSOR_ID: Final = re.compile(r"^sensor\.[a-z0-9_]+$")
_MAX_RATED_INPUT: Final = Fraction(20)
_ELECTRICITY_KEYS: Final = {"devices", "prices", "price_entity"}
_DEVICE_KEYS: Final = {"id", "name", "energy", "max_power"}
# In watts: below the first a value in kW was meant, above the second no plug carries it.
_MIN_DEVICE_POWER: Final = Fraction(10)
_MAX_DEVICE_POWER: Final = Fraction(20000)
OWN_PRICE_ENTITY: Final = "sensor.cave_costs_electricity_price"
"""The price the devices' configuration publishes (concept section 15.9)."""
_TOP_KEYS: Final = {
    "version",
    "reference_date",
    "display_restarts",
    "rooms",
    "radiators",
    "bills",
    "prices",
    "advance_payment",
    "outdoor_temperatures",
    "reminder",
    "readings",
    "radio",
    "cooling",
    "electricity",
    "changes",
}
_CHANGE_KEYS: Final = {"date", "rooms", "what"}
MAX_CHANGES: Final = 50
MAX_WHAT: Final = 80
_RADIO_KEYS: Final = {"driver"}


def _radio(err: _Collector, value: object, radiators: list[Radiator]) -> Radio | None:
    """The ``radio`` block: the driver, and serial numbers that a radio telegram can carry."""
    data = _mapping(err, "radio", value)
    if data is None:
        return None
    _unknown_keys(err, "radio.", data, _RADIO_KEYS)
    driver = data.get("driver")
    if not _required(err, data, "radio.", "driver"):
        return None
    if driver not in RADIO_DRIVERS:
        err.add(
            "radio.driver",
            f'must be "qcaloric" (QUNDIS Q caloric), the driver the radio path knows, but is '
            f"{_describe(driver)}",
        )
        return None
    for radiator in radiators:
        with err.where(f'radiator "{radiator.id}"'):
            for device in radiator.devices:
                if not _RADIO_SERIAL.fullmatch(device.serial):
                    err.add(
                        "allocator.serial"
                        if device.index == 0
                        else f"exchanges[{device.index - 1}].serial",
                        f'"{device.serial}" cannot be received by radio: with radio, a serial '
                        "number is the eight digits the allocator sends",
                    )
    return Radio(driver=driver)


def _temperature(err: _Collector, path: str, value: object) -> Fraction | None:
    number = _number(value)
    if number is None or not -50 <= number <= 50:
        err.add(path, f"must be a temperature in °C between -50 and 50, but is {_describe(value)}")
        return None
    return number


def _advance(err: _Collector, value: object) -> Advance | None:
    data = _mapping(err, "advance_payment", value)
    if data is None:
        return None
    _unknown_keys(err, "advance_payment.", data, _ADVANCE_KEYS)
    monthly = (
        _amount(
            err,
            "advance_payment.monthly",
            data.get("monthly"),
            what="the monthly heating advance payment in euros",
            positive=True,
        )
        if _required(err, data, "advance_payment.", "monthly")
        else None
    )
    share = DEFAULT_CONSUMPTION_SHARE
    if data.get("consumption_share") is not None:
        raw = _number(data["consumption_share"])
        if raw is None or not 0 < raw <= 1:
            err.add(
                "advance_payment.consumption_share",
                f"must be a share above 0 and at most 1, such as 0.7, but is "
                f"{_describe(data['consumption_share'])}",
            )
        else:
            share = raw
    hot_water = data.get("includes_hot_water", False)
    if not isinstance(hot_water, bool):
        err.add(
            "advance_payment.includes_hot_water",
            f"must be true or false, but is {_describe(hot_water)}",
        )
        hot_water = False
    return None if monthly is None else Advance(monthly, share, hot_water)


def _outdoor(err: _Collector, value: object) -> Outdoor:
    data = _mapping(err, "outdoor_temperatures", value)
    if data is None:
        return Outdoor()
    _unknown_keys(err, "outdoor_temperatures.", data, _OUTDOOR_KEYS)
    means: dict[int, Fraction] = {}
    raw_means = data.get("means")
    if raw_means is not None:
        checked: dict[Any, Any] | None = _mapping(err, "outdoor_temperatures.means", raw_means)
        for key, raw in (checked or {}).items():
            path = f"outdoor_temperatures.means.{key}"
            if isinstance(key, bool) or not isinstance(key, int) or not 1 <= key <= 12:
                err.add(path, f"the month must be a number from 1 to 12, but is {_describe(key)}")
                continue
            mean = _temperature(err, path, raw)
            if mean is not None:
                means[key] = mean
    months: dict[tuple[int, int], MonthValue] = {}
    raw_months = data.get("months")
    if raw_months is not None:
        checked = _mapping(err, "outdoor_temperatures.months", raw_months)
        for key, raw in (checked or {}).items():
            path = f"outdoor_temperatures.months.{key}"
            match = _YEAR_MONTH.fullmatch(key) if isinstance(key, str) else None
            if match is None or not 1 <= int(match.group(2)) <= 12:
                err.add(
                    path, f'the month must be written "YYYY-MM" in quotes, but is {_describe(key)}'
                )
                continue
            entry = _mapping(err, path, raw)
            if entry is None:
                continue
            _unknown_keys(err, f"{path}.", entry, _MONTH_VALUE_KEYS)
            if ("mean" in entry) == ("degree_days" in entry):
                err.add(
                    path,
                    "must give either a mean temperature (mean) or DWD's degree-days (degree_days)",
                )
                continue
            if "mean" in entry:
                mean = _temperature(err, f"{path}.mean", entry["mean"])
                if mean is not None:
                    months[(int(match.group(1)), int(match.group(2)))] = MonthValue(mean=mean)
            else:
                degree_days = _amount(
                    err,
                    f"{path}.degree_days",
                    entry["degree_days"],
                    what="DWD's degree-days of the month",
                )
                if degree_days is not None:
                    months[(int(match.group(1)), int(match.group(2)))] = MonthValue(
                        degree_days=degree_days
                    )
    entity = data.get("entity")
    if entity is not None and (not isinstance(entity, str) or not _ENTITY_ID.fullmatch(entity)):
        err.add(
            "outdoor_temperatures.entity",
            "must be the entity ID of a sensor, number or input_number entity, such as "
            f"sensor.outdoor_temperature, but is {_describe(entity)}",
        )
        entity = None
    return Outdoor(means, months, entity)


def _reminder(err: _Collector, value: object) -> Reminder:
    if value is False:
        return Reminder(day=None)
    data = _mapping(err, "reminder", value)
    if data is None:
        return Reminder()
    _unknown_keys(err, "reminder.", data, _REMINDER_KEYS)
    day = data.get("day", 1)
    if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 28:
        err.add("reminder.day", f"must be a day of the month from 1 to 28, but is {_describe(day)}")
        day = 1
    at = time(9, 0)
    if data.get("time") is not None:
        raw = data["time"]
        match = _TIME.fullmatch(raw.strip()) if isinstance(raw, str) else None
        if match is None or int(match.group(1)) > 23 or int(match.group(2)) > 59:
            err.add(
                "reminder.time",
                f'must be a time such as "09:00" in quotes, but is {_describe(raw)}',
            )
        else:
            at = time(int(match.group(1)), int(match.group(2)))
    return Reminder(day, at)


def _entity(
    err: _Collector, path: str, value: object, pattern: re.Pattern[str], what: str
) -> str | None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        err.add(path, f"must be the entity ID of {what}, but is {_describe(value)}")
        return None
    return value


def _not_cooled(room: str, cooled: Mapping[str, str]) -> str:
    if not cooled:
        return (
            f'"{room}" is not a cooled room: no cooling.yaml is applied with the costs, or it '
            "has no room, so the unit's electricity would not be counted"
        )
    rooms = ", ".join(f'"{known}"' for known in cooled)
    return f'"{room}" is not a cooled room of cooling.yaml, whose rooms are {rooms}'


def _cooling_room(
    err: _Collector, index: int, value: object, cooled: Mapping[str, str] | None
) -> CoolingRoom | None:
    path = f"cooling.rooms[{index}]"
    with err.where(f"cooled room {index + 1} ({path})"):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _COOLING_ROOM_KEYS)
        room = _id(err, "room", data.get("room")) if _required(err, data, "", "room") else None
        if room is not None and cooled is not None and room not in cooled:
            err.add("room", _not_cooled(room, cooled))
            room = None
        energy = (
            _entity(
                err,
                "energy",
                data.get("energy"),
                _SENSOR_ID,
                "the unit's energy counter, a sensor such as "
                "sensor.air_conditioner_total_energy_consumption",
            )
            if _required(err, data, "", "energy")
            else None
        )
        rated = (
            _amount(
                err,
                "rated_input",
                data.get("rated_input"),
                what="the unit's rated power input in kW, such as 1.5",
                positive=True,
            )
            if _required(err, data, "", "rated_input")
            else None
        )
        if rated is not None and rated > _MAX_RATED_INPUT:
            err.add(
                "rated_input",
                f"must be in kW, at most {_MAX_RATED_INPUT}, but is "
                f"{_describe(data['rated_input'])} (a value in W? 1500 W is 1.5 kW)",
            )
            rated = None
        outdoor = None
        if data.get("outdoor_temperature") is not None:
            outdoor = _entity(
                err,
                "outdoor_temperature",
                data["outdoor_temperature"],
                _ENTITY_ID,
                "a sensor, number or input_number entity, such as "
                "sensor.air_conditioner_outdoor_temperature",
            )
        if room is None or energy is None or rated is None:
            return None
        return CoolingRoom(room, energy, rated, outdoor)


def _energy_price(
    err: _Collector, index: int, value: object, section: str = "cooling"
) -> EnergyPrice | None:
    path = f"{section}.prices[{index}]"
    with err.where(f"electricity price {index + 1} ({path})"):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _ENERGY_PRICE_KEYS)
        start = _date(err, "from", data.get("from")) if _required(err, data, "", "from") else None
        end = _date(err, "to", data["to"]) if data.get("to") is not None else None
        price = (
            _amount(
                err,
                "price_per_kwh",
                data.get("price_per_kwh"),
                what="the electricity price per kWh in euros",
                positive=True,
            )
            if _required(err, data, "", "price_per_kwh")
            else None
        )
        if start is None or price is None:
            return None
        if end is not None and end < start:
            err.add("to", f"{end} is before the range's start {start}")
            return None
        return EnergyPrice(start, end, price)


def _check_energy_prices(
    err: _Collector, prices: list[tuple[int, EnergyPrice]], section: str = "cooling"
) -> None:
    ordered = sorted(prices, key=lambda item: item[1].start)
    for position, (index, price) in enumerate(ordered):
        if position == 0:
            continue
        with err.where(f"electricity price {index + 1} ({section}.prices[{index}])"):
            previous_index, previous = ordered[position - 1]
            if previous.end is None or previous.end >= price.start:
                err.add(
                    "from",
                    f"its range overlaps {section}.prices[{previous_index}], which runs "
                    f"{'without end' if previous.end is None else f'to {previous.end}'}",
                )
            elif previous.end + timedelta(days=1) < price.start:
                err.add(
                    "from",
                    f"leaves a gap after {section}.prices[{previous_index}], which ends on "
                    f"{previous.end}: no price would apply from "
                    f"{previous.end + timedelta(days=1)} to {price.start - timedelta(days=1)}",
                )


def _cooling(err: _Collector, value: object, cooled: Mapping[str, str] | None) -> Cooling | None:
    data = _mapping(err, "cooling", value)
    if data is None:
        return None
    _unknown_keys(err, "cooling.", data, _COOLING_KEYS)
    raw_rooms = data.get("rooms")
    if not isinstance(raw_rooms, list) or not raw_rooms:
        err.add("cooling.rooms", "must list at least one cooled room with its energy counter")
        raw_rooms = []
    rooms: list[CoolingRoom] = []
    for index, raw in enumerate(raw_rooms):
        room = _cooling_room(err, index, raw, cooled)
        if room is None:
            continue
        if any(other.room == room.room for other in rooms):
            err.add(f"cooling.rooms[{index}].room", f'"{room.room}" is named twice')
            continue
        if any(other.energy == room.energy for other in rooms):
            err.add(
                f"cooling.rooms[{index}].energy",
                f"{room.energy} is already another room's energy counter",
            )
            continue
        rooms.append(room)
    prices: list[tuple[int, EnergyPrice]] = []
    for index, raw in enumerate(_list(err, "cooling.prices", data.get("prices"))):
        price = _energy_price(err, index, raw)
        if price is not None:
            prices.append((index, price))
    _check_energy_prices(err, prices)
    price_entity = None
    if data.get("price_entity") is not None:
        price_entity = _entity(
            err,
            "cooling.price_entity",
            data["price_entity"],
            _ENTITY_ID,
            "a sensor, number or input_number entity holding the price per kWh in euros",
        )
        if prices:
            err.add(
                "cooling.price_entity",
                "and cooling.prices cannot both be given: the price comes from one of them",
            )
    verified = (
        _date(err, "cooling.verified", data["verified"])
        if data.get("verified") is not None
        else None
    )
    margin = DEFAULT_MARGIN
    if data.get("margin") is not None:
        raw = _number(data["margin"])
        if raw is None or not 1 <= raw <= 5:
            err.add(
                "cooling.margin",
                f"must be a number from 1 to 5, such as 1.5, but is {_describe(data['margin'])}",
            )
        else:
            margin = raw
    return Cooling(
        tuple(rooms),
        tuple(price for _, price in sorted(prices, key=lambda item: item[1].start)),
        price_entity,
        verified,
        margin,
    )


def _device(err: _Collector, index: int, value: object) -> ElectricDevice | None:
    path = f"electricity.devices[{index}]"
    with err.where(f"device {index + 1} ({path})"):
        data = _mapping(err, "", value)
        if data is None:
            return None
        _unknown_keys(err, "", data, _DEVICE_KEYS)
        device_id = _id(err, "id", data.get("id")) if _required(err, data, "", "id") else None
        name = _text(err, "name", data.get("name")) if _required(err, data, "", "name") else None
        energy = (
            _entity(
                err,
                "energy",
                data.get("energy"),
                _SENSOR_ID,
                "the plug's energy counter, a sensor such as sensor.dryer_plug_energy",
            )
            if _required(err, data, "", "energy")
            else None
        )
        power = (
            _amount(
                err,
                "max_power",
                data.get("max_power"),
                what="the most the device draws in W, such as 2300",
                positive=True,
            )
            if _required(err, data, "", "max_power")
            else None
        )
        if power is not None and not _MIN_DEVICE_POWER <= power <= _MAX_DEVICE_POWER:
            err.add(
                "max_power",
                f"must be in W, from {_MIN_DEVICE_POWER} to {_MAX_DEVICE_POWER}, but is "
                f"{_describe(data['max_power'])} (a value in kW? 2.3 kW is 2300 W)",
            )
            power = None
        if device_id is None or name is None or energy is None or power is None:
            return None
        return ElectricDevice(device_id, name, energy, power)


def _electricity(
    err: _Collector,
    value: object,
    taken: Mapping[str, str],
    cooling: Cooling | None,
) -> Electricity | None:
    """``taken`` are the ids a device may not take, each with what has it."""
    data = _mapping(err, "electricity", value)
    if data is None:
        return None
    _unknown_keys(err, "electricity.", data, _ELECTRICITY_KEYS)
    raw_devices = data.get("devices")
    if not isinstance(raw_devices, list) or not raw_devices:
        err.add("electricity.devices", "must list at least one device with its energy counter")
        raw_devices = []
    counters = {
        room.energy: "the cooling's" for room in (cooling.rooms if cooling is not None else ())
    }
    devices: list[ElectricDevice] = []
    for index, raw in enumerate(raw_devices):
        device = _device(err, index, raw)
        if device is None:
            continue
        if any(other.id == device.id for other in devices):
            err.add(f"electricity.devices[{index}].id", f'"{device.id}" is another device\'s id')
            continue
        if device.id in taken:
            err.add(
                f"electricity.devices[{index}].id",
                f'"{device.id}" is {taken[device.id]}; a device needs an id of its own',
            )
            continue
        if device.energy in counters:
            err.add(
                f"electricity.devices[{index}].energy",
                f"{device.energy} is already {counters[device.energy]} energy counter",
            )
            continue
        counters[device.energy] = "another device's"
        devices.append(device)
    prices: list[tuple[int, EnergyPrice]] = []
    for index, raw in enumerate(_list(err, "electricity.prices", data.get("prices"))):
        price = _energy_price(err, index, raw, "electricity")
        if price is not None:
            prices.append((index, price))
    _check_energy_prices(err, prices, "electricity")
    price_entity = None
    if data.get("price_entity") is not None:
        price_entity = _entity(
            err,
            "electricity.price_entity",
            data["price_entity"],
            _ENTITY_ID,
            "a sensor, number or input_number entity holding the price per kWh in euros",
        )
        if price_entity == OWN_PRICE_ENTITY:
            err.add(
                "electricity.price_entity",
                f"{OWN_PRICE_ENTITY} is the price these devices publish, not a price of yours",
            )
        if prices:
            err.add(
                "electricity.price_entity",
                "and electricity.prices cannot both be given: the price comes from one of them",
            )
    return Electricity(
        tuple(devices),
        tuple(price for _, price in sorted(prices, key=lambda item: item[1].start)),
        price_entity,
    )


def _what(err: _Collector, value: object) -> str | None:
    text = _text(err, "what", value, what="one line that says what was changed")
    if text is None:
        return None
    if len(text.splitlines()) > 1 or any(unicodedata.category(c) == "Cc" for c in text):
        err.add("what", f"must be one line, but is {_describe(text)}")
        return None
    if len(text) > MAX_WHAT:
        err.add("what", f"must be at most {MAX_WHAT} characters, but has {len(text)}")
        return None
    return text


def _changed_rooms(err: _Collector, value: object, heated: set[str]) -> tuple[str, ...] | None:
    """The rooms of a change; ``None`` when they cannot be used."""
    if value is None:
        return ()
    if not isinstance(value, list) or not value:
        err.add(
            "rooms",
            "must be a list of rooms, or be left out for the whole flat, "
            f"but is {_describe(value)}",
        )
        return None
    found: list[str] = []
    valid = True
    for index, room in enumerate(value):
        if not isinstance(room, str) or room not in heated:
            known = ", ".join(sorted(heated))
            err.add(
                f"rooms[{index}]",
                f"{_describe(room)} is not a room of this file with a radiator; these have one: "
                f"{known}",
            )
            valid = False
        else:
            found.append(room)
    return tuple(found) if valid else None


def _changes(err: _Collector, value: object, radiators: list[Radiator]) -> tuple[Change, ...]:
    raw_changes = _list(err, "changes", value)
    if len(raw_changes) > MAX_CHANGES:
        err.add("changes", f"lists {len(raw_changes)} changes; at most {MAX_CHANGES} are kept")
    heated = {radiator.room for radiator in radiators}
    named: set[tuple[date, str]] = set()
    changes: list[Change] = []
    for index, raw in enumerate(raw_changes):
        with err.where(f"change {index + 1} (changes[{index}])"):
            data = _mapping(err, "", raw)
            if data is None:
                continue
            _unknown_keys(err, "", data, _CHANGE_KEYS)
            day: date | None = None
            if _required(err, data, "", "date"):
                raw_day = data["date"]
                if isinstance(raw_day, datetime):
                    err.add("date", f"must be a day without a time, but is {raw_day}")
                else:
                    day = _date(err, "date", raw_day)
            what = _what(err, data.get("what")) if _required(err, data, "", "what") else None
            rooms = _changed_rooms(err, data.get("rooms"), heated)
            if day is None or rooms is None:
                continue
            twice = []
            for room in rooms or sorted(heated):
                if (day, room) in named:
                    twice.append(room)
                named.add((day, room))
            if twice:
                names = ", ".join(f'"{room}"' for room in dict.fromkeys(twice))
                err.add(
                    "rooms",
                    f"{names}: named twice for {day}; a change without rooms names every room",
                )
            elif what is not None:
                changes.append(Change(day, what, rooms))
    return tuple(sorted(changes, key=lambda change: change.day))


def parse(
    data: object, heating: Mapping[str, str], cooled: Mapping[str, str] | None = None
) -> CostsConfig:
    """Validate parsed YAML against the heating's rooms and, unless ``cooled`` is ``None``,
    each room of ``cooling.rooms`` against the cooled rooms. Raises ConfigError on any problem."""
    if data is None:
        raise ConfigError(['the file is empty; it needs at least "version: 1"'])
    if not isinstance(data, dict):
        raise ConfigError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ConfigError([f'field "version": must be a whole number, but is {version!r}'])
    if not 1 <= version <= CURRENT_VERSION:
        raise ConfigError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"versions 1 to {CURRENT_VERSION}"
            ]
        )
    err = _Collector()
    _unknown_keys(err, "", data, _TOP_KEYS)

    reference = (
        _reference_date(err, data.get("reference_date"))
        if _required(err, data, "", "reference_date")
        else None
    )
    display_restarts = data.get("display_restarts", True)
    if not isinstance(display_restarts, bool):
        err.add(
            "display_restarts",
            f"must be true or false, but is {_describe(display_restarts)}",
        )
    rooms = _rooms(err, data.get("rooms"), heating)

    radiators: list[Radiator] = []
    raw_radiators = data.get("radiators")
    if not isinstance(raw_radiators, list) or not raw_radiators:
        err.add("radiators", "must list at least one radiator with its allocator")
        raw_radiators = []
    for index, raw in enumerate(raw_radiators):
        radiator = _radiator(err, index, raw)
        if radiator is not None:
            radiators.append(radiator)

    serials: dict[str, str] = {}
    radiator_ids: set[str] = set()
    for index, radiator in enumerate(radiators):
        with err.where(f'radiator "{radiator.id}"'):
            if radiator.id in radiator_ids:
                err.add("id", f'"{radiator.id}" is used by another radiator')
            if radiator.id == HOME or radiator.id in rooms or radiator.id in heating:
                err.add(
                    "id", f'"{radiator.id}" is the id of a room; a radiator needs an id of its own'
                )
            radiator_ids.add(radiator.id)
            if radiator.room in (HOME, BASE):
                err.add(
                    "room",
                    f'"{radiator.room}" is reserved for the whole flat; give the room another id '
                    "in heating.yaml",
                )
            elif radiator.room not in heating and radiator.room not in rooms:
                err.add(
                    "room",
                    f'"{radiator.room}" is neither a room of the applied heating.yaml nor declared '
                    "under rooms as a room of its own",
                )
            elif radiator.room not in rooms:
                rooms[radiator.room] = Room(radiator.room, heating[radiator.room])
            for device in radiator.devices:
                if (
                    device.serial in serials
                    and serials[device.serial] != f"{radiator.id}#{device.index}"
                ):
                    err.add(
                        "allocator.serial"
                        if device.index == 0
                        else f"exchanges[{device.index - 1}].serial",
                        f'"{device.serial}" is already the serial number of another allocator',
                    )
                serials.setdefault(device.serial, f"{radiator.id}#{device.index}")
        del index

    bills: list[tuple[int, Bill]] = []
    for index, raw in enumerate(_list(err, "bills", data.get("bills"))):
        bill = _bill(err, index, raw, reference)
        if bill is not None:
            bills.append((index, bill))
    _check_bills(err, bills)
    _check_bill_serials(err, bills, radiators)

    prices: list[tuple[int, Price]] = []
    for index, raw in enumerate(_list(err, "prices", data.get("prices"))):
        price = _price(err, index, raw)
        if price is not None:
            prices.append((index, price))
    _check_prices(err, prices)

    advance = (
        _advance(err, data["advance_payment"]) if data.get("advance_payment") is not None else None
    )
    outdoor = (
        _outdoor(err, data["outdoor_temperatures"])
        if data.get("outdoor_temperatures") is not None
        else Outdoor()
    )
    reminder = (
        _reminder(err, data["reminder"])
        if "reminder" in data and data["reminder"] is not None
        else Reminder()
    )

    readings_by = "notification"
    max_per_day = DEFAULT_MAX_UNITS_PER_DAY
    if data.get("readings") is not None:
        readings = _mapping(err, "readings", data["readings"]) or {}
        _unknown_keys(err, "readings.", readings, _READINGS_KEYS)
        if "by" in readings:
            if readings["by"] not in READINGS_BY:
                err.add(
                    "readings.by",
                    f'must be "notification" or "dashboard", but is {_describe(readings["by"])}',
                )
            else:
                readings_by = readings["by"]
        if readings.get("max_units_per_day") is not None:
            bound = _amount(
                err,
                "readings.max_units_per_day",
                readings["max_units_per_day"],
                what="the most units a day that is plausible",
                positive=True,
            )
            if bound is not None:
                max_per_day = bound

    radio = _radio(err, data["radio"], radiators) if data.get("radio") is not None else None
    cooling = _cooling(err, data["cooling"], cooled) if data.get("cooling") is not None else None
    electricity = None
    if data.get("electricity") is not None:
        taken = {HOME: "reserved for the whole flat", BASE: "reserved for the base share"}
        cooled_ids = {room.room for room in cooling.rooms} if cooling is not None else set()
        for room_id in (*heating, *rooms, *cooled_ids, *(cooled or {})):
            taken.setdefault(room_id, "the id of a room")
        for radiator_id in radiator_ids:
            taken.setdefault(radiator_id, "the id of a radiator")
        electricity = _electricity(err, data["electricity"], taken, cooling)

    changes = _changes(err, data.get("changes"), radiators)

    if err.errors:
        raise ConfigError(err.errors)
    assert reference is not None  # noqa: S101  (an error was collected otherwise)
    # Rooms in a fixed order: those of heating.yaml first, in its order, then the costs' own.
    order = {room_id: position for position, room_id in enumerate(heating)}
    ordered_rooms = sorted(
        rooms.values(), key=lambda room: (room.own, order.get(room.id, 0), room.id)
    )
    return CostsConfig(
        version=version,
        reference_date=reference,
        radiators=tuple(radiators),
        rooms=tuple(ordered_rooms),
        bills=tuple(bill for _, bill in sorted(bills, key=lambda item: item[1].start)),
        prices=tuple(price for _, price in sorted(prices, key=lambda item: item[1].start)),
        advance=advance,
        outdoor=outdoor,
        reminder=reminder,
        readings_by=readings_by,
        max_units_per_day=max_per_day,
        radio=radio,
        cooling=cooling,
        electricity=electricity,
        changes=changes,
        display_restarts=display_restarts,
    )
