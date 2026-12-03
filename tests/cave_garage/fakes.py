"""A stand-in for the Shelly's relay in Home Assistant, and helpers to set cave_garage up.

The relay is a real switch entity of a fake integration, so the impulse goes through Home
Assistant's ``switch.turn_on`` exactly as it would for the Shelly, and every command it receives
is counted. The contact, the phones and the conditions are plain states, set with
``hass.states.async_set``, because cave_garage only reads them. The device tests
(``tests/devices/test_garage_rules.py``) do the same against the simulated Shelly and Home
Assistant's real Shelly integration.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.event import async_call_later
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockModule,
    MockPlatform,
    async_fire_time_changed,
    async_mock_service,
    mock_integration,
    mock_platform,
)

FAKE = "cave_garage_fake"
RELAY = "switch.garage"
CONTACT = "binary_sensor.garage_input_0"
PHONE = "device_tracker.max_phone"
CAR = "binary_sensor.max_phone_android_auto"
ROUTER = {"source_type": "router"}

BASE: dict[str, Any] = {
    "version": 1,
    "relay": RELAY,
    "contact": CONTACT,
    "travel_time": 20,
    "phones": [PHONE],
}
WITH_ARRIVAL: dict[str, Any] = {
    **BASE,
    "arrival": {
        "entity": PHONE,
        "conditions": [CAR],
        "accept_without_light_barrier": True,
    },
}


class FakeRelay(SwitchEntity):
    """The Shelly's relay: switches itself off after ``auto_off`` seconds, like the device."""

    _attr_should_poll = False
    _attr_unique_id = "fake_relay"

    def __init__(self, auto_off: float | None = 1.0) -> None:
        self.entity_id = RELAY
        self._attr_is_on = False
        self.auto_off = auto_off
        self.on_commands = 0
        self.off_commands = 0
        self.fail: str | None = None
        self.on_impulse: Callable[[], None] | None = None
        self._cancel: Callable[[], None] | None = None
        # A Shelly with "automatic on": switches the relay on again this long after every off.
        self.auto_on: float | None = None
        self.closed = 0  # every time the relay closed, whoever closed it: impulses

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self.fail is not None:
            raise HomeAssistantError(self.fail)
        self.on_commands += 1
        self._close()
        if self.on_impulse is not None:
            self.on_impulse()
        if self.auto_off is not None:
            self.cancel_timer()
            self._cancel = async_call_later(self.hass, self.auto_off, self._off)

    def _close(self) -> None:
        if not self._attr_is_on:
            self.closed += 1
        self._attr_is_on = True
        self.async_write_ha_state()

    def _open(self) -> None:
        was_on = self._attr_is_on
        self._attr_is_on = False
        self.async_write_ha_state()
        if was_on and self.auto_on is not None:
            self.cancel_timer()
            self._cancel = async_call_later(self.hass, self.auto_on, self._on_again)

    @callback
    def _on_again(self, _now: Any) -> None:
        self._cancel = None
        self._close()

    @callback
    def _off(self, _now: Any) -> None:
        self._cancel = None
        self._open()

    def cancel_timer(self) -> None:
        if self._cancel is not None:
            self._cancel()
            self._cancel = None

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.off_commands += 1
        self._open()

    def set_available(self, available: bool) -> None:
        self._attr_available = available
        self.async_write_ha_state()

    def switch_on_by_itself(self) -> None:
        self._close()

    def switch_off_now(self) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()


class Garage:
    """The fake relay, the states around it, and what cave_garage notified."""

    def __init__(self, hass: HomeAssistant, freezer: Any) -> None:
        self.hass = hass
        self.freezer = freezer
        self.relay = FakeRelay()
        self.notified: list[ServiceCall] = []
        self._adders: dict[str, Callable[[Iterable[Entity]], None]] = {}

    async def async_setup(self) -> None:
        """The fake relay's integration, the notification script, the door closed."""
        mock_integration(self.hass, MockModule(FAKE))

        async def setup(
            hass: HomeAssistant,
            config: dict[str, Any],
            async_add_entities: Callable[[Iterable[Entity]], None],
            discovery_info: Any = None,
        ) -> None:
            async_add_entities([self.relay])

        mock_platform(self.hass, f"{FAKE}.switch", MockPlatform(async_setup_platform=setup))
        assert await async_setup_component(self.hass, "switch", {"switch": [{"platform": FAKE}]})
        assert await async_setup_component(self.hass, "persistent_notification", {})
        self.notified = async_mock_service(self.hass, "script", "cave_notify")
        self.contact(closed=True)
        self.hass.states.async_set(PHONE, "home", ROUTER)
        await self.hass.async_block_till_done()

    def write(self, config: dict[str, Any] | None) -> Path:
        """Write (or remove, for ``None``) the applied copy."""
        path = Path(self.hass.config.path("cave", ".applied", "garage.yaml"))
        if config is None:
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(config), encoding="utf-8")
        return path

    async def async_start(self, config: dict[str, Any] | None = BASE) -> None:
        """Set cave_garage up with this applied copy and let the start's wait pass."""
        self.write(config)
        assert await async_setup_component(self.hass, "cave_garage", {"cave_garage": {}})
        await self.hass.async_block_till_done()
        await self.advance(21)

    def storage_file(self, key: str) -> Path:
        path = Path(self.hass.config.path(".storage", key))
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def stored(self, key: str) -> Any:
        """The data of one of cave_garage's storage files."""
        return json.loads(self.storage_file(key).read_text(encoding="utf-8"))["data"]

    def store(self, key: str, data: Any) -> None:
        document = {"version": 1, "minor_version": 1, "key": key, "data": data}
        self.storage_file(key).write_text(json.dumps(document), encoding="utf-8")

    def contact(self, closed: bool | None) -> None:
        state = {True: "on", False: "off", None: "unavailable"}[closed]
        self.hass.states.async_set(CONTACT, state)

    async def advance(self, seconds: float, step: float = 1.0) -> None:
        remaining = seconds
        while remaining > 0:
            delta = min(step, remaining)
            self.freezer.tick(timedelta(seconds=delta))
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()
            remaining -= delta

    def messages(self, notification_id: str) -> list[str]:
        return [
            str(call.data["message"])
            for call in self.notified
            if call.data.get("notification_id") == notification_id
        ]

    async def open(self) -> None:
        await self.hass.services.async_call(
            "cover", "open_cover", {"entity_id": "cover.cave_garage_door"}, blocking=True
        )

    async def close(self) -> None:
        await self.hass.services.async_call(
            "cover", "close_cover", {"entity_id": "cover.cave_garage_door"}, blocking=True
        )
