"""The two weeks the owner compares, by their first day (concept section 15.8)."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from homeassistant.components.date import DateEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import CostsEntity, planned_for

if TYPE_CHECKING:
    from .runtime import CostsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CostsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities(WeekStart(runtime, planned) for planned in planned_for(runtime, "date"))


class WeekStart(CostsEntity, DateEntity):
    """The first day of week A or B; the comparison uses the readings of that day and of the
    day seven days later."""

    @property
    def _index(self) -> int:
        return 0 if self.planned.what == "week_a" else 1

    @property
    def native_value(self) -> date | None:
        return self.runtime.weeks[self._index]

    async def async_set_value(self, value: date) -> None:
        await self.runtime.async_set_week(self._index, value)
