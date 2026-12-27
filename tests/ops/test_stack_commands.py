"""``up``, ``down``, ``restart``, ``ps``, ``logs``, ``check`` and ``version``, with Docker faked."""

from __future__ import annotations

import json
import os

import pytest

SERVICES = "homeassistant\nmosquitto\n"


def ps_json(**states: tuple[str, str]) -> str:
    """Output of ``docker compose ps --format json``, from {service: (state, health)}."""
    return "\n".join(
        json.dumps({"Service": name, "State": state, "Health": health})
        for name, (state, health) in states.items()
    )


HEALTHY = ps_json(homeassistant=("running", "healthy"), mosquitto=("running", "healthy"))


@pytest.fixture
def initialised(run_cave):
    assert run_cave("init").code == 0


@pytest.fixture
def stack_healthy(fake_runner):
    fake_runner.on(["docker", "compose", "up"])
    fake_runner.on(["docker", "compose", "config", "--services"], out=SERVICES)
    fake_runner.on(["docker", "compose", "ps"], out=HEALTHY)


@pytest.mark.parametrize("command", ["up", "down", "restart", "ps", "logs", "check"])
def test_compose_commands_need_init_first(run_cave, fake_runner, command):
    result = run_cave(command)

    assert result.code == 1
    assert "./cave init" in result.err
    assert fake_runner.calls == []


def test_up_recreates_the_containers_and_waits_until_healthy(
    initialised, run_cave, fake_runner, stack_healthy, checkout
):
    result = run_cave("up")

    assert result.code == 0, result.err
    (up,) = fake_runner.matching("docker", "compose", "up")
    assert up.args == ("docker", "compose", "up", "--detach", "--force-recreate")
    assert up.cwd == checkout
    assert not up.capture  # progress is shown to the user
    assert "healthy" in result.out


def test_up_waits_through_a_start_and_reports_when_it_became_healthy(
    initialised, run_cave, fake_runner, clock
):
    fake_runner.on(["docker", "compose", "up"])
    fake_runner.on(["docker", "compose", "config", "--services"], out=SERVICES)
    starting = ps_json(homeassistant=("running", "starting"), mosquitto=("running", "healthy"))
    fake_runner.on(
        ["docker", "compose", "ps"],
        sequence=[(0, starting, ""), (0, starting, ""), (0, HEALTHY, "")],
    )

    result = run_cave("up")

    assert result.code == 0
    assert len(clock.sleeps) == 2


def test_up_fails_and_says_what_is_wrong_when_a_service_never_becomes_healthy(
    initialised, run_cave, fake_runner, clock
):
    fake_runner.on(["docker", "compose", "up"])
    fake_runner.on(["docker", "compose", "config", "--services"], out=SERVICES)
    unhealthy = ps_json(homeassistant=("running", "unhealthy"), mosquitto=("running", "healthy"))
    fake_runner.on(["docker", "compose", "ps"], out=unhealthy)

    result = run_cave("up", "--timeout", "30")

    assert result.code == 1
    assert "homeassistant: health check unhealthy" in result.out
    assert clock.now >= 30


def test_up_stops_at_once_when_compose_fails(initialised, run_cave, fake_runner):
    fake_runner.on(["docker", "compose", "config", "--services"], out=SERVICES)
    fake_runner.on(["docker", "compose", "up"], rc=1)

    result = run_cave("up")

    assert result.code == 1
    assert not fake_runner.ran("docker", "compose", "ps")


WITH_RADIO = SERVICES + "wmbusmeters\n"
UP = ("docker", "compose", "up", "--detach", "--force-recreate")


@pytest.mark.parametrize("options", [[], ["--no-wait"]])
def test_up_starts_a_service_the_heating_does_not_need_last_and_by_itself(
    initialised, run_cave, fake_runner, clock, options
):
    fake_runner.on(["docker", "compose", "config", "--services"], out=WITH_RADIO)
    fake_runner.on([*UP, "--no-deps", "wmbusmeters"], rc=1)
    fake_runner.on([*UP, "homeassistant", "mosquitto"])
    fake_runner.on(["docker", "compose", "ps"], out=HEALTHY)

    result = run_cave("up", *options)

    assert result.code == 1, "the stack is not whole"
    assert "wmbusmeters did not start" in result.err
    ups = [call.args[5:] for call in fake_runner.calls if call.args[:5] == UP]
    assert ups == [("homeassistant", "mosquitto"), ("--no-deps", "wmbusmeters")]
    assert clock.sleeps == [], "waiting does not start it"


def test_up_without_waiting(initialised, run_cave, fake_runner):
    fake_runner.on(["docker", "compose", "config", "--services"], out=SERVICES)
    fake_runner.on(["docker", "compose", "up"])

    result = run_cave("up", "--no-wait")

    assert result.code == 0
    assert not fake_runner.ran("docker", "compose", "ps")


def test_down(initialised, run_cave, fake_runner):
    fake_runner.on(["docker", "compose", "down"])

    assert run_cave("down").code == 0
    assert fake_runner.ran("docker", "compose", "down")


def test_down_records_the_stop_and_up_removes_the_record(
    initialised, run_cave, fake_runner, stack_healthy, ctx
):
    fake_runner.on(["docker", "compose", "down"])

    assert run_cave("down").code == 0
    assert "`./cave down` stopped it" in ctx.paths.stopped_record.read_text()
    assert run_cave("up").code == 0
    assert not ctx.paths.stopped_record.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes any directory")
def test_down_stops_the_stack_even_when_the_record_cannot_be_written(
    initialised, run_cave, fake_runner, ctx
):
    fake_runner.on(["docker", "compose", "down"])
    cave_dir = ctx.paths.stopped_record.parent
    cave_dir.chmod(0o555)
    try:
        result = run_cave("down")
    finally:
        cave_dir.chmod(0o755)

    assert result.code == 0
    assert fake_runner.ran("docker", "compose", "down")
    assert "Could not record that the stack is stopped on purpose" in result.err


def test_restart_names_the_services_and_waits(initialised, run_cave, fake_runner, stack_healthy):
    fake_runner.on(["docker", "compose", "restart"])

    result = run_cave("restart", "homeassistant")

    assert result.code == 0
    assert fake_runner.matching("docker", "compose", "restart")[0].args[-1] == "homeassistant"
    assert "healthy" in result.out


def test_ps_and_its_exit_status(initialised, run_cave, fake_runner):
    fake_runner.on(["docker", "compose", "ps"], rc=3)

    assert run_cave("ps").code == 3


def test_logs_options_are_passed_to_compose(initialised, run_cave, fake_runner):
    fake_runner.on(["docker", "compose", "logs"])

    run_cave("logs", "-f", "--tail", "50", "--since", "10m", "homeassistant")

    (call,) = fake_runner.matching("docker", "compose", "logs")
    assert call.args == (
        "docker",
        "compose",
        "logs",
        "--tail",
        "50",
        "--follow",
        "--since",
        "10m",
        "homeassistant",
    )


def test_check_validates_compose_and_the_home_assistant_configuration_in_the_image(
    initialised, run_cave, fake_runner
):
    fake_runner.on(["docker", "compose", "config"])
    fake_runner.on(["docker", "compose", "run"], out="Testing configuration at /config\n")

    result = run_cave("check")

    assert result.code == 0, result.err
    (run,) = fake_runner.matching("docker", "compose", "run")
    assert "--no-deps" in run.args
    assert run.args[-9:] == (
        "--entrypoint",
        "python3",
        "homeassistant",
        "-m",
        "homeassistant",
        "--script",
        "check_config",
        "--config",
        "/config",
    )
    assert fake_runner.matching("docker", "compose", "config")[0].args[-1] == "--quiet"


def test_check_fails_when_the_home_assistant_configuration_is_invalid(
    initialised, run_cave, fake_runner
):
    fake_runner.on(["docker", "compose", "config"])
    fake_runner.on(
        ["docker", "compose", "run"], rc=1, out="Invalid config for 'recorder': bad value\n"
    )

    result = run_cave("check")

    assert result.code == 1
    assert "Invalid config for 'recorder'" in result.err


def test_check_fails_when_the_compose_file_is_invalid_but_still_checks_the_rest(
    initialised, run_cave, fake_runner
):
    fake_runner.on(["docker", "compose", "config"], rc=1, err="services.x must be a mapping\n")
    fake_runner.on(["docker", "compose", "run"])

    result = run_cave("check")

    assert result.code == 1
    assert "services.x must be a mapping" in result.err
    assert fake_runner.ran("docker", "compose", "run")


def test_version_prints_the_release_and_images(checkout, run_cave, fake_runner):
    # A Compose file of the test's own: the versions in the real one change with every update.
    (checkout / "compose.yaml").write_text(
        "services:\n"
        "  homeassistant:\n"
        "    image: ghcr.io/home-assistant/home-assistant:2026.10.4\n"
        "  mosquitto:\n"
        "    image: eclipse-mosquitto:2.0.22@sha256:81a6193ae693\n",
        encoding="utf-8",
    )
    fake_runner.on(["git", "describe"], out="v2026.11.15.1\n")

    result = run_cave("version")

    assert result.code == 0
    assert result.out.splitlines() == [
        "release: v2026.11.15.1",
        "image:   ghcr.io/home-assistant/home-assistant:2026.10.4",
        "image:   eclipse-mosquitto:2.0.22",
    ]


def _image_names(output: str) -> list[str]:
    """The images that ``version`` printed, without their tags."""
    lines = [line for line in output.splitlines() if line.startswith("image:")]
    return [line.removeprefix("image:").strip().rpartition(":")[0] for line in lines]


def test_version_lists_the_image_of_every_service_in_the_real_compose_file(run_cave, fake_runner):
    fake_runner.on(["git", "describe"], out="v2026.11.15.1\n")

    result = run_cave("version")

    assert result.code == 0
    assert _image_names(result.out) == [
        "ghcr.io/home-assistant/home-assistant",
        "eclipse-mosquitto",
        "ghcr.io/koenkk/zigbee2mqtt",
        "wmbusmeters/wmbusmeters",
    ]


def test_version_outside_a_checkout_still_prints_images(run_cave, fake_runner):
    fake_runner.on(["git", "describe"], rc=128, err="fatal: not a repository\n")

    result = run_cave("version")

    assert result.code == 0
    assert "release: unknown" in result.out
    assert len(_image_names(result.out)) == 4


def _home_assistant_login_named(checkout, ctx, name):
    env_file = checkout / ".env"
    text = env_file.read_text()
    assert "\nCAVE_MQTT_USER=cave\n" in text
    env_file.write_text(text.replace("\nCAVE_MQTT_USER=cave\n", f"\nCAVE_MQTT_USER={name}\n"))
    ctx.env["CAVE_MQTT_USER"] = name


def test_up_refuses_a_home_assistant_login_the_access_control_list_does_not_name(
    initialised, run_cave, fake_runner, stack_healthy, checkout, ctx
):
    """Work package 62: mosquitto/acl gives Home Assistant's topics to `cave`; with another name
    the stack would start and Home Assistant would get nothing from the broker."""
    _home_assistant_login_named(checkout, ctx, "home")

    result = run_cave("up")

    assert result.code == 1
    assert "Not started: CAVE_MQTT_USER is home" in result.err
    assert "CAVE_MQTT_USER=cave" in result.err
    assert not fake_runner.ran("docker", "compose", "up")


def test_check_fails_for_a_home_assistant_login_the_list_does_not_name(
    initialised, run_cave, fake_runner, checkout, ctx
):
    fake_runner.on(["docker", "compose", "config"])
    fake_runner.on(["docker", "compose", "run"])
    assert run_cave("check").code == 0
    _home_assistant_login_named(checkout, ctx, "home")

    result = run_cave("check")

    assert result.code == 1
    assert "CAVE_MQTT_USER is home" in result.err


@pytest.mark.parametrize(
    ("value", "mentioned"),
    [("disabled", True), ("nein", True), ("", False), ("0", False), (" Off ", False)],
)
def test_check_says_when_the_word_for_automatic_updates_is_not_understood(
    initialised, run_cave, fake_runner, ctx, value, mentioned
):
    fake_runner.on(["docker", "compose", "config"])
    fake_runner.on(["docker", "compose", "run"])
    ctx.env["CAVE_AUTO_UPDATE"] = value

    result = run_cave("check")

    assert result.code == 0, result.err
    assert (f"CAVE_AUTO_UPDATE={value!r} is not understood" in result.err) is mentioned
