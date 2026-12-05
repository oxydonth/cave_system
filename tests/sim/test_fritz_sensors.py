"""The fake FRITZ!Box's room sensor (FRITZ!Smart Control 440), window contact (FRITZ!Smart
Control 350) and automatic offset, read by the real ``pyfritzhome`` client (work package 19).

What a real box shows is in ``cave_sim/fritz/box.py``'s docstring with its sources; these tests
pin what the client library at the pinned version makes of the fake one's answers, which is what
Home Assistant's integration builds its entities from.
"""

import asyncio
from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest
from aiohttp import web
from pyfritzhome import Fritzhome
from pyfritzhome.devicetypes.fritzhomedevicefeatures import FritzhomeDeviceFeatures as Feature

from cave_sim.clock import ManualClock
from cave_sim.fritz import server
from cave_sim.fritz.box import FakeFritzBox
from cave_sim.home import (
    FRITZ_CONTROL_350,
    FRITZ_CONTROL_440,
    FRITZ_THERMO_302,
    DeviceSpec,
    HomeSpec,
    RoomSpec,
)
from cave_sim.mqtt import InMemoryBroker
from cave_sim.room import Room
from cave_sim.runtime import SimulatedHome

USER = "cave-test"
PASSWORD = "not-a-real-password"  # an obviously fake login for the fake box
THERMOSTAT = "13979 0000001"
SENSOR = "13979 0000002"
CONTACT = "13979 0000003"
CONTACT_UNIT = f"{CONTACT}-1"


class Box:
    """A fake box on 127.0.0.1 with a thermostat, a 440 and a 350 in one room, and a client."""

    def __init__(self, box: FakeFritzBox, clock: ManualClock, room: Room, url: str) -> None:
        self.box = box
        self.clock = clock
        self.room = room
        self.url = url
        self.client = Fritzhome(host=url, user=USER, password=PASSWORD, timeout=5)

    async def devices(self) -> dict[str, Any]:
        """Log in if needed and read the device list, as the integration's every poll does."""

        def read() -> dict[str, Any]:
            if not self.client._sid:
                self.client.login()
            self.client.update_devices(ignore_removed=False)
            return dict(self.client.get_devices_as_dict())

        return await asyncio.to_thread(read)

    async def run(self, function: Callable[..., Any], *args: Any) -> Any:
        """A client call, logged in first if needed; the client is synchronous."""

        def call() -> Any:
            if not self.client._sid:
                self.client.login()
            return function(*args)

        return await asyncio.to_thread(call)


@pytest.fixture
async def fritz(socket_enabled: None) -> AsyncGenerator[Box]:
    clock = ManualClock()
    box = FakeFritzBox(clock, USER, PASSWORD)
    room = Room("living_room", "Wohnzimmer", 20.0, 55.0)
    thermostat = box.add_thermostat(
        DeviceSpec(
            model=FRITZ_THERMO_302, name="Wohnzimmer Heizung", ain=THERMOSTAT, sensor_bias=1.5
        ),
        room,
    )
    sensor = box.add_room_sensor(
        DeviceSpec(model=FRITZ_CONTROL_440, name="Wohnzimmer", ain=SENSOR), room
    )
    box.add_contact(
        DeviceSpec(model=FRITZ_CONTROL_350, name="Wohnzimmer Fenster", ain=CONTACT), room
    )
    assert thermostat.external_sensor is None
    assert sensor.present
    box.tick()
    runner = web.AppRunner(server.create_app(box))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    yield Box(box, clock, room, f"http://127.0.0.1:{runner.addresses[0][1]}")
    await runner.cleanup()


async def test_the_440_is_a_temperature_and_humidity_sensor_with_buttons(fritz: Box) -> None:
    """As in pyfritzhome's test data for a 440 on firmware 05.10: a temperature, a humidity, a
    battery, four buttons, and no thermostat or alarm; its own AIN without a unit."""
    devices = await fritz.devices()
    sensor = devices[SENSOR]
    assert sensor.productname == "FRITZ!Smart Control 440"
    assert sensor.manufacturer == "AVM"
    assert set(sensor.supported_features) == {Feature.BUTTON, Feature.TEMPERATURE, Feature.HUMIDITY}
    assert sensor.present
    assert sensor.temperature == 20.0
    assert sensor.rel_humidity == 55
    assert sensor.battery_level == 100
    assert sensor.battery_low is False
    assert not sensor.has_thermostat
    assert not sensor.has_alarm
    assert sensor.device_and_unit_id == (SENSOR, None)
    assert [button.name for button in sensor.buttons.values()] == [
        "Wohnzimmer: Oben rechts",
        "Wohnzimmer: Unten rechts",
        "Wohnzimmer: Unten links",
        "Wohnzimmer: Oben links",
    ]
    assert all(button.last_pressed is None for button in sensor.buttons.values())

    fritz.room.temperature = 21.26
    fritz.room.humidity = 61.6
    devices = await fritz.devices()
    assert devices[SENSOR].temperature == 21.3, "in 0.1 K"
    assert devices[SENSOR].rel_humidity == 62, "in whole percent"
    assert await fritz.run(fritz.client.get_temperature, SENSOR) == 21.3
    assert await fritz.run(fritz.client.get_device_present, SENSOR) is True
    assert await fritz.run(fritz.client.get_device_name, SENSOR) == "Wohnzimmer"


async def test_the_350_is_a_device_with_its_battery_and_a_unit_with_the_alarm(fritz: Box) -> None:
    """As core issue 142506 shows for a real 350: the HAN-FUN device carries the battery, its
    unit ``<AIN>-1`` the alarm, which is on while the window is open (an assumption), with the
    time it last changed."""
    devices = await fritz.devices()
    main, unit = devices[CONTACT], devices[CONTACT_UNIT]
    assert main.productname == unit.productname == "FRITZ!Smart Control 350"
    assert main.supported_features == [Feature.HANFUN_DEVICE]
    assert main.battery_level == 100
    assert not main.has_alarm
    assert main.device_and_unit_id == (CONTACT, None)
    assert set(unit.supported_features) == {Feature.ALARM, Feature.HANFUN_UNIT}
    assert unit.battery_level is None, "the battery belongs to the device"
    assert unit.fw_version == "0.0"
    assert unit.device_and_unit_id == (CONTACT, "1")
    assert unit.alert_state is False
    assert fritz.room.open_windows() == 0

    fritz.clock.advance(60)
    fritz.box.set_window(fritz.box.contacts[CONTACT], True)
    devices = await fritz.devices()
    assert devices[CONTACT_UNIT].alert_state is True
    assert fritz.room.open_windows() == 1, "the room loses heat through it"
    element = await fritz.run(fritz.client.get_device_element, CONTACT_UNIT)
    assert element.findtext("etsiunitinfo/unittype") == "514"
    assert element.findtext("etsiunitinfo/etsideviceid") == str(main.identifier)
    assert element.findtext("alert/lastalertchgtimestamp") == str(int(fritz.clock.now()))

    fritz.box.set_window(fritz.box.contacts[CONTACT], False)
    assert (await fritz.devices())[CONTACT_UNIT].alert_state is False


async def test_a_350_out_of_reach_reports_its_window_only_when_it_is_back(fritz: Box) -> None:
    """Both elements of the 350 are not present together; a window opened meanwhile is not known
    to the box, and is reported once the contact is back."""
    contact = fritz.box.contacts[CONTACT]
    fritz.box.set_present(contact, False)
    fritz.box.set_window(contact, True)
    devices = await fritz.devices()
    assert devices[CONTACT].present is False
    assert devices[CONTACT_UNIT].present is False
    assert await fritz.run(fritz.client.get_device_present, CONTACT_UNIT) is False
    element = await fritz.run(fritz.client.get_device_element, CONTACT_UNIT)
    assert element.findtext("alert/state") == "", "the box knows nothing new"
    assert contact.alert_open is False

    fritz.box.set_present(contact, True)
    devices = await fritz.devices()
    assert devices[CONTACT_UNIT].present is True
    assert devices[CONTACT_UNIT].alert_state is True


async def test_a_440_out_of_reach_is_not_present(fritz: Box) -> None:
    sensor = fritz.box.room_sensors[SENSOR]
    fritz.box.set_present(sensor, False)
    element = await fritz.run(fritz.client.get_device_element, SENSOR)
    assert element.findtext("present") == "0"
    assert element.findtext("temperature/celsius") == ""
    assert element.findtext("humidity/rel_humidity") == ""
    assert (await fritz.devices())[SENSOR].present is False


async def test_the_automatic_offset_makes_the_thermostat_read_and_regulate_on_the_440(
    fritz: Box,
) -> None:
    """Knowledge base article 3422: with the 440 as its external sensor the box adjusts the
    thermostat's offset. A thermostat whose own sensor reads 1.5 K high (``sensor_bias``) then
    reports, and regulates on, the 440's temperature, rounded to the offset's 0.5 K steps."""
    thermostat = fritz.box.thermostats[THERMOSTAT]
    devices = await fritz.devices()
    assert devices[THERMOSTAT].temperature == 21.5, "its own reading, 1.5 K above the room"
    assert devices[THERMOSTAT].actual_temperature == 21.5
    assert devices[THERMOSTAT].offset == 0.0
    fritz.box.set_target(thermostat, 43)  # 21.5 °C
    assert thermostat.opening == 0.0, "it believes the room is warm enough"

    fritz.box.use_external_sensor(thermostat, fritz.box.room_sensors[SENSOR])
    devices = await fritz.devices()
    assert devices[THERMOSTAT].offset == -1.5
    assert devices[THERMOSTAT].temperature == 20.0 == devices[SENSOR].temperature
    assert devices[THERMOSTAT].actual_temperature == 20.0
    assert thermostat.opening == 1.0, "1.5 K below its target as the 440 measures it"
    assert devices[THERMOSTAT].target_temperature == 21.5, "the target is not touched"

    fritz.room.temperature = 20.8
    fritz.box.tick()
    devices = await fritz.devices()
    assert devices[THERMOSTAT].offset == -1.5
    assert devices[THERMOSTAT].temperature == 20.8
    assert thermostat.opening == pytest.approx(0.7)

    fritz.box.set_present(fritz.box.room_sensors[SENSOR], False)
    fritz.room.temperature = 19.0
    fritz.box.tick()
    assert thermostat.offset == -1.5, "kept while the 440 is out of reach"


def test_each_thermostat_regulates_on_the_440_of_its_own_room() -> None:
    """The automatic offset links a thermostat to the 440 of its ``external_sensor`` name among
    the devices of its own room. Two rooms whose 440s have the same name (which ``parse_home``
    refuses, since Home Assistant would give both the same entity IDs, so the description is
    built here directly) each regulate on their own room's 440, not on the other's."""
    rooms = tuple(
        RoomSpec(
            room_id=room_id,
            name=room_id,
            temperature=temperature,
            devices=(
                DeviceSpec(
                    model=FRITZ_THERMO_302,
                    name=f"{room_id} Heizung",
                    ain=f"13979 00001{index}1",
                    external_sensor="Raumsensor",
                    sensor_bias=1.5,
                ),
                DeviceSpec(model=FRITZ_CONTROL_440, name="Raumsensor", ain=f"13979 00001{index}2"),
            ),
        )
        for index, (room_id, temperature) in enumerate((("cold", 17.0), ("warm", 22.0)))
    )
    simulated = SimulatedHome(
        HomeSpec(rooms=rooms),
        ManualClock(),
        InMemoryBroker().client("sim"),
        fritz_username=USER,
        fritz_password=PASSWORD,
    )
    simulated.fritzbox.tick()
    for index, room_id in enumerate(("cold", "warm")):
        thermostat = simulated.fritzbox.thermostats[f"13979 00001{index}1"]
        sensor = simulated.fritzbox.room_sensors[f"13979 00001{index}2"]
        assert thermostat.external_sensor is sensor
        assert sensor.room is thermostat.room is simulated.rooms[room_id]
        assert abs(thermostat.measured() - simulated.rooms[room_id].temperature) <= 0.25
