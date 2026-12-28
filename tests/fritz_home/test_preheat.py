"""The learning pre-heat in Home Assistant, on the FRITZ!-only home (concept section 5.9).

The home of ``home.yaml`` with its fake FRITZ!Box and fake time, the heating of the pairing
guide on top, with ``preheat: {}``. A room acts only once it has learnt 8 warm-ups (P7), which
takes two weeks in a home; the tests start from a state file that holds them already
(``preheat_helpers.learnt_state``). The rooms' air neither cools nor warms by itself here
(``loss_per_hour`` and ``heating_per_hour`` 0), so that the start the pre-heat computes is known
to the minute: the FRITZ! thermostats show 19.0, 18.0 and 20.0 °C, the living room's 440 19.0 °C.
The living room's comfort period begins at 08:00, the bathroom's at 06:00. 20 minutes per kelvin
learnt, 19.0 °C and a comfort temperature of 21.0 °C make the living room's lead
15 + 20 x 1.8 + 10 = 61 minutes: its pre-heat starts at 06:59.
"""

from __future__ import annotations

import itertools
import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Final
from unittest.mock import patch

import pytest
import yaml
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, ServiceCall, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.preheat import GAP_MAX, Observation, Preheat
from custom_components.cave_heating.runtime import PREHEAT_CHECKPOINT
from tests.devices.rig import MIN, SEC
from tests.fritz_home.preheat_rig import (
    iso,
    learnt,
    local,
    seeded,
    sensor,
    still_home,
    until,
    with_preheat,
)
from tests.fritz_home.rig import (
    BATHROOM,
    BEDROOM,
    DAYS,
    HEATING_WITH_SENSORS,
    HOME,
    HOME_WITH_SENSORS,
    LIVING,
    PRESENCE,
    ROOMS,
    FritzHome,
    Room,
    heating,
)

SWITCH: Final = "switch.cave_preheat"
LIVING_SENSOR: Final = "sensor.wohnzimmer_temperature"  # the 440 in the living room
LIVING_CONTACT: Final = "wohnzimmer_fenster"  # the 350's control-API ID
NOTIFICATION: Final = "cave_heating_preheat"
POLL: Final = 30 * SEC
ECO: Final = 17.5
COMFORT: Final = 21.0
AWAY: Final = 16.0
BOOST: Final = 25.0
EDITED: Final = ("10:00:00", "11:00:00")  # beyond max_lead (2 hours) from 07:05


async def preheating(
    home: FritzHome,
    hass_storage: dict[str, Any],
    tmp_path: Path,
    *,
    config: dict[str, Any] | None = None,
    path: Path = HOME,
    room_sensor: str = "",
) -> None:
    """The living room learnt and in pre-heat since 06:59; now 07:05, its one command sent and
    the mark set after it."""
    await home.start_home(
        home=still_home(tmp_path, path),
        config=config or with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING, room_sensor=room_sensor)}),
        at=(6, 30),
    )
    await home.settle()
    home.mark_sent()
    await until(home, local(7, 5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.sent(LIVING) == [("target", COMFORT)]
    home.mark_sent()


async def warmed(home: FritzHome) -> None:
    """At 07:30 the living room is at its comfort temperature: the warm-up reaches it."""
    await until(home, local(7, 30))
    await home.device(lambda: home.sim.home.set_room_temperature(LIVING.id, COMFORT))
    await home.advance(1 * MIN)


def last_warmup(home: FritzHome, room: Room = LIVING) -> dict[str, Any]:
    warmups: list[dict[str, Any]] = home.state(sensor(room)).attributes["warmups"]
    return warmups[-1]


def notified(home: FritzHome) -> list[str]:
    """The messages the pre-heat sent through ``script.cave_notify``."""
    return [
        data["message"]
        for domain, service, data in home.service_calls
        if (domain, service) == ("script", "cave_notify")
        and data.get("notification_id") == NOTIFICATION
    ]


async def reload(home: FritzHome, config: dict[str, Any]) -> None:
    """A new applied heating.yaml and ``cave_heating.reload``."""
    path = Path(home.hass.config.path("cave", ".applied", "heating.yaml"))
    text = yaml.safe_dump(config, sort_keys=False)
    await home.hass.async_add_executor_job(path.write_text, text, "utf-8")
    await home.call(DOMAIN, "reload")


async def edit_schedule(home: FritzHome, room: Room, period: tuple[str, str]) -> None:
    """Edit the room's schedule helper, as the owner does in configuration.yaml, and reload it
    (the test library reads no configuration.yaml: the reload is given its content)."""
    schedules = {}
    for other in ROOMS:
        start, end = period if other == room else other.schedule
        schedules[other.schedule_id] = {
            "name": f"{other.name} heating schedule",
            **{day: [{"from": start, "to": end}] for day in DAYS},
        }
    with patch("homeassistant.config.load_yaml_config_file", return_value={"schedule": schedules}):
        await home.call("schedule", "reload")


# --- P1, P2: when it starts, with one command --------------------------------------------------


async def test_pre_heat_starts_at_the_computed_minute_with_one_command(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """19.0 °C on the thermostat, 20 minutes per kelvin: 61 minutes before 08:00 is 06:59. It
    sends the comfort target once, and nothing more at 08:00."""
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 30),
    )
    await home.settle()
    assert home.state(SWITCH).state == "on"
    shown = home.state(sensor(LIVING))
    assert shown.state == "planned"
    assert shown.attributes["start"] == iso(local(7))  # 06:59 rounded to 5 minutes
    assert shown.attributes["lead"] == 61
    assert shown.attributes["next_comfort"] == iso(local(8))
    home.mark_sent()
    await until(home, local(6, 58) + timedelta(seconds=59))
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.sent(LIVING) == []
    await until(home, local(6, 59) + timedelta(seconds=5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.state(sensor(LIVING)).state == "preheating"
    assert home.state(f"sensor.cave_{LIVING.id}_reason").state == "preheat"
    await until(home, local(8, 5))
    assert home.sent(LIVING) == [("target", COMFORT)]
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    # The bedroom has learnt nothing and starts with its schedule.
    assert home.sent(BEDROOM) == [("target", COMFORT)]
    assert home.sent(BATHROOM) == [("target", ECO)]  # its comfort period ends at 07:00
    assert home.state(sensor(BEDROOM)).state == "learning"


# --- P10: the switch -------------------------------------------------------------------------


async def test_the_first_time_the_switch_is_off_and_every_room_that_takes_part_learns(
    home: FritzHome,
) -> None:
    """The owner's decisions 2 and 4: off when it first appears; the bedroom with
    ``preheat: false`` has no sensor. ``lead``, ``minutes_per_kelvin`` and ``warmups`` are left
    out of what the recorder stores (section 5.2)."""
    await home.start_home(config=with_preheat(bedroom={"preheat": False}))
    await home.settle()
    assert home.state(SWITCH).state == "off"
    for room in (LIVING, BATHROOM):
        shown = home.state(sensor(room))
        assert shown.state == "learning"
        assert shown.attributes["samples"] == 0
    assert home.hass.states.get(sensor(BEDROOM)) is None
    entity = home.hass.data["sensor"].get_entity(sensor(LIVING))
    assert entity._unrecorded_attributes >= {"lead", "minutes_per_kelvin", "warmups"}
    assert "start" not in entity._unrecorded_attributes


async def test_with_the_switch_off_nothing_starts_and_the_sensor_shows_the_start(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}, switch=False),
        at=(6, 30),
    )
    await home.settle()
    assert home.state(SWITCH).state == "off"
    shown = home.state(sensor(LIVING))
    assert shown.state == "off"
    assert shown.attributes["start"] == iso(local(7)), "the start it would have taken"
    home.mark_sent()
    await until(home, local(7, 59) + timedelta(seconds=55))
    assert home.sent(LIVING) == []
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.state(sensor(LIVING)).state == "off"
    await until(home, local(8, 2))
    assert home.sent(LIVING) == [("target", COMFORT)]
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")


async def test_the_switch_turned_on_starts_a_late_pre_heat_and_off_ends_it(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}, switch=False),
        at=(7, 0),
    )
    await home.settle()
    home.mark_sent()
    await home.call("switch", "turn_on", entity_id=SWITCH)
    await home.advance(10 * SEC)
    assert home.state(SWITCH).state == "on"
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    await home.call("switch", "turn_off", entity_id=SWITCH)
    await home.advance(10 * SEC)
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.sent(LIVING) == [("target", COMFORT), ("target", ECO)]
    assert home.state(sensor(LIVING)).state == "off"
    # The switch is kept across a restart (P11).
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.advance(10 * SEC)
    assert home.state(SWITCH).state == "off"


async def test_the_insights_count_a_pre_heat_as_calling_for_heat(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """I1 (concept section 5.8): the radiators are wanted on in a pre-heat, and the thermostat's
    reading of 19.0 °C lies below its target of 21.0 °C, so the room calls for heat from 06:59."""
    config = with_preheat(living_room={"preheat": True})
    config["insights"] = {}
    await home.start_home(
        home=still_home(tmp_path),
        config=config,
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 30),
    )
    calls = f"sensor.cave_{LIVING.id}_heat_call_time"
    await until(home, local(6, 58))
    before = float(home.state(calls).state)
    await until(home, local(7, 59))
    assert float(home.state(calls).state) - before == pytest.approx(1.0, abs=0.05)


# --- P3: what holds it back or ends it -------------------------------------------------------


async def away(home: FritzHome) -> None:
    await home.call("select", "select_option", entity_id="select.cave_home_mode", option="away")


async def summer(home: FritzHome) -> None:
    await home.call("select", "select_option", entity_id="select.cave_home_mode", option="off")


async def gone(home: FritzHome) -> None:
    await home.set_presence("not_home")
    await home.advance(31 * MIN)  # away_delay is 30 minutes


async def room_off(home: FritzHome) -> None:
    await home.call("climate", "turn_off", entity_id=LIVING.climate)


async def override(home: FritzHome) -> None:
    await home.call("climate", "set_temperature", entity_id=LIVING.climate, temperature=19.5)


async def dial(home: FritzHome) -> None:
    await home.turn_dial(LIVING, 19.5)


async def edited(home: FritzHome) -> None:
    await edit_schedule(home, LIVING, EDITED)


# What each condition sends of itself, the reason it gives the room, and why the pre-heat waits.
CONDITIONS: Final = {
    "away": (away, [("target", AWAY)], "away", "away"),
    "summer": (summer, [("mode", "off")], "summer", "summer"),
    "presence": (gone, [("target", AWAY)], "away", "away"),
    "room_off": (room_off, [("mode", "off")], "room_off", "room_off"),
    "override": (override, [("target", 19.5)], "override", "hand"),
    "dial": (dial, [], "override", "hand"),
}


@pytest.mark.parametrize("condition", list(CONDITIONS))
async def test_a_condition_of_p3_holds_pre_heat_back(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path, condition: str
) -> None:
    act, commands, reason, because = CONDITIONS[condition]
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 0),
    )
    await home.settle()
    home.mark_sent()
    await act(home)
    await until(home, local(7, 59) + timedelta(seconds=55))
    assert home.sent(LIVING) == commands
    assert home.at(LIVING)[2] == reason
    shown = home.state(sensor(LIVING))
    assert shown.state == "waiting"
    assert shown.attributes["because"] == because


@pytest.mark.parametrize("condition", ["away", "presence"])
async def test_away_holds_back_no_pre_heat_of_a_room_that_does_not_follow_it(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path, condition: str
) -> None:
    """``follows_away: false`` (section 5.3, row 5): the home's away is not the room's, so P3's
    away holds nothing back and the room is pre-heated as with someone home, at 06:59."""
    act = CONDITIONS[condition][0]
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True, "follows_away": False}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 0),
    )
    await home.settle()
    home.mark_sent()
    await act(home)
    await until(home, local(6, 58))
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.at(BEDROOM)[2] == "away"
    await until(home, local(7, 5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.state(sensor(LIVING)).state == "preheating"
    assert home.sent(LIVING) == [("target", COMFORT)]


async def test_a_holiday_holds_back_no_pre_heat_of_a_room_that_does_not_follow_away(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """A holiday holds the pre-heat back as away does (section 5.11), but not in a room with
    ``follows_away: false``, which the holiday does not reach (section 5.3): pre-heated at
    06:59 while the bedroom is held at the holiday temperature."""
    config = with_preheat(living_room={"preheat": True, "follows_away": False})
    config["holiday"] = {}
    await home.start_home(
        home=still_home(tmp_path),
        config=config,
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 0),
    )
    await home.settle()
    now = dt_util.utcnow()
    await home.call("datetime", "set_value", entity_id="datetime.cave_holiday_start", datetime=now)
    await home.call(
        "datetime",
        "set_value",
        entity_id="datetime.cave_holiday_end",
        datetime=now + timedelta(days=3),
    )
    await home.call("switch", "turn_on", entity_id="switch.cave_holiday")
    home.mark_sent()
    await until(home, local(6, 58))
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.at(BEDROOM)[2] == "holiday"
    await until(home, local(7, 5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.state(sensor(LIVING)).state == "preheating"
    assert home.sent(LIVING) == [("target", COMFORT)]


@pytest.mark.parametrize("condition", list(CONDITIONS))
async def test_a_condition_of_p3_ends_a_pre_heat(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path, condition: str
) -> None:
    """It ends with what the condition sends, and the warm-up it began is no sample (P5)."""
    act, commands, reason, because = CONDITIONS[condition]
    await preheating(home, hass_storage, tmp_path)
    await act(home)
    await home.advance(2 * MIN)
    assert home.at(LIVING)[2] == reason
    shown = home.state(sensor(LIVING))
    assert (shown.state, shown.attributes["because"]) == ("waiting", because)
    await until(home, local(7, 59) + timedelta(seconds=55))
    assert home.sent(LIVING) == commands
    assert last_warmup(home)["result"] == "reason"
    assert home.state(sensor(LIVING)).attributes["samples"] == 8


async def test_an_override_holds_pre_heat_off_for_that_comfort_start(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """An override that ends before the comfort start does not let pre-heat start again for it."""
    await preheating(home, hass_storage, tmp_path)
    await override(home)
    await until(home, local(7, 20))
    await home.call(DOMAIN, "resume_schedule", entity_id=LIVING.climate)
    await until(home, local(7, 30))
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.state(sensor(LIVING)).attributes["because"] == "hand"
    await until(home, local(7, 59) + timedelta(seconds=55))
    assert home.sent(LIVING) == [("target", 19.5), ("target", ECO)]
    await until(home, local(8, 2))
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")


async def test_a_schedule_edited_beyond_max_lead_ends_a_pre_heat(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await preheating(home, hass_storage, tmp_path)
    await edited(home)
    await home.advance(10 * SEC)
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.sent(LIVING) == [("target", ECO)]
    shown = home.state(sensor(LIVING))
    assert shown.state == "waiting"
    assert shown.attributes["next_comfort"] == iso(local(10))
    assert shown.attributes["start"] is None


async def test_a_boost_during_a_pre_heat_and_pre_heat_again_after_it(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await preheating(home, hass_storage, tmp_path)
    await home.call(DOMAIN, "boost", entity_id=LIVING.climate, duration="00:15:00")
    assert home.at(LIVING) == (BOOST, "boost", "boost")
    await until(home, local(7, 21))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.sent(LIVING) == [("target", BOOST), ("target", COMFORT)]
    await until(home, local(8, 5))
    assert home.sent(LIVING) == [("target", BOOST), ("target", COMFORT)]


# --- P5: a window pause ends none; a thermostat that cannot follow spoils the warm-up ----------


async def test_a_window_pause_during_a_pre_heat_and_back_to_its_target(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await preheating(
        home,
        hass_storage,
        tmp_path,
        config=with_preheat(HEATING_WITH_SENSORS),
        path=HOME_WITH_SENSORS,
        room_sensor=LIVING_SENSOR,
    )
    home.sim.home.set_window(LIVING_CONTACT, True)
    await home.advance(POLL + 1 * MIN)
    assert home.state(LIVING.window_pause).state == "on"
    assert home.sent(LIVING) == [("mode", "off")]
    # The pause ends nothing: the pre-heat runs on with the radiators off, as started.
    shown = home.state(sensor(LIVING))
    assert (shown.state, shown.attributes["start"]) == ("preheating", iso(local(7)))
    home.sim.home.set_window(LIVING_CONTACT, False)
    await home.advance(POLL + 3 * MIN)  # window_close_delay is 2 minutes
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.sent(LIVING) == [("mode", "off"), ("target", COMFORT)]
    await until(home, local(9, 5))
    assert home.sent(LIVING) == [("mode", "off"), ("target", COMFORT), ("target", ECO)]
    # The warm-up the pre-heat began ended at the pause.
    assert last_warmup(home)["result"] == "window"
    assert home.state(sensor(LIVING)).attributes["samples"] == 8


async def test_a_window_detection_entity_spoils_the_warm_up_without_insights(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """``window_detection`` is read for the pre-heat also in a home without ``insights``."""
    config = with_preheat(
        living_room={"preheat": True, "window_detection": [LIVING.open_window_detected]}
    )
    assert "insights" not in config
    await preheating(home, hass_storage, tmp_path, config=config)
    await home.device(lambda: home.sim.home.detect_open_window(LIVING.device, 10))
    await home.advance(1 * MIN)
    assert home.state(LIVING.open_window_detected).state == "on"
    await warmed(home)
    assert last_warmup(home)["result"] == "window"
    assert home.state(sensor(LIVING)).attributes["samples"] == 8


@pytest.mark.parametrize("how", ["holiday", "held"])
async def test_a_thermostat_blocked_or_held_spoils_the_warm_up_and_adds_no_command(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path, how: str
) -> None:
    await preheating(home, hass_storage, tmp_path)
    if how == "holiday":
        await home.device(lambda: home.sim.home.configure_fritzbox(holiday=True))
    else:
        await home.call(DOMAIN, "hold", entity_id=LIVING.thermostat)
    await home.advance(2 * MIN)
    assert home.thermostat_status(LIVING) == ("blocked" if how == "holiday" else "held")
    await warmed(home)
    assert last_warmup(home)["result"] == "thermostat"
    assert home.state(sensor(LIVING)).attributes["samples"] == 8
    await until(home, local(8, 5))
    assert home.sent(LIVING) == []


async def unanswered(home: FritzHome) -> None:
    """The box reports a new target only after 3 hours: the pre-heat's command, sent at 06:59,
    is unconfirmed after the 10 minutes of ``confirm_timeout_slow``, not resent."""
    await home.device(lambda: home.sim.home.configure_fritzbox(report_delay=3 * 3600))


async def offline(home: FritzHome) -> None:
    """The thermostat out of reach for a poll, then back."""
    await home.device(lambda: home.sim.home.set_online(LIVING.device, False))
    await home.advance(POLL + 5 * SEC)
    assert home.thermostat_status(LIVING) == "unavailable"
    await home.device(lambda: home.sim.home.set_online(LIVING.device, True))


async def removed(home: FritzHome) -> None:
    """The thermostat's entity gone from Home Assistant for a moment."""
    home.hass.states.async_remove(LIVING.thermostat)
    await home.advance(1 * SEC)
    assert home.thermostat_status(LIVING) == "missing"


@pytest.mark.parametrize(
    ("how", "act", "status"),
    [("before", unanswered, "unresponsive"), ("during", offline, "ok"), ("during", removed, "ok")],
    ids=["unresponsive", "unavailable", "missing"],
)
async def test_a_thermostat_unresponsive_unavailable_or_missing_spoils_the_warm_up(
    home: FritzHome,
    hass_storage: dict[str, Any],
    tmp_path: Path,
    how: str,
    act: Callable[[FritzHome], Awaitable[None]],
    status: str,
) -> None:
    """Also when the thermostat is back before the room reaches its comfort temperature (P5)."""
    config = with_preheat(living_room={"preheat": True})
    config["timing"] = {"resend_attempts": 0, "confirm_timeout_slow": "00:10:00"}
    await home.start_home(
        home=still_home(tmp_path),
        config=config,
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 30),
    )
    await home.settle()
    if how == "before":
        await act(home)
    await until(home, local(7, 5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    if how == "during":
        await act(home)
    await until(home, local(7, 25))
    assert home.thermostat_status(LIVING) == status
    await warmed(home)
    assert last_warmup(home)["result"] == "thermostat"
    assert home.state(sensor(LIVING)).attributes["samples"] == 8


# --- P4, P10: which rooms take part, and on what ---------------------------------------------


async def test_a_room_whose_schedule_is_an_input_boolean_takes_no_part(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    async def before(home: FritzHome) -> None:
        assert await async_setup_component(
            home.hass, "input_boolean", {"input_boolean": {"living_heat": {"initial": False}}}
        )
        await seeded(hass_storage, {LIVING: learnt(LIVING)})(home)

    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"schedule": "input_boolean.living_heat"}),
        before_heating=before,
        at=(6, 30),
    )
    await home.settle()
    assert home.hass.states.get(sensor(LIVING)) is None
    assert home.state(sensor(BEDROOM)).state == "learning"
    home.mark_sent()
    await until(home, local(7, 59))
    assert home.sent(LIVING) == []


async def test_a_room_without_a_room_sensor_learns_and_waits_unless_it_is_told_to_act(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 30),
    )
    await home.settle()
    shown = home.state(sensor(LIVING))
    assert shown.state == "waiting"
    assert shown.attributes["because"] == "no_room_sensor"
    assert shown.attributes["basis"] == "thermostats"
    assert shown.attributes["samples"] == 8
    home.mark_sent()
    await until(home, local(7, 59) + timedelta(seconds=55))
    assert home.sent(LIVING) == []
    await until(home, local(8, 2))
    assert home.sent(LIVING) == [("target", COMFORT)]
    # It learns: the comfort start began a warm-up on the thermostats' reading.
    assert home.state(sensor(LIVING)).attributes["warmups"][-1]["basis"] == "thermostats"


async def test_a_reload_keeps_the_samples_and_a_room_sensor_added_forgets_them(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """The living room of the second example, first without its 440: it learnt on its
    thermostat. A reload of the same file keeps that; one that gives the room its
    ``temperature_sensor`` starts it again, learning on the sensor."""
    without = with_preheat(
        HEATING_WITH_SENSORS,
        living_room={"temperature_sensor": None, "humidity_sensor": None, "preheat": True},
    )
    await home.start_home(
        home=still_home(tmp_path, HOME_WITH_SENSORS),
        config=without,
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(5, 0),
    )
    await home.settle()
    before = home.state(sensor(LIVING))
    assert (before.state, before.attributes["samples"]) == ("waiting", 8)
    await reload(home, without)
    await home.advance(10 * SEC)
    after = home.state(sensor(LIVING))
    assert (after.state, after.attributes["samples"]) == ("waiting", 8)
    assert after.attributes["warmups"] == before.attributes["warmups"]
    await reload(home, with_preheat(HEATING_WITH_SENSORS))
    await home.advance(10 * SEC)
    shown = home.state(sensor(LIVING))
    assert shown.state == "learning"
    assert shown.attributes["basis"] == "room_sensor"
    assert shown.attributes["samples"] == 0
    assert shown.attributes["warmups"] == []
    home.mark_sent()
    await until(home, local(7, 59))
    assert home.sent(LIVING) == []


async def test_a_restart_during_a_pre_heat_runs_it_on_without_a_command(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await preheating(home, hass_storage, tmp_path)
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    assert await home.hass.config_entries.async_unload(entry.entry_id)
    run = hass_storage[STORAGE_KEY]["data"]["preheat"]["rooms"][LIVING.id]["run"]
    assert run["comfort_start"] == iso(local(8))
    home.freezer.tick(timedelta(minutes=2))
    assert await home.hass.config_entries.async_setup(entry.entry_id)
    await home.settle()
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.state(sensor(LIVING)).state == "preheating"
    assert home.state(SWITCH).state == "on"
    kept = entry.runtime_data._serialize()["preheat"]
    assert (kept["switch"], kept["rooms"][LIVING.id]["run"]) == (True, run)
    await until(home, local(8, 5))
    assert home.sent(LIVING) == []
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")


async def test_a_state_file_read_in_part_keeps_the_rest_and_the_heating_starts(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """Values of the living room's stored state that cannot be read are left out, and it still
    pre-heats on its 8 samples; the bathroom's state is no longer its own and it learns again
    (P11)."""
    seed = seeded(hass_storage, {LIVING: learnt(LIVING), BATHROOM: learnt(BATHROOM)})

    async def before(home: FritzHome) -> None:
        await seed(home)
        stored = hass_storage[STORAGE_KEY]["data"]["preheat"]
        stored["proofs"] = "none"
        stored["home_next"] = 7
        living = stored["rooms"][LIVING.id]
        living["warmups"].append({"start": "yesterday"})
        living["samples"] = {"x": 1}
        living["run"] = {"comfort_start": 7}
        living["own"] = [1, 2]
        living["late_list"] = "late"
        living["doubt"] = "nonsense"
        living["usual"] = "never"
        living["held_for"] = "soon"
        stored["rooms"][BATHROOM.id]["identity"] = None

    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}, bathroom={"preheat": True}),
        before_heating=before,
        at=(6, 30),
    )
    await home.settle()
    shown = home.state(sensor(LIVING))
    assert (shown.state, shown.attributes["samples"]) == ("planned", 8)
    assert shown.attributes["start"] == iso(local(7))
    learning = home.state(sensor(BATHROOM))
    assert (learning.state, learning.attributes["samples"]) == ("learning", 0)
    home.mark_sent()
    await until(home, local(6, 59) + timedelta(seconds=5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")
    assert home.sent(LIVING) == [("target", COMFORT)]


def broken(*_args: Any, **_kwargs: Any) -> Any:
    raise RuntimeError("broken")


# Each part of the pre-heat that the runtime calls; each failing in turn.
PARTS: Final = (
    "restore",
    "plan",
    "observe",
    "take_notifications",
    "attributes",
    "next_deadline",
    "to_dict",
    "stop",
)


@pytest.mark.parametrize("part", PARTS)
async def test_a_failing_pre_heat_leaves_the_heating_on_its_schedule(
    home: FritzHome,
    hass_storage: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    part: str,
) -> None:
    """Whatever part of the pre-heat fails, the heating sets up, follows its schedule, ends a
    boost on time and reloads; the room shows no problem (P11; concept section 5.9: the pre-heat
    never stops the heating)."""
    seed = seeded(hass_storage, {LIVING: learnt(LIVING)}, switch=False)

    async def before(home: FritzHome) -> None:
        await seed(home)
        monkeypatch.setattr(Preheat, part, broken)

    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=before,
        at=(6, 30),
    )
    await home.settle()
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.hass.states.get(sensor(LIVING)) is not None
    home.mark_sent()
    await until(home, local(7))
    await home.call(DOMAIN, "boost", entity_id=LIVING.climate, duration="00:15:00")
    assert home.at(LIVING) == (BOOST, "boost", "boost")
    await until(home, local(7, 16))
    assert home.at(LIVING) == (ECO, "eco", "eco")
    await until(home, local(8, 1))
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")
    assert home.sent(LIVING) == [("target", BOOST), ("target", ECO), ("target", COMFORT)]
    assert home.problem_of(LIVING) == ("off", [])
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    assert await home.hass.config_entries.async_reload(entry.entry_id)
    await home.advance(10 * SEC)
    assert home.at(LIVING) == (COMFORT, "comfort", "comfort")


async def test_a_restore_that_fails_half_way_starts_the_pre_heat_afresh(
    home: FritzHome,
    hass_storage: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The restore read the living room's 8 samples and the switch, then failed: nothing of
    what it read is kept; the rooms learn again and the switch is off, as the first time."""
    seed = seeded(hass_storage, {LIVING: learnt(LIVING)})
    read = Preheat.restore

    def half(self: Preheat, data: object, now: datetime) -> None:
        read(self, data, now)
        raise RuntimeError("broken half-way")

    async def before(home: FritzHome) -> None:
        await seed(home)
        monkeypatch.setattr(Preheat, "restore", half)

    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=before,
        at=(6, 30),
    )
    await home.settle()
    shown = home.state(sensor(LIVING))
    assert (shown.state, shown.attributes["samples"]) == ("learning", 0)
    assert home.state(SWITCH).state == "off"
    home.mark_sent()
    await until(home, local(8, 1))
    assert home.sent(LIVING) == [("target", COMFORT)]


async def test_a_failing_next_moment_is_asked_again_5_minutes_later(
    home: FritzHome,
    hass_storage: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the pre-heat cannot say when it is due next, the controller evaluates again 5
    minutes later. The living room learnt 30 minutes per kelvin: its pre-heat is due at 06:41
    (15 + 30 x 1.8 + 10 = 79 minutes before 08:00) and starts at most 5 minutes late, not at
    07:00, when the bathroom's comfort period ends and would wake the controller anyway."""
    seed = seeded(hass_storage, {LIVING: learnt(LIVING, rates=[30.0] * 8)})

    async def before(home: FritzHome) -> None:
        await seed(home)
        monkeypatch.setattr(Preheat, "next_deadline", broken)

    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=before,
        at=(6, 30),
    )
    await home.settle()
    assert home.at(LIVING) == (ECO, "eco", "eco")
    await until(home, local(6, 46) + timedelta(seconds=5))
    assert home.at(LIVING) == (COMFORT, "comfort", "preheat")


async def test_the_running_day_is_in_the_state_file_within_the_hour(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """The living room's comfort period lengthened to 08:00-14:00: from 10:00 its shortfall
    counts (P4), which changes nothing else the state file has to keep at once, and every hour
    the state file has the count (P11), so a stop without a word loses at most an hour of it."""
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}, switch=False),
        at=(6, 30),
    )
    await home.settle()
    await edit_schedule(home, LIVING, ("08:00:00", "14:00:00"))
    for hour in (11, 12, 13):
        await until(home, local(hour, 30))
        stored = hass_storage[STORAGE_KEY]["data"]["preheat"]["rooms"][LIVING.id]["day_hist"]
        assert sum(stored.values()) == pytest.approx((hour - 10) * 3600, abs=120)


async def test_the_hourly_checkpoint_reads_every_room_of_a_quiet_home(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #115: the pre-heat counts no gap longer than ``GAP_MAX`` between two readings of a
    room, and relies on the controller's hourly checkpoint for a quiet room. Nothing changes in
    this home from 09:21 to 14:00, with ``switch.cave_preheat`` off; the living room's comfort
    period runs from 08:00 to 14:00. Its readings come at most ``PREHEAT_CHECKPOINT`` apart, and
    its settled time from 10:00 counts in full (P4)."""
    readings: list[datetime] = []
    observe = Preheat.observe

    def recorded(self: Preheat, room_id: str, now: datetime, observation: Observation) -> None:
        if room_id == LIVING.id:
            readings.append(now)
        observe(self, room_id, now, observation)

    monkeypatch.setattr(Preheat, "observe", recorded)
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}, switch=False),
        at=(6, 30),
    )
    await home.settle()
    assert home.state(SWITCH).state == "off"
    await edit_schedule(home, LIVING, ("08:00:00", "14:00:00"))
    await until(home, local(13, 59))
    quiet = [moment for moment in readings if moment >= local(9, 30)]
    assert len(quiet) >= 4
    gaps = [after - before for before, after in itertools.pairwise(readings)]
    assert max(gaps) <= PREHEAT_CHECKPOINT < GAP_MAX
    preheat = home.hass.config_entries.async_entries(DOMAIN)[0].runtime_data.preheat
    settled = sum(preheat.rooms[LIVING.id].day_hist.values())
    assert settled == pytest.approx(3 * 3600, abs=120), "10:00 to 13:00, the last checkpoint"


async def test_a_clock_stepped_back_re_arms_the_hourly_checkpoint(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #122, 2. The quiet home above, its clock stepped back by 3 hours at 13:30, when
    the living room's warm-up has ended (not reached, its air keeps its temperature): a
    warm-up discarded at the step would change what the state file keeps, and take the
    checkpoint anyway. The last checkpoint then lies after the clock, and the next one more
    than 3 hours ahead: the hourly reading of every room stopped until the clock got there
    again. Now the first evaluation after the step, here at a change of the presence's
    attributes, takes the checkpoint again, and the room is read at least hourly from then on
    (P11)."""
    readings: list[datetime] = []
    observe = Preheat.observe

    def recorded(self: Preheat, room_id: str, now: datetime, observation: Observation) -> None:
        if room_id == LIVING.id:
            readings.append(now)
        observe(self, room_id, now, observation)

    monkeypatch.setattr(Preheat, "observe", recorded)
    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}, switch=False),
        at=(6, 30),
    )
    await home.settle()
    await edit_schedule(home, LIVING, ("08:00:00", "14:00:00"))
    await until(home, local(13, 30))
    preheat = home.hass.config_entries.async_entries(DOMAIN)[0].runtime_data.preheat
    assert preheat.rooms[LIVING.id].running is None
    assert preheat.rooms[LIVING.id].warmups[-1].result == "not_reached"
    home.freezer.move_to(local(10, 30))
    home.hass.states.async_set(PRESENCE, "home", {"source_type": "router"})
    await home.hass.async_block_till_done()
    stepped = dt_util.utcnow()
    await until(home, local(13, 0))
    after = [moment for moment in readings if moment >= stepped]
    assert after
    gaps = [later - before for before, later in itertools.pairwise([stepped, *after])]
    assert max(gaps) <= PREHEAT_CHECKPOINT, gaps
    assert local(13, 0) - after[-1] <= PREHEAT_CHECKPOINT


async def test_a_reload_reads_heat_hours_in_home_assistant_s_new_time_zone(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """``heat_hours`` from 07:30 move the 06:59 start to 07:30, local time. The owner changes
    Home Assistant's time zone (an hour ahead of the test's) and reloads: still 07:30, now the
    new zone's (P6, P11)."""
    config = with_preheat(living_room={"preheat": True})
    config["preheat"] = {"heat_hours": "07:30-23:00"}
    await home.start_home(
        home=still_home(tmp_path),
        config=config,
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING)}),
        at=(6, 0),
    )
    await home.settle()
    shown = home.state(sensor(LIVING))
    assert (shown.state, shown.attributes["start"]) == ("planned", iso(local(7, 30)))
    await home.hass.config.async_set_time_zone("America/Denver")
    await edit_schedule(home, LIVING, LIVING.schedule)  # the schedule in the new zone
    await reload(home, config)
    await home.advance(10 * SEC)
    shown = home.state(sensor(LIVING))
    assert shown.attributes["next_comfort"] == iso(local(8))
    assert (shown.state, shown.attributes["start"]) == ("planned", iso(local(7, 30)))


async def test_the_diagnostics_hold_the_warm_ups_and_the_pre_heat_that_runs(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """P12: downloaded locally, as the state file keeps them; plain JSON. Of each warm-up the
    download leaves out its moments, whether someone came home and the comfort start it served,
    which it has none of then; the pre-heat that runs keeps its comfort start."""
    await preheating(home, hass_storage, tmp_path)
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    data = await async_get_config_entry_diagnostics(home.hass, entry)
    living = data["preheat"]["rooms"][LIVING.id]
    assert living["sample_starts"] == "**REDACTED**"
    kept = entry.runtime_data.diagnostics()["preheat"]["rooms"][LIVING.id]
    warmups = [*living["samples"], *living["warmups"], living["running"]]
    assert len(warmups) == len([*kept["samples"], *kept["warmups"], kept["running"]]) >= 9
    for key in ("came_home", "comfort_start", "start", "ended", "confirmed", "first_rise"):
        assert {warmup[key] for warmup in warmups} == {"**REDACTED**"}
    assert {warmup["came_home"] for warmup in [*kept["samples"], *kept["warmups"]]} == {False}
    assert living["running"]["t0"] == kept["running"]["t0"]
    assert living["run"]["comfort_start"] == iso(local(8))
    assert data["preheat"]["switch"] is True
    json.dumps(data)


async def test_a_reload_without_preheat_removes_its_entities_and_its_decisions(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    await preheating(home, hass_storage, tmp_path)
    await reload(home, heating())
    await home.advance(10 * SEC)
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.sent(LIVING) == [("target", ECO)]
    registry = er.async_get(home.hass)
    assert home.hass.states.get(SWITCH) is None
    assert registry.async_get(SWITCH) is None
    for room in ROOMS:
        assert home.hass.states.get(sensor(room)) is None
        assert registry.async_get(sensor(room)) is None
    await until(home, local(8, 5))
    assert home.sent(LIVING) == [("target", ECO), ("target", COMFORT)]
    assert "preheat" not in hass_storage[STORAGE_KEY]["data"]


async def test_preheat_put_back_after_a_pre_heat_was_cut_short_learns_anew(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """P10: what was stored is forgotten, and the switch is off as when it first appears. It has
    the name the person gave it."""
    await preheating(home, hass_storage, tmp_path)
    registry = er.async_get(home.hass)
    registry.async_update_entity(SWITCH, name="Mine")
    await reload(home, heating())
    await reload(home, with_preheat(living_room={"preheat": True}))
    await home.advance(10 * SEC)
    assert home.at(LIVING) == (ECO, "eco", "eco")
    assert home.sent(LIVING) == [("target", ECO)]
    assert home.state(SWITCH).state == "off"
    assert (found := registry.async_get(SWITCH)) is not None
    assert found.name == "Mine"
    assert home.state(sensor(LIVING)).attributes["samples"] == 0
    entry = home.hass.config_entries.async_entries(DOMAIN)[0]
    stored = entry.runtime_data._serialize()["preheat"]
    assert (stored["switch"], stored["rooms"][LIVING.id]["run"]) == (False, None)
    await until(home, local(8, 5))
    assert home.sent(LIVING) == [("target", ECO), ("target", COMFORT)]


async def test_a_home_without_preheat_has_no_entity_of_it(home: FritzHome) -> None:
    await home.start_home()
    await home.settle()
    registry = er.async_get(home.hass)
    created = {entry.entity_id for entry in registry.entities.values()}
    assert not {entity_id for entity_id in created if "preheat" in entity_id}
    # Its one switch comes with ``presence`` (concept section 5.21, Z2).
    switches = [e for e in home.hass.states.async_entity_ids("switch") if "cave" in e]
    assert switches == ["switch.cave_on_our_way"]


# --- P9: what it tells, and how often the sensor writes --------------------------------------


async def test_the_notifications_once_each(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """The living room ready, not yet told; the bathroom's warm-ups scatter: one message each,
    and not again the next day."""
    scattered = [10.0, 40.0, 12.0, 38.0, 9.0, 41.0, 11.0, 39.0]
    seed = seeded(
        hass_storage,
        {LIVING: learnt(LIVING, told=False), BATHROOM: learnt(BATHROOM, rates=scattered)},
    )

    async def before(home: FritzHome) -> None:
        async def notify(_call: ServiceCall) -> None:
            """``script.cave_notify``; the rig records the call."""

        home.hass.services.async_register("script", "cave_notify", notify)
        await seed(home)

    await home.start_home(
        home=still_home(tmp_path),
        config=with_preheat(living_room={"preheat": True}, bathroom={"preheat": True}),
        before_heating=before,
        at=(10, 0),
    )
    await home.settle()
    messages = notified(home)
    assert len(messages) == 2
    ready = next(message for message in messages if message.startswith("Wohnzimmer"))
    assert "learnt the room from 8 warm-ups, about 20 minutes per kelvin" in ready
    doubtful = next(message for message in messages if message.startswith("Bad"))
    assert "doubtful (scatter)" in doubtful
    assert home.state(sensor(BATHROOM)).state == "doubtful"
    assert home.state(sensor(BATHROOM)).attributes["because"] == "scatter"
    await home.advance(26 * 60 * MIN)
    assert notified(home) == messages


async def test_the_sensor_writes_a_moving_start_at_most_every_5_minutes(
    home: FritzHome, hass_storage: dict[str, Any], tmp_path: Path
) -> None:
    """The 440 shows the living room swinging by 0.1 K every minute, which moves the planned
    start across a 5-minute step and back: one state at most every 5 minutes, and at most 30 for
    the comfort start."""
    await home.start_home(
        home=still_home(tmp_path, HOME_WITH_SENSORS),
        config=with_preheat(HEATING_WITH_SENSORS),
        before_heating=seeded(hass_storage, {LIVING: learnt(LIVING, room_sensor=LIVING_SENSOR)}),
        at=(6, 0),
    )
    await home.settle()
    written: list[tuple[datetime, str, Any]] = []

    @callback
    def record(event: Event[Any]) -> None:
        if event.data["entity_id"] == sensor(LIVING) and event.data["new_state"] is not None:
            new = event.data["new_state"]
            written.append((dt_util.utcnow(), new.state, new.attributes.get("start")))

    home.hass.bus.async_listen(EVENT_STATE_CHANGED, record)
    # 19.0 and 18.9 °C: leads of 61 and 63 minutes, starts 06:59 and 06:57, so 07:00 and 06:55.
    for minute in range(40):
        home.sim.home.set_room_temperature(LIVING.id, 19.0 if minute % 2 else 18.9)
        await home.advance(1 * MIN)
    planned = [entry for entry in written if entry[1] == "planned"]
    assert {entry[2] for entry in planned} == {iso(local(7)), iso(local(6, 55))}
    assert 2 <= len(planned) <= 9
    for before, after in itertools.pairwise(planned):
        assert after[0] - before[0] >= timedelta(minutes=5)
    await until(home, local(8, 1))
    assert len(written) <= 30
