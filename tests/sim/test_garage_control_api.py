"""The control API's garage endpoints, on the demo home."""

import pytest

from cave_sim.home import HomeError, parse_home
from tests.sim.test_control_api import Api, api  # noqa: F401  (the fixture)


async def test_garage_state_and_the_remote(api: Api) -> None:  # noqa: F811
    status, garage = await api.get("/api/garage")
    assert status == 200
    assert garage["door"]["state"] == "closed"
    assert garage["door"]["contact_closed"] is True
    assert garage["shelly"]["id"] == "shelly1g4-02ca0e000021"
    assert garage["shelly"]["settings"] == {
        "input_type": "switch",
        "input_invert": False,
        "in_mode": "detached",
        "initial_state": "off",
        "auto_off": True,
        "auto_off_delay": 1.0,
    }
    assert (await api.get("/api/state"))[1]["garage_door"] == garage

    status, garage = await api.post("/api/garage/remote", {})
    assert status == 200
    assert garage["door"]["state"] == "opening"
    assert garage["door"]["impulses"] == {"relay": 0, "remote": 1}
    assert garage["shelly"]["input_state"] is False
    assert garage["shelly"]["relay_on_count"] == 0  # the Shelly does not see the remote


async def test_garage_door_faults(api: Api) -> None:  # noqa: F811
    status, garage = await api.post(
        "/api/garage/door", {"locked": True, "contact": "stuck_closed", "travel_time": 20}
    )
    assert status == 200
    assert garage["door"]["locked"] is True
    assert garage["door"]["contact"] == "stuck_closed"
    assert garage["door"]["travel_time"] == 20

    garage = (await api.post("/api/garage/door", {"locked": False, "contact": "magnet_shifted"}))[1]
    assert garage["shelly"]["input_state"] is False  # the door is closed, the contact says not

    assert (await api.post("/api/garage/door", {"contact": "loose"}))[0] == 400
    assert (await api.post("/api/garage/door", {"travel_time": 0}))[0] == 400
    status, refused = await api.post("/api/garage/door", {"travel_time": 61})
    assert status == 400
    assert "run-time limit" in refused["error"]
    assert (await api.post("/api/garage/door", {"colour": "red"}))[0] == 400


async def test_garage_shelly_settings_wifi_power_and_password(api: Api) -> None:  # noqa: F811
    status, garage = await api.post(
        "/api/garage/shelly", {"input_type": "button", "in_mode": "follow"}
    )
    assert status == 200
    assert garage["shelly"]["settings"]["input_type"] == "button"
    assert garage["shelly"]["settings"]["in_mode"] == "follow"
    assert garage["shelly"]["input_state"] is None
    assert (await api.post("/api/garage/shelly", {"in_mode": "cycle"}))[0] == 400
    assert (await api.post("/api/garage/shelly", {"schedule": True}))[0] == 400

    garage = (await api.post("/api/garage/shelly/wifi", {"connected": False}))[1]
    assert garage["shelly"]["wifi"] is False
    assert garage["shelly"]["reachable"] is False
    garage = (await api.post("/api/garage/shelly/wifi", {"connected": True}))[1]
    assert garage["shelly"]["reachable"] is True

    garage = (await api.post("/api/garage/shelly/power", {"on": False}))[1]
    assert garage["shelly"]["powered"] is False
    assert garage["door"]["powered"] is True  # the Shelly alone
    garage = (await api.post("/api/garage/shelly/power", {"on": True}))[1]
    assert garage["shelly"]["powered"] is True

    garage = (await api.post("/api/garage/shelly/password", {"password": "secret"}))[1]
    assert garage["shelly"]["auth"] is True
    assert (await api.post("/api/garage/shelly/password", {"password": ""}))[0] == 400
    garage = (await api.post("/api/garage/shelly/password", {"password": None}))[1]
    assert garage["shelly"]["auth"] is False


async def test_garage_opener_power_cuts_the_shelly_too(api: Api) -> None:  # noqa: F811
    garage = (await api.post("/api/garage/power", {"on": False}))[1]
    assert garage["door"]["powered"] is False
    assert garage["shelly"]["powered"] is False  # powered from the opener (home.yaml)
    assert garage["door"]["reference_lost"] is True
    garage = (await api.post("/api/garage/power", {"on": True}))[1]
    assert garage["door"]["powered"] is True
    assert garage["shelly"]["powered"] is True
    assert garage["shelly"]["output"] is False  # initial_state off: no impulse
    assert garage["door"]["impulses"]["relay"] == 0


async def test_garage_drop_next_command(api: Api) -> None:  # noqa: F811
    garage = (await api.post("/api/garage/shelly/drop-next-command", {"mode": "executed"}))[1]
    assert garage["shelly"]["drop_next_command"] == "executed"
    garage = (await api.post("/api/garage/shelly/drop-next-command", {"mode": None}))[1]
    assert garage["shelly"]["drop_next_command"] is None
    assert (await api.post("/api/garage/shelly/drop-next-command", {"mode": "later"}))[0] == 400
    assert (await api.post("/api/garage/shelly/drop-next-command", {}))[0] == 400


def test_a_travel_time_beyond_the_run_time_limit_is_refused_in_the_home_description() -> None:
    with pytest.raises(HomeError, match=r"garage_door\.travel_time: .*run-time limit"):
        parse_home({"rooms": [], "garage_door": {"travel_time": 75}})


def test_a_home_without_a_garage_door_has_none() -> None:
    assert parse_home({"rooms": []}).garage_door is None


def test_the_garage_door_in_a_home_description() -> None:
    home = parse_home(
        {
            "rooms": [],
            "garage_door": {
                "name": "Garage",
                "travel_time": 18,
                "open": True,
                "contact": "wire_broken",
                "shelly": {"initial_state": False, "auto_off": True, "auto_off_delay": 1},
            },
        }
    )
    garage = home.garage_door
    assert garage is not None
    assert garage.travel_time == 18
    assert garage.open is True
    assert garage.contact == "wire_broken"
    # An unquoted `off` is a boolean to YAML; it means the state off.
    assert garage.shelly.initial_state == "off"
    assert garage.shelly.in_mode is None  # left to the device
    assert len(garage.mac_address) == 12


async def test_garage_endpoints_without_a_garage_door_are_404(socket_enabled: None) -> None:
    import json

    from aiohttp import ClientSession, web

    from cave_sim import control_api
    from cave_sim.clock import ManualClock
    from cave_sim.mqtt import InMemoryBroker
    from cave_sim.runtime import SimulatedHome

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
            async with session.get(url + "/api/garage") as response:
                assert response.status == 404
            async with session.post(url + "/api/garage/remote", data=json.dumps({})) as response:
                assert response.status == 404
            async with session.get(url + "/api/state") as response:
                assert (await response.json())["garage_door"] is None
    finally:
        await runner.cleanup()
