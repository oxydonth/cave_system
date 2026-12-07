"""``switch.cave_preheat`` (concept section 5.9, P10), while ``heating.yaml`` configures
``preheat``."""
"""The home's switches, each only while ``heating.yaml`` configures it:
``switch.cave_window_reminder`` (concept section 5.10)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HomeEntity
from .runtime import PREHEAT
from .runtime import WINDOW_REMINDER

if TYPE_CHECKING:
    from .runtime import CaveHeatingConfigEntry, HeatingRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CaveHeatingConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the pre-heat's switch while the file asks for it, also after a reload."""
    runtime = entry.runtime_data

    def add_home(keys: set[str]) -> None:
        if PREHEAT in keys:
            runtime.home_extras.add(PREHEAT)
            async_add_entities([PreheatSwitch(runtime)])
    """Add the switches the file asks for, also after a reload."""
    runtime = entry.runtime_data

    def add_home(keys: set[str]) -> None:
        entities: list[SwitchEntity] = []
        if WINDOW_REMINDER in keys:
            runtime.home_extras.add(WINDOW_REMINDER)
            entities.append(WindowReminderSwitch(runtime))
        async_add_entities(entities)

    add_home(runtime.wanted_home_extras())
    runtime.register_home_adder(add_home)


class PreheatSwitch(HomeEntity, SwitchEntity):
    """On: pre-heat may start early. Off: it learns and shows, and starts nothing early.

    The state is kept in the controller's state file, not restored by Home Assistant; it is off
    the first time the switch appears (the owner's decision 4).
    """

    _attr_translation_key = PREHEAT

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_preheat``."""
        super().__init__(runtime, "switch", PREHEAT)

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.preheat is not None

    @property
    def is_on(self) -> bool:
        """Whether pre-heat may start early."""
        preheat = self.runtime.preheat
        return preheat is not None and preheat.switch_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let pre-heat start early."""
        self.runtime.set_preheat_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """End every pre-heat that runs and start none early; the rooms go on learning."""
        self.runtime.set_preheat_switch(False)
class WindowReminderSwitch(HomeEntity, SwitchEntity):
    """On: the window-open reminder notifies. Off: no reminder and no leaving message (W5).

    The state is kept in the controller's state file, not restored by Home Assistant; it is on
    the first time the switch appears. The attribute ``rooms`` names the rooms of heating.yaml
    the reminder covers, which the notification package's "Window left open" leaves out (W10).
    """

    _attr_translation_key = WINDOW_REMINDER

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_window_reminder``."""
        super().__init__(runtime, "switch", WINDOW_REMINDER)

    @property
    def is_on(self) -> bool:
        """Whether the reminder notifies."""
        reminder = self.runtime.window_reminder
        return reminder is not None and reminder.switch_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``rooms``: the ids of the rooms of heating.yaml the reminder covers (W1, W10)."""
        reminder = self.runtime.window_reminder
        return {"rooms": reminder.covered() if reminder is not None else []}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the reminder notify; a reminder held back meanwhile goes out at once."""
        self.runtime.set_window_reminder(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hold every reminder and the leaving message back."""
        self.runtime.set_window_reminder(False)
