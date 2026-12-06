"""The simulated PortaSplit's own behaviour: its regulation, its functions, its faults, and its
place in the home, ``home.yaml`` and the control API.

The protocol, through the real client, is in ``tests/sim/test_portasplit_client.py``. Here the
unit's replies are read straight from :meth:`PortaSplit.handle` where a test needs one.
"""

from typing import Any

import pytest

from cave_sim.clock import ManualClock
from cave_sim.home import HomeError, PortaSplitSpec, parse_home
from cave_sim.midea.protocol import ApplianceMessage, crc8
from cave_sim.midea.unit import (
    MODES,
    PortaSplit,
    UnitSettings,
    UnitState,
    b5_mode_value,
    settings_from_dict,
    settings_to_dict,
)
from cave_sim.mqtt import InMemoryBroker
from cave_sim.room import Room
from cave_sim.runtime import SimulatedHome
from tests.sim.test_control_api import Api, api  # noqa: F401  (the fixture)


class Connection:
    """A stand-in for a client's connection: what the unit pushed, and whether it was closed."""

    def __init__(self) -> None:
        self.sent: list[ApplianceMessage] = []
        self.closed = False

    def send(self, message: ApplianceMessage) -> None:
        self.sent.append(message)

    def close(self) -> None:
        self.closed = True


def make(
    *,
    temperature: float = 27.0,
    settings: UnitSettings | None = None,
    state: UnitState | None = None,
    outdoor: float = 30.0,
) -> tuple[ManualClock, Room, PortaSplit]:
    clock = ManualClock()
    room = Room("bedroom", "Schlafzimmer", temperature, 50.0)
    unit = PortaSplit(
        clock, room, outdoor_temperature=lambda: outdoor, settings=settings, state=state
    )
    return clock, room, unit


def cooling(target: float = 24.0, **changes: Any) -> UnitState:
    return UnitState(power=True, mode=MODES["cool"], target=target, **changes)


def run(clock: ManualClock, room: Room, unit: PortaSplit, seconds: float, step: float = 60) -> None:
    """The room model's steps, as ``SimulatedHome.step`` takes them."""
    for _ in range(round(seconds / step)):
        clock.advance(step)
        unit.account_energy()
        room.step(step, 30.0)
        unit.tick()


# --- regulation ---------------------------------------------------------------------------------


def test_it_cools_the_room_down_to_its_target_and_stops_there() -> None:
    clock, room, unit = make(state=cooling(24.0))
    assert unit.compressor
    assert unit.room_input() == -3.0

    run(clock, room, unit, 4 * 3600)

    assert not unit.compressor
    # It stopped once its own reading, a degree low while it cools, fell half a degree below 24.
    assert 24.0 <= room.temperature <= 24.6
    assert unit.last_stop is not None


def test_the_room_warms_again_from_outside_once_it_stops() -> None:
    clock, room, unit = make(state=cooling(24.0))
    run(clock, room, unit, 4 * 3600)
    low = room.temperature
    unit.person(power=False)
    run(clock, room, unit, 3600)
    assert room.temperature > low + 0.5


def test_its_reading_differs_from_the_room_and_more_so_while_it_cools() -> None:
    _, room, unit = make(settings=settings_from_dict({"reading_offset": 0.5}))
    assert unit.reading() == room.temperature + 0.5
    unit.person(mode="cool", target=20)
    assert unit.compressor
    assert unit.reading() == room.temperature + 0.5 - 1.0


def test_the_compressor_waits_three_minutes_after_a_stop() -> None:
    clock, _, unit = make(state=cooling(20.0))
    assert unit.compressor
    unit.person(power=False)
    assert not unit.compressor

    unit.person(power=True)
    assert not unit.compressor  # protection
    clock.advance(179)
    assert not unit.compressor
    clock.advance(1)
    assert unit.compressor


def test_heat_mode_heats_and_the_cool_variant_has_none() -> None:
    _, _, unit = make(temperature=15.0)
    unit.person(mode="heat", target=22)
    assert unit.compressor
    assert unit.room_input() == 3.0

    _, _, cool_only = make(settings=settings_from_dict({"variant": "portasplit_cool"}))
    with pytest.raises(ValueError, match="no mode 'heat'"):
        cool_only.person(mode="heat")
    message = ApplianceMessage(0x03, bytes([0xB5, 0x01, 0x00, 0x00]))
    capabilities = cool_only.handle(message)[0].body
    assert capabilities[0] == 0xB5
    assert bytes([0x14, 0x02, 0x01, b5_mode_value(("cool", "dry", "auto"))]) in capabilities


def test_dry_cools_at_half_the_rate_and_fan_only_not_at_all() -> None:
    _, _, unit = make(state=UnitState(power=True, mode=MODES["dry"], target=20.0))
    assert unit.room_input() == -1.5
    unit.person(mode="fan_only")
    assert not unit.compressor
    assert unit.room_input() == 0.0
    assert unit.power_draw() == 30.0


# --- its own functions --------------------------------------------------------------------------


def test_eco_raises_a_cool_target_below_24_to_24() -> None:
    _, _, unit = make(state=cooling(21.0))
    unit.person(preset="eco")
    assert unit.state.target == 21.0
    assert unit.reported_target == 24.0
    unit.person(target=26)
    assert unit.reported_target == 26.0
    unit.person(mode="heat", target=21)
    assert unit.reported_target == 21.0  # only in cool mode


def test_sleep_shifts_the_target_by_one_degree_after_one_hour_and_two_after_two() -> None:
    clock, _, unit = make(state=cooling(22.0))
    unit.person(preset="sleep")
    assert unit.reported_target == 22.0
    clock.advance(3600)
    assert unit.reported_target == 23.0
    clock.advance(3600)
    assert unit.reported_target == 24.0
    clock.advance(3 * 3600)
    assert unit.reported_target == 24.0
    unit.person(preset="none")
    assert unit.reported_target == 22.0


@pytest.mark.parametrize(
    ("handling", "sent", "kept"),
    [("keep", 22.5, 22.5), ("round_up", 22.5, 23.0), ("clamp", 31.0, 30.0), ("keep", 31.0, 31.0)],
)
def test_a_target_is_kept_rounded_up_or_clamped_as_set(
    handling: str, sent: float, kept: float
) -> None:
    _, _, unit = make(settings=settings_from_dict({"target_handling": handling}))
    unit.person(target=sent)
    assert unit.state.target == kept


# --- what can go wrong --------------------------------------------------------------------------


@pytest.mark.parametrize(("report", "reported_power"), [("off", False), ("unchanged", True)])
def test_a_full_tank_stops_it_and_it_reports_as_set(report: str, reported_power: bool) -> None:
    _, _, unit = make(
        state=cooling(20.0), settings=settings_from_dict({"tank_full_report": report})
    )
    connection = Connection()
    unit.connect(connection)  # type: ignore[arg-type]
    unit.set_tank_full(True)

    assert not unit.compressor
    assert unit.power_draw() == 0.0
    assert unit.reported_power is reported_power
    assert len(connection.sent) == (1 if report == "off" else 0)
    unit.person(power=True)
    assert not unit.compressor  # nothing until it is emptied

    unit.set_tank_full(False)
    assert unit.running is reported_power


@pytest.mark.parametrize(("after", "power"), [("off", False), ("restore", True)])
def test_power_lost_and_back_leaves_it_off_or_as_before(after: str, power: bool) -> None:
    clock, _, unit = make(state=cooling(20.0), settings=settings_from_dict({"after_power": after}))
    connection = Connection()
    unit.connect(connection)  # type: ignore[arg-type]

    unit.set_powered(False)
    assert not unit.reachable
    assert not unit.compressor
    assert not connection.closed  # gone without a word
    clock.advance(600)
    unit.set_powered(True)

    assert connection.closed
    assert unit.state.power is power
    assert unit.compressor is power


def test_silent_wifi_keeps_connections_open_and_back_online_drops_them() -> None:
    _, _, unit = make()
    connection = Connection()
    unit.connect(connection)  # type: ignore[arg-type]
    unit.set_network("silent")
    assert not unit.reachable
    assert not connection.closed
    unit.person(target=20)
    assert connection.sent == []  # no push while gone
    unit.set_network("online")
    assert connection.closed


def test_refusing_closes_connections_and_ends_by_itself() -> None:
    clock, _, unit = make()
    connection = Connection()
    unit.connect(connection)  # type: ignore[arg-type]
    unit.refuse_for(300)
    assert connection.closed
    assert unit.network == "refused"
    clock.advance(299)
    assert unit.network == "refused"
    clock.advance(1)
    assert unit.network == "online"


def test_the_hourly_drop_takes_it_off_the_network_for_a_minute_every_hour() -> None:
    clock, _, unit = make(settings=settings_from_dict({"hourly_drop": True}))
    clock.advance(3599)
    assert unit.network == "online"
    clock.advance(1)
    assert unit.network == "silent"
    clock.advance(60)
    assert unit.network == "online"
    clock.advance(3540)
    assert unit.network == "silent"


def test_a_group_it_does_not_answer_gets_no_reply() -> None:
    _, _, unit = make(settings=settings_from_dict({"groups": [0, 1, 2, 3, 5, 7]}))
    power_query = ApplianceMessage(0x03, bytes([0x41, 0x21, 0x01, 0x44]) + bytes(20))
    assert unit.handle(power_query) == []
    status_group = ApplianceMessage(0x03, bytes([0x41, 0x21, 0x01, 0x41]) + bytes(20))
    assert unit.handle(status_group)[0].body[:4] == bytes([0xC1, 0x21, 0x01, 0x41])


def test_energy_is_counted_while_it_runs() -> None:
    clock, room, unit = make(temperature=35.0, state=cooling(16.0))
    run(clock, room, unit, 3600)
    assert unit.energy_kwh == pytest.approx(0.93)


def _reported_kwh(unit: PortaSplit) -> float:
    """The total energy the power query reports, read as binary in 0.01 kWh."""
    reply = unit.handle(ApplianceMessage(0x03, bytes([0x41, 0x21, 0x01, 0x44]) + bytes(20)))
    return int.from_bytes(reply[0].body[4:8], "big") / 100


def test_the_counter_resets_dips_jumps_and_goes_silent_while_the_energy_counts_on() -> None:
    clock, room, unit = make(temperature=35.0, state=cooling(16.0))
    run(clock, room, unit, 3600)
    assert _reported_kwh(unit) == pytest.approx(0.93)

    unit.glitch_counter(-0.05, 120)  # a dip of 0.05 kWh for two minutes
    assert _reported_kwh(unit) == pytest.approx(0.88)
    run(clock, room, unit, 120)
    assert _reported_kwh(unit) == pytest.approx(0.93 * (3720 / 3600), abs=0.01)

    unit.glitch_counter(500.0, 60)  # a spike
    assert _reported_kwh(unit) == pytest.approx(500.96, abs=0.01)
    run(clock, room, unit, 60)
    assert _reported_kwh(unit) < 1.0

    unit.silence_counter(300)
    power_query = ApplianceMessage(0x03, bytes([0x41, 0x21, 0x01, 0x44]) + bytes(20))
    assert unit.handle(power_query) == []
    run(clock, room, unit, 300)
    assert unit.handle(power_query) != []

    unit.reset_counter()
    assert _reported_kwh(unit) == 0.0
    run(clock, room, unit, 3600)
    assert _reported_kwh(unit) == pytest.approx(0.93)
    assert unit.energy_kwh == pytest.approx(0.93 * (3600 + 120 + 60 + 300 + 3600) / 3600)


def test_a_counter_glitch_never_reports_below_zero() -> None:
    _, _, unit = make()
    unit.glitch_counter(-5.0, 60)
    assert unit.counter_kwh == 0.0
    with pytest.raises(ValueError, match="below zero"):
        unit.reset_counter(-1.0)


def test_a_reply_ends_with_its_crc() -> None:
    _, _, unit = make()
    reply = unit.handle(ApplianceMessage(0x03, bytes([0x41, 0x81, 0x00, 0xFF]) + bytes(20)))[0]
    assert reply.body[0] == 0xC0
    assert reply.body[-1] == crc8(reply.body[:-1])
    assert ApplianceMessage.parse(reply.serialize()) == reply


# --- settings -----------------------------------------------------------------------------------


def test_settings_round_trip_and_name_the_key_at_fault() -> None:
    settings = settings_from_dict({"variant": "portasplit_cool", "target_handling": "clamp"})
    assert settings.modes == ("auto", "cool", "dry")
    assert settings_from_dict(settings_to_dict(settings)) == settings
    for bad, message in (
        ({"colour": 1}, "unknown setting 'colour'"),
        ({"target_handling": "round"}, "target_handling must be one of"),
        ({"modes": ["heat", "dry"]}, "no capability value offers exactly"),
        ({"groups": [6]}, "groups must be among"),
        ({"pushes": "yes"}, "pushes must be true or false"),
        ({"power_format": "mixed"}, "power_format must be one of"),
        ({"electricity_capability": "bcd"}, "electricity_capability must be a whole number"),
        ({"electricity_capability": 300}, "electricity_capability must be a byte"),
    ):
        with pytest.raises(ValueError, match=message):
            settings_from_dict(bad)


# --- the home -----------------------------------------------------------------------------------


ROOMS = [{"id": "bedroom", "name": "Schlafzimmer", "temperature": 27.0}]


def test_home_yaml_describes_the_unit_and_derives_its_identity() -> None:
    spec = parse_home(
        {
            "rooms": ROOMS,
            "portasplit": {
                "room": "bedroom",
                "power": True,
                "mode": "dry",
                "target": 25,
                "settings": {"variant": "portasplit_cool", "pushes": False},
            },
        }
    )
    unit = spec.portasplit
    assert unit is not None
    assert (unit.room, unit.power, unit.mode, unit.target) == ("bedroom", True, "dry", 25.0)
    assert unit.settings.modes == ("auto", "cool", "dry")
    assert unit.settings.pushes is False
    # Derived from the room, so one home's unit keeps them; the same for the same room.
    assert unit.appliance_id == PortaSplitSpec(room="bedroom").appliance_id
    assert len(unit.token_hex) == 128
    assert len(unit.key_hex) == 64
    assert unit.mac_address.startswith("02")
    assert unit.serial_number[9:17] == "00000Q16"


@pytest.mark.parametrize(
    ("block", "message"),
    [
        ({"room": "kitchen"}, "no room 'kitchen'"),
        ({"room": "bedroom", "colour": 1}, "unknown keys"),
        ({"room": "bedroom", "token": "abc"}, "128 hex digits"),
        (
            {"room": "bedroom", "mode": "heat", "settings": {"variant": "portasplit_cool"}},
            "no mode",
        ),
        ({"room": "bedroom", "target": 40}, "from 16 to 31.5"),
        ({"room": "bedroom", "settings": {"after_power": "maybe"}}, "after_power must be"),
    ],
)
def test_home_yaml_refuses_a_wrong_unit(block: dict[str, Any], message: str) -> None:
    with pytest.raises(HomeError, match=message):
        parse_home({"rooms": ROOMS, "portasplit": block})


def test_the_home_steps_the_unit_and_its_room() -> None:
    clock = ManualClock()
    spec = parse_home(
        {
            "rooms": ROOMS,
            "outdoor_temperature": 30.0,
            "portasplit": {"room": "bedroom", "power": True, "target": 20},
        }
    )
    home = SimulatedHome(
        spec, clock, InMemoryBroker().client("sim"), fritz_username="u", fritz_password="p"
    )
    home.start()
    try:
        clock.advance(3600)
        assert home.portasplit is not None
        assert home.portasplit.compressor
        assert home.rooms["bedroom"].temperature < 26.0
        assert home.state()["portasplit"]["compressor"] is True
    finally:
        home.stop()


# --- the control API ----------------------------------------------------------------------------


async def test_control_api_shows_and_drives_the_unit(api: Api) -> None:  # noqa: F811
    status, unit = await api.get("/api/portasplit")
    assert status == 200
    assert unit["room"] == "bedroom"
    assert unit["mode"] == "off"
    assert unit["device_id"] == api.home.spec.portasplit.appliance_id  # type: ignore[union-attr]
    assert (await api.get("/api/state"))[1]["portasplit"] == unit

    # The demo's bedroom is at 18 °C: a target of 16 makes it cool.
    status, unit = await api.post("/api/portasplit/remote", {"mode": "cool", "target": 16})
    assert status == 200
    assert (unit["mode"], unit["target"], unit["compressor"]) == ("cool", 16.0, True)
    assert unit["commands"] == []  # the remote is not a command from the system

    status, unit = await api.post("/api/portasplit/settings", {"pushes": False})
    assert unit["settings"]["pushes"] is False
    assert (await api.post("/api/portasplit/settings", {"pushes": 1}))[0] == 400

    unit = (await api.post("/api/portasplit/tank", {"full": True}))[1]
    assert unit["tank_full"] is True
    assert unit["compressor"] is False
    unit = (await api.post("/api/portasplit/power", {"on": False}))[1]
    assert unit["powered"] is False
    unit = (await api.post("/api/portasplit/network", {"network": "silent"}))[1]
    assert unit["network"] == "silent"
    unit = (await api.post("/api/portasplit/network", {"refuse_for": 120}))[1]
    assert unit["network"] == "refused"

    assert (await api.post("/api/portasplit/remote", {}))[0] == 400
    assert (await api.post("/api/portasplit/remote", {"mode": "turbo"}))[0] == 400
    assert (await api.post("/api/portasplit/remote", {"colour": "red"}))[0] == 400
    assert (await api.post("/api/portasplit/network", {"network": "flaky"}))[0] == 400
    assert (await api.post("/api/portasplit/network", {"refuse_for": 0}))[0] == 400


async def test_control_api_drives_the_energy_counter(api: Api) -> None:  # noqa: F811
    status, unit = await api.post("/api/portasplit/counter", {"action": "reset", "kwh": 120.5})
    assert status == 200
    assert unit["counter_kwh"] == pytest.approx(120.5)
    unit = (
        await api.post("/api/portasplit/counter", {"action": "glitch", "kwh": -20, "seconds": 60})
    )[1]
    assert unit["counter_kwh"] == pytest.approx(100.5)
    unit = (await api.post("/api/portasplit/counter", {"action": "silent", "seconds": 60}))[1]
    assert unit["counter_silent"] is True

    for bad in (
        {"action": "explode"},
        {"action": "glitch", "kwh": 5},
        {"action": "silent"},
        {"action": "silent", "seconds": 0},
        {"action": "reset", "kwh": -1},
        {"action": "reset", "colour": "red"},
    ):
        assert (await api.post("/api/portasplit/counter", bad))[0] == 400, bad
