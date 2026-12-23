"""cave_cooling on top of Home Assistant's real Midea integration and the simulated PortaSplit
(work package 24), beside cave_heating on the simulated home's thermostat.

``CoolingRig`` is the heating's device rig (``tests/devices/rig.py``) with a PortaSplit in the
same room: it starts the simulated home, sets Home Assistant's Midea integration up with its
manual config flow, starts cave_heating from an applied ``heating.yaml`` and cave_cooling from an
applied ``cooling.yaml``. Commands are counted where they arrive, at the simulated unit
(``unit.commands``), which records every set message the Midea library sent it, lost or not;
the system's calls of the climate and switch services are recorded too, so that a test can tell
the system's commands from a person's (a person acts on the simulator, not through Home
Assistant).
"""

from __future__ import annotations

import asyncio
from functools import partial
from pathlib import Path
from typing import Any, Final

import yaml
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_mock_service

from cave_sim.home import parse_home
from cave_sim.midea.unit import (
    FAN_SPEEDS,
    MODE_NAMES,
    OUT_SILENT_ON,
    TAG_OUT_SILENT,
    PortaSplit,
    settings_from_dict,
)
from tests.devices.midea_link import ConnectionAttempts
from tests.devices.rig import (
    FRITZ_AIN,
    MIN,
    ROOM,
    SEC,
    SENSOR_NAME,
    Rig,
    ThermostatModel,
)

FAN_NAMES: Final = {number: name for name, number in FAN_SPEEDS.items()}

UNIT: Final = "climate.air_conditioner"
SILENT: Final = "switch.air_conditioner_outdoor_silent_mode"
COOLED: Final = f"climate.cave_cooling_{ROOM}"
REASON: Final = f"sensor.cave_cooling_{ROOM}_reason"
COOL_PROBLEM: Final = f"binary_sensor.cave_cooling_{ROOM}_problem"
RESUME: Final = f"button.cave_cooling_{ROOM}_resume"
QUIET: Final = "input_boolean.quiet_hours"
COOL_SCHEDULE: Final = "input_boolean.cooling_allowed"
# The local time every test starts at (``CoolingRig``): no test lasts until midnight.
START_AT: Final = (10, 0)
# Seconds instead of minutes, as in the demo; the rules are the same.
TIMING: Final[dict[str, Any]] = {
    "start_delay": 30,
    "min_run": 120,
    "min_off": 60,
    "confirm_timeout": 60,
    "unreachable_grace": 300,
    "retry_interval": 600,
    "override_max": 1800,
}


class CoolingRig(Rig):
    """One room with a thermostat and the PortaSplit, cave_heating and cave_cooling on top.
    ``variant`` is the simulator's variant of the unit: ``portasplit`` (cool, heat and the
    others) or ``portasplit_cool`` (without heat)."""

    def __init__(
        self,
        *args: Any,
        attempts: ConnectionAttempts,
        variant: str = "portasplit",
        **kwargs: Any,
    ) -> None:
        """Place the clock at the next ``START_AT`` local time, before the test sets anything.

        Every test then starts at the same time of day, whatever the time it runs at, and no test
        crosses a day's boundary: what is notified once a day (C12) is notified once in every
        test. The clock is placed here, not when the home starts, so that a state a test sets
        before ``start_cooling`` (the summer-mode case's outdoor temperature) is not left behind
        by the move: a value reported hours before the clock's new time is stale to cave_heating
        (``outdoor_stale``, 3 h), and a summer mode without a value never judges a warm day.
        """
        super().__init__(*args, **kwargs)
        self.variant = variant
        self.attempts = attempts
        self._move_to_local_time(*START_AT)

    async def start_cooling(
        self,
        model: ThermostatModel,
        *,
        temperature: float = 28.0,
        unit: dict[str, Any] | None = None,
        cooling: dict[str, Any] | None = None,
        heating_timing: dict[str, Any] | None = None,
        heating_extra: dict[str, Any] | None = None,
        home_mode: str = "off",
        presence: bool = True,
        sensor: bool = False,
        fritzbox: dict[str, Any] | None = None,
    ) -> None:
        """Start everything with the heating in summer (home mode ``off``, confirmed) and a warm
        room; cooling then waits for its own start (C8)."""
        self.models = [model]
        spec = parse_home(
            {
                "outdoor_temperature": 30.0,
                "fritzbox": fritzbox or {},
                "rooms": [
                    {
                        "id": ROOM,
                        "name": "Wohnzimmer",
                        "temperature": temperature,
                        "humidity": 50,
                        "devices": [
                            {"model": model.sim_model, "name": model.name}
                            | ({"ain": FRITZ_AIN} if not model.zigbee else {}),
                            *([{"model": "SNZB-02P", "name": SENSOR_NAME}] if sensor else []),
                        ],
                    }
                ],
                "portasplit": {
                    "room": ROOM,
                    **(unit or {}),
                    # The room cools by 1 K an hour, so that a test of an hour or two is not
                    # ended by C4 reaching the off threshold.
                    "settings": {
                        "variant": self.variant,
                        "cooling_per_hour": 1.0,
                        **(unit or {}).get("settings", {}),
                    },
                },
            }
        )
        self._sim = await self._factory(spec, setup_midea=True)
        self._record_fritz_commands()
        self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._on_service_call)
        assert await async_setup_component(
            self.hass,
            "input_boolean",
            {
                "input_boolean": {
                    "someone_home": {"initial": presence},
                    "quiet_hours": {"initial": False},
                    "cooling_allowed": {"initial": True},
                }
            },
        )
        assert await async_setup_component(self.hass, "persistent_notification", {})
        self.notified = async_mock_service(self.hass, "script", "cave_notify")
        heating: dict[str, Any] = {
            "version": 1,
            "presence": ["input_boolean.someone_home"],
            "away_delay": 60,
            "rooms": [{"id": ROOM, "name": "Wohnzimmer", "trvs": [model.trv()]}],
        }
        if heating_timing:
            heating["timing"] = heating_timing
        heating |= heating_extra or {}
        await self.start_heating(heating)
        if home_mode != "auto":
            await self.home_mode(home_mode)
        await self.confirm_heating()
        self.write_cooling(cooling)
        assert await async_setup_component(self.hass, "cave_cooling", {"cave_cooling": {}})
        await self.hass.async_block_till_done()

    def cooling_config(self, **room: Any) -> dict[str, Any]:
        """The cooled room as most tests use it."""
        entry: dict[str, Any] = {
            "id": ROOM,
            "name": "Wohnzimmer",
            "unit": UNIT,
            "heating_room": ROOM,
            "silent_switch": SILENT,
            "schedule": COOL_SCHEDULE,
            "quiet_schedule": QUIET,
            **room,
        }
        return {"version": 1, "timing": TIMING, "rooms": [entry]}

    def write_cooling(self, config: dict[str, Any] | None) -> None:
        path = Path(self.hass.config.path("cave", ".applied", "cooling.yaml"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.safe_dump(config if config is not None else self.cooling_config()),
            encoding="utf-8",
        )

    async def confirm_heating(self, limit: float = 30 * MIN) -> None:
        """Let the heating send and confirm what the home mode wants (a FRITZ! thermostat takes
        a poll or two)."""
        waited = 0.0
        while waited < limit:
            await self.refresh_fritzbox()
            if all(status == "ok" for status in self.statuses().values()):
                return
            await self.advance(30 * SEC)
            waited += 30
        raise AssertionError(f"the heating did not confirm within {limit} s: {self.statuses()}")

    # --- the unit -----------------------------------------------------------------------------

    @property
    def unit(self) -> PortaSplit:
        unit = self.sim.home.portasplit
        assert unit is not None
        return unit

    def received(self) -> list[tuple[Any, ...]]:
        """Every command message the unit received, lost or not: a set as ``("on", "cool",
        24.0, "auto")`` or ``("off", ...)``, the outdoor unit's silent mode as ``("silent", on)``.
        A lost one ends with ``"lost"``."""
        found: list[tuple[Any, ...]] = []
        for command in self.unit.commands:
            fields = command.fields
            entry: tuple[Any, ...]
            if command.kind == "set":
                entry = (
                    "on" if fields["power"] else "off",
                    MODE_NAMES.get(fields["mode"], fields["mode"]),
                    fields["target"],
                    FAN_NAMES.get(fields["fan_speed"], fields["fan_speed"]),
                )
            elif command.kind == "new_protocol_set" and f"tag_{TAG_OUT_SILENT:04x}" in fields:
                value = bytes.fromhex(fields[f"tag_{TAG_OUT_SILENT:04x}"])
                entry = ("silent", value[:1] == bytes([OUT_SILENT_ON]))
            else:
                entry = (command.kind, *fields.items())
            found.append((*entry, "lost") if command.lost else entry)
        return found

    def system_calls(self) -> list[tuple[str, dict[str, Any]]]:
        """The climate and switch services the system called on the unit, in order."""
        calls = []
        for domain, service, data in self.service_calls:
            entity = data.get("entity_id")
            if entity in (UNIT, [UNIT]) and domain == "climate":
                calls.append(
                    (service, {key: value for key, value in data.items() if key != "entity_id"})
                )
            elif entity in (SILENT, [SILENT]) and domain == "switch":
                calls.append((f"switch.{service}", {}))
        return calls

    def configure_unit(self, **settings: Any) -> None:
        """Change how the unit behaves (``cave_sim.midea.unit.UnitSettings``, by name)."""
        self.unit.configure(settings_from_dict(settings, self.unit.settings))

    async def remote(self, **changes: Any) -> None:
        """A person at the remote: the unit pushes its new state."""
        self.unit.person(**changes)
        await self.settle()

    async def after_step(self) -> None:
        """What is on its way arrives, and a connection attempt the unit answers ends, before the
        clock moves on (``tests/devices/midea_link.py``)."""
        if not self.attempts.settled():
            await self.attempts.let_end(
                self.unit, partial(self.hass.async_block_till_done, wait_background_tasks=True)
            )

    async def settle(self) -> None:
        """Let the unit's pushes, which come through a socket, reach Home Assistant."""
        for _ in range(5):
            for _ in range(20):
                await asyncio.sleep(0)
            await self.hass.async_block_till_done(wait_background_tasks=True)
        await self.after_step()
        await self.hass.async_block_till_done(wait_background_tasks=True)

    async def advance(self, seconds: float, step: float = 10 * SEC) -> None:
        """Move time in steps of at most ``step`` and let the unit's replies arrive after each."""
        # What the test's last action sent arrives before the first step.
        await self.after_step()
        remaining = seconds
        while remaining > 0:
            delta = min(step, remaining)
            await super().advance(delta, step=delta)
            await self.settle()
            remaining -= delta

    def reason(self) -> str | None:
        found = self.hass.states.get(REASON)
        return None if found is None else found.state

    def unit_mode(self) -> str | None:
        found = self.hass.states.get(UNIT)
        return None if found is None else found.state

    def messages_of(self, key: str) -> list[str]:
        return [
            str(call.data["message"])
            for call in self.notified
            if call.data.get("notification_id") == f"cave_cooling_{ROOM}_{key}"
        ]
