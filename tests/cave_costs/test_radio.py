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
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.mqtt import MQTT_CONNECTION_STATE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_mqtt_message, async_fire_time_changed
from pytest_homeassistant.typing import MqttMockHAClient

from custom_components.cave_costs import meters, radio, runtime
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
from tests.cave_costs.test_notifications import answer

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
        KEY + "\n",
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
    assert receiver.problems(at(2026, 1, 20), TZ) == []


# --- the period before a reference date (a late clock) -------------------------------------------


def rollover(current: int, reference: int) -> str:
    """A telegram of the new period: the reference date 2025-12-31 with its value."""
    return payload(LIVING, current, set_date="2025-12-31", consumption_at_set_date_hca=reference)


def before_rollover(current: int) -> str:
    """A telegram of the period before from a clock behind ours: still the reference date
    2024-12-31."""
    return payload(LIVING, current, set_date="2024-12-31", consumption_at_set_date_hca=450)


def test_a_telegram_of_the_period_before_received_after_the_reference_date_is_held():
    """The reviewer's case: the allocator's clock is behind, so its telegram of 1 January 00:03
    still counts the year before. Recorded, it would be the new period's first reading, 613,
    and refuse every later, lower value for a year."""
    receiver = radio.RadioReceiver(load(radio_data()))
    ledger = Ledger()
    config = receiver.config
    first = receiver.on_telegram(LIVING, payload(LIVING, 600), ledger, at(2025, 12, 31, 0, 3), TZ)
    assert first is not None
    assert first.record
    ledger.record(
        config,
        first.radiator.id,
        at(2025, 12, 31, 0, 3),
        600,
        "radio",
        now=at(2025, 12, 31, 0, 3),
        tz=TZ,
    )

    late = receiver.on_telegram(LIVING, before_rollover(613), ledger, at(2026, 1, 1, 0, 3), TZ)
    assert late is not None
    assert late.held
    assert not late.record

    rolled = receiver.on_telegram(LIVING, rollover(0, 613), ledger, at(2026, 1, 1, 0, 10), TZ)
    assert rolled is not None
    assert rolled.record
    assert not rolled.held
    assert rolled.reference_value == 613
    assert receiver.problems(at(2026, 1, 1, 0, 10), TZ) == []


async def test_a_late_clock_after_the_reference_date_does_not_block_the_new_period(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """31 December 600; 1 January 00:03 still 613 (the period before); 00:10 rolled over (0, and
    613 on 2025-12-31); 2 January 12. The new period counts 12, nothing is refused."""
    freezer.move_to(at(2025, 12, 31, 0, 3))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 600))
    freezer.move_to(at(2026, 1, 1, 0, 3))
    await receive(hass, LIVING, before_rollover(613))
    freezer.move_to(at(2026, 1, 1, 0, 10))
    await receive(hass, LIVING, rollover(0, 613))
    freezer.move_to(at(2026, 1, 2, 0, 5))
    await receive(hass, LIVING, rollover(12, 613))

    active = [r for r in stored(hass_storage) if r.get("superseded_by") is None]
    assert [(r["value"], r.get("reference_value")) for r in active] == [
        ("600", None),
        ("0", "613"),
        ("12", None),
    ]
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert state.attributes["units_this_period"] == 12
    assert problems(hass) == []


async def test_an_allocator_that_keeps_sending_the_period_before_is_a_problem_after_a_day(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """A clock far behind: no radio reading meanwhile, and after a day the problem says why."""
    freezer.move_to(at(2025, 12, 31, 0, 3))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 600))
    for hour in (0, 12, 23):
        freezer.move_to(at(2026, 1, 1, hour, 3))
        await receive(hass, LIVING, before_rollover(613 + hour))
    assert problems(hass) == []
    freezer.move_to(at(2026, 1, 2, 0, 4))

    await receive(hass, LIVING, before_rollover(640))

    assert [r["value"] for r in stored(hass_storage)] == ["600"]
    assert problems(hass) == [
        f"Wohnzimmer Fenster: the allocator {LIVING} still sends the period that ended "
        "2026-01-01 00:00, since 2026-01-01 00:03 (its clock is behind?); its radio readings "
        "wait for the new period. Enter a reading on the phone or the dashboard meanwhile"
    ]
    freezer.tick(450)
    await receive(hass, LIVING, rollover(27, 640))

    assert problems(hass) == []
    assert [r["value"] for r in stored(hass_storage)] == ["600", "27"]


def test_an_allocator_that_sends_no_reference_date_is_held_and_named_for_it():
    """Without a reference date in its telegrams the allocator cannot show that the period
    ended: held like a late clock, and after a day the problem says that, not a clock."""
    receiver = radio.RadioReceiver(load(radio_data()))
    ledger = Ledger()
    first = receiver.on_telegram(LIVING, payload(LIVING, 600), ledger, at(2025, 12, 31, 0, 3), TZ)
    assert first is not None
    ledger.record(
        receiver.config,
        first.radiator.id,
        at(2025, 12, 31, 0, 3),
        600,
        "radio",
        now=at(2025, 12, 31, 0, 3),
        tz=TZ,
    )

    for when in (at(2026, 1, 1, 0, 3), at(2026, 1, 2, 0, 4)):
        held = receiver.on_telegram(LIVING, payload(LIVING, 613), ledger, when, TZ)
        assert held is not None
        assert held.held

    assert receiver.problems(at(2026, 1, 2, 0, 4), TZ) == [
        f"Wohnzimmer Fenster: the allocator {LIVING} sends no reference date, since 2026-01-01 "
        "00:03, so its telegrams do not show that its period ended 2026-01-01 00:00; its radio "
        "readings wait for the new period. Enter a reading on the phone or the dashboard "
        "meanwhile"
    ]


@pytest.mark.parametrize(
    ("taken_on", "held"),
    [
        # The day before the exchange: the old allocator's reading. The new one starts its count
        # wherever it is.
        ((2025, 11, 14), False),
        # The exchange's day belongs to the new allocator: its reading, so its telegram after
        # the reference date must show that date.
        ((2025, 11, 15), True),
    ],
)
def test_after_an_exchange_only_the_new_allocators_own_reading_holds_its_telegrams(taken_on, held):
    receiver = radio.RadioReceiver(load(with_exchange(radio_data())))
    ledger = Ledger()
    outcome = ledger.record(
        receiver.config,
        "living_window",
        at(*taken_on, 18, 0),
        400 if taken_on == (2025, 11, 14) else 5,
        "phone",
        now=at(*taken_on, 18, 0),
        tz=TZ,
    )
    assert outcome.status != "refused", outcome

    decision = receiver.on_telegram(
        REPLACEMENT, payload(REPLACEMENT, 40), ledger, at(2026, 1, 1, 0, 3), TZ
    )

    assert decision is not None
    assert decision.held is held
    assert decision.record is not held


# --- an allocator not heard ---------------------------------------------------------------------


def test_an_allocator_whose_telegrams_cannot_be_decrypted_is_not_also_silent():
    """wmbusmeters reports a key problem once and then ignores the allocator's telegrams: the
    silence that follows is that problem, not another one."""
    receiver = radio.RadioReceiver(load(radio_data()))
    receiver.listening_since = at(2026, 1, 20, 12, 0)
    receiver.on_problem(
        LIVING,
        json.dumps({"reason": "key_wrong", "time": "2026-01-20T11:05:00Z"}),
        now=at(2026, 1, 20, 12, 5),
    )

    shown = receiver.problems(at(2026, 1, 21, 13, 0), TZ)

    living = [m for m in shown if m.startswith("Wohnzimmer Fenster:")]
    assert living == [
        f"Wohnzimmer Fenster: the radio telegrams of the allocator {LIVING} cannot be "
        f"decrypted: {radio.REASONS[radio.KEY_WRONG]}"
    ]
    # The others, never heard, are silent.
    assert [m.split(":")[0] for m in shown if SILENT in m] == ["Schlafzimmer", "Bad"]


async def test_an_allocator_unheard_for_a_day_is_a_problem_until_it_is_heard(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, freezer: FrozenDateTimeFactory
) -> None:
    """Out of range, a version the driver does not handle (wmbusmeters publishes nothing), or
    a wrong serial number: the costs see only silence. A day of it is a problem of each
    allocator in service, shown by the check every five minutes without any message (the
    subscription at 12:30, so that no hourly refresh shows it instead)."""
    freezer.move_to(at(2026, 1, 20, 12, 30))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 150))
    freezer.move_to(at(2026, 1, 21, 0, 30))
    await receive(hass, LIVING, payload(LIVING, 155))
    freezer.move_to(at(2026, 1, 21, 12, 20))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert problems(hass, silence=True) == []

    freezer.move_to(at(2026, 1, 21, 12, 36))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    silent = problems(hass, silence=True)
    assert [m.split(":")[0] for m in silent] == ["Schlafzimmer", "Bad"]
    assert silent[0] == (
        f"Schlafzimmer: no telegram of the allocator {BEDROOM} has arrived since 2026-01-20 "
        "12:30: out of the receiver's range, a version of the device that wmbusmeters' driver "
        "does not handle, or a serial number in costs.yaml that is not this allocator's? Enter "
        "the readings on the phone or the dashboard meanwhile"
    )
    await receive(hass, BEDROOM, payload(BEDROOM, 70))
    assert [m.split(":")[0] for m in problems(hass, silence=True)] == ["Bad"]


async def test_mixed_plain_and_encrypted_telegrams_do_not_turn_the_problem_on(
    hass: HomeAssistant, mqtt_mock: MqttMockHAClient, freezer: FrozenDateTimeFactory
) -> None:
    """A plain telegram within a day of a decoded one is a mixed sender, not a key for a device
    that does not encrypt; a day of plain ones only is."""
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 150))
    freezer.tick(450)
    stamp = dt_util.utcnow().replace(microsecond=0).isoformat().replace("+00:00", "Z")

    await receive(hass, LIVING, json.dumps({"reason": "not_encrypted", "time": stamp}), "problem")

    assert problems(hass) == []
    freezer.tick(timedelta(hours=24, minutes=1))
    stamp = dt_util.utcnow().replace(microsecond=0).isoformat().replace("+00:00", "Z")
    await receive(hass, LIVING, json.dumps({"reason": "not_encrypted", "time": stamp}), "problem")
    assert len(problems(hass)) == 1
    assert "costs.yaml has a key for it, but they are not encrypted" in problems(hass)[0]


async def test_mqtt_set_up_after_the_costs_started_is_used_without_a_reload(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check every five minutes subscribes once MQTT is there. Home Assistant's MQTT stands
    in here: the test library's entry cannot be set up after the costs have started."""
    await start_radio(hass)
    assert len(problems(hass)) == 1
    assert "MQTT integration is not set up" in problems(hass)[0]
    subscribed: list[str] = []

    async def ready(_hass: HomeAssistant) -> bool:
        return True

    async def subscribe(_hass: HomeAssistant, topic: str, _callback: Any) -> Any:
        subscribed.append(topic)
        return lambda: None

    monkeypatch.setattr(runtime.mqtt, "async_wait_for_mqtt_client", ready)
    monkeypatch.setattr(runtime.mqtt, "async_subscribe", subscribe)
    hass.config.components.add("mqtt")
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert subscribed == ["cave/radio/telegram/+", "cave/radio/problem/+"]
    assert problems(hass) == []
    freezer.tick(timedelta(minutes=5, seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(subscribed) == 2


async def test_mqtt_set_up_after_the_costs_started_is_subscribed_to_when_it_connects(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not at the next check five minutes later: as soon as MQTT's client says it is connected,
    without the clock moving. Home Assistant's MQTT stands in as above; its client announces a
    connection with this signal (``mqtt.async_subscribe_connection_status``)."""
    await start_radio(hass)
    assert "MQTT integration is not set up" in problems(hass)[0]
    subscribed: list[str] = []

    async def ready(_hass: HomeAssistant) -> bool:
        return True

    async def subscribe(_hass: HomeAssistant, topic: str, _callback: Any) -> Any:
        subscribed.append(topic)
        return lambda: None

    monkeypatch.setattr(runtime.mqtt, "async_wait_for_mqtt_client", ready)
    monkeypatch.setattr(runtime.mqtt, "async_subscribe", subscribe)
    hass.config.components.add("mqtt")
    async_dispatcher_send(hass, MQTT_CONNECTION_STATE, False)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert subscribed == []

    async_dispatcher_send(hass, MQTT_CONNECTION_STATE, True)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert subscribed == ["cave/radio/telegram/+", "cave/radio/problem/+"]
    assert problems(hass) == []
    # A reconnection later subscribes nothing twice: Home Assistant's MQTT keeps the subscriptions.
    async_dispatcher_send(hass, MQTT_CONNECTION_STATE, True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(subscribed) == 2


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
    """A message as the broker hands it to Home Assistant while subscribed: without the retain
    flag, which marks only what a new subscription is sent (Home Assistant's MQTT client hands
    a flagged message of a topic to a subscription once)."""
    async_fire_mqtt_message(hass, f"cave/radio/{kind}/{serial}", body)
    await hass.async_block_till_done(wait_background_tasks=True)


def stored(hass_storage: dict[str, Any]) -> list[dict[str, Any]]:
    return list(hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"])


SILENT = "no telegram of the allocator"


def problems(hass: HomeAssistant, *, silence: bool = False) -> list[str]:
    """The problem sensor's messages; without those of allocators unheard for a day unless
    ``silence``: the tests that move the clock by days send for one radiator only."""
    state = hass.states.get("binary_sensor.cave_costs_problem")
    assert state is not None
    return [m for m in state.attributes["messages"] if silence or SILENT not in m]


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


async def correct_by_service(hass: HomeAssistant, reading_id: int) -> None:
    await call(hass, "correct_reading", radiator="living_window", reference_value=140)


async def correct_by_button(hass: HomeAssistant, reading_id: int) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.cave_costs_reading_radiator", "option": "Wohnzimmer Fenster"},
        blocking=True,
    )
    for field, value in (("reading_value", 4), ("reading_reference_value", 140)):
        await hass.services.async_call(
            "number",
            "set_value",
            {"entity_id": f"number.cave_costs_{field}", "value": value},
            blocking=True,
        )
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.cave_costs_correct_reading"}, blocking=True
    )


async def correct_by_phone(hass: HomeAssistant, reading_id: int) -> None:
    await answer(hass, f"CAVE_COSTS_REFERENCE:living_window|{reading_id}", "140")


@pytest.mark.parametrize(
    ("correct", "source"),
    [
        (correct_by_service, "service"),
        (correct_by_button, "dashboard"),
        (correct_by_phone, "phone"),
    ],
)
async def test_a_corrected_radio_reading_shows_what_corrected_it_and_is_no_second_reading(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
    correct: Callable[[HomeAssistant, int], Awaitable[None]],
    source: str,
) -> None:
    """Work package 63, finding F1.5: the correction's source is what made it, not ``radio``. It
    supersedes the reading, and the day's next telegram makes no second one."""
    freezer.move_to(at(2025, 12, 20, 12))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 130))
    freezer.move_to(at(2026, 1, 1, 12))
    await receive(
        hass, LIVING, payload(LIVING, 4, set_date="2025-12-31", consumption_at_set_date_hca=None)
    )
    lacking = stored(hass_storage)[-1]
    assert (lacking["source"], lacking.get("reference_value")) == ("radio", None)

    await correct(hass, lacking["id"])
    freezer.tick(450)
    await receive(hass, LIVING, payload(LIVING, 4))

    active = [r for r in stored(hass_storage) if r.get("superseded_by") is None]
    assert [(r["source"], r["value"], r.get("reference_value")) for r in active] == [
        ("radio", "130", None),
        (source, "4", "140"),
    ]
    state = hass.states.get("sensor.cave_costs_living_window_reading")
    assert state is not None
    assert state.attributes["source"] == source


async def test_a_telegram_that_completes_a_radio_reading_keeps_its_source(
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """The day's reading lacks the reference-date value; the next telegram has it. The new entry
    supersedes the first and is by radio as well (work package 63)."""
    freezer.move_to(at(2025, 12, 20, 12))
    await start_radio(hass)
    await receive(hass, LIVING, payload(LIVING, 600))
    freezer.move_to(at(2026, 1, 1, 0, 3))
    await receive(
        hass, LIVING, payload(LIVING, 0, set_date="2025-12-31", consumption_at_set_date_hca=None)
    )
    freezer.tick(450)

    await receive(
        hass, LIVING, payload(LIVING, 0, set_date="2025-12-31", consumption_at_set_date_hca=613)
    )

    readings = stored(hass_storage)
    assert [(r["source"], r["value"], r.get("reference_value")) for r in readings] == [
        ("radio", "600", None),
        ("radio", "0", None),
        ("radio", "0", "613"),
    ]
    assert readings[1]["superseded_by"] == readings[2]["id"]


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
