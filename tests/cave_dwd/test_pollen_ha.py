"""The pollen forecast in Home Assistant (concept section 22.7, rules U13 to U21): the request
against a local server, the entity, the store, the morning message and what nobody is told.
Every value is invented, and nothing here asks the DWD."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.core import CoreState, HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.cave_dwd import pollen_runtime, pollen_source

from .pollen_rig import Answer, Server, answer, body, days, endless, silent
from .rig import ENTITY, Home, Service, at, service, warning

POLLEN = "sensor.cave_pollen"
STORE = "cave_dwd.pollen"


def config(
    region: int = 11,
    kinds: str = "[hazel, alder]",
    *,
    message: bool = False,
    from_level: float = 2.5,
    recipients: str = "",
) -> str:
    return (
        f"version: 1\n{recipients}pollen:\n  region: {region}\n  kinds: {kinds}\n"
        f"  from_level: {from_level}\n  message: {str(message).lower()}\n"
    )


RECIPIENTS = "recipients:\n  - notify.phone_one\n  - notify.phone_two\n"


def day(number: int) -> str:
    """A date of July 2030, as the file writes it."""
    return f"2030-07-{number:02}"


def hazel(
    number: int, today: str, tomorrow: str = "0", after: str = "0", region: int = 11
) -> bytes:
    return body(day(number), {region: {"hazel": days(today, tomorrow, after)}})


@pytest.fixture
def weather() -> Iterator[Service]:
    with service() as fake:
        yield fake


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory, weather: Service) -> Home:
    return Home(hass, freezer, weather)


async def settle(home: Home) -> None:
    await home.hass.async_block_till_done(wait_background_tasks=True)


async def begin(home: Home, now: datetime, text: str | None = None, **more: Any) -> None:
    await home.start(now, config() if text is None else text, **more)
    await settle(home)


async def go(home: Home, now: datetime) -> None:
    await home.go(now)
    await settle(home)


async def pause() -> None:
    """A moment of real time: asyncio's own timers stand still while the clock is frozen."""
    await asyncio.get_running_loop().run_in_executor(None, time.sleep, 0.02)


async def asked(server: Server, count: int) -> None:
    for _ in range(250):
        if len(server.requests) >= count:
            return
        await pause()
    raise AssertionError("no request came")


def requests_running() -> list[Any]:
    return [t for t in asyncio.all_tasks() if "pollen request" in t.get_name() and not t.done()]


async def expire(home: Home) -> int:
    """Let seconds pass until no request runs; how many it took."""
    for passed in range(120):
        if not requests_running():
            await settle(home)
            return passed
        home.freezer.tick(timedelta(seconds=1))
        async_fire_time_changed(home.hass, dt_util.utcnow())
        await pause()
    raise AssertionError("the request did not end")


async def reload(home: Home, text: str) -> None:
    home.write(text)
    await home.hass.services.async_call("cave_dwd", "reload", blocking=True)
    await settle(home)


def found(home: Home) -> Any:
    state = home.hass.states.get(POLLEN)
    assert state is not None
    return state


def value(home: Home, name: str) -> Any:
    return found(home).attributes[name]


def shown(home: Home, name: str = "today") -> dict[str, float | None]:
    return {item["kind"]: item["level"] for item in value(home, name)}


# --- the request (U13) --------------------------------------------------------------------------


async def test_the_request(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = answer(
        hazel(1, "1"), headers={"Set-Cookie": "session=abc", "Content-Type": "text/plain"}
    )
    await begin(home, at(1, 12))
    await go(home, at(2, 12))

    (first, second) = dwd_server.requests
    assert first[0] == "/s31fg.json"
    for headers in (first[1], second[1]):
        assert headers["Accept-Encoding"] == "identity"
        assert headers["User-Agent"] == "file-download/1"
        assert "Cookie" not in headers
    assert pollen_source.SECONDS == 30
    assert pollen_source.MAX_BYTES == 256 * 1024


def test_the_address_is_https_and_the_dwds() -> None:
    from importlib.util import module_from_spec, spec_from_file_location

    # Read from the file: the tests' own address stands in the module.
    spec = spec_from_file_location("fresh_pollen_source", pollen_source.__file__)
    assert spec is not None
    assert spec.loader is not None
    fresh = module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert fresh.URL == ("https://opendata.dwd.de/climate_environment/health/alerts/s31fg.json")


async def test_no_request_before_home_assistant_has_started(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = answer(hazel(1, "1"))
    home.hass.set_state(CoreState.not_running)
    await begin(home, at(1, 12))
    await go(home, at(1, 14))
    assert dwd_server.requests == []
    home.hass.bus.async_fire("homeassistant_started")  # the event alone is no start
    await settle(home)
    assert dwd_server.requests == []
    home.hass.set_state(CoreState.running)
    home.hass.bus.async_fire("homeassistant_started")
    await settle(home)
    assert len(dwd_server.requests) == 1


async def hourly(home: Home, first: datetime, last: datetime) -> None:
    """Every half hour from ``first`` to ``last``."""
    moment = first
    while moment <= last:
        await go(home, moment)
        moment += timedelta(minutes=30)


async def test_one_request_on_a_normal_day_also_with_a_restart(
    home: Home, dwd_server: Server
) -> None:
    dwd_server.answer = answer(hazel(1, "1"))
    await begin(home, at(1, 12))
    await hourly(home, at(1, 13), at(2, 11))
    assert len(dwd_server.requests) == 1
    dwd_server.answer = answer(hazel(2, "1"))
    await hourly(home, at(2, 11, 10), at(2, 23))
    assert len(dwd_server.requests) == 2
    await home.hass.config_entries.async_reload(home.entry.entry_id)
    await settle(home)
    assert len(dwd_server.requests) == 2


@pytest.mark.parametrize("served", [answer(status=500), answer(hazel(1, "1"))])
async def test_at_most_one_an_hour_while_the_file_is_not_the_newest(
    home: Home, dwd_server: Server, served: Answer
) -> None:
    # The service down, or a file that stays old.
    dwd_server.answer = served
    await begin(home, at(3, 12))
    moment = at(3, 12)
    while moment < at(3, 18):
        moment += timedelta(minutes=10)
        await go(home, moment)
    # 12:00, 13:00, ... 18:00.
    assert len(dwd_server.requests) == 7
    await home.hass.config_entries.async_reload(home.entry.entry_id)
    await settle(home)
    assert len(dwd_server.requests) == 7


# --- the values (U14, U15) ----------------------------------------------------------------------


async def test_before_11_today_is_yesterdays_tomorrow(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = answer(hazel(1, "0", "3", "1"))
    await begin(home, at(2, 8))
    assert found(home).state == "3.0"
    assert shown(home) == {"hazel": 3.0, "alder": 0.0}
    assert shown(home, "tomorrow") == {"hazel": 1.0, "alder": 0.0}
    assert value(home, "as_of") == day(1)
    assert value(home, "high_today") is True

    dwd_server.answer = answer(hazel(2, "1", "2"))
    await go(home, at(2, 11, 10))
    assert found(home).state == "1.0"
    assert shown(home, "tomorrow")["hazel"] == 2.0
    assert value(home, "high_today") is False
    assert value(home, "as_of") == day(2)


async def test_an_old_file_loses_its_days_at_midnight(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = answer(hazel(1, "0", "3", "1"))
    await begin(home, at(1, 12))
    assert (found(home).state, value(home, "high_today")) == ("0.0", False)
    await go(home, at(2, 0, 0))
    assert (found(home).state, value(home, "high_today")) == ("3.0", True)
    await go(home, at(3, 0, 1))
    assert (found(home).state, value(home, "high_today")) == ("1.0", False)
    assert shown(home, "tomorrow") == {"hazel": None, "alder": None}
    await go(home, at(4, 0, 1))
    assert (found(home).state, value(home, "high_today")) == ("unknown", False)
    assert shown(home) == {"hazel": None, "alder": None}
    assert value(home, "as_of") == day(1)


# --- bad answers (U16) --------------------------------------------------------------------------


def chunked_garbage() -> Answer:
    return answer(b"[" * 100_000 + b"]" * 100_000)


BAD: dict[str, tuple[str, Answer]] = {
    "too large": ("changed", answer(hazel(2, "3") + b" " * (256 * 1024))),
    "compressed": ("changed", answer(hazel(2, "3"), headers={"Content-Encoding": "gzip"})),
    "named identity": ("changed", answer(hazel(2, "3"), headers={"Content-Encoding": "identity"})),
    "endless": ("changed", endless),
    "slow": ("unreachable", silent),
    "a redirect": ("unreachable", answer(status=302, headers={"Location": "/other"})),
    "404": ("unreachable", answer(status=404)),
    "500": ("unreachable", answer(hazel(2, "3"), status=500)),
    "HTML": ("changed", answer(b"<!DOCTYPE html>")),
    "cut JSON": ("changed", answer(hazel(2, "3")[:-30])),
    "deeply nested": ("changed", chunked_garbage()),
    "a list": ("changed", answer(b"[1]")),
}


@pytest.mark.parametrize("name", BAD)
async def test_a_bad_answer_keeps_the_values_and_delays_no_warning(
    home: Home, dwd_server: Server, name: str
) -> None:
    word, served = BAD[name]
    dwd_server.answer = answer(hazel(1, "1", "2"))
    await begin(home, at(1, 12))
    assert value(home, "service") == "ok"

    # A warning that is due while the bad answer is being read.
    await home.poll(warning(52, 3, at(2, 14), at(2, 20)), now=at(1, 13))
    assert home.calls == []
    dwd_server.answer = served
    home.freezer.move_to(at(2, 12))
    home.service.warnings = [warning(52, 3, at(2, 14), at(2, 20))]
    assert home.dwd is not None
    await home.dwd.runtime_data.async_refresh()
    await home.hass.async_block_till_done()
    assert [call.data["title"] for call in home.calls] == ["Weather warning"]

    await home.hass.async_block_till_done()
    await asked(dwd_server, 2)
    passed = await expire(home)
    if name == "slow":
        # The 30 seconds of U13.
        assert 25 <= passed <= 35

    assert value(home, "service") == word
    assert value(home, "as_of") == day(1)
    assert shown(home)["hazel"] == 2.0
    assert [path for path, _ in dwd_server.requests] == ["/s31fg.json"] * len(dwd_server.requests)


async def test_no_connection_is_unreachable(home: Home, socket_enabled: None) -> None:
    await begin(home, at(1, 12))
    assert value(home, "service") == "unreachable"
    assert found(home).state == "unknown"


async def test_the_warning_is_sent_while_the_request_hangs(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = silent
    await home.start(at(1, 8), config())
    await asked(dwd_server, 1)
    await home.hass.async_block_till_done()
    assert value(home, "service") is None
    home.freezer.tick(timedelta(seconds=1))
    home.service.warnings = [warning(52, 3, at(1, 10), at(1, 20))]
    assert home.dwd is not None
    await home.dwd.runtime_data.async_refresh()
    await home.hass.async_block_till_done()
    assert [call.data["title"] for call in home.calls] == ["Weather warning"]
    assert not dwd_server.closed.is_set()

    # An unload ends the request at once, and leaves nothing running.
    assert await home.hass.config_entries.async_unload(home.entry_id_of())
    assert await home.hass.async_add_executor_job(dwd_server.closed.wait, 5)
    assert requests_running() == []


async def test_the_service_word_by_what_is_held(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = answer(body(day(1), regions=(12, 50)))
    await begin(home, at(1, 12))
    # A file that lacks the chosen region is taken.
    assert value(home, "service") == "changed"
    assert value(home, "as_of") == day(1)
    assert found(home).state == "unknown"
    await reload(home, config(region=12))
    assert value(home, "service") == "ok"
    assert found(home).state == "0.0"


async def test_a_file_without_another_region_is_fine(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = answer(body(day(1), regions=(11,)))
    await begin(home, at(1, 12))
    assert value(home, "service") == "ok"


async def test_an_old_file_is_ok_and_after_a_restart_too(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any]
) -> None:
    dwd_server.answer = answer(hazel(1, "1"))
    await begin(home, at(9, 12))
    assert (value(home, "service"), found(home).state) == ("ok", "unknown")
    # A new start of Home Assistant: nothing of the last requests is kept in memory.
    home.hass.data.pop(pollen_runtime._ASKED)
    dwd_server.answer = silent
    await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.hass.async_block_till_done()
    assert value(home, "service") == "ok"
    assert value(home, "as_of") == day(1)
    assert await home.hass.config_entries.async_unload(home.entry.entry_id)


# --- region and kinds, and the store (U13, U21) -------------------------------------------------


async def test_another_region_is_right_at_once_with_the_dwd_down(
    home: Home, dwd_server: Server
) -> None:
    dwd_server.answer = answer(
        body(
            day(1),
            {11: {"hazel": days("3")}, 124: {"hazel": days("1"), "birch": days("2")}},
        )
    )
    await begin(home, at(1, 12))
    assert shown(home) == {"hazel": 3.0, "alder": 0.0}
    dwd_server.answer = answer(status=500)
    await reload(home, config(region=124, kinds="[birch, hazel]"))
    assert shown(home) == {"birch": 2.0, "hazel": 1.0}
    assert found(home).state == "2.0"
    assert len(dwd_server.requests) == 1


async def test_a_reload_that_drops_the_block_removes_the_entity(
    home: Home, dwd_server: Server
) -> None:
    dwd_server.answer = answer(hazel(1, "1"))
    await begin(home, at(1, 12))
    assert er.async_get(home.hass).async_get(POLLEN) is not None
    await reload(home, "version: 1\n")
    assert er.async_get(home.hass).async_get(POLLEN) is None
    assert home.hass.states.get(POLLEN) is None
    assert home.hass.states.get(ENTITY) is not None
    await go(home, at(3, 12))
    assert len(dwd_server.requests) == 1


async def test_a_home_without_the_block_has_nothing_of_it(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any]
) -> None:
    await begin(home, at(1, 12), "version: 1\n")
    await go(home, at(2, 12))
    assert home.hass.states.get(POLLEN) is None
    assert dwd_server.requests == []
    assert STORE not in hass_storage


async def test_the_store_is_the_same_for_every_choice(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any]
) -> None:
    dwd_server.answer = answer(body(day(1), {11: {"hazel": days("3")}}))
    await begin(home, at(1, 12))
    first = json.dumps(hass_storage[STORE])
    hass_storage.pop(STORE)
    home.hass.data.pop(pollen_runtime._ASKED)
    await home.hass.config_entries.async_unload(home.entry.entry_id)
    home.write(config(region=124, kinds="[ragweed, mugwort]"))
    await home.hass.config_entries.async_setup(home.entry_id_of())
    await settle(home)
    assert json.dumps(hass_storage[STORE]) == first
    stored = hass_storage[STORE]["data"]["forecast"]
    assert set(stored) == {"date", "regions"}
    assert len(stored["regions"]) == 27


async def test_a_damaged_store_costs_pollen_only(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any]
) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "key": STORE,
        "data": {"forecast": {"date": "soon"}, "message": 5},
    }
    dwd_server.answer = answer(status=500)
    await begin(home, at(1, 12))
    await home.poll(warning(52, 3, at(1, 14), at(1, 20)))
    assert [call.data["title"] for call in home.calls] == ["Weather warning"]
    assert found(home).state == "unknown"
    assert ("cave_dwd", "stored_state_unreadable") in ir.async_get(home.hass).issues


async def test_a_failure_in_setting_pollen_up_costs_pollen_only(
    home: Home, dwd_server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    with patch(
        "custom_components.cave_dwd.async_load_pollen", side_effect=RuntimeError("region 124")
    ):
        await begin(home, at(1, 12), config(region=124))
    await home.poll(warning(52, 3, at(1, 14), at(1, 20)))
    assert [call.data["title"] for call in home.calls] == ["Weather warning"]
    assert home.hass.states.get(POLLEN) is None
    assert "region 124" not in caplog.text


# --- the morning message (U20) ------------------------------------------------------------------

HIGH = "Pollen load today: high. The dashboard shows which kinds."


def pollen_calls(calls: list[ServiceCall]) -> list[ServiceCall]:
    return [call for call in calls if call.data["tag"] == "cave_dwd_pollen"]


async def morning(home: Home, server: Server, now: datetime, **more: Any) -> None:
    server.answer = answer(hazel(1, "0", "3"))
    await begin(home, at(1, 12), config(message=True, **more))
    await go(home, now)


async def test_the_message_goes_at_7_once_and_names_no_kind(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any]
) -> None:
    stored: list[Any] = []

    await morning(home, dwd_server, at(2, 6, 59))
    assert home.calls == []

    async def notify(call: ServiceCall) -> None:
        stored.append(hass_storage[STORE]["data"].get("message"))

    home.hass.services.async_register("script", "cave_notify", notify)
    await go(home, at(2, 7))
    # Stored before it is sent.
    assert stored == [{"date": day(2), "stands": True}]


async def test_what_the_message_says(home: Home, dwd_server: Server) -> None:
    await morning(home, dwd_server, at(2, 7))
    (call,) = home.calls
    assert call.data == {
        "title": "Pollen",
        "message": HIGH,
        "notification_id": "cave_dwd_pollen",
        "tag": "cave_dwd_pollen",
    }
    # A new file at 11:00 sends nothing, and neither does a later minute, a reload or a restart.
    dwd_server.answer = answer(hazel(2, "3", "3"))
    await go(home, at(2, 8))
    await go(home, at(2, 11, 10))
    await home.hass.config_entries.async_reload(home.entry.entry_id)
    await settle(home)
    assert len(home.calls) == 1


async def test_in_german_and_to_each_recipient_although_one_fails(
    home: Home, dwd_server: Server
) -> None:
    home.hass.states.async_set("input_select.cave_message_language", "Deutsch")
    sent: list[dict[str, Any]] = []
    await morning(home, dwd_server, at(2, 6), recipients=RECIPIENTS)

    async def notify(call: ServiceCall) -> None:
        sent.append(dict(call.data))
        if call.data["notify_service"] == "notify.phone_one":
            raise RuntimeError("off")

    home.hass.services.async_register("script", "cave_notify", notify)
    await go(home, at(2, 7))
    assert [data["notify_service"] for data in sent] == ["notify.phone_one", "notify.phone_two"]
    assert sent[1]["message"] == ("Pollenbelastung heute: hoch. Welche Arten, zeigt das Dashboard.")
    assert "tv" not in sent[0]
    await go(home, at(3, 0, 0))
    assert [call.data["notify_service"] for call in home.cleared] == [
        "notify.phone_one",
        "notify.phone_two",
    ]


@pytest.mark.parametrize(("known", "sends"), [(at(2, 9, 59), True), (at(2, 10, 1), False)])
async def test_the_value_first_known_late(
    home: Home, dwd_server: Server, known: datetime, sends: bool
) -> None:
    dwd_server.answer = answer(status=500)
    await begin(home, at(2, 6), config(message=True))
    await go(home, at(2, 7))
    assert home.calls == []
    dwd_server.answer = answer(hazel(1, "0", "3"))
    await go(home, known)
    assert [call.data["message"] for call in home.calls] == ([HIGH] if sends else [])


async def test_no_message_below_the_level_nor_when_switched_off(
    home: Home, dwd_server: Server
) -> None:
    dwd_server.answer = answer(hazel(1, "0", "2"))
    await begin(home, at(1, 12), config(message=True))
    await go(home, at(2, 7))
    assert home.calls == []
    await reload(home, config(from_level=2, message=False))
    await go(home, at(2, 7, 1))
    assert home.calls == []


@pytest.mark.parametrize("message", [True, False])
async def test_it_is_removed_when_the_day_is_over_also_after_a_stop(
    home: Home, dwd_server: Server, message: bool
) -> None:
    await morning(home, dwd_server, at(2, 7))
    assert home.cleared == []
    # Off over midnight, and ``message`` set to false meanwhile.
    await home.hass.config_entries.async_unload(home.entry_id_of())
    home.freezer.move_to(at(3, 9))
    home.write(config(message=message))
    dwd_server.answer = answer(hazel(2, "3"))
    await home.hass.config_entries.async_setup(home.entry_id_of())
    await settle(home)
    assert [call.data["tag"] for call in home.cleared] == ["cave_dwd_pollen"]
    await go(home, at(3, 9, 5))
    assert len(home.cleared) == 1


async def test_without_the_script_the_message_is_shown_and_removed_the_next_day(
    home: Home, dwd_server: Server
) -> None:
    assert await async_setup_component(home.hass, "persistent_notification", {})
    dwd_server.answer = answer(hazel(1, "0", "3"))
    await begin(home, at(1, 12), config(message=True), stub=False)
    await go(home, at(2, 7))
    notices = persistent_notification._async_get_or_create_notifications(home.hass)
    assert {key: found["message"] for key, found in notices.items()} == {"cave_dwd_pollen": HIGH}
    await go(home, at(3, 0, 0))
    assert not persistent_notification._async_get_or_create_notifications(home.hass)


async def test_a_message_stays_when_the_block_is_taken_out(home: Home, dwd_server: Server) -> None:
    await morning(home, dwd_server, at(2, 7))
    await reload(home, "version: 1\n")
    await go(home, at(3, 9))
    assert home.cleared == []


async def test_the_test_action(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any]
) -> None:
    dwd_server.answer = answer(status=500)
    await begin(home, at(1, 12))
    before = json.dumps(hass_storage.get(STORE))
    await home.hass.services.async_call(
        "cave_dwd", "test", {"kind": "pollen", "level": 1, "advance": True}, blocking=True
    )
    (call,) = home.calls
    assert call.data["title"] == "Test: pollen"
    assert call.data["message"] == HIGH
    assert call.data["tag"] == "cave_dwd_test"
    assert json.dumps(hass_storage.get(STORE)) == before
    await reload(home, "version: 1\n")
    with pytest.raises(ServiceValidationError) as raised:
        await home.hass.services.async_call("cave_dwd", "test", {"kind": "pollen"}, blocking=True)
    assert raised.value.translation_key == "no_pollen"


async def test_a_request_that_a_reload_ended_does_not_count(home: Home, dwd_server: Server) -> None:
    dwd_server.answer = silent
    await home.start(at(1, 12), config())
    await asked(dwd_server, 1)
    home.write(config(kinds="[hazel]"))  # an unchanged file would reload nothing
    await home.hass.services.async_call("cave_dwd", "reload", blocking=True)
    await asked(dwd_server, 2)
    await expire(home)


async def test_no_ok_while_a_reload_has_cut_off_the_save_of_the_first_file(
    home: Home, dwd_server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    saving = asyncio.Event()

    async def save(self: Any) -> None:
        saving.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(pollen_runtime.PollenRuntime, "_save", save)
    dwd_server.answer = answer(hazel(1, "1"))
    await home.start(at(1, 12), config())
    await saving.wait()
    dwd_server.answer = silent
    home.write(config(kinds="[hazel]"))  # an unchanged file would reload nothing
    await home.hass.services.async_call("cave_dwd", "reload", blocking=True)
    await asked(dwd_server, 2)

    assert value(home, "as_of") is None
    assert value(home, "service") is None
    await expire(home)


async def test_an_answer_that_is_ended_while_it_waits_counts_for_nothing(
    home: Home, dwd_server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reload while a step holds the lock and the answer is already read."""
    release = asyncio.Event()
    calls: list[str] = []

    async def fetch(url: str, context: Any) -> bytes:
        calls.append(url)
        await release.wait()
        return hazel(1, "3")

    monkeypatch.setattr(pollen_source, "fetch", fetch)
    await home.start(at(1, 12), config())
    await home.hass.async_block_till_done()
    pollen = home.entry.runtime_data.pollen
    lock = pollen._lock
    await lock.acquire()
    release.set()
    for _ in range(250):
        if lock._waiters:
            break
        await pause()
    assert lock._waiters, "the answer does not wait for the lock"
    stop = home.hass.async_create_task(pollen.async_stop())
    await pause()
    lock.release()
    await stop
    assert pollen.service is None

    await reload(home, config(kinds="[hazel, alder, birch]"))

    assert len(calls) == 2
    assert value(home, "service") == "ok"
    assert shown(home) == {"hazel": 3.0, "alder": 0.0, "birch": 0.0}


@pytest.mark.parametrize("stands", [True, False])
async def test_a_message_noted_by_a_clock_that_was_ahead(
    home: Home, dwd_server: Server, hass_storage: dict[str, Any], stands: bool
) -> None:
    hass_storage[STORE] = {
        "version": 1,
        "key": STORE,
        "data": {"message": {"date": "2040-01-01", "stands": stands}},
    }
    dwd_server.answer = answer(hazel(1, "3", "3"))
    await begin(home, at(1, 7), config(message=True, recipients=RECIPIENTS))
    await go(home, at(1, 8))
    assert home.calls == []

    await go(home, at(2, 7))

    assert [call.data["tag"] for call in home.calls] == ["cave_dwd_pollen"] * 2


# --- what nobody else is told (U16, U21) --------------------------------------------------------


async def test_the_region_and_the_kinds_are_told_nowhere(
    home: Home,
    dwd_server: Server,
    caplog: pytest.LogCaptureFixture,
    hass_storage: dict[str, Any],
) -> None:
    caplog.set_level(logging.DEBUG)
    for name in ("aiohttp", "asyncio", "custom_components.cave_dwd", "homeassistant"):
        caplog.set_level(logging.DEBUG, logger=name)
    asyncio.get_running_loop().set_debug(True)
    # The bus looked at the level when it was made; let it look again, so that it writes.
    home.hass.bus._async_logging_changed()
    text = config(region=124, kinds="[ragweed, mugwort]", message=True)
    high = body(day(1), {124: {"ragweed": days("0", "3")}})
    dwd_server.answer = answer(high, headers={"Set-Cookie": "planted,cookie=1"})
    await begin(home, at(1, 12), text)
    await go(home, at(2, 7))
    for hour, served in ((12, answer(status=500)), (14, answer(b'{"Planted answer": 1}'))):
        dwd_server.answer = served
        await go(home, at(2, hour))
    dwd_server.answer = silent
    home.freezer.move_to(at(2, 16))
    async_fire_time_changed(home.hass, dt_util.utcnow())
    await home.hass.async_block_till_done()
    await asked(dwd_server, 4)
    await expire(home)
    await reload(home, config(region=124, kinds="[ragweed]"))
    await home.hass.services.async_call("cave_dwd", "test", {"kind": "pollen"}, blocking=True)

    # Home Assistant's own event bus writes every state, with its attributes, at debug level.
    lines = [record.getMessage() for record in caplog.records]
    states = [line for line in lines if line.startswith("Bus:Handling") and POLLEN in line]
    assert any("ragweed" in line for line in states)  # the bus does write here
    logged = [line for line in lines if line not in states]
    everything = "\n".join(logged) + caplog.handler.format(caplog.records[0])
    for word in ("ragweed", "mugwort", "Ambrosia", "Beifuss", "Planted", "planted,cookie"):
        assert word not in everything, word
    region = [line for line in lines if " 124" in line or "=124" in line or "'124'" in line]
    assert region == []
    assert "124" not in str(found(home).attributes)
    assert "124" not in found(home).state
    assert "124" not in str([call.data for call in [*home.calls, *home.cleared]])
    assert "124" not in str(
        [
            (issue.translation_placeholders, issue_id)
            for (_, issue_id), issue in ir.async_get(home.hass).issues.items()
        ]
    )
    stored = hass_storage[STORE]["data"]
    assert set(stored) == {"forecast", "message"}
    # The planted words of the answer are not in the store or the entity either.
    assert "Planted" not in json.dumps(stored) + str(found(home).attributes)


async def test_one_line_per_change_of_the_word(
    home: Home, dwd_server: Server, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    dwd_server.answer = answer(status=500)
    await begin(home, at(3, 12))
    for hour in (13, 14, 15):
        await go(home, at(3, hour))
    dwd_server.answer = answer(hazel(3, "1"))
    await go(home, at(3, 16))
    lines = [r.getMessage() for r in caplog.records if "pollen forecast is now" in r.getMessage()]
    assert lines == [
        "The pollen forecast is now unreachable",
        "The pollen forecast is now ok",
    ]
    assert ir.async_get(home.hass).issues == {} or not [
        key for key in ir.async_get(home.hass).issues if "pollen" in key[1]
    ]
