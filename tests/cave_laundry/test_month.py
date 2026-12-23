"""The month in numbers for the laundry (work package 84, rules Y6 and Y8 to Y11): which day a
run counts to, from when runs count, and what a missing kWh does to a comparison."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant.common import MockUser

from custom_components.cave_laundry.const import DOMAIN
from custom_components.cave_laundry.month import answer
from custom_components.cave_laundry.month_days import ranges
from custom_components.cave_laundry.runs import Run
from tests.cave_laundry import test_integration
from tests.cave_laundry.test_integration import Home

home = test_integration.home  # the fixture of the laundry's Home Assistant tests

TZ = ZoneInfo("Europe/Berlin")
MACHINES = {"washing_machine": "Washer"}
TODAY = date(2027, 3, 1)


def run(day: str, clock: str = "12:00", kwh: float | None = 1.0, euros: float | None = 0.3) -> Run:
    finished = datetime.fromisoformat(f"{day} {clock}").replace(tzinfo=TZ)
    return Run("washing_machine", int(finished.timestamp()), 60, kwh, euros)


def daily(first: str, days: int, **more: Any) -> list[Run]:
    start = date.fromisoformat(first).toordinal()
    return [run(date.fromordinal(start + n).isoformat(), **more) for n in range(days)]


def asked(runs: list[Run], month: str = "2027-02", since: str = "2026-01-01") -> dict[str, Any]:
    (found,) = answer(MACHINES, runs, since, ranges(month, TODAY), TZ)["machines"]
    return found


def test_a_run_counts_to_the_local_day_it_finished() -> None:
    found = asked([run("2027-01-31", "23:59"), run("2027-02-01", "00:01")])

    assert found["runs"]["now"]["value"] == 1
    assert found["runs"]["before"]["value"] == 1


def test_one_run_a_day_is_the_same_use_in_months_of_different_length() -> None:
    found = asked(daily("2026-02-01", 28) + daily("2027-01-01", 31) + daily("2027-02-01", 28))

    assert [found["runs"][key]["value"] for key in ("now", "before", "year")] == [28, 31, 28]
    for key in ("before", "year"):
        assert "change" not in found["runs"][key]  # runs are numbers, with no percentage
        assert found["kwh"][key]["change"] == 0


def test_runs_count_from_the_day_their_list_began() -> None:
    found = asked(daily("2027-01-20", 12) + daily("2027-02-01", 28), since="2027-01-20")

    assert found["runs"]["before"] == {"value": 12, "days": 12}
    assert found["runs"]["year"] == {"value": None, "days": 0}
    assert found["kwh"]["before"]["why"] == "gaps"
    assert found["kwh"]["year"]["why"] == "unknown"


def test_a_run_without_kwh_blocks_the_difference_and_says_how_many_are_known() -> None:
    before = daily("2027-01-01", 31)
    now = [*daily("2027-02-01", 27), run("2027-02-28", kwh=None, euros=None)]

    found = asked(before + now)

    assert found["kwh"]["now"] == {"value": 27.0, "days": 28, "known": 27}
    assert found["kwh"]["before"]["why"] == "incomplete"
    assert found["euros"]["before"]["why"] == "incomplete"
    assert found["runs"]["before"]["value"] == 31


def test_a_compared_month_that_lacks_a_runs_kwh_is_not_compared() -> None:
    before = [*daily("2027-01-01", 30), run("2027-01-31", kwh=None, euros=None)]

    found = asked(before + daily("2027-02-01", 28))

    assert found["kwh"]["before"]["known"] == 30
    for part in ("kwh", "euros"):
        assert (found[part]["before"]["change"], found[part]["before"]["why"]) == (
            None,
            "incomplete",
        )


def test_a_machine_no_longer_in_the_file_keeps_its_runs() -> None:
    gone = [Run("old_dryer", r.finished, 60, 2.0, 0.6) for r in daily("2027-02-01", 3)]

    machines = answer(MACHINES, gone, "2026-01-01", ranges("2027-02", TODAY), TZ)["machines"]

    assert [(m["name"], m["runs"]["now"]["value"]) for m in machines] == [
        ("Washer", 0),
        ("old_dryer", 3),
    ]


def test_a_range_whose_runs_have_no_price_has_no_euros_and_not_zero() -> None:
    found = asked(daily("2027-02-01", 28, euros=None))

    assert found["euros"]["now"] == {"value": None, "days": 0, "known": 0}
    assert found["kwh"]["now"]["value"] == 28.0


def test_no_time_of_a_run_is_in_the_answer() -> None:
    finished = run("2027-02-10", "07:31")

    text = str(answer(MACHINES, [finished], "2026-01-01", ranges("2027-02", TODAY), TZ))

    assert str(finished.finished) not in text
    assert "07:31" not in text
    assert "2027-02-10" not in text


async def month(hass: HomeAssistant, asked: str | None = None, **more: Any) -> dict[str, Any]:
    data = {} if asked is None else {"month": asked}
    return await hass.services.async_call(
        DOMAIN, "month", data, blocking=True, return_response=True, **more
    )


async def test_a_user_who_is_no_administrator_gets_the_answer(
    hass: HomeAssistant, home: Home, local_auth: Any
) -> None:
    await home.start()
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    partner = MockUser(groups=[group]).add_to_hass(hass)

    found = await month(hass, context=Context(user_id=partner.id))

    assert [machine["runs"]["now"]["value"] for machine in found["machines"]]


@pytest.mark.parametrize(
    ("when", "key"), [("2126-01", "month_future"), ("2020-01", "month_before")]
)
async def test_a_month_before_the_list_or_after_the_running_one_is_refused(
    hass: HomeAssistant, home: Home, when: str, key: str
) -> None:
    await home.start()

    with pytest.raises(ServiceValidationError) as refused:
        await month(hass, when)

    assert refused.value.translation_key == key
