"""The evening of an empty home (``heat_while_away``, concept section 5.3): the hours themselves,
the file's key, and the rooms through Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant

from custom_components.cave_heating.const import STORAGE_KEY, STORAGE_VERSION
from custom_components.cave_heating.preheat import Basis, RoomPreheat, RoomSetup
from custom_components.cave_heating.schema import ConfigError, parse
from custom_components.cave_heating.while_away import keeps_schedule, next_change
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.preheat_helpers import Learnt, learnt_state

BERLIN = ZoneInfo("Europe/Berlin")
EVENING = (17 * 60, 22 * 60)
SEC = timedelta(seconds=1)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
LIVING = "climate.cave_living_room"
STUDY = "climate.cave_study"
MODE = "select.cave_home_mode"
AIR = "sensor.living_air"
OCCUPIED = "binary_sensor.cave_home_occupied"


def local(day: int, hour: int, minute: int = 0, *, month: int = 1) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=BERLIN).astimezone(UTC)


# --- The hours ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "keeps"),
    [
        (local(12, 16, 59), False),
        (local(12, 17), True),
        (local(12, 21, 59), True),
        (local(12, 22), False),
        (local(13, 3), False),
    ],
)
def test_the_schedule_is_kept_in_the_hours_and_not_beside_them(now: datetime, keeps: bool) -> None:
    assert keeps_schedule(EVENING, local(12, 14), now, BERLIN) is keeps


@pytest.mark.parametrize(
    ("since", "keeps"),
    [
        (local(12, 18), True),  # left within the hours
        (local(11, 21, 50), True),  # a night away
        (local(11, 17, 1), True),
        (local(11, 17), False),  # 24 hours: a journey
        (local(9, 12), False),
        (None, False),
    ],
)
def test_a_journey_is_not_heated_evening_after_evening(since: datetime | None, keeps: bool) -> None:
    assert keeps_schedule(EVENING, since, local(12, 19), BERLIN) is keeps


def test_without_the_key_nothing_is_kept_and_nothing_is_waited_for() -> None:
    assert keeps_schedule(None, local(12, 14), local(12, 19), BERLIN) is False
    assert next_change(None, local(12, 19), BERLIN) is None


@pytest.mark.parametrize(
    ("now", "moment"),
    [
        (local(12, 12), local(12, 17)),
        (local(12, 17), local(12, 22)),
        (local(12, 22), local(13, 17)),
        (local(27, 23, month=3), local(28, 17, month=3)),  # the night the clocks go forward
        (local(30, 23, month=10), local(31, 17, month=10)),  # and back
    ],
)
def test_the_next_change_is_a_local_time_of_day(now: datetime, moment: datetime) -> None:
    assert next_change(EVENING, now, BERLIN) == moment


def test_hours_may_last_until_midnight() -> None:
    late = (17 * 60, 24 * 60)
    assert keeps_schedule(late, local(12, 14), local(12, 23, 59), BERLIN) is True
    assert keeps_schedule(late, local(12, 14), local(13, 0), BERLIN) is False
    assert next_change(late, local(12, 18), BERLIN) == local(13, 0)


# --- The key ------------------------------------------------------------------------------------


def test_the_key_is_read_and_optional() -> None:
    with_key = config(presence=["person.max"], heat_while_away="17:00-22:00")
    assert parse(with_key).heat_while_away == EVENING
    assert parse(config(presence=["person.max"])).heat_while_away is None


@pytest.mark.parametrize("value", ["22:00-17:00", "17:00", "17-22", "", 17, ["17:00-22:00"], True])
def test_what_is_no_hours_is_refused_with_an_example(value: object) -> None:
    with pytest.raises(ConfigError, match=r'heat_while_away.*such as "17:00-22:00"'):
        parse(config(presence=["person.max"], heat_while_away=value))


def test_it_needs_presence() -> None:
    with pytest.raises(ConfigError, match=r"heat_while_away.*needs presence"):
        parse(config(heat_while_away="17:00-22:00"))


# --- The rooms ----------------------------------------------------------------------------------


def shown(home: FakeHome, climate: str = LIVING) -> tuple[float, str, str]:
    attributes = home.state(climate).attributes
    return attributes["temperature"], attributes["preset_mode"], attributes["reason"]


async def start(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    study: dict[str, Any] | None = None,
    **fields: Any,
) -> tuple[FakeThermostat, dict[str, Any]]:
    """Noon in Berlin on a winter day, somebody home, both rooms on their schedule. The living
    room's thermostat and the file."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(local(12, 12))
    living = await home.thermostat("climate.wohnzimmer", target=21.0)
    await home.thermostat("climate.arbeitszimmer", target=21.0)
    home.set("schedule.living", "on")
    home.set("person.max", "home")
    data = config(
        room("living_room", "climate.wohnzimmer", schedule="schedule.living"),
        room("study", "climate.arbeitszimmer", schedule="schedule.living", **(study or {})),
        presence=["person.max"],
        away_delay="00:30:00",
        **{"heat_while_away": "17:00-22:00", **fields},
    )
    await home.start(data)
    return living, data


async def until(home: FakeHome, freezer: FrozenDateTimeFactory, moment: datetime) -> None:
    await home.advance(freezer, moment - datetime.now(UTC))


async def leave(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    home.set("person.max", "not_home")
    await home.advance(freezer, 30 * MIN + SEC)
    assert home.state(OCCUPIED).state == "off"
    assert shown(home) == (16.0, "away", "away")


async def test_an_empty_home_is_warm_in_the_evening_and_set_back_again_after_it(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    living, _ = await start(hass, home, freezer)
    await leave(home, freezer)
    await until(home, freezer, local(12, 16, 59))
    assert shown(home) == (16.0, "away", "away")
    # By the timer alone: nothing else happens at 17:00.
    await until(home, freezer, local(12, 17) + 5 * SEC)
    assert shown(home) == (21.0, "comfort", "comfort")
    assert living.commands[-1] == ("set_temperature", {"temperature": 21.0})
    assert home.state(OCCUPIED).state == "off"  # nothing else takes the home for occupied
    home.set("schedule.living", "off")
    await home.advance(freezer, 3 * SEC)
    assert shown(home)[1:] == ("eco", "eco")  # the schedule, not comfort whatever it says
    home.set("schedule.living", "on")
    await until(home, freezer, local(12, 22) + 5 * SEC)
    assert shown(home) == (16.0, "away", "away")
    # The next evening the absence is longer than a day at 17:00.
    await until(home, freezer, local(13, 19))
    assert shown(home) == (16.0, "away", "away")


async def test_without_the_key_the_evening_is_as_before(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await start(hass, home, freezer, heat_while_away=None)
    await leave(home, freezer)
    await until(home, freezer, local(12, 19))
    assert shown(home) == (16.0, "away", "away")


async def test_leaving_now_stays_away_in_the_evening(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await start(hass, home, freezer)
    await leave(home, freezer)
    await hass.services.async_call(
        "select", "select_option", {"entity_id": MODE, "option": "away"}, blocking=True
    )
    await until(home, freezer, local(12, 19))
    assert shown(home) == (16.0, "away", "away")


async def test_a_holiday_comes_first(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await start(hass, home, freezer, holiday={})
    for which, moment in (("start", local(12, 13)), ("end", local(20, 12))):
        await hass.services.async_call(
            "datetime",
            "set_value",
            {"entity_id": f"datetime.cave_holiday_{which}", "datetime": moment.isoformat()},
            blocking=True,
        )
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cave_holiday"}, blocking=True
    )
    home.set("person.max", "not_home")
    await until(home, freezer, local(12, 19))
    assert shown(home)[1:] == ("away", "holiday")


async def test_an_override_set_from_afar_in_the_evening_waits_for_somebody_at_home(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await start(hass, home, freezer)
    await leave(home, freezer)
    await until(home, freezer, local(12, 18))
    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": LIVING, "temperature": 23}, blocking=True
    )
    home.set("schedule.living", "off")
    await home.advance(freezer, 3 * SEC)
    assert shown(home) == (23.0, "none", "override")


async def test_a_room_the_guest_does_not_use_is_warm_in_its_evening_too(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """G12: such a room follows its residents, while guest mode keeps the home as it is."""
    home.set("input_boolean.guest", "on")
    await start(
        hass,
        home,
        freezer,
        study={"guest_mode": False},
        guest_mode={"entity": "input_boolean.guest"},
    )
    home.set("person.max", "not_home")
    await home.advance(freezer, HOUR)
    assert shown(home) == (21.0, "comfort", "comfort")
    assert shown(home, STUDY) == (16.0, "away", "away")
    await until(home, freezer, local(12, 17) + 5 * SEC)
    assert shown(home, STUDY) == (21.0, "comfort", "comfort")
    await until(home, freezer, local(12, 22) + 5 * SEC)
    assert shown(home, STUDY) == (16.0, "away", "away")


async def test_a_restart_in_the_evening_keeps_the_rooms_warm(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    _, data = await start(hass, home, freezer)
    await leave(home, freezer)
    await until(home, freezer, local(12, 19))
    await home.reload(data)
    await home.advance(freezer, 5 * SEC)
    assert home.state(OCCUPIED).state == "off"
    assert shown(home) == (21.0, "comfort", "comfort")


# --- The pre-heat -------------------------------------------------------------------------------


async def start_learnt(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    **fields: Any,
) -> RoomPreheat:
    """Noon, somebody home, and a living room at 17.5 °C whose pre-heat has learnt 40 minutes per
    kelvin: what the pre-heat keeps of it."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(local(12, 12))
    setup = RoomSetup("Living Room", Basis.ROOM_SENSOR, True, (AIR, "climate.wohnzimmer"))
    learnt = learnt_state({"living_room": Learnt(setup, [40.0] * 8)}, local(12, 12), BERLIN)
    hass_storage[STORAGE_KEY] = {
        "version": STORAGE_VERSION,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"preheat": learnt},
    }
    await home.thermostat("climate.wohnzimmer", target=21.0)
    measured(home, 17.5)
    home.set("person.max", "home")
    await home.start(
        config(
            room(
                "living_room",
                "climate.wohnzimmer",
                schedule="schedule.living",
                temperature_sensor=AIR,
            ),
            presence=["person.max"],
            away_delay="00:30:00",
            preheat={},
            **{"heat_while_away": "17:00-22:00", **fields},
        )
    )
    preheat = home.runtime().preheat
    assert preheat is not None
    return preheat.rooms["living_room"]


def measured(home: FakeHome, value: float) -> None:
    home.set(AIR, str(value), device_class="temperature", unit_of_measurement="°C")


async def hours_pass(
    home: FakeHome, freezer: FrozenDateTimeFactory, moment: datetime, value: float
) -> None:
    """Until ``moment``, with a reading of the room every 10 minutes."""
    while datetime.now(UTC) < moment:
        measured(home, value)
        await home.advance(freezer, min(10 * MIN, moment - datetime.now(UTC)))


async def test_the_warm_up_of_an_empty_home_is_no_settled_comfort(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """P4: the schedule has been on since the morning, but the room is warming up from the
    setback. Counted as a shortfall, some such evenings made the pre-heat doubtful."""
    home.set("schedule.living", "on")
    learnt = await start_learnt(hass, home, freezer, hass_storage)
    home.set("person.max", "not_home")
    await hours_pass(home, freezer, local(12, 20), 18.5)
    assert shown(home) == (21.0, "comfort", "comfort")
    assert learnt.day_hist == {}
    # Somebody comes home: the 2 hours begin with the arrival, not with the schedule.
    home.set("person.max", "home")
    await hours_pass(home, freezer, local(12, 21, 50), 19.0)
    assert learnt.day_hist == {}
    await hours_pass(home, freezer, local(12, 23), 20.5)
    assert set(learnt.day_hist) == {5}
    assert sum(learnt.day_hist.values()) == pytest.approx(3600, abs=60)


async def test_a_pre_heat_starts_in_the_hours_and_not_before_them(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """P3: due from 16:00 on, held back by the empty home until 17:00."""
    home.set("schedule.living", "off", next_event=local(12, 18))
    await start_learnt(hass, home, freezer, hass_storage)
    home.set("person.max", "not_home")
    await hours_pass(home, freezer, local(12, 16, 59), 17.5)
    assert shown(home) == (16.0, "away", "away")
    await hours_pass(home, freezer, local(12, 17, 1), 17.5)
    assert shown(home) == (21.0, "comfort", "preheat")
