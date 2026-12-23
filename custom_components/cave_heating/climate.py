"""The room thermostat ``climate.cave_<room>`` (concept section 5.2)."""

from __future__ import annotations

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

from .const import ATTR_BOOST_UNTIL, ATTR_OVERRIDE_UNTIL, ATTR_REASON
from .entity import HeldEntity, RoomEntity, View
from .limits import DEFAULT_LIMITS
from .logic import Boost, Override, Preset, RoomMode

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime, RoomRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a room thermostat per room, now and for rooms added on reload."""
    runtime = entry.runtime_data

    def add(rooms: list[RoomRuntime]) -> None:
        async_add_entities(RoomClimate(runtime, room) for room in rooms)

    add(list(runtime.rooms.values()))
    runtime.register_room_adder(add)


class RoomClimate(HeldEntity, RoomEntity, ClimateEntity):
    """One thermostat for the whole room."""

    _attr_name = None
    _attr_translation_key = "room"
    _attr_hvac_modes = [HVACMode.HEAT, HVACMode.OFF]
    _attr_preset_modes = [preset.value for preset in Preset]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, runtime: HeatingRuntime, room: RoomRuntime) -> None:
        """Set ``climate.cave_<room>``."""
        super().__init__(runtime, room, "climate", "climate")
        self.view = self.live_view()

    def _room(self) -> RoomRuntime:
        room = self.room
        assert room is not None  # noqa: S101  (actions only reach an available entity)
        return room

    def live_view(self) -> View:
        """The room as the controller has it now; only the temperature and the humidity are
        measured numbers that may wait (rule V1)."""
        room = self.room
        limits = room.limits if room is not None else DEFAULT_LIMITS
        fixed: dict[str, Any] = {
            # Unavailable when no thermostat of the room is available (section 5.4).
            "available": room is not None and room.available,
            "mode": HVACMode.OFF if room and room.state.mode is RoomMode.OFF else HVACMode.HEAT,
            "action": self._action(room),
            # The outcome of rows 4 to 8, also while the radiators are off.
            "target": room.decision.target if room and room.decision else None,
            "preset": room.decision.preset.value if room and room.decision else None,
            "limits": (limits.minimum, limits.maximum, limits.step),
            "attributes": self._attributes(room),
        }
        if room is None:
            return View(fixed)
        return View(fixed, temperature=room.temperature, humidity=room.humidity)

    @staticmethod
    def _action(room: RoomRuntime | None) -> HVACAction | None:
        """Off while the radiators are off; heating while a thermostat says it heats.

        None while no available thermostat of the room reports an action, as a FRITZ! thermostat
        never does: "idle" would claim a closed valve that nobody reported.
        """
        if room is None or room.decision is None:
            return None
        if not room.decision.heating:
            return HVACAction.OFF
        if room.heating_action is None:
            return None
        return HVACAction.HEATING if room.heating_action else HVACAction.IDLE

    def _attributes(self, room: RoomRuntime | None) -> dict[str, Any]:
        """``reason``, ``override_until`` and ``boost_until``; with the room's sensor correction
        also ``sensor_correction`` and ``sensor_correction_state`` (concept section 5.13)."""
        if room is None:
            return {}
        hand = room.state.hand
        return {
            ATTR_REASON: room.decision.reason.value if room.decision else None,
            ATTR_OVERRIDE_UNTIL: hand.until.isoformat() if isinstance(hand, Override) else None,
            ATTR_BOOST_UNTIL: hand.until.isoformat() if isinstance(hand, Boost) else None,
            **self.runtime.correction_attributes(room),
        }

    @property
    def min_temp(self) -> float:
        """The lowest target every thermostat of the room accepts (work package 48)."""
        return float(self.view.fixed["limits"][0])

    @property
    def max_temp(self) -> float:
        """The highest target every thermostat of the room accepts."""
        return float(self.view.fixed["limits"][1])

    @property
    def target_temperature_step(self) -> float:
        """The coarsest step of the room's thermostats."""
        return float(self.view.fixed["limits"][2])

    @property
    def available(self) -> bool:
        """Unavailable when no thermostat of the room is available (section 5.4)."""
        return bool(self.view.fixed["available"])

    @property
    def hvac_mode(self) -> HVACMode:
        """Whether the room is switched on or off."""
        return HVACMode(self.view.fixed["mode"])

    @property
    def hvac_action(self) -> HVACAction | None:
        """What the radiators do, ``_action``."""
        action = self.view.fixed["action"]
        return None if action is None else HVACAction(action)

    @property
    def native_target_temperature(self) -> float | None:
        """The room's target."""
        target: float | None = self.view.fixed["target"]
        return target

    @property
    def preset_mode(self) -> str | None:
        """The preset of the outcome."""
        preset: str | None = self.view.fixed["preset"]
        return preset

    @property
    def native_current_temperature(self) -> float | None:
        """The room sensor, or the average of the thermostats' own readings."""
        return self.view.temperature

    @property
    def current_humidity(self) -> float | None:
        """The humidity sensor, when there is one and it is available."""
        return self.view.humidity

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``_attributes``."""
        return dict(self.view.fixed["attributes"])

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """A temperature set by hand: an override (and the mode, if one is given)."""
        if (mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(HVACMode(mode))
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            self.runtime.set_temperature(self._room(), float(temperature))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Switch the room on or off."""
        mode = RoomMode.OFF if hvac_mode == HVACMode.OFF else RoomMode.HEAT
        self.runtime.set_room_mode(self._room(), mode)

    async def async_turn_on(self) -> None:
        """Switch the room on."""
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        """Switch the room off."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """A preset chosen by hand."""
        self.runtime.set_preset(self._room(), Preset(preset_mode))
