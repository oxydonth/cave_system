"""``sensor.cave_laundry_<id>``: a machine's state (concept section 17.4).

``idle``, ``running``, ``done`` or ``stopped``; unknown while the machine is idle and its plug's
power is unknown (L5). The attributes describe the current or last run: ``power`` (W, as last
read), ``started``, ``finished``, ``duration`` (minutes) and ``energy`` (kWh, unknown when the
counter went down or could not be read, L5); ``since``, when the state began as far as it is
known; and for a stopped run its ``reason`` (``switched_off`` or ``unreachable``, L6).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SENSOR_ENTITY
from .entity import LaundryEntity
from .logic import Phase

if TYPE_CHECKING:
    from .runtime import CaveLaundryConfigEntry, LaundryRuntime

PARALLEL_UPDATES = 0


def _iso(moment: float | None) -> str | None:
    return None if moment is None else datetime.fromtimestamp(moment, tz=UTC).isoformat()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveLaundryConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one sensor per machine."""
    runtime = entry.runtime_data
    if runtime is not None:
        async_add_entities(LaundrySensor(runtime, machine_id) for machine_id in runtime.machines)


class LaundrySensor(LaundryEntity, SensorEntity):
    """The machine's state."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [phase.value for phase in Phase]
    _attr_translation_key = "machine"
    _attr_name = None

    def __init__(self, runtime: LaundryRuntime, machine_id: str) -> None:
        """Set the entity ID."""
        super().__init__(runtime, machine_id, SENSOR_ENTITY.format(machine_id), "state")

    @property
    def native_value(self) -> str | None:
        """The phase, or unknown."""
        return self.logic.state

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The current or last run."""
        logic = self.logic
        run = logic.run
        duration = logic.duration()
        # Only where a price entity priced a run, or could not (K14, K15).
        priced: dict[str, Any] = {}
        if run.euros is not None:
            priced["euros"] = run.euros
        if run.not_priced is not None:
            priced["not_priced"] = run.not_priced
        return {
            "power": logic.watts,
            "started": _iso(run.started),
            "finished": _iso(run.finished) if run.phase is not Phase.RUNNING else None,
            "duration": None if duration is None else round(duration / 60),
            "energy": None if run.energy is None else round(run.energy, 2),
            "since": _iso(logic.since),
            "reason": None if run.reason is None else run.reason.value,
            **priced,
        }
