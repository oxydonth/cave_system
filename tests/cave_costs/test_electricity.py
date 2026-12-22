"""The measured devices' electricity (work package 77, rules K12 to K16): the file, and the
figures of a device's counter, computed without Home Assistant."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from fractions import Fraction
from typing import Any

import pytest

from custom_components.cave_costs import cooling, electricity
from custom_components.cave_costs.cooling import Change, PriceTimeline
from custom_components.cave_costs.counters import hour_key
from custom_components.cave_costs.schema import ConfigError, Electricity, parse
from tests.cave_costs.synthetic import HEATING_ROOMS, TZ, at, config_data, load

DRYER: dict[str, Any] = {
    "id": "dryer",
    "name": "Trockner",
    "energy": "sensor.dryer_energy",
    "max_power": 2000,
}
LAMP: dict[str, Any] = {
    "id": "lamp",
    "name": "Leselampe",
    "energy": "sensor.lamp_energy",
    "max_power": 40,
}
COOLING = {
    "rooms": [{"room": "bedroom", "energy": "sensor.unit_energy", "rated_input": "1.5"}],
}
RANGES = [
    {"from": "2026-03-10", "to": "2026-03-20", "price_per_kwh": "0.30"},
    {"from": "2026-03-21", "price_per_kwh": "0.40"},
]


def settings(**section: Any) -> Electricity:
    found = load(config_data(electricity={"devices": [DRYER], **section})).electricity
    assert found is not None
    return found


def errors(section: Any, **top: Any) -> str:
    data = config_data(electricity=section, **top)
    with pytest.raises(ConfigError) as caught:
        parse(data, HEATING_ROOMS)
    return " ".join(caught.value.errors)


# --- the file ----------------------------------------------------------------------------------


def test_a_file_without_electricity_has_none_of_it() -> None:
    assert load(config_data()).electricity is None


def test_the_devices_and_their_prices_are_read() -> None:
    found = settings(devices=[DRYER, LAMP], prices=list(reversed(RANGES)))
    assert [(d.id, d.name, d.energy, d.max_power) for d in found.devices] == [
        ("dryer", "Trockner", "sensor.dryer_energy", 2000),
        ("lamp", "Leselampe", "sensor.lamp_energy", 40),
    ]
    assert [p.price_per_kwh for p in found.prices] == [Fraction(3, 10), Fraction(2, 5)]
    assert found.priced
    assert not settings().priced
    assert settings(price_entity="input_number.price").priced


def test_the_electricity_has_its_own_price_beside_the_coolings() -> None:
    config = load(
        config_data(
            cooling={**COOLING, "prices": [{"from": "2026-01-01", "price_per_kwh": "0.20"}]},
            electricity={"devices": [DRYER]},
        )
    )
    assert config.cooling is not None
    assert config.cooling.priced
    assert config.electricity is not None
    assert not config.electricity.priced


@pytest.mark.parametrize(
    ("device", "says"),
    [
        ({"id": "home"}, "reserved for the whole flat"),
        ({"id": "base"}, "reserved for the base share"),
        ({"id": "bedroom"}, "is the id of a room"),
        ({"id": "living_window"}, "is the id of a radiator"),
        ({"id": "Dryer"}, 'field "id"'),
        ({"name": " "}, 'field "name"'),
        ({"energy": "switch.dryer"}, 'field "energy"'),
        ({"max_power": 2.3}, "must be in W"),
        ({"max_power": 30000}, "must be in W"),
        ({"max_power": "lots"}, 'field "max_power"'),
        ({"power": "sensor.x"}, 'field "power"'),
    ],
)
def test_a_wrong_device_is_named(device: dict[str, Any], says: str) -> None:
    assert says in errors({"devices": [{**DRYER, **device}]})


@pytest.mark.parametrize("key", ["id", "name", "energy", "max_power"])
def test_every_key_of_a_device_is_required(key: str) -> None:
    device = {name: value for name, value in DRYER.items() if name != key}
    assert key in errors({"devices": [device]})


def test_an_own_room_of_the_costs_is_a_room_too() -> None:
    text = errors({"devices": [{**DRYER, "id": "hall"}]}, rooms=[{"id": "hall", "name": "Flur"}])
    assert "is the id of a room" in text


def test_ids_and_counters_are_unique_the_coolings_included() -> None:
    assert "another device's id" in errors(
        {"devices": [DRYER, {**LAMP, "id": "dryer"}]},
    )
    assert "already another device's energy counter" in errors(
        {"devices": [DRYER, {**LAMP, "energy": DRYER["energy"]}]},
    )
    assert "already the cooling's energy counter" in errors(
        {"devices": [{**DRYER, "energy": "sensor.unit_energy"}]}, cooling=COOLING
    )


@pytest.mark.parametrize(
    ("section", "says"),
    [
        ({"devices": []}, "at least one device"),
        ({}, "at least one device"),
        ({"devices": [DRYER], "verified": "2026-01-01"}, "electricity.verified"),
        (
            {"devices": [DRYER], "prices": RANGES, "price_entity": "sensor.price"},
            "cannot both be given",
        ),
        (
            {"devices": [DRYER], "price_entity": "sensor.cave_costs_electricity_price"},
            "not a price of yours",
        ),
        ({"devices": [DRYER], "price_entity": "switch.price"}, "electricity.price_entity"),
        (
            {"devices": [DRYER], "prices": [RANGES[0], {**RANGES[1], "from": "2026-03-19"}]},
            "overlaps electricity.prices[0]",
        ),
        (
            {"devices": [DRYER], "prices": [RANGES[0], {**RANGES[1], "from": "2026-03-25"}]},
            "leaves a gap after electricity.prices[0]",
        ),
    ],
)
def test_a_wrong_section_is_named(section: dict[str, Any], says: str) -> None:
    assert says in errors(section)


# --- the figures (K8 over a device, K12, K13) --------------------------------------------------


def changes(*hours: tuple[datetime, float] | tuple[datetime, float, int]) -> dict[int, Change]:
    return {
        hour_key(item[0]): Change(Fraction(str(item[1])), item[2] if len(item) > 2 else 1)
        for item in hours
    }


def computed(
    found: Electricity,
    counted: dict[int, Change],
    now: datetime,
    log: list[tuple[float, Fraction | None]] | None = None,
) -> tuple[dict[tuple[str, str], cooling.Shown], list[str]]:
    figures = electricity.figures(
        found,
        PriceTimeline(log or []),
        {"dryer": {"sensor.dryer_energy": counted}},
        {},
        TZ,
    )
    return (
        electricity.build(found, figures, now, TZ),
        electricity.problems(found, figures, now, TZ),
    )


NOON = at(2026, 3, 15, 12)


def today(shown: dict[tuple[str, str], cooling.Shown]) -> cooling.Shown:
    return shown[("dryer", "today")]


def test_a_figure_is_read_from_the_start_in_kwh_and_euros() -> None:
    found = settings(prices=RANGES)
    shown, problems = computed(
        found, changes((at(2026, 3, 15, 8), 0.8), (at(2026, 3, 15, 9), 0.15)), NOON
    )
    device = today(shown)
    assert device.state == 0.95
    assert device.attributes["kind"] == device.attributes["euros_kind"] == "read"
    # 0.95 kWh at 0.30 is 28.5 cents, half up.
    assert device.attributes["euros"] == 0.29
    assert device.attributes["not_priced"] is None
    assert shown[("home", "today")].attributes["euros"] == 0.29
    assert shown[("home", "today")].attributes["devices"] == ["Trockner"]
    assert problems == []


def test_a_dip_and_its_recovery_count_nothing_and_a_reset_within_the_bound_counts() -> None:
    hours = [at(2026, 3, 15, hour) for hour in (6, 7, 8, 9)]
    counted = changes((hours[0], 1.0), (hours[1], -0.5), (hours[2], 0.5), (hours[3], 0.2))
    shown, _ = computed(settings(), counted, NOON)
    assert today(shown).state == 1.2
    # A reset is a spike in the statistics: held by the same bound as one.
    shown, problems = computed(settings(), changes((hours[0], 2.9), (hours[1], 3.1)), NOON)
    assert today(shown).state == 2.9
    assert today(shown).attributes["held_kwh"] == 3.1
    assert today(shown).attributes["held"] == ["2026-03-15 07:00"]
    (problem,) = problems
    assert "Electricity Trockner" in problem
    assert "3.10 kWh" in problem
    assert "3.00 kWh" in problem  # 2 kW, one hour, margin 1.5


def test_an_outage_of_a_day_is_counted_in_the_hour_the_counter_returns() -> None:
    found = settings(prices=RANGES)
    # 24 hours without the counter: up to 2 kW * 24 h * 1.5 = 72 kWh is plausible.
    shown, problems = computed(found, changes((at(2026, 3, 15, 8), 30.0, 24)), NOON)
    assert today(shown).state == 30.0
    assert problems == []
    shown, _ = computed(found, changes((at(2026, 3, 15, 8), 73.0, 24)), NOON)
    assert today(shown).state is None  # the one hour of the day is held: none was counted
    assert today(shown).attributes["held_kwh"] == 73.0


def test_a_price_changes_at_midnight() -> None:
    found = settings(prices=RANGES)
    counted = changes((at(2026, 3, 20, 23), 1.0), (at(2026, 3, 21, 0), 1.0))
    shown, _ = computed(found, counted, at(2026, 3, 21, 12))
    assert shown[("dryer", "yesterday")].attributes["euros"] == 0.3
    assert today(shown).attributes["euros"] == 0.4
    assert shown[("dryer", "this_month")].attributes["euros"] == 0.7


def test_a_price_that_starts_in_the_middle_of_a_month_is_never_zero_before() -> None:
    found = settings(prices=RANGES)
    counted = changes((at(2026, 3, 9, 8), 1.0), (at(2026, 3, 15, 8), 1.0))
    shown, _ = computed(found, counted, NOON)
    assert today(shown).attributes["euros"] == 0.3
    month = shown[("dryer", "this_month")]
    assert month.state == 2.0
    assert month.attributes["euros"] is None
    assert month.attributes["euros_kind"] is None
    assert month.attributes["not_priced"] == (
        "no electricity price covers 1 hour(s) with energy, 2026-03-09"
    )
    assert shown[("home", "this_month")].attributes["euros"] is None


def test_without_any_price_there_are_kwh_only() -> None:
    shown, _ = computed(settings(), changes((at(2026, 3, 15, 8), 1.0)), NOON)
    device = today(shown)
    assert device.state == 1.0
    assert device.attributes["euros"] is None
    assert device.attributes["not_priced"] == (
        "no electricity price is configured (electricity.prices or electricity.price_entity)"
    )


def test_a_price_entity_gone_for_a_day_keeps_its_last_price_and_one_that_never_was_none() -> None:
    found = settings(price_entity="input_number.price")
    counted = changes((at(2026, 3, 14, 8), 1.0), (at(2026, 3, 15, 8), 1.0))
    # The log holds prices only: while the entity was gone nothing was logged.
    log = [(at(2026, 3, 13, 0).timestamp(), Fraction("0.30"))]
    shown, _ = computed(found, counted, NOON, log)
    assert shown[("dryer", "this_month")].attributes["euros"] == 0.6
    shown, _ = computed(found, counted, NOON)
    assert shown[("dryer", "this_month")].attributes["euros"] is None


def test_the_change_to_summer_time_counts_every_hour_once() -> None:
    found = settings(prices=[{"from": "2026-01-01", "price_per_kwh": "0.50"}])
    day = date(2026, 3, 29)
    start = at(2026, 3, 29, 0)
    end = at(2026, 3, 30, 0)
    hours = range(hour_key(start), hour_key(end))
    assert len(hours) == 23
    counted = {hour: Change(Fraction("0.1")) for hour in hours}
    shown, _ = computed(found, counted, start + timedelta(hours=20))
    assert today(shown).attributes["period"] == day.isoformat()
    assert today(shown).attributes["hours"] == 23
    assert today(shown).state == 2.3
    assert today(shown).attributes["euros"] == 1.15


def test_devices_share_their_sum_to_the_cent() -> None:
    found = settings(devices=[DRYER, LAMP], prices=RANGES)
    figures = electricity.figures(
        found,
        PriceTimeline([]),
        {
            "dryer": {"sensor.dryer_energy": changes((at(2026, 3, 15, 8), 0.05))},
            "lamp": {"sensor.lamp_energy": changes((at(2026, 3, 15, 8), 0.05))},
        },
        {},
        TZ,
    )
    shown = electricity.build(found, figures, NOON, TZ)
    # 1.5 cents each, 3 cents together: the parts add up to the sum (rule K5).
    assert shown[("home", "today")].attributes["euros"] == 0.03
    parts = [shown[(scope, "today")].attributes["euros"] for scope in ("dryer", "lamp")]
    assert sorted(parts) == [0.01, 0.02]


def test_devices_are_counted_by_the_coolings_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rule K12: one way to count, not a copy of it."""
    calls: list[str] = []
    for name in ("count", "hour_price", "period_sums"):
        original = getattr(cooling, name)

        def spy(*args: Any, _name: str = name, _original: Any = original, **kwargs: Any) -> Any:
            calls.append(_name)
            return _original(*args, **kwargs)

        monkeypatch.setattr(cooling, name, spy)
    computed(settings(prices=RANGES), changes((at(2026, 3, 15, 8), 1.0)), NOON)
    assert set(calls) == {"count", "hour_price", "period_sums"}


def test_the_price_of_this_moment_by_the_ranges() -> None:
    found = settings(prices=RANGES)
    assert electricity.current_price(found, at(2026, 3, 9, 23, 59), TZ) is None
    assert electricity.current_price(found, at(2026, 3, 20, 23, 59), TZ) == Fraction("0.3")
    assert electricity.current_price(found, at(2026, 3, 21, 0, 0), TZ) == Fraction("0.4")
    assert electricity.current_price(settings(), NOON, TZ) is None


def two(prices: list[dict[str, str]], **hours: dict[int, Change]) -> dict[tuple[str, str], Any]:
    found = settings(devices=[DRYER, LAMP], prices=prices)
    counted = {name: {f"sensor.{name}_energy": value} for name, value in hours.items()}
    figures = electricity.figures(found, PriceTimeline([]), counted, {}, TZ)
    return electricity.build(found, figures, NOON, TZ)


def test_an_unpriced_hour_of_one_device_leaves_the_others_their_euros() -> None:
    prices = [{"from": "2026-03-15", "price_per_kwh": "0.30"}]
    shown = two(
        prices,
        dryer=changes((at(2026, 3, 15, 8), 1.0)),
        lamp=changes((at(2026, 3, 14, 8), 0.05), (at(2026, 3, 15, 8), 0.05)),
    )
    dryer, lamp = shown[("dryer", "this_month")], shown[("lamp", "this_month")]
    home = shown[("home", "this_month")]
    assert dryer.attributes["euros"] == 0.3
    assert dryer.attributes["not_priced"] is None
    assert lamp.attributes["euros"] is None
    assert home.attributes["euros"] is None
    for found in (lamp, home):
        assert found.attributes["not_priced"] == (
            "no electricity price covers 1 hour(s) with energy, 2026-03-14"
        )


def test_a_period_in_which_no_hour_was_counted_says_nothing() -> None:
    shown = two(
        [{"from": "2026-01-01", "price_per_kwh": "0.30"}],
        dryer=changes((at(2026, 3, 15, 8), 1.0)),
        lamp={},
    )
    for scope in ("home", "dryer", "lamp"):
        before = shown[(scope, "last_year")]
        assert before.state is None, scope
        assert before.attributes["euros"] is None
        assert before.attributes["kind"] is None
    assert shown[("lamp", "today")].state is None
    assert shown[("dryer", "today")].state == 1.0
    assert shown[("home", "today")].attributes["euros"] == 0.3
    # An hour that was counted and used nothing is a zero.
    idle = two([], dryer=changes((at(2026, 3, 15, 8), 0.0)), lamp={})
    assert idle[("dryer", "today")].state == 0.0


def test_an_id_that_only_a_cooled_room_has_is_taken() -> None:
    section = {"devices": [{**DRYER, "id": "studio"}]}
    studio = {"rooms": [{**COOLING["rooms"][0], "room": "studio"}]}
    assert "is the id of a room" in errors(section, cooling=studio)
    with pytest.raises(ConfigError) as caught:  # a room of cooling.yaml that costs nothing
        parse(config_data(electricity=section), HEATING_ROOMS, {"studio": "Studio"})
    assert "is the id of a room" in " ".join(caught.value.errors)


def test_a_held_hour_older_than_the_problem_days_is_no_problem_any_more() -> None:
    held = changes((at(2026, 3, 15, 8), 30.0))
    for days, expected in ((cooling.PROBLEM_DAYS - 1, 1), (cooling.PROBLEM_DAYS + 1, 0)):
        _, problems = computed(settings(), held, at(2026, 3, 15, 8) + timedelta(days=days))
        assert len(problems) == expected, days
