"""The book of days in Home Assistant (concept section 5.8, work package 84, Y1 to Y7).

The rules themselves are tested in ``test_book.py``. All names, readings and dates here are
invented. The home is in Europe/Berlin; days are calendar days (``insights_day`` not set).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.template import Template

from custom_components.cave_heating.book import Book, RoomDay
from custom_components.cave_heating.builtin_features import BOOK_KEY
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from tests.cave_heating.fakes import FakeHome, config, room
from tools.render_dashboard import insights_template, parse_home

BERLIN = ZoneInfo("Europe/Berlin")
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)
HALL, OFFICE, BED = "climate.hall_trv", "climate.office_trv", "climate.bed_trv"
CONTACT = "binary_sensor.hall_window"
DETECTION = "binary_sensor.office_trv_window"
TEMPERATURE = "sensor.bed_temperature"
HUMIDITY = "sensor.bed_humidity"
OUTDOOR = "sensor.outdoor_temperature"


def at(text: str) -> datetime:
    """A local moment in Berlin."""
    return datetime.fromisoformat(text).replace(tzinfo=BERLIN)


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")


def heating(**fields: Any) -> dict[str, Any]:
    """A hall with a contact that is warm enough, and an office that calls for heat."""
    fields.setdefault("rooms", [room("hall", HALL, windows=[CONTACT]), room("office", OFFICE)])
    rooms = fields.pop("rooms")
    fields.setdefault("insights", {"summary": False})
    fields.setdefault("timing", {"debounce": 0})
    return config(*rooms, **fields)


async def thermostats(home: FakeHome) -> None:
    await home.thermostat(HALL, target=21.0, current=22.0)
    await home.thermostat(OFFICE, target=21.0, current=19.0)


async def started(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    start: str,
    cfg: dict[str, Any] | None = None,
) -> None:
    freezer.move_to(at(start))
    home.set(CONTACT, "off")
    await thermostats(home)
    await home.start(cfg or heating())


async def until(home: FakeHome, freezer: FrozenDateTimeFactory, moment: str) -> None:
    await home.advance(freezer, at(moment) - home.now())


async def contact(home: FakeHome, freezer: FrozenDateTimeFactory, moment: str, state: str) -> None:
    await until(home, freezer, moment)
    home.set(CONTACT, state)
    await home.settle()


async def stop(hass: HomeAssistant) -> None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def start_again(hass: HomeAssistant, freezer: FrozenDateTimeFactory, moment: str) -> None:
    freezer.move_to(at(moment))
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def days(hass_storage: dict[str, Any]) -> dict[str, Any]:
    return hass_storage[BOOK_KEY]["data"]["days"] if BOOK_KEY in hass_storage else {}


def entry(hass_storage: dict[str, Any], day: str, room_id: str) -> RoomDay:
    return RoomDay.read(days(hass_storage)[day]["rooms"][room_id])


# --- Y1, Y2: a day with a contact -------------------------------------------------------------


async def test_a_completed_day_has_the_time_running_the_heat_and_the_openings(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    # A door that swings for 4 minutes, open 2 minutes of them.
    for minute in (0, 2):
        await contact(home, freezer, f"2026-12-02 11:0{minute}", "on")
        await contact(home, freezer, f"2026-12-02 11:0{minute + 1}", "off")
    await contact(home, freezer, "2026-12-02 15:00", "on")
    await contact(home, freezer, "2026-12-02 15:30", "off")
    await until(home, freezer, "2026-12-03 00:05")

    assert list(days(hass_storage)) == ["2026-12-02"]
    assert days(hass_storage)["2026-12-02"]["run"] == 14 * 3600
    hall = entry(hass_storage, "2026-12-02", "hall")
    assert (hall.contact, hall.guess, hall.detection) == (2, 0, 0)
    assert hall.contact_open == 32 * 60
    assert hall.contact_known == hall.openings_known == 14 * 3600
    office = entry(hass_storage, "2026-12-02", "office")
    assert office.heat == office.heat_known == 14 * 3600
    assert (office.openings_known, office.contact_open) == (None, None), "no window source"
    assert (office.mould_high, office.mould_alarm) == (None, None), "no mould: missing, not zero"
    assert hass_storage[BOOK_KEY]["data"]["rooms"] == {"hall": "Hall", "office": "Office"}


async def test_an_unavailable_contact_and_a_restart_with_an_open_window_add_no_opening(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    await contact(home, freezer, "2026-12-02 11:00", "on")
    await contact(home, freezer, "2026-12-02 11:30", "unavailable")
    await contact(home, freezer, "2026-12-02 12:00", "on")
    await stop(hass)
    home.set(CONTACT, "unavailable")
    await start_again(hass, freezer, "2026-12-02 13:00")
    await contact(home, freezer, "2026-12-02 13:30", "on")
    await contact(home, freezer, "2026-12-02 14:00", "off")
    await until(home, freezer, "2026-12-03 00:05")
    assert entry(hass_storage, "2026-12-02", "hall").contact == 1


async def test_a_window_opened_while_home_assistant_was_stopped_counts(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    await until(home, freezer, "2026-12-02 11:00")
    await stop(hass)
    home.set(CONTACT, "on")
    await start_again(hass, freezer, "2026-12-02 12:00")
    await until(home, freezer, "2026-12-03 00:05")
    assert entry(hass_storage, "2026-12-02", "hall").contact == 1


async def test_the_time_open_is_told_by_contacts_only(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    home.set(DETECTION, "off")
    hall = room("hall", HALL, windows=[CONTACT], window_detection=[DETECTION])
    cfg = heating(rooms=[hall], window_reminder={"detection": True})
    await started(home, freezer, "2026-12-02 10:00", cfg)
    await contact(home, freezer, "2026-12-02 11:00", "unavailable")
    home.set(DETECTION, "on")
    await home.settle()
    await until(home, freezer, "2026-12-02 12:00")
    home.set(DETECTION, "off")
    await home.settle()
    await until(home, freezer, "2026-12-03 00:05")
    day = entry(hass_storage, "2026-12-02", "hall")
    assert day.contact_open == 0
    assert day.contact_known == 3600, "only while the contact spoke"


async def with_detection(home: FakeHome, freezer: FrozenDateTimeFactory) -> dict[str, Any]:
    """A hall with a contact and a thermostat's detection, open from 11:00 by the contact."""
    home.set(DETECTION, "off")
    hall = room("hall", HALL, windows=[CONTACT], window_detection=[DETECTION])
    cfg = heating(rooms=[hall], window_reminder={"detection": True})
    await started(home, freezer, "2026-12-02 10:00", cfg)
    await contact(home, freezer, "2026-12-02 11:00", "on")
    return cfg


async def detect(home: FakeHome, freezer: FrozenDateTimeFactory, *moments: str) -> None:
    """The detection is open for five minutes from each moment."""
    for moment in moments:
        await until(home, freezer, f"2026-12-02 {moment}")
        home.set(DETECTION, "on")
        await home.settle()
        await home.advance(freezer, 5 * MIN)
        home.set(DETECTION, "off")
        await home.settle()


async def test_a_contact_that_stays_silent_after_open_does_not_stop_the_counting(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await with_detection(home, freezer)
    await contact(home, freezer, "2026-12-02 11:30", "unavailable")
    await detect(home, freezer, "12:00", "13:00", "14:00")
    await until(home, freezer, "2026-12-03 00:05")
    hall = entry(hass_storage, "2026-12-02", "hall")
    assert (hall.contact, hall.detection) == (1, 3)


async def test_a_contact_taken_out_while_open_does_not_stop_the_counting(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await with_detection(home, freezer)
    hall = room("hall", HALL, window_detection=[DETECTION])
    await until(home, freezer, "2026-12-02 11:30")
    await home.reload(heating(rooms=[hall], window_reminder={"detection": True}))
    assert "contact" not in home.runtime().insights.openings.rooms["hall"].open
    await detect(home, freezer, "12:00", "13:00")
    await until(home, freezer, "2026-12-03 00:05")
    day = entry(hass_storage, "2026-12-02", "hall")
    assert (day.contact, day.detection) == (1, 2)


@pytest.mark.parametrize("restarted", [False, True], ids=["by a reload", "and a restart"])
async def test_a_room_whose_source_was_taken_out_and_put_back_starts_anew(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    restarted: bool,
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    without = heating(rooms=[room("hall", HALL), room("office", OFFICE)])
    await until(home, freezer, "2026-12-02 11:00")
    if restarted:
        await stop(hass)
        await hass.async_add_executor_job(home.write_applied, without)
        await start_again(hass, freezer, "2026-12-02 11:10")
    else:
        await home.reload(without)
    home.set(CONTACT, "on")
    await until(home, freezer, "2026-12-02 12:00")
    await home.reload(heating())
    await until(home, freezer, "2026-12-03 00:05")
    assert entry(hass_storage, "2026-12-02", "hall").contact == 0


async def test_a_book_that_fails_counts_nothing_as_known(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, freezer, "2026-12-02 22:00")
    await until(home, freezer, "2026-12-02 23:00")

    def broken(*_args: Any) -> None:
        raise RuntimeError("broken on purpose")

    openings = home.runtime().insights.openings
    monkeypatch.setattr(openings, "observe", broken)
    await contact(home, freezer, "2026-12-02 23:10", "on")
    await until(home, freezer, "2026-12-02 23:50")
    monkeypatch.undo()
    await until(home, freezer, "2026-12-03 00:05")
    hall = entry(hass_storage, "2026-12-02", "hall")
    assert hall.openings_known is not None
    assert hall.openings_known <= 85 * 60, "not the time it failed"


async def test_while_the_insights_fail_the_book_counts_nothing(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, freezer, "2026-12-02 22:00")
    await until(home, freezer, "2026-12-02 23:00")

    def broken(*_args: Any) -> None:
        raise RuntimeError("broken on purpose")

    insights = home.runtime().insights
    monkeypatch.setattr(insights, "summarise", broken)
    await contact(home, freezer, "2026-12-02 23:10", "on")
    assert insights.tracks["hall.openings"].value is None
    assert insights.tracks["hall.openings"].tally == {}
    monkeypatch.undo()
    await until(home, freezer, "2026-12-03 00:05")
    hall = entry(hass_storage, "2026-12-02", "hall")
    assert hall.openings_known is not None
    assert hall.openings_known < 2 * 3600


async def test_the_rooms_of_the_book_have_their_names_from_the_file(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    """A heated room, an entry of ``other_rooms`` and a watched room that only the mould guard
    covers, so that no source of windows names it."""
    cellar = {"id": "cellar", "name": "Cellar Stairs", "windows": [DETECTION]}
    attic = {
        "id": "attic",
        "name": "Attic Space",
        "temperature_sensor": TEMPERATURE,
        "humidity_sensor": HUMIDITY,
    }
    cfg = heating(
        window_reminder={"other_rooms": [cellar]},
        watched_rooms=[attic],
        mould={},
    )
    home.set(DETECTION, "off")
    humid(home, "45")
    await started(home, freezer, "2026-12-02 23:00", cfg)
    await keep(home, freezer, "2026-12-03 00:05", "45")
    assert hass_storage[BOOK_KEY]["data"]["rooms"] == {
        "attic": "Attic Space",
        "cellar": "Cellar Stairs",
        "hall": "Hall",
        "office": "Office",
    }


async def test_a_mould_risk_that_is_not_known_is_missing_not_zero(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await mould_home(home, freezer, "2026-12-02 18:00", "unavailable")
    await until(home, freezer, "2026-12-03 00:05")
    bed = entry(hass_storage, "2026-12-02", "bed")
    assert (bed.mould_high, bed.mould_known, bed.mould_alarm) == (None, None, None)


# --- Y3: stops, crashes, a write that fails ---------------------------------------------------


async def test_a_stop_over_midnight_leaves_the_time_stopped_unknown(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    await until(home, freezer, "2026-12-02 23:50")
    await stop(hass)
    await start_again(hass, freezer, "2026-12-03 00:20")
    await until(home, freezer, "2026-12-04 00:05")
    assert days(hass_storage)["2026-12-02"]["run"] == 13 * 3600 + 50 * 60
    assert days(hass_storage)["2026-12-03"]["run"] == 24 * 3600 - 20 * 60
    office = entry(hass_storage, "2026-12-03", "office")
    assert office.heat == office.heat_known == 24 * 3600 - 20 * 60


async def test_after_a_crash_the_time_since_the_last_checkpoint_is_not_known(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    await until(home, freezer, "2026-12-02 12:30")
    before = json.loads(json.dumps(hass_storage[STORAGE_KEY]))  # what a crash leaves
    await stop(hass)
    hass_storage[STORAGE_KEY] = before
    await start_again(hass, freezer, "2026-12-02 13:00")
    await until(home, freezer, "2026-12-03 00:05")
    stored = datetime.fromisoformat(before["data"]["insights"]["at"])
    lost = at("2026-12-02 13:00") - stored
    assert timedelta(minutes=30) <= lost <= 90 * MIN
    assert days(hass_storage)["2026-12-02"]["run"] == (14 * HOUR - lost).total_seconds()


async def test_a_write_that_fails_is_made_up_at_the_next_start_once(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    book = home.runtime()._book
    monkeypatch.setattr(book.store_of_days, "async_delay_save", lambda *_args: None)
    await contact(home, freezer, "2026-12-02 11:00", "on")
    await contact(home, freezer, "2026-12-02 11:10", "off")
    await until(home, freezer, "2026-12-04 00:05")
    assert days(hass_storage) == {}
    await stop(hass)
    await start_again(hass, freezer, "2026-12-04 01:00")
    await until(home, freezer, "2026-12-04 02:00")
    assert list(days(hass_storage)) == ["2026-12-02", "2026-12-03"]
    assert days(hass_storage)["2026-12-02"]["run"] == 14 * 3600
    assert entry(hass_storage, "2026-12-02", "hall").contact == 1


async def test_days_from_before_the_book_give_only_the_heat_and_the_time_running(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The state file of the release before: days of the heat call and the window time."""

    def day(label: str, on: int) -> dict[str, Any]:
        start = at(f"{label} 00:00").isoformat()
        return {"start": start, "label": label, "on": on, "known": 86400, "length": 86400}

    start = at("2026-12-02 00:00").isoformat()
    tracks = {
        "home.off": [day("2026-12-01", 0)],
        "hall.heat_call": [day("2026-12-01", 100)],
        "hall.window_open": [day("2026-12-01", 200)],
        "office.heat_call": [day("2026-12-01", 300)],
    }
    insights = {
        "day_start": start,
        "at": start,
        "summarised": None,
        "tracks": {key: {"on": 0, "known": 0, "days": value} for key, value in tracks.items()},
    }
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"insights": insights},
    }
    await started(home, freezer, "2026-12-02 00:30")
    await until(home, freezer, "2026-12-02 01:00")
    assert days(hass_storage)["2026-12-01"]["run"] == 86400
    assert days(hass_storage)["2026-12-01"]["rooms"] == {
        "hall": "100,86400,,,,,,,,,",
        "office": "300,86400,,,,,,,,,",
    }


async def test_a_room_that_leaves_the_file_keeps_its_days(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 23:00")
    await until(home, freezer, "2026-12-03 00:05")
    await home.reload(heating(rooms=[room("hall", HALL, windows=[CONTACT])]))
    await until(home, freezer, "2026-12-04 00:05")
    assert "office" in days(hass_storage)["2026-12-02"]["rooms"]
    assert "office" not in days(hass_storage)["2026-12-03"]["rooms"]
    assert hass_storage[BOOK_KEY]["data"]["rooms"]["office"] == "Office"


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2026-10-24 23:00", "2026-10-26 00:05", {"2026-10-24": 1, "2026-10-25": 25}),
        ("2027-03-27 23:00", "2027-03-29 00:05", {"2027-03-27": 1, "2027-03-28": 23}),
        ("2026-12-31 23:00", "2027-01-02 00:05", {"2026-12-31": 1, "2027-01-01": 24}),
    ],
    ids=["25 hours", "23 hours", "the turn of the year"],
)
async def test_each_local_day_has_its_own_length(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    start: str,
    end: str,
    expected: dict[str, int],
) -> None:
    await started(home, freezer, start)
    await until(home, freezer, end)
    assert {label: day["run"] / 3600 for label, day in days(hass_storage).items()} == expected


@pytest.mark.parametrize("cfg", [{"timing": {"insights_day": 3600}}, {"insights": None}])
async def test_shortened_days_and_a_home_without_insights_have_no_book(
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    cfg: dict[str, Any],
) -> None:
    wanted = heating(**cfg)
    if cfg.get("insights", {}) is None:
        del wanted["insights"]
    await started(home, freezer, "2026-12-02 22:00", wanted)
    await until(home, freezer, "2026-12-03 00:30")
    assert BOOK_KEY not in hass_storage


# --- a wrong clock (the figures and the book pause) -------------------------------------------


def waits(hass: HomeAssistant) -> str | None:
    """Until when the repair notice says the book waits, if it is up."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "book_waits")
    return issue.translation_placeholders["until"] if issue else None


async def jump(home: FakeHome, freezer: FrozenDateTimeFactory, moment: str) -> None:
    """The clock is set to ``moment`` under a running Home Assistant; a report follows."""
    freezer.move_to(at(moment))
    home.set(CONTACT, "off" if home.hass.states.get(CONTACT).state == "on" else "unavailable")
    await home.settle()
    await home.advance(freezer, MIN)
    home.set(CONTACT, "off")
    await home.settle()


async def opened(home: FakeHome, freezer: FrozenDateTimeFactory, day: str, hour: int) -> None:
    await contact(home, freezer, f"{day} {hour}:00", "on")
    await contact(home, freezer, f"{day} {hour}:10", "off")


async def test_nothing_is_counted_after_a_clock_ahead_until_it_has_caught_up(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-01 23:00")
    await until(home, freezer, "2026-12-02 12:00")
    await jump(home, freezer, "2026-12-05 10:00")
    await jump(home, freezer, "2026-12-02 12:05")
    assert waits(hass) == "2026-12-05 10:01"
    ahead = dict(days(hass_storage))
    assert list(ahead) == ["2026-12-01", "2026-12-02"], "no entry for a day it did not run"
    for day in ("2026-12-02", "2026-12-03", "2026-12-04"):
        await opened(home, freezer, day, 13)
    assert days(hass_storage) == ahead
    await opened(home, freezer, "2026-12-05", 13)
    assert waits(hass) is None
    await until(home, freezer, "2026-12-06 00:05")
    assert entry(hass_storage, "2026-12-05", "hall").contact == 1, "not those of the days before"


async def test_a_year_ahead_is_told_and_the_documented_way_out_ends_it(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-01 23:00")
    await until(home, freezer, "2026-12-02 12:00")
    await jump(home, freezer, "2027-12-02 12:00")
    await jump(home, freezer, "2026-12-02 12:10")
    assert waits(hass) == "2027-12-02 12:01"
    await stop(hass)
    del hass_storage[STORAGE_KEY]["data"]["insights"]  # the way out of the README
    await start_again(hass, freezer, "2026-12-02 12:20")
    await until(home, freezer, "2026-12-05 00:05")
    assert waits(hass) is None
    assert list(days(hass_storage)) == ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]


async def test_the_notice_goes_when_the_insights_are_taken_out(
    home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    await jump(home, freezer, "2026-12-05 10:00")
    await jump(home, freezer, "2026-12-02 10:05")
    assert waits(home.hass) is not None
    await home.reload(config(room("hall", HALL), timing={"debounce": 0}))
    assert waits(home.hass) is None


def table(hass: HomeAssistant) -> list[str]:
    """The dashboard's table of the last days, as Home Assistant renders it."""
    text = insights_template(parse_home(heating()).rooms)
    rendered = Template(text, hass).async_render(parse_result=False, strict=True)
    return [line for line in str(rendered).splitlines() if line.startswith("| ")][1:]


async def test_a_paused_clock_shows_nothing_as_known_and_no_day_in_the_future(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
) -> None:
    await started(home, freezer, "2026-12-01 23:00")
    await until(home, freezer, "2026-12-03 12:00")
    await jump(home, freezer, "2027-12-02 12:00")
    await stop(hass)
    await start_again(hass, freezer, "2026-12-10 12:00")
    await home.advance(freezer, 2 * MIN)
    for measure in ("sensor.cave_office_heat_call_time", "sensor.cave_hall_window_open_time"):
        state = hass.states.get(measure)
        assert state is not None
        assert state.state == "unknown"
        assert state.attributes["days"] == []
        assert state.attributes["unknown_hours"] == 12.0
        assert state.attributes["last_reset"] == at("2026-12-10 00:00").astimezone(UTC).isoformat()
    assert table(hass) == [
        "| Hall | not known | not known | not known | not known |",
        "| Office | not known | not known | not known | no source |",
    ]


async def test_taking_the_insights_out_and_back_ends_the_pause(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The documented way out: two applies, and the edit of the book only for days dated after
    today, which a clock that stayed ahead over a midnight left."""
    await started(home, freezer, "2026-12-01 23:00")
    await until(home, freezer, "2026-12-02 12:00")
    await jump(home, freezer, "2027-12-02 12:00")
    await until(home, freezer, "2027-12-03 00:05")
    await jump(home, freezer, "2026-12-02 12:30")
    kept = dict(days(hass_storage))
    assert max(kept) == "2027-12-02"

    async def twice_applied() -> None:
        without = heating()
        del without["insights"]
        await home.reload(without)
        await home.reload(heating())
        await home.advance(freezer, 2 * MIN)

    await twice_applied()
    state = hass.states.get("sensor.cave_office_heat_call_time")
    assert state is not None
    assert state.state != "unknown", "counted again"
    assert waits(hass) == "2027-12-02", "the book still has a day of the future"
    await stop(hass)
    del hass_storage[BOOK_KEY]["data"]["days"]["2027-12-02"]  # the documented edit
    del kept["2027-12-02"]
    await start_again(hass, freezer, "2026-12-02 13:00")
    await until(home, freezer, "2026-12-05 00:05")
    written = days(hass_storage)
    assert waits(hass) is None
    assert {label: written[label] for label in kept} == kept, "what the book had stays"
    assert sorted(set(written) - set(kept)) == ["2026-12-03", "2026-12-04"]


async def test_taking_the_insights_out_and_back_the_same_day_leaves_no_notice(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-01 23:00")
    await until(home, freezer, "2026-12-02 12:00")
    await jump(home, freezer, "2027-12-02 12:00")
    await jump(home, freezer, "2026-12-02 12:30")
    kept = dict(days(hass_storage))
    without = heating()
    del without["insights"]
    await home.reload(without)
    await home.reload(heating())
    await home.advance(freezer, 2 * MIN)
    assert waits(hass) is None
    await until(home, freezer, "2026-12-05 00:05")
    written = days(hass_storage)
    assert {label: written[label] for label in kept} == kept
    assert sorted(set(written) - set(kept)) == ["2026-12-03", "2026-12-04"]


async def partly_counted(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, wrong: str
) -> None:
    """A day with 19 hours counted and one opening, and a start with a dead real-time clock."""
    await started(home, freezer, "2026-12-01 23:00")
    await opened(home, freezer, "2026-12-02", 13)
    await until(home, freezer, "2026-12-02 19:00")
    await stop(hass)
    await start_again(hass, freezer, wrong)
    await home.advance(freezer, 2 * MIN)


async def test_the_running_day_outlives_a_start_with_a_clock_behind(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await partly_counted(hass, home, freezer, "2025-06-02 10:00")
    assert waits(hass) == "2026-12-02 19:00"
    await jump(home, freezer, "2026-12-02 19:05")
    await opened(home, freezer, "2026-12-02", 20)
    await until(home, freezer, "2026-12-03 00:05")
    assert waits(hass) is None
    assert days(hass_storage)["2026-12-02"]["run"] > 23 * 3600
    assert entry(hass_storage, "2026-12-02", "hall").contact == 2


async def test_a_sync_on_a_later_day_completes_the_partial_day(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await partly_counted(hass, home, freezer, "2025-06-02 10:00")
    await until(home, freezer, "2025-06-03 01:00")  # a midnight of the wrong time
    await jump(home, freezer, "2026-12-04 08:00")
    await home.advance(freezer, MIN)
    assert days(hass_storage)["2026-12-02"]["run"] == 19 * 3600
    assert entry(hass_storage, "2026-12-02", "hall").contact == 1
    assert not [label for label in days(hass_storage) if label.startswith("2025")]


async def test_a_window_opened_while_paused_is_not_counted_later(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-02 10:00")
    await until(home, freezer, "2026-12-02 12:00")
    await stop(hass)
    await start_again(hass, freezer, "2026-12-02 09:00")
    await contact(home, freezer, "2026-12-02 09:30", "on")
    await until(home, freezer, "2026-12-03 00:05")
    assert entry(hass_storage, "2026-12-02", "hall").contact == 0


async def test_the_day_before_weeks_without_home_assistant_is_in_the_book(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-01 23:00")
    await opened(home, freezer, "2026-12-02", 13)
    await until(home, freezer, "2026-12-02 18:00")
    await stop(hass)
    await start_again(hass, freezer, "2026-12-30 10:00")
    await home.advance(freezer, MIN)
    assert days(hass_storage)["2026-12-02"]["run"] == 18 * 3600
    assert list(days(hass_storage)) == ["2026-12-01", "2026-12-02"]


async def test_a_book_without_its_state_file_waits_for_a_clock_behind(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await started(home, freezer, "2026-12-01 23:00")
    await until(home, freezer, "2026-12-03 00:30")
    real = json.loads(json.dumps(days(hass_storage)))
    await stop(hass)
    del hass_storage[STORAGE_KEY]
    await start_again(hass, freezer, "2025-12-03 00:40")
    await until(home, freezer, "2025-12-04 00:05")
    assert waits(hass) == "2026-12-02"
    assert days(hass_storage) == real


# --- an unreadable book -----------------------------------------------------------------------


def book_file(data: Any) -> dict[str, Any]:
    return {"version": 1, "minor_version": 1, "key": BOOK_KEY, "data": data}


@pytest.mark.parametrize(
    ("data", "kept"),
    [
        (["nonsense"], []),
        (
            {"rooms": {}, "days": {"2026-11-30": {"run": 5, "rooms": {}}, "2026-12-01": 7}},
            ["2026-11-30"],
        ),
    ],
    ids=["the whole book", "one day"],
)
async def test_an_unreadable_book_is_set_aside_and_reported_and_all_else_goes_on(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    data: Any,
    kept: list[str],
) -> None:
    hass_storage[BOOK_KEY] = book_file(data)
    await started(home, freezer, "2026-12-02 23:00")
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "stored_state_unreadable")
    assert issue is not None
    assert BOOK_KEY in str(issue.translation_placeholders)
    await until(home, freezer, "2026-12-03 00:05")
    assert sorted(days(hass_storage)) == [*kept, "2026-12-02"]


# --- Y1: the mould risk -----------------------------------------------------------------------


def humid(home: FakeHome, humidity: str) -> None:
    home.set(OUTDOOR, "2.0", unit_of_measurement="°C")
    home.set(TEMPERATURE, "18.0", unit_of_measurement="°C")
    home.set(HUMIDITY, humidity, unit_of_measurement="%")


async def keep(home: FakeHome, freezer: FrozenDateTimeFactory, moment: str, humidity: str) -> None:
    """The air stays as it is up to ``moment``; the sensor reports every 10 minutes."""
    while home.now() < at(moment):
        humid(home, humidity)
        await home.advance(freezer, min(10 * MIN, at(moment) - home.now()))


async def mould_home(
    home: FakeHome, freezer: FrozenDateTimeFactory, start: str, humidity: str = "45"
) -> None:
    freezer.move_to(at(start))
    humid(home, humidity)
    await home.thermostat(BED, target=21.0, current=19.0)
    cfg = config(
        room("bed", BED, temperature_sensor=TEMPERATURE, humidity_sensor=HUMIDITY),
        insights={"summary": False},
        mould={},
        outdoor_temperature=OUTDOOR,
        timing={"debounce": 0},
    )
    await home.start(cfg)


async def test_a_shower_of_40_minutes_marks_no_mould_day(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await mould_home(home, freezer, "2026-12-02 18:00")
    await keep(home, freezer, "2026-12-02 19:00", "45")
    await keep(home, freezer, "2026-12-02 19:40", "90")
    await keep(home, freezer, "2026-12-03 00:05", "45")
    bed = entry(hass_storage, "2026-12-02", "bed")
    assert bed.mould_alarm == 0
    assert bed.mould_high == pytest.approx(40 * 60, abs=60)
    assert bed.mould_known == pytest.approx(6 * 3600, abs=60)


async def test_a_risk_from_23_00_to_01_30_marks_the_second_day(
    home: FakeHome, freezer: FrozenDateTimeFactory, hass_storage: dict[str, Any]
) -> None:
    await mould_home(home, freezer, "2026-12-02 22:00")
    await keep(home, freezer, "2026-12-02 23:00", "45")
    await keep(home, freezer, "2026-12-03 01:30", "90")
    await keep(home, freezer, "2026-12-04 00:05", "45")
    first = entry(hass_storage, "2026-12-02", "bed")
    second = entry(hass_storage, "2026-12-03", "bed")
    assert (first.mould_alarm, second.mould_alarm) == (0, 1)
    assert first.mould_high == pytest.approx(3600, abs=60)


# --- Y2: the guess ----------------------------------------------------------------------------


async def guessed(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Two rooms that share their air, guessed for, whose dew points fall together."""
    freezer.move_to(at("2026-12-02 20:00"))

    def air(humidity: float) -> None:
        for name in ("bed", "office"):
            home.set(f"sensor.{name}_temperature", "20.0", unit_of_measurement="°C")
            home.set(f"sensor.{name}_humidity", str(humidity), unit_of_measurement="%")

    async def steady(minutes: int, humidity: float) -> None:
        for _ in range(minutes // 5):
            air(humidity)
            await home.advance(freezer, 5 * MIN)

    def sensors(name: str) -> dict[str, str]:
        return {
            "temperature_sensor": f"sensor.{name}_temperature",
            "humidity_sensor": f"sensor.{name}_humidity",
        }

    air(50.0)
    await home.thermostat(BED, target=21.0, current=20.0)
    await home.thermostat(OFFICE, target=21.0, current=20.0)
    cfg = config(
        room("bed", BED, **sensors("bed")),
        room("office", OFFICE, **sensors("office")),
        insights={"summary": False},
        window_reminder={"guess": True, "guess_shared": [["bed", "office"]]},
        timing={"debounce": 0},
    )
    await home.start(cfg)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.cave_window_reminder"}, blocking=True
    )
    await steady(30, 50.0)
    await steady(10, 40.0)
    assert home.runtime().window_guess.opened("bed"), "the fall is one the guess sees"
    assert home.runtime().window_guess.opened("office")
    await until(home, freezer, "2026-12-03 00:05")


async def test_a_guess_the_reminder_keeps_silent_counts_once_in_its_group(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await guessed(hass, home, freezer, hass_storage)
    bed = entry(hass_storage, "2026-12-02", "bed")
    office = entry(hass_storage, "2026-12-02", "office")
    assert (bed.guess, office.guess) == (1, 0)
    assert bed.contact_open is None, "how long only from a contact"


async def test_a_guess_says_nothing_to_the_book_until_it_could_see_a_window(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """After a restart the guess has forgotten its opening: until it has heard enough, the
    window is not taken for closed, which would let the same opening count again."""
    await guessed(hass, home, freezer, hass_storage)
    await stop(hass)
    await start_again(hass, freezer, "2026-12-03 00:10")

    def open_now() -> bool | None:
        value: bool | None = home.runtime().insights.tracks["bed.openings"].value
        return value

    async def air(minutes: int) -> None:
        for _ in range(minutes):
            for name in ("bed", "office"):
                home.set(f"sensor.{name}_temperature", "20.0", unit_of_measurement="°C")
                home.set(f"sensor.{name}_humidity", "40.0", unit_of_measurement="%")
            await home.advance(freezer, MIN)

    await air(2)
    assert open_now() is None
    await air(10)
    assert open_now() is False


# --- Y7: quiet --------------------------------------------------------------------------------


async def test_the_book_has_no_entity_and_is_not_in_the_diagnostics(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await started(home, freezer, "2026-12-02 23:00")
    await contact(home, freezer, "2026-12-02 23:10", "on")
    await contact(home, freezer, "2026-12-02 23:20", "off")
    await until(home, freezer, "2026-12-03 00:05")
    assert days(hass_storage)["2026-12-02"]["rooms"]["hall"]
    registry = er.async_get(hass)
    loaded = hass.config_entries.async_entries(DOMAIN)[0]
    ids = [item.unique_id for item in er.async_entries_for_config_entry(registry, loaded.entry_id)]
    assert not [unique for unique in ids if "opening" in unique or "book" in unique]
    download = await async_get_config_entry_diagnostics(hass, loaded)
    shown = json.dumps(download, default=str)
    line = days(hass_storage)["2026-12-02"]["rooms"]["hall"]
    for found in ("openings", "contact_open", '"2026-12-02"', line, "Hall"):
        assert found not in shown, found
    # It is the same whatever the book and the insights' figures hold.
    runtime = home.runtime()
    assert (runtime._book.instance, runtime._insights.saved) != (None, None)
    monkeypatch.setattr(runtime._book, "instance", Book())
    monkeypatch.setattr(runtime._insights, "saved", None)
    assert await async_get_config_entry_diagnostics(hass, loaded) == download
