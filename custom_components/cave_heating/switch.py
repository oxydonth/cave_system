"""The home's switches, each only while ``heating.yaml`` configures it. A feature that declares
its switch (``features.py``, work package 118) gets it from the one class ``FeatureSwitch``. The
others have a class here: ``switch.cave_preheat``
(concept section 5.9, P10), ``switch.cave_window_reminder`` (concept section 5.10), the
holiday's ``switch.cave_holiday`` and ``switch.cave_holiday_warmup`` (concept section 5.11) and
``switch.cave_mould_protection`` (concept section 5.12, M9), ``switch.cave_airing_reminder``
(concept section 5.14), ``switch.cave_summer_hints`` (concept section 5.15),
``switch.cave_dry_air`` (concept section 5.17), ``switch.cave_leaving_note`` (concept section
5.18), and ``switch.cave_day_off_today`` and ``switch.cave_day_off_tomorrow`` (concept section
5.20). And ``switch.cave_on_our_way`` (concept section 5.21), while the home has ``presence``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import AIRING_REMINDER, DRY_AIR, LEAVING_NOTE, ON_OUR_WAY, SUMMER_HINTS
from .days_off import AHEAD
from .entity import HomeEntity
from .features import DeclaredEntity, DeclaredSwitch, Feature
from .runtime import HOLIDAY, MOULD_PROTECTION, PREHEAT, WINDOW_REMINDER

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

    def add_declared(found: Sequence[tuple[Feature[Any] | None, DeclaredEntity]]) -> None:
        async_add_entities(
            made(declared)(runtime, feature)
            for feature, declared in found
            if feature is not None and isinstance(declared, DeclaredSwitch)
        )

    def add_home(keys: set[str]) -> None:
        entities: list[SwitchEntity] = []
        if PREHEAT in keys:
            runtime.home_extras.add(PREHEAT)
            entities.append(PreheatSwitch(runtime))
        if WINDOW_REMINDER in keys:
            runtime.home_extras.add(WINDOW_REMINDER)
            entities.append(WindowReminderSwitch(runtime))
        if AIRING_REMINDER in keys:
            runtime.home_extras.add(AIRING_REMINDER)
            entities.append(AiringReminderSwitch(runtime))
        if SUMMER_HINTS in keys:
            runtime.home_extras.add(SUMMER_HINTS)
            entities.append(SummerHintsSwitch(runtime))
        if DRY_AIR in keys:
            runtime.home_extras.add(DRY_AIR)
            entities.append(DryAirSwitch(runtime))
        if LEAVING_NOTE in keys:
            runtime.home_extras.add(LEAVING_NOTE)
            entities.append(LeavingNoteSwitch(runtime))
        if ON_OUR_WAY in keys:
            runtime.home_extras.add(ON_OUR_WAY)
            entities.append(OnOurWaySwitch(runtime))
        if HOLIDAY in keys:
            entities += [HolidaySwitch(runtime), HolidayWarmupSwitch(runtime)]
        if MOULD_PROTECTION in keys:
            runtime.home_extras.add(MOULD_PROTECTION)
            entities.append(MouldProtectionSwitch(runtime))
        for key in AHEAD:
            if key in keys:
                runtime.home_extras.add(key)
                entities.append(DayOffSwitch(runtime, key))
        async_add_entities(entities)

    add_home(runtime.wanted_home_extras())
    runtime.register_home_adder(add_home)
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


class AiringReminderSwitch(HomeEntity, SwitchEntity):
    """On: the airing reminder judges each morning and notifies. Off: nothing is sent and no day
    is counted (A6).

    The state is kept in the controller's state file, not restored by Home Assistant; it is on
    the first time the switch appears. The attribute ``rooms`` names the rooms that take part
    and ``last`` what the reminder found last: the day, the result, the rooms named and the dew
    points (A7).
    """

    _attr_translation_key = AIRING_REMINDER

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_airing_reminder``."""
        super().__init__(runtime, "switch", AIRING_REMINDER)

    @property
    def is_on(self) -> bool:
        """Whether the reminder notifies."""
        airing = self.runtime.airing
        return airing is not None and airing.switch_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``rooms`` and ``last`` (A6, A7)."""
        airing = self.runtime.airing
        return {
            "rooms": list(airing.covered) if airing is not None else [],
            "last": airing.shown() if airing is not None else None,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the reminder judge and notify."""
        self.runtime.set_airing_reminder(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Hold every message back."""
        self.runtime.set_airing_reminder(False)


class SummerHintsSwitch(HomeEntity, SwitchEntity):
    """On: the summer hints and the messages about a damp room are sent (concept section 5.15).
    Off: nothing is sent; the sensors of the marked rooms go on.

    The state is kept in the controller's state file, not restored by Home Assistant; it is on
    the first time the switch appears. The attribute ``last`` says what each hint found last.
    """

    _attr_translation_key = SUMMER_HINTS

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_summer_hints``."""
        super().__init__(runtime, "switch", SUMMER_HINTS)

    @property
    def is_on(self) -> bool:
        """Whether the hints are sent."""
        hints = self.runtime.summer_hints
        return hints is not None and hints.switch_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``last``."""
        hints = self.runtime.summer_hints
        return {"last": hints.shown() if hints is not None else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Send the hints."""
        self.runtime.set_summer_hints(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send nothing."""
        self.runtime.set_summer_hints(False)


class DryAirSwitch(HomeEntity, SwitchEntity):
    """On: the "Dry air" message is sent (concept section 5.17). Off: nothing is sent and one
    that stands is removed; the rooms' days are counted all the same.

    The state is kept in the controller's state file, not restored by Home Assistant; it is on
    the first time the switch appears. The attribute ``rooms`` names the rooms that take part,
    ``dry`` the ones that are dry now and ``last`` the day and rooms of the last message.
    """

    _attr_translation_key = DRY_AIR

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_dry_air``."""
        super().__init__(runtime, "switch", DRY_AIR)

    @property
    def is_on(self) -> bool:
        """Whether the message is sent."""
        dry = self.runtime.dry_air
        return dry is not None and dry.switch_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``rooms``, ``dry`` and ``last``."""
        dry = self.runtime.dry_air
        return {
            "rooms": list(dry.rooms) if dry is not None else [],
            "dry": dry.dry() if dry is not None else [],
            "last": dry.shown() if dry is not None else None,
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the message be sent."""
        self.runtime.set_dry_air(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send nothing."""
        self.runtime.set_dry_air(False)


class _HolidaySwitch(HomeEntity, SwitchEntity):
    """A switch of the holiday (concept section 5.11), kept in the controller's state file."""

    _key: str

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_<key>``."""
        super().__init__(runtime, "switch", self._key)
        self._attr_translation_key = self._key

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.holiday is not None


class HolidaySwitch(_HolidaySwitch):
    """On: the holiday set by the dates on the dashboard acts (H1). Off the first time it
    appears; it turns itself off once its holiday is over. Switching it on is refused without
    both dates, with the end not after the start, or for a holiday that is over (H9)."""

    _key = "holiday"

    @property
    def is_on(self) -> bool:
        """Whether the dashboard's holiday acts."""
        holiday = self.runtime.holiday
        return holiday is not None and holiday.armed

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Arm the dashboard's holiday."""
        self.runtime.set_holiday_switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """End the dashboard's holiday, also one in effect."""
        self.runtime.set_holiday_switch(False)


class HolidayWarmupSwitch(_HolidaySwitch):
    """On: every holiday ends with the warm-up for the return (H3). On the first time it
    appears, and kept for every holiday after it, from the dashboard or the calendar."""

    _key = "holiday_warmup"

    @property
    def is_on(self) -> bool:
        """Whether a holiday ends with the warm-up."""
        holiday = self.runtime.holiday
        return holiday is not None and holiday.warmup

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Warm up before the return."""
        self.runtime.set_holiday_warmup(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """No warm-up: the holiday temperature holds until the end."""
        self.runtime.set_holiday_warmup(False)


class MouldProtectionSwitch(HomeEntity, SwitchEntity):
    """On: a room whose mould risk is high is kept at the protection temperature or warmer
    (row 4a, M9). Off: the mould guard only shows and notifies.

    The state is kept in the controller's state file, not restored by Home Assistant; it is off
    the first time the switch appears. The attribute ``rooms`` names the rooms the guard covers,
    which the notification package's "High humidity" leaves out (M11).
    """

    _attr_translation_key = MOULD_PROTECTION

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_mould_protection``."""
        super().__init__(runtime, "switch", MOULD_PROTECTION)

    @property
    def is_on(self) -> bool:
        """Whether the protection may raise a room's target."""
        guard = self.runtime.mould
        return guard is not None and guard.switch_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``rooms``: the ids of the rooms the mould guard covers (M1, M11)."""
        guard = self.runtime.mould
        return {"rooms": guard.covered() if guard is not None else []}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the protection raise a room whose risk is high."""
        self.runtime.set_mould_protection(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """End every protection; each room returns to what rows 4b to 8 give it."""
        self.runtime.set_mould_protection(False)


class LeavingNoteSwitch(HomeEntity, SwitchEntity):
    """On: the note of what is still open or on is sent (concept section 5.18). Off: none is, and
    the window reminder's message at leaving stays away too (J9).

    The state is kept in the controller's state file, not restored by Home Assistant; it is on
    the first time the switch appears. The attribute ``last``, which the recorder does not keep,
    says what came of the last time.
    """

    _attr_translation_key = LEAVING_NOTE
    _unrecorded_attributes = frozenset({"last"})

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_leaving_note``."""
        super().__init__(runtime, "switch", LEAVING_NOTE)

    @property
    def is_on(self) -> bool:
        """Whether the note is sent."""
        leaving = self.runtime.leaving
        return leaving is not None and leaving.switch_on

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``last``: ``sent``, ``nothing``, ``came_back``, ``switched_off`` or ``failed``."""
        leaving = self.runtime.leaving
        return {"last": leaving.last if leaving is not None else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Send the note."""
        self.runtime.set_leaving_note(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Send none."""
        self.runtime.set_leaving_note(False)


class DayOffSwitch(HomeEntity, SwitchEntity):
    """On: today, or tomorrow, was chosen as a day off, and the rooms follow their Sunday on it
    (concept section 5.20, DO5). The controller keeps the date, so at midnight "tomorrow" is off
    and "today" on, and a day later "today" is off.

    The attribute ``public_holiday`` says whether the calendar names the day, None while it was
    not read; ``follows_sunday`` whether the rooms follow their Sunday on it, for either reason.
    The recorder keeps neither.
    """

    _unrecorded_attributes = frozenset({"public_holiday", "follows_sunday"})

    def __init__(self, runtime: HeatingRuntime, key: str) -> None:
        """Set the entity ID ``switch.cave_<key>``."""
        super().__init__(runtime, "switch", key)
        self._attr_translation_key = key
        self._key = key

    @property
    def is_on(self) -> bool:
        """Whether the day was chosen by hand."""
        return self.runtime.day_off_shown(self._key)[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``public_holiday`` and ``follows_sunday``."""
        return self.runtime.day_off_shown(self._key)[1]

    async def async_turn_on(self, **kwargs: Any) -> None:
        """The rooms follow their Sunday on the day."""
        self.runtime.set_day_off(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """The day is an ordinary one again, unless it is a public holiday."""
        self.runtime.set_day_off(self._key, False)


class OnOurWaySwitch(HomeEntity, SwitchEntity):
    """On: somebody is coming home, and every room that follows away is warmed to its own comfort
    temperature (concept section 5.21). It turns itself off when they are there, and after six
    hours. Off takes it back. Switching it on is refused where it would do nothing (Z2)."""

    _attr_translation_key = ON_OUR_WAY

    def __init__(self, runtime: HeatingRuntime) -> None:
        """Set the entity ID ``switch.cave_on_our_way``."""
        super().__init__(runtime, "switch", ON_OUR_WAY)

    @property
    def available(self) -> bool:
        """Gone from the file: unavailable until the registry entry is removed."""
        return self.runtime.on_our_way is not None

    @property
    def is_on(self) -> bool:
        """Whether the rooms are warmed for the arrival now."""
        way = self.runtime.on_our_way
        return way is not None and way.running(dt_util.utcnow())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """``until``: when it ends if nobody comes; none while it is off."""
        way = self.runtime.on_our_way
        run = way.run if way is not None and self.is_on else None
        return {"until": run.until.isoformat() if run is not None else None}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Warm the rooms."""
        self.runtime.set_on_our_way(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Take it back."""
        self.runtime.set_on_our_way(False)
