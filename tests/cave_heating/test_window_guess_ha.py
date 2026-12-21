"""The open window guessed from the room sensor in Home Assistant (concept section 5.10, W13 to
W20).

The rules themselves are tested in ``test_window_guess.py`` and on the recordings in
``test_window_guess_recordings.py``; the FRITZ! home's acceptance is in ``tests/fritz_home``. Here
the controller runs them on a fake thermostat and stand-in sensors: a contact that wins also while
it is unavailable, a restart that keeps nothing, a reload, the leaving message, a sensor gone stale,
nothing sent to the thermostat and nothing counted by the insights. The room's dew point is moved
through its humidity at 20 °C: from 50 % (9.3 °C) to 44 % (7.4 °C) is a fall of 1.9 K. Every test
starts at 07:12 in Europe/Berlin.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, ServiceCall

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room

MIN = timedelta(minutes=1)
ZONE = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 7, 7, 12, tzinfo=ZONE)
TRV = "climate.bad_heizung"
CONTACT = "binary_sensor.bad_fenster_window"
TEMPERATURE = "sensor.bad_temperature"
HUMIDITY = "sensor.bad_humidity"
PHONE = "device_tracker.phone"
KEY = "cave_heating_window_bathroom"
TIMING = {"debounce": 0}


@pytest.fixture(autouse=True)
async def berlin(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """07:12 on a Monday in Europe/Berlin."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)


class Notes:
    """``script.cave_notify`` and the persistent notifications, recorded in order."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

        async def notify(call: ServiceCall) -> None:
            self.calls.append(("notify", dict(call.data)))

        async def dismiss(call: ServiceCall) -> None:
            self.calls.append(("dismiss", dict(call.data)))

        hass.services.async_register("script", "cave_notify", notify)
        hass.services.async_register("persistent_notification", "dismiss", dismiss)

    def sent(self, notification_id: str = KEY) -> list[dict[str, Any]]:
        return [
            data
            for kind, data in self.calls
            if kind == "notify" and data["notification_id"] == notification_id
        ]

    def dismissed(self) -> list[str]:
        return [data["notification_id"] for kind, data in self.calls if kind == "dismiss"]

    def cleared(self) -> list[dict[str, Any]]:
        return [data for kind, data in self.calls if kind == "clear"]


@pytest.fixture
def notes(hass: HomeAssistant) -> Notes:
    return Notes(hass)


@pytest.fixture
def clear_script(hass: HomeAssistant, notes: Notes) -> None:
    """``script.cave_notify_clear`` of the notification package, recorded with the others."""

    async def clear(call: ServiceCall) -> None:
        notes.calls.append(("clear", dict(call.data)))

    hass.services.async_register("script", "cave_notify_clear", clear)


def heating(*, reminder: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    """The guest bathroom with its thermostat and room sensor, and the guess on."""
    keys = {
        "name": "Bad",
        "temperature_sensor": TEMPERATURE,
        "humidity_sensor": HUMIDITY,
        **fields.pop("bathroom", {}),
    }
    bathroom = room("bathroom", TRV, **keys)
    return config(
        bathroom,
        window_reminder={"guess": True} if reminder is None else reminder,
        timing=TIMING,
        **fields,
    )


def air(home: FakeHome, humidity: float) -> None:
    home.set(TEMPERATURE, "20.0", unit_of_measurement="°C")
    home.set(HUMIDITY, str(humidity), unit_of_measurement="%")


async def started(home: FakeHome, cfg: dict[str, Any]) -> FakeThermostat:
    """The heating on, the room's air at 50 %, the thermostat at the room's comfort."""
    air(home, 50.0)
    trv = await home.thermostat(TRV, target=21.0, current=20.0)
    await home.start(cfg)
    trv.commands.clear()
    return trv


async def steady(
    home: FakeHome, freezer: FrozenDateTimeFactory, minutes: int, humidity: float
) -> None:
    """The air stays as it is; the sensor reports every 10 minutes."""
    for _ in range(minutes // 10):
        air(home, humidity)
        await home.advance(freezer, 10 * MIN)


async def guessed_open(home: FakeHome, freezer: FrozenDateTimeFactory) -> None:
    """30 minutes at 50 %, then 44 %: the guess notifies 3 minutes later."""
    await steady(home, freezer, 30, 50.0)
    air(home, 44.0)
    await home.advance(freezer, 5 * MIN)


async def test_the_guess_notifies_sends_no_command_and_counts_nothing(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W16 and W19: one notification; no command to the thermostat, no window pause, and the
    insights have no window time for the room; the switch's rooms stay empty (W10)."""
    trv = await started(home, heating(insights={}))
    await guessed_open(home, freezer)
    (sent,) = notes.sent()
    assert sent["title"] == "Window may be open"
    assert "copy" not in sent, "pushed"
    assert trv.sent == []
    assert home.state("binary_sensor.cave_bathroom_window_open").state == "off"
    assert hass.states.get("sensor.cave_bathroom_window_open_time") is None
    assert home.state("switch.cave_window_reminder").attributes["rooms"] == []
    assert home.state("sensor.cave_bathroom_reason").state == "comfort"


async def test_a_contact_wins_also_while_it_is_unavailable(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    home.set(CONTACT, "unavailable")
    await started(home, heating(bathroom={"windows": [CONTACT]}))
    assert home.runtime().window_guess is None
    await guessed_open(home, freezer)
    await steady(home, freezer, 30, 44.0)
    assert notes.calls == []


async def test_a_restart_keeps_nothing_and_begins_nothing_in_its_first_five_minutes(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    notes: Notes,
    hass_storage: dict[str, Any],
) -> None:
    """W20: nothing of the guess in the state file; its notification is not shown again; the
    readings begin at the start."""
    await started(home, heating())
    await guessed_open(home, freezer)
    assert len(notes.sent()) == 1
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage[STORAGE_KEY]["data"]
    assert "guess" not in str(stored), "nothing of the guess is kept"
    freezer.tick(MIN)
    air(home, 50.0)  # the air is back up at the start
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(notes.sent()) == 1, "not shown again"
    air(home, 44.0)
    await home.advance(freezer, 4 * MIN)
    assert len(notes.sent()) == 1, "nothing begins in the first 5 minutes"
    await home.advance(freezer, 2 * MIN)
    assert len(notes.sent()) == 2, "then the fall from the start's level counts"


async def test_the_readings_begin_when_home_assistant_has_finished_starting(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The real start: nothing is read while Home Assistant starts; once it has started, the
    sensors' states are the first readings, and a fall from them counts after 5 minutes."""
    hass.set_state(CoreState.not_running)
    await started(home, heating())
    air(home, 44.0)  # while starting: not read
    await home.advance(freezer, 10 * MIN)
    air(home, 50.0)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    await home.advance(freezer, MIN)
    air(home, 44.0)
    await home.advance(freezer, 3 * MIN)
    assert notes.calls == []
    await home.advance(freezer, 2 * MIN)
    assert len(notes.sent()) == 1, "the start's 50 % is the level"


async def test_a_reload_keeps_the_room_and_one_without_the_guess_removes_its_notification(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    await started(home, heating())
    await steady(home, freezer, 30, 50.0)
    await home.reload(heating(bathroom={"name": "Bad oben"}))
    air(home, 44.0)
    await home.advance(freezer, 5 * MIN)
    (sent,) = notes.sent()
    assert sent["message"].startswith("Bad oben: the air in the room has become drier")
    await home.reload(heating(reminder={"guess": False}))
    assert notes.dismissed() == [KEY]
    assert home.runtime().window_guess is None
    await home.reload(heating(reminder={"guess": True}))
    air(home, 40.0)
    await home.advance(freezer, 4 * MIN)
    assert len(notes.sent()) == 1, "guessed for anew: nothing for 5 minutes"
    await home.advance(freezer, 2 * MIN)
    assert len(notes.sent()) == 2, "the readings at the reload (44 %) are the level"


async def test_leaving_names_no_guessed_room(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W18: the leaving message names the rooms with a contact ``on``, not a guessed opening."""
    home.set(PHONE, "home")
    await started(home, heating(presence=[PHONE], away_delay="00:10:00"))
    await guessed_open(home, freezer)
    home.set(PHONE, "not_home")
    await home.advance(freezer, 20 * MIN)
    assert notes.sent("cave_heating_windows_away") == []


async def test_a_stale_sensor_removes_the_notification_without_a_message(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    cfg = heating()
    cfg["timing"] = {**TIMING, "sensor_stale": "00:30:00"}
    await started(home, cfg)
    await guessed_open(home, freezer)
    assert len(notes.sent()) == 1
    # The same readings reported again for an hour: the states do not change (Home Assistant
    # only marks them reported), the device is heard from (section 5.4), and it is not stale.
    for _ in range(6):
        for entity_id, value in ((TEMPERATURE, "20.0"), (HUMIDITY, "44.0")):
            state = hass.states.get(entity_id)
            assert state is not None
            hass.states.async_set(entity_id, value, state.attributes)
        await home.advance(freezer, 10 * MIN)
    assert notes.dismissed() == []
    await home.advance(freezer, 15 * MIN)  # 25 minutes after the last report
    assert notes.dismissed() == []
    await home.advance(freezer, 10 * MIN)
    assert notes.dismissed() == [KEY]
    assert len(notes.sent()) == 1, "without a message"


async def test_a_room_switched_off_gets_no_notification_then_or_later(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W5 and W16: the room switched ``off`` for a long airing; the guess begins and sends
    nothing, also not once the room is switched on again while the opening goes on."""
    await started(home, heating())
    await hass.services.async_call(
        "climate",
        "set_hvac_mode",
        {"entity_id": "climate.cave_bathroom", "hvac_mode": "off"},
        blocking=True,
    )
    await guessed_open(home, freezer)
    assert home.runtime().window_guess.tracks["bathroom"].opening is not None
    await hass.services.async_call(
        "climate",
        "set_hvac_mode",
        {"entity_id": "climate.cave_bathroom", "hvac_mode": "heat"},
        blocking=True,
    )
    await steady(home, freezer, 30, 44.0)
    assert notes.sent() == []


# --- the copy on the phone (W8, W16) --------------------------------------------------------------


async def guessed_closed(home: FakeHome, freezer: FrozenDateTimeFactory, humidity: float) -> None:
    """The air turns moister again: the median rises by more than ``guess_recover``."""
    air(home, humidity)
    await home.advance(freezer, 5 * MIN)


@pytest.mark.usefixtures("clear_script")
async def test_the_notification_carries_its_tag_and_the_closing_clears_it_on_the_phone(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The room's id goes to the script as the phone app's tag; when the guess sees the window
    closed (W15), script.cave_notify_clear removes it by that id from the UI and by that tag
    from the phone, and nothing else is sent."""
    await started(home, heating())
    await guessed_open(home, freezer)
    (sent,) = notes.sent()
    assert sent["tag"] == KEY
    await guessed_closed(home, freezer, 47.0)
    assert home.runtime().window_guess.tracks["bathroom"].opening is None
    assert notes.cleared() == [{"notification_id": KEY, "tag": KEY}]
    assert notes.dismissed() == [], "the script removes it from the UI"
    assert len(notes.sent()) == 1, "the closing is not a notification"


@pytest.mark.usefixtures("clear_script")
async def test_an_opening_held_back_by_the_30_minutes_clears_nothing_when_it_closes(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W16's spacing: a second opening within 30 minutes of the last notification sends none,
    so its closing has nothing to clear on the phone."""
    await started(home, heating())
    await guessed_open(home, freezer)
    await guessed_closed(home, freezer, 47.0)
    assert len(notes.cleared()) == 1
    air(home, 41.0)
    await home.advance(freezer, 5 * MIN)
    assert home.runtime().window_guess.tracks["bathroom"].opening is not None, "guessed again"
    assert len(notes.sent()) == 1, "within 30 minutes of the last: no notification"
    await guessed_closed(home, freezer, 46.0)
    assert home.runtime().window_guess.tracks["bathroom"].opening is None
    assert len(notes.cleared()) == 1, "nothing was sent, so nothing is cleared"
    assert notes.dismissed() == []


@pytest.mark.usefixtures("clear_script")
async def test_an_opening_held_back_by_the_switch_clears_nothing_when_it_closes(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W5: with the switch off the opening sends nothing, and its closing nothing either."""
    await started(home, heating())
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.cave_window_reminder"}, blocking=True
    )
    await guessed_open(home, freezer)
    assert home.runtime().window_guess.tracks["bathroom"].opening is not None
    await guessed_closed(home, freezer, 47.0)
    assert home.runtime().window_guess.tracks["bathroom"].opening is None
    assert notes.calls == []


async def test_without_the_clear_script_the_closing_removes_it_from_the_ui(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """A notification package without script.cave_notify_clear: the closing dismisses the
    persistent notification as before, and the phone keeps its copy."""
    await started(home, heating())
    await guessed_open(home, freezer)
    await guessed_closed(home, freezer, 47.0)
    assert notes.dismissed() == [KEY]
    assert notes.cleared() == []


async def test_rooms_that_share_their_air_hold_each_other_and_a_reload_keeps_the_openings(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """W16a through the controller: the room's name and the watched room's name in the text, the
    watched room's opening held while the heated room's is notified, a reload keeping both."""
    sensors = {"temperature_sensor": "sensor.dining_room_temperature"}
    watched = [
        {
            "id": "dining_room",
            "name": "Dining Room",
            **sensors,
            "humidity_sensor": "sensor.dining_room_humidity",
        }
    ]

    def shared(**fields: Any) -> dict[str, Any]:
        cfg = heating(reminder={"guess": True, "guess_shared": [["bathroom", "dining_room"]]})
        return {**cfg, "watched_rooms": watched, **fields}

    def dining(humidity: float) -> None:
        home.set("sensor.dining_room_temperature", "20.0", unit_of_measurement="°C")
        home.set("sensor.dining_room_humidity", str(humidity), unit_of_measurement="%")

    dining(50.0)
    await started(home, shared())
    for _ in range(3):
        air(home, 50.0)
        dining(50.0)
        await home.advance(freezer, 10 * MIN)
    air(home, 44.0)
    await home.advance(freezer, 5 * MIN)
    (sent,) = notes.sent()
    assert sent["message"].endswith(
        "if a window is open here or in Dining Room, close it once the room is aired."
    )
    await home.reload(shared())
    dining(44.0)
    await home.advance(freezer, 10 * MIN)
    assert notes.sent("cave_heating_window_dining_room") == []
    assert len(notes.sent()) == 1


async def test_the_text_names_a_watched_room_that_is_not_guessed_for(
    home: FakeHome, freezer: FrozenDateTimeFactory, notes: Notes
) -> None:
    """The names of the file's watched rooms reach the guess, not only those of guessed rooms."""
    watched = [
        {
            "id": "pantry",
            "name": "Pantry Room",
            "temperature_sensor": "sensor.pantry_temperature",
            "humidity_sensor": "sensor.pantry_humidity",
            "window_reminder": False,
        }
    ]
    cfg = heating(reminder={"guess": True, "guess_shared": [["bathroom", "pantry"]]})
    home.set("sensor.pantry_temperature", "20.0", unit_of_measurement="°C")
    home.set("sensor.pantry_humidity", "50.0", unit_of_measurement="%")
    await started(home, {**cfg, "watched_rooms": watched})
    await guessed_open(home, freezer)
    (sent,) = notes.sent()
    assert sent["message"].endswith(
        "if a window is open here or in Pantry Room, close it once the room is aired."
    )
