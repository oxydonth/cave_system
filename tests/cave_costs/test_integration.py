"""The cost integration in Home Assistant: entities, services, storage and the form."""

from __future__ import annotations

from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant.common import async_fire_time_changed
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.cave_costs.const import DOMAIN, STORAGE_KEY, WEIGHTS_STORAGE_KEY
from custom_components.cave_costs.cooling_runtime import COOLING_STORAGE_KEY
from tests.cave_costs.rig import call, start_costs, write_applied
from tests.cave_costs.synthetic import BILL_2025, at, config_data, with_factors
from tests.refusals import refused
from tests.stored_copies import copies, copies_written, store_file, without_copies

START = at(2026, 1, 20, 12)


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    """20 January 2026 noon, in the flat's time zone, which is Home Assistant's."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(START)
    return freezer


def costs_entities(hass: HomeAssistant) -> list[str]:
    return sorted(
        entity_id
        for entity_id in hass.states.async_entity_ids()
        if entity_id.split(".", 1)[1].startswith("cave_costs_")
    )


async def test_a_home_without_a_cost_configuration_has_no_entity_and_no_notification(
    hass: HomeAssistant,
) -> None:
    await start_costs(hass, None)
    assert costs_entities(hass) == []
    assert (
        er.async_entries_for_config_entry(
            er.async_get(hass), hass.config_entries.async_entries(DOMAIN)[0].entry_id
        )
        == []
    )
    assert hass.states.async_all("persistent_notification") == []
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "record_reading", radiator="living_window", value=10)
    assert refused.value.translation_key == "not_configured"


async def test_the_entities_of_a_configuration_and_their_ids(hass: HomeAssistant) -> None:
    await start_costs(hass, with_factors(config_data(bills=[BILL_2025])))
    entities = costs_entities(hass)
    for radiator in ("living_window", "bedroom_wall", "bathroom_towel"):
        assert f"sensor.cave_costs_{radiator}_reading" in entities
    for scope in ("home", "living_room", "bedroom", "bathroom"):
        for period in (
            "last_month",
            "this_period",
            "previous_period",
            "today",
            "yesterday",
            "this_week",
            "last_week",
        ):
            assert f"sensor.cave_costs_{scope}_units_{period}" in entities
            assert f"sensor.cave_costs_{scope}_cost_{period}" in entities
    assert {
        "binary_sensor.cave_costs_problem",
        "sensor.cave_costs_bill_check",
        "sensor.cave_costs_monthly_information",
        "sensor.cave_costs_week_comparison",
        "date.cave_costs_week_a",
        "date.cave_costs_week_b",
        "select.cave_costs_reading_radiator",
        "number.cave_costs_reading_value",
        "number.cave_costs_reading_reference_value",
        "button.cave_costs_record_reading",
        "button.cave_costs_correct_reading",
        "button.cave_costs_confirm_reading",
        "sensor.cave_costs_calculator",
        "select.cave_costs_calculator_room",
        "select.cave_costs_calculator_change",
        "number.cave_costs_calculator_amount",
        "date.cave_costs_calculator_from",
        "date.cave_costs_calculator_to",
        "button.cave_costs_calculate",
    } <= set(entities)
    for room in ("living_room", "bedroom", "bathroom"):
        assert f"sensor.cave_costs_{room}_degree_hours" in entities
        assert f"sensor.cave_costs_{room}_heating_hours" in entities
    assert len(entities) == 3 + 4 * 7 * 2 + 3 * 2 + 12 + 7
    # No reading yet: the bill of 2025 cannot be compared, which is no problem.
    assert hass.states.get("sensor.cave_costs_bill_check").state == "not_compared"  # type: ignore[union-attr]


async def test_a_reading_through_the_service_and_one_refused_with_its_reason(
    hass: HomeAssistant,
) -> None:
    await start_costs(hass, config_data())
    response = await call(hass, "record_reading", radiator="living_window", value=1380)
    assert response["status"] == "recorded"
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert float(state.state) == 1380
    assert state.attributes["source"] == "dashboard"
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "record_reading", radiator="living_window", value=1370)
    assert refused.value.translation_placeholders == {
        "reason": "1370 is lower than 1380, read on 2026-01-20 12:00. Within a billing period "
        "the display only counts up; a lower value is accepted only when a reference date lies "
        "between the two readings, or an exchange of the allocator, entered in costs.yaml and "
        "applied, does"
    }
    assert float(hass.states.get("sensor.cave_costs_living_window_reading").state) == 1380  # type: ignore[union-attr]


async def test_the_form_records_corrects_and_confirms(hass: HomeAssistant) -> None:
    await start_costs(hass, config_data(readings={"max_units_per_day": 20}))
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_costs_reading_radiator", "option": "Schlafzimmer"},
        blocking=True,
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.cave_costs_reading_value", "value": 160},
        blocking=True,
    )
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.cave_costs_record_reading"}, blocking=True
    )
    reading = hass.states.get("sensor.cave_costs_bedroom_wall_reading")
    assert reading is not None
    assert float(reading.state) == 160
    assert hass.states.get("number.cave_costs_reading_value").state == "unknown"  # type: ignore[union-attr]
    # A wrong value, then corrected through the form.
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.cave_costs_reading_value", "value": 165},
        blocking=True,
    )
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.cave_costs_correct_reading"}, blocking=True
    )
    assert float(hass.states.get("sensor.cave_costs_bedroom_wall_reading").state) == 165  # type: ignore[union-attr]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "button", "press", {"entity_id": "button.cave_costs_record_reading"}, blocking=True
        )


async def test_the_readings_survive_a_restart_in_the_storage(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    await start_costs(hass, config_data())
    await call(hass, "record_reading", radiator="living_window", value=1380, check_value="57")
    stored = hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"]
    assert [(r["radiator"], r["value"], r["check_value"]) for r in stored] == [
        ("living_window", "1380", "57")
    ]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert float(state.state) == 1380
    assert state.attributes["check_value"] == "57"


async def test_removing_the_cost_configuration_removes_its_entities(hass: HomeAssistant) -> None:
    await start_costs(hass, config_data())
    assert costs_entities(hass)
    await hass.async_add_executor_job(write_applied, hass, "costs.yaml", None)
    await call(hass, "reload")
    await hass.async_block_till_done()
    assert costs_entities(hass) == []


async def test_an_invalid_applied_copy_is_refused_by_reload_and_the_running_one_stays(
    hass: HomeAssistant,
) -> None:
    await start_costs(hass, config_data())
    broken = config_data(reference_date="02-30")
    await hass.async_add_executor_job(write_applied, hass, "costs.yaml", broken)
    with pytest.raises(ServiceValidationError) as refused:
        await call(hass, "reload")
    assert "is not a day of the year" in str(refused.value.translation_placeholders)
    assert hass.states.get("sensor.cave_costs_living_window_reading") is not None


REFUSED = (
    "cave_costs refused its applied file cave/.applied/costs.yaml: "
    "Home Assistant's repair notice of it says why"
)


async def test_healthy_sees_an_applied_copy_refused_until_a_valid_one_is_reloaded(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """Concept section 4.5: the entry is loaded, with nothing of the costs; `cave`'s question
    over the REST API finds the refusal, and no longer once a valid copy is applied."""
    await start_costs(hass, config_data(reference_date="02-30"))
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert costs_entities(hass) == []
    assert await refused(hass, hass_client, DOMAIN) == [REFUSED]
    await hass.async_add_executor_job(write_applied, hass, "costs.yaml", config_data())
    await call(hass, "reload")
    await hass.async_block_till_done()
    assert costs_entities(hass)
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_healthy_sees_no_refusal_without_a_cost_configuration(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    await start_costs(hass, None)
    assert await refused(hass, hass_client, DOMAIN) == []


async def test_the_report_follows_the_date(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    await start_costs(hass, config_data())
    await call(hass, "record_reading", radiator="living_window", value=100)
    assert hass.states.get("sensor.cave_costs_living_window_reading").attributes["age_days"] == 0  # type: ignore[union-attr]
    clock.move_to(at(2026, 1, 23, 12))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.cave_costs_living_window_reading").attributes["age_days"] == 3  # type: ignore[union-attr]


async def test_a_configuration_without_scale_factor_or_price_is_applied_and_shown_not_priced(
    hass: HomeAssistant, clock: FrozenDateTimeFactory
) -> None:
    """Concept section 15.9: a scale, factor or price that is unknown is valid; the readings
    are recorded, the units shown raw and the euros not priced."""
    await start_costs(hass, config_data())
    for radiator, first, second in (
        ("living_window", 100, 160),
        ("bedroom_wall", 50, 80),
        ("bathroom_towel", 20, 30),
    ):
        await call(
            hass, "record_reading", radiator=radiator, value=first, time=at(2026, 1, 5).isoformat()
        )
        await call(hass, "record_reading", radiator=radiator, value=second)
    units = hass.states.get("sensor.cave_costs_home_units_this_period")
    assert units is not None
    # Counted from the end of the reference date, where each display started from zero.
    assert float(units.state) == 160 + 80 + 30
    assert units.attributes["basis"] == "raw"
    cost = hass.states.get("sensor.cave_costs_home_cost_this_period")
    assert cost is not None
    assert cost.state == "unknown"
    assert cost.attributes["kind"] == "not priced"
    assert cost.attributes["not_priced"] == [
        f"{name}: no price for {first} to {last}"
        for name in ("Wohnzimmer Fenster", "Schlafzimmer", "Bad")
        for first, last in (("2026-01-01", "2026-01-05"), ("2026-01-05", "2026-01-20"))
    ]


# --- Stored state that cannot be read (issue #166) ---------------------------------------------

STORED_STATE_ISSUE = "stored_state_unreadable"


def reported_parts(hass: HomeAssistant) -> str | None:
    """The parts the repair notice ``stored_state_unreadable`` names, or ``None``."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, STORED_STATE_ISSUE)
    return (
        None if issue is None else without_copies((issue.translation_placeholders or {})["parts"])
    )


@pytest.mark.parametrize("key", [STORAGE_KEY, WEIGHTS_STORAGE_KEY, COOLING_STORAGE_KEY])
async def test_a_store_of_another_version_starts_anew_and_is_reported(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    hass_client: ClientSessionGenerator,
    key: str,
) -> None:
    """Concept section 11: the integration starts, the file as at the first start, reported
    once, and the stack stays healthy."""
    hass_storage[key] = {"version": 99, "minor_version": 1, "key": key, "data": {}}
    await start_costs(hass, config_data())
    assert hass.config_entries.async_entries(DOMAIN)[0].state is ConfigEntryState.LOADED
    assert hass.states.get("sensor.cave_costs_living_window_reading") is not None
    assert reported_parts(hass) == f"- {key} (UnsupportedStorageVersionError)"
    assert await refused(hass, hass_client, DOMAIN) == []


async def readings_then_restart(
    hass: HomeAssistant, hass_storage: dict[str, Any], change: dict[str, Any]
) -> bytes:
    """A reading recorded, Home Assistant stopped, ``change`` made to the readings' file, and
    started again."""
    await start_costs(hass, config_data())
    await call(hass, "record_reading", radiator="living_window", value=1380, check_value="57")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass_storage[STORAGE_KEY]["data"].update(change)
    original = store_file(hass.config.config_dir, hass_storage, hass_storage[STORAGE_KEY])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return original


async def test_reminders_that_cannot_be_read_start_anew_and_keep_the_readings(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    original = await readings_then_restart(hass, hass_storage, {"memory": ["not", "a", "mapping"]})
    await copies_written(hass)
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert float(state.state) == 1380
    assert reported_parts(hass) == f"- {STORAGE_KEY}: the reminders (AttributeError)"
    # The file with the typed-in readings is kept as it was before anything wrote it again.
    [kept] = copies(hass.config.config_dir, STORAGE_KEY)
    assert kept.read_bytes() == original


async def test_readings_that_cannot_be_read_start_anew_and_are_reported(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    await readings_then_restart(hass, hass_storage, {"ledger": {"readings": [{"id": 1}]}})
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert state.state == "unknown"
    assert reported_parts(hass) == f"- {STORAGE_KEY}: the readings (KeyError)"
