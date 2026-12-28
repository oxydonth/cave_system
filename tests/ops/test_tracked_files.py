"""Properties of the tracked runtime files that other components rely on.

Compose, Mosquitto, Zigbee2MQTT and Home Assistant themselves are exercised by the pipeline's
stack job; these tests catch a contract being broken before the pipeline runs.
"""

from __future__ import annotations

import base64
import hashlib
import re

import pytest
import yaml

from cave_ops.mosquitto import password_line
from cave_ops.state import MOUNT_DIRS


class Loader(yaml.SafeLoader):
    """SafeLoader that accepts Home Assistant's custom tags."""


for tag in (
    "!include",
    "!include_dir_named",
    "!include_dir_merge_named",
    "!include_dir_merge_list",
    "!secret",
    "!env_var",
):
    Loader.add_constructor(tag, lambda loader, node: loader.construct_scalar(node))
# Compose's `!reset` (compose.sim.yaml) empties what it is given.
Loader.add_constructor("!reset", lambda loader, node: None)


def load(path):
    return yaml.load(path.read_text(encoding="utf-8"), Loader=Loader)  # noqa: S506


@pytest.fixture(scope="module")
def compose(repo_root):
    return load(repo_root / "compose.yaml")


def test_services_are_the_contract_of_concept_section_4_1(compose):
    assert set(compose["services"]) == {"homeassistant", "mosquitto", "zigbee2mqtt", "wmbusmeters"}
    assert compose["services"]["zigbee2mqtt"]["profiles"] == ["zigbee"]
    assert compose["services"]["wmbusmeters"]["profiles"] == ["radio"]
    assert "profiles" not in compose["services"]["homeassistant"]
    assert "profiles" not in compose["services"]["mosquitto"]
    assert compose["name"] == "cave"


@pytest.mark.parametrize("service", ["homeassistant", "mosquitto", "zigbee2mqtt"])
def test_every_service_has_a_health_check_restart_policy_and_log_rotation(compose, service):
    definition = compose["services"][service]

    assert definition["healthcheck"]["test"], "the Healthy contract (4.5) needs a health check"
    assert definition["healthcheck"]["interval"]
    assert definition["restart"] == "unless-stopped"
    assert definition["logging"]["options"]["max-size"]
    assert definition["logging"]["options"]["max-file"]


@pytest.mark.parametrize("service", ["homeassistant", "mosquitto", "zigbee2mqtt"])
def test_images_are_pinned_to_a_version(compose, service):
    image = compose["services"][service]["image"]

    assert re.search(r":\d+\.\d+\.\d+", image), image


def test_home_assistant_is_on_the_host_network_and_mounts_the_contract_paths(compose):
    ha = compose["services"]["homeassistant"]

    assert ha["network_mode"] == "host"
    assert "ports" not in ha
    volumes = ha["volumes"]
    assert any(v.endswith("/homeassistant:/config") for v in volumes)
    assert "./homeassistant/configuration.yaml:/config/configuration.yaml:ro" in volumes
    assert "./homeassistant/packages:/config/packages:ro" in volumes
    assert "./custom_components/cave_heating:/config/custom_components/cave_heating:ro" in volumes
    assert "./custom_components/cave_costs:/config/custom_components/cave_costs:ro" in volumes
    assert "./custom_components/cave_garage:/config/custom_components/cave_garage:ro" in volumes
    assert "./custom_components/cave_cooling:/config/custom_components/cave_cooling:ro" in volumes
    assert "./custom_components/cave_laundry:/config/custom_components/cave_laundry:ro" in volumes
    assert "./tools:/cave/tools:ro" in volumes
    # Code is read-only, and configuration.yaml is the only single-file mount.
    single_files = [v for v in volumes if v.split(":")[0].endswith(".yaml")]
    assert single_files == ["./homeassistant/configuration.yaml:/config/configuration.yaml:ro"]


def test_wmbusmeters_reads_its_files_read_only_and_publishes_to_the_broker(compose):
    """Work package 30: no port, code and configuration mounted read-only, the receiver from
    the environment, the broker login from .env, restarted and its log rotated."""
    service = compose["services"]["wmbusmeters"]

    assert "ports" not in service
    assert "network_mode" not in service
    assert service["read_only"] is True
    assert service["restart"] == "unless-stopped"
    assert service["logging"]["options"]["max-size"]
    assert service["entrypoint"] == ["/bin/sh", "/cave/bin/entrypoint.sh"]
    volumes = service["volumes"]
    assert "./wmbusmeters:/cave/bin:ro" in volumes
    assert any(v.endswith("/wmbusmeters:/cave/wmbusmeters:ro") for v in volumes)
    assert all(v.endswith(":ro") for v in volumes)
    environment = service["environment"]
    for name in ("CAVE_WMBUS_RECEIVER", "CAVE_WMBUS_DEVICE", "CAVE_WMBUS_PPM"):
        assert name in environment[name], name
    # Its own broker login (work package 62), under the names its entry point reads.
    assert environment["CAVE_MQTT_USER"] == "wmbusmeters"
    assert environment["CAVE_MQTT_PASSWORD"] == "${CAVE_MQTT_WMBUS_PASSWORD:?run ./cave init first}"
    assert service["depends_on"]["mosquitto"]["condition"] == "service_healthy"
    # No capability but reading the service user's files, and none to be gained; the receiver
    # is one device, never a whole directory of them. DAC_OVERRIDE, not DAC_READ_SEARCH: that
    # one lets Docker's seccomp profile allow open_by_handle_at, a way out of a bind mount.
    assert service["cap_drop"] == ["ALL"]
    assert service["cap_add"] == ["DAC_OVERRIDE"]
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert service["devices"] == ["${CAVE_WMBUS_DEVICE:-/dev/null}:${CAVE_WMBUS_DEVICE:-/dev/null}"]


def test_the_broker_is_published_on_localhost_only(compose):
    assert compose["services"]["mosquitto"]["ports"] == ["127.0.0.1:1883:1883"]


def test_zigbee_web_ui_is_published_and_takes_its_settings_from_the_environment(compose):
    z2m = compose["services"]["zigbee2mqtt"]

    assert "8080:8080" in z2m["ports"]
    environment = z2m["environment"]
    assert "CAVE_Z2M_SERIAL_PORT" in environment["ZIGBEE2MQTT_CONFIG_SERIAL_PORT"]
    assert "CAVE_Z2M_ADAPTER" in environment["ZIGBEE2MQTT_CONFIG_SERIAL_ADAPTER"]
    assert "CAVE_Z2M_FRONTEND_TOKEN" in environment["ZIGBEE2MQTT_CONFIG_FRONTEND_AUTH_TOKEN"]
    assert environment["ZIGBEE2MQTT_CONFIG_MQTT_SERVER"] == "mqtt://mosquitto:1883"


def test_mosquitto_requires_passwords_and_listens_where_the_contract_says(repo_root):
    config = (repo_root / "mosquitto/mosquitto.conf").read_text()

    assert "allow_anonymous false" in config
    assert re.search(r"^password_file /mosquitto/data/passwd$", config, re.MULTILINE)
    # The access control list: the copy the entry point makes of mosquitto/acl (work package 62).
    assert re.search(r"^acl_file /mosquitto/acl$", config, re.MULTILINE)
    assert re.search(r"^persistence true$", config, re.MULTILINE)
    assert re.search(r"^listener 1883 ", config, re.MULTILINE)


def test_zigbee_template_has_discovery_availability_and_last_seen(repo_root):
    config = load(repo_root / "zigbee2mqtt/configuration.template.yaml")

    assert config["homeassistant"]["enabled"] is True
    assert config["homeassistant"]["discovery_topic"] == "homeassistant"
    assert config["availability"]["enabled"] is True
    assert config["availability"]["passive"]["timeout"] == 25 * 60  # minutes
    assert config["advanced"]["last_seen"] == "ISO_8601"
    assert "permit_join" not in config  # not a setting of Zigbee2MQTT 2.x
    # Secrets and the coordinator come from the environment, never from this file.
    assert "port" not in config["serial"]
    assert "auth_token" not in config["frontend"]
    assert "password" not in config["mqtt"]


def test_home_assistant_configuration_has_the_hooks_of_the_work_packages(repo_root):
    config = load(repo_root / "homeassistant/configuration.yaml")

    assert "cave_heating" in config
    assert config["cave_heating"] is None  # an empty entry
    assert "cave_costs" in config
    assert config["cave_costs"] is None  # an empty entry: it reads the applied costs.yaml
    assert config["cave_garage"] is None  # an empty entry: the door comes from garage.yaml
    assert config["cave_cooling"] is None  # an empty entry: the rooms come from cooling.yaml
    assert config["cave_laundry"] is None  # an empty entry: the machines come from laundry.yaml
    assert config["homeassistant"]["packages"] == "packages"
    dashboard = config["lovelace"]["dashboards"]["cave-heating"]
    assert dashboard["mode"] == "yaml"
    assert dashboard["filename"] == "dashboards/heating.yaml"
    assert config["recorder"]["purge_keep_days"] > 0
    assert "default_config" not in config
    assert {"automation", "script", "scene"} <= set(config)
    # The lamps' generated automations (concept section 18.4): a directory that may be missing.
    assert config["automation cave"] == "cave/.automations"
    # What the system needs on top of Home Assistant's core set, and nothing that phones home.
    assert {"history", "logbook", "sun", "mobile_app", "zeroconf"} <= set(config)
    left_out = {"cloud", "homeassistant_alerts", "go2rtc", "stream", "bluetooth", "usb"}
    # Devices are entered by their address. tests/packages/test_discovery.py: also not brought in
    # by an integration that is loaded.
    left_out |= {"dhcp", "ssdp"}
    assert not left_out & set(config)
    # A camera's recordings never reach FFmpeg (concept section 20, rule C9).
    assert config["ffmpeg"] == {"ffmpeg_bin": "/bin/false"}
    # The stack job reads these two log lines.
    assert config["logger"]["logs"]["homeassistant.setup"] == "info"
    assert config["logger"]["logs"]["homeassistant.bootstrap"] == "info"


def test_heating_starter_has_the_defaults_of_concept_section_5_1_and_no_rooms(repo_root):
    starter = load(repo_root / "homeassistant/heating.example.yaml")

    assert starter["version"] == 1
    assert starter["away_delay"] == "00:30:00"
    assert starter["away_temperature"] == 16.0
    assert starter["defaults"] == {
        "comfort_temperature": 21.0,
        "eco_temperature": 17.5,
        "boost_temperature": 25.0,
        "boost_duration": "00:30:00",
        "override_max": "06:00:00",
        "window_open_delay": "00:01:00",
        "window_close_delay": "00:02:00",
    }
    assert starter["rooms"] == []


def test_password_file_format_is_what_mosquitto_passwd_writes():
    salt = bytes(range(12))

    line = password_line("cave", "not-a-real-password", salt=salt)

    assert re.fullmatch(r"cave:\$7\$101\$[A-Za-z0-9+/]{16}\$[A-Za-z0-9+/]{86}==\n", line)
    digest = hashlib.pbkdf2_hmac("sha512", b"not-a-real-password", salt, 101)
    assert line.strip().endswith("$" + base64.b64encode(digest).decode())
    assert password_line("cave", "x") != password_line("cave", "x")  # random salt


def test_zigbee_template_never_leads_to_the_published_default_network_key(repo_root):
    """Without GENERATE, Zigbee2MQTT 2.14.3 uses a network key, PAN ID and extended PAN ID that
    are in its source code. It replaces GENERATE at the first start and writes the values back
    (lib/zigbee.ts), but only for a file that says so, and init always creates the file."""
    advanced = load(repo_root / "zigbee2mqtt/configuration.template.yaml")["advanced"]

    for setting in ("network_key", "pan_id", "ext_pan_id"):
        assert advanced.get(setting) == "GENERATE", setting


def test_core_settings_are_not_in_yaml_because_that_locks_them_in_the_ui(repo_root):
    """Home Assistant 2026.11.3 core_config.py: any of them in YAML sets config_source=yaml."""
    core = load(repo_root / "homeassistant/configuration.yaml")["homeassistant"]

    assert set(core) == {"packages"}


# --- Work package 62: one broker login per client, and the access control list in force.


def _broker_logins(environment):
    """The broker passwords a service's environment names (``CAVE_MQTT_*PASSWORD`` variables of
    .env), in the order they appear."""
    return re.findall(r"\$\{(CAVE_MQTT_\w*PASSWORD)", " ".join(map(str, environment.values())))


@pytest.mark.parametrize(
    ("file", "service", "user", "password"),
    [
        ("compose.yaml", "mosquitto", None, "CAVE_MQTT_HEALTH_PASSWORD"),
        ("compose.yaml", "zigbee2mqtt", "zigbee2mqtt", "CAVE_MQTT_Z2M_PASSWORD"),
        ("compose.yaml", "wmbusmeters", "wmbusmeters", "CAVE_MQTT_WMBUS_PASSWORD"),
        ("compose.sim.yaml", "sim", "simulator", "CAVE_MQTT_SIM_PASSWORD"),
    ],
)
def test_each_client_is_given_its_own_login_and_no_other(repo_root, file, service, user, password):
    environment = load(repo_root / file)["services"][service]["environment"]

    assert _broker_logins(environment) == [password]
    if user is not None:
        users = [v for k, v in environment.items() if k.endswith("MQTT_USER")]
        assert users == [user]


def test_home_assistant_gets_no_broker_login_from_compose(compose):
    """Home Assistant's login is the MQTT entry `cave bootstrap` stored, never its environment."""
    assert _broker_logins(compose["services"]["homeassistant"]["environment"]) == []


def test_the_health_check_logs_in_as_healthcheck(compose):
    (test,) = list(compose["services"]["mosquitto"]["healthcheck"]["test"][1:])
    assert '-u healthcheck -P "$$CAVE_MQTT_HEALTH_PASSWORD"' in test
    assert "'$$SYS/broker/version'" in test


def test_the_broker_starts_through_its_entry_point_with_the_images_command(repo_root, compose):
    service = compose["services"]["mosquitto"]
    assert service["entrypoint"] == ["/bin/sh", "/mosquitto/config/entrypoint.sh"]
    assert service["command"] == []
    assert "./mosquitto:/mosquitto/config:ro" in service["volumes"]
    script = (repo_root / "mosquitto/entrypoint.sh").read_text()
    assert "rm -f /mosquitto/acl\ncp /mosquitto/config/acl /mosquitto/acl\n" in script
    # The mode first: root without FOWNER cannot change the mode of the broker's own file.
    assert "chmod 0600 /mosquitto/acl\nchown mosquitto:mosquitto /mosquitto/acl\n" in script
    # The image's own entry point and command (eclipse-mosquitto 2.0), run last.
    assert script.rstrip().endswith(
        "exec /docker-entrypoint.sh /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf"
    )


def _acl_blocks(text):
    """The access control list as {login: [(access, topic), ...]}; rules before the first
    ``user`` line under ``None``, ``pattern`` lines under ``"pattern"``."""
    blocks: dict[str | None, list[tuple[str, str]]] = {}
    user = None
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        keyword, _, rest = line.partition(" ")
        if keyword == "user":
            user = rest
            blocks.setdefault(user, [])
        elif keyword == "topic":
            access, _, topic = rest.partition(" ")
            blocks.setdefault(user, []).append((access, topic))
        else:
            blocks.setdefault(keyword, []).append(("", rest))
    return blocks


def test_the_access_control_list_has_a_block_for_every_login_and_no_rule_beyond_one(repo_root):
    from cave_ops import logins

    blocks = _acl_blocks((repo_root / "mosquitto/acl").read_text())

    names = [logins.HOME_ASSISTANT_USER] + [
        login.user for login in (*logins.HOME_LOGINS, *logins.DEMO_LOGINS) if login.user
    ]
    assert list(blocks) == names
    for rules in blocks.values():
        assert rules
        assert all(access in ("read", "write", "readwrite") for access, _ in rules)
    # The health check reads one topic; wmbusmeters has its one subtree.
    assert blocks["healthcheck"] == [("read", "$SYS/broker/version")]
    assert blocks["wmbusmeters"] == [("readwrite", "cave/radio/#")]


def test_a_failed_push_is_repeated_only_if_cave_push_is_wired_up(compose, repo_root):
    """Issue #263. Without any of these three the automation calls the phone app's action as
    before and nothing is repeated, which no other test would notice."""
    volumes = compose["services"]["homeassistant"]["volumes"]
    assert "./custom_components/cave_push:/config/custom_components/cave_push:ro" in volumes
    assert "custom_components/cave_push" in MOUNT_DIRS
    assert "cave_push" in load(repo_root / "homeassistant/configuration.yaml")


def test_every_mounted_integration_has_its_directory_made_by_cave(compose):
    """Docker would otherwise make the mount point in the state directory as root."""
    volumes = compose["services"]["homeassistant"]["volumes"]
    prefix = "/config/"
    mounted = [
        volume.split(":")[1].removeprefix(prefix)
        for volume in volumes
        if ":/config/custom_components/" in volume
    ]

    assert sorted(mounted) == sorted(
        directory for directory in MOUNT_DIRS if directory.startswith("custom_components/")
    )
