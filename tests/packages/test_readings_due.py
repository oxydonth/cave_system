"""The month's one request for the allocators' readings (work package 100, step 3; concept
section 15.3, rule K11): with the daily summary's time set and a phone app named, one message
that can wait instead of one per allocator, never asked twice and never lost.

The real package, ``cave_push`` and ``mobile_app`` of ``test_daily_summary.py``, with the real
``cave_costs``. Day 0 is 14 January 2026, 13:00; the reminder is on the 15th at 09:00, the
summary at 10:30.
"""

# The fixtures of test_daily_summary are imported, and each test names them as arguments.
# ruff: noqa: F811

from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.components import persistent_notification
from homeassistant.core import CoreState
from homeassistant.util import dt as dt_util

from custom_components.cave_costs.runtime import _SUMMARY_TIME
from custom_components.cave_push.later import chosen_time
from tests.cave_costs.rig import call, start_costs, write_applied
from tests.cave_costs.synthetic import BASE, config_data
from tests.packages.helpers import idle
from tests.packages.test_daily_summary import (  # noqa: F401  (fixtures)
    A,
    Home,
    expected_errors,
    home,
    no_cloud,
    phones,
    relay,
    summary_of,
)

ID = "cave_costs_readings_due"
TEXT = "The allocators' readings are due. Enter them on the costs view."
ROOMS = ("living_window", "bedroom_wall", "bathroom_towel")
ASKED = {
    "title": "Heating costs: readings due",
    "message": TEXT,
    "data": {
        "actions": [{"action": "URI", "title": "Enter the value", "uri": "/cave-heating/costs"}],
        "tag": ID,
    },
}
CLEAR = {"message": "clear_notification", "data": {"tag": ID}}


def costs(radiators: int = 3, **changes: Any) -> dict[str, Any]:
    found = [dict(r) for r in BASE["radiators"]]
    for number in range(3, radiators):
        extra = {"serial": f"9000001{number}", "from": "2020-10-01"}
        more = {"id": f"extra_{number}", "name": f"E{number}", "allocator": extra}
        found.append({**found[1], **more})
    changes.setdefault("reminder", {"day": 15, "time": "09:00"})
    return config_data(radiators=found[:radiators], **changes)


async def begin(
    home: Home, data: dict[str, Any] | None = None, summary: str | None = "10:30", phone: str = A
) -> None:
    await home.start(summary=summary)
    if phone != A:
        await home.helper(phone, "cave_notify_service")
    await start_costs(home.hass, data or costs())
    await idle(home.hass)


async def read(home: Home, *radiators: str) -> None:
    for radiator in radiators:
        await call(home.hass, "record_reading", radiator=radiator, value=100)
    await idle(home.hass)


async def reload(home: Home) -> None:
    await home.hass.services.async_call("cave_costs", "reload", {}, blocking=True)
    await home.hass.async_block_till_done(wait_background_tasks=True)
    await idle(home.hass)


async def press(home: Home, action: str, text: str | None = None) -> None:
    data = {"action": action} if text is None else {"action": action, "reply_text": text}
    home.hass.bus.async_fire("mobile_app_notification_action", data)
    await idle(home.hass)


def asked(home: Home) -> list[dict[str, Any]]:
    """What reached the phone, the clears aside."""
    return [p for p in home.relay.sent() if p["message"] != "clear_notification"]


def listed(home: Home) -> list[str]:
    text = home.notices().get(ID, "")
    return [line[2:] for line in text.splitlines() if line.startswith("- ")]


@pytest.mark.parametrize("radiators", [1, 5])
async def test_one_message_waits_for_the_summary_whatever_the_number_of_radiators(
    home: Home, radiators: int
) -> None:
    await begin(home, costs(radiators))
    await home.at("09:05")
    assert asked(home) == []
    assert home.waiting() == [TEXT]
    assert len(listed(home)) == radiators
    assert "](/cave-heating/costs)" in home.notices()[ID]
    await home.chosen("10:30")
    assert asked(home) == [ASKED]
    await home.minutes(30)
    await home.chosen("10:30", 2)
    assert asked(home) == [ASKED]
    assert len(listed(home)) == radiators


async def test_with_no_radiator_due_nothing_is_said(home: Home) -> None:
    await begin(home)
    await home.at("08:00")
    home.relay.posts.clear()
    await home.hass.services.async_call(
        "cave_costs",
        "record_reading",
        {"radiator": "living_window", "value": 1},
        blocking=True,
        return_response=True,
    )
    await home.at("00:05")
    await home.at("08:30")
    await read(home, "bedroom_wall", "bathroom_towel")
    await read(home, "living_window")
    home.relay.posts.clear()
    await home.at("09:05")
    await home.chosen("10:30")
    assert home.relay.posts == []
    assert home.waiting() == []
    assert ID not in home.notices()


async def test_every_reading_in_before_the_summary_takes_the_waiting_message_away(
    home: Home,
) -> None:
    await begin(home)
    await home.at("09:05")
    await read(home, "living_window", "bedroom_wall")
    assert listed(home) == ["Bad"]
    assert home.waiting() == [TEXT]
    await read(home, "bathroom_towel")
    assert ID not in home.notices()
    assert home.waiting() == []
    await home.chosen("10:30")
    assert asked(home) == []
    assert home.relay.sent()[-1] == CLEAR


async def test_the_last_reading_takes_a_delivered_message_off_the_phone(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.chosen("10:30")
    await read(home, *ROOMS[:2])
    assert CLEAR not in home.relay.sent()
    await read(home, ROOMS[2])
    assert home.relay.sent()[-1] == CLEAR
    assert ID not in home.notices()


async def test_emptied_and_set_again_within_the_month_asks_once(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.helper("")
    await home.minutes(3)
    assert asked(home) == [ASKED]  # given back, at once
    assert listed(home) == ["Wohnzimmer Fenster", "Schlafzimmer", "Bad"]
    await home.minutes(20)
    await home.helper("10:30")
    await home.minutes(20)
    await home.chosen("10:30")
    assert asked(home) == [ASKED]
    await read(home, *ROOMS)
    assert ID not in home.notices()
    assert home.relay.sent()[-1] == CLEAR


async def test_set_after_the_allocators_were_asked_for_one_by_one_nothing_is_asked_again(
    home: Home,
) -> None:
    await begin(home, summary="")
    await home.at("09:05")
    assert [p["data"]["tag"] for p in asked(home)] == [f"cave_costs_{room}" for room in ROOMS]
    await home.helper("10:30")
    await home.minutes(20)
    await home.chosen("10:30")
    assert len(asked(home)) == 3
    assert home.waiting() == []
    assert ID not in home.notices()


@pytest.mark.parametrize("delivered", [False, True], ids=["waiting", "delivered"])
async def test_a_restart_and_a_reload_neither_ask_again_nor_lose_it(
    home: Home, delivered: bool
) -> None:
    await begin(home)
    await home.at("09:05")
    if delivered:
        await home.chosen("10:30")
    before = len(asked(home))
    await home.restart()
    await reload(home)
    await home.minutes(6)
    assert len(asked(home)) == before
    assert listed(home) == ["Wohnzimmer Fenster", "Schlafzimmer", "Bad"]
    await home.chosen("10:30", 2)
    assert asked(home) == [ASKED]
    await read(home, *ROOMS)
    assert ID not in home.notices()
    assert home.waiting() == []


async def test_it_is_in_a_summary_with_others_and_the_next_month_asks_anew(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.say("Text")
    await home.chosen("10:30")
    assert asked(home) == [summary_of(f"Heating costs: readings due: {TEXT}", "T: Text")]
    # Before the new month's moment the old one stays: nothing has been read.
    await home.at("08:00", 32)  # 15 February
    assert len(listed(home)) == 3
    home.relay.posts.clear()
    await home.at("09:05", 32)
    assert home.waiting() == [TEXT]
    await home.chosen("10:30", 32)
    assert asked(home) == [ASKED]


async def test_readings_before_the_new_months_moment_close_the_old_request(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.chosen("10:30")
    await home.at("08:00", 32)
    await read(home, *ROOMS)
    assert ID not in home.notices()
    await home.at("09:05", 32)
    await home.chosen("10:30", 32)
    assert asked(home) == [ASKED]  # January's alone


async def test_an_old_requests_later_and_typed_value_still_work(home: Home) -> None:
    await begin(home, summary="")
    await home.at("09:05")
    await home.helper("10:30")
    home.relay.posts.clear()
    await press(home, "CAVE_COSTS_READING:living_window|2026-01", "100")
    assert home.hass.states.get("sensor.cave_costs_living_window_reading").state == "100.0"
    await press(home, "CAVE_COSTS_LATER:bedroom_wall|2026-01")
    await home.at("12:10")
    assert [p["data"]["tag"] for p in asked(home)] == ["cave_costs_bedroom_wall"]
    assert asked(home)[0]["data"]["actions"][0]["behavior"] == "textInput"


async def test_later_on_an_old_request_is_answered_also_while_the_one_message_is_out(
    home: Home,
) -> None:
    await begin(home, summary="")
    await home.at("09:05")  # January's, one for each radiator
    await home.helper("10:30")
    home.relay.posts.clear()
    await home.at("09:05", 32)
    await home.chosen("10:30", 32)
    await press(home, "CAVE_COSTS_LATER:bedroom_wall|2026-01")
    await home.at("13:40", 32)
    assert [p["data"]["tag"] for p in asked(home)] == [ID, "cave_costs_bedroom_wall"]


async def test_an_older_request_is_answered_while_the_one_message_is_out(home: Home) -> None:
    """January's request of the radiator's own is still on the phone in February."""
    await begin(home, summary="")
    await home.at("09:05")
    await home.helper("10:30")
    await home.at("09:05", 32)
    await home.chosen("10:30", 32)
    assert [p["data"]["tag"] for p in asked(home)][-1] == ID
    await press(home, "CAVE_COSTS_READING:living_window|2026-01", "100")
    assert home.hass.states.get("sensor.cave_costs_living_window_reading").state == "100.0"
    assert listed(home) == ["Schlafzimmer", "Bad"]


async def test_the_one_message_asks_for_each_radiator_it_stands_for(home: Home) -> None:
    """An answer counts as one to a radiator's own request; a month it did not ask for does not."""
    await begin(home)
    await press(home, "CAVE_COSTS_READING:living_window|2026-01", "100")
    assert home.hass.states.get("sensor.cave_costs_living_window_reading").state == "unknown"
    await home.at("09:05")
    await home.chosen("10:30")
    await press(home, "CAVE_COSTS_READING:living_window|2026-02", "100")
    assert home.hass.states.get("sensor.cave_costs_living_window_reading").state == "unknown"
    await press(home, "CAVE_COSTS_READING:living_window|2026-01", "100")
    assert home.hass.states.get("sensor.cave_costs_living_window_reading").state == "100.0"


@pytest.mark.parametrize("value", ["", "unknown", "22:00", "05:59"])
async def test_without_a_summary_time_the_allocators_are_asked_for_one_by_one(
    home: Home, value: str
) -> None:
    await begin(home, summary=None)
    home.hass.states.async_set("input_text.cave_notify_summary_at", value)
    await home.at("09:05")
    assert [p["data"]["tag"] for p in asked(home)] == [f"cave_costs_{room}" for room in ROOMS]
    assert home.waiting() == []
    assert ID not in home.notices()


@pytest.mark.parametrize("case", ["dashboard", "another action"])
async def test_without_a_phone_app_the_reminder_stays_in_the_interface(
    home: Home, case: str
) -> None:
    home.hass.services.async_register("notify", "family", lambda call: None)
    if case == "dashboard":
        await begin(home, costs(readings={"by": "dashboard"}))
    else:
        await begin(home, phone="notify.family")
    await home.at("09:05")
    await home.chosen("10:30")
    assert home.relay.posts == []
    assert home.waiting() == []
    assert len(listed(home)) == 3


async def test_the_next_month_without_a_summary_retires_the_old_request(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.helper("")
    await home.minutes(3)
    home.relay.posts.clear()
    await home.at("09:05", 32)
    assert CLEAR in home.relay.sent()
    assert [p["data"]["tag"] for p in asked(home)] == [f"cave_costs_{room}" for room in ROOMS]
    assert ID not in home.notices()


def break_the_script(home: Home) -> tuple[list[tuple[int, int, int]], Callable[[], None]]:
    """``script.cave_notify`` fails from now on: when it was called, and what mends it."""
    script = home.hass.services.async_services()["script"]["cave_notify"]
    home.hass.services.async_remove("script", "cave_notify")
    calls: list[tuple[int, int, int]] = []

    async def broken(call: Any) -> None:
        now = dt_util.now()
        calls.append((now.day, now.hour, now.minute))
        raise ValueError("no")

    def mend() -> None:
        home.hass.services.async_remove("script", "cave_notify")
        home.hass.services.async_register("script", "cave_notify", script.job.target)

    home.hass.services.async_register("script", "cave_notify", broken)
    return calls, mend


async def test_a_message_that_could_not_be_handed_over_is_tried_again_later(home: Home) -> None:
    await begin(home)
    calls, mend = break_the_script(home)
    await home.at("09:05")
    assert home.relay.posts == []
    mend()
    await home.at("09:15")
    assert home.waiting() == []  # not at every check
    await home.at("09:35")
    assert home.waiting() == [TEXT]
    assert calls == [(15, 9, 5)]


async def test_a_script_that_keeps_failing_is_tried_four_times_and_then_listed(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await begin(home)
    calls, mend = break_the_script(home)
    await home.at("09:05")
    await home.at("09:35")
    assert ID not in home.notices()  # a try is still to come
    await home.restart()
    await reload(home)
    await home.at("11:35")
    await home.at("17:35")
    await home.at("23:00")
    await home.at("10:00", 2)
    assert calls == [(15, 9, 5), (15, 9, 35), (15, 11, 35), (15, 17, 35)]
    assert listed(home) == ["Wohnzimmer Fenster", "Schlafzimmer", "Bad"]
    failed = [r for r in caplog.records if r.message.startswith("Sending the request for the")]
    assert [bool(r.exc_info) for r in failed] == [True, False, False, False]
    assert asked(home) == []

    mend()  # given up for the month, so no month asks twice; the next one asks
    await home.at("10:05", 2)
    assert home.waiting() == []
    await home.at("09:05", 32)
    assert home.waiting() == [TEXT]


async def test_the_one_request_that_is_out_stands_for_those_waiting_for_a_retry(
    home: Home,
) -> None:
    await begin(home)
    _calls, mend = break_the_script(home)
    for clock in ("09:05", "09:35", "11:35"):
        await home.at(clock)
    mend()
    await home.hass.async_add_executor_job(write_applied, home.hass, "costs.yaml", costs(4))
    await home.at("12:00")
    await reload(home)
    assert len(listed(home)) == 4
    await home.helper("")
    await home.at("17:40")
    await home.minutes(6)
    assert [p["data"]["tag"] for p in asked(home) if p["data"]["tag"] != ID] == []


async def test_no_retry_of_the_one_request_runs_at_night(home: Home) -> None:
    await begin(home, costs(reminder={"day": 28, "time": "21:00"}))
    calls, _mend = break_the_script(home)
    await home.at("21:05", 14)  # the 28th: day 1 is the 15th
    await home.at("21:40", 14)
    await home.at("23:50", 14)
    await home.at("05:55", 15)
    assert calls == [(28, 21, 5), (28, 21, 40)]
    await home.at("06:01", 15)
    assert calls == [(28, 21, 5), (28, 21, 40), (29, 6, 1)]


async def test_a_dismissed_request_counts_as_read(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    persistent_notification.async_dismiss(home.hass, ID)
    await home.minutes(10)
    await home.chosen("10:30")
    assert asked(home) == []
    assert ID not in home.notices()


def stored(hass_storage: dict[str, Any]) -> dict[str, Any]:
    return hass_storage["cave_costs.readings"]["data"]["memory"]


BEFORE = {
    "sent",
    "postponed",
    "refused",
    "refused_said",
    "shown",
    "shown_month",
    "references",
    "weeks",
}


async def test_the_waiting_requests_list_is_not_stored_where_an_earlier_release_reads_it(
    hass_storage: dict[str, Any], home: Home
) -> None:
    """An earlier release dismisses the id when its old list, ``shown``, has anything in it."""
    await begin(home)
    await home.at("09:05")
    await read(home, "living_window")
    assert stored(hass_storage)["together"] == "2026-01"
    assert stored(hass_storage)["shown"] == []
    await home.restart()
    await reload(home)
    await home.minutes(6)
    assert listed(home) == ["Schlafzimmer", "Bad"]
    assert home.waiting() == [TEXT]
    await read(home, "bedroom_wall", "bathroom_towel")
    assert set(stored(hass_storage)) == BEFORE | {"asked"}


async def test_without_the_summarys_time_the_stored_reminders_are_as_before(
    hass_storage: dict[str, Any], home: Home
) -> None:
    await begin(home, summary="")
    await home.at("09:05")
    await read(home, "living_window")
    assert set(stored(hass_storage)) == BEFORE | {"asked"}


async def test_a_radiator_new_to_the_month_joins_the_request_that_is_out(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.chosen("10:30")
    await home.hass.async_add_executor_job(write_applied, home.hass, "costs.yaml", costs(4))
    await reload(home)
    await home.minutes(12)
    assert len(listed(home)) == 4
    assert home.waiting() == []
    await home.chosen("10:30", 2)
    assert asked(home) == [ASKED]


async def test_nothing_is_handed_over_before_home_assistant_runs(home: Home) -> None:
    await begin(home)
    home.hass.set_state(CoreState.starting)
    await home.at("09:05")
    assert home.relay.posts == []
    assert home.waiting() == []
    assert ID not in home.notices()
    await home.started()
    await home.at("09:15")
    assert home.waiting() == [TEXT]


async def test_a_script_not_yet_there_during_a_start_is_waited_for(home: Home) -> None:
    await begin(home)
    script = home.hass.services.async_services()["script"]["cave_notify"]
    home.hass.services.async_remove("script", "cave_notify")
    home.hass.set_state(CoreState.starting)
    await home.at("09:05")
    assert home.relay.posts == []
    home.hass.services.async_register("script", "cave_notify", script.job.target)
    await home.started()
    await home.at("09:15")
    assert home.waiting() == [TEXT]
    assert home.relay.posts == []


async def test_without_the_script_the_allocators_are_asked_for_one_by_one(home: Home) -> None:
    await begin(home)
    home.hass.services.async_remove("script", "cave_notify")
    await home.at("09:05")
    assert [p["data"]["tag"] for p in asked(home)] == [f"cave_costs_{room}" for room in ROOMS]


async def test_the_request_stays_at_the_month_turn_without_a_phone(home: Home) -> None:
    await begin(home)
    await home.at("09:05")
    await home.helper("", "cave_notify_service")
    removed: list[str] = []

    def hear(change: persistent_notification.UpdateType, found: dict[str, Any]) -> None:
        if change is persistent_notification.UpdateType.REMOVED:
            removed.extend(found)

    stop = persistent_notification.async_register_callback(home.hass, hear)
    await home.at("08:00", 32)
    stop()
    assert ID not in removed
    assert len(listed(home)) == 3


def test_the_costs_read_the_summarys_time_as_cave_push_does() -> None:
    values = [f"{hour:02d}:{minute:02d}" for hour in range(30) for minute in range(70)]
    for value in [*values, "", "unknown", "unavailable", "8:30", " 08:30"]:
        assert bool(_SUMMARY_TIME.fullmatch(value)) == (chosen_time(value) is not None), value
