"""A stand-in for the PortaSplit's climate entity and silent switch in Home Assistant, and helpers
to set cave_cooling up.

The unit is a real climate entity of a fake integration, so every command goes through Home
Assistant's climate services exactly as it would for the Midea integration, and every command it
receives is counted. The heating's entities, the schedules and the room sensor are plain states,
set with ``hass.states.async_set``, because cave_cooling only reads them. The device tests
(``tests/devices/test_cooling_rules.py``) do the same against the simulated PortaSplit and Home
Assistant's real Midea integration.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml
from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import Entity
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockModule,
    MockPlatform,
    async_fire_time_changed,
    async_mock_service,
    mock_integration,
    mock_platform,
)

FAKE = "cave_cooling_fake"
UNIT = "climate.air_conditioner"
SWITCH = "switch.air_conditioner_outdoor_silent_mode"
TRV = "climate.bedroom_radiator"
SENSOR = "sensor.bedroom_temperature"
SCHEDULE = "schedule.bedroom_cooling"
QUIET = "schedule.bedroom_quiet"
CLIMATE = "climate.cave_cooling_bedroom"
REASON = "sensor.cave_cooling_bedroom_reason"
PROBLEM = "binary_sensor.cave_cooling_bedroom_problem"
RESUME = "button.cave_cooling_bedroom_resume"

HEATING: dict[str, Any] = {
    "version": 1,
    "rooms": [{"id": "bedroom", "name": "Schlafzimmer", "trvs": [{"entity": TRV}]}],
}
COOLING: dict[str, Any] = {
    "version": 1,
    "rooms": [
        {
            "id": "bedroom",
            "name": "Schlafzimmer",
            "unit": UNIT,
            "silent_switch": SWITCH,
            "heating_room": "bedroom",
            "schedule": SCHEDULE,
            "quiet_schedule": QUIET,
        }
    ],
}


class FakeUnit(ClimateEntity):
    """The PortaSplit's climate entity as the Midea integration shows it."""

    _attr_should_poll = False
    _attr_unique_id = "fake_unit"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_fan_modes = ["silent", "low", "medium", "high", "full", "auto"]
    _attr_preset_modes = ["none", "comfort", "eco", "boost", "sleep", "away"]
    _attr_min_temp = 16.0
    _attr_max_temp = 30.0
    _attr_target_temperature_step = 1.0
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.FAN_MODE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_OFF
        | ClimateEntityFeature.TURN_ON
    )

    def __init__(self) -> None:
        self.entity_id = UNIT
        self._attr_hvac_modes = [
            HVACMode.OFF,
            HVACMode.AUTO,
            HVACMode.COOL,
            HVACMode.DRY,
            HVACMode.HEAT,
            HVACMode.FAN_ONLY,
        ]
        self._attr_hvac_mode = HVACMode.OFF
        self._attr_target_temperature = 24.0
        self._attr_current_temperature = 27.0
        self._attr_fan_mode = "auto"
        self._attr_preset_mode = "none"
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail: str | None = None
        self.lose = False

    def _call(self, service: str, data: dict[str, Any]) -> bool:
        self.calls.append((service, data))
        if self.fail is not None:
            raise HomeAssistantError(self.fail)
        return not self.lose

    async def async_set_temperature(self, **kwargs: Any) -> None:
        data = {
            k: (str(v) if k == "hvac_mode" else v) for k, v in kwargs.items() if k != "entity_id"
        }
        if not self._call("set_temperature", data):
            return
        if (mode := kwargs.get("hvac_mode")) is not None:
            self._attr_hvac_mode = HVACMode(mode)
        self._attr_target_temperature = kwargs[ATTR_TEMPERATURE]
        self.async_write_ha_state()

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if not self._call("set_hvac_mode", {"hvac_mode": str(hvac_mode)}):
            return
        self._attr_hvac_mode = hvac_mode
        self.async_write_ha_state()

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if not self._call("set_fan_mode", {"fan_mode": fan_mode}):
            return
        self._attr_fan_mode = fan_mode
        self.async_write_ha_state()

    def person(self, **changes: Any) -> None:
        """A change at the remote: only the report reaches Home Assistant."""
        for key, value in changes.items():
            setattr(self, f"_attr_{key}", value)
        self.async_write_ha_state()

    def set_available(self, available: bool) -> None:
        self._attr_available = available
        self.async_write_ha_state()

    def services(self) -> list[str]:
        return [service for service, _ in self.calls]


class FakeSwitch(SwitchEntity):
    """The outdoor unit's silent switch."""

    _attr_should_poll = False
    _attr_unique_id = "fake_silent"

    def __init__(self) -> None:
        self.entity_id = SWITCH
        self._attr_is_on = False
        self.calls: list[str] = []

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.calls.append("turn_on")
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.calls.append("turn_off")
        self._attr_is_on = False
        self.async_write_ha_state()


class Cooling:
    """The fake unit and switch, the heating's entities in summer, and what was notified."""

    def __init__(self, hass: HomeAssistant, freezer: Any) -> None:
        self.hass = hass
        self.freezer = freezer
        self.unit = FakeUnit()
        self.switch = FakeSwitch()
        self.notified: list[ServiceCall] = []

    async def async_setup(self) -> None:
        mock_integration(self.hass, MockModule(FAKE))

        def platform(entities: list[Entity]) -> MockPlatform:
            async def setup(
                hass: HomeAssistant,
                config: dict[str, Any],
                async_add_entities: Callable[[Iterable[Entity]], None],
                discovery_info: Any = None,
            ) -> None:
                async_add_entities(entities)

            return MockPlatform(async_setup_platform=setup)

        mock_platform(self.hass, f"{FAKE}.climate", platform([self.unit]))
        mock_platform(self.hass, f"{FAKE}.switch", platform([self.switch]))
        assert await async_setup_component(self.hass, "climate", {"climate": [{"platform": FAKE}]})
        assert await async_setup_component(self.hass, "switch", {"switch": [{"platform": FAKE}]})
        assert await async_setup_component(self.hass, "persistent_notification", {})
        self.notified = async_mock_service(self.hass, "script", "cave_notify")
        self.summer()
        self.hass.states.async_set(SCHEDULE, "on")
        self.hass.states.async_set(QUIET, "off")
        await self.hass.async_block_till_done()

    def summer(self, *, thermostat: str = "ok", trv_state: str = "off") -> None:
        """The heating as in summer: home mode off, the room's thermostat confirmed off."""
        self.hass.states.async_set("select.cave_home_mode", "off")
        self.hass.states.async_set("binary_sensor.cave_home_occupied", "on")
        self.hass.states.async_set("sensor.cave_bedroom_reason", "summer")
        self.hass.states.async_set(
            "binary_sensor.cave_bedroom_problem", "off", {"thermostats": {TRV: thermostat}}
        )
        self.hass.states.async_set(
            TRV, trv_state, {"hvac_modes": ["heat", "off"], "min_temp": 8, "temperature": None}
        )

    def write(self, cooling: dict[str, Any] | None, heating: dict[str, Any] = HEATING) -> None:
        base = Path(self.hass.config.path("cave", ".applied"))
        base.mkdir(parents=True, exist_ok=True)
        (base / "heating.yaml").write_text(yaml.safe_dump(heating), encoding="utf-8")
        target = base / "cooling.yaml"
        if cooling is None:
            target.unlink(missing_ok=True)
        else:
            target.write_text(yaml.safe_dump(cooling), encoding="utf-8")

    async def async_start(self, cooling: dict[str, Any] | None = COOLING) -> None:
        """Set cave_cooling up with this applied copy; Home Assistant runs already."""
        self.write(cooling)
        assert await async_setup_component(self.hass, "cave_cooling", {"cave_cooling": {}})
        await self.hass.async_block_till_done()

    async def advance(self, seconds: float, step: float = 5.0) -> None:
        remaining = seconds
        while remaining > 0:
            delta = min(step, remaining)
            self.freezer.tick(timedelta(seconds=delta))
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()
            remaining -= delta

    def messages(self, key: str) -> list[str]:
        notification_id = f"cave_cooling_bedroom_{key}"
        return [
            str(call.data["message"])
            for call in self.notified
            if call.data.get("notification_id") == notification_id
        ]
