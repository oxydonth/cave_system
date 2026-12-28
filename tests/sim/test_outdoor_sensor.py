"""The simulated outdoor temperature sensor (concept section 5.7): its messages on an in-process
broker with a manual clock, its part of the home description and of the control API, and the
entity Home Assistant's real MQTT integration makes of it."""

import json
from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Any

import pytest
from aiohttp import web
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from cave_sim import control_api
from cave_sim.clock import ManualClock
from cave_sim.home import HomeError, HomeSpec, load_home, object_id_from_name, parse_home
from cave_sim.mqtt import InMemoryBroker
from cave_sim.runtime import STEP_SECONDS, SimulatedHome, UnknownTarget
from cave_sim.testing import DEMO_HOME, async_advance
from tests.sim.test_control_api import Api, api  # noqa: F401  (the fixture)

DISCOVERY = "homeassistant/sensor/cave_sim/balkon_temperature/config"
STATE = "cave_sim/outdoor/balkon/temperature"
AVAILABILITY = "cave_sim/outdoor/balkon/availability"
ENTITY = "sensor.balkon_temperature"

BALKON = parse_home({"rooms": [], "outdoor_temperature": 4.0, "outdoor_sensor": {"name": "Balkon"}})


class Rig:
    def __init__(self, spec: HomeSpec = BALKON) -> None:
        self.clock = ManualClock()
        self.broker = InMemoryBroker()
        self.home = SimulatedHome(
            spec, self.clock, self.broker.client("sim"), fritz_username="u", fritz_password="p"
        )
        self.ha = self.broker.client("ha")
        self.home.start()

    def states(self) -> list[str]:
        return [message.payload.decode() for message in self.broker.messages(STATE)]


@pytest.fixture
def rig() -> Rig:
    return Rig()


# --- the messages -------------------------------------------------------------------------------


def test_start_publishes_discovery_availability_and_the_temperature(rig: Rig) -> None:
    discovery = rig.broker.retained[DISCOVERY]
    assert json.loads(discovery.payload) == {
        "availability_topic": AVAILABILITY,
        "default_entity_id": ENTITY,
        "device": {
            "identifiers": ["cave_sim_outdoor_balkon"],
            "manufacturer": "cave_system",
            "model": "Simulated outdoor temperature sensor",
            "name": "Balkon",
        },
        "device_class": "temperature",
        "force_update": True,
        "origin": {"name": "cave_sim"},
        "state_class": "measurement",
        "state_topic": STATE,
        "unique_id": "cave_sim_outdoor_balkon_temperature",
        "unit_of_measurement": "°C",
    }
    assert rig.broker.retained[AVAILABILITY].payload == b"online"
    assert rig.states() == ["4.0"]
    # The temperature is not retained: after a restart of Home Assistant an old value would
    # look fresh.
    assert STATE not in rig.broker.retained
    assert all(not message.retain for message in rig.broker.messages(STATE))


def test_the_temperature_is_published_at_every_step_of_the_room_model(rig: Rig) -> None:
    rig.clock.advance(STEP_SECONDS - 1)
    assert rig.states() == ["4.0"]
    rig.clock.advance(1)
    assert rig.states() == ["4.0", "4.0"]
    rig.clock.advance(2 * STEP_SECONDS)
    assert rig.states() == ["4.0"] * 4


@pytest.mark.parametrize(
    ("temperature", "published"),
    [(21.26, "21.3"), (-3.04, "-3.0"), (-0.04, "0.0"), (12, "12.0")],
)
def test_a_set_temperature_is_published_at_once_rounded_to_a_tenth(
    rig: Rig, temperature: float, published: str
) -> None:
    rig.home.set_outdoor_temperature(temperature)

    assert rig.states() == ["4.0", published]
    assert rig.home.outdoor_temperature == temperature  # the room model keeps the exact value


def test_the_rooms_lose_heat_to_the_temperature_the_sensor_reports() -> None:
    spec = parse_home(
        {
            "rooms": [{"id": "room", "temperature": 20.0}],
            "outdoor_temperature": 10.0,
            "outdoor_sensor": {"name": "Balkon"},
        }
    )
    rig = Rig(spec)
    rig.home.set_outdoor_temperature(-10.0)
    rig.clock.advance(3600)

    assert rig.states()[-1] == "-10.0"
    assert rig.home.rooms["room"].temperature < 18.5  # 20 °C towards -10 °C at 0.1 per hour


def test_home_assistants_birth_message_brings_the_temperature_again_after_30_seconds(
    rig: Rig,
) -> None:
    rig.ha.publish("homeassistant/status", "offline")
    rig.ha.publish("homeassistant/status", "online")
    rig.clock.advance(29)
    assert rig.states() == ["4.0"]
    rig.clock.advance(1)
    assert rig.states() == ["4.0", "4.0"]


def test_offline_the_sensor_is_unavailable_and_silent_until_it_is_back(rig: Rig) -> None:
    rig.home.set_outdoor_sensor_online(False)
    assert rig.broker.retained[AVAILABILITY].payload == b"offline"

    rig.home.set_outdoor_temperature(25.0)
    rig.ha.publish("homeassistant/status", "online")
    rig.clock.advance(3 * STEP_SECONDS)
    assert rig.states() == ["4.0"], "nothing while offline"

    rig.home.set_outdoor_sensor_online(True)
    assert rig.broker.retained[AVAILABILITY].payload == b"online"
    assert rig.states() == ["4.0", "25.0"], "the value at once when it is back"
    rig.clock.advance(STEP_SECONDS)
    assert rig.states() == ["4.0", "25.0", "25.0"]


def test_a_humidity_gives_a_second_sensor_that_follows_the_first_offline() -> None:
    rig = Rig(parse_home({"rooms": [], "outdoor_sensor": {"name": "Balkon", "humidity": 80}}))
    topic = "homeassistant/sensor/cave_sim/balkon_humidity/config"
    humidity = "cave_sim/outdoor/balkon/humidity"

    payload = json.loads(rig.broker.retained[topic].payload)
    assert payload["default_entity_id"] == "sensor.balkon_humidity"
    assert (payload["device_class"], payload["unit_of_measurement"]) == ("humidity", "%")
    assert payload["state_topic"] == humidity
    assert payload["availability_topic"] == AVAILABILITY
    assert payload["unique_id"] == "cave_sim_outdoor_balkon_humidity"
    assert [m.payload for m in rig.broker.messages(humidity)] == [b"80.0"]

    rig.home.set_outdoor_sensor_online(False)
    sent = len(rig.broker.messages(humidity))
    rig.clock.advance(120)
    assert len(rig.broker.messages(humidity)) == sent  # silent while offline


@pytest.mark.parametrize("humidity", [0, 101, "wet"])
def test_a_humidity_no_air_has_is_refused(humidity: object) -> None:
    with pytest.raises(HomeError, match=r"outdoor_sensor\.humidity"):
        parse_home({"rooms": [], "outdoor_sensor": {"humidity": humidity}})


def test_a_home_without_the_block_has_no_outdoor_sensor() -> None:
    rig = Rig(parse_home({"rooms": [], "outdoor_temperature": 4.0}))
    rig.home.set_outdoor_temperature(10.0)
    rig.clock.advance(STEP_SECONDS)

    assert rig.broker.messages("cave_sim/#") == []
    assert rig.broker.messages("homeassistant/sensor/cave_sim/#") == []
    assert rig.home.state()["outdoor_sensor"] is None
    with pytest.raises(UnknownTarget, match="no outdoor sensor"):
        rig.home.set_outdoor_sensor_online(False)


# --- the home description ------------------------------------------------------------------------


def test_the_demo_home_has_the_balcony_sensor() -> None:
    sensor = load_home(DEMO_HOME).outdoor_sensor
    assert sensor is not None
    assert (sensor.name, sensor.object_id) == ("Balkon", "balkon")


def test_an_empty_block_gives_the_default_name_and_null_none() -> None:
    sensor = parse_home({"rooms": [], "outdoor_sensor": {}}).outdoor_sensor
    assert sensor is not None
    assert (sensor.name, sensor.object_id) == ("Outdoor", "outdoor")
    assert parse_home({"rooms": [], "outdoor_sensor": None}).outdoor_sensor is None


@pytest.mark.parametrize(
    ("name", "object_id"),
    [("Balkon", "balkon"), ("Terrasse Süd", "terrasse_sud"), ("Außen  2", "aussen_2")],
)
def test_the_object_id_follows_the_name(name: str, object_id: str) -> None:
    assert object_id_from_name(name) == object_id
    rig = Rig(parse_home({"rooms": [], "outdoor_sensor": {"name": name}}))
    assert rig.home.state()["outdoor_sensor"] == {
        "name": name,
        "entity_id": f"sensor.{object_id}_temperature",
        "online": True,
    }


@pytest.mark.parametrize(
    ("block", "message"),
    [
        ({"name": ""}, r"outdoor_sensor\.name: expected a non-empty string"),
        ({"name": 5}, r"outdoor_sensor\.name: expected a non-empty string"),
        ({"name": "!!!"}, r"outdoor_sensor\.name: '!!!' has no letter or digit"),
        ({"name": "Balkon", "unit": "K"}, r"outdoor_sensor: unknown keys \['unit'\]"),
        ("Balkon", "outdoor_sensor: expected a mapping"),
    ],
)
def test_an_invalid_block_is_refused_naming_the_field(block: Any, message: str) -> None:
    with pytest.raises(HomeError, match=message):
        parse_home({"rooms": [], "outdoor_sensor": block})


def test_a_device_of_the_same_name_is_refused() -> None:
    """A Zigbee sensor called Balkon would claim sensor.balkon_temperature as well."""
    with pytest.raises(HomeError, match=r"outdoor_sensor\.name: 'Balkon' gives the object ID"):
        parse_home(
            {
                "rooms": [{"id": "r", "devices": [{"model": "SNZB-02P", "name": "Balkon"}]}],
                "outdoor_sensor": {"name": "Balkon"},
            }
        )


# --- the control API -----------------------------------------------------------------------------


async def test_take_the_outdoor_sensor_offline_and_back(api: Api) -> None:  # noqa: F811
    status, sensor = await api.post("/api/outdoor/availability", {"online": False})
    assert (status, sensor) == (
        200,
        {"name": "Balkon", "entity_id": ENTITY, "online": False},
    )
    assert api.broker.retained[AVAILABILITY].payload == b"offline"
    assert (await api.get("/api/state"))[1]["outdoor_sensor"] == sensor
    before = len(api.broker.messages(STATE))

    assert await api.post("/api/outdoor", {"temperature": 18.44}) == (
        200,
        {"outdoor_temperature": 18.44},
    )
    assert len(api.broker.messages(STATE)) == before, "silent while offline"

    status, sensor = await api.post("/api/outdoor/availability", {"online": True})
    assert (status, sensor["online"]) == (200, True)
    assert api.broker.messages(STATE)[-1].payload == b"18.4"
    await api.post("/api/outdoor", {"temperature": -2})
    assert api.broker.messages(STATE)[-1].payload == b"-2.0"


@pytest.mark.parametrize("body", [{}, {"online": "no"}, {"online": 1}, ["online"]])
async def test_an_invalid_availability_request_is_refused(api: Api, body: Any) -> None:  # noqa: F811
    status, answer = await api.post("/api/outdoor/availability", body)
    assert status == 400
    assert "error" in answer
    assert api.home.outdoor_sensor is not None
    assert api.home.outdoor_sensor.online is True


@pytest.fixture
async def api_without_sensor(socket_enabled: None) -> AsyncGenerator[Api]:
    broker = InMemoryBroker()
    home = SimulatedHome(
        parse_home({"rooms": []}),
        ManualClock(),
        broker.client("sim"),
        fritz_username="u",
        fritz_password="p",
    )
    home.start()
    runner = web.AppRunner(control_api.create_app(home))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    client = Api(home, broker, f"http://127.0.0.1:{runner.addresses[0][1]}")
    yield client
    await client.session.close()
    await runner.cleanup()


async def test_without_the_block_the_sensor_is_404(api_without_sensor: Api) -> None:
    client = api_without_sensor
    status, answer = await client.post("/api/outdoor/availability", {"online": False})
    assert (status, answer) == (404, {"error": "this home has no outdoor sensor"})
    assert (await client.get("/api/state"))[1]["outdoor_sensor"] is None
    # The room model's outdoor temperature is still set as before.
    assert await client.post("/api/outdoor", {"temperature": 3}) == (
        200,
        {"outdoor_temperature": 3},
    )


async def test_a_body_that_is_not_json_is_refused(api: Api) -> None:  # noqa: F811
    async with api.session.post(api.url + "/api/outdoor/availability", data="off") as response:
        assert response.status == 400


# --- in Home Assistant -------------------------------------------------------------------------


async def test_home_assistant_makes_a_temperature_sensor_of_it(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    await simulated_home(BALKON)

    state = hass.states.get(ENTITY)
    assert state is not None
    assert state.state == "4.0"
    assert state.attributes["device_class"] == "temperature"
    assert state.attributes["unit_of_measurement"] == "°C"
    assert state.attributes["state_class"] == "measurement"
    assert state.attributes["friendly_name"] == "Balkon Temperature"
    entry = er.async_get(hass).async_get(ENTITY)
    assert entry is not None
    assert (entry.platform, entry.unique_id) == ("mqtt", "cave_sim_outdoor_balkon_temperature")
    device = dr.async_get(hass).async_get(entry.device_id or "")
    assert device is not None
    assert device.name == "Balkon"


async def test_the_entity_follows_a_set_temperature(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    sim = await simulated_home(BALKON)

    sim.home.set_outdoor_temperature(17.26)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "17.3"

    sim.home.set_outdoor_temperature(-4.0)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "-4.0"


async def test_offline_the_entity_is_unavailable_and_comes_back(
    hass: HomeAssistant, simulated_home: Any, freezer: Any
) -> None:
    sim = await simulated_home(BALKON)

    sim.home.set_outdoor_sensor_online(False)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == STATE_UNAVAILABLE

    sim.home.set_outdoor_temperature(9.0)
    await async_advance(hass, freezer, 3 * STEP_SECONDS)
    assert hass.states.get(ENTITY).state == STATE_UNAVAILABLE

    sim.home.set_outdoor_sensor_online(True)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY).state == "9.0"


async def test_a_steady_value_renews_last_reported_at_every_step(
    hass: HomeAssistant, simulated_home: Any, freezer: Any
) -> None:
    """``cave_heating`` takes the source's ``last_reported`` as its newest report (concept
    section 5.7), so a sensor whose value does not change must not look stale."""
    await simulated_home(BALKON)
    start = hass.states.get(ENTITY).last_reported

    for step in range(1, 4):
        await async_advance(hass, freezer, STEP_SECONDS)
        state = hass.states.get(ENTITY)
        assert state.state == "4.0"
        assert state.last_reported == dt_util.utcnow()
        assert state.last_reported == start + timedelta(seconds=step * STEP_SECONDS)
