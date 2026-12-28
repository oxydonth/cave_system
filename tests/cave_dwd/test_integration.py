"""The weather warnings in Home Assistant (concept section 22), through Home Assistant's own DWD
integration with answers in the service's format."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.core import Context, CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockUser, async_fire_time_changed, async_mock_service

from custom_components.cave_dwd.reader import KIND_OF_CODE, KINDS

from .rig import CELL, ENTITY, REGION, Home, Service, at, service, warning

STORE = "cave_dwd"
SENSOR_ISSUES = ("dwd_entry", "dwd_region", "dwd_sensor_disabled", "dwd_sensor_names")
RECIPIENTS = "version: 1\nrecipients:\n  - notify.phone_one\n  - notify.phone_two\n"


@pytest.fixture
def weather() -> Iterator[Service]:
    with service() as fake:
        yield fake


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory, weather: Service) -> Home:
    return Home(hass, freezer, weather)


def issues(hass: HomeAssistant) -> set[str]:
    return {issue_id for domain, issue_id in ir.async_get(hass).issues if domain == "cave_dwd"}


def notifications(hass: HomeAssistant) -> dict[str, Any]:
    return dict(persistent_notification._async_get_or_create_notifications(hass))


def storm(level: int, start: int, end: int, day: int = 1, **more: Any) -> dict[str, Any]:
    return warning(52, level, at(day, start), at(day, end), **more)


async def test_every_code_is_read_with_its_kind(home: Home) -> None:
    await home.start(at(1, 8))
    codes = [*KIND_OF_CODE, 21, 57, 246]
    await home.poll(*(warning(code, 1, at(1, 14), at(1, 20)) for code in codes))
    found = home.attribute("warnings")
    assert len(found) == len(codes)
    assert sorted(w["kind"] for w in found) == sorted(
        KIND_OF_CODE.get(code, "other") for code in codes
    )
    assert home.state == "1"


# Rule U1: the level from which each kind takes part in a message.
THRESHOLD = {
    "storm": 2,
    "thunderstorm": 2,
    "rain": 2,
    "ice": 2,
    "frost": 2,
    "heat": 1,
    "snow": 3,
    "thaw": 3,
    "other": 3,
}
CODE = {
    "storm": 51,
    "thunderstorm": 31,
    "rain": 61,
    "ice": 84,
    "frost": 22,
    "heat": 247,
    "snow": 70,
    "thaw": 88,
    "other": 59,
}


@pytest.mark.parametrize("advance", [False, True], ids=["firm", "advance"])
@pytest.mark.parametrize("level", [1, 2, 3, 4])
@pytest.mark.parametrize("kind", KINDS)
async def test_every_level_gives_a_message_or_none(
    home: Home, kind: str, level: int, advance: bool
) -> None:
    await home.start(at(1, 8))
    await home.poll(warning(CODE[kind], level, at(1, 13), at(1, 20), advance=advance))
    assert len(home.calls) == (1 if level >= THRESHOLD[kind] else 0)
    ((found),) = home.attribute("warnings")
    assert (found["kind"], found["level"], found["advance"]) == (kind, level, advance)
    assert home.state == ("0" if advance else str(level))


async def test_what_is_no_warning_leaves_the_good_one_beside_it(home: Home) -> None:
    await home.start(at(1, 8))
    await home.poll(
        warning(98, 3, at(1, 13), at(1, 20)),
        warning(99, 3, at(1, 13), at(1, 20)),
        warning(52, 3, at(1, 13), at(1, 13)),  # a cancellation
        warning(52, 3, at(1, 13), at(1, 20), headline="AUFHEBUNG der UNWETTERWARNUNG"),
        warning(61, 3, at(1, 13), at(1, 20)),
    )
    ((found),) = home.attribute("warnings")
    assert found["kind"] == "rain"
    ((message),) = home.messages
    assert message.startswith("Heavy rain, severe weather, today 13:00 to 20:00.")


async def test_the_example_of_a_storm(home: Home) -> None:
    home.hass.states.async_set("sensor.cave_open_windows", "0", {"rooms": []})
    await home.start(at(1, 10))
    hint = "No open window is known."

    await home.poll(warning(55, 3, at(2, 12), at(2, 23), advance=True))
    assert home.messages == [f"Storm, advance information, tomorrow 12:00 to 23:00. {hint}"]
    home.calls.clear()

    # A storm of the same kind from now on.
    one = storm(1, 8, 14, day=2)
    two = storm(2, 14, 20, day=2)
    await home.poll(one, two, now=at(2, 5, 30))
    assert home.calls == []
    await home.go(at(2, 7, 59))
    assert home.calls == []
    await home.go(at(2, 8))
    assert home.messages == [f"Storm, marked weather, today 14:00 to 20:00. {hint}"]
    home.calls.clear()

    two = storm(2, 13, 23, day=2)
    await home.poll(two, now=at(2, 10))
    assert home.calls == []
    assert home.attribute("warnings")[0]["end"].startswith("2030-07-02T23:00")

    three = warning(52, 3, at(3, 4), at(3, 6))
    await home.poll(two, three, now=at(2, 16))
    assert home.calls == []
    await home.go(at(2, 20, 59))
    assert home.calls == []
    await home.go(at(2, 21))
    assert home.messages == [f"Storm, severe weather, tomorrow 04:00 to 06:00. {hint}"]
    assert home.calls[0].data["notification_id"] == "cave_dwd_storm"
    home.calls.clear()

    four = warning(52, 4, at(3, 4), at(3, 6))
    await home.poll(four, now=at(3, 2, 10))
    assert home.messages == [f"Storm, extreme weather, today 04:00 to 06:00. {hint}"]
    home.calls.clear()

    assert home.cleared == []
    await home.go(at(3, 6))
    assert [call.data["tag"] for call in home.cleared] == ["cave_dwd_storm"]
    home.cleared.clear()

    await home.poll(warning(52, 2, at(3, 10), at(3, 12)), now=at(3, 9))
    await home.go(at(3, 10))
    assert (home.calls, home.cleared) == ([], [])
    assert home.state == "2"


async def test_the_tv_is_asked_once_for_a_firm_level_three_and_four(
    home: Home,
) -> None:
    await home.start(at(1, 8), RECIPIENTS)
    for code, level in ((52, 3), (61, 4)):
        await home.poll(warning(code, level, at(1, 13), at(1, 20)))
        first, second = home.calls
        assert first.data["tv"] is True
        assert "tv" not in second.data
        assert [first.data["notify_service"], second.data["notify_service"]] == [
            "notify.phone_one",
            "notify.phone_two",
        ]
        home.calls.clear()
    await home.poll(
        warning(84, 2, at(1, 13), at(1, 20)),
        warning(247, 1, at(1, 13), at(1, 20)),
        warning(22, 4, at(1, 13), at(1, 20), advance=True),
    )
    assert len(home.calls) == 6
    assert not any("tv" in call.data for call in home.calls)


async def test_the_windows_are_named_and_one_opened_later_sends_nothing(home: Home) -> None:
    rooms = [
        {"id": "a", "name": "Room A", "source": "contact"},
        {"id": "b", "name": "Room B", "source": "guess"},
    ]
    home.hass.states.async_set("sensor.cave_open_windows", "2", {"rooms": rooms})
    home.hass.states.async_set("input_select.cave_message_language", "Deutsch")
    await home.start(at(1, 12))
    await home.poll(storm(3, 13, 20))
    assert home.calls[0].data["title"] == "Wetterwarnung"
    assert home.messages == [
        "Sturm, Unwetter, heute 13:00 bis 20:00 Uhr. Schließe das Fenster: Room A. "
        "Vielleicht ist ein Fenster offen: Room B."
    ]
    home.hass.states.async_set("sensor.cave_open_windows", "3", {"rooms": [*rooms, *rooms]})
    await home.poll(storm(3, 13, 20))
    await home.go(at(1, 13))
    assert len(home.calls) == 1


# --- without the service (rule U7) ------------------------------------------------------------


async def test_a_service_away_for_an_hour_and_a_day(home: Home, weather: Service) -> None:
    await home.start(at(1, 8))
    await home.poll()
    assert (home.state, home.attribute("service")) == ("0", "ok")

    weather.down = True
    await home.poll(now=at(1, 8, 15))
    assert home.attribute("service") == "unreachable"
    await home.go(at(1, 10, 59))
    assert home.state == "0"
    await home.go(at(1, 11, 1))
    assert home.state == "unknown"
    assert home.attribute("as_of").startswith("2030-07-01T08:00")
    await home.go(at(2, 8))
    assert home.state == "unknown"
    assert home.calls == []

    weather.down = False
    await home.poll(now=at(2, 8, 30))
    assert (home.state, home.attribute("service")) == ("0", "ok")


async def test_a_service_away_during_a_warning_says_and_repeats_nothing(
    home: Home, weather: Service
) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(3, 9, 20))
    assert len(home.calls) == 1

    weather.down = True
    await home.poll(now=at(1, 9))
    await home.go(at(1, 13))
    # A known firm warning still holds: not unknown.
    assert home.state == "3"
    assert home.attribute("service") == "unreachable"
    weather.down = False
    await home.poll(storm(3, 9, 20), now=at(1, 14))
    await home.poll(storm(3, 9, 20))
    assert len(home.calls) == 1
    assert home.cleared == []


async def test_a_warning_known_before_the_service_left_is_sent_by_the_clock(
    home: Home, weather: Service
) -> None:
    await home.start(at(1, 1))
    await home.poll(storm(3, 18, 20))
    weather.down = True
    await home.poll(now=at(1, 2))
    await home.go(at(1, 12))
    assert len(home.calls) == 1
    await home.go(at(1, 20))
    assert len(home.cleared) == 1


async def test_a_warning_without_an_end_leaves_the_old_state_and_no_fresh_look(
    home: Home,
) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(2, 9, 12))
    await home.poll(warning(52, 3, at(1, 9), None), now=at(1, 8, 30))
    assert home.attribute("service") == "ok"
    await home.go(at(1, 9))
    assert home.attribute("service") == "unreachable"
    assert [w["level"] for w in home.attribute("warnings")] == [2]
    await home.go(at(1, 12, 1))
    assert home.state == "unknown"


async def test_a_stuck_advance_sensor_does_not_hide_a_new_current_warning(home: Home) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(2, 9, 12))
    assert len(home.calls) == 1
    # Advance information without an end: its sensor is no longer updated.
    endless = warning(52, 3, at(1, 20), None, advance=True)
    severe = warning(52, 4, at(1, 9), at(1, 13))
    await home.poll(severe, endless, now=at(1, 8, 30))
    await home.go(at(1, 8, 32))
    assert [call.data["notification_id"] for call in home.calls] == ["cave_dwd_storm"] * 2
    assert home.state == "4"
    # A warning taken back while only one sensor answers takes nothing away.
    await home.poll(endless, now=at(1, 8, 45))
    await home.poll(endless, now=at(1, 9))
    await home.go(at(1, 9, 2))
    assert (home.state, home.cleared) == ("4", [])
    # It was no good read: the service counts as unreachable in time.
    await home.go(at(1, 9, 1 + 45))
    assert home.attribute("service") == "unreachable"
    assert home.attribute("as_of").startswith("2030-07-01T08:00")
    assert len(home.calls) == 2
    # Once both answer again, what is gone is taken away.
    await home.poll(now=at(1, 10))
    await home.poll()
    assert (home.state, home.attribute("service")) == ("0", "ok")
    assert [call.data["notification_id"] for call in home.cleared] == ["cave_dwd_storm"]


@pytest.mark.parametrize("between", ["nothing", "cave_dwd anew", "the DWD's integration anew"])
async def test_a_stuck_sensor_hides_no_warning_after_a_short_outage(
    home: Home, weather: Service, between: str
) -> None:
    await home.start(at(1, 8))
    await home.poll()
    endless = warning(52, 3, at(1, 20), None, advance=True)
    await home.poll(endless, now=at(1, 8, 15))
    # One failed request: both sensors are unavailable.
    weather.down = True
    await home.poll(now=at(1, 8, 30))
    assert home.attribute("service") == "unreachable"
    weather.down = False
    # Back: only the current warnings' sensor can write its state.
    await home.poll(endless, warning(52, 4, at(1, 9), at(1, 13)), now=at(1, 8, 45))
    if between != "nothing":
        entry = home.entry if between == "cave_dwd anew" else home.dwd
        assert await home.hass.config_entries.async_reload(entry.entry_id)
        await home.hass.async_block_till_done()
    found = home.hass.states.get("sensor.dwd_advance")
    assert found is not None
    assert found.state == "unavailable"
    # A minute after the read at the latest; a fresh start reads after its own minute.
    await home.go(at(1, 8, 47))
    assert [call.data["notification_id"] for call in home.calls] == ["cave_dwd_storm"]
    await home.go(at(1, 8, 55))
    assert (len(home.calls), home.cleared) == (1, [])
    assert home.attribute("service") == "unreachable"
    assert [w["level"] for w in home.attribute("warnings")] == [4]


async def test_an_outage_of_both_sensors_reads_nothing(home: Home, weather: Service) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(3, 9, 20))
    weather.down = True
    await home.poll(now=at(1, 8, 15))
    known = home.attribute("warnings")
    await home.go(at(1, 8, 30))
    assert home.attribute("warnings") == known
    assert (len(home.calls), home.cleared) == (1, [])


async def test_a_warning_extended_while_a_sensor_is_stuck_is_known_once(home: Home) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(2, 9, 12))
    endless = warning(52, 3, at(1, 20), None, advance=True)
    await home.poll(storm(2, 9, 14), endless, now=at(1, 8, 30))
    await home.go(at(1, 8, 32))
    assert [(w["level"], w["end"][11:16]) for w in home.attribute("warnings")] == [(2, "14:00")]


async def test_a_new_answer_of_both_sensors_is_not_read_from_one_first(home: Home) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(3, 9, 20))
    # The two sensors change one after the other within one answer: a message made in between
    # would still name the end of the warning that this answer replaces.
    await home.poll(storm(4, 9, 12), now=at(1, 8, 15))
    assert "12:00" in home.messages[-1]
    assert "20:00" not in home.messages[-1]


async def test_after_a_restart_without_the_service_a_sent_message_still_ends(
    home: Home, weather: Service, hass_storage: dict[str, Any]
) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE,
        "data": {
            "events": [
                {
                    "kind": "storm",
                    "sent": 4,
                    "start": "2030-07-01T07:00:00+00:00",
                    "end": "2030-07-01T10:00:00+00:00",
                    "told_end": "2030-07-01T10:00:00+00:00",
                    "told_start": "2030-07-01T07:00:00+00:00",
                    "told_peak": "2030-07-01T07:00:00+00:00",
                    "severe_at": "2030-07-01T06:00:00+00:00",
                    "slot": 1,
                    "gone": None,
                    "missing": 0,
                    "unsure": False,
                }
            ]
        },
    }
    weather.down = True
    await home.start(at(1, 11), dwd=False)
    weather.down = False
    await home.add_dwd()
    weather.down = True
    assert home.state == "unknown"
    await home.go(at(1, 11, 59))
    assert home.cleared == []
    await home.go(at(1, 12))
    assert [call.data["tag"] for call in home.cleared] == ["cave_dwd_storm"]
    assert home.calls == []


async def test_nothing_is_judged_before_home_assistant_has_started(home: Home) -> None:
    home.hass.set_state(CoreState.starting)
    await home.start(at(1, 8))
    await home.poll(storm(3, 9, 20))
    assert home.calls == []
    assert home.state == "unknown"
    home.hass.bus.async_fire("homeassistant_started")  # the event alone is no start
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert home.calls == []
    assert home.state == "unknown"
    home.hass.set_state(CoreState.running)
    home.hass.bus.async_fire("homeassistant_started")
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert len(home.calls) == 1


async def test_a_reload_and_a_stop_after_storing_repeat_nothing(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start(at(1, 8))
    stored: list[Any] = []

    async def notify(call: Any) -> None:
        stored.append(json.loads(json.dumps(hass_storage[STORE]["data"])))
        raise RuntimeError("stopped here")

    home.hass.services.async_register("script", "cave_notify", notify)
    await home.poll(storm(2, 9, 20))
    # Stored before the call, so a stop during it never repeats the message.
    ((data),) = stored
    assert data["events"][0]["sent"] == 3
    home.calls = async_mock_service(home.hass, "script", "cave_notify")
    assert await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.hass.async_block_till_done(wait_background_tasks=True)
    await home.poll(storm(2, 9, 20))
    assert home.calls == []
    assert home.state == "2"


async def test_the_end_clears_both_phones_also_when_one_fails(home: Home) -> None:
    await home.start(at(1, 8), RECIPIENTS)
    await home.poll(storm(3, 9, 12))
    cleared: list[str] = []

    async def clear(call: Any) -> None:
        cleared.append(call.data["notify_service"])
        if call.data["notify_service"] == "notify.phone_one":
            raise RuntimeError("phone is gone")

    home.hass.services.async_register("script", "cave_notify_clear", clear)
    await home.go(at(1, 12))
    assert cleared == ["notify.phone_one", "notify.phone_two"]


# --- the set-up (rule U10) --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "issue"),
    [
        ({"region_device_tracker": "abc"}, "dwd_region"),
        ({"region_identifier": "Stadt Zzyzxingen"}, "dwd_region"),
    ],
)
async def test_a_wrong_region_reads_nothing_until_corrected(
    home: Home, data: dict[str, str], issue: str
) -> None:
    home.write("version: 1\n")
    home.hass.states.async_set("device_tracker.phone", "home", {"latitude": 1, "longitude": 1})
    await home.start(at(1, 8), dwd=False)
    registry = er.async_get(home.hass)
    tracker = registry.async_get_or_create(
        "device_tracker", "test", "phone", suggested_object_id="phone"
    )
    if "region_device_tracker" in data:
        data = {"region_device_tracker": tracker.id}
    await home.add_dwd(data)
    await home.go(at(1, 8, 1))
    assert issues(home.hass) >= {issue}
    assert (home.state, home.attribute("service")) == ("unknown", "missing")
    assert home.attribute("warnings") == []

    assert home.dwd is not None
    home.hass.config_entries.async_update_entry(home.dwd, data={"region_identifier": CELL})
    await home.hass.config_entries.async_reload(home.dwd.entry_id)
    await home.poll(now=at(1, 8, 2))
    await home.go(at(1, 8, 3))
    assert issue not in issues(home.hass)
    assert home.attribute("service") == "ok"


async def test_no_entry_and_two_entries(home: Home) -> None:
    await home.start(at(1, 8), dwd=False)
    assert issues(home.hass) == {"dwd_entry"}
    assert home.attribute("service") == "missing"
    first = await home.add_dwd()
    await home.go(at(1, 8, 1))
    assert issues(home.hass) == set()
    await home.add_dwd({"region_identifier": "111111111"}, unique_id="111111111", rename=False)
    await home.go(at(1, 8, 2))
    assert issues(home.hass) == {"dwd_entry"}
    assert home.attribute("service") == "missing"
    assert home.dwd is not None
    await home.hass.config_entries.async_remove(home.dwd.entry_id)
    home.dwd = first
    await home.go(at(1, 8, 3))
    assert issues(home.hass) == set()


async def test_a_disabled_sensor(home: Home) -> None:
    await home.start(at(1, 8))
    registry = er.async_get(home.hass)
    registry.async_update_entity("sensor.dwd_advance", disabled_by=er.RegistryEntryDisabler.USER)
    await home.go(at(1, 8, 1))
    assert issues(home.hass) == {"dwd_sensor_disabled"}
    assert home.attribute("service") == "missing"
    registry.async_update_entity("sensor.dwd_advance", disabled_by=None)
    await home.go(at(1, 8, 2))
    assert issues(home.hass) == set()


async def test_other_names_are_read_and_reported(home: Home) -> None:
    await home.start(at(1, 8), dwd=False)
    await home.add_dwd(rename=False)
    await home.poll(storm(3, 9, 20))
    await home.go(at(1, 8, 1))
    assert issues(home.hass) == {"dwd_sensor_names"}
    assert home.state == "3"
    registry = er.async_get(home.hass)
    assert home.dwd is not None
    for item in er.async_entries_for_config_entry(registry, home.dwd.entry_id):
        short = "current" if item.unique_id.endswith("current_warning_level") else "advance"
        registry.async_update_entity(item.entity_id, new_entity_id=f"sensor.dwd_{short}")
    await home.go(at(1, 8, 2))
    await home.poll(storm(3, 9, 20))
    assert issues(home.hass) == set()
    assert home.state == "3"


# --- the actions ------------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
async def test_the_test_action_sends_a_message_and_changes_nothing(
    home: Home, hass_storage: dict[str, Any], kind: str
) -> None:
    await home.start(at(1, 8), RECIPIENTS)
    before = home.hass.states.get(ENTITY)
    stored = hass_storage.get(STORE)

    await home.hass.services.async_call(
        "cave_dwd", "test", {"kind": kind, "level": 3}, blocking=True
    )

    first, second = home.calls
    assert first.data["title"] == "Test: weather warning"
    assert first.data["notification_id"] == first.data["tag"] == "cave_dwd_test"
    assert first.data["tv"] is True
    assert "tv" not in second.data
    assert "severe weather" in first.data["message"]
    assert home.hass.states.get(ENTITY) == before
    assert hass_storage.get(STORE) == stored


@pytest.mark.parametrize(
    "data", [{"kind": "storm", "level": 2}, {"kind": "storm", "level": 4, "advance": True}]
)
async def test_the_test_action_asks_the_tv_only_as_a_warning_does(
    home: Home, data: dict[str, Any]
) -> None:
    await home.start(at(1, 8))
    await home.hass.services.async_call("cave_dwd", "test", data, blocking=True)
    ((call),) = home.calls
    assert "tv" not in call.data


async def test_the_actions_are_for_administrators(
    home: Home, hass_read_only_user: MockUser
) -> None:
    await home.start(at(1, 8))
    context = Context(user_id=hass_read_only_user.id)
    for name, data in (("reload", {}), ("test", {"kind": "storm"})):
        with pytest.raises(Unauthorized):
            await home.hass.services.async_call(
                "cave_dwd", name, data, blocking=True, context=context
            )
    assert home.calls == []


async def test_only_the_two_scripts_are_ever_called(home: Home) -> None:
    await home.start(at(1, 8), RECIPIENTS)
    called: list[tuple[str, str]] = []

    @callback
    def note(event: Event[Any]) -> None:
        called.append((event.data["domain"], event.data["service"]))

    home.hass.bus.async_listen("call_service", note)
    await home.poll(storm(3, 9, 12), warning(247, 1, at(1, 11), at(1, 19)))
    await home.go(at(1, 12))
    await home.poll()
    await home.poll()
    await home.go(at(2, 12))
    assert set(called) == {("script", "cave_notify"), ("script", "cave_notify_clear")}


@pytest.mark.parametrize("broken", ["missing", "failing"])
async def test_without_a_working_script_a_warning_is_shown_and_removed_in_the_ui(
    home: Home, broken: str
) -> None:
    """U11: without the scripts, or when every call fails, Home Assistant's own notifications
    show the warning, once, and lose it when it has ended."""
    assert await async_setup_component(home.hass, "persistent_notification", {})
    await home.start(at(1, 8), RECIPIENTS, stub=False)
    if broken == "failing":

        async def fails(_call: Any) -> None:
            raise RuntimeError("off")

        home.hass.services.async_register("script", "cave_notify", fails)
        home.hass.services.async_register("script", "cave_notify_clear", fails)
    called: list[tuple[str, str]] = []

    @callback
    def note(event: Event[Any]) -> None:
        if event.data["domain"] != "script":
            called.append((event.data["domain"], event.data["service"]))

    home.hass.bus.async_listen("call_service", note)

    await home.poll(storm(3, 9, 12))

    ((notification_id, shown),) = notifications(home.hass).items()
    assert notification_id == "cave_dwd_storm"
    assert shown["title"] == "Weather warning"
    assert shown["message"].startswith("Storm, severe weather, today")
    await home.go(at(1, 12))
    assert notifications(home.hass) == {}
    assert called == [
        ("persistent_notification", "create"),
        ("persistent_notification", "dismiss"),
    ]


# --- the region (rule U12) --------------------------------------------------------------------


async def test_the_region_is_nowhere_but_in_home_assistants_own_entry(
    home: Home, hass_storage: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.cave_dwd")
    home.hass.states.async_set("sensor.cave_open_windows", "0", {"rooms": []})
    # The names that hold the region stay: the entities are not renamed.
    await home.start(at(1, 8), RECIPIENTS, dwd=False)
    await home.add_dwd(rename=False)
    await home.go(at(1, 8, 1))
    assert f"sensor.stadt_{REGION.lower()}_current_warning_level" in {
        state.entity_id for state in home.hass.states.async_all()
    }
    await home.poll(storm(3, 9, 12), warning(61, 2, at(1, 9), None))
    await home.poll(storm(3, 9, 12))
    home.service.down = True
    await home.poll()
    home.service.down = False

    async def fail(call: Any) -> None:
        raise RuntimeError(f"{REGION} {CELL}")

    home.hass.services.async_register("script", "cave_notify_clear", fail)
    await home.go(at(1, 12))
    assert home.dwd is not None
    home.hass.config_entries.async_update_entry(home.dwd, data={"region_identifier": REGION})
    await home.go(at(1, 12, 1))

    ours = [r for r in caplog.records if r.name.startswith("custom_components.cave_dwd")]
    assert any(r.levelno == logging.DEBUG for r in ours)
    assert any(r.levelno == logging.WARNING for r in ours)
    found = [
        "\n".join(r.getMessage() for r in ours),
        "\n".join(str(r.exc_info) for r in ours),
        json.dumps(hass_storage.get(STORE)),
        str(home.hass.states.get(ENTITY)),
        str([dict(c.data) for c in (*home.calls, *home.cleared)]),
        str(
            [
                (i.translation_key, i.translation_placeholders)
                for (domain, _), i in ir.async_get(home.hass).issues.items()
                if domain == "cave_dwd"
            ]
        ),
    ]
    assert home.calls
    for text in found:
        assert REGION.lower() not in text.lower()
        assert CELL not in text


def test_the_integration_has_no_diagnostics_of_its_own() -> None:
    folder = Path(__file__).parents[2] / "custom_components" / "cave_dwd"
    assert not (folder / "diagnostics.py").exists()


# --- a home without it ------------------------------------------------------------------------


async def test_a_home_without_the_file_has_nothing(home: Home) -> None:
    await home.start(at(1, 8), None)
    assert home.hass.states.get(ENTITY) is None
    await home.poll(storm(3, 9, 12))
    await home.go(at(1, 9))
    assert home.calls == []
    assert issues(home.hass) == set()


async def test_an_invalid_file_is_reported_and_starts_nothing(home: Home) -> None:
    await home.start(at(1, 8), "version: 1\nrecipients: everyone\n")
    assert issues(home.hass) == {"applied_file_invalid"}
    assert home.hass.states.get(ENTITY) is None
    home.write("version: 1\n")
    await home.hass.services.async_call("cave_dwd", "reload", {}, blocking=True)
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert home.hass.states.get(ENTITY) is not None
    assert "applied_file_invalid" not in issues(home.hass)


async def test_the_warnings_are_not_recorded_and_a_removed_file_removes_the_entity(
    home: Home,
) -> None:
    from custom_components.cave_dwd.sensor import WarningsSensor

    assert WarningsSensor._unrecorded_attributes == frozenset({"warnings", "lines"})
    await home.start(at(1, 8))
    home.write(None)
    assert await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.hass.async_block_till_done()
    assert home.hass.states.get(ENTITY) is None
    await home.go(at(1, 8) + timedelta(minutes=5))
    assert home.calls == []


# --- answers from the future (rule U7) --------------------------------------------------------


async def test_a_stamp_far_ahead_is_taken_and_holds_back_nothing(
    home: Home, weather: Service
) -> None:
    await home.start(at(1, 8))
    await home.poll()
    weather.skew = timedelta(days=70 * 365)
    await home.poll(storm(4, 9, 20), now=at(1, 8, 15))
    assert (home.state, home.attribute("service")) == ("4", "ok")
    assert len(home.calls) == 1
    weather.skew = timedelta()
    await home.poll(now=at(1, 8, 30))
    assert (home.state, home.attribute("service")) == ("0", "ok")


async def test_a_stamp_that_never_changes_is_no_news(home: Home, weather: Service) -> None:
    await home.start(at(1, 8))
    weather.stamp = at(31, 8)
    await home.poll()
    for minute in (15, 30, 45):
        await home.poll(now=at(1, 8, minute))
    await home.go(at(1, 8, 46))
    assert home.attribute("service") == "unreachable"
    await home.go(at(1, 11, 1))
    assert home.state == "unknown"


@pytest.mark.parametrize(
    ("skew", "service"),
    [
        # The server's clock is an hour slow: every answer lies ahead of it.
        (timedelta(hours=1), "ok"),
        # An hour fast: every answer looks an hour old, and the warnings are taken all the same.
        (timedelta(hours=-1), "unreachable"),
    ],
)
async def test_a_server_clock_off_by_an_hour_still_warns(
    home: Home, weather: Service, skew: timedelta, service: str
) -> None:
    weather.skew = skew
    await home.start(at(1, 8))
    await home.poll()
    await home.poll(storm(3, 9, 20), now=at(1, 8, 15))
    assert (home.state, home.attribute("service")) == ("3", service)
    assert len(home.calls) == 1


async def test_a_clock_put_back_takes_the_next_answer(home: Home, weather: Service) -> None:
    """The library takes the server's own clock when the service's time cannot be read: after
    that clock was put right, what is stored lies ahead."""
    await home.start(at(1, 14))
    await home.poll()
    home.freezer.move_to(at(1, 8))
    # The controller's own minute timer counts seconds that pass; here it is asked directly.
    home.entry.runtime_data.async_request_step()
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert home.attribute("service") == "unreachable"
    assert home.state == "unknown"
    await home.poll(storm(3, 9, 20), now=at(1, 8, 1))
    assert (home.state, home.attribute("service")) == ("3", "ok")
    assert len(home.calls) == 1


async def test_a_clock_put_back_leaves_the_minute_running(home: Home, weather: Service) -> None:
    """Issue #255: the timer of the clock's minutes waits for the minute the wrong clock expected;
    the timer of every 60 seconds runs on and shows what holds now."""
    await home.start(at(1, 14))
    await home.poll()
    assert home.attribute("service") == "ok"
    # Every timer is run below, the DWD integration's own poll with it: the service answers with
    # the answer it gave before, so only the controller's clock can notice the correction.
    weather.stamp = at(1, 14, 0) + timedelta(seconds=1)
    home.freezer.move_to(at(1, 8))
    async_fire_time_changed(home.hass, at(1, 8), fire_all=True)
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert home.attribute("service") == "unreachable"
    assert home.state == "unknown"


async def test_one_empty_answer_is_one_with_the_clock_slow(home: Home, weather: Service) -> None:
    """The two sensors change one after the other: half an answer is none."""
    weather.skew = timedelta(minutes=25)
    await home.start(at(1, 8))
    await home.poll(storm(4, 9, 20))
    await home.poll(now=at(1, 8, 15))
    assert home.cleared == []
    await home.poll(now=at(1, 8, 30))
    assert [call.data["tag"] for call in home.cleared] == ["cave_dwd_storm"]


async def test_a_stored_event_of_an_earlier_form_does_not_stop_the_start(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "minor_version": 1,
        "key": STORE,
        "data": {"events": [{"kind": "storm", "sent": 4}]},
    }
    await home.start(at(1, 8))
    await home.poll(storm(3, 9, 20))
    assert home.state == "3"
    assert len(home.calls) == 1


# --- two reads are two answers (rule U6) ------------------------------------------------------


async def test_one_empty_answer_and_time_passing_takes_nothing_away(home: Home) -> None:
    await home.start(at(1, 8))
    await home.poll(storm(2, 9, 20))
    await home.poll(now=at(1, 8, 15))
    for minute in range(16, 29, 3):  # the DWD's integration asks again only after 15 minutes
        await home.go(at(1, 8, minute))
    assert home.cleared == []
    await home.poll(now=at(1, 8, 29))
    assert [call.data["tag"] for call in home.cleared] == ["cave_dwd_storm"]


# --- sending, and a reload while it runs ------------------------------------------------------


async def test_a_reload_while_messages_are_sent_loses_none(home: Home) -> None:
    await home.start(at(1, 8))
    sending, release = asyncio.Event(), asyncio.Event()
    said: list[str] = []

    async def notify(call: Any) -> None:
        sending.set()
        await release.wait()
        said.append(call.data["tag"])

    home.hass.services.async_register("script", "cave_notify", notify)
    home.freezer.move_to(at(1, 8, 1))
    home.service.warnings = [storm(3, 9, 20), warning(84, 3, at(1, 9), at(1, 20))]
    assert home.dwd is not None
    poll = home.hass.async_create_task(home.dwd.runtime_data.async_refresh())
    await asyncio.wait_for(sending.wait(), 5)
    reload = home.hass.async_create_task(home.hass.config_entries.async_reload(home.entry.entry_id))
    for _ in range(20):
        await asyncio.sleep(0)
    release.set()
    await poll
    await reload
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert sorted(said) == ["cave_dwd_ice", "cave_dwd_storm"]


async def test_a_severe_message_counts_as_sent_only_once_it_was(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    """A stop between the two tells it again, under the same id: better twice than not at all."""
    await home.start(at(1, 8))
    stored: list[list[bool]] = []

    def unsure() -> list[bool]:
        return [e["unsure"] for e in hass_storage.get(STORE, {}).get("data", {}).get("events", [])]

    async def notify(call: Any) -> None:
        stored.append(unsure())

    home.hass.services.async_register("script", "cave_notify", notify)
    await home.poll(storm(3, 9, 20))
    assert stored == [[True]]
    assert unsure() == [False]


async def _seconds_pass(home: Home, done: Callable[[], bool]) -> None:
    """The loop's clock is the frozen one, so seconds are made to pass, two minutes at most;
    the real pauses are for the threads the DWD's integration asks in."""
    for _ in range(1200):
        if done():
            return
        time.sleep(0.001)  # noqa: ASYNC251
        home.freezer.tick(timedelta(seconds=0.1))
        await asyncio.sleep(0)


async def test_a_script_that_hangs_holds_up_neither_the_others_nor_the_next_store(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start(at(1, 8))
    hangs, said = asyncio.Event(), []

    async def notify(call: Any) -> None:
        if call.data["tag"] == "cave_dwd_storm":
            await hangs.wait()
        said.append(call.data["tag"])

    home.hass.services.async_register("script", "cave_notify", notify)
    home.freezer.move_to(at(1, 8, 1))
    home.service.warnings = [storm(3, 9, 20), warning(84, 3, at(1, 9), at(1, 20))]
    assert home.dwd is not None
    poll = home.hass.async_create_task(home.dwd.runtime_data.async_refresh())
    await _seconds_pass(home, lambda: said == ["cave_dwd_ice"])
    await poll
    assert said == ["cave_dwd_ice"]


async def test_a_step_that_outlived_its_stop_writes_nothing(
    home: Home, hass_storage: dict[str, Any]
) -> None:
    await home.start(at(1, 8))
    sending, release = asyncio.Event(), asyncio.Event()

    async def notify(call: Any) -> None:
        sending.set()
        await release.wait()

    home.hass.services.async_register("script", "cave_notify", notify)
    home.freezer.move_to(at(1, 8, 1))
    home.service.warnings = [storm(3, 9, 20)]
    assert home.dwd is not None
    old = home.entry.runtime_data
    poll = home.hass.async_create_task(home.dwd.runtime_data.async_refresh())
    await asyncio.wait_for(sending.wait(), 5)
    stop = home.hass.async_create_task(old.async_stop())
    await _seconds_pass(home, stop.done)
    assert stop.done(), "it gave up after STOP_WAIT"
    # What the next controller stored meanwhile.
    hass_storage[STORE]["data"] = {"events": []}
    release.set()
    await poll
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert hass_storage[STORE]["data"] == {"events": []}


# --- the device's name (rule U10) -------------------------------------------------------------


async def test_a_device_named_after_the_place_is_a_repair_issue_without_it(home: Home) -> None:
    await home.start(at(1, 8), dwd=False)
    entry = await home.add_dwd(name=None)
    await home.go(at(1, 8, 1))
    await home.poll(storm(2, 9, 12))
    registry = ir.async_get(home.hass)
    issue = registry.async_get_issue("cave_dwd", "dwd_device_name")
    assert issue is not None
    assert REGION not in str(issue)
    assert home.state == "2", "it is read all the same"
    devices = dr.async_get(home.hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        devices.async_update_device(device.id, name_by_user="DWD")
    await home.go(at(1, 8, 5))
    assert registry.async_get_issue("cave_dwd", "dwd_device_name") is None
