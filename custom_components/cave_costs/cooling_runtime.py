"""The cooling's costs at run time (rules K4, K8 and K10, work package 29).

Everything it computes comes from ``cooling.py``; this module only reads what Home Assistant
has: the hourly long-term statistics of each cooled room's energy counter, the price entity, the
cooling's climate entity and the outdoor unit's temperature. It writes nothing to them, to the
unit or to the cooling (rule K1).

**What it keeps** (rule K10), in the integration's own storage ``.storage/cave_costs.cooling``,
which every backup contains: per room and counter the hourly change as Home Assistant's
statistics give it, with the hours since the row before, and since which hour each counter is the
room's (``count_counters``); the price entity's values with the moment each began; and the hours
the unit cooled, for the calculator. The priced energy of every
day follows from these exactly, so it outlives a damaged database: rows that the database still
has replace the stored hours (so that a sum the owner corrected in the statistics counts), and
hours the database no longer has are kept as stored.

**The price entity** is logged only with a value that is a price: while it is missing, unknown,
unavailable or not a number, the last price holds, as an input that goes silent keeps its last
state (C11); so neither a restart before the entity has its state nor a short outage of it costs
an hour its euros. A value below zero is a price, as a dynamic tariff can briefly show one: the
hour's euros go down (rule K4 excludes no price). A value in another unit than EUR/kWh is a price
the entity no longer gives: pricing stops from that moment until it gives one again, and the
problem sensor says why; an entity that does not exist once Home Assistant has started is named
there too.

**The storage's version** is 2: version 1 kept the hourly changes per room, not per room and
counter. ``migrate_storage`` reads both layouts of version 1 (the per-room one of an early build of
work package 29 and the per-counter one it was released with), so no file of either is lost.

**When**: at the start, after a reload, and every hour at five past, when Home Assistant has
compiled the hour before (it does so at ten seconds past the hour). So the figures run up to the
last full hour.

**Its own statistic** per cooled room, ``cave_costs:<room>_cooling_energy`` in kWh, is the energy
counted by rule K8, hour by hour, for the costs view's daily and monthly bars; it is written anew
from the storage at every start where it is missing (rule K10), and from the first hour that
changed at every pass.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta, tzinfo
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_utc_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import cooling
from .const import COOLING_APPLIED_PARTS, DOMAIN
from .cooling import (
    Change,
    CoolingHours,
    CoolingQuestion,
    CoolingState,
    PriceTimeline,
    RoomFigures,
    Shown,
)
from .counters import hour_key, hour_start
from .schema import ConfigError, CoolingRoom, CostsConfig, cooling_rooms, read_file
from .stored import async_load, read_part

if TYPE_CHECKING:
    from .runtime import CostsRuntime

_LOGGER = logging.getLogger(__name__)

COOLING_STORAGE_KEY: Final = f"{DOMAIN}.cooling"
COOLING_STORAGE_VERSION: Final = 2
SAVE_DELAY_SECONDS: Final = 10
LOOKBACK: Final = timedelta(days=400)
"""How far back the statistics are read at every pass; older hours come from the storage."""
SYNC_MINUTE: Final = 5
ENERGY_UNITS: Final = frozenset({"Wh", "kWh", "MWh"})
PRICE_UNITS: Final = frozenset({"EUR/kWh", "€/kWh"})
COUNTING_STATE_CLASSES: Final = frozenset({"total_increasing", "total"})


def cooled_climate(room: str) -> str:
    """The cooling's climate entity of a cooled room (concept section 14.5)."""
    return f"climate.cave_cooling_{room}"


def energy_statistic(room: str) -> str:
    """The integration's own statistic of a room's counted cooling energy."""
    return f"{DOMAIN}:{room}_cooling_energy"


def read_cooled_rooms(config_dir: Path) -> dict[str, str] | None:
    """The applied ``cooling.yaml``'s rooms, id to name; ``None`` without the file. Blocking."""
    path = config_dir.joinpath(*COOLING_APPLIED_PARTS)
    if not path.is_file():
        return None
    try:
        return cooling_rooms(read_file(path))
    except ConfigError:
        return {}


def migrate_storage(
    version: int, data: dict[str, Any], energy: Mapping[str, str]
) -> dict[str, Any]:
    """What a storage file of an older ``version`` holds, in the layout of this one.

    Version 1 kept ``changes`` in two layouts: per room its hours (an early build of work package
    29), or per room and counter its hours (the release, which kept the version). A room's hours
    of the first layout become those of its counter in the cost configuration (``energy``: room
    to entity ID), the only counter a room had then; a room no longer configured is left out, as
    the next pass would read nothing for it. Everything else is the same in both versions.

    A per-room file migrated while the applied ``costs.yaml`` is invalid (no configuration, so
    ``energy`` is empty) loses its rooms' hours; nothing else is lost, as the next pass reads the
    counters' statistics of the last 400 days again."""
    if version != 1:
        raise NotImplementedError(f"storage version {version} is unknown")
    migrated = dict(data)
    changes: dict[str, Any] = {}
    for room, kept in (data.get("changes") or {}).items():
        if not isinstance(kept, dict):
            continue
        if all(isinstance(value, dict) for value in kept.values()):
            changes[room] = kept  # already per counter (or empty)
        elif room in energy:
            changes[room] = {energy[room]: kept}
    migrated["changes"] = changes
    return migrated


class _CoolingStore(Store[dict[str, Any]]):
    """The cooling's storage, which migrates a file of version 1 (``migrate_storage``)."""

    def __init__(self, hass: HomeAssistant, energy: Mapping[str, str]) -> None:
        super().__init__(hass, COOLING_STORAGE_VERSION, COOLING_STORAGE_KEY)
        self._energy = dict(energy)

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict[str, Any]
    ) -> dict[str, Any]:
        return migrate_storage(old_major_version, old_data, self._energy)


def _energy_of(config: CostsConfig | None) -> dict[str, str]:
    """Each costed room's energy counter: room to entity ID."""
    if config is None or config.cooling is None:
        return {}
    return {room.room: room.energy for room in config.cooling.rooms}


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except TypeError, ValueError:
        return None
    return number if number == number else None


class CoolingCosts:
    """The cooling's part of the cost integration."""

    def __init__(self, hass: HomeAssistant, owner: CostsRuntime, stored: dict[str, Any]) -> None:
        self.hass = hass
        self.owner = owner
        self.store: Store[dict[str, Any]] = _CoolingStore(hass, _energy_of(owner.config))
        self.changes: dict[str, dict[str, dict[int, Change]]] = {
            room: {
                energy: {int(hour): Change.from_json(value) for hour, value in hours.items()}
                for energy, hours in counters.items()
            }
            for room, counters in (stored.get("changes") or {}).items()
        }
        self.counters: dict[str, list[tuple[str, int | None]]] = {
            room: [(str(energy), None if since is None else int(since)) for energy, since in named]
            for room, named in (stored.get("counters") or {}).items()
        }
        self.price_log: list[tuple[float, Fraction | None]] = [
            (float(since), None if price is None else Fraction(price))
            for since, price in stored.get("price_log") or []
        ]
        self.hours = CoolingHours.from_json(stored.get("hours"))
        self.cooled_rooms: dict[str, str] | None = None
        self.figures: dict[str, RoomFigures] = {}
        self.shown: dict[tuple[str, str], Shown] = {}
        self.problems: list[str] = []
        self.entity_problems: dict[str, str] = {}
        self._counter_reasons: dict[str, str | None] = {}
        self._written: dict[str, list[tuple[int, Fraction]]] = {}
        self._unsubscribe: list[Callable[[], None]] = []
        self._stopped = False

    @classmethod
    async def async_load(cls, hass: HomeAssistant, owner: CostsRuntime) -> CoolingCosts:
        store = _CoolingStore(hass, _energy_of(owner.config))
        # A file or a part of one that cannot be read starts from its first-start value,
        # reported (``stored.py``).
        stored = await async_load(hass, DOMAIN, store) or {}
        found = read_part(
            hass,
            DOMAIN,
            COOLING_STORAGE_KEY,
            "the cooling's figures",
            lambda: cls(hass, owner, stored),
            lambda: cls(hass, owner, {}),
        )
        found.cooled_rooms = await hass.async_add_executor_job(
            read_cooled_rooms, Path(hass.config.config_dir)
        )
        return found

    # --- basics ---------------------------------------------------------------------------------

    @property
    def config(self) -> CostsConfig | None:
        return self.owner.config

    def stopped(self) -> bool:
        """Whether a reload has stopped this part (a method, so that it is asked anew after each
        await)."""
        return self._stopped

    @property
    def tz(self) -> tzinfo:
        return dt_util.get_default_time_zone()

    def rooms(self) -> list[str]:
        """The configured cooled rooms that are rooms of the applied cooling.yaml."""
        config = self.config
        if config is None or config.cooling is None:
            return []
        known = self.cooled_rooms or {}
        return [room.room for room in config.cooling.rooms if room.room in known]

    def names(self) -> dict[str, str]:
        return dict(self.cooled_rooms or {})

    def _to_json(self) -> dict[str, Any]:
        return {
            "changes": {
                room: {
                    energy: {str(hour): change.to_json() for hour, change in sorted(hours.items())}
                    for energy, hours in counters.items()
                }
                for room, counters in self.changes.items()
            },
            "counters": {
                room: [[energy, since] for energy, since in named]
                for room, named in self.counters.items()
            },
            "price_log": [
                [since, None if price is None else str(price)] for since, price in self.price_log
            ],
            "hours": self.hours.to_json(),
        }

    @callback
    def _save(self) -> None:
        """Save a little later, what is kept then: a burst of changes is serialised once. A part
        that was stopped (a reload) saves nothing more, so that it never overwrites what the part
        that replaced it keeps."""
        if self._stopped:
            return
        self.store.async_delay_save(self._to_json, SAVE_DELAY_SECONDS)

    async def async_save_now(self) -> None:
        await self.store.async_save(self._to_json())

    # --- start and stop -------------------------------------------------------------------------

    @callback
    def start(self) -> None:
        """Begin listening; the first pass runs once Home Assistant has started."""
        config = self.config
        if config is None or config.cooling is None:
            return
        now = dt_util.utcnow()
        rooms = self.rooms()
        self._name_counters(config.cooling.rooms, now)
        self.hours.start(rooms, now, self.owner.outdoor_at)
        for room in rooms:
            self.hours.observe(room, self._cooling_state(room), now, self.owner.outdoor_at)
        watched = [cooled_climate(room) for room in rooms]
        for settings in config.cooling.rooms:
            if settings.outdoor and settings.room in rooms:
                watched.append(settings.outdoor)
        if watched:
            self._unsubscribe.append(
                async_track_state_change_event(self.hass, watched, self._on_cooling_change)
            )
        counters = [settings.energy for settings in config.cooling.rooms]
        self._unsubscribe.append(
            async_track_state_change_event(self.hass, counters, self._on_counter_change)
        )
        if config.cooling.price_entity:
            self._log_price()
            self._unsubscribe.append(
                async_track_state_change_event(
                    self.hass, [config.cooling.price_entity], self._on_price_change
                )
            )
        self._unsubscribe.append(
            async_track_utc_time_change(self.hass, self._on_hour, minute=SYNC_MINUTE, second=0)
        )
        self.compute()

    async def async_stop(self) -> None:
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()
        if self.config is not None and self.config.cooling is not None:
            self.hours.advance(dt_util.utcnow(), self.owner.outdoor_at)
            await self.async_save_now()
        self._stopped = True

    def _name_counters(self, rooms: Iterable[CoolingRoom], now: datetime) -> None:
        """Note each room's counter, and from the current hour on a counter that replaced the
        one before (the metering plug after the checklist)."""
        for room in rooms:
            named = self.counters.setdefault(room.room, [])
            if not named:
                named.append((room.energy, None))
            elif named[-1][0] != room.energy:
                named.append((room.energy, hour_key(now)))

    async def _on_hour(self, _now: datetime) -> None:
        await self.async_sync()

    # --- the hours the unit cooled --------------------------------------------------------------

    def _cooling_state(self, room: str) -> CoolingState:
        """Whether the unit cools and at which target, as the cooling's climate entity shows it;
        held while that entity is unavailable (the unit keeps doing what it did, C11)."""
        before = self.hours.last.get(room, CoolingState())
        climate = self.hass.states.get(cooled_climate(room))
        if climate is None or climate.state in ("unknown", "unavailable"):
            cools, target = before.cooling, before.target
        else:
            cools = climate.attributes.get("cooling") is True
            target = _number(climate.attributes.get("temperature"))
        outdoor = None
        config = self.config
        settings = config.cooling.room(room) if config and config.cooling else None
        if settings is not None and settings.outdoor:
            found = self.hass.states.get(settings.outdoor)
            outdoor = _number(found.state) if found is not None else None
        return CoolingState(cools, target, outdoor)

    @callback
    def _on_cooling_change(self, event: Event[Any]) -> None:
        now = dt_util.utcnow()
        entity_id = event.data.get("entity_id")
        config = self.config
        for room in self.rooms():
            settings = config.cooling.room(room) if config and config.cooling else None
            outdoor = settings.outdoor if settings else None
            if entity_id in (cooled_climate(room), outdoor):
                self.hours.observe(room, self._cooling_state(room), now, self.owner.outdoor_at)
        self._save()

    @callback
    def _on_counter_change(self, event: Event[Any]) -> None:
        """A counter that appears, or changes its state class or unit, turns the problem on or
        off at once; its energy is counted from the statistics at the next full hour."""
        energy = event.data.get("entity_id")
        if not isinstance(energy, str) or energy not in self._counter_reasons:
            return
        if self._check_entity(energy) != self._counter_reasons[energy]:
            self.compute()
            self.owner.refresh()

    # --- the price entity -----------------------------------------------------------------------

    def _price_now(self) -> tuple[bool, Fraction | None]:
        """Whether the entity shows something to log, and the price it shows: ``(False, None)``
        while it has no value (the last price holds), ``(True, None)`` for a value that is not a
        price in EUR/kWh (pricing stops)."""
        config = self.config
        entity = config.cooling.price_entity if config and config.cooling else None
        found = self.hass.states.get(entity) if entity else None
        self.entity_problems.pop("price", None)
        if found is None:
            if self.hass.state is CoreState.running:
                self.entity_problems["price"] = (
                    f"The electricity price entity {entity} does not exist; the last price it "
                    "showed holds until it does"
                )
            return False, None
        value = _number(found.state)
        if value is None:
            return False, None
        unit = found.attributes.get("unit_of_measurement")
        if unit is not None and unit not in PRICE_UNITS:
            self.entity_problems["price"] = (
                f"The electricity price entity {entity} has the unit {unit}, not EUR/kWh; its "
                "value is not used, and the hours from now on have no price until it is"
            )
            return True, None
        return True, Fraction(str(round(value, 6)))

    @callback
    def _log_price(self) -> None:
        """Record the price from now on, when it differs from the last one recorded."""
        shown, price = self._price_now()
        if not shown or (self.price_log and self.price_log[-1][1] == price):
            return
        now = dt_util.utcnow().timestamp()
        if self.price_log:
            now = max(now, self.price_log[-1][0])
        self.price_log.append((now, price))
        self._save()

    @callback
    def _on_price_change(self, _event: Event[Any]) -> None:
        self._log_price()
        self.compute()
        self.owner.refresh()

    # --- the counter's statistics ---------------------------------------------------------------

    def _check_entity(self, energy: str) -> str | None:
        """Why the counter cannot be counted, as its state shows; ``None`` when it can."""
        found = self.hass.states.get(energy)
        if found is None:
            return f"the energy counter {energy} does not exist"
        state_class = found.attributes.get("state_class")
        unit = found.attributes.get("unit_of_measurement")
        if found.state not in ("unknown", "unavailable") and state_class not in (
            COUNTING_STATE_CLASSES
        ):
            return (
                f"the energy counter {energy} has no state class total_increasing, so Home "
                "Assistant keeps no long-term statistics of it"
            )
        if unit is not None and unit not in ENERGY_UNITS:
            return f"the energy counter {energy} is in {unit}, not in kWh or Wh"
        return None

    async def async_sync(self) -> None:
        """Read the counters' statistics, keep their changes, compute and show the figures."""
        config = self.config
        if config is None or config.cooling is None or self.stopped():
            return
        if config.cooling.price_entity:
            self._log_price()
        if "recorder" in self.hass.config.components:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            instance = get_instance(self.hass)
            await instance.async_db_ready
            since = dt_util.utcnow() - LOOKBACK
            for room in config.cooling.rooms:
                if room.room not in self.rooms():
                    continue
                for energy in self._counters_to_read(room.room, hour_key(since)):
                    rows: dict[str, list[Any]] = await instance.async_add_executor_job(
                        statistics_during_period,
                        self.hass,
                        since,
                        None,
                        {energy},
                        "hour",
                        {"energy": "kWh"},
                        {"sum"},
                    )
                    found = [
                        (hour_key(datetime.fromtimestamp(row["start"], dt_util.UTC)), row["sum"])
                        for row in rows.get(energy, [])
                        if row.get("sum") is not None
                    ]
                    stored = self.changes.setdefault(room.room, {}).setdefault(energy, {})
                    stored.update(cooling.changes_from_rows(found))
            if self.stopped():  # reloaded while it read the statistics
                return
        self.hours.advance(dt_util.utcnow(), self.owner.outdoor_at)
        self.compute()
        self._save()
        await self.async_write_statistics()
        self.owner.refresh()

    def _counters_to_read(self, room: str, since: int) -> list[str]:
        """The room's counters whose hours still count within the statistics read."""
        named = self.counters.get(room, [])
        return list(
            dict.fromkeys(
                energy
                for index, (energy, _) in enumerate(named)
                if index + 1 == len(named) or (named[index + 1][1] or 0) > since
            )
        )

    @callback
    def compute(self) -> None:
        """The figures, the entities' states and the problems from what is kept."""
        config = self.config
        self.figures, self.shown, self.problems = {}, {}, []
        if config is None or config.cooling is None:
            return
        settings = config.cooling
        tz = self.tz
        timeline = PriceTimeline(self.price_log)
        names = self.names()
        for room in settings.rooms:
            if self.cooled_rooms is None or room.room not in self.cooled_rooms:
                self.problems.append(
                    f'Cooling costs: "{room.room}" is not a cooled room of the applied '
                    "cooling.yaml, so its electricity is not counted"
                )
                continue
            reason = self._check_entity(room.energy)
            self._counter_reasons[room.energy] = reason
            if reason is not None:
                self.problems.append(f"Cooling {names.get(room.room, room.room)}: {reason}")
            counted = cooling.count_counters(
                self.changes.get(room.room, {}),
                self.counters.get(room.room) or [(room.energy, None)],
                room.rated_input,
                settings.margin,
            )
            self.figures[room.room] = cooling.room_figures(
                settings, timeline, counted, self.hours.hours.get(room.room, {}), tz
            )
        now = dt_util.utcnow()
        self.shown = cooling.build(config, self.figures, names, now, tz)
        self.problems += cooling.problems(config, self.figures, names, now, tz)
        self.problems += list(self.entity_problems.values())

    # --- its own statistic (rule K10) -----------------------------------------------------------

    def _points(self, room: str) -> list[tuple[int, Fraction]]:
        figure = self.figures.get(room)
        return [(hour.hour, hour.kwh) for hour in figure.hours] if figure else []

    async def async_write_statistics(self) -> None:
        """Write each room's statistic from the first hour that changed since the last write:
        every hour at the first write after a start, so a statistic the database lost comes back
        from the storage (rule K10)."""
        if "recorder" not in self.hass.config.components:
            return
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.models import (
            StatisticData,
            StatisticMeanType,
            StatisticMetaData,
        )
        from homeassistant.components.recorder.statistics import async_add_external_statistics

        instance = get_instance(self.hass)
        await instance.async_db_ready
        names = self.names()
        for room in self.rooms():
            points = self._points(room)
            identifier = energy_statistic(room)
            written = self._written.get(room, [])
            first = next(
                (
                    index
                    for index, (old, new) in enumerate(zip(written, points, strict=False))
                    if old != new
                ),
                min(len(written), len(points)),
            )
            self._written[room] = points
            if first >= len(points):
                continue
            total = sum((kwh for _, kwh in points[:first]), Fraction(0))
            data: list[StatisticData] = []
            for hour, kwh in points[first:]:
                total += kwh
                data.append(
                    StatisticData(start=hour_start(hour), state=float(kwh), sum=float(total))
                )
            async_add_external_statistics(
                self.hass,
                StatisticMetaData(
                    mean_type=StatisticMeanType.NONE,
                    has_sum=True,
                    name=f"{names.get(room, room)} cooling energy",
                    source=DOMAIN,
                    statistic_id=identifier,
                    unit_class="energy",
                    unit_of_measurement="kWh",
                ),
                data,
            )

    # --- the calculator -------------------------------------------------------------------------

    def calculate(self, question: CoolingQuestion) -> dict[str, Any]:
        config = self.config
        assert config is not None  # noqa: S101  (the owner checks it)
        self.hours.advance(dt_util.utcnow(), self.owner.outdoor_at)
        return cooling.calculate_cooling(
            config,
            self.figures,
            self.hours.hours,
            self.names(),
            question,
            dt_util.utcnow(),
            self.tz,
        )
