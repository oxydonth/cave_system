"""On our way in Home Assistant (work package 109, rules Z1 to Z9 of concept section 5.21): one
press warms every room that follows away to its own comfort temperature, until somebody is home or
for six hours. The controller with fake thermostats, two phones and the dashboard's holiday; every
date is synthetic, in 2030, in Europe/Berlin.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_heating import clock_watch
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tests.cave_heating.test_holiday_ha import CALENDAR, add_calendar, event

MIN, HOUR = timedelta(minutes=1), timedelta(hours=1)
ZONE = ZoneInfo("Europe/Berlin")
T0 = datetime(2030, 1, 8, 12, 0, tzinfo=ZONE)
START = datetime(2030, 1, 9, 12, 0, tzinfo=ZONE)
END = datetime(2030, 1, 20, 15, 0, tzinfo=ZONE)
WARMUP_FROM = END - 7 * HOUR
PHONE, PHONE_2 = "device_tracker.phone_a", "device_tracker.phone_b"
GUEST = "input_boolean.guest_mode"
WAY = "switch.cave_on_our_way"
MODE = "select.cave_home_mode"
OCCUPIED = "binary_sensor.cave_home_occupied"
HOLIDAY, HOLIDAY_SWITCH = "sensor.cave_holiday", "switch.cave_holiday"
# Each room's comfort temperature. The guest room keeps its schedule, which is off throughout.
COMFORT = {"living_room": 21.0, "bedroom": 18.0}
GUEST_ECO = 15.5
AWAY, ON_HOLIDAY = 16.0, 8.0
WARM = ({"warmup"}, COMFORT)
SET_BACK = ({"away"}, dict.fromkeys(COMFORT, AWAY))
HOLIDAY_ROW = ({"holiday"}, dict.fromkeys(COMFORT, ON_HOLIDAY))
SCHEDULE = ({"eco"}, dict.fromkeys(COMFORT, 17.5))


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(T0)


def trv(room_id: str) -> str:
    return f"climate.{room_id}_trv"


def heating(*, rooms: dict[str, dict[str, Any]] | None = None, **fields: Any) -> dict[str, Any]:
    more = rooms or {}
    blocks: dict[str, Any] = {"presence": [PHONE, PHONE_2], "holiday": {}} | fields
    return config(
        *[
            room(
                room_id,
                trv(room_id),
                comfort_temperature=comfort,
                schedule=f"schedule.{room_id}",
                **more.get(room_id, {}),
            )
            for room_id, comfort in COMFORT.items()
        ],
        room(
            "guest_room",
            trv("guest_room"),
            follows_away=False,
            schedule="schedule.guest_room",
            eco_temperature=GUEST_ECO,
        ),
        timing={"debounce": 0},
        **{key: value for key, value in blocks.items() if value is not None},
    )


class Flat:
    """The home, its thermostats, and every message it sent."""

    def __init__(self, hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
        self.hass, self.home, self.freezer = hass, home, freezer
        self.thermostats: dict[str, FakeThermostat] = {}
        self.told: list[str] = []

        async def notify(call: ServiceCall) -> None:
            self.told.append(call.data["message"])

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("script", "cave_notify_clear", notify)

    async def start(self, cfg: dict[str, Any] | None = None, phones: str = "home") -> None:
        for phone in (PHONE, PHONE_2):
            self.home.set(phone, phones)
        for room_id in (*COMFORT, "guest_room"):
            self.home.set(f"schedule.{room_id}", "off")
            self.thermostats[room_id] = await self.home.thermostat(
                trv(room_id), target=17.5, current=15.0
            )
        await self.home.start(heating() if cfg is None else cfg)

    async def call(self, domain: str, service: str, entity: str, **data: Any) -> None:
        await self.hass.services.async_call(
            domain, service, {"entity_id": entity, **data}, blocking=True
        )
        await self.home.settle()

    async def press(self) -> None:
        await self.call("switch", "turn_on", WAY)

    async def take_back(self) -> None:
        await self.call("switch", "turn_off", WAY)

    async def mode(self, option: str) -> None:
        await self.call("select", "select_option", MODE, option=option)

    async def phones(self, state: str, *which: str) -> None:
        for phone in which or (PHONE, PHONE_2):
            self.home.set(phone, state)
        await self.home.settle()

    async def pass_time(self, delta: timedelta) -> None:
        await self.home.advance(self.freezer, delta)

    async def until(self, moment: datetime) -> None:
        await self.pass_time(moment - dt_util.utcnow())

    async def set_holiday(self, start: datetime = START, end: datetime = END) -> None:
        for which, value in (("start", start), ("end", end)):
            await self.call(
                "datetime",
                "set_value",
                f"datetime.cave_holiday_{which}",
                datetime=value.isoformat(),
            )
        await self.call("switch", "turn_on", HOLIDAY_SWITCH)

    async def leave(self) -> None:
        """Both phones go, and the away delay passes."""
        await self.phones("not_home")
        await self.pass_time(31 * MIN)

    async def on_holiday(self) -> None:
        """Days into the holiday, and days before its end."""
        await self.leave()
        await self.set_holiday()
        await self.until(START + timedelta(days=3))
        assert self.rooms() == HOLIDAY_ROW

    async def restart(self) -> None:
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        assert await self.hass.config_entries.async_unload(entry.entry_id)
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.home.settle()

    def state(self, entity: str) -> str:
        return str(self.home.state(entity).state)

    def on(self) -> bool:
        return self.state(WAY) == "on"

    def rooms(self) -> tuple[set[str], dict[str, float]]:
        """The reasons of the two rooms that follow away, and what their thermostats have."""
        reasons = {
            str(self.home.state(f"climate.cave_{room_id}").attributes["reason"])
            for room_id in COMFORT
        }
        return reasons, {room_id: self.target(room_id) for room_id in COMFORT}

    def target(self, room_id: str) -> float:
        return float(self.home.state(trv(room_id)).attributes["temperature"])

    def sent(self, room_id: str) -> list[float]:
        return [
            data["temperature"]
            for name, data in self.thermostats[room_id].commands
            if name == "set_temperature"
        ]


@pytest.fixture
def flat(hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory) -> Flat:
    return Flat(hass, home, freezer)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The state file's delayed write may still wait at the end."""
    return True


async def set_back(flat: Flat, how: str) -> None:
    """The home as it is set back in one of its three ways."""
    if how == "presence":
        await flat.leave()
    elif how == "mode":
        await flat.mode("away")
        await flat.leave()
    else:
        await flat.on_holiday()


WAYS = {"presence": SET_BACK, "mode": SET_BACK, "holiday": HOLIDAY_ROW}


# --- Z1, Z3 and Z5: the press and the arrival ----------------------------------------------------


@pytest.mark.parametrize("how", WAYS)
async def test_a_press_warms_every_room_to_its_own_comfort_and_the_arrival_ends_it(
    flat: Flat, how: str
) -> None:
    """At once, also days before a holiday's end. None is sent more than its comfort temperature,
    and the guest room, which does not follow away, nothing at all. One phone home is enough."""
    await flat.start()
    await set_back(flat, how)
    assert (flat.rooms(), flat.on()) == (WAYS[how], False)
    for thermostat in flat.thermostats.values():
        thermostat.commands.clear()

    await flat.press()
    assert (flat.rooms(), flat.on()) == (WARM, True)
    until = dt_util.parse_datetime(flat.home.state(WAY).attributes["until"])
    assert until == dt_util.utcnow() + 6 * HOUR
    await flat.pass_time(5 * HOUR)
    assert flat.rooms() == WARM

    await flat.phones("home", PHONE)
    assert (flat.rooms(), flat.on()) == (SCHEDULE, False)
    assert flat.home.state(WAY).attributes["until"] is None
    assert (flat.state(MODE), flat.state(HOLIDAY), flat.state(HOLIDAY_SWITCH)) == (
        "auto",
        "off",
        "off",
    )
    for room_id, comfort in COMFORT.items():
        assert flat.sent(room_id) == [comfort, 17.5], room_id
    assert flat.sent("guest_room") == []

    # It is over for good: gone again, the home is set back as on any day.
    await flat.leave()
    assert flat.rooms() == SET_BACK


@pytest.mark.parametrize("how", WAYS)
async def test_nobody_comes_and_after_six_hours_everything_is_as_before(
    flat: Flat, how: str
) -> None:
    await flat.start()
    await set_back(flat, how)
    before = flat.state(MODE), flat.home.state(HOLIDAY).attributes, flat.state(HOLIDAY_SWITCH)
    await flat.press()
    await flat.pass_time(6 * HOUR - MIN)
    assert flat.rooms() == WARM
    await flat.pass_time(MIN)
    assert (flat.rooms(), flat.on()) == (WAYS[how], False)
    assert before == (
        flat.state(MODE),
        flat.home.state(HOLIDAY).attributes,
        flat.state(HOLIDAY_SWITCH),
    )
    await flat.pass_time(20 * HOUR)
    assert flat.rooms() == WAYS[how]

    if how == "holiday":  # its own warm-up begins when it would have, and is told as ever
        await flat.until(WARMUP_FROM - MIN)
        assert (flat.rooms(), flat.told) == (HOLIDAY_ROW, [])
        await flat.until(WARMUP_FROM)
        assert (flat.rooms(), flat.told) == (WARM, ["The warm-up has begun."])


@pytest.mark.parametrize("how", WAYS)
async def test_nothing_says_that_somebody_is_home_and_nothing_is_sent(flat: Flat, how: str) -> None:
    """Z4 and Z9: what the lamps, the camera, the cooling, the TV and the reminders read does not
    change while it runs, at its beginning or at its end."""
    await flat.start(heating(leaving_note={}))
    flat.home.set("binary_sensor.window", "off")
    await set_back(flat, how)
    seen: list[tuple[str, str]] = []
    watched = (MODE, OCCUPIED, HOLIDAY, HOLIDAY_SWITCH)

    @callback
    def changed(event: Any) -> None:
        if event.data["entity_id"] in watched:
            seen.append((event.data["entity_id"], event.data["new_state"].state))

    flat.hass.bus.async_listen("state_changed", changed)
    flat.told.clear()
    await flat.press()
    await flat.pass_time(7 * HOUR)
    assert (seen, flat.told) == ([], [])
    assert flat.state(OCCUPIED) == "off"


async def test_a_press_twice_changes_nothing(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "presence")
    await flat.press()
    await flat.pass_time(5 * HOUR)
    await flat.press()
    assert flat.rooms() == WARM
    await flat.pass_time(HOUR)
    assert (flat.rooms(), flat.on()) == (SET_BACK, False)
    await flat.press()
    assert (flat.rooms(), flat.on()) == (WARM, True)


# --- Z5: what is no arrival, and which holiday ends ----------------------------------------------


@pytest.mark.parametrize("how", ["mode", "holiday"])
async def test_a_phone_at_home_at_the_press_is_no_arrival(flat: Flat, how: str) -> None:
    """Somebody waters the plants while the others are on their way: the rooms warm, and the
    holiday or the mode goes on when that phone leaves. The next one to come is the arrival."""
    await flat.start()
    await set_back(flat, how)
    await flat.phones("home", PHONE_2)
    assert flat.rooms() == WAYS[how]
    await flat.press()
    assert flat.rooms() == WARM
    await flat.pass_time(HOUR)
    await flat.phones("not_home", PHONE_2)
    await flat.pass_time(HOUR)
    assert (flat.rooms(), flat.state(MODE)) == (WARM, "away" if how == "mode" else "auto")
    assert flat.state(HOLIDAY) == ("off" if how == "mode" else "holiday")
    await flat.phones("home", PHONE)
    assert flat.rooms() == SCHEDULE
    assert (flat.state(MODE), flat.state(HOLIDAY)) == ("auto", "off")


@pytest.mark.parametrize("how", ["mode", "holiday"])
async def test_a_phone_left_at_home_does_not_end_it_as_an_arrival_after_six_hours(
    flat: Flat, how: str
) -> None:
    """Z6: nobody came, so an empty home with a telephone in it is not heated any longer."""
    await flat.start()
    await set_back(flat, how)
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.pass_time(6 * HOUR)
    assert (flat.rooms(), flat.on()) == (WAYS[how], False)
    assert flat.state(MODE) == ("away" if how == "mode" else "auto")
    assert flat.state(HOLIDAY) == ("off" if how == "mode" else "holiday")


@pytest.mark.parametrize("how", ["mode", "holiday"])
async def test_somebody_who_comes_while_a_phone_is_at_home_is_the_arrival(
    flat: Flat, how: str
) -> None:
    await flat.start()
    await set_back(flat, how)
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.pass_time(HOUR)
    await flat.phones("home", PHONE)
    assert (flat.rooms(), flat.on()) == (SCHEDULE, False)
    assert (flat.state(MODE), flat.state(HOLIDAY)) == ("auto", "off")


OUTAGE = 31 * MIN  # longer than ``presence_unavailable_grace``


@pytest.mark.parametrize("back", ["not_home", "home"])
@pytest.mark.parametrize("lost", ["while it runs", "before the press", "at a restart"])
@pytest.mark.parametrize("how", ["mode", "holiday"])
async def test_a_tracker_that_is_lost_ends_no_holiday(
    flat: Flat, how: str, lost: str, back: str
) -> None:
    """Lost for longer than its grace time a tracker counts as home (section 5.4), and nobody is
    read as home. Neither is a departure: a phone that was home all along and is read again as
    home has not come home, and nor has one that is still away."""
    await flat.start()
    await set_back(flat, how)
    await flat.phones(back, PHONE_2)
    if lost == "before the press":
        await flat.phones("unavailable")
        await flat.pass_time(OUTAGE)
        await flat.press()
    else:
        await flat.press()
        await flat.pass_time(HOUR)
        await flat.phones("unavailable")
        if lost == "at a restart":
            await flat.restart()
        await flat.pass_time(OUTAGE)
    assert flat.state(OCCUPIED) == "on"
    assert (flat.rooms(), flat.on()) == (WARM, True)

    await flat.phones("not_home", PHONE)
    await flat.phones(back, PHONE_2)
    await flat.pass_time(HOUR)
    assert (flat.rooms(), flat.on()) == (WARM, True)
    assert flat.state(MODE) == ("away" if how == "mode" else "auto")
    assert flat.state(HOLIDAY) == ("off" if how == "mode" else "holiday")
    await flat.phones("home", PHONE)
    assert (flat.rooms(), flat.state(MODE), flat.state(HOLIDAY)) == (SCHEDULE, "auto", "off")


AWAY_DELAY = 30 * MIN  # the default ``away_delay``


@pytest.mark.parametrize("since", ["the press", "an outage", "a first reading"])
@pytest.mark.parametrize(("gone", "arrives"), [(AWAY_DELAY - MIN, False), (AWAY_DELAY, True)])
async def test_a_phone_that_was_at_home_arrives_only_after_the_away_delay(
    flat: Flat, since: str, gone: timedelta, arrives: bool
) -> None:
    """A telephone left at home drops off the Wi-Fi while it sleeps. One that had gone before the
    press arrives at its first "home"; this one only after an absence that would count as one."""
    phone = PHONE_2
    await flat.start()
    await set_back(flat, "holiday")
    if since == "a first reading":
        phone = "device_tracker.phone_c"
        await flat.home.reload(heating(presence=[PHONE, PHONE_2, phone]))
    else:
        await flat.phones("home", phone)
    if since == "an outage":
        await flat.phones("unavailable", phone)
    await flat.press()
    await flat.pass_time(HOUR)
    if since == "a first reading":
        await flat.phones("home", phone)
        assert flat.on()

    await flat.phones("not_home", phone)
    await flat.pass_time(gone)
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (WARM, True, "holiday")
    await flat.phones("home", phone)
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (
        (SCHEDULE, False, "off") if arrives else (WARM, True, "holiday")
    )


async def test_several_short_drops_do_not_add_up(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    for _ in range(4):
        await flat.phones("not_home", PHONE_2)
        await flat.pass_time(20 * MIN)
        await flat.phones("home", PHONE_2)
        await flat.pass_time(MIN)
    assert (flat.on(), flat.state(HOLIDAY)) == (True, "holiday")


async def test_the_away_delay_of_the_file_is_the_measure(flat: Flat) -> None:
    await flat.start(heating(away_delay="00:10:00"))
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.phones("not_home", PHONE_2)
    await flat.pass_time(11 * MIN)
    await flat.phones("home", PHONE_2)
    assert (flat.on(), flat.state(HOLIDAY)) == (False, "off")


@pytest.mark.parametrize(
    ("before", "after", "arrives"), [(10, 0, False), (10, 15, False), (10, 20, True), (30, 0, True)]
)
async def test_an_outage_does_not_lengthen_an_absence(
    flat: Flat, before: int, after: int, arrives: bool
) -> None:
    """Read as gone, then not read for two hours, then read as gone for ``after``, then home: only
    what was read as gone counts."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.phones("not_home", PHONE_2)
    await flat.pass_time(before * MIN)
    await flat.phones("unavailable", PHONE_2)
    await flat.pass_time(2 * HOUR)
    if after:
        await flat.phones("not_home", PHONE_2)
        await flat.pass_time(after * MIN)
    await flat.phones("home", PHONE_2)
    assert (flat.on(), flat.state(HOLIDAY)) == ((False, "off") if arrives else (True, "holiday"))


@pytest.mark.parametrize(
    ("before", "after", "arrives"), [(20, 0, False), (20, 20, False), (20, 30, True), (30, 0, True)]
)
async def test_a_restart_does_not_lengthen_an_absence(
    flat: Flat, before: int, after: int, arrives: bool
) -> None:
    """Home Assistant is stopped for an hour in the drop. One that was shorter by then is counted
    anew from the first reading after it, and one that had been long enough stays so."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.phones("not_home", PHONE_2)
    await flat.pass_time(before * MIN)
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    flat.freezer.tick(HOUR)
    if not after:
        flat.home.set(PHONE_2, "home")
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    if after:
        await flat.pass_time(after * MIN)
        await flat.phones("home", PHONE_2)
    assert (flat.on(), flat.state(HOLIDAY)) == ((False, "off") if arrives else (True, "holiday"))


async def test_who_was_away_at_the_press_arrives_at_once_beside_a_phone_that_drops(
    flat: Flat,
) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.phones("not_home", PHONE_2)
    await flat.pass_time(5 * MIN)
    await flat.phones("home", PHONE_2)
    assert flat.on()
    await flat.phones("not_home", PHONE_2)
    await flat.pass_time(5 * MIN)
    await flat.phones("home", PHONE)
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (SCHEDULE, False, "off")


async def test_somebody_who_comes_during_an_outage_is_seen_after_it(flat: Flat) -> None:
    """Read as away before it, and as home after it."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.press()
    await flat.phones("unavailable")
    await flat.pass_time(HOUR)
    await flat.phones("home", PHONE)
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (SCHEDULE, False, "off")


@pytest.mark.parametrize("hours", [4, 1], ids=["later", "before the first is over"])
async def test_the_arrival_ends_only_the_holiday_of_the_press(flat: Flat, hours: int) -> None:
    """The first holiday is over two hours after its end; the calendar's begins while it runs."""
    second = END + hours * HOUR
    await add_calendar(flat.hass, event(second, second + timedelta(days=5)))
    await flat.start(heating(holiday={"calendar": CALENDAR, "title": "holiday"}))
    await set_back(flat, "holiday")
    await flat.until(END - HOUR)
    await flat.press()
    await flat.until(END + 4 * HOUR + 30 * MIN)
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (WARM, True, "holiday")
    await flat.phones("home")
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (HOLIDAY_ROW, False, "holiday")


def day(number: int) -> datetime:
    """Midnight of a day in January, where one all-day event ends and the next begins."""
    return datetime(2030, 1, number, tzinfo=ZONE)


@pytest.mark.parametrize("change", ["none", "the end moves", "restarts"])
@pytest.mark.parametrize(
    "bounds", [(9, 13, 20), (9, 12, 13, 20), (9, 10, 11, 12, 13, 14, 15)], ids=len
)
async def test_the_arrival_ends_a_holiday_of_several_events_of_which_the_first_are_over(
    flat: Flat, bounds: tuple[int, ...], change: str
) -> None:
    """The calendar is read from two hours ago on, so the holiday seems to begin at a later event
    from then on, after the press. It is known by its end, also when that is moved meanwhile."""
    events = [event(day(a), day(b)) for a, b in pairwise(bounds)]
    calendar = await add_calendar(flat.hass, *events)
    await flat.start(heating(holiday={"calendar": CALENDAR, "title": "holiday"}))
    await flat.leave()
    await flat.until(day(12) + 22 * HOUR)
    assert flat.rooms() == HOLIDAY_ROW
    await flat.press()
    if change == "the end moves":
        await flat.pass_time(HOUR)
        calendar.change(*events, event(day(bounds[-1]), day(bounds[-1] + 2)))
        await flat.home.settle()
    for _ in range(3):
        await flat.pass_time(90 * MIN)
        if change == "restarts":
            await flat.restart()
    begins = dt_util.parse_datetime(flat.home.state(HOLIDAY).attributes["start"])
    assert begins is not None
    assert begins == day(13), "the test's own premise"
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (WARM, True, "holiday")

    await flat.phones("home")
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (SCHEDULE, False, "off")


async def test_the_arrival_ends_the_calendars_holiday_under_the_dashboards(flat: Flat) -> None:
    """Both were in effect at the press (H5)."""
    await add_calendar(flat.hass, event(day(9), day(25)))
    await flat.start(heating(holiday={"calendar": CALENDAR, "title": "holiday"}))
    await set_back(flat, "holiday")
    await flat.press()
    await flat.phones("home")
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (SCHEDULE, False, "off")


async def test_the_arrival_ends_the_holiday_whose_end_was_moved_meanwhile(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    await flat.press()
    await flat.set_holiday(end=END + timedelta(days=2))
    await flat.pass_time(HOUR)
    await flat.phones("home")
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (SCHEDULE, False, "off")


async def test_a_holiday_that_begins_after_the_press_goes_on_after_the_arrival(flat: Flat) -> None:
    """Out on the day the holiday begins, and back once more for the bags."""
    await flat.start()
    await flat.set_holiday()
    await flat.leave()
    await flat.until(START - HOUR)
    await flat.press()
    await flat.pass_time(2 * HOUR)
    assert (flat.rooms(), flat.state(HOLIDAY)) == (WARM, "holiday")
    await flat.phones("home")
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (HOLIDAY_ROW, False, "holiday")


async def test_in_the_warmup_it_keeps_the_rooms_warm_for_a_late_return(flat: Flat) -> None:
    """The holiday's own warm-up is over two hours after the end; somebody late presses once."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.until(END + HOUR)
    assert (flat.rooms(), flat.state(HOLIDAY)) == (WARM, "warmup")
    await flat.press()
    await flat.pass_time(5 * HOUR)
    assert (flat.rooms(), flat.state(HOLIDAY)) == (WARM, "off")
    await flat.pass_time(HOUR)
    assert flat.rooms() == SET_BACK


async def test_the_holidays_warmup_begins_and_ends_with_the_arrival_as_ever(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    await flat.until(WARMUP_FROM - HOUR)
    await flat.press()
    await flat.pass_time(2 * HOUR)
    assert (flat.rooms(), flat.state(HOLIDAY)) == (WARM, "warmup")
    await flat.take_back()
    assert (flat.rooms(), flat.on()) == (WARM, False), "the holiday's own warm-up goes on"
    await flat.phones("home")
    assert (flat.rooms(), flat.state(HOLIDAY)) == (SCHEDULE, "off")


# --- Z2: refused where it would do nothing ------------------------------------------------------


async def refused(flat: Flat) -> str | None:
    with pytest.raises(ServiceValidationError) as error:
        await flat.press()
    assert not flat.on()
    return error.value.translation_key


async def test_refused_while_the_home_is_not_set_back(flat: Flat) -> None:
    """Somebody home, also with a holiday planned. With the phones gone it is taken at once: the
    away delay would end on the way."""
    await flat.start()
    assert await refused(flat) == "on_our_way_not_set_back"
    await flat.set_holiday()
    assert await refused(flat) == "on_our_way_not_set_back"
    assert flat.rooms() == SCHEDULE
    await flat.phones("not_home")
    await flat.pass_time(5 * MIN)
    await flat.press()
    assert flat.rooms() == WARM
    await flat.pass_time(HOUR)
    assert flat.rooms() == WARM


async def test_refused_while_the_heating_is_off_and_in_guest_mode(flat: Flat) -> None:
    flat.home.set(GUEST, "off")
    await flat.start(heating(guest_mode={"entity": GUEST}))
    await set_back(flat, "holiday")
    await flat.mode("off")
    assert await refused(flat) == "on_our_way_heating_off"
    await flat.mode("auto")
    flat.home.set(GUEST, "on")
    await flat.home.settle()
    assert await refused(flat) == "refused_guest_mode"


# --- Z7: taken back -----------------------------------------------------------------------------


@pytest.mark.parametrize("by", ["switch", "leaving now", "off", "guest mode"])
@pytest.mark.parametrize("how", ["presence", "holiday"])
async def test_it_is_taken_back(flat: Flat, by: str, how: str) -> None:
    flat.home.set(GUEST, "off")
    await flat.start(heating(guest_mode={"entity": GUEST}))
    await set_back(flat, how)
    await flat.press()
    await flat.pass_time(HOUR)
    if by == "switch":
        await flat.take_back()
        assert flat.rooms() == WAYS[how]
    elif by == "leaving now":
        await flat.mode("away")
        assert flat.rooms() == WAYS[how]
    elif by == "off":
        await flat.mode("off")
        assert flat.rooms()[0] == {"summer"}
        await flat.mode("auto")
        assert flat.rooms() == WAYS[how]
    else:
        flat.home.set(GUEST, "on")
        await flat.home.settle()
        assert flat.rooms() == SCHEDULE
        flat.home.set(GUEST, "off")
        await flat.home.settle()
    assert not flat.on()
    if how == "holiday":
        assert flat.state(HOLIDAY) == "holiday", "nobody has come home"
        await flat.phones("home")
        assert flat.state(HOLIDAY) == "holiday", "and it is no arrival any more"


async def test_away_chosen_once_more_takes_it_back(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "mode")
    await flat.press()
    await flat.mode("away")
    assert (flat.rooms(), flat.on()) == (SET_BACK, False)


async def test_back_home_and_the_end_button_pressed_on_the_way_keep_the_rooms_warm(
    flat: Flat,
) -> None:
    await flat.start()
    await flat.mode("away")
    await set_back(flat, "holiday")
    await flat.press()
    await flat.mode("auto")
    await flat.call("button", "press", "button.cave_end_holiday")
    assert (flat.rooms(), flat.on()) == (WARM, True)
    await flat.phones("home")
    assert (flat.rooms(), flat.on()) == (SCHEDULE, False)


async def test_the_summer_mode_that_switches_the_heating_off_ends_it(flat: Flat) -> None:
    from custom_components.cave_heating.logic import HomeMode

    await flat.start()
    await set_back(flat, "presence")
    await flat.press()
    flat.home.runtime().change_home_mode(HomeMode.OFF)
    flat.home.runtime().evaluate()
    assert not flat.on()
    assert flat.rooms()[0] == {"summer"}


# --- Z3: the rows above it ----------------------------------------------------------------------


async def test_windows_rooms_that_are_off_boosts_and_overrides_come_first(flat: Flat) -> None:
    flat.home.set("binary_sensor.window", "on")
    await flat.start(heating(rooms={"bedroom": {"windows": ["binary_sensor.window"]}}))
    await set_back(flat, "presence")
    await flat.press()
    bedroom, living = "climate.cave_bedroom", "climate.cave_living_room"
    assert flat.home.state(bedroom).attributes["reason"] == "window"
    assert flat.state(trv("bedroom")) == "off"
    await flat.call("climate", "set_temperature", living, temperature=19.0)
    assert (flat.target("living_room"), flat.on()) == (19.0, True)
    await flat.call("button", "press", "button.cave_living_room_resume_schedule")
    assert flat.target("living_room") == 21.0
    await flat.call("climate", "set_hvac_mode", living, hvac_mode="off")
    assert flat.state(trv("living_room")) == "off"
    await flat.call("climate", "set_hvac_mode", living, hvac_mode="heat")
    assert flat.target("living_room") == 21.0


async def test_the_mould_protection_raises_only_a_comfort_below_it(flat: Flat) -> None:
    sensors = {
        "temperature_sensor": "sensor.bedroom_temperature",
        "humidity_sensor": "sensor.bedroom_humidity",
    }

    def damp() -> None:
        stamp = dt_util.utcnow().isoformat()
        flat.home.set(sensors["temperature_sensor"], "15", unit_of_measurement="°C", at=stamp)
        flat.home.set(sensors["humidity_sensor"], "95", unit_of_measurement="%", at=stamp)

    damp()
    await flat.start(heating(mould={"high_for": "00:01:00"}, rooms={"bedroom": sensors}))
    await flat.call("switch", "turn_on", "switch.cave_mould_protection")
    await flat.call("number", "set_value", "number.cave_mould_protection_temperature", value=17.0)
    await set_back(flat, "presence")
    damp()
    await flat.home.settle()
    assert flat.target("bedroom") == 17.0
    await flat.press()
    assert flat.target("bedroom") == 18.0
    await flat.call("number", "set_value", "number.cave_bedroom_comfort_temperature", value=16.5)
    assert flat.target("bedroom") == 17.0


async def test_a_room_the_guest_does_not_use_takes_part_while_guest_mode_is_off(flat: Flat) -> None:
    flat.home.set(GUEST, "off")
    await flat.start(
        heating(guest_mode={"entity": GUEST}, rooms={"bedroom": {"guest_mode": False}})
    )
    await set_back(flat, "presence")
    await flat.press()
    assert flat.rooms() == WARM


async def test_the_sensor_correction_takes_up_what_it_knew_and_shrinks_again(flat: Flat) -> None:
    """As in a holiday's warm-up: the correction from before the setback is there at once, and
    after six hours without anybody it is remembered again and not sent with the setback."""
    sensor = "sensor.living_room_temperature"
    living = {"temperature_sensor": sensor, "sensor_correction": True}

    def report(value: float) -> None:
        flat.home.set(sensor, str(value), unit_of_measurement="°C", at=dt_util.utcnow().isoformat())

    report(19.0)
    await flat.start(heating(rooms={"living_room": living}))
    flat.home.set("schedule.living_room", "on")
    for step in range(8):  # held below its comfort: the correction grows
        await flat.pass_time(15 * MIN)
        report(19.0 if step % 2 else 19.05)
        await flat.home.settle()
    known = float(flat.home.state("climate.cave_living_room").attributes["sensor_correction"])
    assert known >= 1.0
    flat.home.set("schedule.living_room", "off")
    await flat.leave()
    flat.home.runtime().rooms["living_room"].correction.offset = 0.0
    report(19.1)
    await flat.home.settle()
    await flat.pass_time(15 * MIN)

    await flat.press()
    assert flat.target("living_room") == 21.0 + known
    for step in range(24):  # the room sensor goes on reporting
        await flat.pass_time(15 * MIN)
        report(20.0 if step % 2 else 20.05)
        await flat.home.settle()
    attributes = flat.home.state("climate.cave_living_room").attributes
    assert attributes["reason"] == "away"
    assert flat.home.runtime().rooms["living_room"].correction.before_setback is not None


# --- Z8: restarts, the clock and the state file -------------------------------------------------


@pytest.mark.parametrize("how", WAYS)
async def test_a_restart_keeps_it_and_its_end_and_the_arrival(
    flat: Flat, hass_storage: dict[str, Any], how: str
) -> None:
    await flat.start()
    await set_back(flat, how)
    await flat.press()
    until = flat.home.state(WAY).attributes["until"]
    await flat.pass_time(HOUR)
    await flat.restart()
    assert hass_storage[STORAGE_KEY]["data"]["on_our_way"] == {
        "until": until,
        "holidays": [END.astimezone(UTC).isoformat()] if how == "holiday" else [],
        "away": [PHONE, PHONE_2],
    }
    assert (flat.rooms(), flat.on()) == (WARM, True)
    assert flat.home.state(WAY).attributes["until"] == until
    await flat.phones("home")
    assert (flat.rooms(), flat.state(MODE), flat.state(HOLIDAY)) == (SCHEDULE, "auto", "off")
    await flat.restart()
    assert "on_our_way" not in hass_storage[STORAGE_KEY]["data"]


async def test_a_tracker_that_is_loading_at_a_start_is_no_arrival(flat: Flat) -> None:
    """A phone that was home at the press may read "not home" until its router has answered. That
    is no departure while Home Assistant starts, so its "home" after it ends no holiday."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    flat.hass.set_state(CoreState.starting)
    flat.home.set(PHONE_2, "not_home")
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    assert flat.rooms() == WARM
    await flat.phones("home", PHONE_2)
    flat.hass.set_state(CoreState.running)
    flat.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await flat.home.settle()
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (WARM, True, "holiday")


async def test_a_stop_past_its_end_is_its_end(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    await flat.press()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    flat.freezer.tick(7 * HOUR)
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (HOLIDAY_ROW, False, "holiday")


@pytest.mark.parametrize(("down", "ends"), [(HOUR, True), (7 * HOUR, True), (13 * HOUR, False)])
async def test_an_arrival_while_home_assistant_is_down_is_seen_after_it(
    flat: Flat, down: timedelta, ends: bool
) -> None:
    """Also when the six hours ended meanwhile, but not more than six hours ago."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.press()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    flat.freezer.tick(down)
    flat.home.set(PHONE, "home")
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (
        (SCHEDULE, False, "off") if ends else (HOLIDAY_ROW, False, "holiday")
    )


async def test_one_that_ended_while_home_assistant_was_down_heats_no_more(flat: Flat) -> None:
    """Not even until Home Assistant has started and judges it, and then it is over."""
    await flat.start()
    await set_back(flat, "holiday")
    await flat.press()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    flat.hass.set_state(CoreState.starting)
    flat.freezer.tick(7 * HOUR)
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    assert (flat.rooms()[0], flat.on()) == ({"holiday"}, False)
    flat.hass.set_state(CoreState.running)
    flat.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await flat.home.settle()
    assert flat.rooms() == HOLIDAY_ROW
    await flat.phones("home")
    assert (flat.rooms(), flat.state(HOLIDAY)) == (HOLIDAY_ROW, "holiday")


@pytest.mark.parametrize("read", [True, False], ids=["read before the check", "at the check"])
async def test_a_clock_that_is_moved_forward_lengthens_no_absence(
    flat: Flat, monkeypatch: pytest.MonkeyPatch, read: bool
) -> None:
    """A phone at home drops off the Wi-Fi for a few minutes, and the clock is set right in them;
    the check of the clock comes up to a minute later than the phone's next reading."""
    steady = 1000.0
    monkeypatch.setattr(clock_watch, "monotonic", lambda _hass: steady)
    await flat.start()
    await set_back(flat, "holiday")
    await flat.phones("home", PHONE_2)
    await flat.press()
    await flat.phones("not_home", PHONE_2)
    steady += 60
    await flat.pass_time(MIN)
    flat.freezer.tick(2 * HOUR)
    if not read:
        steady += 60
        async_fire_time_changed(flat.hass, fire_all=True)
        await flat.home.settle()
    await flat.phones("home", PHONE_2)
    assert (flat.on(), flat.state(HOLIDAY)) == (True, "holiday")


async def test_a_step_of_the_clock_is_told_although_the_rooms_fail(
    flat: Flat, monkeypatch: pytest.MonkeyPatch
) -> None:
    steady = 1000.0
    monkeypatch.setattr(clock_watch, "monotonic", lambda _hass: steady)
    await flat.start()
    await set_back(flat, "mode")
    await flat.press()

    def fails() -> None:
        raise RuntimeError("invented")

    monkeypatch.setattr(flat.home.runtime(), "evaluate", fails)
    flat.freezer.tick(-timedelta(days=3))
    async_fire_time_changed(flat.hass, fire_all=True)
    await flat.hass.async_block_till_done()
    assert ir.async_get(flat.hass).async_get_issue(DOMAIN, clock_watch.ISSUE) is not None


async def test_a_clock_that_was_days_ahead_does_not_heat_for_days(
    flat: Flat, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The timer that ends it waits for the old time, and in a home where nothing else happens
    nothing evaluates the rooms: the check of the clock does (``clock_watch.py``)."""
    steady = 1000.0
    monkeypatch.setattr(clock_watch, "monotonic", lambda _hass: steady)
    await flat.start()
    await set_back(flat, "mode")
    await flat.press()
    await flat.pass_time(MIN)
    steady += 60
    flat.freezer.tick(MIN - timedelta(days=3))
    # A minute later by the clock that counts intervals; the timers of the wall clock wait on.
    async_fire_time_changed(flat.hass, fire_all=True)
    await flat.home.settle()
    assert (flat.rooms(), flat.on()) == (WARM, True)
    left = datetime.fromisoformat(flat.home.state(WAY).attributes["until"]) - dt_util.utcnow()
    # Two minutes have passed since the press, whatever the clock said meanwhile.
    assert left == 6 * HOUR - 2 * MIN
    await flat.pass_time(left - MIN)
    assert flat.on()
    await flat.pass_time(2 * MIN)
    assert (flat.rooms(), flat.on()) == (SET_BACK, False)


async def test_a_jump_forward_past_its_end_ends_it(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    await flat.press()
    flat.freezer.tick(timedelta(days=1))
    await flat.pass_time(2 * MIN)
    assert (flat.rooms(), flat.on(), flat.state(HOLIDAY)) == (HOLIDAY_ROW, False, "holiday")


async def test_a_part_of_the_state_file_that_cannot_be_read_is_nothing_pressed(
    flat: Flat, hass_storage: dict[str, Any]
) -> None:
    await flat.start()
    await set_back(flat, "presence")
    await flat.press()
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    assert await flat.hass.config_entries.async_unload(entry.entry_id)
    hass_storage[STORAGE_KEY]["data"]["on_our_way"] = {"until": [1]}
    assert await flat.hass.config_entries.async_setup(entry.entry_id)
    await flat.home.settle()
    assert (flat.rooms(), flat.on()) == (SET_BACK, False)


async def test_a_reload_keeps_it_and_one_without_presence_removes_it(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "mode")
    await flat.press()
    await flat.home.reload(heating(away_delay="00:20:00"))
    assert (flat.rooms(), flat.on()) == (WARM, True)
    await flat.home.reload(heating(presence=None))
    assert flat.rooms() == SET_BACK
    assert er.async_get(flat.hass).async_get(WAY) is None
    await flat.home.reload(heating())
    assert (flat.rooms(), flat.on()) == (SET_BACK, False)


# --- Z2 and Z9: who has it, and what the download says ------------------------------------------


@pytest.mark.parametrize("why", ["no presence", "no room follows away"])
async def test_a_home_where_it_could_do_nothing_does_not_have_it(
    flat: Flat, home: FakeHome, why: str
) -> None:
    if why == "no presence":
        await flat.start(heating(presence=None))
    else:
        home.set(PHONE, "home")
        await home.thermostat(trv("guest_room"))
        guest = room("guest_room", trv("guest_room"), follows_away=False)
        await home.start(config(guest, presence=[PHONE]))
    assert flat.hass.states.get(WAY) is None


async def test_the_download_does_not_say_whether_it_runs(flat: Flat) -> None:
    await flat.start()
    await set_back(flat, "holiday")
    entry = flat.hass.config_entries.async_entries(DOMAIN)[0]
    before = await async_get_config_entry_diagnostics(flat.hass, entry)
    await flat.press()
    during = await async_get_config_entry_diagnostics(flat.hass, entry)
    assert before["on_our_way"] == during["on_our_way"] == "**REDACTED**"
    until = str(flat.home.state(WAY).attributes["until"])
    assert until not in str(during)
