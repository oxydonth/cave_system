"""The bins in Home Assistant (concept section 21): the entity, the reload and the messages."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockUser,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.cave_bins.dates import dumps
from custom_components.cave_bins.due import Message, Sent
from custom_components.cave_bins.ics import read
from custom_components.cave_bins.schema import load_text

from .calendars import ADDRESS_PARTS, CONFIG, usual

ZONE = ZoneInfo("Europe/Berlin")
BINS = "sensor.cave_bins"
EVE = date(2030, 3, 1)
TOMORROW = date(2030, 3, 2)
FAR = date(2030, 12, 1)
USUAL = {"paper": (TOMORROW,), "organic": (TOMORROW, date(2030, 3, 16)), "residual": (FAR,)}
STORE = "cave_bins"


def at(day: date, hour: int = 17, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=ZONE)


class Home:
    """Home Assistant with the bins, a frozen clock and a stand-in for script.cave_notify."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.sent: list[ServiceCall] = []

    def write(self, name: str, text: str | None) -> None:
        path = Path(self.hass.config.path("cave", ".applied", name))
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(text, encoding="utf-8")

    def write_dates(self, dates: Mapping[str, tuple[date, ...]] | None) -> None:
        self.write("bins-dates.json", None if dates is None else dumps(dates))

    async def start(
        self,
        now: datetime,
        dates: Mapping[str, tuple[date, ...]] | None = USUAL,
        config: str | None = CONFIG,
        *,
        script: bool = True,
    ) -> None:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        self.freezer.move_to(now)
        if script:
            self.sent = async_mock_service(self.hass, "script", "cave_notify")
        self.write("bins.yaml", config)
        self.write_dates(dates)
        assert await async_setup_component(self.hass, "cave_bins", {"cave_bins": {}})
        await self.hass.async_block_till_done()

    async def to(self, moment: datetime) -> None:
        self.freezer.move_to(moment)
        async_fire_time_changed(self.hass, moment)
        await self.hass.async_block_till_done()

    async def reload(self) -> None:
        await self.hass.services.async_call("cave_bins", "reload", blocking=True)
        await self.hass.async_block_till_done()

    async def restart(self) -> None:
        entry = self.hass.config_entries.async_entries("cave_bins")[0]
        assert await self.hass.config_entries.async_reload(entry.entry_id)
        await self.hass.async_block_till_done()

    @property
    def messages(self) -> list[str]:
        return [call.data["message"] for call in self.sent]

    @property
    def state(self) -> str:
        state = self.hass.states.get(BINS)
        assert state is not None
        return state.state

    @property
    def attributes(self) -> dict[str, Any]:
        state = self.hass.states.get(BINS)
        assert state is not None
        return dict(state.attributes)


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    return Home(hass, freezer)


async def test_a_home_without_the_file_has_nothing(hass: HomeAssistant, home: Home) -> None:
    await home.start(at(EVE), config=None)
    assert hass.states.get(BINS) is None
    assert home.sent == []


async def test_the_entity(home: Home) -> None:
    await home.start(at(EVE, 9))
    assert home.state == "2030-03-02"
    assert home.attributes["device_class"] == "date"
    assert home.attributes["bins"] == [
        {"name": "paper", "date": "2030-03-02"},
        {"name": "organic", "date": "2030-03-02"},
        {"name": "residual waste", "date": "2030-12-01"},
        {"name": "garden waste", "date": None},
    ]
    assert home.attributes["last_date"] == "2030-12-01"
    assert home.attributes["days_until"] == 1
    # The day of the collection shows it until midnight.
    await home.to(at(TOMORROW, 23, 59))
    assert (home.state, home.attributes["days_until"]) == ("2030-03-02", 0)
    await home.to(at(date(2030, 3, 3), 0, 0))
    assert (home.state, home.attributes["days_until"]) == ("2030-03-16", 13)


@pytest.mark.parametrize("dates", [None, {}, {"paper": (date(2030, 2, 1),)}])
async def test_without_a_date_left_the_state_is_unknown(
    home: Home, dates: dict[str, tuple[date, ...]] | None
) -> None:
    await home.start(at(EVE), dates=dates)
    assert home.state == "unknown"
    assert home.attributes["days_until"] is None
    assert [item["date"] for item in home.attributes["bins"]] == [None] * 4
    assert home.sent == []


async def test_a_dates_file_that_cannot_be_read_means_no_dates(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start(at(EVE), dates=None)
    home.write("bins-dates.json", "{")
    await home.reload()
    assert home.state == "unknown"
    entry = hass.config_entries.async_entries("cave_bins")[0]
    assert entry.state is ConfigEntryState.LOADED


async def test_one_message_at_the_time(home: Home) -> None:
    await home.start(at(EVE, 16, 58, 30))
    await home.to(at(EVE, 16, 59))
    assert home.sent == []
    await home.to(at(EVE, 17))
    await home.to(at(EVE, 17, 1))
    assert [call.data for call in home.sent] == [
        {
            "title": "Bins",
            "message": "Tomorrow: paper, organic.",
            "notification_id": "cave_bins_collection",
            "tag": "cave_bins_collection",
            "tv": True,
        }
    ]


@pytest.mark.parametrize(
    ("kind", "away", "waits"),
    [
        ("unknown", 1, False),
        ("unknown", 2, True),
        ("running_out", 1, False),
        ("running_out", 2, True),
        ("last_day", 0, False),
    ],
)
async def test_the_calendars_messages_wait_while_the_first_date_is_two_days_away(
    home: Home, kind: str, away: int, waits: bool
) -> None:
    """Work package 100: an entry for tomorrow would be read on the day itself."""
    await home.start(at(EVE, 12))
    day = EVE + timedelta(days=away)
    runtime = home.hass.config_entries.async_entries("cave_bins")[0].runtime_data
    message = Message(kind, Sent(), last=day, days=(day, day + timedelta(days=9)))
    await runtime._notify(message)
    assert home.sent[-1].data.get("later", False) is waits


async def test_the_message_in_german(hass: HomeAssistant, home: Home) -> None:
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    await home.start(at(EVE))
    assert [(call.data["title"], call.data["message"]) for call in home.sent] == [
        ("Müll", "Morgen: paper, organic.")
    ]


@pytest.mark.parametrize("moment", [at(EVE, 17), at(EVE, 21, 59)])
async def test_a_start_in_the_hours_sends_once_and_a_restart_nothing(
    home: Home, moment: datetime
) -> None:
    await home.start(moment)
    assert home.messages == ["Tomorrow: paper, organic."]
    await home.restart()
    await home.reload()
    assert len(home.sent) == 1


async def test_from_22_on_nothing_is_sent(home: Home) -> None:
    await home.start(at(EVE, 22))
    await home.restart()
    await home.to(at(EVE, 23))
    assert home.sent == []


async def test_nothing_before_home_assistant_has_started(hass: HomeAssistant, home: Home) -> None:
    hass.set_state(CoreState.starting)
    await home.start(at(EVE))
    await home.to(at(EVE, 17, 1))
    await home.reload()
    assert home.sent == []
    hass.bus.async_fire("homeassistant_started")  # the event alone is no start
    await hass.async_block_till_done()
    assert home.sent == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire("homeassistant_started")
    await hass.async_block_till_done()
    assert len(home.sent) == 1


async def test_new_dates_send_once(home: Home) -> None:
    await home.start(at(EVE), dates={"residual": (FAR,)})
    assert home.sent == []
    home.write_dates(USUAL)
    await home.reload()
    await home.reload()
    assert home.messages == ["Tomorrow: paper, organic."]
    assert home.state == "2030-03-02"


async def test_a_changed_configuration_is_taken(home: Home) -> None:
    await home.start(at(EVE, 9))
    home.write("bins.yaml", CONFIG + 'time: "12:00"\n')
    await home.reload()
    await home.to(at(EVE, 12))
    assert len(home.sent) == 1


async def test_the_end_of_a_holiday_sends_once_and_others_hold_nothing_back(
    hass: HomeAssistant, home: Home
) -> None:
    hass.states.async_set("sensor.cave_holiday", "holiday")
    await home.start(at(EVE))
    await home.to(at(EVE, 17, 30))
    assert home.sent == []
    hass.states.async_set("sensor.cave_holiday", "warmup")
    await hass.async_block_till_done()
    assert len(home.sent) == 1
    hass.states.async_set("sensor.cave_holiday", "unknown")
    hass.states.async_set("input_select.cave_home_mode", "away")
    await home.to(at(EVE, 17, 31))
    assert len(home.sent) == 1


@pytest.mark.parametrize("state", ["planned", "warmup", "unknown", "unavailable", "none"])
async def test_only_a_holiday_holds_back(hass: HomeAssistant, home: Home, state: str) -> None:
    hass.states.async_set("sensor.cave_holiday", state)
    hass.states.async_set("input_select.cave_home_mode", "away")
    await home.start(at(EVE))
    assert len(home.sent) == 1


async def test_a_jump_of_the_clock_into_the_hours_sends_once(home: Home) -> None:
    await home.start(at(date(2030, 2, 20), 9))
    await home.to(at(EVE, 19))
    await home.to(at(EVE, 19, 1))
    assert len(home.sent) == 1


async def test_the_evening_is_stored_before_the_message_is_sent(
    hass: HomeAssistant, home: Home, hass_storage: dict[str, Any]
) -> None:
    seen: list[object] = []

    async def stop(call: ServiceCall) -> None:
        seen.append(hass_storage[STORE]["data"]["evening"])
        raise RuntimeError("Home Assistant stops here")

    hass.services.async_register("script", "cave_notify", stop)
    async_mock_service(hass, "persistent_notification", "create")
    await home.start(at(EVE), script=False)
    await home.restart()
    await home.to(at(EVE, 17, 1))
    assert seen == ["2030-03-01"]


async def test_a_stored_evening_ahead_is_dropped(home: Home, hass_storage: dict[str, Any]) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "key": STORE,
        "data": {"evening": "2031-01-01", "running_out": None, "last_day": None},
    }
    await home.start(at(EVE))
    assert len(home.sent) == 1


async def test_a_stored_part_that_cannot_be_read_starts_empty(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "key": STORE,
        "data": {"evening": "yesterday", "running_out": 5, "last_day": None},
    }
    await home.start(at(EVE))
    assert len(home.sent) == 1


async def test_the_dates_running_out_twice_and_never_again_after_a_restart(home: Home) -> None:
    last = date(2030, 3, 30)
    dates = {"paper": (last,)}
    await home.start(at(last - timedelta(days=15)), dates=dates)
    assert home.sent == []
    await home.to(at(last - timedelta(days=14)))
    await home.restart()
    await home.to(at(last - timedelta(days=13)))
    assert home.messages == [
        "The bin calendar reaches until 2030-03-30. Fetch the new one from the city's page, put "
        "it on the server as cave/bins.ics and run ./cave apply."
    ]
    await home.to(at(last))
    await home.restart()
    await home.to(at(last + timedelta(days=1)))
    assert len(home.sent) == 2
    assert home.messages[1].startswith("The bin calendar ends today.")
    assert home.sent[1].data["notification_id"] == "cave_bins_calendar"
    assert home.state == "unknown"


async def test_the_date_in_german(hass: HomeAssistant, home: Home) -> None:
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    await home.start(at(EVE), dates={"paper": (date(2030, 3, 10),)})
    assert home.messages == [
        "Der Abfallkalender reicht bis zum 10.03.2030. Lade den neuen von der Seite der Stadt, "
        "lege ihn auf dem Server als cave/bins.ics ab und führe ./cave apply aus."
    ]


async def test_without_the_script_the_message_is_shown_in_home_assistant(
    hass: HomeAssistant, home: Home
) -> None:
    shown = async_mock_service(hass, "persistent_notification", "create")
    await home.start(at(EVE), script=False)
    assert [call.data["message"] for call in shown] == ["Tomorrow: paper, organic."]


async def test_an_invalid_copy_raises_an_issue_and_a_reload_refuses_it(
    hass: HomeAssistant, home: Home
) -> None:
    await home.start(at(EVE, 9))
    home.write("bins.yaml", "version: 1\nbins: []\n")
    with pytest.raises(Exception, match="not valid"):
        await home.reload()
    assert home.state == "2030-03-02"
    await home.restart()
    assert ir.async_get(hass).async_get_issue("cave_bins", "applied_file_invalid") is not None
    assert not er.async_entries_for_config_entry(
        er.async_get(hass), hass.config_entries.async_entries("cave_bins")[0].entry_id
    )


async def test_reload_is_for_administrators(
    hass: HomeAssistant, home: Home, hass_read_only_user: MockUser
) -> None:
    await home.start(at(EVE, 9))
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "cave_bins",
            "reload",
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )


def put_calendar(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True)
    path.write_bytes(content)


async def test_no_part_of_the_address_is_in_what_home_assistant_holds(
    hass: HomeAssistant,
    home: Home,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("DEBUG")
    content = usual(EVE)
    calendar_file = Path(hass.config.path("cave", "bins.ics"))
    put_calendar(calendar_file, content)
    found = read(content, load_text(CONFIG), EVE, ZONE)

    await home.start(at(EVE), dates=found.dates)
    await home.reload()
    await home.restart()
    last = found.last
    await home.to(at(last))

    assert len(home.sent) == 2
    held = "\n".join(
        [
            *(
                f"{state.entity_id} {state.state} {state.attributes}"
                for state in hass.states.async_all()
            ),
            str(hass_storage[STORE]),
            *(str(call.data) for call in home.sent),
            caplog.text,
        ]
    )
    assert [part for part in ADDRESS_PARTS if part in held] == []
    # The calendar itself holds every part, so the search would have found one.
    kept = content.decode("utf-8")
    assert all(part in kept for part in ADDRESS_PARTS)


@pytest.mark.parametrize(
    ("dates", "kind"),
    [
        ({"paper": (date(2030, 3, 10),), "residual": (FAR,)}, "collection"),
        ({"paper": (date(2030, 3, 20),)}, "running_out"),
    ],
)
async def test_a_message_sent_by_a_wrong_clock_does_not_use_up_the_real_one(
    home: Home, dates: dict[str, tuple[date, ...]], kind: str
) -> None:
    # The clock is eight days ahead: the message goes out and is stored.
    await home.start(at(date(2030, 3, 9)), dates=dates)
    assert [call.data["tag"].endswith("collection") for call in home.sent] == [kind == "collection"]
    # It is put right, at an hour at which nothing is due. The timer of the clock's minutes now
    # waits for the wrong clock's next one; the timer of every 60 seconds runs on.
    home.freezer.move_to(at(EVE, 9))
    async_fire_time_changed(home.hass, at(EVE, 9), fire_all=True)
    await home.hass.async_block_till_done()
    assert len(home.sent) == 1
    await home.to(at(date(2030, 3, 9)))
    assert len(home.sent) == 2


class SlowScript:
    """``script.cave_notify`` whose first call waits until it is let go."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.tags: list[str] = []
        self.called = asyncio.Event()
        self.go = asyncio.Event()
        hass.services.async_register("script", "cave_notify", self._call)

    async def _call(self, call: ServiceCall) -> None:
        self.tags.append(call.data["tag"])
        if len(self.tags) == 1:
            self.called.set()
            await self.go.wait()


# The collection of tomorrow and the dates running out, on one evening.
BOTH = {"paper": (TOMORROW, date(2030, 3, 10))}
EACH_ONCE = ["cave_bins_calendar", "cave_bins_collection"]


async def test_a_reload_while_a_message_is_sent_sends_none_twice(
    hass: HomeAssistant, home: Home
) -> None:
    script = SlowScript(hass)
    await home.start(at(EVE, 9), dates=BOTH, script=False)
    home.freezer.move_to(at(EVE))
    async_fire_time_changed(hass, at(EVE))
    await script.called.wait()
    home.write("bins.yaml", CONFIG + 'time: "16:00"\n')
    await hass.services.async_call("cave_bins", "reload", blocking=True)
    script.go.set()
    await hass.async_block_till_done()
    assert sorted(script.tags) == EACH_ONCE


async def test_the_clock_ticking_while_a_message_is_sent_sends_none_twice(
    hass: HomeAssistant, home: Home
) -> None:
    script = SlowScript(hass)
    await home.start(at(EVE, 9), dates=BOTH, script=False)
    home.freezer.move_to(at(EVE))
    async_fire_time_changed(hass, at(EVE))
    await script.called.wait()
    home.freezer.move_to(at(EVE, 17, 1))
    async_fire_time_changed(hass, at(EVE, 17, 1))
    for _ in range(10):
        await asyncio.sleep(0)
    script.go.set()
    await hass.async_block_till_done()
    assert sorted(script.tags) == EACH_ONCE


async def test_the_bins_are_not_recorded(hass: HomeAssistant, home: Home) -> None:
    await home.start(at(EVE, 9))
    state = hass.states.get(BINS)
    assert state is not None
    assert state.state_info is not None
    assert "bins" in state.state_info["unrecorded_attributes"]
    assert "last_date" not in state.state_info["unrecorded_attributes"]
