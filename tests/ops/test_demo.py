"""``cave demo``: its own project, paths and secrets; the applied copy; the bootstrap settings.

Docker and Home Assistant are faked. The demo running for real is the ``e2e`` job's business.
"""

from __future__ import annotations

import errno
import json
import shutil
import stat
from pathlib import Path

import pytest

from cave_ops import logins
from cave_ops.envfile import load_env
from cave_ops.mosquitto import accepts, password_line

FILES = ("-f", "compose.yaml", "-f", "compose.sim.yaml")
COMPOSE = ("docker", "compose", *FILES)
VALIDATE = (*COMPOSE, "run", "--rm", "--no-deps", "-T", "--workdir")
ONE_OFF = (*COMPOSE, "run", "--rm", "--no-deps", "-T", "--entrypoint", "python3", "homeassistant")
TOOL = (*ONE_OFF, "/cave/tools/bootstrap.py")
GENERATE = (
    *ONE_OFF,
    "/cave/tools/render_dashboard.py",
    "/config/cave/.applied/heating.yaml",
    "/config/dashboards/heating.yaml",
)
SERVICES = "homeassistant\nmosquitto\nsim\n"
HEALTHY = "\n".join(
    json.dumps({"Service": name, "State": "running", "Health": "healthy"})
    for name in ("homeassistant", "mosquitto", "sim")
)


@pytest.fixture
def checkout_with_demo(checkout, repo_root):
    target = checkout / "sim" / "demo" / "heating.yaml"
    target.parent.mkdir(parents=True)
    shutil.copyfile(repo_root / "sim" / "demo" / "heating.yaml", target)
    return checkout


@pytest.fixture
def demo_data(checkout_with_demo, tmp_path, monkeypatch):
    """The default state directory, under a scratch $XDG_STATE_HOME."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return (tmp_path / "state" / "cave" / "demo").resolve()


@pytest.fixture
def docker_works(fake_runner, fake_ha, demo_data):
    """Nothing of the home runs; the demo's stack builds, validates, starts and is healthy."""
    fake_runner.on(["docker", "ps"], out="")
    fake_runner.on([*COMPOSE, "build"])
    fake_runner.on(list(VALIDATE), out="cave/.validating.yaml is valid: 3 rooms\n")
    fake_runner.on(list(GENERATE))
    fake_runner.on([*COMPOSE, "up"])
    fake_runner.on([*COMPOSE, "config", "--services"], out=SERVICES)
    fake_runner.on([*COMPOSE, "ps"], out=HEALTHY)

    def tool_writes_token(call):
        token = demo_data / "homeassistant" / ".cave" / "token"
        token.write_text(fake_ha.token + "\n")
        token.chmod(0o600)

    fake_runner.on(list(TOOL), side_effect=tool_writes_token)


def test_the_demo_runs_as_a_project_of_its_own_with_its_own_state(
    run_cave, fake_runner, docker_works, demo_data, checkout_with_demo
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    compose_calls = [call for call in fake_runner.calls if call.args[:2] == ("docker", "compose")]
    assert compose_calls
    for call in compose_calls:
        assert call.args[:6] == COMPOSE
        assert call.env["COMPOSE_PROJECT_NAME"] == "cave-demo"
        assert call.env["CAVE_DATA"] == str(demo_data)
        assert call.env["COMPOSE_PROFILES"] == ""
    # The home's checkout is untouched: no .env, no home state.
    assert not (checkout_with_demo / ".env").exists()
    assert not (checkout_with_demo / "data").exists()
    assert (demo_data / "demo.env").is_file()
    assert "The demo is running" in result.out


def test_secrets_written_into_demo_env_beforehand_are_kept_and_the_rest_added(
    run_cave, docker_works, demo_data
):
    # As the e2e job does, so that it can mask them before the demo starts.
    demo_data.mkdir(parents=True)
    given = {
        "CAVE_MQTT_PASSWORD": "given-mqtt-secret-for-tests",
        "CAVE_HA_OWNER_PASSWORD": "given-owner-secret-for-tests",
        "CAVE_FRITZ_PASSWORD": "given-fritz-secret-for-tests",
    }
    (demo_data / "demo.env").write_text("".join(f"{k}={v}\n" for k, v in given.items()))

    assert run_cave("demo").code == 0

    env = load_env(demo_data / "demo.env")
    assert {name: env[name] for name in given} == given
    assert env["CAVE_DATA"] == str(demo_data)
    assert env["CAVE_FRITZ_HOST"] == "http://127.0.0.1:8480"
    assert stat.S_IMODE((demo_data / "demo.env").stat().st_mode) == 0o600


def test_the_demo_keeps_its_secrets_in_its_own_file(run_cave, docker_works, demo_data):
    assert run_cave("demo").code == 0
    env_file = demo_data / "demo.env"
    first = load_env(env_file)

    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert first["CAVE_DATA"] == str(demo_data)
    assert first["CAVE_FRITZ_HOST"] == "http://127.0.0.1:8480"
    assert first["CAVE_FRITZ_USER"] == "cave"
    assert len(first["CAVE_FRITZ_PASSWORD"]) >= 20
    assert len(first["CAVE_HA_OWNER_PASSWORD"]) >= 20
    # A second start keeps them, and the broker's password file matches them.
    assert run_cave("demo").code == 0
    assert load_env(env_file) == first
    passwd = (demo_data / "mosquitto" / "passwd").read_text()
    assert passwd.startswith(first["CAVE_MQTT_USER"] + ":")


def test_the_demo_home_is_validated_and_stored_before_the_stack_starts(
    run_cave, fake_runner, docker_works, demo_data, checkout_with_demo
):
    assert run_cave("demo").code == 0

    demo_heating = (checkout_with_demo / "sim" / "demo" / "heating.yaml").read_bytes()
    applied = demo_data / "homeassistant" / "cave" / ".applied" / "heating.yaml"
    assert applied.read_bytes() == demo_heating
    assert (demo_data / "homeassistant" / "cave" / "heating.yaml").read_bytes() == demo_heating
    for name in (
        "heating",
        "wall",
        "neon",
        "month",
        "extras",
    ):  # declared in configuration.yaml: none may be missing
        assert (demo_data / "homeassistant" / "dashboards" / f"{name}.yaml").is_file(), name
    order = [call.args[6] for call in fake_runner.calls if call.args[:6] == COMPOSE]
    assert order.index("run") < order.index("up")  # validated before Home Assistant starts
    (validation,) = fake_runner.matching(*VALIDATE)
    assert "custom_components.cave_heating.validate" in validation.args


def test_the_demo_writes_an_invented_past_once_before_the_stack_starts(
    run_cave, docker_works, demo_data
):
    storage = demo_data / "homeassistant" / ".storage"
    assert run_cave("demo").code == 0
    book, runs = storage / "cave_heating.days", storage / "cave_laundry.runs"
    readings = storage / "cave_costs.readings"
    for store in (book, runs, readings):
        assert json.loads(store.read_text())["key"] == store.name
        assert store.stat().st_mode & 0o777 == 0o600
    # What the demo's Home Assistant made of them since stays.
    book.write_text('{"kept": true}')
    assert run_cave("demo").code == 0
    assert book.read_text() == '{"kept": true}'


def test_a_past_that_cannot_be_written_is_left_out_with_a_warning(
    run_cave, docker_works, demo_data
):
    # .storage belongs to Home Assistant's container; here a file stands in its way.
    assert run_cave("demo").code == 0
    storage = demo_data / "homeassistant" / ".storage"
    shutil.rmtree(storage)
    storage.write_text("")

    result = run_cave("demo")

    assert result.code == 0, result.err
    assert "invented past could not be written and is left out" in result.out + result.err
    assert "The demo is running" in result.out


def test_a_past_that_stops_halfway_leaves_nothing_and_is_written_next_time(
    run_cave, docker_works, demo_data, monkeypatch
):
    real = Path.write_bytes

    def full_disk(path, data):
        if "cave_heating.days" not in path.name:
            return real(path, data)
        real(path, data[: len(data) // 2])
        raise OSError(errno.ENOSPC, "No space left on device")

    storage = demo_data / "homeassistant" / ".storage"
    with monkeypatch.context() as patched:
        patched.setattr(Path, "write_bytes", full_disk)
        result = run_cave("demo")

    assert result.code == 0, result.err
    assert "left out" in result.out + result.err
    assert [path.name for path in storage.iterdir() if "cave_heating" in path.name] == []

    assert run_cave("demo").code == 0
    assert json.loads((storage / "cave_heating.days").read_text())["data"]["days"]


def test_the_demos_floor_plan_dashboard_has_a_file_before_the_stack_starts(
    run_cave, docker_works, demo_data
):
    assert run_cave("demo").code == 0

    file = demo_data / "homeassistant" / "dashboards" / "floor_plan.yaml"
    assert "This page is not made yet." in file.read_text()


def test_the_dashboard_is_generated_for_the_demo_home_in_the_demos_context(
    run_cave, fake_runner, docker_works, demo_data
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    (generate,) = fake_runner.matching(*GENERATE)
    assert generate.env["COMPOSE_PROJECT_NAME"] == "cave-demo"
    assert generate.env["CAVE_DATA"] == str(demo_data)  # the demo's /config, not the home's
    order = [call.args for call in fake_runner.calls]
    validate = next(i for i, args in enumerate(order) if args[: len(VALIDATE)] == VALIDATE)
    up = order.index(next(a for a in order if a[:7] == (*COMPOSE, "up")))
    generated = order.index(generate.args)
    assert validate < generated < up  # from the stored copy, before the start
    # With the directory of the lamps' automations, as `apply` gives it for the home.
    assert generate.args[-2:] == ("--automations", "/config/cave/.automations")
    # Nothing tells the visitor to run ./cave apply, which works on the home only.
    assert "cave apply" not in result.out + result.err


def test_a_dashboard_that_cannot_be_generated_stops_the_demo(run_cave, fake_runner, docker_works):
    fake_runner.on(list(GENERATE), rc=1, err="render_dashboard.py: cannot write the file\n")

    result = run_cave("demo")

    assert result.code == 1
    assert "cannot write the file" in result.err
    assert "generating the demo's dashboard failed" in result.err
    assert not fake_runner.ran(*COMPOSE, "up")


def test_an_invalid_demo_home_stops_before_anything_starts(
    run_cave, fake_runner, docker_works, demo_data
):
    fake_runner.on(list(VALIDATE), rc=1, err='Room "bathroom" (rooms[2]), field "x": bad.\n')

    result = run_cave("demo")

    assert result.code == 1
    assert 'Room "bathroom"' in result.err
    assert not fake_runner.ran(*COMPOSE, "up")
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "heating.yaml").exists()


def test_the_bootstrap_points_at_the_simulators(run_cave, fake_runner, docker_works, demo_data):
    assert run_cave("demo").code == 0

    (call,) = fake_runner.matching(*TOOL)
    settings = json.loads(call.input_text)
    env = load_env(demo_data / "demo.env")
    assert settings["fritz_host"] == "http://127.0.0.1:8480"
    assert settings["fritz_password"] == env["CAVE_FRITZ_PASSWORD"]
    assert settings["fritz_tools"] is False
    assert settings["switches"] == [
        {"entity_id": "input_boolean.demo_someone_home", "name": "Demo: someone is home"},
        {"entity_id": "input_boolean.demo_phone_home", "name": "Demo: the phone is home"},
        {
            "entity_id": "input_boolean.demo_phone_in_car",
            "name": "Demo: the phone is connected to the car",
        },
        {"entity_id": "input_boolean.demo_cooling_schedule", "name": "Demo: cooling schedule"},
        {"entity_id": "input_boolean.demo_quiet_hours", "name": "Demo: quiet hours"},
        # Off: guest mode on would count as somebody home.
        {"entity_id": "input_boolean.demo_guest_mode", "name": "Demo: guest mode", "off": True},
    ]
    # Home Assistant's local list and calendar, and the template helpers that stand in for a
    # camera and a TV; sim/demo's files name what they create.
    assert (settings["local_todo"], settings["local_calendar"]) == ("Demo shopping", "Demo home")
    assert [(t["type"], t["options"]["name"]) for t in settings["templates"]] == [
        ("event", "Demo camera motion"),
        ("switch", "Demo camera motion detection"),
        ("media_player", "Demo TV"),
    ]
    # The simulated Shelly of the garage door and the two plugs of the lamps, at the ports
    # compose.sim.yaml publishes.
    assert settings["shelly"] == [
        {"host": "127.0.0.1", "port": 8482},
        {"host": "127.0.0.1", "port": 8483},
        {"host": "127.0.0.1", "port": 8484},
    ]
    # The simulated PortaSplit, at the port compose.sim.yaml publishes, with its invented token
    # and key (sim/demo/home.yaml; tests/demo checks that the two agree).
    midea = settings["midea"]
    assert {key: midea[key] for key in ("device_id", "host", "port", "model", "subtype")} == {
        "device_id": 150673205697265,
        "host": "127.0.0.1",
        "port": 6444,
        "model": "00000Q16",
        "subtype": 44204,
    }
    assert len(midea["token"]) == 128
    assert len(midea["key"]) == 64
    assert settings["owner_password"] == env["CAVE_HA_OWNER_PASSWORD"]
    # The secrets travel on standard input only.
    for secret in (env["CAVE_HA_OWNER_PASSWORD"], env["CAVE_FRITZ_PASSWORD"]):
        assert all(secret not in arg for c in fake_runner.calls for arg in c.args)


def test_the_demo_refuses_while_the_homes_stack_runs(run_cave, fake_runner, demo_data):
    fake_runner.on(["docker", "ps"], out="3f2a9c1d\n")

    result = run_cave("demo")

    assert result.code == 1
    assert "./cave down" in result.err
    (call,) = fake_runner.calls
    assert "label=com.docker.compose.project=cave" in call.args
    assert not demo_data.exists()


@pytest.mark.parametrize(
    "where",
    ["the home's state", "inside the home's state", "the checkout holding the home's state"],
)
def test_the_demo_refuses_the_homes_state_directory(
    run_cave, fake_runner, ctx, checkout_with_demo, snapshot, where
):
    home = ctx.paths.data
    (home / "homeassistant" / "cave").mkdir(parents=True)
    (home / "homeassistant" / "cave" / "heating.yaml").write_text("the home's own description\n")
    target = {
        "the home's state": home,
        "inside the home's state": home / "demo",
        "the checkout holding the home's state": checkout_with_demo,
    }[where]
    before = snapshot(checkout_with_demo)

    result = run_cave("demo", "--data", str(target))

    assert result.code == 1
    assert "home's state directory" in result.err
    assert fake_runner.calls == []
    assert snapshot(checkout_with_demo) == before  # nothing was written anywhere


def test_the_demo_refuses_a_directory_that_is_not_a_demos(
    run_cave, fake_runner, tmp_path, snapshot
):
    other = tmp_path / "photos"
    other.mkdir()
    (other / "holiday.jpg").write_bytes(b"not really a photo")
    before = snapshot(other)

    result = run_cave("demo", "--data", str(other))

    assert result.code == 1
    assert "not a demo's state directory" in result.err
    assert fake_runner.calls == []
    assert snapshot(other) == before


def test_a_demo_whose_secrets_are_lost_is_not_started_with_new_ones(
    run_cave, fake_runner, docker_works, demo_data
):
    assert run_cave("demo").code == 0
    (demo_data / "demo.env").unlink()
    calls = len(fake_runner.calls)

    result = run_cave("demo")

    assert result.code == 1
    assert "secrets were lost" in result.err
    assert f"sudo rm -rf {demo_data}" in result.err
    assert len(fake_runner.calls) == calls
    assert not (demo_data / "demo.env").exists()


def test_demo_down_stops_the_demos_project(run_cave, fake_runner, docker_works, demo_data):
    assert run_cave("demo").code == 0
    fake_runner.on([*COMPOSE, "down"])

    assert run_cave("demo", "down").code == 0

    (call,) = fake_runner.matching(*COMPOSE, "down")
    assert call.env["COMPOSE_PROJECT_NAME"] == "cave-demo"


def test_demo_down_stops_the_demos_project_even_without_its_demo_env(
    run_cave, fake_runner, demo_data
):
    fake_runner.on([*COMPOSE, "down"])

    result = run_cave("demo", "down")

    assert result.code == 0
    assert "stopping project cave-demo anyway" in result.out
    (call,) = fake_runner.matching(*COMPOSE, "down")
    assert call.env["COMPOSE_PROJECT_NAME"] == "cave-demo"
    assert call.env["CAVE_FRITZ_PASSWORD"]  # compose.sim.yaml requires one, even to stop
    assert not demo_data.exists()  # nothing written


def test_another_state_directory_can_be_chosen(run_cave, fake_runner, docker_works, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    fake_runner.on(
        list(TOOL),
        side_effect=lambda call: _token(elsewhere),
    )

    assert run_cave("demo", "--data", str(elsewhere)).code == 0

    assert load_env(elsewhere / "demo.env")["CAVE_DATA"] == str(elsewhere.resolve())


def _token(data):
    token = data / "homeassistant" / ".cave" / "token"
    token.write_text("fake-token-for-tests\n")
    token.chmod(0o600)


# --- The demo's costs (concept section 15.10) ------------------------------------------------

GENERATE_WITH_COSTS = (*ONE_OFF, "/cave/tools/render_dashboard.py")


@pytest.fixture
def with_costs(checkout_with_demo, repo_root):
    shutil.copyfile(
        repo_root / "sim" / "demo" / "costs.yaml",
        checkout_with_demo / "sim" / "demo" / "costs.yaml",
    )
    return checkout_with_demo


def test_the_demo_costs_are_validated_against_its_heating_and_stored(
    run_cave, fake_runner, fake_ha, docker_works, demo_data, with_costs
):
    fake_ha.components.append("cave_costs")  # "Healthy" asks for it while costs are applied

    result = run_cave("demo")

    assert result.code == 0, result.err
    validations = fake_runner.matching(*VALIDATE)
    assert "custom_components.cave_heating.validate" in validations[0].args
    assert "custom_components.cave_costs.validate" in validations[1].args
    assert validations[1].args[-3] == "--heating"
    assert validations[1].args[-1] == "--no-cooling"  # this checkout has no demo cooling
    demo_costs = (with_costs / "sim" / "demo" / "costs.yaml").read_bytes()
    applied = demo_data / "homeassistant" / "cave" / ".applied" / "costs.yaml"
    assert applied.read_bytes() == demo_costs
    (generate,) = fake_runner.matching(*GENERATE_WITH_COSTS)
    assert generate.args[-4:-2] == ("--costs", "/config/cave/.applied/costs.yaml")
    order = [call.args for call in fake_runner.calls]
    up = order.index(next(a for a in order if a[:7] == (*COMPOSE, "up")))
    assert order.index(validations[1].args) < order.index(generate.args) < up


def test_invalid_demo_costs_stop_the_demo_before_it_starts(
    run_cave, fake_runner, docker_works, with_costs
):
    fake_runner.on(
        [*VALIDATE],
        sequence=[(0, "", ""), (1, "", 'Radiator "bad", field "room": nope.\n')],
    )

    result = run_cave("demo")

    assert result.code == 1
    assert 'Radiator "bad", field "room": nope.' in result.err
    assert not fake_runner.ran(*COMPOSE, "up")


@pytest.fixture
def checkout_with_garage(checkout_with_demo, repo_root):
    target = checkout_with_demo / "sim" / "demo" / "garage.yaml"
    shutil.copyfile(repo_root / "sim" / "demo" / "garage.yaml", target)
    return checkout_with_demo


def test_the_demos_garage_door_is_validated_stored_and_on_the_dashboard(
    run_cave, fake_runner, fake_ha, docker_works, demo_data, checkout_with_garage
):
    fake_ha.components.append("cave_garage")  # "Healthy" asks for it once a door is applied
    result = run_cave("demo")

    assert result.code == 0, result.err
    demo_garage = (checkout_with_garage / "sim" / "demo" / "garage.yaml").read_bytes()
    applied = demo_data / "homeassistant" / "cave" / ".applied" / "garage.yaml"
    assert applied.read_bytes() == demo_garage
    assert (demo_data / "homeassistant" / "cave" / "garage.yaml").read_bytes() == demo_garage
    validations = fake_runner.matching(*VALIDATE)
    assert [
        next(arg for arg in call.args if arg.startswith("custom_components."))
        for call in validations
    ] == ["custom_components.cave_heating.validate", "custom_components.cave_garage.validate"]
    (generate,) = fake_runner.matching(*GENERATE)
    assert generate.args[-4:-2] == ("--garage", "/config/cave/.applied/garage.yaml")


def test_an_invalid_demo_garage_door_stops_before_anything_starts(
    run_cave, fake_runner, docker_works, demo_data, checkout_with_garage
):
    fake_runner.on(
        list(VALIDATE),
        sequence=[(0, "valid\n", ""), (1, "", 'Field "relay": bad.\n')],
    )

    result = run_cave("demo")

    assert result.code == 1
    assert 'Field "relay": bad.' in result.err
    assert not fake_runner.ran(*COMPOSE, "up")
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "garage.yaml").exists()


# --- The demo's cooling (concept section 14.5) -----------------------------------------------


@pytest.fixture
def checkout_with_cooling(checkout_with_demo, repo_root):
    target = checkout_with_demo / "sim" / "demo" / "cooling.yaml"
    shutil.copyfile(repo_root / "sim" / "demo" / "cooling.yaml", target)
    return checkout_with_demo


def test_the_demo_costs_are_validated_against_the_demos_cooling(
    run_cave, fake_runner, fake_ha, docker_works, demo_data, with_costs, repo_root
):
    shutil.copyfile(
        repo_root / "sim" / "demo" / "cooling.yaml",
        with_costs / "sim" / "demo" / "cooling.yaml",
    )
    fake_ha.components += ["cave_costs", "cave_cooling"]
    staged: list[str] = []

    def read_cooling(call):
        if "custom_components.cave_costs.validate" in call.args:
            name = call.args[call.args.index("--cooling") + 1]
            staged.append(
                (demo_data / "homeassistant" / Path(name).relative_to("/config")).read_text()
            )

    fake_runner.on(
        list(VALIDATE), out="cave/.validating.yaml is valid: 3 rooms\n", side_effect=read_cooling
    )

    result = run_cave("demo")

    assert result.code == 0, result.err
    assert staged == [(with_costs / "sim" / "demo" / "cooling.yaml").read_text()]


def test_the_demos_cooling_is_validated_against_its_heating_stored_and_on_the_dashboard(
    run_cave, fake_runner, fake_ha, docker_works, demo_data, checkout_with_cooling
):
    fake_ha.components.append("cave_cooling")  # "Healthy" asks for it once cooling is applied
    result = run_cave("demo")

    assert result.code == 0, result.err
    demo_cooling = (checkout_with_cooling / "sim" / "demo" / "cooling.yaml").read_bytes()
    applied = demo_data / "homeassistant" / "cave" / ".applied" / "cooling.yaml"
    assert applied.read_bytes() == demo_cooling
    assert (demo_data / "homeassistant" / "cave" / "cooling.yaml").read_bytes() == demo_cooling
    validations = fake_runner.matching(*VALIDATE)
    assert [
        next(arg for arg in call.args if arg.startswith("custom_components."))
        for call in validations
    ] == ["custom_components.cave_heating.validate", "custom_components.cave_cooling.validate"]
    assert validations[1].args[-2] == "--heating"
    (generate,) = fake_runner.matching(*GENERATE)
    assert generate.args[-4:-2] == ("--cooling", "/config/cave/.applied/cooling.yaml")
    order = [call.args for call in fake_runner.calls]
    up = order.index(next(a for a in order if a[:7] == (*COMPOSE, "up")))
    assert order.index(validations[1].args) < order.index(generate.args) < up


def test_an_invalid_demo_cooling_stops_before_anything_starts(
    run_cave, fake_runner, docker_works, demo_data, checkout_with_cooling
):
    fake_runner.on(
        list(VALIDATE),
        sequence=[(0, "valid\n", ""), (1, "", 'Room "bedroom" (rooms[0]), field "unit": bad.\n')],
    )

    result = run_cave("demo")

    assert result.code == 1
    assert 'field "unit": bad.' in result.err
    assert not fake_runner.ran(*COMPOSE, "up")
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "cooling.yaml").exists()


# --- The demo's lamps (concept section 18.4) --------------------------------------------------


@pytest.fixture
def checkout_with_lamps(checkout_with_demo, repo_root):
    target = checkout_with_demo / "sim" / "demo" / "lamps.yaml"
    shutil.copyfile(repo_root / "sim" / "demo" / "lamps.yaml", target)
    return checkout_with_demo


def test_the_demos_lamps_are_validated_against_its_heating_stored_and_generated(
    run_cave, fake_runner, demo_data, docker_works, checkout_with_lamps
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    demo_lamps = (checkout_with_lamps / "sim" / "demo" / "lamps.yaml").read_bytes()
    applied = demo_data / "homeassistant" / "cave" / ".applied" / "lamps.yaml"
    assert applied.read_bytes() == demo_lamps
    assert (demo_data / "homeassistant" / "cave" / "lamps.yaml").read_bytes() == demo_lamps
    validations = fake_runner.matching(*VALIDATE)
    lamps = next(call for call in validations if "/cave/tools/lamps.py" in call.args)
    assert lamps.args[-3] == "--heating"
    assert lamps.args[-1] == "--no-laundry"
    (generate,) = fake_runner.matching(*GENERATE)
    assert generate.args[-4:] == (
        "--lamps",
        "/config/cave/.applied/lamps.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    order = [call.args for call in fake_runner.calls]
    up = order.index(next(a for a in order if a[:7] == (*COMPOSE, "up")))
    assert order.index(lamps.args) < order.index(generate.args) < up


def test_invalid_demo_lamps_stop_before_anything_starts(
    run_cave, fake_runner, docker_works, demo_data, checkout_with_lamps
):
    fake_runner.on(
        list(VALIDATE),
        sequence=[(0, "valid\n", ""), (1, "", 'Lamp "x" (lamps[0]), field "room": bad.\n')],
    )

    result = run_cave("demo")

    assert result.code == 1
    assert 'Lamp "x" (lamps[0]), field "room": bad.' in result.err
    assert not fake_runner.ran(*COMPOSE, "up")
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "lamps.yaml").exists()


def test_a_checkout_without_demo_lamps_gives_a_demo_without_them(
    run_cave, fake_runner, demo_data, docker_works
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "lamps.yaml").exists()
    (generate,) = fake_runner.matching(*GENERATE)
    assert "--lamps" not in generate.args


def test_the_demos_lamps_are_validated_against_its_garage_door(
    run_cave, fake_runner, fake_ha, demo_data, docker_works, checkout_with_lamps, repo_root
):
    shutil.copyfile(
        repo_root / "sim" / "demo" / "garage.yaml",
        checkout_with_lamps / "sim" / "demo" / "garage.yaml",
    )
    fake_ha.components.append("cave_garage")
    staged: list[str] = []

    def read_garage(call):
        if "/cave/tools/lamps.py" in call.args:
            name = call.args[call.args.index("--garage") + 1]
            staged.append(
                (demo_data / "homeassistant" / Path(name).relative_to("/config")).read_text()
            )

    fake_runner.on(list(VALIDATE), out="cave/.validating.yaml is valid\n", side_effect=read_garage)

    result = run_cave("demo")

    assert result.code == 0, result.err
    assert staged == [(checkout_with_lamps / "sim" / "demo" / "garage.yaml").read_text()]


# --- The demo's laundry (concept section 17.4) -------------------------------------------------


@pytest.fixture
def checkout_with_laundry(checkout_with_demo, repo_root):
    target = checkout_with_demo / "sim" / "demo" / "laundry.yaml"
    shutil.copyfile(repo_root / "sim" / "demo" / "laundry.yaml", target)
    return checkout_with_demo


def test_the_demos_laundry_is_validated_stored_and_generated(
    run_cave, fake_runner, fake_ha, demo_data, docker_works, checkout_with_laundry
):
    fake_ha.components.append("cave_laundry")

    result = run_cave("demo")

    assert result.code == 0, result.err
    demo_laundry = (checkout_with_laundry / "sim" / "demo" / "laundry.yaml").read_bytes()
    applied = demo_data / "homeassistant" / "cave" / ".applied" / "laundry.yaml"
    assert applied.read_bytes() == demo_laundry
    assert (demo_data / "homeassistant" / "cave" / "laundry.yaml").read_bytes() == demo_laundry
    validations = fake_runner.matching(*VALIDATE)
    laundry = next(
        call for call in validations if "custom_components.cave_laundry.validate" in call.args
    )
    (generate,) = fake_runner.matching(*GENERATE)
    assert generate.args[-4:] == (
        "--laundry",
        "/config/cave/.applied/laundry.yaml",
        "--automations",
        "/config/cave/.automations",
    )
    order = [call.args for call in fake_runner.calls]
    up = order.index(next(a for a in order if a[:7] == (*COMPOSE, "up")))
    assert order.index(laundry.args) < order.index(generate.args) < up


def test_an_invalid_demo_laundry_stops_before_anything_starts(
    run_cave, fake_runner, docker_works, demo_data, checkout_with_laundry
):
    fake_runner.on(
        list(VALIDATE),
        sequence=[(0, "valid\n", ""), (1, "", 'Field "machines[0].max_power": bad.\n')],
    )

    result = run_cave("demo")

    assert result.code == 1
    assert 'Field "machines[0].max_power": bad.' in result.err
    assert not fake_runner.ran(*COMPOSE, "up")
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "laundry.yaml").exists()


def test_a_checkout_without_demo_laundry_gives_a_demo_without_it(
    run_cave, fake_runner, demo_data, docker_works
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    assert not (demo_data / "homeassistant" / "cave" / ".applied" / "laundry.yaml").exists()
    (generate,) = fake_runner.matching(*GENERATE)
    assert "--laundry" not in generate.args


def test_the_demo_has_a_login_for_every_client_and_the_simulator_too(
    run_cave, docker_works, demo_data
):
    assert run_cave("demo").code == 0

    env = load_env(demo_data / "demo.env")
    passwd = demo_data / "mosquitto" / "passwd"
    text = passwd.read_text()
    assert [line.partition(":")[0] for line in text.splitlines()] == [
        env["CAVE_MQTT_USER"],
        "zigbee2mqtt",
        "wmbusmeters",
        "healthcheck",
        "simulator",
    ]
    assert all(
        accepts(text, user, password) for user, password in logins.resolve(env, logins.DEMO_LOGINS)
    )
    assert len(env["CAVE_MQTT_SIM_PASSWORD"]) >= 24
    # A second start changes neither the secrets nor the file.
    assert run_cave("demo").code == 0
    assert load_env(demo_data / "demo.env") == env
    assert passwd.read_text() == text


def test_a_demo_from_before_the_logins_gets_them_when_it_can_be_written(
    run_cave, docker_works, demo_data
):
    assert run_cave("demo").code == 0
    env = load_env(demo_data / "demo.env")
    passwd = demo_data / "mosquitto" / "passwd"
    old_line = password_line(env["CAVE_MQTT_USER"], env["CAVE_MQTT_PASSWORD"])
    passwd.write_text(old_line)
    (demo_data / ".cave" / "mqtt-credentials").unlink()

    assert run_cave("demo").code == 0

    assert passwd.read_text().startswith(old_line)
    assert "simulator:" in passwd.read_text()


# -------------------------------------------------------------------- a made-up optional row
@pytest.fixture
def demo_pump(pump, checkout_with_demo, fake_ha):
    """The pump (``conftest.Pump``, a row added to the table of optional integrations) with a
    demo file of its own in the checkout; the demo waits for its integration to be set up."""
    (checkout_with_demo / "sim" / "demo" / "pump.yaml").write_text(pump.TEXT)
    fake_ha.components.append("cave_pump")
    return pump


def test_demo_validates_and_stores_the_demo_file_of_a_made_up_row(
    demo_pump, run_cave, docker_works, demo_data
):
    result = run_cave("demo")

    assert result.code == 0, result.err
    assert "Validating sim/demo/pump.yaml and storing it as the demo's applied copy ..." in (
        result.out
    )
    assert (demo_data / "homeassistant/cave/pump.yaml").read_text() == demo_pump.TEXT
    assert (demo_data / "homeassistant/cave/.applied/pump.yaml").read_text() == demo_pump.TEXT
    assert demo_pump.asked == [("validate", ("sim/demo/pump.yaml", demo_pump.TEXT, "garage"))]


def test_demo_stops_at_a_file_of_a_made_up_row_that_its_validator_refuses(
    demo_pump, run_cave, docker_works, demo_data, fake_runner
):
    demo_pump.accepts = False

    result = run_cave("demo")

    assert result.code == 1
    assert demo_pump.BAD in result.err
    assert not (demo_data / "homeassistant/cave/.applied/pump.yaml").exists()
    assert not fake_runner.matching(*COMPOSE, "up")  # nothing was started


def test_demo_without_the_file_of_a_made_up_row_validates_nothing_of_it(
    demo_pump, run_cave, docker_works, checkout_with_demo
):
    (checkout_with_demo / "sim" / "demo" / "pump.yaml").unlink()

    assert run_cave("demo").code == 0
    assert demo_pump.asked == []
