"""What a run cost (work package 77, rules K13 to K15): the file's ``price_entity``, a run priced
at its end, and a laundry that is as before without a price."""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_mock_service

from custom_components.cave_laundry.language import written
from custom_components.cave_laundry.logic import (
    MachineLogic,
    Notify,
    Reason,
    StoredMachine,
    cost,
)
from custom_components.cave_laundry.schema import ConfigError, parse
from tests.cave_laundry.rig import T0, Rig, machine
from tests.cave_laundry.test_integration import (
    ENERGY,
    FILE,
    POWER,
    SENSOR,
    Home,
    home,  # noqa: F401  (fixture)
)

SETTING = "input_select.cave_message_language"
PRICE = "input_number.electricity_price"
OWN = "sensor.cave_costs_electricity_price"
PRICED = {**FILE, "price_entity": PRICE}


# --- the file ----------------------------------------------------------------------------------


@pytest.mark.parametrize("entity", [PRICE, "number.price", "sensor.price", OWN])
def test_a_price_entity_and_the_costs_own_price_are_accepted(entity: str) -> None:
    assert parse({**FILE, "price_entity": entity}).price_entity == entity


def test_a_file_without_a_price_entity_has_none() -> None:
    assert parse(FILE).price_entity is None


@pytest.mark.parametrize(
    "entity",
    [
        "switch.price",
        "0.3",
        "sensor.cave_costs_home_electricity_today",
        "number.cave_costs_electricity_price",
        "sensor.cave_laundry_dryer",
    ],
)
def test_another_entity_is_no_price(entity: str) -> None:
    with pytest.raises(ConfigError) as caught:
        parse({**FILE, "price_entity": entity})
    assert 'field "price_entity"' in " ".join(caught.value.errors).lower()


@pytest.mark.parametrize("key", ["power", "energy"])
def test_the_costs_price_is_an_exception_for_price_entity_only(key: str) -> None:
    first = {**FILE["machines"][0], key: OWN}
    with pytest.raises(ConfigError) as caught:
        parse({**FILE, "machines": [first]})
    assert "an entity of the system itself" in " ".join(caught.value.errors)


# --- the rules ---------------------------------------------------------------------------------


def priced_rig(price: float | None, why: str | None = None, **kwargs: Any) -> Rig:
    rig = Rig(**kwargs)
    rig.logic = MachineLogic(
        rig.config, rig.refresh, format_time=rig.clock, price=lambda: (price, why)
    )
    return rig


def run(rig: Rig, energy: bool = True, start: float = T0) -> Notify:
    """A run of 72 minutes and 0.96 kWh, to its notification."""
    if energy:
        rig.energy(start, 10.0)
    rig.power(start, 200.0)
    if energy:
        rig.energy(start + 60 * 60, 10.96)
    rig.power(start + 72 * 60, 0.5)
    rig.at(start + 100 * 60)
    ((_, told),) = rig.notifications()
    return told


@pytest.mark.parametrize(
    ("price", "energy", "english", "german", "euros", "reason"),
    [
        (0.3, True, "1 h 12 min, 1.0 kWh, 0.29 €.", "1,0 kWh, 0,29 €.", 0.29, None),
        (None, True, "1 h 12 min, 1.0 kWh.", "1,0 kWh.", None, "gone"),
        (-0.1, True, "1.0 kWh, -0.10 €.", "1,0 kWh, -0,10 €.", -0.1, None),
        (
            0.3,
            False,
            "1 h 12 min, energy not known.",
            "Verbrauch unbekannt.",
            None,
            "the energy of this run is not known",
        ),
    ],
)
def test_a_run_is_priced_at_its_end(
    price: float | None,
    energy: bool,
    english: str,
    german: str,
    euros: float | None,
    reason: str | None,
) -> None:
    rig = priced_rig(price, None if price is not None else "gone")
    told = run(rig, energy)
    assert str(told.message).endswith(english)
    assert written(told.message, "de").endswith(german)
    assert rig.logic.run.euros == euros
    assert rig.logic.run.not_priced == reason


def test_without_a_price_entity_the_message_is_the_one_of_today() -> None:
    rig = Rig()
    told = run(rig)
    assert str(told.message) == "Waschmaschine is done: 1 h 12 min, 1.0 kWh."
    assert rig.logic.run.euros is None
    assert rig.logic.run.not_priced is None


def test_a_cent_is_rounded_half_up_and_zero_has_no_sign() -> None:
    assert cost(0.95, 0.3) == 0.29
    assert cost(0.05, 0.3) == 0.02
    assert str(cost(0.01, -0.1)) == "0.0"


def test_a_price_that_changes_or_goes_during_the_run_counts_as_it_is_at_the_end() -> None:
    now: list[tuple[float | None, str | None]] = [(0.3, None)]
    rig = Rig()
    rig.logic = MachineLogic(rig.config, rig.refresh, price=lambda: now[0])
    rig.energy(T0, 10.0)
    rig.power(T0, 200.0)
    now[0] = (None, "the price entity is unavailable")
    rig.energy(T0 + 3600, 11.0)
    rig.power(T0 + 3600, 0.5)
    rig.at(T0 + 6000)
    assert rig.logic.run.euros is None
    assert rig.logic.run.not_priced == "the price entity is unavailable"
    # A run once priced does not change when the price does, and a reminder says the same.
    rig = Rig(machine(remind_after=1800))
    now[0] = (0.3, None)
    rig.logic = MachineLogic(rig.config, rig.refresh, price=lambda: now[0])
    rig.energy(T0, 10.0)
    rig.power(T0, 200.0)
    rig.energy(T0 + 3600, 11.0)
    rig.power(T0 + 3600, 0.5)
    rig.at(T0 + 4300)
    now[0] = (9.0, None)
    rig.at(T0 + 4200 + 1800 + 100)
    first, reminder = (str(n.message) for _, n in rig.notifications())
    assert first.endswith(", 1.0 kWh, 0.30 €.")
    assert "1.0 kWh, 0.30 €." in reminder


def test_a_stopped_run_says_what_it_cost_too() -> None:
    rig = priced_rig(0.3)
    rig.energy(T0, 10.0)
    rig.power(T0, 200.0)
    rig.switch(T0 + 1800, False)
    rig.energy(T0 + 1800, 11.0)
    rig.power(T0 + 3600, 0.5)
    rig.at(T0 + 6000)
    ((_, told),) = rig.notifications()
    assert str(told.message).endswith("1.0 kWh, 0.30 €.")
    assert "switched off" in str(told.message)
    assert written(told.message, "de").endswith("1,0 kWh, 0,30 €.")


def test_what_a_run_cost_outlasts_a_restart() -> None:
    rig = priced_rig(0.3)
    run(rig)
    stored = StoredMachine.from_dict(rig.logic.stored().to_dict(), T0 + 7000)
    assert (stored.euros, stored.not_priced) == (0.29, None)
    with pytest.raises(ValueError, match="not_priced"):
        StoredMachine.from_dict({**rig.logic.stored().to_dict(), "not_priced": 3}, T0 + 7000)


# --- in Home Assistant -------------------------------------------------------------------------


def set_price(hass: HomeAssistant, value: str, unit: str | None = "EUR/kWh") -> None:
    hass.states.async_set(PRICE, value, {} if unit is None else {"unit_of_measurement": unit})


@pytest.mark.parametrize(
    ("language", "message"),
    [
        ("English", "Waschmaschine is done: 31 min, 0.9 kWh, 0.29 €."),
        ("Deutsch", "Waschmaschine ist fertig: 31 Min., 0,9 kWh, 0,29 €."),
    ],
)
async def test_the_message_and_the_sensor_name_the_euros(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    language: str,
    message: str,
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    hass.states.async_set(SETTING, language)
    set_price(hass, "0.32")
    await home.start(PRICED)
    await home.run_to_done()
    (call,) = sent
    assert call.data["message"] == message
    assert home.attribute(SENSOR, "euros") == 0.29
    assert home.attribute(SENSOR, "not_priced") is None


@pytest.mark.parametrize(
    ("value", "unit", "why"),
    [
        (None, None, "does not exist"),
        ("unavailable", "EUR/kWh", "is unavailable"),
        ("unknown", "EUR/kWh", "is unknown"),
        ("cheap", "EUR/kWh", "is not a number"),
        ("nan", "EUR/kWh", "is not a number"),
        ("30", "ct/kWh", "has the unit ct/kWh, not EUR/kWh"),
        ("0.3", None, "has no unit, not EUR/kWh"),
    ],
)
async def test_an_unusable_price_gives_no_euros_and_the_message_of_today(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    value: str | None,
    unit: str | None,
    why: str,
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    if value is not None:
        set_price(hass, value, unit)
    await home.start(PRICED)
    await home.run_to_done()
    (call,) = sent
    assert call.data["message"] == "Waschmaschine is done: 31 min, 0.9 kWh."
    assert home.attribute(SENSOR, "euros") is None
    assert home.attribute(SENSOR, "not_priced") == f"the price entity {PRICE} {why}"


async def test_without_a_price_entity_there_is_no_attribute_of_it(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    async_mock_service(hass, "script", "cave_notify")
    set_price(hass, "0.32")
    await home.start()
    await home.run_to_done()
    found = hass.states.get(SENSOR)
    assert found is not None
    assert not {"euros", "not_priced"} & set(found.attributes)


async def test_a_price_that_appears_after_the_laundry_started_prices_the_run(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    """The costs may start after the laundry: the price is read at the run's end."""
    sent = async_mock_service(hass, "script", "cave_notify")
    await home.start({**FILE, "price_entity": OWN})
    await home.power(200.0, then=60)
    hass.states.async_set(OWN, "0.32", {"unit_of_measurement": "EUR/kWh"})
    await home.tick(30 * 60)
    hass.states.async_set(ENERGY, "12.9", {"unit_of_measurement": "kWh"})
    await home.power(0.5, then=10 * 60)
    (call,) = sent
    assert call.data["message"].endswith("0.29 €.")


async def test_a_restart_in_the_middle_of_a_run_prices_it_at_its_end(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
    freezer: FrozenDateTimeFactory,
) -> None:
    sent = async_mock_service(hass, "script", "cave_notify")
    set_price(hass, "0.50")
    await home.start(PRICED)
    await home.power(200.0, then=30 * 60)
    assert home.state(SENSOR) == "running"
    await hass.config_entries.async_reload(home.entry().entry_id)
    await hass.async_block_till_done()
    assert home.state(SENSOR) == "running"
    set_price(hass, "0.32")
    hass.states.async_set(ENERGY, "12.9", {"unit_of_measurement": "kWh"})
    await home.power(0.5, then=60)
    hass.states.async_set(POWER, "0.4", {"unit_of_measurement": "W"})
    await home.tick(20 * 60)
    (call,) = sent
    assert call.data["message"].endswith("0.9 kWh, 0.29 €.")


async def test_the_card_names_the_euros_where_a_run_has_them(
    hass: HomeAssistant,
    home: Home,  # noqa: F811
) -> None:
    """The laundry card's text (tools/render_dashboard.py) rendered by Home Assistant itself."""
    from homeassistant.helpers.template import Template

    from tools.render_dashboard import laundry_template, parse_laundry

    async_mock_service(hass, "script", "cave_notify")
    set_price(hass, "0.32")
    await home.start(PRICED)
    await home.run_to_done()

    def card(data: dict[str, Any]) -> str:
        text = laundry_template(parse_laundry(data))
        return str(Template(text, hass).async_render(parse_result=False)).splitlines()[0]

    assert card(PRICED).endswith("(31 min, 0.9 kWh, 0.29 €)")
    assert card(FILE).endswith("(31 min, 0.9 kWh)")
    # A run without euros says none, not zero.
    hass.states.async_set(SENSOR, "done", {"duration": 31, "energy": 0.9})
    assert card(PRICED).endswith("(31 min, 0.9 kWh)")


def test_a_run_whose_plug_could_not_be_reached_says_what_it_cost_too() -> None:
    rig = priced_rig(0.3)
    rig.energy(T0, 10.0)
    rig.power(T0, 200.0)
    rig.power(T0 + 20 * 60, None)
    rig.power(T0 + 30 * 60, 200.0)
    rig.energy(T0 + 40 * 60, 10.96)
    rig.power(T0 + 40 * 60, 0.5)
    rig.at(T0 + 70 * 60)
    assert rig.logic.run.reason is Reason.UNREACHABLE
    ((_, told),) = rig.notifications()
    assert "could not be reached" in str(told.message)
    assert str(told.message).endswith("1.0 kWh, 0.29 €.")
    assert written(told.message, "de").endswith("1,0 kWh, 0,29 €.")


@pytest.mark.parametrize("price", [1e30, -1e30, 100.01, float("inf"), float("nan")])
def test_an_implausible_price_gives_no_euros_and_the_run_still_ends(price: float) -> None:
    rig = priced_rig(price)
    told = run(rig)
    assert str(told.message) == "Waschmaschine is done: 1 h 12 min, 1.0 kWh."
    assert rig.state == "done"
    assert rig.logic.run.euros is None
    assert rig.logic.run.not_priced == "the price is implausible, beyond 100 EUR/kWh"


@pytest.mark.parametrize("fault", ["price", "energy"])
def test_nothing_in_the_pricing_stops_the_end_of_a_run(fault: str) -> None:
    def price() -> tuple[float | None, str | None]:
        if fault == "price":
            raise RuntimeError("broken")
        return 0.3, None

    rig = Rig()
    rig.logic = MachineLogic(rig.config, rig.refresh, format_time=rig.clock, price=price)
    rig.energy(T0, 0.0)
    rig.power(T0, 200.0)
    rig.energy(T0 + 60 * 60, 1e40 if fault == "energy" else 1.0)
    rig.power(T0 + 72 * 60, 0.5)
    rig.at(T0 + 100 * 60)
    assert rig.state == "done"
    assert len(rig.notifications()) == 1
    assert rig.logic.run.not_priced == "the run could not be priced"
