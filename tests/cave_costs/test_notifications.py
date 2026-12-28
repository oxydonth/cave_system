"""The reading reminder (rule K11, concept section 15.3): on the phone, one notification per
allocator with a text field and "Later"; without a companion app, one persistent notification
that links to the form. Both are taken back as the readings come in."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification as pn
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed, async_mock_service

from custom_components.cave_costs.const import POSTPONE
from custom_components.cave_costs.language import SETTING
from custom_components.cave_costs.runtime import CostsRuntime, Memory, _memory, parse_reply
from custom_components.cave_push import SEND_SCHEMA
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
    shown_text = text if isinstance(text, str) else ""
    if len(shown_text) > 40:
        shown_text = shown_text[:39].rstrip() + "\N{HORIZONTAL ELLIPSIS}"
    assert message.startswith(f'Not recorded: "{shown_text}" is not a number. ')


async def _repeated(hass: HomeAssistant, freezer: FrozenDateTimeFactory, text: str) -> str:
    """How the message that refuses ``text``, typed as a reading, repeats it."""
    sent: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", text)
    message: str = sent[-1].data["message"]
    assert message.startswith('Not recorded: "'), message
    return message.removeprefix('Not recorded: "').partition('" is not a number. ')[0]


async def test_characters_that_do_not_show_vanish_from_a_repeated_answer(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    typed = (
        "ab\N{SOFT HYPHEN}out\n \N{RIGHT-TO-LEFT OVERRIDE} 14\N{ZERO WIDTH SPACE}00 e"
        + "\u0301" * 5
    )
    assert await _repeated(hass, freezer, typed) == "about 1400 e\u0301\u0301"


async def test_a_repeated_answer_is_plain_text_on_the_phone(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Without what a phone could read as HTML; every other sign stays."""
    typed = "*a* <b>14</b> &lt;5 (7 & 8)"
    assert await _repeated(hass, freezer, typed) == "*a* b14/b lt;5 (7 & 8)"


async def test_a_long_answer_is_cut_after_it_is_cleaned_and_ends_in_a_sign(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    # Cut first, what does not show would use up the room.
    typed = "\N{ZERO WIDTH SPACE}" * 40 + "y" * 41
    assert await _repeated(hass, freezer, typed) == "y" * 39 + "\N{HORIZONTAL ELLIPSIS}"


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


RADIATORS = ["cave_costs_bathroom_towel", "cave_costs_bedroom_wall", "cave_costs_living_window"]


class Phone:
    """``notify.mobile_app_pixel``: records the local time of every call, and fails for the tags
    in ``broken`` with ``error``, after the message has "arrived" for all the caller can tell."""

    def __init__(self, hass: HomeAssistant, service: str = "mobile_app_pixel") -> None:
        self.calls: list[tuple[str, datetime]] = []
        self.broken: set[str] = set()
        self.error: Exception = ServiceNotFound("notify", service)
        hass.services.async_register("notify", service, self._send)

    async def _send(self, call: ServiceCall) -> None:
        tag = call.data["data"]["tag"]
        self.calls.append((tag, dt_util.now()))
        if tag in self.broken:
            raise self.error

    def times(self, tag: str) -> list[tuple[int, int, int]]:
        return [(when.day, when.hour, when.minute) for sent, when in self.calls if sent == tag]


async def turns(until: Callable[[], bool]) -> None:
    """Turns of the event loop, not time, which the frozen clock holds still."""
    for _ in range(100):
        if until():
            return
        await asyncio.sleep(0)


async def pass_a_day(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, start: datetime, hours: int = 24
) -> None:
    for step in range(hours * 12 + 1):
        await move_to(hass, freezer, start + step * timedelta(minutes=5))


async def test_a_vanished_phone_is_tried_four_times_and_then_listed_in_the_ui(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    phone = Phone(hass)
    await started(hass, "notify.mobile_app_pixel")
    phone.calls.clear()
    phone.broken = set(RADIATORS)
    caplog.clear()
    await pass_a_day(hass, freezer, at(2026, 2, 1, 9, 0), hours=5)
    assert REMINDER not in shown(hass)  # still being tried
    # A reload keeps the count.
    (entry,) = hass.config_entries.async_entries("cave_costs")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await pass_a_day(hass, freezer, at(2026, 2, 1, 14, 0))

    for tag in RADIATORS:
        assert phone.times(tag) == [(1, 9, 0), (1, 9, 30), (1, 11, 30), (1, 17, 30)], tag
    listed = shown(hass)[REMINDER]
    assert all(f"- {name}" in listed for name in ("Wohnzimmer Fenster", "Schlafzimmer", "Bad"))
    failures = [r for r in caplog.records if r.getMessage().startswith("Sending the reading")]
    assert len(failures) == 12
    assert sum(bool(r.exc_info) for r in failures) == 3  # the first of each radiator
    # A restart empties the notifications: shown again. A reading takes its radiator off.
    pn.async_dismiss(hass, REMINDER)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await move_to(hass, freezer, at(2026, 2, 2, 15, 0))
    assert REMINDER in shown(hass)
    await call(hass, "record_reading", radiator="bathroom_towel", value=570)
    assert "- Bad" not in shown(hass)[REMINDER]


async def test_no_request_is_tried_again_at_night(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    phone = Phone(hass)
    await started(hass, "notify.mobile_app_pixel", reminder={"day": 1, "time": "21:00"})
    phone.calls.clear()
    phone.broken = set(RADIATORS)
    await pass_a_day(hass, freezer, at(2026, 2, 1, 21, 0))

    assert phone.times(RADIATORS[0]) == [(1, 21, 0), (1, 21, 30), (2, 6, 0), (2, 12, 0)]


async def test_a_request_that_may_have_arrived_is_not_asked_twice_and_is_listed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    phone = Phone(hass)
    await started(hass, "notify.mobile_app_pixel")
    phone.calls.clear()
    phone.broken = {"cave_costs_bedroom_wall"}
    phone.error = HomeAssistantError("timed out")
    await pass_a_day(hass, freezer, at(2026, 2, 1, 9, 0))

    assert sorted(tag for tag, _when in phone.calls) == RADIATORS  # one each, the whole day
    listed = shown(hass)[REMINDER]
    assert "- Schlafzimmer" in listed
    assert "Wohnzimmer" not in listed


@pytest.mark.parametrize(
    ("error", "counts"),
    [
        (ServiceNotFound("notify", "mobile_app_pixel"), False),
        (HomeAssistantError("timed out"), True),
    ],
)
async def test_an_answer_counts_unless_the_request_certainly_did_not_leave(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, error: Exception, counts: bool
) -> None:
    phone = Phone(hass)
    await started(hass, "notify.mobile_app_pixel")
    phone.broken = {"cave_costs_bedroom_wall"}
    phone.error = error
    await move_to(hass, freezer, at(2026, 2, 1, 9, 0))
    before = readings(hass)
    await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "860")
    assert (readings(hass) != before) is counts
    if not counts:
        phone.broken = set()
        await move_to(hass, freezer, at(2026, 2, 1, 9, 30))  # tried again, and sent
        await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "860")
        assert readings(hass) != before


async def test_a_request_that_was_answered_later_and_then_fails_was_still_asked(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The first notification is still on the phone when the one after "Later" does not leave."""
    phone = Phone(hass)
    await started(hass, "notify.mobile_app_pixel")
    phone.calls.clear()
    await move_to(hass, freezer, at(2026, 2, 1, 9, 0))
    await answer(hass, "CAVE_COSTS_LATER:bedroom_wall|2026-02", None)
    phone.broken = {"cave_costs_bedroom_wall"}
    await move_to(hass, freezer, at(2026, 2, 1, 9, 0) + POSTPONE)
    assert len(phone.times("cave_costs_bedroom_wall")) == 2
    before = readings(hass)
    await answer(hass, "CAVE_COSTS_READING:bedroom_wall|2026-02", "860")
    assert readings(hass) != before


async def test_a_request_that_failed_and_then_went_is_not_listed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    phone = Phone(hass)
    await started(hass, "notify.mobile_app_pixel")
    phone.calls.clear()
    phone.broken = {"cave_costs_bedroom_wall"}
    await move_to(hass, freezer, at(2026, 2, 1, 9, 0))
    phone.broken = set()
    await pass_a_day(hass, freezer, at(2026, 2, 1, 9, 5))

    assert phone.times("cave_costs_bedroom_wall") == [(1, 9, 0), (1, 9, 30)]
    assert len(phone.calls) == 4
    assert REMINDER not in shown(hass)


async def test_what_cave_push_took_is_not_sent_again_on_top(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """It raises what it did not expect to the caller too, and repeats the message itself."""
    pushed: list[ServiceCall] = []

    async def push(call: ServiceCall) -> None:
        pushed.append(call)
        raise RuntimeError("an answer that cannot be read")

    hass.services.async_register("cave_push", "send", push)
    hass.states.async_set("cave_push.ready", "on", {"later": True})
    await started(hass, "notify.mobile_app_pixel")
    pushed.clear()
    await pass_a_day(hass, freezer, at(2026, 2, 1, 9, 0))

    assert len(pushed) == 3
    assert REMINDER not in shown(hass)


async def test_a_target_that_cave_push_refuses_is_listed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    async def push(call: ServiceCall) -> None:
        raise AssertionError("refused before it is called")

    hass.services.async_register("cave_push", "send", push, schema=SEND_SCHEMA)
    hass.states.async_set("cave_push.ready", "on", {"later": True})
    await started(hass, "notify.mobile_app_pixel-8")
    await pass_a_day(hass, freezer, at(2026, 2, 1, 9, 0))

    listed = shown(hass)[REMINDER]
    assert all(f"- {name}" in listed for name in ("Wohnzimmer Fenster", "Schlafzimmer", "Bad"))


async def test_a_reload_while_a_request_is_on_its_way_asks_nobody_twice(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[str] = []
    entered, released = asyncio.Event(), asyncio.Event()

    async def send(call: ServiceCall) -> None:
        sent.append(call.data["data"]["tag"])
        if len(sent) == 1:
            entered.set()
            await released.wait()

    await started(hass, "notify.mobile_app_pixel")
    hass.services.async_register("notify", "mobile_app_pixel", send)
    freezer.move_to(at(2026, 2, 1, 9, 0))
    async_fire_time_changed(hass)
    await turns(entered.is_set)
    (entry,) = hass.config_entries.async_entries("cave_costs")
    old = entry.runtime_data
    reload = hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
    await turns(lambda: False)
    released.set()
    assert await reload
    # The stopped costs asked no other radiator, which could take longer than a stop waits.
    assert [r for r, month in old.memory.sent.items() if month == "2026-02"] == ["living_window"]
    await hass.async_block_till_done()
    await pass_a_day(hass, freezer, at(2026, 2, 1, 9, 5), hours=8)

    assert sorted(sent) == RADIATORS


@pytest.mark.parametrize("answered", ["value", "later"])
async def test_an_answer_during_a_reload_is_kept(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, answered: str
) -> None:
    """The request has reached the phone while the send still waits, and the costs are reloaded."""
    sent: list[str] = []
    entered, released = asyncio.Event(), asyncio.Event()

    async def send(call: ServiceCall) -> None:
        if call.data["message"] == "clear_notification":
            return
        sent.append(call.data["data"]["tag"])
        if len(sent) == 1:
            entered.set()
            await released.wait()

    await started(hass, "notify.mobile_app_pixel")
    hass.services.async_register("notify", "mobile_app_pixel", send)
    freezer.move_to(at(2026, 2, 1, 9, 0))
    async_fire_time_changed(hass)
    await turns(entered.is_set)
    (entry,) = hass.config_entries.async_entries("cave_costs")
    reload = hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
    await turns(lambda: False)
    action = "CAVE_COSTS_READING" if answered == "value" else "CAVE_COSTS_LATER"
    data = {"action": f"{action}:living_window|2026-02", "reply_text": "1400"}
    hass.bus.async_fire("mobile_app_notification_action", data)
    await turns(lambda: False)
    released.set()
    assert await reload
    await hass.async_block_till_done()

    kept = entry.runtime_data
    if answered == "value":
        assert "1400" in str(kept.ledger.to_json())
    else:
        assert "living_window" in kept.memory.postponed
    # A reading starts a check of its own; no radiator is asked twice by it either.
    assert sorted(sent) == RADIATORS


async def test_after_a_reload_an_answer_is_heard_once(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    phone = async_mock_service(hass, "notify", "mobile_app_pixel")
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 0))
    (entry,) = hass.config_entries.async_entries("cave_costs")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    phone.clear()
    await answer(hass, "CAVE_COSTS_READING:living_window|2026-02", "no number")
    assert [call.data["data"]["tag"] for call in phone] == ["cave_costs_living_window"]


async def test_costs_that_have_stopped_save_nothing_over_the_next_ones(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    await started(hass, "")
    (entry,) = hass.config_entries.async_entries("cave_costs")
    old = entry.runtime_data
    assert await hass.config_entries.async_reload(entry.entry_id)
    await call(hass, "record_reading", radiator="bathroom_towel", value=570)
    assert "570" in str(hass_storage[old.store.key])
    await old._save()
    assert "570" in str(hass_storage[old.store.key])


async def test_later_pressed_while_the_request_is_on_its_way_is_kept(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    sent: list[str] = []
    entered, released = asyncio.Event(), asyncio.Event()
    slow = False

    async def send(call: ServiceCall) -> None:
        sent.append(call.data["data"]["tag"])
        if slow and sent[-1] == "cave_costs_living_window":
            entered.set()
            await released.wait()

    hass.services.async_register("notify", "mobile_app_pixel", send)
    await started(hass, "notify.mobile_app_pixel")
    await move_to(hass, freezer, at(2026, 2, 1, 9, 0))
    await answer(hass, "CAVE_COSTS_LATER:living_window|2026-02", None)
    sent.clear()
    slow = True
    freezer.move_to(at(2026, 2, 1, 9, 0) + POSTPONE)
    async_fire_time_changed(hass)
    await turns(entered.is_set)
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": "CAVE_COSTS_LATER:living_window|2026-02"}
    )
    await turns(lambda: False)  # the press is handled while the request is still out
    slow = False
    released.set()
    await hass.async_block_till_done()
    assert sent == ["cave_costs_living_window"]

    again = at(2026, 2, 1, 9, 0) + POSTPONE + POSTPONE
    await move_to(hass, freezer, again - timedelta(minutes=5))
    assert len(sent) == 1
    await move_to(hass, freezer, again)
    assert len(sent) == 2
    # Handed over, the postponement is gone: not at every check from then on.
    await move_to(hass, freezer, again + timedelta(minutes=5))
    assert len(sent) == 2


async def test_requests_go_through_cave_push_with_their_text_field(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    direct = async_mock_service(hass, "notify", "mobile_app_pixel")
    pushed = async_mock_service(hass, "cave_push", "send")
    hass.states.async_set("cave_push.ready", "on", {"later": True})
    await started(hass, "notify.mobile_app_pixel")
    pushed.clear()
    await move_to(hass, freezer, at(2026, 2, 1, 9, 5))

    assert direct == []
    assert [call.data["action"] for call in pushed] == ["notify.mobile_app_pixel"] * 3
    sent = pushed[0].data["data"]
    assert sent["title"]
    assert sent["message"]
    assert sent["data"]["tag"] == "cave_costs_living_window"
    assert sent["data"]["actions"][0]["behavior"] == "textInput"
