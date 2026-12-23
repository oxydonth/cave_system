"""The lived-in look during a holiday in a running Home Assistant with simulated time (concept
section 18.3, rules B17 to B20): the helper of ``packages/cave_lamps.yaml`` and the automations the
generator makes, on stand-in plugs that record every call. The dice are the test's: it patches the
random numbers of the templates. Every time, place and lamp is invented.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config import merge_packages_config
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import async_fire_time_changed, mock_restore_cache

from tests.packages.helpers import _fail
from tests.packages.test_recorder import Bus
from tools import lamps, render_dashboard

PACKAGE = Path(__file__).resolve().parents[2] / "homeassistant" / "packages" / "cave_lamps.yaml"
RANDOM = "homeassistant.helpers.template.extensions.functional.random"
HOLIDAY = "sensor.cave_holiday"
OCCUPIED = "binary_sensor.cave_home_occupied"
HOME_MODE = "select.cave_home_mode"
PAUSE = "input_boolean.cave_lived_in_pause"
LAMP = "switch.desk"
DICE = "automation.cave_desk_on_and_off_during_a_holiday_until_22_30"
END = "automation.cave_desk_off_when_the_holiday_look_ends"
HEATING = {"version": 1, "presence": "person.someone", "holiday": {}, "rooms": []}
OFF_AT = "22:30"
ON = "turn_on"
OFF = "turn_off"


def lamp_file(**extra: Any) -> dict[str, Any]:
    lamp = {"id": "desk", "name": "Desk", "entity": LAMP, "lived_in": {"off_at": OFF_AT}}
    return {"version": 1, "lamps": [{**lamp, **extra}]}


def automations(data: dict[str, Any], *, only_the_look: bool = False) -> list[dict[str, Any]]:
    parsed = lamps.parse(data, lamps.heating_of(HEATING))
    found = (
        lamps.lived_in_automations(parsed) + lamps.dusk_automations(parsed)
        if only_the_look
        else lamps.automations(parsed)
    )
    loaded: list[dict[str, Any]] = yaml.safe_load(lamps.render_automations(found))
    return loaded


async def settle() -> None:
    """Let the runs go on to their next wait; ``async_block_till_done`` would wait for them."""
    for _ in range(12):
        await asyncio.sleep(0)


class Dice:
    """The random numbers of the templates. A draw says yes in the minutes of ``yes`` (local
    ``HH:MM``), or in every one while ``always``; a draw of one in one always does. ``thrown``
    holds each draw's minute and odds."""

    def __init__(self) -> None:
        self.yes: set[str] = set()
        self.always = False
        self.thrown: list[tuple[str, int]] = []
        self.rng: random.Random | None = None

    def choice(self, values: range) -> int:
        if self.rng is not None:
            return self.rng.choice(values)
        minute = dt_util.now().strftime("%H:%M")
        self.thrown.append((minute, len(values)))
        return values[0] if self.always or minute in self.yes else values[-1]


class Home:
    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory, dice: Dice) -> None:
        self.hass = hass
        self.freezer = freezer
        self.dice = dice
        self.calls: list[tuple[str, str]] = []
        """Each call of the lamp's plug: the local time and the service."""
        self.fails = False
        self.data: dict[str, Any] = {}
        self.only_the_look = False
        for service in (ON, OFF):
            hass.services.async_register("switch", service, self._call)

    async def _call(self, call: ServiceCall) -> None:
        assert call.data["entity_id"] in (LAMP, [LAMP])
        self.calls.append((dt_util.now().strftime("%H:%M"), call.service))
        if self.fails:
            raise HomeAssistantError("the plug does not answer")
        self.hass.states.async_set(LAMP, "on" if call.service == ON else "off")

    @property
    def lamp(self) -> str:
        state = self.hass.states.get(LAMP)
        return "missing" if state is None else state.state

    async def set(self, entity: str, state: str | None) -> None:
        """A state a second later than the one before, so that each has its own time."""
        self.freezer.tick(timedelta(seconds=1))
        if state is None:
            self.hass.states.async_remove(entity)
        else:
            self.hass.states.async_set(entity, state)
        await settle()

    async def start(
        self,
        *,
        holiday: str | None = "holiday",
        occupied: str | None = "off",
        lamp: str = "off",
        data: dict[str, Any] | None = None,
        only_the_look: bool = False,
    ) -> Home:
        """A running home at 13:00 local time with the automations loaded."""
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        self.hass.config.latitude = 50.0
        self.hass.config.longitude = 10.0
        self.data = data or lamp_file()
        self.only_the_look = only_the_look
        package = load_yaml_dict(str(PACKAGE))
        config = await merge_packages_config(self.hass, {}, {"cave_lamps": package}, _fail)
        for domain in ("input_button", "input_boolean"):
            assert await async_setup_component(self.hass, domain, config)
        for entity, state in ((HOLIDAY, holiday), (OCCUPIED, occupied), (LAMP, lamp)):
            if state is not None:
                self.hass.states.async_set(entity, state)
        self.hass.states.async_set(HOME_MODE, "auto")
        assert await async_setup_component(
            self.hass,
            "automation",
            {"automation": automations(self.data, only_the_look=only_the_look)},
        )
        await settle()
        return self

    async def move(self, to: datetime) -> None:
        self.freezer.move_to(to)
        async_fire_time_changed(self.hass)
        await settle()

    async def step(self) -> None:
        """To second 30 of the next minute, where every time pattern of that minute has fired."""
        now = dt_util.utcnow().replace(second=30, microsecond=0)
        await self.move(now + timedelta(minutes=1))

    async def passes(self, minutes: int) -> None:
        for _ in range(minutes):
            await self.step()

    async def until(self, clock: str) -> None:
        """Minute by minute to the next local ``HH:MM``."""
        for _ in range(48 * 60):
            await self.step()
            if dt_util.now().strftime("%H:%M") == clock:
                return
        raise AssertionError(f"never {clock}")

    async def at(self, clock: str) -> None:
        """Straight to the next local ``HH:MM``, past every minute in between."""
        hour, minute = map(int, clock.split(":"))
        now = dt_util.now()
        then = now.replace(hour=hour, minute=minute, second=30, microsecond=0)
        await self.move(dt_util.as_utc(then if then > now else then + timedelta(days=1)))

    async def restart(self) -> None:
        """A start of Home Assistant with the states as they are: the automations are loaded
        while it starts and get the event of its start."""
        package = load_yaml_dict(str(PACKAGE))
        self.hass.set_state(CoreState.starting)
        with patch(
            "homeassistant.config.load_yaml_config_file",
            return_value={
                "input_boolean": package["input_boolean"],
                "automation": automations(self.data, only_the_look=self.only_the_look),
            },
        ):
            await self.hass.services.async_call("automation", "reload", blocking=True)
        self.hass.set_state(CoreState.running)
        self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await settle()

    async def pause(self, on: bool) -> None:
        self.freezer.tick(timedelta(seconds=1))
        await self.hass.services.async_call(
            "input_boolean", "turn_on" if on else "turn_off", {"entity_id": PAUSE}, blocking=True
        )
        await settle()


@pytest.fixture
def dice() -> Iterator[Dice]:
    thrown = Dice()
    with patch(RANDOM, SimpleNamespace(choice=thrown.choice)):
        yield thrown


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory, dice: Dice) -> Home:
    # Days of simulated minutes: asyncio's debug mode, which the test library switches on, takes
    # a stack at every callback.
    hass.loop.set_debug(False)
    return Home(hass, freezer, dice)


# ---- B18: the evenings ------------------------------------------------------------------------


async def test_three_evenings_go_on_and_off_where_the_dice_say(home: Home, dice: Dice) -> None:
    await home.start()
    # The first evening: a draw before sunset (about 16:45) and one after 21:50 with the lamp
    # off change nothing.
    dice.yes = {"14:00", "17:20", "19:00", "19:30", "22:00", "22:10"}
    await home.until("23:00")

    assert home.calls == [("17:20", ON), ("19:00", OFF), ("19:30", ON), ("22:00", OFF)]
    assert not [minute for minute, _ in dice.thrown if minute < "16:30" or minute >= "22:30"]
    odds = dict(dice.thrown)
    assert (odds["17:20"], odds["19:00"]) == (20, 90)  # on with 1/20, off with 1/90
    assert odds["21:49"] == 90  # 41 minutes left
    assert "22:01" not in odds  # off, and in the last 40 minutes: never on again

    # The second: on, and no draw to go off: certainly off a minute before off_at.
    home.calls.clear()
    dice.yes = {"18:00"}
    await home.until("23:00")

    assert home.calls == [("18:00", ON), ("22:29", OFF)]
    assert dict(dice.thrown)["22:29"] == 1

    # The third: on from the minute the evening begins.
    home.calls.clear()
    dice.yes = set()
    dice.always = True
    await home.until("16:00")
    assert home.calls == []
    await home.until("17:00")

    [(first, service), *_] = home.calls
    assert service == ON
    assert "16:30" < first <= "17:00"


@pytest.mark.parametrize(
    ("entity", "state"),
    [
        (HOLIDAY, "off"),
        (HOLIDAY, "planned"),
        (HOLIDAY, "unavailable"),
        (HOLIDAY, "unknown"),
        (HOLIDAY, None),
        (OCCUPIED, "on"),
        (OCCUPIED, "unavailable"),
        (OCCUPIED, "unknown"),
        (OCCUPIED, None),
        (PAUSE, "on"),
        (LAMP, "unavailable"),
    ],
)
async def test_nothing_goes_on_unless_every_condition_is_met(
    home: Home, dice: Dice, entity: str, state: str | None
) -> None:
    await home.start()
    if entity == PAUSE:
        await home.pause(True)
    else:
        await home.set(entity, state)
    await home.at("19:00")
    dice.always = True

    await home.passes(5)

    assert home.calls == []


@pytest.mark.parametrize("holiday", ["holiday", "warmup"])
async def test_the_home_mode_is_not_read(home: Home, dice: Dice, holiday: str) -> None:
    await home.start(holiday=holiday)
    await home.set(HOME_MODE, "away")
    await home.at("19:00")
    dice.always = True

    await home.step()

    assert home.calls == [("19:01", ON)]


async def test_an_evening_of_the_pause_and_after_it(home: Home, dice: Dice) -> None:
    await home.start()
    await home.pause(True)
    dice.always = True
    await home.at("19:00")
    assert home.calls == []

    await home.pause(False)
    await home.step()

    assert home.calls == [("19:01", ON)]


async def test_restarts_never_light_the_lamp_outside_its_evening(home: Home, dice: Dice) -> None:
    await home.start()
    dice.always = True
    await home.until("14:00")
    for clock in ("19:00", "02:00", "12:00"):
        await home.until(clock)
        dice.always = False
        home.calls.clear()
        dice.thrown.clear()
        dice.always = True
        await home.restart()
        await home.passes(3)

        if clock == "19:00":
            assert home.calls  # in its evening the look goes on after a restart
        else:
            assert (home.calls, dice.thrown) == ([], [])
            assert home.lamp == "off"


# ---- B19: every row of the table, met and not met ---------------------------------------------


@pytest.mark.parametrize(
    ("holiday", "occupied", "off"),
    [
        ("off", "off", True),
        ("off", "on", False),
        ("planned", "on", False),
        ("planned", "off", True),
        ("holiday", "on", True),
        ("warmup", "on", True),
        ("unavailable", "on", True),
        ("unknown", "on", True),
        (None, "on", True),
        ("off", "unavailable", True),
        ("off", "unknown", True),
        ("off", None, True),
    ],
)
async def test_at_the_off_time(
    home: Home, holiday: str | None, occupied: str | None, off: bool
) -> None:
    """The lamp switched on long after the presence sensor's last change."""
    await home.start(holiday=holiday, occupied=occupied)
    await home.at("21:00")
    await home.set(LAMP, "on")

    await home.at("22:29")
    assert home.calls == []
    await home.step()

    assert home.calls == ([("22:30", OFF)] if off else [])


async def test_a_lamp_on_since_before_the_holidays_end_goes_off_at_the_off_time(
    home: Home,
) -> None:
    await home.start(holiday="warmup", occupied="off")
    await home.at("19:00")
    await home.set(LAMP, "on")
    await home.set(OCCUPIED, "on")
    await home.set(HOLIDAY, "off")  # the arrival ends the holiday

    await home.at("22:29")
    await home.passes(31)

    assert home.calls == [("22:30", OFF)]


async def test_a_lamp_lit_by_hand_before_the_phone_is_recognised_stays_on(home: Home) -> None:
    """An ordinary evening without a holiday."""
    await home.start(holiday="off", occupied="off")
    await home.at("19:00")
    await home.set(LAMP, "on")
    await home.set(OCCUPIED, "on")

    await home.at("22:29")
    await home.passes(31)

    assert (home.calls, home.lamp) == ([], "on")


@pytest.mark.parametrize(("first", "off"), [(LAMP, True), (HOLIDAY, False)])
async def test_after_a_restart_the_order_of_the_first_states_decides(
    home: Home, first: str, off: bool
) -> None:
    """A restart makes the lamp's and the holiday's last change new, in the order the two
    integrations set up (the guide's limit)."""
    await home.start(holiday="off", occupied="on")
    await home.at("19:00")
    states = {LAMP: "on", HOLIDAY: "off"}
    for entity in (LAMP, HOLIDAY):
        await home.set(entity, None)
    for entity in sorted(states, key=lambda entity: entity != first):
        await home.set(entity, states[entity])
    await home.restart()

    await home.at("22:29")
    await home.passes(3)

    assert home.calls == ([("22:30", OFF)] if off else [])


@pytest.mark.parametrize(
    ("holiday", "occupied", "clock", "off"),
    [
        ("holiday", "off", "23:00", True),
        ("warmup", "off", "23:00", True),
        ("holiday", "unavailable", "23:00", True),
        ("holiday", "unknown", "23:00", True),
        ("holiday", None, "23:00", True),
        ("holiday", "off", "05:58", True),
        ("holiday", "on", "23:00", False),
        ("off", "off", "23:00", False),
        ("planned", "off", "23:00", False),
        ("unavailable", "off", "23:00", False),
        ("unknown", "off", "23:00", False),
        (None, "off", "23:00", False),
        ("holiday", "off", "05:59", False),  # the next minute is 06:00
        ("holiday", "off", "12:00", False),
    ],
)
async def test_every_minute_from_the_off_time_to_six(
    home: Home, holiday: str | None, occupied: str | None, clock: str, off: bool
) -> None:
    """The lamp switched on by hand after the off time."""
    await home.start(holiday=holiday, occupied=occupied, only_the_look=True)
    await home.at(clock)
    await home.set(LAMP, "on")

    await home.step()

    assert [service for _, service in home.calls] == ([OFF] if off else [])


async def test_before_the_off_time_the_minute_switches_nothing(home: Home) -> None:
    await home.start()
    await home.at("22:00")
    await home.set(LAMP, "on")

    await home.passes(10)

    assert home.calls == []


@pytest.mark.parametrize(
    ("before", "after", "occupied", "off"),
    [
        ("holiday", "off", "off", True),
        ("holiday", "planned", "off", True),
        ("warmup", "off", "off", True),
        ("warmup", "planned", "off", True),
        ("holiday", "off", "on", False),
        ("holiday", "off", "unavailable", False),
        ("holiday", "off", "unknown", False),
        ("unavailable", "off", "off", False),
        ("unknown", "off", "off", False),
        ("holiday", "unavailable", "off", False),
        ("holiday", "warmup", "off", False),
        ("planned", "off", "off", False),
    ],
)
async def test_the_end_of_the_holiday(
    home: Home, before: str, after: str, occupied: str, off: bool
) -> None:
    await home.start(holiday=before, occupied=occupied)
    await home.at("19:00")
    await home.set(LAMP, "on")

    await home.set(HOLIDAY, after)
    assert home.calls == []  # not before the five seconds are over
    await home.move(dt_util.utcnow() + timedelta(seconds=6))

    assert [service for _, service in home.calls] == ([OFF] if off else [])


@pytest.mark.parametrize(
    ("holiday", "occupied", "off"),
    [
        ("holiday", "off", True),
        ("warmup", "off", True),
        ("unavailable", "off", True),
        (None, "off", True),
        ("holiday", "unavailable", True),
        ("holiday", None, True),
        ("off", "off", False),
        ("planned", "off", False),
        ("holiday", "on", False),
    ],
)
async def test_the_pause(home: Home, holiday: str | None, occupied: str | None, off: bool) -> None:
    await home.start(holiday=holiday, occupied=occupied)
    await home.at("19:00")
    await home.set(LAMP, "on")

    await home.pause(True)

    assert [service for _, service in home.calls] == ([OFF] if off else [])


async def test_the_end_of_the_pause_switches_nothing(home: Home) -> None:
    await home.start()
    await home.pause(True)
    await home.at("19:00")
    await home.set(LAMP, "on")

    await home.pause(False)

    assert home.calls == []


@pytest.mark.parametrize(
    ("clock", "holiday", "occupied", "off"),
    [
        ("12:00", "holiday", "off", True),
        ("12:00", "off", "off", True),
        ("02:00", "off", "off", True),
        ("23:00", "off", "off", True),
        ("12:00", "off", "on", False),
        ("19:00", "off", "off", False),  # in its evening
        ("19:00", "holiday", "off", False),
        ("12:00", "holiday", "unavailable", True),
        ("12:00", None, None, True),
    ],
)
async def test_a_start(
    home: Home, clock: str, holiday: str | None, occupied: str | None, off: bool
) -> None:
    """The check comes once the plug and the presence sensor report, at most 5 minutes later."""
    await home.start(holiday=holiday, occupied=occupied, only_the_look=True)
    await home.at(clock)
    await home.set(LAMP, "on")
    home.calls.clear()

    await home.restart()
    await home.passes(4)
    if occupied in (None, "unavailable"):
        assert home.calls == []  # still waiting for the sensor
    await home.passes(2)

    assert [service for _, service in home.calls] == ([OFF] if off else [])


@pytest.mark.parametrize("holiday", ["holiday", "off"])
async def test_a_server_off_from_the_evening_until_ten_with_a_late_plug(
    home: Home, holiday: str
) -> None:
    await home.start(holiday=holiday)
    await home.at("19:00")
    await home.set(LAMP, "on")
    await home.set(LAMP, "unavailable")
    await home.set(OCCUPIED, None)
    home.freezer.move_to(dt_util.utcnow() + timedelta(hours=15))  # off: nothing fires
    assert dt_util.now().strftime("%H") == "10"

    await home.restart()
    await home.passes(2)
    assert home.calls == []
    await home.set(LAMP, "on")
    await home.set(OCCUPIED, "off")

    assert [service for _, service in home.calls] == [OFF]


async def test_a_plug_that_is_back_at_three(home: Home) -> None:
    await home.start()
    await home.at("19:00")
    await home.set(LAMP, "unavailable")
    await home.at("22:29")
    await home.passes(5)
    await home.at("03:00")
    assert home.calls == []

    await home.set(LAMP, "on")
    await home.step()

    assert home.lamp == "off"


async def test_a_switch_off_call_that_fails_is_made_again_a_minute_later(
    home: Home, expected_errors: list[str]
) -> None:
    expected_errors.append(r"(?s).*the plug does not answer.*")
    await home.start(only_the_look=True)
    await home.at("21:00")
    await home.set(LAMP, "on")
    home.fails = True
    await home.at("22:29")
    await home.step()
    assert home.lamp == "on"

    home.calls.clear()
    home.fails = False
    await home.step()

    assert home.calls == [("22:31", OFF)]
    assert home.lamp == "off"


# ---- the acceptance's scenarios ---------------------------------------------------------------


@pytest.mark.parametrize("state", ["unavailable", None])
async def test_without_holiday_and_presence_nothing_goes_on_and_a_lamp_goes_off(
    home: Home, dice: Dice, state: str | None
) -> None:
    dice.always = True
    await home.start(holiday=state, occupied=state)
    await home.at("19:00")
    await home.passes(10)
    assert home.calls == []

    await home.at("19:00")
    await home.set(LAMP, "on")
    await home.at("22:25")
    await home.passes(10)

    assert home.calls == [("22:30", OFF)]


@pytest.mark.parametrize("first", [HOLIDAY, OCCUPIED])
@pytest.mark.parametrize("dusk", [False, True])
async def test_an_arrival_in_the_warm_up_leaves_the_lamp_on_until_the_off_time(
    home: Home, dice: Dice, first: str, dusk: bool
) -> None:
    data = lamp_file(dusk={"off_at": "23:00"}) if dusk else lamp_file()
    await home.start(holiday="warmup", data=data)
    dice.yes = {"18:00"}
    await home.until("19:00")
    assert home.calls == [("18:00", ON)]
    home.calls.clear()

    changes = [(HOLIDAY, "off"), (OCCUPIED, "on")]
    for entity, state in sorted(changes, key=lambda change: change[0] != first):
        await home.set(entity, state)
    await home.passes(3)

    assert (home.calls, home.lamp) == ([], "on")
    await home.at("22:25")
    await home.passes(10)
    assert home.calls == [("22:30", OFF)]


async def test_an_ordinary_evening_at_home_leaves_a_lamp_switched_on_by_hand(home: Home) -> None:
    await home.start(holiday="off", occupied="on")
    await home.at("19:00")
    await home.set(LAMP, "on")

    await home.at("22:25")
    await home.passes(10)
    await home.at("05:55")
    await home.passes(10)

    assert (home.calls, home.lamp) == ([], "on")


@pytest.mark.parametrize(("holiday", "occupied"), [("unavailable", "unavailable"), ("off", "off")])
async def test_a_failure_or_an_unknown_phone_switches_off_once_at_the_off_time(
    home: Home, holiday: str, occupied: str
) -> None:
    await home.start(holiday=holiday, occupied=occupied)
    await home.at("19:00")
    await home.set(LAMP, "on")
    await home.at("22:25")
    await home.passes(10)
    assert home.calls == [("22:30", OFF)]

    await home.set(LAMP, "on")
    await home.passes(10)
    await home.at("05:55")
    await home.passes(10)

    assert (home.calls, home.lamp) == ([("22:30", OFF)], "on")


async def test_a_start_by_day_with_a_failure_switches_off_at_most_once(home: Home) -> None:
    await home.start(holiday="unavailable", occupied="unavailable")
    await home.set(LAMP, "on")
    await home.restart()
    await home.passes(10)
    assert [service for _, service in home.calls] == [OFF]

    await home.set(LAMP, "on")
    await home.passes(30)

    assert [service for _, service in home.calls] == [OFF]
    assert home.lamp == "on"


@pytest.mark.parametrize(("occupied", "off"), [("off", True), ("on", False)])
async def test_a_holiday_ended_from_afar(home: Home, occupied: str, off: bool) -> None:
    await home.start(occupied=occupied)
    await home.at("19:00")
    await home.set(LAMP, "on")

    await home.set(HOLIDAY, "off")
    await home.passes(2)

    assert home.lamp == ("off" if off else "on")


# ---- what it writes ---------------------------------------------------------------------------


async def test_a_quiet_minute_writes_nothing(home: Home, dice: Dice) -> None:
    await home.start()
    await home.at("14:00")
    bus = Bus(home.hass)

    for clock in ("15:00", "19:00", "23:30"):
        await home.at(clock)
        await home.passes(20)
    assert bus.written == []
    await home.at("19:00")
    await home.set(LAMP, "on")
    bus.written.clear()
    await home.passes(30)

    assert bus.written == []
    assert dice.thrown, "the dice were thrown"


@pytest.mark.parametrize("seed", range(10))
async def test_an_evening_writes_at_most_forty_state_rows(
    home: Home, dice: Dice, seed: int
) -> None:
    dice.rng = random.Random(seed)
    await home.start()
    assert home.hass.states.get(DICE)
    assert home.hass.states.get(END)
    await home.at("16:00")
    bus = Bus(home.hass)

    await home.until("23:59")

    rows = [event for event in bus.written if event.split()[-1] in (LAMP, DICE, END)]
    rows = [event for event in rows if event.startswith("state_changed")]
    assert home.calls, "the evening was not dark"
    assert len(rows) <= 40, rows


# ---- the dice over many evenings --------------------------------------------------------------


def draw(hass: HomeAssistant, entity: str, off_at: str) -> Callable[[datetime, bool], bool]:
    """The generated template of the dice, rendered for a time and the lamp's state."""
    data = lamp_file(entity=entity, lived_in={"off_at": off_at})
    [dice_automation, _] = automations(data, only_the_look=True)
    template = Template(dice_automation["conditions"][-1]["value_template"], hass)

    def thrown(now: datetime, on: bool) -> bool:
        result = template.async_render({"now": lambda: now, "is_state": lambda _entity, _state: on})
        assert isinstance(result, bool)
        return result

    return thrown


def evening(
    thrown: Callable[[datetime, bool], bool], minutes: int
) -> tuple[list[tuple[int, bool]], bool]:
    """The switches of one evening of ``minutes`` up to 22:30, each by the minutes left before
    it, and whether the lamp is on at the end."""
    end = datetime(2031, 1, 10, 22, 30, tzinfo=dt_util.UTC)
    on = False
    switches = []
    for left in range(minutes, 0, -1):
        if thrown(end - timedelta(minutes=left), on):
            on = not on
            switches.append((left, on))
    return switches, on


def percentiles(values: list[int]) -> tuple[int, int]:
    ordered = sorted(values)
    return ordered[len(ordered) // 10], ordered[len(ordered) * 9 // 10]


async def test_the_dice_over_three_hundred_evenings(hass: HomeAssistant) -> None:
    rng = random.Random(80)
    with patch(RANDOM, SimpleNamespace(choice=rng.choice)):
        first_lamp = draw(hass, "switch.one", "22:30")
        second_lamp = draw(hass, "switch.two", "22:30")
        firsts, lasts = [], []
        either = shared = 0
        for _ in range(300):
            one, one_on = evening(first_lamp, 300)
            two, two_on = evening(second_lamp, 300)
            assert not one_on
            assert not two_on
            assert not [left for left, on in one + two if on and left <= 40]
            firsts.append(one[0][0])
            lasts.append(one[-1][0])
            minutes = [{left for left, _ in switches} for switches in (one, two)]
            either += len(minutes[0] | minutes[1])
            shared += len(minutes[0] & minutes[1])
        for switches in (firsts, lasts):
            low, high = percentiles(switches)
            assert high - low > 20
        assert shared <= either * 0.05

        assert not [1 for _ in range(300) if evening(first_lamp, 40)[0]], "40 minutes stay dark"
        assert [1 for _ in range(300) if evening(first_lamp, 60)[0]]


@pytest.mark.parametrize(("restored", "state"), [([], "off"), ([State(PAUSE, "on")], "on")])
async def test_the_pause_is_off_the_first_time_and_outlives_a_restart(
    home: Home, restored: list[State], state: str
) -> None:
    mock_restore_cache(home.hass, restored)
    await home.start()

    assert home.hass.states.get(PAUSE).state == state  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("language", "line"),
    [
        ("English", "- Desk \\& Co: from 30 minutes before sunset, off by 22:30 at the latest"),
        ("Deutsch", "- Desk \\& Co: ab 30 Minuten vor Sonnenuntergang, spätestens um 22:30 aus"),
    ],
)
async def test_the_dashboards_line_is_in_the_language_of_the_messages(
    hass: HomeAssistant, language: str, line: str
) -> None:
    lived_in = {"off_at": OFF_AT, "minutes_from_sunset": -30}
    parsed = lamps.parse(lamp_file(name="Desk & Co", lived_in=lived_in), lamps.heating_of(HEATING))
    [card, *_] = render_dashboard._lived_in_cards(parsed)
    hass.states.async_set("input_select.cave_message_language", language)

    shown = Template(card["content"], hass).async_render()

    assert line in shown.replace(":\n  ", ": ")  # one list item in Markdown
