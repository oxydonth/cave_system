"""The control API's plug endpoints on the demo home, the plugs in a home description, and the
ports the simulator serves them on."""

from typing import Any

import pytest
from aiohttp import ClientSession, web

from cave_sim import control_api
from cave_sim.__main__ import Config, ConfigError, plug_ports
from cave_sim.clock import ManualClock
from cave_sim.home import HomeError, load_home, parse_home
from cave_sim.mqtt import InMemoryBroker
from cave_sim.runtime import SimulatedHome
from cave_sim.testing import DEMO_HOME
from tests.demo.compose_yaml import REPO, load_compose_sim
from tests.sim.test_control_api import Api, api  # noqa: F401  (the fixture)

LIVING = "/api/plugs/wohnzimmer_lampe"


async def test_the_demo_homes_plugs(api: Api) -> None:  # noqa: F811
    status, plugs = await api.get("/api/plugs")
    assert status == 200
    assert set(plugs) == {"wohnzimmer_lampe", "wintergarten_lampe"}
    living = plugs["wohnzimmer_lampe"]
    assert living == {
        "id": "shellyplugmg3-02ca0e0000a1",
        "mac": "02CA0E0000A1",
        "name": "Wohnzimmer Lampe",
        "powered": True,
        "wifi": True,
        "reachable": True,
        "connections": 0,
        "auth": False,
        "output": False,
        "power": 0.0,
        "energy": 0.0,
        "load": 7.5,
        "initial_state": "restore_last",
        "button": "momentary",
        "button_presses": 0,
        "set_commands": 0,
        "relay_on_count": 0,
    }
    assert plugs["wintergarten_lampe"]["mac"] == "02CA0E0000A2"
    assert plugs["wintergarten_lampe"]["initial_state"] == "restore_last"
    assert plugs["wintergarten_lampe"]["output"] is False
    assert (await api.get("/api/state"))[1]["plugs"] == plugs


async def test_the_button_toggles_the_lamp_and_the_energy_counts(api: Api) -> None:  # noqa: F811
    status, plug = await api.post(f"{LIVING}/button", {})
    assert status == 200
    assert plug["output"] is True
    assert plug["power"] == 7.5
    assert plug["button_presses"] == 1
    assert plug["set_commands"] == 0  # pressed at the device, not commanded

    clock = api.home.clock
    assert isinstance(clock, ManualClock)
    clock.advance(3600)
    plug = (await api.get("/api/plugs"))[1]["wohnzimmer_lampe"]
    assert plug["energy"] == 7.5  # Wh

    plug = (await api.post(f"{LIVING}/button", {}))[1]
    assert plug["output"] is False
    assert plug["power"] == 0.0
    assert (await api.get("/api/plugs"))[1]["wintergarten_lampe"]["output"] is False
    assert (await api.post(f"{LIVING}/button", {"twice": True}))[0] == 400


async def test_wifi_and_power(api: Api) -> None:  # noqa: F811
    await api.post(f"{LIVING}/button", {})
    plug = (await api.post(f"{LIVING}/wifi", {"connected": False}))[1]
    assert (plug["wifi"], plug["reachable"], plug["output"]) == (False, False, True)
    plug = (await api.post(f"{LIVING}/wifi", {"connected": True}))[1]
    assert plug["reachable"] is True

    plug = (await api.post(f"{LIVING}/power", {"on": False}))[1]
    assert (plug["powered"], plug["reachable"], plug["output"]) == (False, False, False)
    assert plug["power"] == 0.0
    plug = (await api.post(f"{LIVING}/power", {"on": True}))[1]
    assert plug["powered"] is True
    assert plug["output"] is True  # restore_last: on before the cut, on after

    assert (await api.post(f"{LIVING}/wifi", {"connected": "no"}))[0] == 400
    assert (await api.post(f"{LIVING}/power", {}))[0] == 400


async def test_settings(api: Api) -> None:  # noqa: F811
    plug = (await api.post(f"{LIVING}/settings", {"initial_state": "off"}))[1]
    assert plug["initial_state"] == "off"
    await api.post(f"{LIVING}/button", {})
    await api.post(f"{LIVING}/power", {"on": False})
    plug = (await api.post(f"{LIVING}/power", {"on": True}))[1]
    assert plug["output"] is False  # off when power returns
    assert api.home.plug("wohnzimmer_lampe").config["sys"]["cfg_rev"] == 2

    for wrong in ({"initial_state": "match_input"}, {"initial_state": 1}, {"led": "off"}):
        status, refused = await api.post(f"{LIVING}/settings", wrong)
        assert status == 400, wrong
        assert "error" in refused
    assert api.home.plug("wohnzimmer_lampe").config["switch:0"]["initial_state"] == "off"


@pytest.mark.parametrize("action", ["button", "wifi", "power", "settings"])
async def test_an_unknown_plug_is_404(api: Api, action: str) -> None:  # noqa: F811
    status, body = await api.post(f"/api/plugs/stehlampe/{action}", {"on": True})
    assert status == 404
    assert "stehlampe" in body["error"]


async def test_a_home_without_plugs_has_none(socket_enabled: None) -> None:
    home = SimulatedHome(
        parse_home({"rooms": []}),
        ManualClock(),
        InMemoryBroker().client("sim"),
        fritz_username="u",
        fritz_password="p",
    )
    runner = web.AppRunner(control_api.create_app(home))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    url = f"http://127.0.0.1:{runner.addresses[0][1]}"
    try:
        async with ClientSession() as session:
            async with session.get(url + "/api/plugs") as response:
                assert await response.json() == {}
            async with session.get(url + "/api/state") as response:
                assert (await response.json())["plugs"] == {}
            async with session.post(url + "/api/plugs/x/button") as response:
                assert response.status == 404
    finally:
        await runner.cleanup()


# --- the home description ----------------------------------------------------------------------


def test_the_demo_home_has_two_lamps_off_that_restore_their_last_state() -> None:
    plugs = load_home(DEMO_HOME).plugs
    assert [(plug.name, plug.slug) for plug in plugs] == [
        ("Wohnzimmer Lampe", "wohnzimmer_lampe"),
        ("Wintergarten Lampe", "wintergarten_lampe"),
    ]
    for plug in plugs:
        assert plug.on is False
        assert plug.initial_state == "restore_last"
        assert plug.password is None
        assert plug.mac_address.startswith("02")  # locally administered: no product's address


def test_plugs_in_a_home_description() -> None:
    home = parse_home(
        {
            "rooms": [],
            "plugs": [
                {"name": "Stehlampe Süd"},
                {
                    "name": "Leselampe",
                    "mac": "02ca0e0000b2",
                    "password": "not-a-real-password",
                    "power": 40,
                    True: True,  # an unquoted `on` is a boolean key to YAML
                    "initial_state": False,  # an unquoted `off` is a boolean to YAML
                },
            ],
        }
    )
    first, second = home.plugs
    assert first.slug == "stehlampe_sud"
    assert (first.power, first.on, first.initial_state, first.password) == (
        7.5,
        False,
        "off",  # as the plug comes
        None,
    )
    assert len(first.mac_address) == 12
    assert first.mac_address.startswith("02")
    assert second.mac_address == "02CA0E0000B2"
    assert (second.power, second.on, second.initial_state) == (40.0, True, "off")
    assert second.password == "not-a-real-password"
    assert parse_home({"rooms": []}).plugs == ()


@pytest.mark.parametrize(
    ("plugs", "message"),
    [
        ({"name": "Lampe"}, r"plugs: expected a list"),
        ([{"power": 5}], r"plugs\[0\]\.name"),
        ([{"name": "!!"}], r"plugs\[0\]\.name: .* no letter or digit"),
        ([{"name": "Lampe", "mac": "02:CA:0E:00:00:A1"}], r"plugs\[0\]\.mac"),
        ([{"name": "Lampe", "password": ""}], r"plugs\[0\]\.password"),
        ([{"name": "Lampe", "power": -1}], r"plugs\[0\]\.power: from 0 to 3000 W"),
        ([{"name": "Lampe", "power": 3500}], r"plugs\[0\]\.power"),
        ([{"name": "Lampe", "power": True}], r"plugs\[0\]\.power"),
        ([{"name": "Lampe", "on": "yes"}], r"plugs\[0\]\.on"),
        ([{"name": "Lampe", "initial_state": "match_input"}], r"plugs\[0\]\.initial_state"),
        ([{"name": "Lampe", "led": "off"}], r"plugs\[0\]: unknown keys"),
        ([{"name": "Lampe"}, {"name": "lampe"}], r"plug IDs \(names\) must be unique: lampe"),
        (
            [{"name": "A", "mac": "02CA0E0000A1"}, {"name": "B", "mac": "02ca0e0000a1"}],
            r"Shelly MAC addresses must be unique",
        ),
    ],
)
def test_wrong_plugs_are_refused(plugs: Any, message: str) -> None:
    with pytest.raises(HomeError, match=message):
        parse_home({"rooms": [], "plugs": plugs})


def test_a_plug_may_not_share_the_garage_doors_mac() -> None:
    with pytest.raises(HomeError, match="Shelly MAC addresses must be unique: 02CA0E000021"):
        parse_home(
            {
                "rooms": [],
                "garage_door": {"mac": "02CA0E000021"},
                "plugs": [{"name": "Lampe", "mac": "02CA0E000021"}],
            }
        )


# --- the ports ---------------------------------------------------------------------------------


def test_the_plugs_are_served_from_cave_sim_plug_port_on() -> None:
    config = Config.from_env({"CAVE_FRITZ_PASSWORD": "x"})
    assert config.plug_port == 8483
    assert plug_ports(config, 2) == [8483, 8484]
    assert plug_ports(config, 0) == []
    moved = Config.from_env({"CAVE_FRITZ_PASSWORD": "x", "CAVE_SIM_PLUG_PORT": "9000"})
    assert plug_ports(moved, 3) == [9000, 9001, 9002]


def test_the_demo_homes_plug_ports_are_published_and_exposed() -> None:
    """compose.sim.yaml publishes, and the image exposes, a port for each plug of the demo home,
    the ones the simulator serves them on by default."""
    config = Config.from_env({"CAVE_FRITZ_PASSWORD": "x"})
    ports = plug_ports(config, len(load_home(DEMO_HOME).plugs))
    assert ports == [8483, 8484]
    published = load_compose_sim()["services"]["sim"]["ports"]
    exposed = next(
        line.split()[1:]
        for line in (REPO / "sim" / "Dockerfile").read_text(encoding="utf-8").splitlines()
        if line.startswith("EXPOSE ")
    )
    for port in ports:
        assert f"127.0.0.1:{port}:{port}" in published
        assert str(port) in exposed


def test_a_plug_port_beyond_the_last_is_refused() -> None:
    with pytest.raises(ConfigError, match="CAVE_SIM_PLUG_PORT"):
        Config.from_env({"CAVE_FRITZ_PASSWORD": "x", "CAVE_SIM_PLUG_PORT": "eighty"})
    last = Config.from_env({"CAVE_FRITZ_PASSWORD": "x", "CAVE_SIM_PLUG_PORT": "65535"})
    assert plug_ports(last, 1) == [65535]
    with pytest.raises(ConfigError, match="no port is left for each of 2 plugs"):
        plug_ports(last, 2)
