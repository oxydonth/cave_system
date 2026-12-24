"""``cave init``: creates everything, generates secrets, and changes nothing the second time."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import stat
import time

import yaml

from cave_ops.envfile import HEADER, NAMES, VARIABLES, load_env, render


def test_creates_state_secrets_and_env(run_cave, fake_runner, checkout):
    result = run_cave("init")

    assert result.code == 0, result.err
    data = checkout / "data"
    ha = data / "homeassistant"
    for relative in (
        "secrets.yaml",
        "automations.yaml",
        "scripts.yaml",
        "scenes.yaml",
        "cave/heating.yaml",
        "cave/.applied/heating.yaml",
        "dashboards/heating.yaml",
        "dashboards/wall.yaml",
        "dashboards/floor_plan.yaml",
        "dashboards/neon.yaml",
        "dashboards/month.yaml",
        "dashboards/extras.yaml",
        ".cave",
    ):
        assert (ha / relative).exists(), relative
    assert (data / "zigbee2mqtt" / "configuration.yaml").is_file()
    assert (data / "mosquitto" / "passwd").is_file()
    assert (data / ".cave").is_dir()
    # init is pure file work: it must not need Docker.
    assert fake_runner.calls == []


def test_the_floor_plans_entry_says_what_is_missing_on_a_fresh_install(run_cave, checkout):
    run_cave("init")

    file = checkout / "data/homeassistant/dashboards/floor_plan.yaml"
    (card,) = yaml.safe_load(file.read_text())["views"][0]["cards"]
    assert card["type"] == "markdown"
    assert "`cave/plan.yaml`" in card["content"]
    assert "`./cave apply`" in card["content"]


def test_env_has_every_variable_with_mode_0600_and_generated_secrets(run_cave, checkout):
    run_cave("init")

    env_file = checkout / ".env"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    values = load_env(env_file)
    assert set(values) == set(NAMES)
    assert values["CAVE_DATA"] == str(checkout / "data")
    for name in ("CAVE_MQTT_PASSWORD", "CAVE_HA_OWNER_PASSWORD", "CAVE_Z2M_FRONTEND_TOKEN"):
        assert re.fullmatch(r"[A-Za-z0-9]{32}", values[name]), name
    assert len({values[n] for n in ("CAVE_MQTT_PASSWORD", "CAVE_HA_OWNER_PASSWORD")}) == 2
    assert values["TZ"] == "Europe/Berlin"
    assert values["CAVE_AUTO_UPDATE"] == "1"
    assert values["CAVE_BACKUP_DIR"] == "/var/backups/cave"
    assert values["CAVE_BACKUP_KEEP"] == "14"


def test_private_files_are_not_readable_by_others(run_cave, checkout):
    run_cave("init")

    private = [
        checkout / ".env",
        checkout / "data/homeassistant/secrets.yaml",
        checkout / "data/mosquitto/passwd",
    ]
    for path in private:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path
    assert stat.S_IMODE((checkout / "data/homeassistant/.cave").stat().st_mode) == 0o700


def test_starter_is_stored_as_edited_and_applied_copy(run_cave, checkout):
    run_cave("init")

    starter = (checkout / "homeassistant/heating.example.yaml").read_bytes()
    ha = checkout / "data/homeassistant"
    assert (ha / "cave/heating.yaml").read_bytes() == starter
    assert (ha / "cave/.applied/heating.yaml").read_bytes() == starter


def test_broker_password_file_matches_the_generated_passwords(run_cave, checkout):
    run_cave("init")

    values = load_env(checkout / ".env")
    lines = (checkout / "data/mosquitto/passwd").read_text().splitlines()
    assert [line.partition(":")[0] for line in lines] == [
        values["CAVE_MQTT_USER"],
        "zigbee2mqtt",
        "wmbusmeters",
        "healthcheck",
    ]
    for line, variable in zip(
        lines,
        (
            "CAVE_MQTT_PASSWORD",
            "CAVE_MQTT_Z2M_PASSWORD",
            "CAVE_MQTT_WMBUS_PASSWORD",
            "CAVE_MQTT_HEALTH_PASSWORD",
        ),
        strict=True,
    ):
        _, _, rest = line.partition(":")
        _, version, iterations, salt_b64, hash_b64 = rest.split("$")
        assert (version, iterations) == ("7", "101")
        expected = hashlib.pbkdf2_hmac(
            "sha512", values[variable].encode(), base64.b64decode(salt_b64), 101
        )
        assert base64.b64decode(hash_b64) == expected
    passwords = [
        values[name] for name in values if name.startswith("CAVE_MQTT_") and "PASS" in name
    ]
    assert len(set(passwords)) == 4  # one password for each login


def test_second_run_changes_nothing_including_modification_times(run_cave, checkout, snapshot):
    run_cave("init")
    before = snapshot(checkout)
    time.sleep(0.05)  # a rewrite would now get a different modification time

    second = run_cave("init")

    assert second.code == 0
    assert "Nothing to do" in second.out
    assert snapshot(checkout) == before


def test_existing_values_and_files_are_kept(run_cave, checkout):
    run_cave("init")
    env_file = checkout / ".env"
    env_file.write_text(
        env_file.read_text().replace("TZ=Europe/Berlin", "TZ=Europe/London"), encoding="utf-8"
    )
    edited = checkout / "data/homeassistant/cave/heating.yaml"
    edited.write_text("version: 1\nrooms: []\n# my own edit\n", encoding="utf-8")

    run_cave("init")

    assert load_env(env_file)["TZ"] == "Europe/London"
    assert "# my own edit" in edited.read_text()


def test_missing_variable_is_appended_without_touching_the_rest(run_cave, checkout):
    run_cave("init")
    env_file = checkout / ".env"
    before = load_env(env_file)
    lines = [
        line
        for line in env_file.read_text().splitlines()
        if not line.startswith("CAVE_BACKUP_KEEP=")
    ]
    env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    result = run_cave("init")

    assert load_env(env_file) == before
    assert "CAVE_BACKUP_KEEP" in result.out
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600


def test_the_weather_location_is_written_empty_with_its_documentation(run_cave, checkout):
    """Empty means no Met.no entry, so nothing is sent (concept section 5.7)."""
    run_cave("init")

    text = (checkout / ".env").read_text()
    assert load_env(checkout / ".env")["CAVE_WEATHER_LOCATION"] == ""
    assert "\nCAVE_WEATHER_LOCATION=\n" in text
    assert "# 52.52,13.40,34. `./cave bootstrap` rounds it to two decimals" in text


def test_an_env_from_before_the_weather_gets_it_empty_and_keeps_everything_else(run_cave, checkout):
    run_cave("init")
    env_file = checkout / ".env"
    before = load_env(env_file)
    older = [variable for variable in VARIABLES if variable.name != "CAVE_WEATHER_LOCATION"]
    env_file.write_text(HEADER + "\n" + render(before, older), encoding="utf-8")
    env_file.chmod(0o600)
    assert "CAVE_WEATHER_LOCATION" not in env_file.read_text()

    result = run_cave("init")

    assert result.code == 0, result.err
    assert "set CAVE_WEATHER_LOCATION" in result.out
    assert load_env(env_file) == before
    assert env_file.read_text().endswith("\nCAVE_WEATHER_LOCATION=\n")

    # A location the owner sets is the owner's: init keeps it.
    env_file.write_text(
        env_file.read_text().replace(
            "CAVE_WEATHER_LOCATION=\n", "CAVE_WEATHER_LOCATION=52.52,13.40,34\n"
        ),
        encoding="utf-8",
    )
    again = run_cave("init")
    assert "Nothing to do" in again.out
    assert load_env(env_file)["CAVE_WEATHER_LOCATION"] == "52.52,13.40,34"


def test_data_directory_from_option(run_cave, checkout, tmp_path):
    chosen = tmp_path / "elsewhere"

    run_cave("init", "--data", str(chosen))

    assert load_env(checkout / ".env")["CAVE_DATA"] == str(chosen.resolve())
    assert (chosen / "homeassistant" / "secrets.yaml").is_file()
    assert not (checkout / "data").exists()


def test_incomplete_checkout_is_reported_before_anything_is_written(run_cave, checkout):
    (checkout / "zigbee2mqtt/configuration.template.yaml").unlink()

    result = run_cave("init")

    assert result.code == 1
    assert "configuration.template.yaml" in result.err
    assert not (checkout / ".env").exists()


def test_unwritable_state_directory_gives_advice(run_cave, checkout):
    blocker = checkout / "blocked"
    blocker.write_text("a file where a directory is needed")

    result = run_cave("init", "--data", str(blocker / "state"))

    assert result.code == 1
    assert "provision-host.sh" in result.err
    assert "Traceback" not in result.err
    # A failed init must not leave a .env that names a directory that cannot exist.
    assert not (checkout / ".env").exists()


def test_init_does_not_depend_on_the_validator(run_cave, fake_runner):
    """The starter is stored as the applied copy directly: no container, no validator."""
    run_cave("init")

    assert not fake_runner.ran("docker")


def test_a_new_state_is_recorded_as_not_started_yet_and_an_existing_one_is_not(run_cave, checkout):
    """Before the first `./cave up` a stack that does not run is not something `cave watch`
    reports. A state that exists may be running: init never marks that one as stopped."""
    assert run_cave("init").code == 0
    record = checkout / "data" / ".cave" / "stopped.json"
    assert "`./cave init` created the state" in json.loads(record.read_text())["what"]

    record.unlink()
    assert run_cave("init").code == 0

    assert not record.exists()
