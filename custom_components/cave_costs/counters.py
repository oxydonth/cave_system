"""The two counters per room of concept section 15.7: degree-hours and hours with radiators wanted
on, kept hour by hour.

Pure: no Home Assistant import. The integration feeds it what the heating's contracts show
(concept section 5.2): the room's reason (``sensor.cave_<room>_reason``), its target (the
attribute ``temperature`` of ``climate.cave_<room>``) and its schedule temperatures
(``number.cave_<room>_comfort_temperature``, ``number.cave_<room>_eco_temperature`` and
``number.cave_away_temperature``). Between two observations the room's state is held, and the
time is cut at every full hour into the hour's record.

**The heating weight** of an instant is the room's target minus the outdoor temperature, while
the reason is one of ``comfort``, ``preheat`` (concept section 5.9: the comfort target, earlier),
``eco``, ``away``, ``boost`` and ``override`` and only when positive; nothing during ``summer``,
``room_off`` and ``window``. Its integral over an hour is the hour's degree-hours.

**An hour's record** keeps, besides its degree-hours and the hours wanted on, what the calculator
needs to compute the hour again with other targets: the hours and the mean target of each reason
that wants the radiators on, the mean schedule temperatures, and the mean outdoor temperature with
the share of the hour for which it was a real value (an entity or a month the owner entered)
rather than the table's long-term mean.

**Across a restart** the records and the last state of each room are stored with the moment up to
which they count (``until``). After a restart the time since ``until`` is counted with the state
last seen: the thermostats keep the target they last received while Home Assistant is down, so
that is what heated. So a restart neither loses an hour nor counts one twice.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

# The heating's reasons with the radiators wanted on (concept section 5.3), the mould protection's
# ``mould`` (section 5.12) and the holiday's ``holiday`` and ``warmup`` (section 5.11) among them.
WANTED_ON: Final = frozenset(
    {"comfort", "preheat", "eco", "away", "boost", "override", "mould", "holiday", "warmup"}
)
SETPOINTS: Final = ("comfort", "eco", "away")
HOUR: Final = timedelta(hours=1)

type OutdoorSource = Callable[[datetime], tuple[float, bool]]
"""The outdoor temperature at an instant, and whether it is a real value (not a long-term mean)."""


def hour_key(instant: datetime) -> int:
    """The hour an instant lies in, as whole hours since 1970 (UTC)."""
    return int(instant.timestamp() // 3600)


def hour_start(key: int) -> datetime:
    return datetime.fromtimestamp(key * 3600, UTC)


@dataclass(frozen=True, slots=True)
class Observed:
    """A room's state as the heating's contracts show it; ``None`` where unknown."""

    reason: str | None = None
    target: float | None = None
    comfort: float | None = None
    eco: float | None = None
    away: float | None = None

    def to_json(self) -> list[Any]:
        return [self.reason, self.target, self.comfort, self.eco, self.away]

    @classmethod
    def from_json(cls, data: Any) -> Observed:
        reason, target, comfort, eco, away = (list(data) + [None] * 5)[:5]
        return cls(reason, target, comfort, eco, away)


@dataclass(slots=True)
class Hour:
    """One room's record of one hour; durations in hours, temperatures in °C."""

    degree_hours: float = 0.0
    on: float = 0.0
    """Hours with the radiators wanted on."""
    seen: float = 0.0
    """Hours counted (the whole hour, once it is complete)."""
    outdoor_sum: float = 0.0
    """The outdoor temperature times the hours it held."""
    real: float = 0.0
    """Hours whose outdoor temperature was a real value."""
    reasons: dict[str, list[float]] = field(default_factory=dict)
    """Per reason that wants the radiators on: [hours, target times hours]."""
    setpoints: dict[str, list[float]] = field(default_factory=dict)
    """Per schedule temperature: [hours it was known, value times hours]."""

    @property
    def outdoor(self) -> float | None:
        return self.outdoor_sum / self.seen if self.seen else None

    def setpoint(self, name: str) -> float | None:
        hours, total = self.setpoints.get(name, (0.0, 0.0))
        return total / hours if hours else None

    def reason_hours(self, reason: str) -> tuple[float, float | None]:
        """Hours of a reason and its mean target."""
        hours, total = self.reasons.get(reason, (0.0, 0.0))
        return hours, (total / hours if hours else None)

    def add(self, state: Observed, hours: float, outdoor: float, real: bool) -> None:
        self.seen += hours
        self.outdoor_sum += outdoor * hours
        if real:
            self.real += hours
        for name in SETPOINTS:
            value = getattr(state, name)
            if value is not None:
                known = self.setpoints.setdefault(name, [0.0, 0.0])
                known[0] += hours
                known[1] += value * hours
        if state.reason in WANTED_ON and state.target is not None:
            self.on += hours
            self.degree_hours += max(state.target - outdoor, 0.0) * hours
            entry = self.reasons.setdefault(state.reason, [0.0, 0.0])
            entry[0] += hours
            entry[1] += state.target * hours

    def encode(self) -> str:
        """One compact line: ``dh on seen outdoor_sum real|reason hours target_hours,...|setpoint
        hours value_hours,...``; a few dozen bytes an hour instead of a nested structure."""

        def pairs(values: Mapping[str, list[float]]) -> str:
            return ",".join(f"{key} {_number(a)} {_number(b)}" for key, (a, b) in values.items())

        head = " ".join(
            _number(value)
            for value in (self.degree_hours, self.on, self.seen, self.outdoor_sum, self.real)
        )
        return f"{head}|{pairs(self.reasons)}|{pairs(self.setpoints)}"

    @classmethod
    def decode(cls, text: str) -> Hour:
        head, reasons, setpoints = text.split("|")
        degree_hours, on, seen, outdoor_sum, real = (float(part) for part in head.split())

        def pairs(part: str) -> dict[str, list[float]]:
            found: dict[str, list[float]] = {}
            for item in filter(None, part.split(",")):
                key, a, b = item.split()
                found[key] = [float(a), float(b)]
            return found

        return cls(degree_hours, on, seen, outdoor_sum, real, pairs(reasons), pairs(setpoints))


def _number(value: float) -> str:
    """A number in at most five decimals, without trailing zeros."""
    text = f"{value:.5f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


class Counters:
    """Every room's hours, the last state seen and the moment up to which they count."""

    def __init__(self) -> None:
        self.hours: dict[str, dict[int, Hour]] = {}
        self.last: dict[str, Observed] = {}
        self.until: datetime | None = None
        self._totals: dict[str, list[float]] = {}
        self._encoded: dict[str, dict[int, str]] = {}
        """Closed hours already encoded: an hour before ``until``'s hour never changes again."""

    # --- what the sensors show ------------------------------------------------------------------

    def degree_hours(self, room: str) -> float:
        return self._totals.get(room, [0.0, 0.0])[0]

    def heating_hours(self, room: str) -> float:
        return self._totals.get(room, [0.0, 0.0])[1]

    def first(self, room: str) -> datetime | None:
        """The start of the room's first counted hour."""
        hours = self.hours.get(room)
        return hour_start(min(hours)) if hours else None

    # --- counting -------------------------------------------------------------------------------

    def start(self, rooms: Iterable[str], now: datetime, outdoor: OutdoorSource) -> None:
        """Begin, or after a restart continue: the time since ``until`` is counted with the
        state last seen. Rooms not seen before begin now, with nothing known."""
        for room in rooms:
            self.hours.setdefault(room, {})
            self.last.setdefault(room, Observed())
        if self.until is None:
            self.until = now
        self.advance(now, outdoor)

    def observe(self, room: str, state: Observed, at: datetime, outdoor: OutdoorSource) -> None:
        """The room shows ``state`` from ``at`` on."""
        self.advance(at, outdoor)
        self.hours.setdefault(room, {})
        self.last[room] = state

    def advance(self, until: datetime, outdoor: OutdoorSource) -> None:
        """Count every room's last state up to ``until``, cut at the full hours. The outdoor
        temperature is taken at the start of each piece: the table changes only at a month's
        first hour, and the integration calls this before an outdoor entity changes."""
        if self.until is None:
            self.until = until
            return
        start = self.until
        if until <= start:
            return
        piece = start
        while piece < until:
            key = hour_key(piece)
            end = min(hour_start(key) + HOUR, until)
            hours = (end - piece) / HOUR
            temperature, real = outdoor(piece)
            for room, state in self.last.items():
                record = self.hours.setdefault(room, {}).setdefault(key, Hour())
                before_dh, before_on = record.degree_hours, record.on
                record.add(state, hours, temperature, real)
                totals = self._totals.setdefault(room, [0.0, 0.0])
                totals[0] += record.degree_hours - before_dh
                totals[1] += record.on - before_on
            piece = end
        self.until = until

    # --- storage --------------------------------------------------------------------------------

    def to_json(self) -> dict[str, Any]:
        """A snapshot to store: plain strings only, so that Home Assistant can encode it away
        from the event loop. Closed hours are encoded once and reused."""
        current = hour_key(self.until) if self.until else None
        hours: dict[str, dict[str, str]] = {}
        for room, records in self.hours.items():
            cache = self._encoded.setdefault(room, {})
            encoded: dict[str, str] = {}
            for key in sorted(records):
                text = cache.get(key)
                if text is None:
                    text = records[key].encode()
                    if current is not None and key < current:
                        cache[key] = text
                encoded[str(key)] = text
            hours[room] = encoded
        return {
            "until": self.until.isoformat() if self.until else None,
            "last": {room: state.to_json() for room, state in self.last.items()},
            "hours": hours,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any] | None) -> Counters:
        counters = cls()
        if not data:
            return counters
        until = data.get("until")
        counters.until = datetime.fromisoformat(until) if until else None
        counters.last = {
            room: Observed.from_json(state) for room, state in (data.get("last") or {}).items()
        }
        for room, hours in (data.get("hours") or {}).items():
            records = {int(key): Hour.decode(value) for key, value in hours.items()}
            counters.hours[room] = records
            counters._totals[room] = [
                sum(record.degree_hours for record in records.values()),
                sum(record.on for record in records.values()),
            ]
        return counters


def replay(
    changes: Iterable[tuple[str, datetime, Observed]],
    until: datetime,
    outdoor: OutdoorSource,
    rooms: Iterable[str] = (),
) -> Counters:
    """Counters fed a history of changes in time order: how the integration counts, for tests
    and for seasons generated by the simulators' room model."""
    counters = Counters()
    started = False
    for room, at, state in changes:
        if not started:
            counters.start(rooms, at, outdoor)
            started = True
        counters.observe(room, state, at, outdoor)
    if started:
        counters.advance(until, outdoor)
    return counters
