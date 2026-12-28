"""The five features that change a room's target and declare their entities (work package 118):
the pre-heat, the mould guard, "on our way", the days off and the holiday.

What each refuses, and that nothing has changed then. What fails in a declaration, which stops
neither the evaluation nor a command, the mould protection or a room that is switched off. And a
restart and a reload in the middle of a holiday, its warm-up and a warm-up on request (of a
pre-heat: ``tests/fritz_home/test_preheat.py``). The home is that of ``test_on_our_way_ha.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.cave_heating import runtime
from custom_components.cave_heating.const import DOMAIN
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.features import OptionalFeature
from custom_components.cave_heating.preheat import Run
from tests.cave_heating.test_on_our_way_ha import (
    END,
    GUEST,
    HOLIDAY_ROW,
    HOLIDAY_SWITCH,
    HOUR,
    MIN,
    SET_BACK,
    START,
    T0,
    WARM,
    WARMUP_FROM,
    WAY,
    Flat,
    heating,
    trv,
)

DAMP: Final = "bedroom"
SENSORS: Final = {
    "temperature_sensor": "sensor.bedroom_temperature",
    "humidity_sensor": "sensor.bedroom_humidity",
}
BLOCKS: Final[dict[str, Any]] = {
    "preheat": {},
    "mould": {},
    "days_off": {},
    "holiday": {},
    "guest_mode": {"entity": GUEST},
    "outdoor_temperature": "sensor.outdoor",
}
WARMUP_SWITCH: Final = "switch.cave_holiday_warmup"


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


@pytest.fixture
def flat(hass: HomeAssistant, home: Any, freezer: FrozenDateTimeFactory) -> Flat:
    return Flat(hass, home, freezer)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The state file's delayed write may still wait at the end."""
    return True


def everything(**fields: Any) -> dict[str, Any]:
    """The home with the blocks of the five, a damp bedroom and a schedule in every room."""
    return heating(rooms={DAMP: {**SENSORS, "eco_temperature": 15.0}}, **BLOCKS | fields)


def damp(flat: Flat) -> None:
    """The bedroom's sensors report: the coldest wall is humid enough for mould."""
    flat.home.set("sensor.outdoor", "2", unit_of_measurement="°C")
    flat.home.set(SENSORS["temperature_sensor"], "17.5", unit_of_measurement="°C")
    flat.home.set(SENSORS["humidity_sensor"], "64", unit_of_measurement="%")


async def begin(flat: Flat, **fields: Any) -> None:
    flat.home.set(GUEST, "off")
    damp(flat)
    await flat.start(everything(**fields))


async def dates(flat: Flat, start: datetime | None = START, end: datetime | None = END) -> None:
    for which, value in (("start", start), ("end", end)):
        if value is not None:
            await flat.call(
                "datetime",
                "set_value",
                f"datetime.cave_holiday_{which}",
                datetime=value.isoformat(),
            )


# --- What is refused changes nothing --------------------------------------------------------------


async def in_order(flat: Flat) -> None:
    """Nothing."""


async def away_and_off(flat: Flat) -> None:
    await flat.leave()
    await flat.mode("off")


async def away_and_off_with_guests(flat: Flat) -> None:
    await away_with_guests(flat)
    await flat.mode("off")


async def away_with_guests(flat: Flat) -> None:
    await flat.leave()
    flat.home.set(GUEST, "on")
    await flat.home.settle()


async def only_the_end(flat: Flat) -> None:
    await dates(flat, start=None)


async def only_the_start(flat: Flat) -> None:
    await dates(flat, end=None)


async def the_wrong_way_round(flat: Flat) -> None:
    await dates(flat, END, START)


async def of_no_length(flat: Flat) -> None:
    await dates(flat, START, START)


async def in_the_past(flat: Flat) -> None:
    await dates(flat, T0 - 48 * HOUR, T0)


async def planned(flat: Flat) -> None:
    await flat.set_holiday()


type Act = Callable[[Any], None]


def turned(feature: str, key: str, on: bool = True) -> Act:
    """What the entity of a declared switch does when it is pressed."""
    return lambda controller: controller.turn(getattr(controller, feature), key, on)


ON_THE_WAY: Final = turned("_on_our_way", "on_our_way")
HOLIDAY: Final = turned("_holiday", "holiday")

REFUSALS: Final[dict[str, tuple[Callable[[Flat], Awaitable[None]], Act, str]]] = {
    "on our way, somebody home": (in_order, ON_THE_WAY, "on_our_way_not_set_back"),
    "on our way, a holiday planned": (planned, ON_THE_WAY, "on_our_way_not_set_back"),
    "on our way, the heating off": (away_and_off, ON_THE_WAY, "on_our_way_heating_off"),
    "on our way, the heating off and guests": (
        away_and_off_with_guests,
        ON_THE_WAY,
        "on_our_way_heating_off",
    ),
    "on our way, guests": (away_with_guests, ON_THE_WAY, "refused_guest_mode"),
    "holiday, no dates": (in_order, HOLIDAY, "holiday_dates_missing"),
    "holiday, no start": (only_the_end, HOLIDAY, "holiday_dates_missing"),
    "holiday, no end": (only_the_start, HOLIDAY, "holiday_dates_missing"),
    "holiday, end before start": (the_wrong_way_round, HOLIDAY, "holiday_end_before_start"),
    "holiday, end at start": (of_no_length, HOLIDAY, "holiday_end_before_start"),
    "holiday, over": (in_the_past, HOLIDAY, "holiday_over"),
    "start after the end": (
        planned,
        lambda controller: controller.set_holiday_start(END),
        "holiday_end_before_start",
    ),
    "end before the start": (
        planned,
        lambda controller: controller.set_holiday_end(START),
        "holiday_end_before_start",
    ),
    "holiday temperature": (
        planned,
        lambda controller: controller.set_holiday_number("temperature", 99.0),
        "temperature_out_of_range",
    ),
    "end button": (
        planned,
        lambda controller: controller.end_holiday(),
        "holiday_none_in_effect",
    ),
}


def watched(flat: Flat, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[str]]:
    """The controller, and each evaluation from now on."""
    controller = flat.home.runtime()
    evaluated: list[str] = []
    evaluate = controller._evaluate

    def seen() -> None:
        evaluated.append("evaluated")
        evaluate()

    monkeypatch.setattr(controller, "_evaluate", seen)
    for thermostat in flat.thermostats.values():
        thermostat.commands.clear()
    return controller, evaluated


def commands(flat: Flat) -> list[Any]:
    return [command for thermostat in flat.thermostats.values() for command in thermostat.commands]


@pytest.mark.parametrize(("prepare", "act", "key"), REFUSALS.values(), ids=REFUSALS)
async def test_a_refusal_reaches_the_person_and_changes_nothing(
    flat: Flat,
    monkeypatch: pytest.MonkeyPatch,
    prepare: Callable[[Flat], Awaitable[None]],
    act: Act,
    key: str,
) -> None:
    await begin(flat)
    await prepare(flat)
    controller, evaluated = watched(flat, monkeypatch)
    before, shown = controller._serialize(), flat.hass.states.async_all()
    with pytest.raises(ServiceValidationError) as raised:
        act(controller)
    await flat.home.settle()
    assert (raised.value.translation_domain, raised.value.translation_key) == (DOMAIN, key)
    assert controller._serialize() == before
    assert flat.hass.states.async_all() == shown
    assert (evaluated, commands(flat)) == ([], [])


async def test_a_refused_holiday_is_told_with_its_dates(flat: Flat) -> None:
    await begin(flat)
    await the_wrong_way_round(flat)
    controller = flat.home.runtime()
    with pytest.raises(ServiceValidationError) as raised:
        HOLIDAY(controller)
    stamp = controller.holiday.stamp
    assert raised.value.translation_placeholders == {"start": stamp(END), "end": stamp(START)}


async def test_pressed_again_while_it_runs_it_is_neither_refused_nor_longer(flat: Flat) -> None:
    """Also when the home is not set back any more, where a first press would be refused."""
    await begin(flat)
    await flat.mode("away")
    await flat.press()
    until = flat.home.state(WAY).attributes["until"]
    await flat.mode("auto")
    await flat.pass_time(10 * MIN)
    await flat.press()
    assert (flat.state(WAY), flat.home.state(WAY).attributes["until"]) == ("on", until)


async def test_the_pre_heat_switched_off_ends_what_runs_before_any_evaluation(flat: Flat) -> None:
    """Even if the evaluation of the room then failed."""
    await begin(flat)
    feature = flat.home.runtime()._preheat
    rooms = feature.instance.rooms.values()
    assert rooms
    for room in rooms:
        room.run = Run(END, START, probe=False, on_time=True)
    feature.turn("preheat", False, T0)
    assert [room.run for room in rooms] == [None] * len(rooms)


@pytest.mark.parametrize("on", [True, False])
@pytest.mark.parametrize("switch", ["holiday", "holiday_warmup"])
async def test_a_switch_of_the_holiday_refuses_without_the_block(
    flat: Flat, monkeypatch: pytest.MonkeyPatch, switch: str, on: bool
) -> None:
    await begin(flat, holiday=None)
    controller, evaluated = watched(flat, monkeypatch)
    before = controller._serialize()
    with pytest.raises(ServiceValidationError) as raised:
        turned("_holiday", switch, on)(controller)
    assert raised.value.translation_key == "holiday_not_configured"
    assert (controller._serialize(), evaluated) == (before, [])


WITHOUT: Final = {
    "preheat": ("_preheat", "preheat"),
    "mould": ("_mould", "mould_protection"),
    "days_off": ("_days_off", "day_off_today"),
    "presence": ("_on_our_way", "on_our_way"),
}


@pytest.mark.parametrize("block", WITHOUT)
async def test_the_switch_of_another_does_nothing_without_the_block(
    flat: Flat, monkeypatch: pytest.MonkeyPatch, block: str
) -> None:
    await begin(flat, **{block: None})
    controller, evaluated = watched(flat, monkeypatch)
    before = controller._serialize()
    for on in (True, False):
        turned(*WITHOUT[block], on)(controller)
    assert (controller._serialize(), evaluated) == (before, [])


@pytest.mark.parametrize(
    ("switch", "attribute"), [(HOLIDAY_SWITCH, "holiday"), (WARMUP_SWITCH, "holiday"), (WAY, "way")]
)
async def test_a_switch_whose_feature_does_not_exist_is_unavailable(
    flat: Flat, switch: str, attribute: str
) -> None:
    """The file asks for it, and it could not be set up. "On" or "off" would be a lie."""
    await begin(flat)
    controller = flat.home.runtime()
    feature = controller._holiday if attribute == "holiday" else controller._on_our_way
    assert flat.state(switch) in ("on", "off")
    feature.instance = None
    controller._evaluate()
    await flat.home.settle()
    assert flat.state(switch) == "unavailable"
    assert feature.is_on(switch.removeprefix("switch.cave_"), T0) is False


@pytest.mark.parametrize(
    ("place", "switches", "attributes"),
    [
        ("_preheat", ["preheat"], {}),
        ("_mould", ["mould_protection"], {"rooms": []}),
        ("_days_off", ["day_off_today", "day_off_tomorrow"], {}),
    ],
)
async def test_the_switches_of_the_others_stay_and_are_off(
    flat: Flat, place: str, switches: list[str], attributes: dict[str, Any]
) -> None:
    await begin(flat)
    controller = flat.home.runtime()
    getattr(controller, place).instance = None
    controller._evaluate()
    await flat.home.settle()
    for switch in switches:
        state = flat.home.state(f"switch.cave_{switch}")
        assert state.state == "off"
        own = dict(state.attributes)
        assert own.pop("friendly_name")
        assert own == attributes


async def test_a_day_off_follows_its_sunday_and_its_attributes_are_not_recorded(flat: Flat) -> None:
    await begin(flat)
    await flat.call("switch", "turn_on", "switch.cave_day_off_today")
    for day, chosen in (("today", True), ("tomorrow", False)):
        state = flat.home.state(f"switch.cave_day_off_{day}")
        assert state.state == ("on" if chosen else "off")
        assert state.attributes["follows_sunday"] is chosen
        assert state.attributes["public_holiday"] is None  # no calendar
        assert state.state_info is not None
        kept_out = state.state_info["unrecorded_attributes"]
        assert {"public_holiday", "follows_sunday"} <= kept_out


async def test_on_our_way_past_its_end_is_off_before_an_evaluation_has_ended_it(
    flat: Flat,
) -> None:
    await begin(flat)
    await flat.mode("away")
    await flat.press()
    feature = flat.home.runtime()._on_our_way
    until = feature.instance.run.until
    for now, on in ((until - MIN, until.isoformat()), (until, None)):
        assert feature.is_on("on_our_way", now) is (on is not None)
        assert feature.attributes("on_our_way", now) == {"until": on}


async def test_the_download_has_the_pre_heat_as_it_is_and_not_as_it_was_stored(
    flat: Flat,
) -> None:
    """The state file has it as it was at the last checkpoint."""
    await begin(flat)
    controller = flat.home.runtime()
    controller._preheat.instance.set_switch(True)  # no checkpoint
    assert controller._serialize()["preheat"]["switch"] is False
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    shown = await async_get_config_entry_diagnostics(flat.hass, entry)
    assert shown["preheat"]["switch"] is True


async def test_the_state_has_who_is_on_the_way_and_the_download_does_not(flat: Flat) -> None:
    await begin(flat)
    await flat.mode("away")
    await flat.press()
    controller = flat.home.runtime()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    stored = controller._serialize()["on_our_way"]
    assert stored["until"]
    assert controller.diagnostics()["on_our_way"] == stored
    shown = await async_get_config_entry_diagnostics(flat.hass, entry)
    assert shown["on_our_way"] == "**REDACTED**"


# --- What fails in a declaration ------------------------------------------------------------------


#: Each by its place in the controller: its name, its entities, and one press that it takes.
FIVE: Final[dict[str, tuple[str, set[str], tuple[str, bool]]]] = {
    "_preheat": ("the pre-heat", {"switch.preheat"}, ("switch.cave_preheat", True)),
    "_mould": (
        "the mould guard",
        {"switch.mould_protection", "number.mould_protection_temperature"},
        ("switch.cave_mould_protection", True),
    ),
    "_on_our_way": ("the warm-up on request", {"switch.on_our_way"}, (WAY, False)),
    "_days_off": (
        "the days off",
        {"switch.day_off_today", "switch.day_off_tomorrow"},
        ("switch.cave_day_off_today", True),
    ),
    "_holiday": (
        "the holiday mode",
        {
            *("switch.holiday", "switch.holiday_warmup", "sensor.holiday", "button.end_holiday"),
            *("datetime.holiday_start", "datetime.holiday_end"),
            *("number.holiday_temperature", "number.holiday_warmup_lead"),
        },
        (WARMUP_SWITCH, False),
    ),
}


def entity_id(declared: str) -> str:
    return declared.replace(".", ".cave_")


class Broken(RuntimeError):
    """An error nothing foresaw."""


def raising(*args: Any, **kwargs: Any) -> Any:
    raise Broken


@pytest.fixture
def at_the_start(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Breaks a feature's declaration in every controller built from now on, while ``place`` names
    the feature and ``fault`` what of it fails."""
    broken: dict[str, Any] = {"place": None, "fault": None}
    original = runtime.HeatingRuntime.__init__

    def init(self: runtime.HeatingRuntime, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        feature = getattr(self, str(broken["place"]))
        register = self.register_declared_adder

        def wanted(config: Any) -> bool:
            if broken["fault"] == "wanted":
                raise Broken
            return True

        def registers(platform: Any, adder: Any) -> None:
            def adds(owner: Any, entity: Any) -> None:
                if owner is feature and broken["fault"] == "adding":
                    raise Broken
                adder(owner, entity)

            register(platform, adds)

        monkeypatch.setattr(self, "register_declared_adder", registers)
        feature.entities = tuple(replace(entity, wanted=wanted) for entity in feature.entities)

    monkeypatch.setattr(runtime.HeatingRuntime, "__init__", init)
    return broken


async def the_rooms_go_on(flat: Flat) -> None:
    """After two damp hours the bedroom is at the protection temperature, the living room follows
    its schedule, and a room that is switched off has its thermostat off, where the thermostat's
    own frost protection holds."""
    controller = flat.home.runtime()
    controller._mould.instance.switch_on = True
    for _ in range(13):
        damp(flat)
        await flat.pass_time(10 * MIN)
    assert flat.target(DAMP) == 16.0
    assert flat.home.state(f"climate.cave_{DAMP}").attributes["reason"] == "mould"
    flat.home.set("schedule.living_room", "on")
    await flat.home.settle()
    assert flat.target("living_room") == 21.0
    await flat.call("climate", "set_hvac_mode", "climate.cave_guest_room", hvac_mode="off")
    assert flat.home.state(trv("guest_room")).state == "off"
    assert [room.error for room in controller.rooms.values()] == [None, None, None]


@pytest.mark.parametrize("fault", ["wanted", "adding"])
@pytest.mark.parametrize("place", FIVE)
async def test_a_declaration_that_fails_at_the_start_costs_only_its_entities(
    flat: Flat, at_the_start: dict[str, Any], place: str, fault: str
) -> None:
    name, entities, _ = FIVE[place]
    at_the_start.update(place=place, fault=fault)
    await begin(flat)
    step = "whether the file asks for " if fault == "wanted" else "adding "
    failing = {f"{name}: {step}{entity}": "Broken" for entity in entities}
    assert flat.home.runtime().diagnostics()["failing"] == failing
    others = {entity for _, found, _ in FIVE.values() for entity in found} - entities
    for entity in entities:
        assert flat.hass.states.get(entity_id(entity)) is None
    for entity in others:
        assert flat.home.state(entity_id(entity)).state != "unavailable"
    await the_rooms_go_on(flat)
    at_the_start.update(fault=None)
    await flat.home.reload(everything())
    assert flat.home.runtime().diagnostics()["failing"] == {}
    for entity in entities:
        assert flat.home.state(entity_id(entity)).state != "unavailable"
    assert flat.target(DAMP) == 16.0


@pytest.mark.parametrize("place", FIVE)
async def test_when_the_file_cannot_be_asked_on_a_reload_everything_stays(
    flat: Flat, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    """No entity goes: it would be missing from every page and automation."""
    name, entities, _ = FIVE[place]
    await begin(flat)
    controller = flat.home.runtime()
    feature = getattr(controller, place)
    instance, own = feature.instance, feature.entities
    with monkeypatch.context() as broken:
        if isinstance(feature, OptionalFeature):
            broken.setattr(feature, "block", raising)
            failing = {f"{name}: its configuration", f"{name}: whether the file asks for it"}
        else:
            asked = tuple(replace(entity, wanted=raising) for entity in own)
            broken.setattr(feature, "entities", asked)
            failing = {f"{name}: whether the file asks for {entity}" for entity in entities}
        await flat.home.reload(everything())
        assert set(controller._failing.kinds) == failing
        assert feature.instance is instance
        for entity in entities:
            assert flat.home.state(entity_id(entity)).state != "unavailable"
        await the_rooms_go_on(flat)
    await flat.home.reload(everything())
    assert controller._failing.kinds == {}


@pytest.mark.parametrize("place", FIVE)
async def test_a_press_that_fails_is_told_to_the_person_and_the_rooms_go_on(
    flat: Flat, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    """``turn`` has no guard, or a refusal would not arrive either. It does not come out of an
    evaluation, so nothing of one is left undone."""
    _, _, (switch, on) = FIVE[place]
    await begin(flat)
    controller = flat.home.runtime()
    monkeypatch.setattr(getattr(controller, place), "turn", raising)
    with pytest.raises(Broken):
        await flat.call("switch", "turn_on" if on else "turn_off", switch)
    await the_rooms_go_on(flat)
    assert controller._failing.kinds == {}


@pytest.mark.parametrize("step", ["reports", "download"])
@pytest.mark.parametrize("place", FIVE)
async def test_a_download_that_fails_has_the_kind_of_error_and_the_rest(
    flat: Flat, monkeypatch: pytest.MonkeyPatch, place: str, step: str
) -> None:
    await begin(flat)
    controller = flat.home.runtime()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    whole = await async_get_config_entry_diagnostics(flat.hass, entry)
    feature = getattr(controller, place)
    monkeypatch.setattr(feature, step, raising)
    shown = await async_get_config_entry_diagnostics(flat.hass, entry)
    if (place, step) != ("_on_our_way", "reports"):
        assert shown.pop(feature.key) == {"failed": "Broken"}
    else:  # ``TO_REDACT`` goes over the error as well
        assert shown.pop(feature.key) == "**REDACTED**"
    del whole[feature.key]
    assert shown == whole
    await the_rooms_go_on(flat)


# --- In the middle of a holiday, its warm-up and a warm-up on request -----------------------------


async def in_a_holiday(flat: Flat) -> None:
    await flat.on_holiday()


async def in_its_warm_up(flat: Flat) -> None:
    await flat.on_holiday()
    await flat.until(WARMUP_FROM + HOUR)


async def on_the_way(flat: Flat) -> None:
    await flat.mode("away")
    await flat.leave()
    await flat.press()


#: What is under way, the part of the state file, the rooms then, and the block that is taken out.
UNDER_WAY: Final[dict[str, tuple[Callable[[Flat], Awaitable[None]], str, Any, str]]] = {
    "a holiday": (in_a_holiday, "holiday", HOLIDAY_ROW, "holiday"),
    "its warm-up": (in_its_warm_up, "holiday", WARM, "holiday"),
    "on our way": (on_the_way, "on_our_way", WARM, "presence"),
}


def shown(flat: Flat) -> dict[str, Any]:
    """Every entity of the integration, by its unique ID: its ID, state and attributes."""
    registry = er.async_get(flat.hass)
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    return {
        f"{item.domain} {item.unique_id}": (item.entity_id, state.state, dict(state.attributes))
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        if (state := flat.hass.states.get(item.entity_id)) is not None
    }


def of(part: str, found: dict[str, Any]) -> dict[str, Any]:
    """The entities of ``part`` among those ``shown``."""
    holiday = {"home_end_holiday"} if part == "holiday" else set()
    return {
        name: what
        for name, what in found.items()
        if f"home_{part}" in name or name.split()[1] in holiday
    }


@pytest.mark.parametrize(
    ("under_way", "part", "rooms", "_block"), UNDER_WAY.values(), ids=UNDER_WAY
)
async def test_a_restart_in_the_middle_changes_no_entity_no_stored_part_and_no_target(
    flat: Flat, under_way: Callable[[Flat], Awaitable[None]], part: str, rooms: Any, _block: str
) -> None:
    await flat.start(heating())
    await under_way(flat)
    assert flat.rooms() == rooms
    before, stored = shown(flat), flat.home.runtime()._serialize()
    for thermostat in flat.thermostats.values():
        thermostat.commands.clear()
    await flat.restart()
    assert shown(flat) == before
    assert flat.home.runtime()._serialize()[part] == stored[part]
    assert (flat.rooms(), commands(flat)) == (rooms, [])


@pytest.mark.parametrize(("under_way", "part", "rooms", "block"), UNDER_WAY.values(), ids=UNDER_WAY)
async def test_the_block_taken_out_in_the_middle_ends_it_and_put_back_begins_anew(
    flat: Flat, under_way: Callable[[Flat], Awaitable[None]], part: str, rooms: Any, block: str
) -> None:
    """The entities go and come back, with the name the person gave; what was stored is forgotten,
    and the rooms are at what the home says without it."""
    await flat.start(heating())
    first, fresh = of(part, shown(flat)), flat.home.runtime()._serialize().get(part)
    assert len(first) == (8 if part == "holiday" else 1)
    switch = f"switch.cave_{part}"
    registry = er.async_get(flat.hass)
    registry.async_update_entity(switch, name="Mine")
    await under_way(flat)
    assert (flat.rooms(), flat.state(switch)) == (rooms, "on")
    assert flat.home.runtime()._serialize()[part] != fresh

    await flat.home.reload(heating(**{block: None}))
    assert of(part, shown(flat)) == {}
    assert registry.async_get(switch) is None
    assert part not in flat.home.runtime()._serialize()
    assert flat.rooms() == SET_BACK

    await flat.home.reload(heating())
    again = of(part, shown(flat))
    again[f"switch home_{part}"][2].pop("friendly_name")
    first[f"switch home_{part}"][2].pop("friendly_name")
    assert again == first
    assert registry.async_get(switch).name == "Mine"
    assert flat.home.runtime()._serialize().get(part) == fresh
    assert flat.rooms() == SET_BACK
