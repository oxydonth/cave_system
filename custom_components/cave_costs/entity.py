"""The entities of concept section 15.9 and their IDs.

Every entity ID is ``<platform>.cave_costs_<key>`` and every unique ID is ``<key>``; ``plan``
lists them all for a configuration, so that the platforms create exactly these and the runtime
removes the registry entries of entities that a new configuration no longer has. The entities
hold no state of their own: they show the runtime's report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, HOME
from .cooling import COOLING_PERIODS
from .language import Said
from .report import ESTIMATE_PERIODS, PERIODS, scopes

if TYPE_CHECKING:
    from .runtime import CostsRuntime
    from .schema import CostsConfig

MANUFACTURER = "cave_system"
DEVICE_INFO = DeviceInfo(
    identifiers={(DOMAIN, "costs")},
    translation_key="costs",
    manufacturer=MANUFACTURER,
    model="Heating costs",
)


@dataclass(frozen=True, slots=True)
class Planned:
    """One entity: its platform, key, what it shows and for which radiator, room or period."""

    platform: str
    key: str
    what: str
    scope: str | None = None
    period: str | None = None
    placeholders: dict[str, str] = field(default_factory=dict)

    @property
    def entity_id(self) -> str:
        return f"{self.platform}.cave_costs_{self.key}"


def plan(config: CostsConfig | None, cooled: dict[str, str] | None = None) -> list[Planned]:
    """Every entity of a configuration; none without one. ``cooled`` are the cooled rooms whose
    cooling costs are shown (id to name): those of ``cooling`` in costs.yaml that the applied
    cooling.yaml has; without any, no cooling entity exists."""
    if config is None:
        return []
    planned: list[Planned] = []
    for radiator in config.radiators:
        planned.append(
            Planned(
                "sensor",
                f"{radiator.id}_reading",
                "reading",
                radiator.id,
                None,
                {"radiator": radiator.name},
            )
        )
    names = {room.id: room.name for room in config.rooms}
    for scope in scopes(config):
        for period in (*PERIODS, *ESTIMATE_PERIODS):
            placeholders = {"room": names.get(scope, "")}
            planned.append(
                Planned("sensor", f"{scope}_units_{period}", "units", scope, period, placeholders)
            )
            planned.append(
                Planned("sensor", f"{scope}_cost_{period}", "cost", scope, period, placeholders)
            )
    used = {radiator.room for radiator in config.radiators}
    for room in config.rooms:
        if room.own or room.id not in used:
            continue
        placeholders = {"room": room.name}
        planned.append(
            Planned(
                "sensor", f"{room.id}_degree_hours", "degree_hours", room.id, None, placeholders
            )
        )
        planned.append(
            Planned(
                "sensor", f"{room.id}_heating_hours", "heating_hours", room.id, None, placeholders
            )
        )
    if config.electricity is not None:
        for scope, name in [(HOME, ""), *((d.id, d.name) for d in config.electricity.devices)]:
            for period in COOLING_PERIODS:
                planned.append(
                    Planned(
                        "sensor",
                        f"{scope}_electricity_{period}",
                        "electricity",
                        scope,
                        period,
                        {"device": name},
                    )
                )
        planned.append(Planned("sensor", "electricity_price", "electricity_price"))
    if cooled:
        for scope, name in [(HOME, ""), *cooled.items()]:
            for period in COOLING_PERIODS:
                planned.append(
                    Planned(
                        "sensor",
                        f"{scope}_cooling_{period}",
                        "cooling",
                        scope,
                        period,
                        {"room": name},
                    )
                )
    planned += [
        Planned("sensor", "calculator", "calculator"),
        Planned("select", "calculator_room", "calculator_room"),
        Planned("select", "calculator_change", "calculator_change"),
        Planned("number", "calculator_amount", "calculator_amount"),
        Planned("date", "calculator_from", "calculator_from"),
        Planned("date", "calculator_to", "calculator_to"),
        Planned("button", "calculate", "calculate"),
        Planned("sensor", "bill_check", "bill_check"),
        Planned("sensor", "monthly_information", "monthly_information"),
        Planned("sensor", "week_comparison", "week_comparison"),
        Planned("binary_sensor", "problem", "problem"),
        Planned("date", "week_a", "week_a"),
        Planned("date", "week_b", "week_b"),
        Planned("select", "reading_radiator", "reading_radiator"),
        Planned("number", "reading_value", "reading_value"),
        Planned("number", "reading_reference_value", "reading_reference_value"),
        Planned("button", "record_reading", "record_reading"),
        Planned("button", "correct_reading", "correct_reading"),
        Planned("button", "confirm_reading", "confirm_reading"),
    ]
    if config.changes:
        planned.append(Planned("sensor", "changes", "changes"))
    return planned


def translation_key(planned: Planned) -> str:
    """The name's translation key: the home's figures are named without a room."""
    if planned.what in ("units", "cost", "cooling", "electricity"):
        kind = "device" if planned.what == "electricity" else "room"
        prefix = "home" if planned.scope == HOME else kind
        return f"{prefix}_{planned.what}_{planned.period}"
    return planned.what


class CostsEntity(Entity):
    """Shows the runtime's report; written whenever it changes."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_info = DEVICE_INFO

    def __init__(self, runtime: CostsRuntime, planned: Planned) -> None:
        self.runtime = runtime
        self.planned = planned
        self.entity_id = planned.entity_id
        self._attr_unique_id = planned.key
        self._attr_translation_key = translation_key(planned)
        self._attr_translation_placeholders = dict(planned.placeholders)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))


def planned_for(runtime: CostsRuntime, platform: str) -> list[Planned]:
    return [
        item for item in plan(runtime.config, runtime.cooled_names()) if item.platform == platform
    ]


def said_in(value: Any, language: str) -> Any:
    """``value`` with every sentence of a table in it written in ``language``, as plain text;
    numbers and words stay as they are."""
    if isinstance(value, Said):
        return value.in_(language)
    if isinstance(value, dict):
        return {key: said_in(item, language) for key, item in value.items()}
    if isinstance(value, list):
        return [said_in(item, language) for item in value]
    return value


def attributes(value: dict[str, Any], language: str) -> dict[str, Any]:
    """Attributes without the ones that are empty, so the state stays small, their sentences in
    ``language``."""
    return {
        key: said_in(item, language) for key, item in value.items() if item not in (None, [], {})
    }
