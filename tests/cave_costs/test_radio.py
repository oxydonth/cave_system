"""Readings by radio (work package 30): the ``radio`` block and the keys of costs.yaml, the list
of meters ``./cave apply`` writes wmbusmeters' files from, and the integration reading the decoded
telegrams from MQTT (concept section 15.9): one reading of the source ``radio`` per allocator and
day, the reference-date value from the telegram, last month's value as a check, the problems, and
nothing of a device that is not in the configuration. Serial numbers, keys and values are
invented; the payloads have the fields of wmbusmeters' ``qcaloric`` driver, whose decoding of the
simulator's telegrams ``tests/sim/test_wmbus_decoding.py`` shows."""

from __future__ import annotations

import copy
import json
import logging
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_mqtt_message
from pytest_homeassistant.typing import MqttMockHAClient

from custom_components.cave_costs import meters, radio
from custom_components.cave_costs.const import STORAGE_KEY
from custom_components.cave_costs.ledger import Ledger
from custom_components.cave_costs.schema import ConfigError
from tests.cave_costs.rig import call, start_costs
from tests.cave_costs.synthetic import (
    BATHROOM,
    BEDROOM,
    HEATING_ROOMS,
    LIVING,
    REPLACEMENT,
    TZ,
    at,
    config_data,
    load,
)

KEY = "00112233445566778899AABBCCDDEEFF"
OTHER_KEY = "FFEEDDCCBBAA99887766554433221100"
FOREIGN = "91000001"


def radio_data(**changes: Any) -> dict[str, Any]:
    data = config_data(radio={"driver": "qcaloric"}, **changes)
    data["radiators"][0]["allocator"]["key"] = KEY
    return data


def payload(serial: str, current: int, **fields: Any) -> str:
    """A decoded telegram as wmbusmeters publishes it (``qcaloric``, version 0x3a)."""
    data: dict[str, Any] = {
        "_": "telegram",
        "media": "heat cost allocation",
        "meter": "qcaloric",
        "name": "x",
        "id": serial,
        "current_consumption_hca": current,
        "set_date": None,
        "consumption_at_set_date_hca": 0,
        "set_date_17": "",
        "consumption_at_set_date_17_hca": 0,
        "status": "OK",
        "timestamp": "2026-01-20T11:00:00Z",
        "rssi_dbm": 97,
    }
    data.update(fields)
    return json.dumps(data)


# --- costs.yaml ---------------------------------------------------------------------------------


def test_the_radio_block_and_the_keys_are_read():
    config = load(radio_data())

    assert config.radio is not None
    assert config.radio.driver == "qcaloric"
    living = config.radiators[0]
    assert living.devices[-1].key == KEY
    assert config.radiators[1].devices[-1].key is None
    assert KEY not in repr(living)
    assert KEY not in repr(living.devices[-1])


def test_a_key_in_lower_case_is_kept_in_upper_case():
    data = radio_data()
    data["radiators"][0]["allocator"]["key"] = KEY.lower()

    assert load(data).radiators[0].devices[-1].key == KEY


@pytest.mark.parametrize(
    "key",
    [
        "0011",
        KEY + "00",
        "00112233445566778899AABBCCDDEEFG",
        11223344556677881122334455667788,
    ],
)
def test_a_key_that_is_not_32_hexadecimal_digits_is_refused_without_showing_it(key):
    data = radio_data()
    data["radiators"][0]["allocator"]["key"] = key

    with pytest.raises(ConfigError) as refused:
        load(data)

    assert len(refused.value.errors) == 1
    message = refused.value.errors[0]
    assert 'Radiator "living_window"' in message
    assert 'field "allocator.key"' in message
    assert "32 hexadecimal digits" in message
    assert str(key) not in message
    assert str(key)[:6] not in message


def test_with_radio_every_serial_number_is_eight_digits():
    data = radio_data()
    data["radiators"][1]["allocator"]["serial"] = "4711"

    with pytest.raises(ConfigError) as refused:
        load(data)

    assert refused.value.errors == [
        'Radiator "bedroom_wall", field "allocator.serial": "4711" cannot be received by radio: '
        "with radio, a serial number is the eight digits the allocator sends."
    ]
    # Without radio the same file is valid.
    data.pop("radio")
    load(data)


@pytest.mark.parametrize(
    ("block", "message"),
    [
        ({}, 'Field "radio.driver": is required'),
        ({"driver": "techem"}, 'must be "qcaloric"'),
        ({"driver": "qcaloric", "device": "rtlwmbus"}, 'Field "radio.device": is not a known'),
        ("yes", 'Field "radio": must be a mapping'),
    ],
)
def test_a_radio_block_that_is_not_understood_is_refused(block, message):
    with pytest.raises(ConfigError) as refused:
        load(config_data(radio=block))

    assert any(message in error for error in refused.value.errors), refused.value.errors


def with_exchange(data: dict[str, Any]) -> dict[str, Any]:
    data["radiators"][0]["exchanges"] = [
        {
            "date": "2025-11-15",
            "final_value": 412,
            "serial": REPLACEMENT,
            "start_value": 0,
            "key": OTHER_KEY,
        }
    ]
    return data


def test_the_meters_are_each_radiators_allocator_in_service_with_its_key():
    config = load(with_exchange(radio_data()))

    assert meters.meters(config) == {
        "radio": "qcaloric",
        "meters": [
            {"radiator": "living_window", "serial": REPLACEMENT, "key": OTHER_KEY},
            {"radiator": "bedroom_wall", "serial": BEDROOM, "key": None},
            {"radiator": "bathroom_towel", "serial": BATHROOM, "key": None},
        ],
    }
    # Before the exchange it was the old allocator with the key it had.
    assert load(radio_data()).radiators[0].devices[-1].serial == LIVING
    assert meters.meters(load(config_data())) == {"radio": None, "meters": []}


def write_files(directory: Path, data: dict[str, Any]) -> tuple[Path, Path]:
    costs = directory / "costs.yaml"
    heating = directory / "heating.yaml"
    costs.write_text(yaml.safe_dump(data))
    heating.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "rooms": [
                    {"id": room, "name": name, "trvs": [{"entity": f"climate.{room}"}]}
                    for room, name in HEATING_ROOMS.items()
                ],
            }
        )
    )
    return costs, heating


def test_the_meters_command_prints_the_list_for_apply(tmp_path, capsys):
    costs, heating = write_files(tmp_path, with_exchange(radio_data()))

    assert meters.main([str(costs), "--heating", str(heating)]) == meters.EXIT_OK

    printed = json.loads(capsys.readouterr().out)
    assert printed["meters"][0] == {
        "radiator": "living_window",
        "serial": REPLACEMENT,
        "key": OTHER_KEY,
    }


def test_the_meters_command_shows_no_key_of_an_invalid_file(tmp_path, capsys):
    data = radio_data()
    data["radiators"][1]["allocator"]["key"] = "not-a-key-" + KEY
    costs, heating = write_files(tmp_path, data)

    assert meters.main([str(costs), "--heating", str(heating)]) == meters.EXIT_INVALID

    out = capsys.readouterr()
    assert out.out == ""
    assert KEY not in out.err
    assert meters.main([]) == meters.EXIT_USAGE


def test_the_validator_says_that_the_allocators_are_received_by_radio(tmp_path, capsys):
    from custom_components.cave_costs import validate

    costs, heating = write_files(tmp_path, radio_data())

    assert validate.main([str(costs), "--heating", str(heating)]) == validate.EXIT_VALID

    printed = capsys.readouterr().out
    assert "Received by radio: 3 allocators in service, 1 with a key (driver qcaloric)." in printed
    assert KEY not in printed


# --- the receiver, without Home Assistant -------------------------------------------------------


def test_a_telegram_is_read_into_the_values_of_the_display():
    telegram = radio.parse_telegram(
        LIVING,
        payload(
            LIVING,
            150,
            set_date="2025-12-31",
            consumption_at_set_date_hca=613,
            set_date_17="2026-01-31",
            consumption_at_set_date_17_hca=140,
        ),
    )

    assert telegram == radio.Telegram(
        LIVING, Fraction(150), date(2025, 12, 31), Fraction(613), date(2026, 1, 31), Fraction(140)
    )
    # No reference date yet ("FFFF"): no reference-date value either.
    assert radio.parse_telegram(LIVING, payload(LIVING, 5)) == radio.Telegram(LIVING, Fraction(5))
    assert radio.parse_telegram(LIVING, '{"_":"telegram","id":"90000001"}') is None
    assert radio.parse_telegram(LIVING, "not json") is None
    assert radio.parse_telegram(LIVING, payload(LIVING, -3)) is None


def test_only_eight_digit_topics_name_an_allocator():
    assert radio.serial_of("cave/radio/telegram/90000001") == "90000001"
    assert radio.serial_of("cave/radio/telegram/9000000") is None
    assert radio.serial_of("cave/radio/telegram/9000000x") is None


def test_a_foreign_device_is_neither_recorded_nor_remembered():
    receiver = radio.RadioReceiver(load(radio_data()))

    decision = receiver.on_telegram(FOREIGN, payload(FOREIGN, 100), Ledger(), at(2026, 1, 20), TZ)

    assert decision is None
    assert receiver.allocators == {}
    assert not receiver.on_problem(FOREIGN, '{"reason":"key_missing","time":"2026-01-20T10:00Z"}')
    assert receiver.allocators == {}
    assert receiver.problems() == []


def test_the_telegrams_of_an_exchanged_allocator_count_from_the_exchange_on():
    receiver = radio.RadioReceiver(load(with_exchange(radio_data())))
    ledger = Ledger()

    old = receiver.on_telegram(LIVING, payload(LIVING, 400), ledger, at(2026, 1, 20), TZ)
    new = receiver.on_telegram(REPLACEMENT, payload(REPLACEMENT, 40), ledger, at(2026, 1, 20), TZ)

    assert old is None
    assert new is not None
    assert new.radiator.id == "living_window"


# --- in Home Assistant --------------------------------------------------------------------------


@pytest.fixture
def expected_lingering_timers() -> bool:
    """Home Assistant's MQTT client of the test library keeps its periodic housekeeping timer
    after the test; nothing of the costs does."""
    return True


@pytest.fixture(autouse=True)
async def clock(freezer: FrozenDateTimeFactory, hass: HomeAssistant) -> FrozenDateTimeFactory:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(2026, 1, 20, 12))
    return freezer


async def start_radio(hass: HomeAssistant, data: dict[str, Any] | None = None) -> None:
    await start_costs(hass, data or radio_data())
    await hass.async_block_till_done(wait_background_tasks=True)


async def receive(hass: HomeAssistant, serial: str, body: str, kind: str = "telegram") -> None:
    async_fire_mqtt_message(hass, f"cave/radio/{kind}/{serial}", body, retain=kind == "problem")
    await hass.async_block_till_done(wait_background_tasks=True)


def stored(hass_storage: dict[str, Any]) -> list[dict[str, Any]]:
    return list(hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"])


def problems(hass: HomeAssistant) -> list[str]:
    state = hass.states.get("binary_sensor.cave_costs_problem")
    assert state is not None
    return list(state.attributes["messages"])


async def test_the_first_telegram_of_a_day_becomes_the_days_radio_reading(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    await start_radio(hass)

    await receive(hass, LIVING, payload(LIVING, 150))
    freezer.tick(450)
    await receive(hass, LIVING, payload(LIVING, 151))

    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert float(state.state) == 150
    assert state.attributes["source"] == "radio"
    assert [(r["radiator"], r["value"], r["source"]) for r in stored(hass_storage)] == [
        ("living_window", "150", "radio")
    ]

    freezer.move_to(at(2026, 1, 21, 0, 4))
    await receive(hass, LIVING, payload(LIVING, 162))

    assert [r["value"] for r in stored(hass_storage)] == ["150", "162"]
    assert float(hass.states.get("sensor.cave_costs_living_window_reading").state) == 162  # type: ignore[union-attr]
    assert problems(hass) == []


async def test_a_foreign_device_leaves_no_trace_in_the_costs_or_the_log(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    hass_storage: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
) -> None:
    await start_radio(hass)
    caplog.set_level(logging.DEBUG, logger="custom_components.cave_costs")
    before = {s.entity_id: s.state for s in hass.states.async_all()}

    await receive(hass, FOREIGN, payload(FOREIGN, 999))
    await receive(
        hass, FOREIGN, '{"reason":"key_missing","time":"2026-01-20T10:00:00Z"}', "problem"
    )

    assert STORAGE_KEY not in hass_storage or stored(hass_storage) == []
    assert {s.entity_id: s.state for s in hass.states.async_all()} == before
    assert not [
        r
        for r in caplog.records
        if r.name.startswith("custom_components") and FOREIGN in r.getMessage()
    ]
    assert problems(hass) == []


async def test_readings_by_radio_and_by_hand_agree(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, freezer: FrozenDateTimeFactory
) -> None:
    """The living room's allocator sends, the bedroom's is read by hand: the same values at the
    same times give the same units, and a hand reading beside the radio one counts the same."""
    data = radio_data()
    data["radiators"][1]["allocator"]["serial"] = "90000012"
    await start_radio(hass, data)

    for day, value in ((20, 150), (21, 162), (22, 175)):
        freezer.move_to(at(2026, 1, day, 0, 5))
        await receive(hass, LIVING, payload(LIVING, value))
        await call(hass, "record_reading", radiator="bedroom_wall", value=value)
    freezer.move_to(at(2026, 1, 22, 9))
    await call(hass, "record_reading", radiator="living_window", value=176)

    living = hass.states.get("sensor.cave_costs_living_window_reading")
    bedroom = hass.states.get("sensor.cave_costs_bedroom_wall_reading")
    assert living is not None
    assert bedroom is not None
    assert living.attributes["units_this_period"] == bedroom.attributes["units_this_period"] + 1
    assert living.attributes["source"] == "dashboard"
    assert problems(hass) == []


async def test_the_reference_date_value_comes_with_the_first_telegram_after_it(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    freezer.move_to(at(2025, 12, 20, 12))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 600))
    freezer.move_to(at(2026, 1, 1, 0, 3))

    await receive(
        hass,
        LIVING,
        payload(
            LIVING,
            0,
            set_date="2025-12-31",
            consumption_at_set_date_hca=613,
            set_date_17="2025-12-31",
            consumption_at_set_date_17_hca=613,
        ),
    )

    readings = stored(hass_storage)
    assert [(r["value"], r.get("reference_value")) for r in readings] == [
        ("600", None),
        ("0", "613"),
    ]
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert not state.attributes.get("reference_value_needed")
    assert problems(hass) == []


async def test_a_late_reference_date_value_completes_the_reading_that_lacked_it(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The first telegram after the reference date may still show the old one."""
    freezer.move_to(at(2025, 12, 20, 12))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 600))
    freezer.move_to(at(2026, 1, 1, 0, 3))
    await receive(hass, LIVING, payload(LIVING, 0))
    freezer.tick(450)

    await receive(
        hass, LIVING, payload(LIVING, 0, set_date="2025-12-31", consumption_at_set_date_hca=613)
    )

    active = [r for r in stored(hass_storage) if r.get("superseded_by") is None]
    assert [(r["value"], r.get("reference_value")) for r in active] == [("600", None), ("0", "613")]


async def test_last_months_value_checks_the_readings_before_it(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, freezer: FrozenDateTimeFactory
) -> None:
    await start_radio(hass)
    await call(hass, "record_reading", radiator="living_window", value=400)  # 20 January, by hand
    freezer.move_to(at(2026, 2, 1, 0, 5))

    await receive(
        hass,
        LIVING,
        payload(LIVING, 330, set_date_17="2026-01-31", consumption_at_set_date_17_hca=330),
    )

    # The hand reading was too high: the allocator had counted 330 by the end of January. The
    # radio value is refused against it, and the month's value says which one is wrong.
    assert (
        "Wohnzimmer Fenster: the reading 400 of 2026-01-20 (dashboard) is higher than 330, the "
        "value the allocator sends for the end of 2026-01-31; check the reading and correct it"
    ) in problems(hass)
    assert len(problems(hass)) == 2


async def test_a_radio_value_the_ledger_refuses_is_a_problem_and_the_hand_path_still_works(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, freezer: FrozenDateTimeFactory
) -> None:
    await start_radio(hass)
    await call(hass, "record_reading", radiator="living_window", value=400)
    freezer.tick(3600)

    await receive(hass, LIVING, payload(LIVING, 390))

    assert problems(hass) == [
        "Wohnzimmer Fenster: a value received by radio could not be recorded: 390 is lower than "
        "400, read on 2026-01-20 12:00. Within a billing period the display only counts up; a "
        "lower value is accepted only when a reference date lies between the two readings, or "
        "an exchange of the allocator, entered in costs.yaml and applied, does"
    ]
    response = await call(hass, "record_reading", radiator="living_window", value=405)
    assert response["status"] == "recorded"


@pytest.mark.parametrize(
    ("reason", "words"),
    [
        ("key_missing", "they are encrypted and costs.yaml has no key for it"),
        ("key_wrong", "the key in costs.yaml does not decrypt them"),
        ("not_encrypted", "costs.yaml has a key for it, but they are not encrypted"),
    ],
)
async def test_a_telegram_that_cannot_be_decrypted_turns_the_problem_sensor_on_until_one_can(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    reason: str,
    words: str,
) -> None:
    await start_radio(hass)

    await receive(
        hass, LIVING, json.dumps({"reason": reason, "time": "2026-01-20T11:00:00Z"}), "problem"
    )

    state = hass.states.get("binary_sensor.cave_costs_problem")
    assert state is not None
    assert state.state == "on"
    assert problems(hass) == [
        f"Wohnzimmer Fenster: the radio telegrams of the allocator {LIVING} cannot be "
        f"decrypted: {words}" + problems(hass)[0].split(words, 1)[1]
    ]
    freezer.tick(60)
    await receive(hass, LIVING, payload(LIVING, 150))

    assert problems(hass) == []
    assert hass.states.get("binary_sensor.cave_costs_problem").state == "off"  # type: ignore[union-attr]


async def test_a_problem_in_the_second_of_a_decoded_telegram_is_not_hidden_by_it(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, freezer: FrozenDateTimeFactory
) -> None:
    """The entry point stamps a problem in whole seconds; a telegram decoded half a second
    before it, in the same second, came first and must not make the problem look old."""
    await start_radio(hass)
    second = dt_util.utcnow().replace(microsecond=0)
    freezer.move_to(second + timedelta(milliseconds=400))
    await receive(hass, LIVING, payload(LIVING, 150))
    freezer.move_to(second + timedelta(milliseconds=600))
    stamp = second.isoformat().replace("+00:00", "Z")

    await receive(hass, LIVING, json.dumps({"reason": "key_wrong", "time": stamp}), "problem")

    assert len(problems(hass)) == 1
    assert "the key in costs.yaml does not decrypt them" in problems(hass)[0]


async def test_a_telegram_without_values_is_a_problem_of_decoding(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient
) -> None:
    await start_radio(hass)

    await receive(hass, LIVING, json.dumps({"_": "telegram", "id": LIVING, "meter": "qcaloric"}))

    assert problems(hass) == [
        f"Wohnzimmer Fenster: the radio telegrams of the allocator {LIVING} cannot be decoded: "
        "wmbusmeters received them but could not read the values (a version of the device that "
        "its driver does not know?)"
    ]


async def test_an_allocator_with_another_reference_date_is_a_problem(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient
) -> None:
    await start_radio(hass)

    await receive(
        hass, LIVING, payload(LIVING, 20, set_date="2025-09-30", consumption_at_set_date_hca=900)
    )

    assert problems(hass) == [
        f"Wohnzimmer Fenster: the allocator {LIVING} sends 2025-09-30 as its reference date, but "
        "costs.yaml says 12-31; its reference-date values are not used until they agree"
    ]


async def test_without_mqtt_the_radio_is_a_problem_and_the_rest_works(hass: HomeAssistant) -> None:
    await start_radio(hass)

    assert problems(hass) == [
        "The allocators are configured to be received by radio, but Home Assistant's MQTT "
        "integration is not set up, so no telegram arrives"
    ]
    response = await call(hass, "record_reading", radiator="living_window", value=150)
    assert response["status"] == "recorded"


async def test_a_configuration_without_radio_subscribes_to_nothing(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, hass_storage: dict[str, Any]
) -> None:
    await start_costs(hass, config_data())
    await hass.async_block_till_done(wait_background_tasks=True)

    await receive(hass, LIVING, payload(LIVING, 150))

    assert STORAGE_KEY not in hass_storage or stored(hass_storage) == []
    topics = [call.args[0] for call in mqtt_mock.async_subscribe.mock_calls if call.args]
    assert not any(str(topic).startswith("cave/radio") for topic in topics)


def test_the_synthetic_data_is_unchanged_by_these_tests():
    assert "radio" not in config_data()
    assert "key" not in copy.deepcopy(config_data())["radiators"][0]["allocator"]
