"""``climate.cave_cooling_<room>``: the cooled room (concept section 14.5).

Its target is the room's cooling target T (C4), set here in the UI; its current temperature is
the temperature that decides (C3), with the entity it comes from in the attribute ``source``.
The mode ``off`` switches the room off: the unit is switched off at once and the system keeps it
off (C5, C9); ``cool`` lets the rules cool it. ``hvac_action`` says whether the unit cools.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    ATTR_COOLING,
    ATTR_OVERRIDE_UNTIL,
    ATTR_PROTECTION_UNTIL,
    ATTR_REASON,
    ATTR_SOURCE,
    ATTR_UNIT_REPORTED_TARGET,
    ATTR_UNIT_TARGET,
    climate_entity,
)
from .entity import CoolingEntity

if TYPE_CHECKING:
    from .runtime import CaveCoolingConfigEntry, CoolingRuntime

PARALLEL_UPDATES = 0


def _iso(seconds: float | None) -> str | None:
    return None if seconds is None else datetime.fromtimestamp(seconds, tz=UTC).isoformat()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveCoolingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one per cooled room."""
    runtime = entry.runtime_data
    if runtime is not None:
        async_add_entities(CooledRoom(runtime, room_id) for room_id in runtime.rooms)


class CooledRoom(CoolingEntity, ClimateEntity):
    """The cooled room."""

    _attr_translation_key = "cooling"
    _attr_hvac_modes = [HVACMode.COOL, HVACMode.OFF]
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )

    def __init__(self, runtime: CoolingRuntime, room_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, room_id, climate_entity(room_id), "cooling")

    @property
    def min_temp(self) -> float:
        """The lowest target the unit accepts (work package 48)."""
        return self.logic.target_range.minimum

    @property
    def max_temp(self) -> float:
        """The highest target the unit accepts."""
        return self.logic.target_range.maximum

    @property
    def target_temperature_step(self) -> float:
        """The unit's step."""
        return self.logic.target_range.step

    @property
    def hvac_mode(self) -> HVACMode:
        """``cool`` while the room is switched on, ``off`` while it is switched off."""
        return HVACMode.COOL if self.logic.mode_on else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        """Whether the unit cools now."""
        if self.logic.cooling:
            return HVACAction.COOLING
        return HVACAction.IDLE if self.logic.mode_on else HVACAction.OFF

    @property
    def native_target_temperature(self) -> float:
        """The room's cooling target T."""
        return self.logic.target

    @property
    def native_current_temperature(self) -> float | None:
        """The temperature that decides (C3)."""
        return self.logic.temperature

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Why, where the temperature comes from, and what the unit was sent and shows."""
        logic = self.logic
        unit = logic.unit
        return {
            ATTR_REASON: str(logic.reason),
            ATTR_SOURCE: logic.source,
            ATTR_COOLING: logic.cooling,
            ATTR_UNIT_TARGET: logic.wanted_unit_target,
            ATTR_UNIT_REPORTED_TARGET: unit.target if unit is not None else None,
            ATTR_OVERRIDE_UNTIL: _iso(logic.override_until),
            ATTR_PROTECTION_UNTIL: _iso(logic.protection_until),
        }

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Switch the room on (``cool``) or off."""
        self.runtime.set_mode(self.room_id, hvac_mode != HVACMode.OFF)

    async def async_turn_on(self) -> None:
        """Switch the room on."""
        self.runtime.set_mode(self.room_id, True)

    async def async_turn_off(self) -> None:
        """Switch the room off."""
        self.runtime.set_mode(self.room_id, False)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """A new cooling target, and the mode if one is given."""
        if (mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            self.runtime.set_mode(self.room_id, mode != HVACMode.OFF)
        if (target := kwargs.get(ATTR_TEMPERATURE)) is not None:
            self.runtime.set_target(self.room_id, float(target))
