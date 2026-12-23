"""cave_garage on top of Home Assistant's real Shelly integration and the simulated Shelly 1 Gen4.

``GarageRig`` starts the simulated home with a garage door (WP21's ``cave_sim.testing``), writes
the applied ``garage.yaml``, sets cave_garage up and lets the start's wait pass. Impulses are
counted where they arrive: at the simulated door (``door.impulses["relay"]``), which counts every
time the relay closed, whoever closed it. The phone is a device tracker whose source is the
router, as the FRITZ!Box's tracker is; FRITZ!Box Tools needs TR-064, which the fake FRITZ!Box
does not have, so its state is set directly.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import yaml
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service

from cave_sim.home import GarageDoorSpec, HomeSpec
from cave_sim.shelly.device import ShellyOne, ShellySettings
from cave_sim.shelly.door import GarageDoor
from cave_sim.testing import SimulatedHomeHandle, async_advance
from tests.devices.test_garage_door import MAC, SAFE, TRAVEL, wait_for

COVER = "cover.cave_garage_door"
PROBLEM = "binary_sensor.cave_garage_problem"
SWITCH = "switch.cave_garage_arrival_opening"
PHONE = "device_tracker.max_phone"
CAR = "binary_sensor.max_phone_android_auto"
ROUTER = {"source_type": "router"}
# Longer than the simulated door's travel time (10 s), as the owner's value must be.
CONFIG_TRAVEL = 12

NO_BARRIER: dict[str, Any] = {
    "version": 1,
    "relay": "switch.garage",
    "contact": "binary_sensor.garage_input_0",
    "travel_time": CONFIG_TRAVEL,
    "open_check": 5,
    "phones": [PHONE],
    "arrival": {
        "entity": PHONE,
        "conditions": [CAR],
        "accept_without_light_barrier": True,
        "settle_time": 3,
        "away_for": 60,
    },
    "unreachable_alert_after": 120,
}
WITH_BARRIER: dict[str, Any] = {**NO_BARRIER, "light_barrier": True}


class GarageRig:
    """The simulated door and Shelly, Home Assistant's Shelly integration, cave_garage on top."""

    def __init__(self, hass: HomeAssistant, freezer: Any, simulated_home: Any) -> None:
        self.hass = hass
        self.freezer = freezer
        self._simulated_home = simulated_home
        self.sim: SimulatedHomeHandle
        self.notified: list[ServiceCall] = []
        # Every switch.turn_on and turn_off of the relay that went through Home Assistant: the
        # system's own commands (nothing else in these tests calls them).
        self.ons = 0
        self.offs = 0

    async def start(
        self,
        config: dict[str, Any] = NO_BARRIER,
        settings: ShellySettings = SAFE,
        *,
        door_open: bool = False,
    ) -> GarageRig:
        home = HomeSpec(
            rooms=(),
            garage_door=GarageDoorSpec(name="Garage", mac=MAC, travel_time=TRAVEL, shelly=settings),
        )
        self.sim = await self._simulated_home(home)
        if door_open:
            self.sim.home.garage_remote()
            await self.advance(TRAVEL)
        assert await async_setup_component(self.hass, "persistent_notification", {})
        self.notified = async_mock_service(self.hass, "script", "cave_notify")

        @callback
        def count(event: Event[Any]) -> None:
            data = event.data
            if data.get("domain") != "switch":
                return
            entity = (data.get("service_data") or {}).get("entity_id")
            if entity not in ("switch.garage", ["switch.garage"]):
                return
            if data.get("service") == "turn_on":
                self.ons += 1
            elif data.get("service") == "turn_off":
                self.offs += 1

        self.hass.bus.async_listen(EVENT_CALL_SERVICE, count)
        self.hass.states.async_set(PHONE, "home", ROUTER)
        self.hass.states.async_set(CAR, "off")
        self.write(config)
        assert await async_setup_component(self.hass, "cave_garage", {"cave_garage": {}})
        await self.hass.async_block_till_done()
        await self.advance(CONFIG_TRAVEL + 1)
        return self

    def write(self, config: dict[str, Any]) -> None:
        path = Path(self.hass.config.path("cave", ".applied", "garage.yaml"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(config), encoding="utf-8")

    @property
    def door(self) -> GarageDoor:
        door = self.sim.home.garage_door
        assert door is not None
        return door

    @property
    def shelly(self) -> ShellyOne:
        shelly = self.sim.home.shelly
        assert shelly is not None
        return shelly

    @property
    def impulses(self) -> int:
        """Every time the relay closed: the impulses the opener got through the Shelly."""
        return self.door.impulses["relay"]

    def state(self, entity_id: str) -> str | None:
        found = self.hass.states.get(entity_id)
        return None if found is None else found.state

    def attribute(self, entity_id: str, name: str) -> Any:
        found = self.hass.states.get(entity_id)
        return None if found is None else found.attributes.get(name)

    async def advance(self, seconds: float, step: float = 1.0) -> None:
        """Move time in steps; after each, let the device's pushes reach Home Assistant, which
        ``async_block_till_done`` does not wait for (they come through a socket)."""
        remaining = seconds
        while remaining > 0:
            delta = min(step, remaining)
            await async_advance(self.hass, self.freezer, delta, step=delta)
            for _ in range(20):
                await asyncio.sleep(0)
            await self.hass.async_block_till_done()
            remaining -= delta

    async def until_ready(self, limit: float = 180) -> None:
        """Advance until the door takes commands again: the Shelly back, the wait over (G6)."""
        waited = 0.0
        while waited < limit:
            found = self.hass.states.get(COVER)
            if (
                found is not None
                and found.state != "unknown"
                and found.attributes.get("blocked_until") is None
            ):
                return
            await self.advance(1)
            waited += 1
        raise AssertionError(f"the door did not take commands again within {limit} s")

    async def settle(self, condition: Any, what: str) -> None:
        """Let the device's pushes reach Home Assistant (frozen clock; see ``wait_for``)."""
        await wait_for(self.hass, condition, what)

    async def command(self, kind: str = "open") -> None:
        await self.hass.services.async_call(
            "cover", f"{kind}_cover", {"entity_id": COVER}, blocking=True
        )

    def messages(self, key: str) -> list[str]:
        return [
            str(call.data["message"])
            for call in self.notified
            if call.data.get("notification_id") == f"cave_garage_{key}"
        ]
