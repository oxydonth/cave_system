"""Guest mode in Home Assistant (work package 103, rules G1 to G11, concept section 5.19): the
controller with the real classes of presence, holiday and leaving note on fake thermostats, two
phones and a helper. Every date is synthetic, in 2030, in Europe/Berlin.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import (
    EVENT_CALL_SERVICE,
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_STATE_CHANGED,
)
from homeassistant.core import CoreState, Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.logic import HomeMode
from custom_components.cave_heating.summer import Season
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.test_holiday_ha import add_calendar, event
from tests.empty_home import says_empty_home

MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
T0 = datetime(2030, 1, 8, 12, 0, tzinfo=ZONE)
START = datetime(2030, 1, 9, 12, 0, tzinfo=ZONE)
END = datetime(2030, 1, 11, 15, 0, tzinfo=ZONE)
WARMUP_FROM = END - timedelta(hours=7)
OVER = END + timedelta(hours=2)
LIVING, BEDROOM = "climate.living_room_trv", "climate.bedroom_trv"
PHONE, PHONE_2 = "device_tracker.phone_a", "device_tracker.phone_b"
GUEST = "input_boolean.guest_mode"
OTHER = "input_boolean.other_guest"
MODE = "select.cave_home_mode"
OCCUPIED = "binary_sensor.cave_home_occupied"
HOLIDAY, SWITCH = "sensor.cave_holiday", "switch.cave_holiday"
FROM, TO = "datetime.cave_holiday_start", "datetime.cave_holiday_end"
END_BUTTON = "button.cave_end_holiday"
AWAY_DELAY = 30 * MIN
TOLD = "Guest mode is on: the home keeps running."
WARMED = "The warm-up has begun."


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


class Notes:
    """``script.cave_notify`` and ``script.cave_notify_clear``, recorded."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(("notify", dict(call.data)))

        async def clear(call: ServiceCall) -> None:
            self.calls.append(("clear", dict(call.data)))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("script", "cave_notify_clear", clear)

    def of(self, kind: str, key: str = "guest_mode") -> list[dict[str, Any]]:
        wanted = f"cave_heating_{key}"
        return [
            data for name, data in self.calls if name == kind and data["notification_id"] == wanted
        ]

    def told(self) -> list[str]:
        return [data["message"] for data in self.of("notify")]

    def warmed(self) -> list[str]:
        return [data["message"] for data in self.of("notify", "holiday")]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


def heating(*, block: dict[str, Any] | bool | None = True, **fields: Any) -> dict[str, Any]:
    fields.setdefault("presence", [PHONE, PHONE_2])
    if fields["presence"] is None:
        del fields["presence"]
    if block is not False:
        fields["guest_mode"] = {"entity": GUEST} | ({} if block is True else block or {})
    return config(
        room("living_room", LIVING),
        room("bedroom", BEDROOM, follows_away=False),
        timing={"debounce": 0},
        **fields,
    )


async def started(
    home: FakeHome, cfg: dict[str, Any] | None = None, *, guest: str | None = "off"
) -> tuple[FakeThermostat, FakeThermostat]:
    home.set(PHONE, "home")
    home.set(PHONE_2, "home")
    if guest is not None:
        home.set(GUEST, guest)
    living = await home.thermostat(LIVING, target=21.0, current=20.0)
    bedroom = await home.thermostat(BEDROOM, target=21.0, current=20.0)
    await home.start(cfg if cfg is not None else heating())
    return living, bedroom


async def switch(home: FakeHome, state: str, entity: str = GUEST) -> None:
    home.set(entity, state)
    await home.settle()


async def phones(home: FakeHome, state: str) -> None:
    home.set(PHONE, state)
    home.set(PHONE_2, state)
    await home.settle()


def occupied(home: FakeHome) -> str:
    return str(home.state(OCCUPIED).state)


def reason(home: FakeHome, room_id: str = "living_room") -> str:
    return str(home.state(f"climate.cave_{room_id}").attributes["reason"])


async def select(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": option}, blocking=True
    )
    await hass.async_block_till_done()


async def arm_holiday(hass: HomeAssistant, start: datetime = START, end: datetime = END) -> None:
    for entity, moment in ((FROM, start), (TO, end)):
        await hass.services.async_call(
            "datetime", "set_value", {"entity_id": entity, "datetime": moment}, blocking=True
        )
    await hass.services.async_call("switch", "turn_on", {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()


async def until(home: FakeHome, freezer: FrozenDateTimeFactory, moment: datetime) -> None:
    await home.advance(freezer, moment - home.now())


async def restart(
    hass: HomeAssistant, home: FakeHome, cfg: dict[str, Any], *, starting: bool = False
) -> None:
    """Unload, write ``cfg`` and set up again, as a restart of Home Assistant does."""
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    home.write_applied(cfg)
    if starting:
        hass.set_state(CoreState.not_running)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def has_started(hass: HomeAssistant) -> None:
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()


# --- G1 and G2: it counts as presence -----------------------------------------------------------


async def test_it_only_holds_back(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """G1: it switches no device, and a schedule that is off leaves its room at eco."""
    switched: list[str] = []

    @callback
    def heard(changed: Event) -> None:
        if changed.data["domain"] in ("switch", "light", "media_player", "cover", "input_boolean"):
            switched.append(f"{changed.data['domain']}.{changed.data['service']}")

    cfg = heating()
    cfg["rooms"][0]["schedule"] = "schedule.living_room_heating"
    home.set("schedule.living_room_heating", "off")
    await started(home, cfg)
    hass.bus.async_listen(EVENT_CALL_SERVICE, heard)
    await switch(home, "on")
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY + HOUR)
    assert reason(home) == "eco"
    await switch(home, "off")
    await home.advance(freezer, AWAY_DELAY + MIN)
    assert switched == []


@pytest.mark.parametrize("wait", [10 * MIN, AWAY_DELAY, 3 * HOUR])
async def test_guest_mode_keeps_the_home_occupied_before_within_and_after_the_away_delay(
    home: FakeHome, freezer: FrozenDateTimeFactory, wait: timedelta, notes: Notes
) -> None:
    await started(home)
    await switch(home, "on")
    await phones(home, "not_home")
    await home.advance(freezer, wait)
    assert occupied(home) == "on"
    assert reason(home) in ("comfort", "eco")


async def test_switched_on_after_the_delay_it_ends_the_setback_and_off_starts_the_delay(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """G2: the delay begins when it goes off, so a switch put back within it costs nothing."""
    await started(home)
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY + MIN)
    assert occupied(home) == "off"
    assert reason(home) == "away"
    await switch(home, "on")
    assert occupied(home) == "on"
    assert reason(home) != "away"
    await home.advance(freezer, HOUR)
    await switch(home, "off")
    assert occupied(home) == "on"
    await home.advance(freezer, AWAY_DELAY - MIN)
    assert occupied(home) == "on"
    await home.advance(freezer, 2 * MIN)
    assert occupied(home) == "off"
    assert reason(home) == "away"
    assert reason(home, "bedroom") != "away"  # follows_away: false, as ever


async def test_switched_off_with_a_phone_home_nothing_changes(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, guest="on")
    home.set(PHONE_2, "not_home")
    await switch(home, "off")
    await home.advance(freezer, 2 * AWAY_DELAY)
    assert occupied(home) == "on"


async def test_without_presence_the_home_is_never_away(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """G2: the helper is not one more reading beside an empty list."""
    await started(home, heating(presence=None))
    for state in ("off", "on", "off"):
        await switch(home, state)
        await home.advance(freezer, 2 * AWAY_DELAY)
        assert occupied(home) == "on"
    assert home.runtime().guest.residents.nobody_home_since is None


async def test_the_presence_attribute_does_not_name_the_helper(home: FakeHome) -> None:
    await started(home, guest="on")
    assert home.state(OCCUPIED).attributes["presence"] == [PHONE, PHONE_2]


@pytest.mark.parametrize("guest", ["on", "off"])
async def test_an_override_while_gone_ends_as_with_somebody_home(
    home: FakeHome, freezer: FrozenDateTimeFactory, guest: str
) -> None:
    await started(home, guest=guest)
    await phones(home, "not_home")
    await home.advance(freezer, 2 * AWAY_DELAY)
    await home.hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": "climate.cave_living_room", "temperature": 23},
        blocking=True,
    )
    hand = home.runtime().rooms["living_room"].state.hand
    assert hand.waiting_for_home is (guest == "off")


# --- G1: the decision table ----------------------------------------------------------------------


PHASES = {
    "planned": START - HOUR,
    "holiday": START + HOUR,
    "warmup": WARMUP_FROM + HOUR,
}


@pytest.mark.parametrize("phase", list(PHASES))
@pytest.mark.parametrize("mode", ["auto", "away", "off"])
@pytest.mark.parametrize("phone", ["home", "not_home"])
@pytest.mark.parametrize("guest", ["on", "off"])
async def test_every_combination_in_the_decision_table(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    guest: str,
    phone: str,
    mode: str,
    phase: str,
) -> None:
    """The bedroom has ``follows_away: false``. With guest mode on only rows 4b, 4c and 5 change:
    no holiday, no warm-up and no setback; ``away`` cannot be had at all."""
    if guest == "on" and mode == "away":
        pytest.skip("refused, see the tests of G5")
    await started(home, with_holiday(), guest=guest)
    await arm_holiday(hass)
    await phones(home, phone)
    await until(home, freezer, PHASES[phase] - AWAY_DELAY - MIN)
    if mode != "auto":
        await select(hass, mode)
    await until(home, freezer, PHASES[phase])
    living, bedroom = reason(home), reason(home, "bedroom")
    plain = ("comfort", "eco")
    if mode == "off":
        assert (living, bedroom) == ("summer", "summer")
        return
    assert bedroom in plain
    if guest == "on":
        assert living in plain
    elif phase == "holiday":
        assert living == "holiday"
    elif phase == "warmup" and phone == "not_home":
        assert living == "warmup"
    elif mode == "away" or phone == "not_home":
        assert living == "away"
    else:
        assert living in plain


@pytest.mark.parametrize("guest", ["on", "off"])
async def test_rows_1_to_4_are_the_same_with_and_without_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, guest: str
) -> None:
    """G11: a room switched off, a window pause, a boost and an override."""
    window = "binary_sensor.window"
    cfg = heating()
    cfg["rooms"][0]["windows"] = [window]
    cfg["rooms"][0]["window_open_delay"] = 0
    home.set(window, "off")
    await started(home, cfg, guest=guest)
    await phones(home, "not_home")
    await home.advance(freezer, 2 * AWAY_DELAY)

    async def call(domain: str, service: str, **data: Any) -> None:
        data["entity_id"] = "climate.cave_living_room"
        await hass.services.async_call(domain, service, data, blocking=True)
        await hass.async_block_till_done()

    await call("climate", "set_temperature", temperature=23)
    assert reason(home) == "override"
    await call("cave_heating", "boost")
    assert reason(home) == "boost"
    await switch(home, "on", window)
    assert reason(home) == "window"
    await call("climate", "set_hvac_mode", hvac_mode="off")
    assert reason(home) == "room_off"


# --- G5: away and guest mode exclude each other -------------------------------------------------


async def test_away_is_refused_by_the_select_and_the_service_while_it_is_on(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, guest="on")
    with pytest.raises(ServiceValidationError) as refused:
        await select(hass, "away")
    assert refused.value.translation_key == "refused_guest_mode"
    assert home.state(MODE).state == "auto"
    await select(hass, "off")  # off stays possible
    assert home.state(MODE).state == "off"


async def test_the_refused_away_changes_nothing(hass: HomeAssistant, home: FakeHome) -> None:
    """Neither the mode the controller has nor what was set by hand in a room."""
    await started(home, guest="on")
    for domain, service, name, data in (
        ("climate", "set_temperature", "living_room", {"temperature": 23}),
        ("cave_heating", "boost", "living_room", {}),
        ("climate", "set_temperature", "bedroom", {"temperature": 22}),
    ):
        await hass.services.async_call(
            domain, service, {"entity_id": f"climate.cave_{name}"} | data, blocking=True
        )
    await home.settle()
    runtime = home.runtime()
    before = runtime._serialize()
    shown = {state.entity_id: state for state in hass.states.async_all()}
    with pytest.raises(ServiceValidationError):
        await select(hass, "away")
    assert runtime.home_mode is HomeMode.AUTO
    assert runtime._serialize() == before
    runtime.evaluate()  # what the refusal had changed would show now
    await home.settle()
    assert (reason(home), reason(home, "bedroom")) == ("boost", "override")
    assert {state.entity_id: state for state in hass.states.async_all()} == shown


async def test_switched_on_in_a_home_that_is_away_it_is_auto_as_after_back_home(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home)
    await select(hass, "away")
    await switch(home, "on")
    assert home.state(MODE).state == "auto"
    assert home.state(MODE).attributes["set_by"] == "hand"


async def test_a_kept_reading_and_a_start_do_not_set_the_home_to_auto(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home)
    await select(hass, "away")
    hass.set_state(CoreState.not_running)
    home.runtime()._started = False
    await switch(home, "on")
    assert home.state(MODE).state == "away"
    hass.set_state(CoreState.running)
    home.runtime()._started = True
    await switch(home, "unavailable")
    assert home.runtime().guest_on  # the kept reading
    assert home.state(MODE).state == "away"
    await switch(home, "on")
    assert home.state(MODE).state == "auto"


async def test_the_block_added_while_the_helper_is_on_and_the_mode_away_gives_auto(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await started(home, heating(block=False), guest="on")
    await select(hass, "away")
    await home.reload(heating())
    assert home.state(MODE).state == "auto"


# --- G6: a holiday waits -------------------------------------------------------------------------


def with_holiday(**more: Any) -> dict[str, Any]:
    return heating(holiday={}, **more)


@pytest.mark.parametrize("phone", ["home", "not_home"])
async def test_a_holiday_waits_while_guest_mode_is_on_and_warms_up_and_ends(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    phone: str,
) -> None:
    await started(home, with_holiday(), guest="on")
    await phones(home, phone)
    await arm_holiday(hass)
    for moment in (START + HOUR, WARMUP_FROM + HOUR, END + HOUR):
        await until(home, freezer, moment)
        state = home.state(HOLIDAY)
        assert state.state == "planned"
        assert state.attributes["start"] == START.astimezone(ZoneInfo("UTC")).isoformat()
        assert reason(home) in ("comfort", "eco")
        assert home.state(SWITCH).state == "on"
    await until(home, freezer, OVER + MIN)
    assert home.state(HOLIDAY).state == "off"
    assert home.state(SWITCH).state == "off"
    assert notes.warmed() == []


async def test_guest_mode_off_in_the_holiday_phase_the_holiday_begins_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, with_holiday(), guest="on")
    await arm_holiday(hass)
    await until(home, freezer, START + HOUR)
    await switch(home, "off")  # a phone is home, as H2 allows
    assert home.state(HOLIDAY).state == "holiday"
    assert reason(home) == "holiday"


@pytest.mark.parametrize("phone", ["home", "not_home"])
async def test_guest_mode_off_in_the_warm_up(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    phone: str,
) -> None:
    """The fault of an earlier plan: switching guest mode off ended the holiday, since the home
    counts as occupied for the away delay after it. Only the residents count (H5)."""
    await started(home, with_holiday(), guest="on")
    await phones(home, phone)
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    await switch(home, "off")
    assert occupied(home) == "on"
    if phone == "home":
        assert home.state(SWITCH).state == "off"
        assert home.state(HOLIDAY).state == "off"
        assert notes.warmed() == ["The rooms follow their schedule again."]
    else:
        assert home.state(HOLIDAY).state == "warmup"
        assert reason(home) == "warmup"
        assert notes.warmed() == [WARMED]
        await until(home, freezer, OVER - MIN)
        assert home.state(HOLIDAY).state == "warmup"
        await until(home, freezer, OVER + MIN)
        assert home.state(HOLIDAY).state == "off"
        assert notes.warmed() == [WARMED]


async def test_the_block_first_applied_during_a_warm_up_with_everybody_gone(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The helper stood in ``presence`` and was off; the residents take over since when the
    home had nobody (G3), and the warm-up runs on."""
    presence = [PHONE, PHONE_2, GUEST]
    await started(home, heating(block=False, presence=presence, holiday={}))
    await phones(home, "not_home")
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    assert home.state(HOLIDAY).state == "warmup"
    await home.reload(with_holiday())
    assert home.state(HOLIDAY).state == "warmup"
    await switch(home, "on")
    assert home.state(HOLIDAY).state == "planned"
    await switch(home, "off")
    assert home.state(HOLIDAY).state == "warmup"
    assert home.state(SWITCH).state == "on"


async def test_the_block_first_applied_during_a_warm_up_with_a_known_start(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, heating(block=False, holiday={}))
    await phones(home, "not_home")
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    await home.reload(with_holiday())
    assert home.state(HOLIDAY).state == "warmup"
    assert home.state(SWITCH).state == "on"


@pytest.mark.parametrize("how", ["reload", "restart"])
async def test_the_block_removed_in_a_waiting_warm_up_lets_it_run_on(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    how: str,
) -> None:
    """The home takes over since when the residents have been gone: without it the warm-up
    ended as if one of them had come."""
    await started(home, with_holiday(), guest="on")
    await phones(home, "not_home")
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    cfg = heating(block=False, holiday={})
    if how == "reload":
        await home.reload(cfg)
    else:
        await restart(hass, home, cfg)
    await home.settle()
    assert occupied(home) == "off"
    assert home.state(HOLIDAY).state == "warmup"
    assert home.state(SWITCH).state == "on"
    assert notes.warmed() == [WARMED]


async def test_the_block_removed_in_a_waiting_warm_up_with_a_phone_home_ends_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, with_holiday(), guest="on")
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    await home.reload(heating(block=False, holiday={}))
    assert occupied(home) == "on"
    assert home.state(SWITCH).state == "off"


@pytest.mark.parametrize("how", ["reload", "restart"])
async def test_the_block_removed_leaves_a_home_long_left_empty_at_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, how: str
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY + HOUR)
    if how == "reload":
        await home.reload(heating(block=False))
    else:
        await restart(hass, home, heating(block=False))
    assert occupied(home) == "off"


async def test_the_block_removed_just_after_guest_mode_went_off_keeps_the_warm_up(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The residents' start counts, not the moment guest mode went off."""
    await started(home, with_holiday(), guest="on")
    await phones(home, "not_home")
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    await switch(home, "off")
    await home.reload(heating(block=False, holiday={}))
    assert occupied(home) == "off"
    assert home.state(HOLIDAY).state == "warmup"
    assert home.state(SWITCH).state == "on"


@pytest.mark.parametrize("how", ["reload", "restart"])
async def test_a_waiting_holiday_is_never_shown_as_in_effect(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, how: str
) -> None:
    await started(home, with_holiday(), guest="on")
    await arm_holiday(hass)
    await until(home, freezer, START + HOUR)
    shown: list[str] = []

    @callback
    def seen(changed: Event) -> None:
        if changed.data["entity_id"] == HOLIDAY and changed.data["new_state"] is not None:
            shown.append(changed.data["new_state"].state)

    hass.bus.async_listen(EVENT_STATE_CHANGED, seen)
    if how == "reload":
        await home.reload(with_holiday())
    else:
        await restart(hass, home, with_holiday())
    await home.settle()
    assert "holiday" not in shown
    assert home.state(HOLIDAY).state == "planned"


async def test_a_warm_up_without_presence_holds_when_guest_mode_goes_off(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, heating(presence=None, holiday={}), guest="on")
    await arm_holiday(hass)
    await until(home, freezer, WARMUP_FROM + HOUR)
    await switch(home, "off")
    assert home.state(HOLIDAY).state == "warmup"
    assert home.state(SWITCH).state == "on"


async def test_the_end_button_ends_a_waiting_holiday(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, with_holiday(), guest="on")
    await arm_holiday(hass)
    await until(home, freezer, START + HOUR)
    await hass.services.async_call("button", "press", {"entity_id": END_BUTTON}, blocking=True)
    await hass.async_block_till_done()
    assert home.state(SWITCH).state == "off"
    await switch(home, "off")
    assert home.state(HOLIDAY).state == "off"


@pytest.fixture
def expected_lingering_timers() -> bool:
    """A calendar entity keeps a timer for its next event."""
    return True


@pytest.mark.parametrize("phone", ["home", "not_home"])
async def test_a_holiday_from_the_calendar_waits_too(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, phone: str
) -> None:
    await add_calendar(hass, event(START, END))
    calendar = {"calendar": "calendar.holidays", "title": "Holiday"}
    await started(home, heating(holiday=calendar), guest="on")
    await phones(home, phone)
    await until(home, freezer, WARMUP_FROM + HOUR)
    assert home.state(HOLIDAY).state == "planned"
    assert home.state(HOLIDAY).attributes["source"] == "calendar"
    await switch(home, "off")
    assert home.state(HOLIDAY).state == ("off" if phone == "home" else "warmup")


async def test_in_summer_it_is_held_as_after_back_home(hass: HomeAssistant, home: FakeHome) -> None:
    await started(home, heating(outdoor_temperature="sensor.outdoor", summer={}))
    home.runtime().summer.season = Season.SUMMER
    await select(hass, "away")
    await switch(home, "on")
    attributes = home.state(MODE).attributes
    assert home.state(MODE).state == "auto"
    assert attributes["set_by"] == "hand"
    assert home.runtime().summer.held


# --- G3: the residents ---------------------------------------------------------------------------


async def test_the_residents_are_counted_apart_and_kept_across_a_restart(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    gone = home.now()
    await home.advance(freezer, HOUR)
    await restart(hass, home, heating())
    assert home.runtime().guest.residents.nobody_home_since == gone
    assert home.runtime().away.nobody_home_since is None
    assert not home.runtime().guest.residents_home(home.now())


async def test_an_unavailable_phone_counts_by_section_5_4(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, guest="on")
    await phones(home, "unavailable")
    await home.advance(freezer, HOUR)
    assert home.runtime().guest.residents.nobody_home_since is None


# --- G4: a lost helper keeps its last reading ----------------------------------------------------


@pytest.mark.parametrize("state", ["on", "off"])
async def test_an_unavailable_or_deleted_helper_keeps_its_reading(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, state: str
) -> None:
    await started(home, guest=state)
    await phones(home, "not_home")
    await switch(home, "unavailable")
    await home.advance(freezer, 2 * HOUR)
    assert home.runtime().guest_on is (state == "on")
    hass.states.async_remove(GUEST)
    await hass.async_block_till_done()
    await home.reload(heating())
    assert home.runtime().guest_on is (state == "on")
    assert occupied(home) == ("on" if state == "on" else "off")
    key = "missing_guest_helper" + ("_on" if state == "on" else "")
    issues = ir.async_get(hass).issues
    assert [i for d, i in issues if d == DOMAIN and "guest" in i] == [f"{key}_{GUEST}"]
    await switch(home, "off")
    assert not [i for d, i in issues if d == DOMAIN and "guest" in i]


async def test_another_helper_starts_without_a_reading(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, guest="on")
    home.set(OTHER, "unavailable")
    await home.reload(heating(block={"entity": OTHER}))
    assert home.runtime().guest_on is False
    await restart(home.hass, home, heating(block={"entity": GUEST}))
    assert home.runtime().guest_on is True  # it says so itself


async def test_a_restart_with_it_on_in_an_empty_home_is_no_edge(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    living, _ = await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 2 * AWAY_DELAY)
    hass.states.async_remove(GUEST)  # the helper is not loaded yet at the start
    seen: list[str] = []

    @callback
    def note(event: Event) -> None:
        if event.data["entity_id"] == OCCUPIED and event.data["new_state"] is not None:
            seen.append(event.data["new_state"].state)

    hass.bus.async_listen("state_changed", note)
    living.commands.clear()
    await restart(hass, home, heating(), starting=True)
    assert occupied(home) == "on"
    home.set(GUEST, "on")
    await has_started(hass)
    await home.settle()
    assert "off" not in seen
    assert not [c for c in living.commands if c[1].get("temperature") == 16.0]


async def test_a_first_start_without_a_reading_counts_as_off(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, guest=None)
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY + MIN)
    assert occupied(home) == "off"


async def test_from_presence_to_the_block_with_the_helper_on_there_is_no_edge(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating(block=False, presence=[PHONE, PHONE_2, GUEST])
    living, _ = await started(home, cfg, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 2 * HOUR)
    living.commands.clear()
    await home.reload(heating())
    await home.advance(freezer, HOUR)
    assert occupied(home) == "on"
    assert living.commands == []
    assert notes.told() == []  # nothing says since when: G9 sends nothing for it


# --- G9: told when they leave --------------------------------------------------------------------


async def test_the_message_comes_ten_minutes_after_they_left_and_not_before(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 10 * MIN - timedelta(seconds=1))
    assert notes.told() == []
    await home.advance(freezer, timedelta(seconds=2))
    (sent,) = notes.of("notify")
    assert sent["title"] == "Guest mode"
    assert sent["message"] == TOLD
    assert sent["tag"] == "cave_heating_guest_mode"
    assert sent["actions"][0]["uri"] == "/cave-heating/rooms"
    assert "notify_service" not in sent
    assert "later" not in sent
    assert not says_empty_home(sent["message"])
    assert not says_empty_home(sent["title"])


def meanwhile(
    home: FakeHome, monkeypatch: pytest.MonkeyPatch, part: str, stands: str, state: str
) -> list[str]:
    """Set the helper to ``state`` once the state file has a message as sent (the key ``stands``
    of its ``part``), before the message goes. What it returns is empty until then."""
    store = home.runtime()._store
    save = store.async_save
    done: list[str] = []

    async def changed(data: dict[str, Any]) -> None:
        await save(data)
        if data[part][stands] is not None and not done:
            done.append(state)
            home.set(GUEST, state)
            for _ in range(5):
                await asyncio.sleep(0)

    monkeypatch.setattr(store, "async_save", changed)
    return done


async def test_guest_mode_off_between_storing_and_sending_sends_nothing(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, guest="on")
    done = meanwhile(home, monkeypatch, "guest_mode", "standing", "off")
    await phones(home, "not_home")
    await home.advance(freezer, 11 * MIN)
    assert done, "it came between"
    assert notes.told() == []


async def test_at_night_it_waits_for_the_away_delay(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    freezer.move_to(datetime(2030, 1, 8, 23, 0, tzinfo=ZONE))
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, AWAY_DELAY - MIN)
    assert notes.told() == []
    await home.advance(freezer, 2 * MIN)
    assert notes.told() == [TOLD]


async def test_at_most_one_a_day_and_a_phone_back_removes_it(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    await phones(home, "home")
    (cleared,) = notes.of("clear")
    assert cleared["tag"] == "cave_heating_guest_mode"
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    assert notes.told() == [TOLD]
    await until(home, freezer, T0.replace(hour=7) + timedelta(days=1))
    assert notes.told() == [TOLD]
    await until(home, freezer, T0.replace(hour=8) + timedelta(days=1, minutes=1))
    assert notes.told() == [TOLD, TOLD]  # put off, not lost
    await home.advance(freezer, timedelta(days=1))  # the same departure says nothing again
    assert notes.told() == [TOLD, TOLD]
    await phones(home, "home")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    assert notes.told() == [TOLD, TOLD, TOLD]


@pytest.mark.parametrize("cancel", [None, "a phone", "off"])
async def test_the_message_put_off_to_the_morning_survives_a_restart_and_can_be_cancelled(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    cancel: str | None,
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    await phones(home, "home")
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    await restart(hass, home, heating())
    if cancel == "a phone":
        await phones(home, "home")
    elif cancel == "off":
        await switch(home, "off")
    await until(home, freezer, T0.replace(hour=9) + timedelta(days=1))
    assert notes.told() == [TOLD] * (1 if cancel else 2)


async def test_an_unavailable_phone_does_not_remove_it(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    await phones(home, "unavailable")
    await home.advance(freezer, 2 * HOUR)
    assert notes.of("clear") == []


async def test_guest_mode_off_removes_it(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    await switch(home, "off")
    assert len(notes.of("clear")) == 1


async def test_switched_on_after_they_left_it_needs_none(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home)
    await phones(home, "not_home")
    await home.advance(freezer, MIN)
    await switch(home, "on")
    await home.advance(freezer, 2 * HOUR)
    assert notes.told() == []


async def test_without_presence_and_with_recipients(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating(presence=None), guest="on")
    await home.advance(freezer, 5 * HOUR)
    assert notes.told() == []
    two = {"recipients": ["notify.mobile_app_one", "notify.mobile_app_two"]}
    await home.reload(heating(block=two))
    await phones(home, "home")
    await phones(home, "not_home")
    await home.advance(freezer, 15 * MIN)
    assert [data["notify_service"] for data in notes.of("notify")] == two["recipients"]


@pytest.mark.parametrize("down", [5 * MIN, 3 * HOUR])
async def test_across_a_restart_one_message_in_all(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    down: timedelta,
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 2 * MIN)
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    await hass.config_entries.async_unload(entry.entry_id)
    freezer.tick(down)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await home.advance(freezer, 20 * MIN)
    assert notes.told() == [TOLD]
    await restart(hass, home, heating())
    await home.advance(freezer, HOUR)
    assert notes.told() == [TOLD]


async def test_the_block_removed_takes_the_standing_message_away(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    await home.reload(heating(block=False))
    assert len(notes.of("clear")) == 1
    assert home.runtime().guest is None


# --- G10: not forgotten --------------------------------------------------------------------------


def evening(days: int) -> datetime:
    return datetime(2030, 1, 8 + days, 18, 0, tzinfo=ZONE)


async def test_the_reminder_comes_after_the_days_and_across_a_restart_once(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    two = {"recipients": ["notify.mobile_app_one", "notify.mobile_app_two"]}
    await started(home, heating(block=two), guest="on")
    await until(home, freezer, evening(1))
    await restart(hass, home, heating(block=two))
    await until(home, freezer, evening(3) - MIN)
    assert notes.told() == []
    await until(home, freezer, evening(3) + MIN)
    sent = notes.of("notify")
    assert [data["notify_service"] for data in sent] == two["recipients"]
    assert sent[0]["message"] == (
        "Guest mode has been on for 3 days. Switch it off when it is no longer needed."
    )
    assert not says_empty_home(sent[0]["message"])
    await restart(hass, home, heating(block=two))
    await until(home, freezer, evening(5))
    assert len(notes.of("notify")) == 2
    await switch(home, "off")
    assert [data["notify_service"] for data in notes.of("clear")] == two["recipients"]


async def test_a_recipient_that_fails_does_not_keep_the_other_from_the_reminder(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    reached: list[str] = []

    async def notify(call: ServiceCall) -> None:
        if call.data["notify_service"].endswith("one"):
            raise HomeAssistantError("no such phone")
        reached.append(call.data["notify_service"])

    hass.services.async_register("script", "cave_notify", notify)
    two = {"recipients": ["notify.mobile_app_one", "notify.mobile_app_two"]}
    await started(home, heating(block=two), guest="on")
    await until(home, freezer, evening(3) + MIN)
    assert reached == ["notify.mobile_app_two"]


# --- G8: its end is a departure for the note -----------------------------------------------------


@pytest.mark.parametrize("phone", ["home", "not_home"])
async def test_the_note_at_leaving_comes_when_guest_mode_ends_in_an_empty_home(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes, phone: str
) -> None:
    cfg = heating(leaving_note={"also": [{"entity": "switch.iron", "name": "Iron"}]})
    home.set("switch.iron", "on")
    await started(home, cfg, guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, HOUR)
    assert notes.of("notify", "leaving") == []
    if phone == "home":
        await phones(home, "home")
    await switch(home, "off")
    await home.advance(freezer, 15 * MIN)
    sent = [data["message"] for data in notes.of("notify", "leaving")]
    assert sent == ([] if phone == "home" else ["On: Iron."])


async def test_guest_mode_switched_on_after_a_note_counts_as_somebody_at_home(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """J4: the departure judged before is over once guest mode has been on for 10 minutes, so
    its end is a departure of its own."""
    cfg = heating(leaving_note={"also": [{"entity": "switch.iron", "name": "Iron"}]})
    home.set("switch.iron", "on")
    await started(home, cfg)
    await phones(home, "not_home")
    await home.advance(freezer, 15 * MIN)
    await switch(home, "on")
    await home.advance(freezer, 15 * MIN)
    assert len(notes.of("clear", "leaving")) == 1
    await switch(home, "off")
    await home.advance(freezer, 15 * MIN)
    assert len(notes.of("notify", "leaving")) == 2


# --- the diagnostics and the state file ----------------------------------------------------------


async def test_the_diagnostics_leave_guest_mode_out(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, with_holiday(), guest="on")
    await phones(home, "not_home")
    await home.advance(freezer, 20 * MIN)
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    shown = str(await async_get_config_entry_diagnostics(hass, entry))
    for word in ("told_on", "standing", "sent_to", "residents", GUEST, "waiting'"):
        assert word not in shown, word


async def test_the_state_file_keeps_it(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await started(home, guest="on")
    await home.advance(freezer, timedelta(seconds=30))
    part = hass_storage[STORAGE_KEY]["data"]["guest_mode"]
    assert part["entity"] == GUEST
    assert part["on"] is True
    assert part["since"]
