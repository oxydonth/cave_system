"""The QUNDIS Q caloric 5.5 received by radio (work package 30): rows of the device matrix.

The simulator's allocators (``cave_sim.wmbus``) send their telegrams through the pinned
wmbusmeters, run as the service runs at home (``tests/sim/wmbus_rig.py``); what it publishes is
handed to Home Assistant's MQTT integration of the test library at the moment each telegram was
sent, and ``cave_costs`` takes it from there. Every serial number, key and value is invented.
Docker runs the image, so these rows run in the pipeline and are skipped where Docker is missing.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import async_fire_mqtt_message
from pytest_homeassistant.typing import MqttMockHAClient

import custom_components.cave_costs  # noqa: F401  (import-time side effect, see conftest.py)
from cave_ops import radio as ops_radio
from cave_sim.wmbus.allocator import AllocatorSpec, SimulatedAllocator
from custom_components.cave_costs import radio
from custom_components.cave_costs.const import DOMAIN, STORAGE_KEY
from tests.devices.capabilities import devices
from tests.sim.wmbus_rig import Run, requires_docker, run_wmbusmeters

pytestmark = requires_docker
BERLIN = ZoneInfo("Europe/Berlin")
KEY = "0F0E0D0C0B0A09080706050403020100"
WRONG_KEY = "11111111111111111111111111111111"
OURS = {"plain": "30000001", "encrypted": "30000002"}
FAILING = {"key-wrong": "30000003", "key-missing": "30000004", "not-encrypted": "30000005"}
REASONS = {
    "key-wrong": "the key in costs.yaml does not decrypt them",
    "key-missing": "they are encrypted and costs.yaml has no key for it",
    "not-encrypted": "costs.yaml has a key for it, but they are not encrypted",
}
NEIGHBOURS = ("31000001", "31000002")
# Before and across the reference date of 31 December, and twice on one day.
TIMES = (
    datetime(2025, 12, 20, 12, tzinfo=BERLIN),
    datetime(2025, 12, 20, 12, 7, 30, tzinfo=BERLIN),
    datetime(2025, 12, 31, 12, tzinfo=BERLIN),
    datetime(2026, 1, 1, 0, 5, tzinfo=BERLIN),
    datetime(2026, 1, 2, 9, tzinfo=BERLIN),
)


def allocator(serial: str, key: str | None, manufacturer: str = "QDS") -> SimulatedAllocator:
    spec = AllocatorSpec(
        serial,
        date(2025, 10, 1),
        units_per_day=12.0,
        key=bytes.fromhex(key) if key else None,
        manufacturer=manufacturer,
    )
    return SimulatedAllocator(spec, BERLIN)


@pytest.fixture(scope="module")
def received(tmp_path_factory: pytest.TempPathFactory) -> tuple[Run, dict[str, Any]]:
    """The run, and per own allocator what it showed at each of ``TIMES``."""
    sending = {
        OURS["plain"]: allocator(OURS["plain"], None),
        OURS["encrypted"]: allocator(OURS["encrypted"], KEY),
        FAILING["key-wrong"]: allocator(FAILING["key-wrong"], KEY),
        FAILING["key-missing"]: allocator(FAILING["key-missing"], KEY),
        FAILING["not-encrypted"]: allocator(FAILING["not-encrypted"], None),
    }
    neighbours = [
        allocator(NEIGHBOURS[0], None),
        allocator(NEIGHBOURS[1], KEY),
        allocator(OURS["encrypted"], KEY, manufacturer="TCH"),
    ]
    shown: dict[str, list[dict[str, Any]]] = {serial: [] for serial in OURS.values()}
    lines: list[str] = []
    for at in TIMES:
        for serial, device in sending.items():
            lines.append(device.telegram(at))
            if serial in shown:
                shown[serial].append(device.snapshot(at))
        lines += [neighbour.telegram(at) for neighbour in neighbours]
    meters = [
        ops_radio.Meter("living_window", OURS["plain"], None),
        ops_radio.Meter("bedroom_wall", OURS["encrypted"], KEY),
        ops_radio.Meter("bathroom_towel", FAILING["key-wrong"], WRONG_KEY),
        ops_radio.Meter("kitchen", FAILING["key-missing"], None),
        ops_radio.Meter("hall", FAILING["not-encrypted"], KEY),
    ]
    return run_wmbusmeters(tmp_path_factory.mktemp("allocator"), meters, lines), shown


@pytest.mark.parametrize(("device", "variant"), devices("allocator_values_decoded"))
def test_allocator_values_decoded(received, device: str, variant: str) -> None:
    run, shown = received
    serial = OURS[variant]
    decoded = [
        radio.parse_telegram(serial, m) for m in run.messages(f"cave/radio/telegram/{serial}")
    ]

    assert decoded == [
        radio.Telegram(
            serial,
            Fraction(s["current"]),
            date.fromisoformat(s["reference_date"]) if s["reference_date"] else None,
            Fraction(s["reference_value"]) if s["reference_date"] else None,
            date.fromisoformat(s["month_date"]) if s["month_date"] else None,
            Fraction(s["month_value"]) if s["month_date"] else None,
        )
        for s in shown[serial]
    ], run.log
    assert decoded[-1] is not None
    assert decoded[-1].reference_date == date(2025, 12, 31)


# --- into the costs -----------------------------------------------------------------------------

HEATING = {
    "version": 1,
    "rooms": [{"id": "living_room", "name": "Wohnzimmer", "trvs": [{"entity": "climate.a"}]}],
}


def costs(serial: str, key: str | None) -> dict[str, Any]:
    allocator_data: dict[str, Any] = {"serial": serial, "from": "2025-10-01"}
    if key is not None:
        allocator_data["key"] = key
    return {
        "version": 1,
        "reference_date": "12-31",
        "radio": {"driver": "qcaloric"},
        "radiators": [
            {
                "id": "radiator",
                "name": "Heizkörper",
                "room": "living_room",
                "allocator": allocator_data,
            }
        ],
    }


def write(hass: HomeAssistant, data: dict[str, Any]) -> None:
    applied = Path(hass.config.path("cave", ".applied"))
    applied.mkdir(parents=True, exist_ok=True)
    (applied / "heating.yaml").write_text(yaml.safe_dump(HEATING))
    (applied / "costs.yaml").write_text(yaml.safe_dump(data, allow_unicode=True))


@pytest.fixture
def expected_lingering_timers() -> bool:
    """The test library's MQTT client keeps its periodic housekeeping timer after the test."""
    return True


async def start(hass: HomeAssistant, freezer: FrozenDateTimeFactory, data: dict[str, Any]) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(TIMES[0] - timedelta(minutes=1))
    await hass.async_add_executor_job(write, hass, data)
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: None})
    await hass.async_block_till_done(wait_background_tasks=True)


async def deliver(hass: HomeAssistant, topic: str, body: str) -> None:
    async_fire_mqtt_message(hass, topic, body, retain="/problem/" in topic)
    await hass.async_block_till_done(wait_background_tasks=True)


def messages(hass: HomeAssistant) -> list[str]:
    state = hass.states.get("binary_sensor.cave_costs_problem")
    assert state is not None
    return list(state.attributes["messages"])


@pytest.mark.parametrize("device", devices("allocator_daily_reading"))
async def test_allocator_daily_reading(
    received,
    device: str,
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    run, shown = received
    serial = OURS["encrypted"]
    await start(hass, freezer, costs(serial, KEY))

    for at, body in zip(TIMES, run.messages(f"cave/radio/telegram/{serial}"), strict=True):
        freezer.move_to(at)
        await deliver(hass, f"cave/radio/telegram/{serial}", body)

    readings = hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"]
    values = [s["current"] for s in shown[serial]]
    # One a day: the second telegram of 20 December is in the statistics only.
    assert [(r["value"], r["source"], r.get("reference_value")) for r in readings] == [
        (str(values[0]), "radio", None),
        (str(values[2]), "radio", None),
        (str(values[3]), "radio", str(shown[serial][3]["reference_value"])),
        (str(values[4]), "radio", None),
    ]
    state = hass.states.get("sensor.cave_costs_radiator_reading")
    assert state is not None
    assert float(state.state) == values[4]
    assert messages(hass) == []


@pytest.mark.parametrize(("device", "variant"), devices("allocator_cannot_decrypt"))
async def test_allocator_cannot_decrypt(
    received,
    device: str,
    variant: str,
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
) -> None:
    run, _shown = received
    serial = FAILING[variant]
    await start(hass, freezer, costs(serial, None))

    assert run.messages(f"cave/radio/telegram/{serial}") == []
    for body in run.messages(f"cave/radio/problem/{serial}"):
        freezer.move_to(datetime.fromisoformat(json.loads(body)["time"].replace("Z", "+00:00")))
        await deliver(hass, f"cave/radio/problem/{serial}", body)

    found = messages(hass)
    assert len(found) == 1
    assert found[0].startswith(f"Heizkörper: the radio telegrams of the allocator {serial} cannot")
    assert REASONS[variant] in found[0]


@pytest.mark.parametrize("device", devices("allocator_neighbours_ignored"))
async def test_allocator_neighbours_ignored(
    received,
    device: str,
    hass: HomeAssistant,
    mqtt_mock: MqttMockHAClient,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    run, shown = received
    serial = OURS["encrypted"]

    for trace in (*NEIGHBOURS, "TCH"):
        assert trace not in run.log
        assert all(trace not in " ".join(args) for args, _ in run.published)
    assert len(run.messages(f"cave/radio/telegram/{serial}")) == len(shown[serial])
    # Everything the service published, into costs that know one allocator: only its readings.
    await start(hass, freezer, costs(serial, KEY))
    for args, _ in run.published:
        await deliver(hass, args[args.index("-t") + 1], args[args.index("-m") + 1])
    readings = hass_storage[STORAGE_KEY]["data"]["ledger"]["readings"]
    assert {r["radiator"] for r in readings} == {"radiator"}
    assert [e for e in hass.states.async_entity_ids() if any(n in e for n in NEIGHBOURS)] == []
