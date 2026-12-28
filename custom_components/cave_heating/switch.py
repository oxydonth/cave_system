"""The home's switches, each only while ``heating.yaml`` configures it. A feature declares its
switch (``features.py``, work package 118) and gets it from the one class ``FeatureSwitch``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .entity import HomeEntity
from .features import DeclaredEntity, DeclaredSwitch, Feature

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches the file asks for, also after a reload."""
    runtime = entry.runtime_data

    def add_declared(feature: Feature[Any] | None, declared: DeclaredEntity) -> None:
        if feature is None or not isinstance(declared, DeclaredSwitch):
            raise TypeError("a declared switch is a DeclaredSwitch of a feature")
        async_add_entities([made(declared)(runtime, feature)])

    runtime.register_declared_adder(Platform.SWITCH, add_declared)


class FeatureSwitch(HomeEntity, SwitchEntity):
    """A switch that a feature declares (``features.py``). It asks the feature for all it shows
    and hands it each press. The state is kept in the controller's state file, not restored by
    Home Assistant."""

    declared: DeclaredSwitch

    def __init__(self, runtime: HeatingRuntime, feature: Feature[Any]) -> None:
        """Set the entity ID ``switch.cave_<key>``."""
        super().__init__(runtime, self.declared.platform, self.declared.key)
        self.feature = feature

    @property
    def available(self) -> bool:
        """Always, or as long as the feature exists, as it declares."""
        return self.feature.instance is not None or not self.declared.gone_with_feature

    @property
    def is_on(self) -> bool:
        """What the feature says."""
        return self.feature.is_on(self.declared.key, dt_util.utcnow())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What the feature says."""
        return dict(self.feature.attributes(self.declared.key, dt_util.utcnow()))

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Hand it to the feature, which may refuse."""
        self.runtime.turn(self.feature, self.declared.key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hand it to the feature, which may refuse."""
        self.runtime.turn(self.feature, self.declared.key, False)


def made(switch: DeclaredSwitch) -> type[FeatureSwitch]:
    """The class of one declared switch. Each has its own, because Home Assistant collects
    ``_unrecorded_attributes`` when a class is made: set on the object, they would be recorded."""

    class Made(FeatureSwitch):
        declared = switch
        _attr_translation_key = switch.key
        _unrecorded_attributes = switch.unrecorded

    return Made
