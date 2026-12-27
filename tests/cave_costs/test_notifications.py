"""The reading reminder (rule K11, concept section 15.3): on the phone, one notification per
allocator with a text field and "Later"; without a companion app, one persistent notification
that links to the form. Both are taken back as the readings come in."""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification as pn
from homeassistant.core import HomeAssistant, ServiceCall, callback
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from custom_components.cave_costs.const import POSTPONE
from custom_components.cave_costs.language import SETTING
from custom_components.cave_costs.runtime import CostsRuntime, Memory, _memory, parse_reply
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import at, config_data
from tools.render_dashboard import markdown_text

HELPER = "input_text.cave_notify_service"
REMINDER = "cave_costs_readings_due"


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 1, 31, 20))
    return freezer


async def move_to(hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime) -> None:
    freezer.move_to(when)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def shown(hass: HomeAssistant) -> dict[str, Any]:
    return {
        key: value["message"] for key, value in pn._async_get_or_create_notifications(hass).items()
    }


async def answer(
    hass: HomeAssistant, action: str, text: str | None, sent: datetime | None = None
) -> None:
    """The companion app's answer, sent at ``sent`` (default now)."""
    data: dict[str, Any] = {"action": action}
    if text is not None:
        data["reply_text"] = text
    hass.bus.async_fire(
        "mobile_app_notification_action",
        data,
        time_fired=sent.timestamp() if sent is not None else None,
    )
    await hass.async_block_till_done()


async def started(hass: HomeAssistant, helper: str, **changes: Any) -> None:
    hass.states.async_set(HELPER, helper)
    await start_costs(hass, config_data(**changes))
    for radiator, value in (
        ("living_window", 1380),
        ("bedroom_wall", 800),
        ("bathroom_towel", 560),
    ):
        await call(
            hass, "record_reading", radiator=radiator, value=value, time=at(2026, 1, 1).isoformat()
        )


@pytest.mark.parametrize("helper", ["", "notify.notify", "unknown"])
async def test_without_a_companion_app_one_persistent_notification_links_to_the_form(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, helper: str
) -> None:
    await started(hass, helper)
    await move_to(hass, freezer, at(2026, 2, 1, 8, 50))
    assert REMINDER not in shown(hass)
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    message = shown(hass)[REMINDER]
    assert "[Enter the readings](/cave-heating/costs)" in message
    assert message.endswith("- Wohnzimmer Fenster\n- Schlafzimmer\n- Bad")
    await call(hass, "record_reading", radiator="living_window", value=1400)
    await call(hass, "record_reading", radiator="bedroom_wall", value=820)
    assert shown(hass)[REMINDER].endswith(
        "enter it on the costs view: [Enter the readings](/cave-heating/costs).\n\n- Bad"
    )
    await call(hass, "record_reading", radiator="bathroom_towel", value=570)
    assert REMINDER not in shown(hass)
    # Nothing comes back for the rest of the month.
    await move_to(hass, freezer, at(2026, 2, 20, 9, 5))
    assert REMINDER not in shown(hass)


HOSTILE = "a *b* _c_ | <b>d</b> `e` [f](http://x.invalid) \\h &amp; ~i~ #j\ng"


def hostile_radiators() -> list[dict[str, Any]]:
    radiators = config_data()["radiators"]
    radiators[0]["name"] = HOSTILE
    return radiators


@pytest.mark.parametrize("language", ["English", "Deutsch"])
async def test_a_name_is_text_in_the_persistent_reminder(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, language: str
) -> None:
    hass.states.async_set(SETTING, language)
    await started(hass, "", radiators=hostile_radiators())
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    message = shown(hass)[REMINDER]
    assert f"- {markdown_text(HOSTILE)}\n" in message
    assert "*b*" not in message
    assert "](/cave-heating/costs)" in message


@pytest.mark.parametrize("language", ["English", "Deutsch"])
async def test_a_name_is_as_it_is_on_the_phone(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, language: str
) -> None:
    hass.states.async_set(SETTING, language)
    sent = async_mock_service(hass, "notify", "mobile_app_phone")
    await started(hass, "notify.mobile_app_phone", radiators=hostile_radiators())
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    assert any(HOSTILE in message.data["message"] for message in sent)


async def test_a_name_is_as_it_is_in_the_phones_message_about_a_held_reading(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent = async_mock_service(hass, "notify", "mobile_app_phone")
    await started(hass, "notify.mobile_app_phone", radiators=hostile_radiators())
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", "90000")
    held = [m.data for m in sent if m.data.get("data", {}).get("url")]
    assert [m["message"].startswith(f"{HOSTILE}: ") for m in held] == [True]


async def test_a_name_is_as_it_is_in_the_phones_request_for_the_reference_value(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent = async_mock_service(hass, "notify", "mobile_app_phone")
    hass.states.async_set(HELPER, "notify.mobile_app_phone")
    freezer.move_to(at(2025, 12, 20, 12))
    await start_costs(hass, config_data(radiators=hostile_radiators()))
    first = at(2025, 12, 1).isoformat()
    await call(hass, "record_reading", radiator="living_window", value=1380, time=first)
    await move_to(hass, freezer, at(2026, 1, 1, 9, 5))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-01", "4")
    request = sent[-1].data
    assert request["title"] == "Heating costs: reference-date value"
    assert HOSTILE in request["message"]
    await answer(hass, request["data"]["actions"][0]["action"], "abc")
    assert sent[-1].data["message"].startswith("Not recorded: ")
    assert HOSTILE in sent[-1].data["message"]


async def test_a_name_is_text_in_the_persistent_request_for_the_reference_value(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    hass.states.async_set(HELPER, "")
    freezer.move_to(at(2025, 12, 20, 12))
    await start_costs(hass, config_data(radiators=hostile_radiators()))
    first = at(2025, 12, 1).isoformat()
    await call(hass, "record_reading", radiator="living_window", value=1380, time=first)
    await move_to(hass, freezer, at(2026, 1, 1, 9, 5))
    await call(hass, "record_reading", radiator="living_window", value=4)
    await move_to(hass, freezer, at(2026, 1, 1, 12))
    message = shown(hass)["cave_costs_reference_living_window"]
    assert message.startswith(f"{markdown_text(HOSTILE)}: ")


async def test_the_reminder_names_allocators_whose_last_reading_is_older_than_a_month(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Rule K10: after a restore of an older backup, readings entered since are lost; the
    next reminder says which allocators have gone unread for more than a month."""
    await started(hass, "")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    for radiator, value in (
        ("living_window", 1400),
        ("bedroom_wall", 820),
        ("bathroom_towel", 570),
    ):
        await call(hass, "record_reading", radiator=radiator, value=value)
    await move_to(hass, freezer, at(2026, 3, 1, 9, 5))
    await call(hass, "record_reading", radiator="living_window", value=1500)
    await call(hass, "record_reading", radiator="bedroom_wall", value=900)
    await move_to(hass, freezer, at(2026, 4, 1, 9, 5))
    assert shown(hass)[REMINDER].endswith(
        "\n\n- Wohnzimmer Fenster\n- Schlafzimmer\n- Bad (last read on 2026-02-01)"
    )


async def test_on_the_phone_one_notification_per_allocator_with_a_text_field_and_later(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    sent.clear()  # January's, sent when the costs were set up on 31 January
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    assert len(sent) == 3
    first = sent[0].data
    assert first["title"] == "Heating costs: reading"
    assert first["message"].startswith(
        "Wohnzimmer Fenster: note the current value of the allocator 90000001"
    )
    assert first["data"]["tag"] == "cave_costs_living_window"
    assert first["data"]["actions"] == [
        {
            "action": "CAVE_COSTS_READING:living_window|2026-02",
            "title": "Enter the value",
            "behavior": "textInput",
            "textInputButtonTitle": "Save",
            "textInputPlaceholder": "Current value",
        },
        {"action": "CAVE_COSTS_LATER:living_window|2026-02", "title": "Later"},
    ]
    assert REMINDER not in shown(hass)

    # Answered: recorded for the moment it was typed, the notification taken back.
    await move_to(hass, freezer, at(2026, 2, 1, 9, 30))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", "1 400")
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert float(state.state) == 1400
    assert state.attributes["source"] == "phone"
    assert state.attributes["time"] == at(2026, 2, 1, 9, 30).isoformat()
    assert sent[-1].data == {
        "title": "clear_notification",
        "message": "clear_notification",
        "data": {"tag": "cave_costs_living_window"},
    }

    # Refused: a new notification says why and asks again.
    await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "780")
    assert (
        sent[-1]
        .data["message"]
        .startswith("Not recorded: 780 is lower than 800, read on 2026-01-01 10:00.")
    )
    assert (
        sent[-1].data["data"]["actions"][0]["action"] == "CAVE_COSTS_READING:bedroom_wall|2026-02"
    )
    problem = hass.states.get("binary_sensor.cave_costs_problem")
    assert problem is not None
    assert problem.state == "on"
    assert problem.attributes["messages"] == [
        "Schlafzimmer: a value answered on the phone could not be recorded: 780 is lower than "
        "800, read on 2026-01-01 10:00. Within a billing period the display only counts up; a "
        "lower value is accepted only when a reference date lies between the two readings, or an "
        "exchange of the allocator, entered in costs.yaml and applied, does"
    ]
    await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "not a number")
    assert sent[-1].data["message"].startswith('Not recorded: "not a number" is not a number.')
    await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "820,5")
    assert float(hass.states.get("sensor.cave_costs_bedroom_wall_reading").state) == 820.5  # type: ignore[union-attr]
    assert hass.states.get("binary_sensor.cave_costs_problem").state == "off"  # type: ignore[union-attr]


async def test_later_asks_again_after_a_while_and_only_what_is_still_due(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    sent.clear()  # January's, sent when the costs were set up on 31 January
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    assert len(sent) == 3
    await answer(hass, "CAVE_COSTS_LATER:bathroom_towel|2026-02", None)
    await answer(hass, "CAVE_COSTS_LATER:bedroom_wall|2026-02", None)
    await move_to(hass, freezer, at(2026, 2, 1, 11, 0))
    assert len(sent) == 3
    await call(hass, "record_reading", radiator="bedroom_wall", value=820)
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5) + POSTPONE + POSTPONE / 6)
    asked_again = [c.data["data"]["tag"] for c in sent[3:] if "actions" in c.data["data"]]
    assert asked_again == ["cave_costs_bathroom_towel"]


async def test_an_old_notification_answered_late_is_recorded_for_the_moment_it_was_typed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    # February's notification for the bathroom is answered on 2 March at 18:40, after March's
    # arrived; Home Assistant handles the answer a few minutes later.
    await move_to(hass, freezer, at(2026, 3, 2, 18, 47))
    await answer(
        hass, "CAVE_COSTS_READING:bathroom_towel|2026-02", "640", sent=at(2026, 3, 2, 18, 40)
    )
    state = hass.states.get("sensor.cave_costs_bathroom_towel_reading")
    assert state is not None
    assert state.attributes["time"] == at(2026, 3, 2, 18, 40).isoformat()
    entry = hass.config_entries.async_entries("cave_costs")[0]
    reading = entry.runtime_data.ledger.latest("bathroom_towel")
    assert reading.asked_for == "2026-02"
    # It counts as March's reading: the month it no longer belongs to gets nothing from it.
    assert (
        entry.runtime_data.report.radiators["bathroom_towel"]
        .attributes["time"]
        .startswith("2026-03-02")
    )


def readings(hass: HomeAssistant) -> list[tuple[str, float, float | None, str]]:
    """Every entry of the ledger: its radiator, value, reference-date value and source."""
    ledger = hass.config_entries.async_entries("cave_costs")[0].runtime_data.ledger
    return [
        (
            r.radiator,
            float(r.value),
            None if r.reference_value is None else float(r.reference_value),
            r.source,
        )
        for r in ledger.readings
    ]


async def test_an_answer_counts_for_a_request_that_was_sent_and_for_no_other(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await call(hass, "record_reading", radiator="living_window", value=1390)
    before = readings(hass)
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", "1395")  # not asked for yet
    assert readings(hass) == before
    assert sent[-1].data == {
        "title": "Heating costs: reading",
        "message": "Wohnzimmer Fenster: not recorded, because the value is there already or the "
        "phone was not asked for it. See the costs view.",
        "data": {
            "tag": "cave_costs_living_window",
            "url": "/cave-heating/costs",
            "clickAction": "/cave-heating/costs",
        },
    }
    assert hass.states.get("binary_sensor.cave_costs_problem").state == "off"  # type: ignore[union-attr]

    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    for month in ("2025-12", "2026-03", "2026-2", "2026-13", "2026-02|1", "", "²⁰²⁶-02"):
        await answer(hass, f"CAVE_COSTS_READING:living_window|{month}", "1400")
        assert readings(hass) == before, month


async def test_a_second_or_corrected_answer_is_a_further_reading_checked_like_any(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Also to the month before's request, and while a reading of another source is in."""
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await call(hass, "record_reading", radiator="living_window", value=1390)
    recorded = readings(hass)
    for month, value in (
        ("2026-01", 1392),
        ("2026-02", 1400),
        ("2026-02", 1401),
        ("2026-01", 1402),
    ):
        if value == 1400:
            await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
        await answer(hass, f"CAVE_COSTS_READING:living_window|{month}", str(value))
        recorded = [*recorded, ("living_window", float(value), None, "phone")]
        assert readings(hass) == recorded
        freezer.tick(60)
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", "1300")
    assert readings(hass) == recorded, "lower than the one before"
    assert sent[-1].data["message"].startswith("Not recorded: ")


async def test_later_for_a_request_that_is_answered_postpones_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await call(hass, "record_reading", radiator="living_window", value=1390)
    sent.clear()
    await answer(hass, "CAVE_COSTS_LATER:living_window|2026-01", None)
    await answer(hass, "CAVE_COSTS_LATER:bathroom_towel|2026-02", None)
    assert hass.config_entries.async_entries("cave_costs")[0].runtime_data.memory.postponed == {}
    assert sent == []


async def test_a_reference_answer_completes_the_asked_reading_and_corrects_none(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    async_mock_service(hass, "notify", "mobile_app_pixel")
    hass.states.async_set(HELPER, "notify.mobile_app_pixel")
    freezer.move_to(at(2025, 12, 20, 12))
    await start_costs(hass, config_data())
    first = at(2025, 12, 1).isoformat()
    await call(hass, "record_reading", radiator="living_window", value=1380, time=first)
    await move_to(hass, freezer, at(2026, 1, 1, 9, 5))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-01", "4")
    before = readings(hass)
    # The first reading's number, no number, one there is not, and what only looks like one.
    for number in ("1", "", "9", "²", "2|2", " 2", "99999999999999999999"):
        await answer(hass, f"CAVE_COSTS_REFERENCE:living_window|{number}", "1500")
        assert readings(hass) == before, number
    await answer(hass, "CAVE_COSTS_REFERENCE:living_window|2", "1500")
    after = readings(hass)
    assert after == [*before, ("living_window", 4.0, 1500.0, "phone")]
    # It has its value now: another one is a correction, which the phone does not make.
    for number in ("2", "3", ""):
        await answer(hass, f"CAVE_COSTS_REFERENCE:living_window|{number}", "1600")
        assert readings(hass) == after, number


@pytest.mark.parametrize(
    "text",
    ["1e3", "about 1400, or 1410 if I read the last digit wrong", "1/3", "١٢", 1400, ["1400"]],
)
async def test_an_answer_that_is_no_typed_number_is_repeated_in_a_line(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, text: Any
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    before = readings(hass)
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", text)
    assert readings(hass) == before
    message = sent[-1].data["message"]
    shown_text = text[:40] if isinstance(text, str) else ""
    assert message.startswith(f'Not recorded: "{shown_text}" is not a number. ')


async def test_an_action_that_is_no_text_is_left_alone(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    before = readings(hass)
    for action in (None, 5, ["CAVE_COSTS_READING:living_window|2026-02"]):
        await answer(hass, action, "1400")  # type: ignore[arg-type]
    assert readings(hass) == before


def test_a_request_of_the_release_before_is_still_answered() -> None:
    """Its storage says only which month was sent last."""
    sent = {"living_window": "2026-01"}
    asked = {"living_window": ["2026-01"]}
    assert _memory({"sent": sent}).asked == asked
    assert _memory({"sent": sent, "together": "2026-01"}).asked == asked
    assert _memory({"sent": sent, "asked": {}}).asked == {}


def test_what_was_asked_is_remembered_for_two_years() -> None:
    runtime = CostsRuntime.__new__(CostsRuntime)
    runtime.memory = Memory()
    months = [f"{year}-{month:02d}" for year in (2026, 2027, 2028) for month in range(1, 13)]
    for month in months:
        runtime._remember_asked("living_window", month)
        runtime._remember_asked("living_window", month)
    assert runtime.memory.asked == {"living_window": months[-24:]}


@pytest.mark.parametrize(
    ("text", "value"),
    [
        (" 1400 ", 1400),
        ("1400,5", Fraction(2801, 2)),
        ("1400.5", Fraction(2801, 2)),
        ("1234,", 1234),
        ("1234.", 1234),
        ("123456789", 123456789),
        ("1234567890", None),
        ("123456789.123456", Fraction(123456789123456, 1000000)),
        ("1.1234567", None),
        ("1..", None),
        (".", None),
        ("", None),
    ],
)
def test_what_a_typed_value_may_look_like(text: str, value: Fraction | None) -> None:
    assert parse_reply(text) == value


async def test_a_reading_after_the_reference_date_asks_for_the_reference_date_value(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    hass.states.async_set(HELPER, "notify.mobile_app_pixel")
    freezer.move_to(at(2025, 12, 20, 12))
    await start_costs(hass, config_data())
    await call(
        hass,
        "record_reading",
        radiator="living_window",
        value=1380,
        time=at(2025, 12, 1).isoformat(),
    )
    await move_to(hass, freezer, at(2026, 1, 1, 9, 5))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-01", "4")
    request = sent[-1].data
    assert request["title"] == "Heating costs: reference-date value"
    action = request["data"]["actions"][0]["action"]
    assert action.startswith("CAVE_COSTS_REFERENCE:living_window|")
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state.attributes["reference_value_needed"] == ["2025-12-31"]  # type: ignore[union-attr]
    await answer(hass, action, "1500")
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert "reference_value_needed" not in state.attributes  # type: ignore[union-attr]
    assert float(state.state) == 4  # type: ignore[union-attr]


async def test_the_costs_call_no_service_but_the_notify_action_and_notifications(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Rule K1: nothing in the heating, a thermostat or any other device is called."""
    calls: list[tuple[str, str]] = []
    hass.bus.async_listen(
        "call_service",
        callback(lambda event: calls.append((event.data["domain"], event.data["service"]))),
    )
    async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", "1400")
    await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "1")
    assert {domain for domain, _service in calls} == {"cave_costs", "notify"}
