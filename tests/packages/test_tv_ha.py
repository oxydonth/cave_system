"""The TV's rules in a running Home Assistant with simulated time (concept section 23.2, F1, F2,
F14 and F15): the helpers of ``packages/cave_tv.yaml``, the notifications package with its
``script.cave_notify``, and the automations the generator makes from a ``tv.yaml``, against a
stand-in TV that behaves as measured (``POWER`` toggles, the state follows later, the entity is
``unavailable`` after an off) and a stand-in ``nfandroidtv.send_message`` that accepts only what
the integration's ``services.yaml`` declares.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.persistent_notification import _async_get_or_create_notifications
from homeassistant.components.trace.util import async_list_traces
from homeassistant.config import merge_packages_config
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

import homeassistant
from tests.packages.helpers import PACKAGE as NOTIFICATIONS
from tests.packages.helpers import _fail
from tests.packages.test_recorder import Bus
from tools import tv

PACKAGE = Path(__file__).resolve().parents[2] / "homeassistant" / "packages" / "cave_tv.yaml"
LAMPS = PACKAGE.parent / "cave_lamps.yaml"
TV = "media_player.tv"
NOTIFY = "notify.tv"
PHONE = "notify.mobile_app_phone"
PARCELS = "sensor.cave_parcels"
SHOWN = "input_text.cave_tv_parcels"
LANGUAGE = "input_select.cave_message_language"
BUTTONS = ("input_button.cave_tv_off", "input_button.cave_everything_off",
           "input_button.cave_good_night")  # fmt: skip
TODAY = "2026-12-23"
MORNING = "2026-12-23 09:00:30+00:00"
FILE = {"version": 1, "name": "Living room TV", "tv": TV, "notify": NOTIFY}
HOUSEHOLD = tv.Household(presence=("person.a",), holiday=True)
LEAVING = {**FILE, "off_when_leaving": True}
LEAVE = "automation.cave_tv_off_when_the_home_becomes_away"
OCCUPIED = "binary_sensor.cave_home_occupied"
MODE = "select.cave_home_mode"
HOLIDAY = "sensor.cave_holiday"
AT_HOME = {OCCUPIED: "on", MODE: "auto", HOLIDAY: "off"}
# Read as a file: the integration's own requirement is not installed here.
SERVICES_YAML = Path(homeassistant.__file__).parent / "components" / "nfandroidtv" / "services.yaml"


def automations(source: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    found = tv.automations(tv.parse(source or FILE), HOUSEHOLD)
    loaded: list[dict[str, Any]] = yaml.safe_load(tv.render_automations(found))
    return loaded


async def settle() -> None:
    """Let the runs go on to their next wait; ``async_block_till_done`` would wait for them."""
    for _ in range(40):
        await asyncio.sleep(0)


class Home:
    """The stand-in TV and phone, and the clock."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.power: list[float] = []  # when each POWER was sent
        self.screen_on = True  # what the TV really does: every POWER that arrives toggles it
        self.lost = 0  # how many of the next POWER keys do nothing
        self.follows = 2.0  # seconds until the state follows
        self.gone_after: float | None = 10.0  # seconds after an off until unavailable
        self.straight_to_unavailable = False
        self.pending: list[tuple[float, str]] = []
        self.shown: list[dict[str, Any]] = []
        self.phone: list[tuple[float, dict[str, Any]]] = []
        self.failure: str | None = None
        self.gate: asyncio.Event | None = None  # a slow TV answers when it is set
        self.fields = yaml.safe_load(SERVICES_YAML.read_text())["send_message"]["fields"]
        hass.services.async_register("media_player", "turn_off", self._turn_off)
        hass.services.async_register("media_player", "turn_on", self._never)
        hass.services.async_register("nfandroidtv", "send_message", self._send)
        hass.services.async_register("notify", "mobile_app_phone", self._phone)
        self.set_tv("on")
        hass.states.async_set(NOTIFY, "unknown")

    async def _never(self, call: ServiceCall) -> None:
        raise AssertionError("the TV is never switched on")

    async def _phone(self, call: ServiceCall) -> None:
        self.phone.append((dt_util.utcnow().timestamp(), dict(call.data)))

    async def _turn_off(self, call: ServiceCall) -> None:
        """As Home Assistant's ``androidtv_remote``: nothing for an unavailable entity (the
        service layer leaves it out), ``POWER`` only while its own state says ``on``."""
        assert call.data["entity_id"] in ([TV], TV)
        state = self.hass.states.get(TV)
        if state is None or state.state != "on":
            return
        now = dt_util.utcnow().timestamp()
        self.power.append(now)
        if self.lost:
            self.lost -= 1
            self.set_tv("unavailable")
            self.set_tv("on")
            return
        # POWER toggles: a second one before the state follows would switch it on again.
        self.screen_on = not self.screen_on
        if self.straight_to_unavailable:
            self.pending.append((now + self.follows, "unavailable"))
            return
        wanted = "on" if self.screen_on else "off"
        self.pending.append((now + self.follows, wanted))
        if wanted == "off" and self.gone_after is not None:
            self.pending.append((now + self.gone_after, "unavailable"))

    async def _send(self, call: ServiceCall) -> None:
        data = dict(call.data)
        assert data.pop("entity_id") in ([NOTIFY], NOTIFY)
        unknown = set(data) - set(self.fields)
        assert not unknown, f"not in nfandroidtv/services.yaml: {unknown}"
        assert data["message"], "message is required"
        assert data["position"] in self.fields["position"]["selector"]["select"]["options"]
        assert (
            data["background_color"]
            in (self.fields["background_color"]["selector"]["select"]["options"])
        )
        assert set(data["duration"]) == {"seconds"}
        self.shown.append(data)
        if self.gate is not None:
            await self.gate.wait()
        if self.failure == "refused":
            raise HomeAssistantError("Failed to send notification")
        if self.failure == "error":
            raise HomeAssistantError("Failed to send notification due to a connection error")

    def set_tv(self, state: str, **attributes: Any) -> None:
        self.hass.states.async_set(TV, state, attributes)

    async def tv(self, state: str) -> None:
        self.set_tv(state)
        await settle()

    async def passes(self, seconds: float = 0, step: float = 1.0, **delta: float) -> None:
        left = seconds + timedelta(**delta).total_seconds()
        step = max(step, left / 2000)
        while left > 0:
            self.freezer.tick(timedelta(seconds=min(step, left)))
            left -= step
            now = dt_util.utcnow().timestamp()
            due = [p for p in self.pending if p[0] <= now + 0.01]
            self.pending = [p for p in self.pending if p not in due]
            for _, state in sorted(due):
                self.set_tv(state)
            async_fire_time_changed(self.hass)
            await settle()

    async def press(self, button: str) -> None:
        self.freezer.tick(timedelta(milliseconds=100))
        await self.hass.services.async_call(
            "input_button", "press", {"entity_id": button}, blocking=True
        )
        await settle()

    async def notify(self, **data: Any) -> None:
        await self.hass.services.async_call(
            "script", "cave_notify", {"title": "Laundry", "message": "Done", **data}, blocking=True
        )
        await settle()

    async def language(self, option: str) -> None:
        await self.hass.services.async_call(
            "input_select", "select_option", {"entity_id": LANGUAGE, "option": option}
        )
        await settle()

    def parcels(self, *parcels: dict[str, Any], mailbox: str = "ok") -> None:
        listed = [
            {"carrier": "dhl", "status": "announced", "day": TODAY, "day_latest": None,
             "from": None, "until": None, "overdue": False, **parcel}
            for parcel in parcels
        ]  # fmt: skip
        self.hass.states.async_set(
            PARCELS, str(len(listed)), {"parcels": listed, "mailbox": mailbox}
        )

    async def arrive(self, *parcels: dict[str, Any], mailbox: str = "ok") -> None:
        self.parcels(*parcels, mailbox=mailbox)
        await settle()

    def helper(self) -> str:
        state = self.hass.states.get(SHOWN)
        assert state is not None
        return state.state


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return False


@pytest.fixture
def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    freezer.move_to(MORNING)
    return Home(hass, freezer)


async def set_up(
    hass: HomeAssistant,
    source: dict[str, Any] | None = None,
    *,
    tv_automations: bool = True,
    phone: bool = True,
) -> None:
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(hass, "system_log", {})
    packages = {
        "cave_notifications": load_yaml_dict(str(NOTIFICATIONS)),
        "cave_tv": load_yaml_dict(str(PACKAGE)),
        "cave_lamps": load_yaml_dict(str(LAMPS)),
    }
    config = await merge_packages_config(hass, {}, packages, _fail)
    if tv_automations:
        config["automation tv"] = automations(source)
    for domain in ("input_boolean", "input_button", "input_select", "input_text", "script",
                   "template", "automation"):  # fmt: skip
        assert await async_setup_component(hass, domain, config), domain
    await settle()
    if phone:
        await hass.services.async_call(
            "input_text",
            "set_value",
            {"entity_id": "input_text.cave_notify_service", "value": PHONE},
            blocking=True,
        )
    await settle()


# ---- F1 and F2: off ---------------------------------------------------------------------------


@pytest.mark.parametrize("follows", [2.0, 4.0, 4.9])
@pytest.mark.parametrize("button", BUTTONS)
async def test_each_button_sends_one_power_and_the_tv_is_off(
    house: Home, button: str, follows: float
) -> None:
    house.follows = follows
    await set_up(house.hass)

    await house.press(button)
    await house.passes(20)

    assert len(house.power) == 1
    assert house.hass.states.get(TV).state == "unavailable"  # type: ignore[union-attr]


async def test_an_off_state_that_follows_after_five_seconds_of_unavailability(
    house: Home,
) -> None:
    house.follows = 3.0
    house.straight_to_unavailable = True
    await set_up(house.hass)

    await house.press(BUTTONS[0])
    await house.passes(20)

    assert len(house.power) == 1


async def test_a_tv_that_goes_off_and_stays_reachable_gets_one_power(house: Home) -> None:
    house.gone_after = None
    await set_up(house.hass)

    await house.press(BUTTONS[0])
    await house.passes(20)

    assert len(house.power) == 1
    assert house.hass.states.get(TV).state == "off"  # type: ignore[union-attr]


async def test_all_three_within_a_second_send_one_power(house: Home) -> None:
    await set_up(house.hass)

    for button in BUTTONS:
        await house.press(button)
    await house.passes(20)

    assert len(house.power) == 1


async def test_one_button_pressed_ten_times_in_two_seconds_sends_one_power(house: Home) -> None:
    await set_up(house.hass)

    for _ in range(10):
        await house.press(BUTTONS[1])
        await house.passes(0.1, step=0.1)
    await house.passes(20)

    assert len(house.power) == 1


async def test_a_lost_off_is_sent_once_more(house: Home) -> None:
    house.lost = 1
    await set_up(house.hass)

    await house.press(BUTTONS[0])
    await house.passes(20)

    assert len(house.power) == 2
    assert house.power[1] - house.power[0] == pytest.approx(5, abs=1)
    assert house.hass.states.get(TV).state == "unavailable"  # type: ignore[union-attr]


async def test_offs_that_all_get_lost_are_two_and_no_more(house: Home) -> None:
    house.lost = 10
    await set_up(house.hass)

    await house.press(BUTTONS[0])
    await house.passes(120)

    assert len(house.power) == 2


@pytest.mark.parametrize("state", ["off", "unavailable", "unknown", None])
async def test_a_tv_that_is_not_on_is_left_alone(house: Home, state: str | None) -> None:
    await set_up(house.hass)
    if state is None:
        house.hass.states.async_remove(TV)
    else:
        house.set_tv(state)

    for button in BUTTONS:
        await house.press(button)
    await house.passes(20)
    await house.tv("on")  # nothing is made up for later
    await house.passes(20)

    assert house.power == []


async def test_a_tv_switched_on_right_after_a_press_while_it_was_off_stays_on(
    house: Home,
) -> None:
    house.set_tv("off")
    await set_up(house.hass)

    await house.press(BUTTONS[1])
    await house.passes(2)
    await house.tv("on")
    await house.passes(30)

    assert house.power == []


async def test_a_start_a_reload_and_a_restored_press_send_nothing(house: Home) -> None:
    pressed = "2026-01-01T10:00:00+00:00"
    mock_restore_cache(house.hass, [State(button, pressed) for button in BUTTONS])
    house.hass.set_state(CoreState.starting)
    await set_up(house.hass)
    house.hass.set_state(CoreState.running)
    house.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle()
    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={"automation": automations()},
    ):
        await house.hass.services.async_call("automation", "reload", blocking=True)
    await house.passes(20)
    for button in BUTTONS:
        house.hass.states.async_set(button, "unavailable")
        house.hass.states.async_set(button, pressed)
    await house.passes(20)

    assert house.power == []


async def test_a_press_without_a_tv_yaml_changes_nothing(house: Home) -> None:
    await set_up(house.hass, tv_automations=False)

    await house.press(BUTTONS[0])
    await house.passes(20)

    assert house.power == []


async def test_without_notify_there_is_only_the_off(house: Home) -> None:
    source = {key: value for key, value in FILE.items() if key != "notify"}
    await set_up(house.hass, source)

    await house.notify(tv=True)

    assert [item["id"] for item in automations(source)] == ["cave_tv_off"]
    assert house.shown == []
    assert len(house.phone) == 1


# ---- F17: off when everybody leaves -------------------------------------------------------------


async def at_home(house: Home, source: dict[str, Any] | None = None) -> None:
    for entity, state in AT_HOME.items():
        house.hass.states.async_set(entity, state)
    await set_up(house.hass, source or LEAVING)


async def becomes(house: Home, entity: str, state: str) -> None:
    house.hass.states.async_set(entity, state)
    await settle()


EDGES = [
    (OCCUPIED, "on", "off"),
    (MODE, "auto", "away"),
    (MODE, "off", "away"),
    (HOLIDAY, "off", "holiday"),
    (HOLIDAY, "planned", "holiday"),
    (HOLIDAY, "warmup", "holiday"),
]


@pytest.mark.parametrize(("entity", "before", "after"), EDGES)
async def test_leaving_switches_the_tv_off_with_one_key(
    house: Home, entity: str, before: str, after: str
) -> None:
    await at_home(house)
    await becomes(house, entity, before)

    await becomes(house, entity, after)
    await house.passes(30)

    assert house.hass.states.get(LEAVE) is not None
    assert len(house.power) == 1
    assert not house.screen_on


@pytest.mark.parametrize(
    ("entity", "through"),
    [
        (entity, through)
        for entity in AT_HOME
        for through in ("unavailable", "unknown", None)
    ],
)
async def test_a_blip_is_no_leaving(house: Home, entity: str, through: str | None) -> None:
    await at_home(house)
    away = {OCCUPIED: "off", MODE: "away", HOLIDAY: "holiday"}[entity]

    for state in (through, away, through, AT_HOME[entity]):
        if state is None:
            house.hass.states.async_remove(entity)
        else:
            house.hass.states.async_set(entity, state)
        await settle()
    await house.passes(30)

    assert house.power == []


@pytest.mark.parametrize("state", ["off", "unavailable", "unknown", None])
async def test_leaving_leaves_a_tv_that_is_not_on_alone_also_later(
    house: Home, state: str | None
) -> None:
    await at_home(house)
    if state is None:
        house.hass.states.async_remove(TV)
    else:
        house.set_tv(state)

    await becomes(house, OCCUPIED, "off")
    await house.passes(30)
    await house.tv("on")  # back while away: left alone
    await house.passes(minutes=5)

    assert house.power == []


async def test_leaving_at_two_edges_at_once_is_one_key(house: Home) -> None:
    await at_home(house)

    house.hass.states.async_set(MODE, "away")
    await settle()
    await becomes(house, OCCUPIED, "off")
    await becomes(house, HOLIDAY, "holiday")
    await house.passes(30)

    assert len(house.power) == 1


async def test_a_start_in_an_empty_home_and_a_reload_switch_nothing_off(house: Home) -> None:
    house.hass.set_state(CoreState.starting)
    await set_up(house.hass, LEAVING)  # the home's entities are not there yet
    for entity, state in ((OCCUPIED, "off"), (MODE, "away"), (HOLIDAY, "holiday")):
        await becomes(house, entity, state)
    house.hass.set_state(CoreState.running)
    house.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle()
    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={"automation": automations(LEAVING)},
    ):
        await house.hass.services.async_call("automation", "reload", blocking=True)
    await house.passes(30)

    assert house.hass.states.get(LEAVE) is not None
    assert house.power == []


async def test_without_the_key_leaving_switches_nothing_off(house: Home) -> None:
    await at_home(house, FILE)

    await becomes(house, MODE, "away")
    await becomes(house, OCCUPIED, "off")
    await house.passes(30)

    assert house.hass.states.get(LEAVE) is None
    assert house.power == []


# ---- F14: messages ------------------------------------------------------------------------------


@pytest.mark.parametrize("phones", [0, 1, 2])
async def test_a_message_for_the_tv_is_shown_once_beside_the_phones(
    house: Home, phones: int
) -> None:
    await set_up(house.hass, phone=bool(phones))

    # A caller with two phones calls once per phone and sets `tv` in the first call only.
    if phones == 2:
        await house.notify(tv=True, notify_service=PHONE)
        await house.notify(notify_service=PHONE)
    else:
        await house.notify(tv=True)

    assert house.shown == [
        {
            "title": "Laundry",
            "message": "Done",
            "position": "top-right",
            "duration": {"seconds": 20},
            "background_color": "teal",
        }
    ]
    assert len(house.phone) == phones


async def test_a_message_without_the_field_or_without_a_copy_is_not_shown(house: Home) -> None:
    await set_up(house.hass)

    await house.notify()
    await house.notify(tv=False)
    await house.notify(tv=True, copy=False)

    assert house.shown == []


@pytest.mark.parametrize("state", ["off", "unavailable", None])
async def test_a_message_while_the_tv_is_not_on_is_dropped_for_good(
    house: Home, state: str | None
) -> None:
    await set_up(house.hass)
    if state is None:
        house.hass.states.async_remove(TV)
    else:
        house.set_tv(state)

    await house.notify(tv=True)
    await house.passes(minutes=1)
    await house.tv("on")
    await house.passes(minutes=1)

    assert house.shown == []
    assert len(house.phone) == 1


@pytest.mark.parametrize("notify_state", ["unavailable", None])
async def test_a_message_while_notify_is_away_is_dropped_and_the_phone_gets_it(
    house: Home, notify_state: str | None
) -> None:
    await set_up(house.hass)
    if notify_state is None:
        house.hass.states.async_remove(NOTIFY)
    else:
        house.hass.states.async_set(NOTIFY, notify_state)

    await house.notify(tv=True)

    assert house.shown == []
    assert [data["message"] for _, data in house.phone] == ["Done"]


@pytest.mark.parametrize(("failure", "slow"), [("refused", False), ("error", False), (None, True)])
async def test_a_tv_that_fails_holds_back_no_phone_and_no_later_message(
    house: Home, failure: str | None, slow: bool, expected_errors: list[str]
) -> None:
    if failure is not None:  # Home Assistant logs what continue_on_error goes on from
        expected_errors.append(r"(?s).*Failed to send notification.*")
    house.failure = failure
    house.gate = asyncio.Event() if slow else None
    await set_up(house.hass)
    start = dt_util.utcnow().timestamp()

    await house.notify(tv=True, message="First")
    await house.notify(tv=True, message="Second")

    assert [data["message"] for _, data in house.phone] == ["First", "Second"]
    assert all(sent - start < 1 for sent, _ in house.phone)
    if house.gate is not None:
        house.gate.set()
    await settle()
    assert [data["message"] for data in house.shown] == ["First", "Second"]


async def test_a_queued_message_is_not_sent_once_the_tv_was_switched_off(house: Home) -> None:
    await set_up(house.hass)
    gate = asyncio.Event()

    async def slow(call: ServiceCall) -> None:
        house.shown.append(dict(call.data))
        await gate.wait()

    house.hass.services.async_register("nfandroidtv", "send_message", slow)
    await house.notify(tv=True, message="First")
    await house.notify(tv=True, message="Second")
    await house.tv("off")
    gate.set()
    await settle()

    assert [data["message"] for data in house.shown] == ["First"]


async def test_the_text_is_cleaned_and_cut_after_a_whole_word(house: Home) -> None:
    await set_up(house.hass)
    long = "Washer <b>&amp;</b> " + "word " * 100

    await house.notify(tv=True, title="A\n\n  very " + "long title " * 10, message=long)

    shown = house.shown[0]
    assert len(shown["title"]) <= 40
    assert shown["title"] == "A very long title long title long title…"
    assert len(shown["message"]) <= 160
    assert shown["message"].startswith("Washer bamp;/b word word")
    assert shown["message"].endswith("word…")
    assert not set("<>&\n") & set(shown["title"] + shown["message"])


async def test_a_word_longer_than_the_text_is_cut(house: Home) -> None:
    await set_up(house.hass)

    await house.notify(tv=True, message="a" * 500)

    assert house.shown[0]["message"] == "a" * 159 + "…"


async def test_a_text_is_cut_between_words_and_the_title_at_forty(house: Home) -> None:
    await set_up(house.hass)

    await house.notify(tv=True, title="abcdefghij " * 10, message="abcdefghij " * 40)
    await house.notify(tv=True, title="a" * 500, message="x")
    await house.notify(tv=True, title="b" * 40, message="x")

    first, long, exact = house.shown
    assert first["title"] == ("abcdefghij " * 3).strip() + "…"
    assert first["message"] == ("abcdefghij " * 14).strip() + "…"
    assert long["title"] == "a" * 39 + "…"
    assert exact["title"] == "b" * 40


async def test_a_text_of_exactly_the_limit_stands_whole(house: Home) -> None:
    await set_up(house.hass)

    await house.notify(tv=True, message="a" * 160)

    assert house.shown[0]["message"] == "a" * 160


# ---- F15: the parcels ---------------------------------------------------------------------------


async def morning(house: Home, *parcels: dict[str, Any], on: bool = False) -> None:
    """A running home at 09:00 with the parcels known and the TV off, then switched on."""
    house.set_tv("off" if not on else "on")
    house.parcels(*parcels)
    await set_up(house.hass)


HERMES = {"carrier": "hermes", "from": "14:00", "until": "16:00"}


async def test_the_parcels_of_the_day_are_shown_thirty_seconds_after_the_tv_goes_on(
    house: Home,
) -> None:
    await morning(house, {}, HERMES)

    await house.tv("on")
    await house.passes(29)
    assert house.shown == []
    await house.passes(3)

    assert [(m["title"], m["message"]) for m in house.shown] == [
        ("Parcels", "2 parcels today: DHL · Hermes 14:00\u201316:00")
    ]
    assert house.helper() == f"{TODAY}|dhl|hermes 14:00-16:00"
    assert house.phone == []

    await house.tv("off")
    await house.tv("on")
    await house.passes(60)
    assert len(house.shown) == 1


async def test_a_tv_switched_on_and_off_quickly_shows_nothing(house: Home) -> None:
    await morning(house, {})

    for _ in range(10):
        await house.tv("on")
        await house.passes(20)
        await house.tv("off")
        await house.passes(5)

    assert house.shown == []


async def test_one_parcel_in_german(house: Home) -> None:
    await morning(house, {"until": "12:00"})
    await house.language("Deutsch")

    await house.tv("on")
    await house.passes(31)

    assert [(m["title"], m["message"]) for m in house.shown] == [
        ("Pakete", "1 Paket heute: DHL bis 12:00")
    ]


async def test_the_language_changing_shows_nothing_again(house: Home) -> None:
    await morning(house, {})
    await house.tv("on")
    await house.passes(31)

    await house.language("Deutsch")
    await house.tv("off")
    await house.tv("on")
    await house.passes(31)

    assert len(house.shown) == 1


async def test_a_restart_with_the_tv_on_shows_nothing_again(house: Home) -> None:
    mock_restore_cache(house.hass, [State(SHOWN, f"{TODAY}|dhl")])
    house.hass.set_state(CoreState.starting)
    await morning(house, {}, on=True)
    house.hass.set_state(CoreState.running)
    house.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await settle()
    await house.tv("unavailable")
    await house.tv("on")
    await house.passes(60)

    assert house.shown == []
    assert house.helper() == f"{TODAY}|dhl"


async def test_a_tv_on_since_half_past_six_shows_them_at_seven(
    house: Home, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to("2026-12-23 06:30:00+00:00")
    house.hass.states.async_remove(TV)  # on since now, not since the fixture's nine o'clock
    await morning(house, {}, on=True)
    await house.passes(minutes=29, step=60)
    assert house.shown == []

    await house.passes(seconds=61)

    assert len(house.shown) == 1


async def test_nothing_at_eleven_at_night(house: Home, freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-12-23 23:00:00+00:00")
    await morning(house, {})

    await house.tv("on")
    await house.passes(60)

    assert house.shown == []


@pytest.fixture(autouse=True)
async def utc(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("UTC")


@pytest.mark.parametrize(
    "parcel",
    [
        {"day": "2026-12-24"},
        {"day": None},
        {"day": None, "status": "out_for_delivery"},
        {"day": TODAY, "overdue": True},
        {"status": "ready_for_pickup"},
        {"status": "delivered"},
        {"status": "not_delivered"},
        {"day": TODAY, "day_latest": "2026-12-24"},
        {"carrier": "<b>shop</b>"},
    ],
)
async def test_what_is_not_expected_today_is_not_shown(house: Home, parcel: dict[str, Any]) -> None:
    await morning(house, parcel)

    await house.tv("on")
    await house.passes(60)

    assert house.shown == []


async def test_a_parcel_by_today_counts_and_a_window_that_is_no_time_is_left_out(
    house: Home,
) -> None:
    await morning(
        house, {"day": "2026-12-22", "day_latest": TODAY}, {"from": "<b>noon</b>", "until": "x"}
    )

    await house.tv("on")
    await house.passes(31)

    assert [m["message"] for m in house.shown] == ["2 parcels today: DHL · DHL"]


async def test_an_unreachable_mailbox_shows_nothing_and_takes_nothing_out(house: Home) -> None:
    mock_restore_cache(house.hass, [State(SHOWN, f"{TODAY}|dhl")])
    await morning(house, {})
    await house.arrive(mailbox="unreachable")
    await house.tv("on")
    await house.passes(60)

    assert house.shown == []
    assert house.helper() == f"{TODAY}|dhl"


@pytest.mark.parametrize("state", [None, "unavailable"])
async def test_without_the_parcels_sensor_nothing_happens(house: Home, state: str | None) -> None:
    house.set_tv("off")
    if state is not None:
        house.hass.states.async_set(PARCELS, state)
    await set_up(house.hass)

    await house.tv("on")
    await house.passes(60)

    assert house.shown == []
    assert house.helper() in ("", "unknown")


async def test_a_window_that_arrives_later_is_one_more_message(house: Home) -> None:
    await morning(house, {"carrier": "hermes"})
    await house.tv("on")
    await house.passes(31)

    await house.arrive(HERMES)

    assert [m["message"] for m in house.shown] == [
        "1 parcel today: Hermes",
        "1 parcel today: Hermes 14:00\u201316:00",
    ]


async def test_a_window_that_arrives_while_the_tv_is_off_waits_for_its_next_start(
    house: Home,
) -> None:
    await morning(house, {"carrier": "hermes"})
    await house.tv("on")
    await house.passes(31)
    await house.tv("off")

    await house.arrive(HERMES)
    assert len(house.shown) == 1
    await house.tv("on")
    await house.passes(31)

    assert len(house.shown) == 2


async def test_two_equal_ones_of_which_one_is_delivered_show_nothing(house: Home) -> None:
    await morning(house, {}, {})
    await house.tv("on")
    await house.passes(31)

    await house.arrive({})
    await house.passes(60)

    assert len(house.shown) == 1
    assert house.helper() == f"{TODAY}|dhl"


async def test_a_delivered_parcel_is_taken_out_and_a_later_one_shown(house: Home) -> None:
    await morning(house, {})
    await house.tv("on")
    await house.passes(31)
    await house.tv("off")

    await house.arrive({"status": "delivered"})
    assert house.helper() == TODAY
    await house.tv("on")
    await house.passes(31)
    await house.arrive({"status": "delivered"}, {})

    assert len(house.shown) == 2


async def test_the_day_after_a_new_parcel_is_shown(
    house: Home, freezer: FrozenDateTimeFactory
) -> None:
    await morning(house, {})
    await house.tv("on")
    await house.passes(31)
    await house.tv("off")

    freezer.move_to("2026-12-24 10:00:00+00:00")
    await house.arrive({"day": "2026-12-24"})
    await house.tv("on")
    await house.passes(31)

    assert len(house.shown) == 2
    assert house.helper() == "2026-12-24|dhl"


async def test_twelve_parcels_are_ten_and_the_helper_is_written(house: Home) -> None:
    await morning(house, *([{"carrier": "amazon", "from": "14:00", "until": "16:00"}] * 12))

    await house.tv("on")
    await house.passes(31)

    assert house.shown[0]["message"].startswith("10 parcels today: Amazon")
    assert house.helper().count("|") == 10


async def test_notify_coming_back_shows_them(house: Home) -> None:
    await morning(house, {})
    house.hass.states.async_set(NOTIFY, "unavailable")
    await house.tv("on")
    await house.passes(minutes=5, step=10)
    assert house.shown == []

    house.hass.states.async_set(NOTIFY, "unknown")
    await settle()

    assert len(house.shown) == 1


async def test_a_failed_call_is_not_repeated(house: Home, expected_errors: list[str]) -> None:
    expected_errors.append(r"(?s).*Failed to send notification.*")
    house.failure = "error"
    await morning(house, {})

    await house.tv("on")
    await house.passes(31)
    await house.tv("off")
    await house.tv("on")
    await house.passes(31)

    assert len(house.shown) == 1
    assert house.helper() == f"{TODAY}|dhl"


async def test_a_night_of_off_and_unavailable_gives_no_message_and_no_off(
    house: Home,
) -> None:
    await morning(house)

    for _ in range(120):
        await house.tv("unavailable")
        await house.passes(minutes=1, step=30)
        await house.tv("off")
        await house.passes(minutes=1, step=30)

    assert house.shown == []
    assert house.phone == []
    assert house.power == []


# ---- what the automations may do ----------------------------------------------------------------


def _services(value: Any) -> set[str]:
    if isinstance(value, dict):
        found = {value["action"]} if isinstance(value.get("action"), str) else set()
        return found.union(*(_services(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(_services(item) for item in value))
    return set()


def _targets(value: Any) -> set[str]:
    if isinstance(value, dict):
        found: set[str] = set()
        if "action" in value:
            found.add(value["target"]["entity_id"])
        return found.union(*(_targets(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(_targets(item) for item in value))
    return set()


@pytest.mark.parametrize(
    ("automation", "services", "targets"),
    [
        ("cave_tv_off", {"media_player.turn_off"}, {TV}),
        ("cave_tv_message", {"nfandroidtv.send_message"}, {NOTIFY}),
        (
            "cave_tv_parcels",
            {"nfandroidtv.send_message", "input_text.set_value"},
            {NOTIFY, SHOWN},
        ),
    ],
)
def test_each_automation_calls_only_what_it_may(
    automation: str, services: set[str], targets: set[str]
) -> None:
    found = {item["id"]: item for item in automations()}

    assert _services(found[automation]["actions"]) == services
    assert _targets(found[automation]["actions"]) == targets
    assert list(found) == ["cave_tv_off", "cave_tv_message", "cave_tv_parcels"]


def test_no_other_generator_names_the_tvs_entities() -> None:
    """The heating, the garage door, the cooling and the lamps decide nothing by the TV (F6).

    One exception: the note at leaving may name the TV as something that is on (J8, section 5.18).
    That is the one line below, the kinds of entity its ``also`` takes; it stands there once."""
    also = '_ALSO_DOMAINS: Final = ("switch", "binary_sensor", "input_boolean", "media_player")'
    root = Path(__file__).resolve().parents[2]
    used = [root / "tools" / "lamps.py", root / "tools" / "cameras.py"]
    for folder in ("cave_heating", "cave_garage", "cave_cooling"):
        used += sorted((root / "custom_components" / folder).glob("*.py"))
    for path in used:
        text = path.read_text(encoding="utf-8")
        if path.name == "schema.py" and path.parent.name == "cave_heating":
            assert text.count(also) == 1
            text = text.replace(also, "")
        for name in ("media_player", "nfandroidtv", "cave_tv", "tv.yaml"):
            assert name not in text, (path.name, name)


def cannot_be_set_up(hass: HomeAssistant, integration: str, entity_id: str, name: str) -> None:
    """A device whose integration Home Assistant could not set up since its restart: the entity
    is there from the registry, ``unavailable``."""
    entry = MockConfigEntry(domain=integration, state=ConfigEntryState.SETUP_RETRY)
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(integration, name)}, name=name
    )
    domain, object_id = entity_id.split(".")
    hass.states.async_remove(entity_id)
    entity = er.async_get(hass).async_get_or_create(
        domain, integration, name, config_entry=entry, device_id=device.id,
        suggested_object_id=object_id,
    )  # fmt: skip
    assert entity.entity_id == entity_id
    hass.states.async_set(entity_id, "unavailable", {"restored": True})


async def test_three_days_off_after_a_restart_send_no_message_and_show_no_banner(
    house: Home,
) -> None:
    cannot_be_set_up(house.hass, "androidtv_remote", TV, "Living room TV")
    cannot_be_set_up(house.hass, "nfandroidtv", NOTIFY, "Living room TV screen")
    cannot_be_set_up(house.hass, "cast", "media_player.tv_cast", "Living room TV cast")
    cannot_be_set_up(house.hass, "hue", "sensor.hall", "Hall sensor")
    house.parcels(HERMES)
    await set_up(house.hass)

    await house.passes(days=3)

    told = [data["message"] for _, data in house.phone]
    banners = [n["message"] for n in _async_get_or_create_notifications(house.hass).values()]
    # What is not a TV is told as ever: the three days did reach the notifications.
    assert any("Hall sensor" in text for text in told)
    assert any("Hall sensor" in text for text in banners)
    assert [text for text in [*told, *banners] if "TV" in text] == []
    assert house.shown == []
    assert house.power == []


# ---- F5: no history of when the TV goes on ------------------------------------------------------


@pytest.mark.parametrize("parcels", ["none", "no sensor", "one"])
async def test_switching_the_tv_on_leaves_no_row(
    house: Home, parcels: str, caplog: pytest.LogCaptureFixture
) -> None:
    house.set_tv("off")
    if parcels != "no sensor":
        house.parcels(*([HERMES] if parcels == "one" else []))
    await set_up(house.hass)
    await house.passes(200, step=10)  # what a start itself writes is past
    bus = Bus(house.hass)
    caplog.clear()

    await house.tv("on")
    await house.passes(90)

    # The stand-in TV's own state is left out by its domain. A message that is shown leaves the
    # rows of its two calls, as every action of the home does: the recorder's filter cannot pick
    # them out. Nothing else is written.
    assert bus.written == (["call_service"] * 2 if parcels == "one" else [])
    assert len(house.shown) == (1 if parcels == "one" else 0)
    assert [
        r.getMessage()
        for r in caplog.records
        if r.levelname in ("WARNING", "ERROR") and r.name != "asyncio"
    ] == []
    assert await async_list_traces(house.hass, "automation", "automation.cave_tv_parcels") == []


# ---- F1: the screen ends off --------------------------------------------------------------------


@pytest.mark.parametrize("follows", [2.0, 4.0, 6.0, 8.0, 12.0, 16.0])
async def test_an_off_that_is_reported_late_gets_one_power_and_the_screen_stays_off(
    house: Home, follows: float
) -> None:
    house.follows, house.gone_after = follows, None
    await set_up(house.hass)

    await house.press(BUTTONS[2])
    await house.passes(40)

    assert (len(house.power), house.screen_on) == (1, False)


@pytest.mark.parametrize("follows", [3.0, 10.0, 16.0])
async def test_from_on_straight_to_unavailable_gets_one_power(house: Home, follows: float) -> None:
    house.follows, house.straight_to_unavailable = follows, True
    await set_up(house.hass)

    await house.press(BUTTONS[2])
    await house.passes(40)

    assert (len(house.power), house.screen_on) == (1, False)


async def test_a_lost_off_ends_off_with_the_second_power(house: Home) -> None:
    house.lost = 1
    await set_up(house.hass)

    await house.press(BUTTONS[2])
    await house.passes(60)

    assert (len(house.power), house.screen_on) == (2, False)


@pytest.mark.parametrize(
    ("lead", "delay"), [(0.5, 2.0), (1.5, 2.0), (0.5, 4.0), (1.5, 8.0), (0.5, 12.0)]
)
async def test_a_tv_switched_off_with_its_own_remote_just_before_ends_off(
    house: Home, lead: float, delay: float
) -> None:
    """The state still says ``on``: the first key switches the TV on, and the second off again."""
    house.follows, house.gone_after = delay, None
    await set_up(house.hass)
    house.screen_on = False  # its own remote; the report is under way
    now = dt_util.utcnow().timestamp()
    house.pending.append((now + delay, "off"))
    await house.passes(lead, step=0.1)

    await house.press(BUTTONS[2])
    await house.passes(80)

    assert (len(house.power), house.screen_on) == (2, False)


async def test_a_tv_whose_state_never_moved_ends_off_after_the_timeout(house: Home) -> None:
    """Off by its own remote and switched on by the key, with neither report: ``on`` all along."""
    await set_up(house.hass)
    house.screen_on = False
    house.follows, house.gone_after = 1000.0, None  # no report arrives

    await house.press(BUTTONS[2])
    await house.passes(19)
    assert (len(house.power), house.screen_on) == (1, True)
    await house.passes(30)

    assert (len(house.power), house.screen_on) == (2, False)


async def test_good_night_and_everything_off_together_end_off(house: Home) -> None:
    house.gone_after = None
    await set_up(house.hass)

    await house.press(BUTTONS[2])
    await house.press(BUTTONS[1])
    await house.passes(60)

    assert (len(house.power), house.screen_on) == (1, False)


async def restart(house: Home) -> None:
    """What a restart of Home Assistant does to a run: it is stopped, and nothing resumes it."""
    off = {"entity_id": "automation.cave_tv_off"}
    for service, data in (("turn_off", {**off, "stop_actions": True}), ("turn_on", off)):
        await house.hass.services.async_call("automation", service, data, blocking=True)
    await settle()


@pytest.mark.parametrize("after", [1.0, 10.0])
async def test_a_restart_during_the_wait_leaves_the_screen_off(house: Home, after: float) -> None:
    house.gone_after = None
    await set_up(house.hass)

    await house.press(BUTTONS[2])
    await house.passes(after)
    await restart(house)
    await house.passes(60)

    assert (len(house.power), house.screen_on) == (1, False)


@pytest.mark.parametrize("cause", ["the off was lost", "off by its own remote just before"])
async def test_a_restart_before_the_second_power_leaves_the_screen_on(
    house: Home, cause: str
) -> None:
    """The limit of F1 (concept section 23.2): a start presses nothing."""
    house.gone_after = None
    await set_up(house.hass)
    if cause == "the off was lost":
        house.lost = 1
    else:
        house.screen_on = False
        house.pending.append((dt_util.utcnow().timestamp() + 2, "off"))

    await house.press(BUTTONS[2])
    await house.passes(3)
    await restart(house)
    await house.passes(60)

    assert (len(house.power), house.screen_on) == (1, True)


# ---- rules that only a test holds ---------------------------------------------------------------


async def test_the_run_rests_five_seconds_after_the_second_power(house: Home) -> None:
    house.lost = 10
    await set_up(house.hass)

    await house.press(BUTTONS[0])
    await house.passes(7)  # the first key, lost; on anew for 5 seconds; the second
    assert len(house.power) == 2
    await house.press(BUTTONS[0])
    await house.passes(1)

    assert len(house.power) == 2  # still the same run


async def test_an_off_that_fails_is_still_sent_the_second_time(
    house: Home, expected_errors: list[str]
) -> None:
    expected_errors.append(".*Connection has been closed.*")
    calls: list[ServiceCall] = []

    async def closed(call: ServiceCall) -> None:
        calls.append(call)
        raise HomeAssistantError("Connection has been closed")

    house.hass.services.async_register("media_player", "turn_off", closed)
    await set_up(house.hass)

    await house.press(BUTTONS[0])
    await house.passes(60)

    assert len(calls) == 2


async def test_ten_presses_during_the_run_log_nothing(
    house: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await set_up(house.hass)
    caplog.clear()

    for _ in range(10):
        await house.press(BUTTONS[0])
    await house.passes(40)

    assert [r.getMessage() for r in caplog.records if "Already running" in r.getMessage()] == []


@pytest.mark.parametrize("at", ["06:30", "22:30"])
async def test_a_new_parcel_in_the_quiet_hours_is_not_shown(
    house: Home, freezer: FrozenDateTimeFactory, at: str
) -> None:
    freezer.move_to(f"2026-12-23 {at}:00+00:00")
    house.hass.states.async_remove(TV)  # on since now, not since the fixture's nine o'clock
    await morning(house, on=True)
    await house.passes(60)

    await house.arrive(HERMES)
    await house.passes(60)

    assert house.shown == []


@pytest.mark.parametrize("trigger", ["a new parcel", "seven o'clock"])
async def test_nothing_is_shown_before_the_tv_was_on_for_thirty_seconds(
    house: Home, freezer: FrozenDateTimeFactory, trigger: str
) -> None:
    freezer.move_to("2026-12-23 06:59:50+00:00" if trigger == "seven o'clock" else MORNING)
    await morning(house, *([HERMES] if trigger == "seven o'clock" else []))

    await house.tv("on")
    await house.passes(5)
    if trigger == "a new parcel":
        await house.arrive(HERMES)
    await house.passes(15)
    assert house.shown == []
    await house.passes(15)

    assert len(house.shown) == 1


async def test_a_parcel_that_arrives_while_one_is_being_sent_is_shown_after_it(
    house: Home,
) -> None:
    house.gate = asyncio.Event()  # the TV takes its time
    await morning(house, HERMES)
    await house.tv("on")
    await house.passes(31)
    assert len(house.shown) == 1

    await house.arrive(HERMES, {"carrier": "dpd"})
    house.gate.set()
    await settle()

    assert len(house.shown) == 2


@pytest.mark.parametrize("automation", ["a message", "the parcels"])
async def test_a_send_that_fails_does_not_fail_its_automation(
    house: Home, automation: str, expected_errors: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    expected_errors.append(r"(?s).*Failed to send notification.*")
    house.failure = "error"
    await morning(house, *([HERMES] if automation == "the parcels" else []))

    await house.tv("on")
    await house.passes(31)
    if automation == "a message":
        await house.notify(tv=True)

    assert len(house.shown) == 1
    messages = [r.getMessage() for r in caplog.records]
    assert [m for m in messages if "Error while executing automation" in m] == []
