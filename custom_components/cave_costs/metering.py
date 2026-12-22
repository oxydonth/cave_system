"""What the cooling's and the devices' electricity share at run time (rules K8, K10 and K12).

Both count energy counters from Home Assistant's hourly long-term statistics, log the values of a
price entity and keep both in a storage file of their own. This is that code, once; what differs
(the storage, the price entity, what is computed from the counted hours) is in the two parts,
``cooling_runtime.py`` and ``electricity_runtime.py``. It reads only.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, tzinfo
from fractions import Fraction
from typing import TYPE_CHECKING, Any, Final

from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import cooling
from .cooling import Change
from .counters import hour_key
from .schema import CostsConfig
from .texts import say

if TYPE_CHECKING:
    from .runtime import CostsRuntime

SAVE_DELAY_SECONDS: Final = 10
LOOKBACK: Final = timedelta(days=400)
"""How far back the statistics are read at every pass; older hours come from the storage."""
SYNC_MINUTE: Final = 5
ENERGY_UNITS: Final = frozenset({"Wh", "kWh", "MWh"})
PRICE_UNITS: Final = frozenset({"EUR/kWh", "€/kWh"})
COUNTING_STATE_CLASSES: Final = frozenset({"total_increasing", "total"})


def number(value: Any) -> float | None:
    try:
        found = float(value)
    except TypeError, ValueError:
        return None
    return found if found == found else None


def price_value(value: Any) -> Fraction | None:
    """A price entity's state as an exact price, or ``None`` when it is not a number."""
    found = number(value)
    if found is None or found in (float("inf"), float("-inf")):
        return None
    return Fraction(str(round(found, 6)))


class Metering(ABC):
    """Energy counters, per scope (a cooled room or a device), and a price entity's values."""

    store: Store[dict[str, Any]]

    def __init__(self, hass: HomeAssistant, owner: CostsRuntime, stored: dict[str, Any]) -> None:
        self.hass = hass
        self.owner = owner
        self.changes: dict[str, dict[str, dict[int, Change]]] = {
            scope: {
                energy: {int(hour): Change.from_json(value) for hour, value in hours.items()}
                for energy, hours in counters.items()
            }
            for scope, counters in (stored.get("changes") or {}).items()
        }
        self.counters: dict[str, list[tuple[str, int | None]]] = {
            scope: [(str(energy), None if since is None else int(since)) for energy, since in named]
            for scope, named in (stored.get("counters") or {}).items()
        }
        self.price_log: list[tuple[float, Fraction | None]] = [
            (float(since), None if price is None else Fraction(price))
            for since, price in stored.get("price_log") or []
        ]
        self.problems: list[str] = []
        self.entity_problems: dict[str, str] = {}
        self._counter_reasons: dict[str, str | None] = {}
        self._unsubscribe: list[Callable[[], None]] = []
        self._stopped = False

    # --- what differs ----------------------------------------------------------------------------

    @property
    @abstractmethod
    def price_entity(self) -> str | None:
        """The configured price entity."""

    @abstractmethod
    def compute(self) -> None:
        """The figures, the entities' states and the problems from what is kept."""

    # --- basics ----------------------------------------------------------------------------------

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

    def _to_json(self) -> dict[str, Any]:
        return {
            "changes": {
                scope: {
                    energy: {str(hour): change.to_json() for hour, change in sorted(hours.items())}
                    for energy, hours in counters.items()
                }
                for scope, counters in self.changes.items()
            },
            "counters": {
                scope: [[energy, since] for energy, since in named]
                for scope, named in self.counters.items()
            },
            "price_log": [
                [since, None if price is None else str(price)] for since, price in self.price_log
            ],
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

    # --- the counters ----------------------------------------------------------------------------

    def _name_counters(self, named_now: Iterable[tuple[str, str]], now: datetime) -> None:
        """Note each scope's counter, and from the current hour on a counter that replaced the
        one before (the metering plug after the checklist)."""
        for scope, energy in named_now:
            named = self.counters.setdefault(scope, [])
            if not named:
                named.append((energy, None))
            elif named[-1][0] != energy:
                named.append((energy, hour_key(now)))

    def _counters_to_read(self, scope: str, since: int) -> list[str]:
        """The scope's counters whose hours still count within the statistics read."""
        named = self.counters.get(scope, [])
        return list(
            dict.fromkeys(
                energy
                for index, (energy, _) in enumerate(named)
                if index + 1 == len(named) or (named[index + 1][1] or 0) > since
            )
        )

    async def _async_read_statistics(self, scopes: Iterable[str]) -> None:
        """Read the counters' hourly statistics of these scopes and keep their changes."""
        if "recorder" not in self.hass.config.components:
            return
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder.statistics import statistics_during_period

        instance = get_instance(self.hass)
        await instance.async_db_ready
        since = dt_util.utcnow() - LOOKBACK
        for scope in scopes:
            for energy in self._counters_to_read(scope, hour_key(since)):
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
                stored = self.changes.setdefault(scope, {}).setdefault(energy, {})
                stored.update(cooling.changes_from_rows(found))

    def _check_entity(self, energy: str) -> str | None:
        """Why the counter cannot be counted, as its state shows; ``None`` when it can."""
        found = self.hass.states.get(energy)
        if found is None:
            return say("counter_missing", entity=energy)
        state_class = found.attributes.get("state_class")
        unit = found.attributes.get("unit_of_measurement")
        if found.state not in ("unknown", "unavailable") and state_class not in (
            COUNTING_STATE_CLASSES
        ):
            return say("counter_class", entity=energy)
        if unit is not None and unit not in ENERGY_UNITS:
            return say("counter_unit", entity=energy, unit=unit)
        return None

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

    # --- the price entity ------------------------------------------------------------------------

    def _price_now(self) -> tuple[bool, Fraction | None]:
        """Whether the entity shows something to log, and the price it shows: ``(False, None)``
        while it has no value (the last price holds), ``(True, None)`` for a value that is not a
        price in EUR/kWh (pricing stops)."""
        entity = self.price_entity
        found = self.hass.states.get(entity) if entity else None
        self.entity_problems.pop("price", None)
        if found is None:
            if self.hass.state is CoreState.running:
                self.entity_problems["price"] = say("price_missing", entity=entity)
            return False, None
        value = price_value(found.state)
        if value is None:  # also an infinite one: no number, so the last price holds
            return False, None
        unit = found.attributes.get("unit_of_measurement")
        if unit is not None and unit not in PRICE_UNITS:
            self.entity_problems["price"] = say("price_unit", entity=entity, unit=unit)
            return True, None
        return True, value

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
