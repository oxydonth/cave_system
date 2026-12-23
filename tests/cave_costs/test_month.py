"""The month in numbers for the costs (work package 84, rules Y8 to Y13), without Home Assistant:
a month that is over shows the figures of "last month", and a constant use shows no difference."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant.common import MockUser

from custom_components.cave_costs import cooling, electricity, month, report
from custom_components.cave_costs.const import DOMAIN
from custom_components.cave_costs.cooling import CountedHour, PriceTimeline
from custom_components.cave_costs.counters import hour_key
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.month_days import ranges
from custom_components.cave_costs.schema import CostsConfig
from tests.cave_costs.rig import start_costs
from tests.cave_costs.synthetic import (
    BILL_2025,
    TZ,
    at,
    config_data,
    load,
    record,
    with_factors,
    year_of_readings,
)
from tests.cave_costs.test_electricity import DRYER, LAMP, changes
from tests.cave_costs.test_electricity import RANGES as PRICES

ALL = ("living_window", "bedroom_wall", "bathroom_towel")
LANDLORD = [{"from": "2025-01-01", "price_per_unit": "0.085", "source": "landlord"}]


def asked(
    config: CostsConfig,
    ledger: Ledger,
    now: datetime,
    month_asked: str,
    *,
    measured: Any = None,
    cooled: Any = None,
    language: str = "en",
) -> tuple[dict[str, Any], report.Report]:
    built = report.build(config, ledger, now, TZ)
    today = now.date()
    found = month.answer(
        config,
        built.chains,
        built.days,
        built.rough,
        measured or {},
        cooled or {},
        ranges(month_asked, today),
        today,
        TZ,
        language,
    )
    return found, built


def february(config: CostsConfig) -> Ledger:
    ledger = year_of_readings(config)
    for radiator, value in zip(ALL, (300, 150, 90), strict=True):
        record(ledger, config, radiator, at(2026, 2, 1), value)
    return ledger


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (with_factors(config_data(bills=[BILL_2025])), "provisional"),
        (with_factors(config_data(prices=LANDLORD)), None),
        (config_data(advance_payment={"monthly": 85}), "rough"),
        (config_data(), None),
    ],
    ids=["bill", "price", "rough", "no price"],
)
def test_a_month_that_is_over_shows_the_figure_of_last_month_to_the_cent(
    data: dict[str, Any], kind: str | None
) -> None:
    config = load(data)
    found, built = asked(config, february(config), at(2026, 2, 3, 12), "2026-01")

    heating = found["heating"]
    units = built.units[("home", "last_month")]
    cost = built.costs[("home", "last_month")]
    assert heating["units"]["now"]["value"] == units.state
    assert heating["units"]["now"]["basis"] == units.attributes["basis"]
    assert heating["euros"]["now"]["value"] == cost.state
    if kind is not None:
        assert heating["euros"]["now"]["kind"] == kind == cost.attributes["kind"]


def test_without_a_price_there_are_units_and_no_euros_and_it_is_said() -> None:
    config = load(config_data())
    found, _ = asked(config, february(config), at(2026, 2, 3, 12), "2026-01")

    assert found["heating"]["euros"]["now"]["value"] is None
    assert found["heating"]["units"]["now"]["value"] == 270 + 130 + 80
    before = found["heating"]["euros"]["before"]
    assert (before["change"], before["why"]) == (None, "unknown")
    assert any("price" in note for note in found["notes"])


def test_the_reservations_are_written_in_the_language_asked_for() -> None:
    config = load(config_data())
    english, _ = asked(config, february(config), at(2026, 2, 3, 12), "2026-01")
    german, _ = asked(config, february(config), at(2026, 2, 3, 12), "2026-01", language="de")

    assert english["notes"]
    assert len(german["notes"]) == len(english["notes"])
    assert not set(german["notes"]) & set(english["notes"])


def test_raw_units_are_never_compared_with_rated_ones() -> None:
    data = with_factors(config_data())
    # An exchange on 15 January whose new allocator has no factor yet: January is raw.
    data["radiators"][0]["exchanges"] = [
        {"date": "2026-01-15", "final_value": 100, "serial": "90000009", "start_value": 0}
    ]
    data["radiators"][0]["ratings"][0]["to"] = "2026-01-14"
    data["radiators"][0]["ratings"].append({"from": "2026-01-15"})
    config = load(data)
    found, _ = asked(config, february(config), at(2026, 2, 3, 12), "2026-01")

    units = found["heating"]["units"]
    assert units["now"]["basis"] == "raw"
    assert units["before"]["basis"] == "rated"
    assert (units["before"]["change"], units["before"]["why"]) == (None, "basis")


def test_the_running_month_sums_the_estimated_days_and_says_so() -> None:
    config = load(with_factors(config_data(prices=LANDLORD)))
    ledger = february(config)
    found, built = asked(config, ledger, at(2026, 2, 20, 12), "2026-02")

    days = built.days
    counted = [
        date(2026, 2, n)
        for n in range(1, 20)
        if all(
            date(2026, 2, n) in days[r].raw and date(2026, 2, n) not in days[r].unknown for r in ALL
        )
    ]
    units = found["heating"]["units"]["now"]
    assert units["days"] == len(counted)
    if counted:
        assert units["kind"] == "estimated"
        total = sum(days[r].rated[day] for r in ALL for day in counted)  # type: ignore[index]
        assert units["value"] == total / 100


# --- devices (Y10, Y11, rules K12 to K16) ------------------------------------------------------


def device_config() -> CostsConfig:
    return load(config_data(electricity={"devices": [DRYER], "prices": PRICES}))


def measured_for(
    config: CostsConfig, per_hour: list[tuple[datetime, float]]
) -> dict[str, electricity.RoomFigures]:
    settings = config.electricity
    assert settings is not None
    return electricity.figures(
        settings,
        PriceTimeline([]),
        {"dryer": {"sensor.dryer_energy": changes(*per_hour)}},
        {},
        TZ,
    )


def hourly(first: datetime, last: datetime, kwh: float) -> list[tuple[datetime, float]]:
    found = []
    moment = first
    while moment < last:
        found.append((moment, kwh))
        moment = datetime.fromtimestamp(moment.timestamp() + 3600, TZ)
    return found


def test_a_constant_use_shows_no_difference_in_any_pair_of_months() -> None:
    config = device_config()
    # A kWh a day, in one hour at noon, over fifteen months with both clock changes.
    days = [(at(2025, 1, 1, 12) + timedelta(days=n), 1.0) for n in range(480)]
    measured = measured_for(config, [(when.replace(hour=12), kwh) for when, kwh in days])
    ledger = Ledger()
    for year, month_number in [(2025, m) for m in range(2, 13)] + [(2026, m) for m in (1, 2, 3)]:
        found, _ = asked(
            config,
            ledger,
            at(2026, 4, 2, 12),
            f"{year}-{month_number:02d}",
            measured=measured,
        )
        total = found["devices_total"]["kwh"]
        for key in ("before", "year"):
            if total[key]["why"] is None:
                assert total[key]["change"] == 0.0, (year, month_number, key)
        assert total["before"]["why"] is None


def test_a_month_of_devices_equals_the_entity_of_last_month_and_a_held_hour_blocks_change() -> None:
    config = device_config()
    hours = [(at(2026, 1, n, 12), 1.5) for n in range(1, 32)]
    hours += [(at(2026, 2, n, 12), 1.5) for n in range(1, 29)]
    hours += [(at(2026, 2, 10, 14), 50.0)]  # more than the dryer can draw in an hour
    measured = measured_for(config, hours)
    settings = config.electricity
    assert settings is not None
    shown = electricity.build(settings, measured, at(2026, 3, 2, 12), TZ)

    found, _ = asked(config, Ledger(), at(2026, 3, 2, 12), "2026-02", measured=measured)

    (device,) = found["devices"]
    entity = shown[("dryer", "last_month")]
    assert device["kwh"]["now"]["value"] == entity.state == 42.0
    assert device["euros"]["now"]["value"] == entity.attributes["euros"]
    assert (device["kwh"]["before"]["change"], device["kwh"]["before"]["why"]) == (None, "held")
    assert found["devices_total"]["kwh"]["before"]["why"] == "held"
    assert any("implausible" in note or "held" in note for note in found["notes"])


# --- the service -------------------------------------------------------------------------------


async def call_month(
    hass: HomeAssistant, asked_for: str | None = None, **more: Any
) -> dict[str, Any]:
    data = {} if asked_for is None else {"month": asked_for}
    return await hass.services.async_call(
        DOMAIN, "month", data, blocking=True, return_response=True, **more
    )


async def test_a_user_who_is_no_administrator_gets_the_answer(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, local_auth: Any
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 2, 3, 12))
    await start_costs(hass, with_factors(config_data()))
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    partner = MockUser(groups=[group]).add_to_hass(hass)

    found = await call_month(hass, context=Context(user_id=partner.id))

    assert found["month"] == "2026-02"


@pytest.mark.parametrize(
    ("when", "key"), [("2026-03", "month_future"), ("2020-01", "month_before")]
)
async def test_a_month_before_the_first_data_or_after_the_running_one_is_refused(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: str, key: str
) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 2, 3, 12))
    await start_costs(hass, with_factors(config_data()))

    with pytest.raises(ServiceValidationError) as refused:
        await call_month(hass, when)

    assert refused.value.translation_key == key


# --- a sum is compared only when the same parts make it up --------------------------------------


def daily_kwh(first: datetime, days: int, kwh: float) -> list[tuple[datetime, float]]:
    return [(first + timedelta(days=n), kwh) for n in range(days)]


def two_devices(
    prices: list[dict[str, str]] | None = None, **per_device: list[tuple[datetime, float]]
) -> tuple[CostsConfig, Any]:
    section: dict[str, Any] = {"devices": [DRYER, LAMP]}
    if prices:
        section["prices"] = prices
    config = load(config_data(electricity=section))
    settings = config.electricity
    assert settings is not None
    measured = electricity.figures(
        settings,
        PriceTimeline([]),
        {
            device: {f"sensor.{device}_energy": changes(*hours)}
            for device, hours in per_device.items()
        },
        {},
        TZ,
    )
    return config, measured


def test_a_device_counted_for_fewer_days_leaves_the_sum_without_a_change() -> None:
    # 0.03 kWh a day each. The lamp is counted from 20 January: 12 of January's 31 days. A sum of
    # January would be 31 x 0.03 + 12 x 0.03 over "31 days" against 28 x 0.06 over 28: +44 %
    # where nothing changed.
    config, measured = two_devices(
        dryer=daily_kwh(at(2026, 1, 1, 12), 59, 0.03),
        lamp=daily_kwh(at(2026, 1, 20, 12), 40, 0.03),
    )
    found, _ = asked(config, Ledger(), at(2026, 3, 2, 12), "2026-02", measured=measured)

    total = found["devices_total"]["kwh"]["before"]
    assert (total["change"], total["why"]) == (None, "changed")


def test_the_same_devices_for_the_same_days_are_compared() -> None:
    config, measured = two_devices(
        dryer=daily_kwh(at(2026, 1, 1, 12), 31, 0.04) + daily_kwh(at(2026, 2, 1, 12), 28, 0.06),
        lamp=daily_kwh(at(2026, 1, 1, 12), 59, 0.02),
    )
    found, _ = asked(config, Ledger(), at(2026, 3, 2, 12), "2026-02", measured=measured)

    # January 0.06 a day, February 0.08 a day: 0.08 / 0.06 - 1 = +33 %.
    total = found["devices_total"]["kwh"]["before"]
    assert (total["change"], total["why"]) == (33.0, None)


def test_a_device_only_one_month_had_leaves_the_sum_without_a_change() -> None:
    config, measured = two_devices(
        dryer=daily_kwh(at(2026, 1, 1, 12), 59, 0.03),
        lamp=daily_kwh(at(2026, 2, 1, 12), 28, 0.03),
    )
    found, _ = asked(config, Ledger(), at(2026, 3, 2, 12), "2026-02", measured=measured)

    assert found["devices_total"]["kwh"]["before"]["why"] == "changed"


def test_days_before_a_devices_first_hour_are_not_counted_and_dearest_stands_first() -> None:
    config, measured = two_devices(
        prices=[{"from": "2025-01-01", "price_per_kwh": "0.34"}],
        dryer=daily_kwh(at(2026, 2, 1, 12), 28, 0.03),
        lamp=daily_kwh(at(2026, 2, 20, 12), 9, 0.02),
    )
    found, _ = asked(config, Ledger(), at(2026, 3, 2, 12), "2026-02", measured=measured)

    assert [(d["name"], d["kwh"]["now"]["days"]) for d in found["devices"]] == [
        ("Trockner", 28),
        ("Leselampe", 9),
    ]
    # 0.84 and 0.18 kWh at 0.34: by the euros, not only by the kWh.
    assert [d["euros"]["now"]["value"] for d in found["devices"]] == [0.29, 0.06]


def cooling_home(since: datetime) -> tuple[CostsConfig, Any]:
    rooms = [
        {"room": room, "energy": f"sensor.{room}_unit_energy", "rated_input": "1.5"}
        for room in ("bedroom", "living_room")
    ]
    config = load(config_data(cooling={"rooms": rooms}))
    settings = config.cooling
    assert settings is not None

    def room(hours: list[tuple[datetime, float]]) -> Any:
        counted = [CountedHour(hour_key(when), Fraction(str(kwh))) for when, kwh in hours]
        return cooling.room_figures(settings, PriceTimeline([]), counted, {}, TZ)

    days = (at(2026, 3, 1, 12) - since).days
    return config, {
        "bedroom": room(daily_kwh(at(2026, 1, 1, 12), 59, 0.3)),
        "living_room": room(daily_kwh(since, days, 0.3)),
    }


@pytest.mark.parametrize(
    ("since", "change", "why"),
    [(at(2026, 1, 1, 12), 0.0, None), (at(2026, 1, 20, 12), None, "changed")],
    ids=["both rooms all along", "one room since 20 January"],
)
def test_the_cooled_rooms_together(since: datetime, change: float | None, why: str | None) -> None:
    config, cooled = cooling_home(since)
    found, _ = asked(config, Ledger(), at(2026, 3, 2, 12), "2026-02", cooled=cooled)

    total = found["cooling"]["kwh"]
    # 0.3 kWh a day and room: 28 x 0.6 in February; no change while both rooms ran all along.
    assert total["now"]["value"] == 16.8
    assert (total["before"]["change"], total["before"]["why"]) == (change, why)


def test_euros_that_miss_a_base_share_on_one_side_are_not_compared() -> None:
    # A bill gives the base share of 2025 only.
    prices = [{"from": "2025-01-01", "price_per_unit": "0.085", "source": "landlord"}]
    config = load(with_factors(config_data(prices=prices)))
    ledger = february(config)
    heat, _ = asked(config, ledger, at(2026, 2, 3, 12), "2026-01")
    sides = heat["heating"]["euros"]
    assert sides["now"]["base_known"] == sides["before"]["base_known"]

    built = report.build(config, ledger, at(2026, 2, 3, 12), TZ)
    spans = ranges("2026-01", date(2026, 2, 3))
    original = month._estimated

    def figure_of(known: bool) -> Any:
        def read(*args: Any) -> Any:
            found = original(config, built.days, args[2], built.rough)
            assert found.figure is not None
            found.figure.base_known = known and args[2].first.month == 1
            return found.figure

        return read

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(month, "_read_month", figure_of(True))
        shown, _found = month.heating(config, built.chains, built.days, built.rough, spans, TZ)

    assert (shown["euros"]["before"]["change"], shown["euros"]["before"]["why"]) == (
        None,
        "base_share",
    )


def running(config: CostsConfig) -> Ledger:
    """February so far, read again on the 25th: its days are estimated between the readings."""
    ledger = february(config)
    for radiator, value in zip(ALL, (500, 250, 150), strict=True):
        record(ledger, config, radiator, at(2026, 2, 25), value)
    return ledger


def test_a_change_between_an_estimate_and_a_reading_has_the_weaker_kind() -> None:
    config = load(with_factors(config_data(prices=LANDLORD)))
    # February is over and was not read on 1 March: it is the estimate, January is read.
    found, _ = asked(config, running(config), at(2026, 3, 2, 12), "2026-02")

    units = found["heating"]["units"]
    assert (units["now"]["kind"], units["before"]["kind"]) == ("estimated", "read")
    assert units["before"]["change_kind"] == "estimated"


def test_a_day_the_estimate_does_not_know_is_not_counted() -> None:
    config = load(with_factors(config_data(prices=LANDLORD)))
    built = report.build(config, running(config), at(2026, 2, 20, 12), TZ)
    spans = ranges("2026-02", date(2026, 2, 20))
    before, _ = month.heating(config, built.chains, built.days, built.rough, spans, TZ)
    days = before["units"]["now"]["days"]
    built.days["bedroom_wall"].unknown.add(date(2026, 2, 5))

    after, _ = month.heating(config, built.chains, built.days, built.rough, spans, TZ)

    assert days > 0
    assert after["units"]["now"]["days"] == days - 1
