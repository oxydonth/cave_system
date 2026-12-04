"""The systemd units in ``scripts/systemd`` and their installation by ``provision-host.sh``."""

from __future__ import annotations

import configparser
import os
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from cave_ops import cli
from cave_ops.commands import _update_button as button
from cave_ops.commands import update

UNITS = (
    "cave-update.service",
    "cave-update.timer",
    "cave-backup.service",
    "cave-backup.timer",
    "cave-recover.service",
    "cave-watch.service",
    "cave-watch.timer",
    "cave-update-request.path",
    "cave-update-request.service",
    "cave-release-check.service",
    "cave-release-check.timer",
)
CHECKOUT = "/opt/cave"


def unit(repo_root, name):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # systemd keys are case-sensitive
    parser.read(repo_root / "scripts/systemd" / name)
    return parser


def cave_arguments(command_line):
    """The arguments of a ``/opt/cave/cave ...`` command line, parsed by the real parser."""
    words = shlex.split(command_line)
    assert words[0] == f"{CHECKOUT}/cave"
    return cli.build_parser(cli.discover()).parse_args(words[1:])


def test_every_unit_exists_and_nothing_else(repo_root):
    assert sorted(p.name for p in (repo_root / "scripts/systemd").iterdir()) == sorted(UNITS)


@pytest.mark.parametrize(
    ("name", "command", "flags"),
    [
        ("cave-update.service", "update", {"auto": True, "recover": False, "force": False}),
        ("cave-recover.service", "update", {"recover": True, "auto": False}),
        ("cave-backup.service", "backup", {}),
        ("cave-update-request.service", "update", {"request": True, "auto": False}),
    ],
)
def test_services_run_real_commands_as_root_once_initialised(repo_root, name, command, flags):
    service = unit(repo_root, name)

    args = cave_arguments(service["Service"]["ExecStart"])
    assert args.command == command
    for flag, value in flags.items():
        assert getattr(args, flag) is value
    assert service["Service"]["Type"] == "oneshot"
    assert service["Service"]["User"] == "root"
    assert service["Service"]["WorkingDirectory"] == CHECKOUT
    assert service["Unit"]["ConditionPathExists"] == f"{CHECKOUT}/.env"
    # Root writes no bytecode into the service user's checkout.
    assert service["Service"]["Environment"] == "PYTHONDONTWRITEBYTECODE=1"


def test_the_update_service_recovers_however_it_ends(repo_root):
    service = unit(repo_root, "cave-update.service")

    args = cave_arguments(service["Service"]["ExecStopPost"])
    assert (args.command, args.recover) == ("update", True)
    assert "docker.service" in service["Unit"]["Requires"]


def test_the_recovery_runs_at_boot_after_docker(repo_root):
    service = unit(repo_root, "cave-recover.service")

    assert service["Install"]["WantedBy"] == "multi-user.target"
    assert "docker.service" in service["Unit"]["After"]


def test_backup_runs_before_the_update(repo_root):
    backup = unit(repo_root, "cave-backup.timer")["Timer"]
    update = unit(repo_root, "cave-update.timer")["Timer"]

    assert backup["OnCalendar"] == "*-*-* 02:30"
    assert update["OnCalendar"] == "*-*-* 03:30"
    assert update["Persistent"] == "false"  # no update in the daytime after a night switched off


def test_the_watch_runs_every_five_minutes_as_the_service_user(repo_root):
    service = unit(repo_root, "cave-watch.service")
    timer = unit(repo_root, "cave-watch.timer")

    assert cave_arguments(service["Service"]["ExecStart"]).command == "watch"
    assert service["Service"]["Type"] == "oneshot"
    # The service user, who may ask Docker; root is not needed and the lock is never taken.
    assert service["Service"]["User"] == "cave"
    assert service["Service"]["WorkingDirectory"] == CHECKOUT
    assert service["Unit"]["ConditionPathExists"] == f"{CHECKOUT}/.env"
    assert timer["Timer"]["OnCalendar"] == "*:0/5"
    assert timer["Install"]["WantedBy"] == "timers.target"


# ------------------------------------------------------------- the Install button (concept 4.6)
def test_the_button_units_are_the_ones_the_server_asks_systemd_about(repo_root):
    assert set(button.UNITS) <= set(UNITS)
    for name in button.ENABLED_UNITS:
        assert unit(repo_root, name)["Install"]["WantedBy"] in ("paths.target", "timers.target")


def test_the_path_unit_starts_the_request_service_when_a_request_exists(repo_root):
    path = unit(repo_root, "cave-update-request.path")

    watched = path["Path"]["PathExists"]
    assert watched == (
        f"{button.DEFAULT_DATA}/{button.UPDATE_DIR}/{button.REQUEST}/{button.REQUEST_FILE}"
    )
    assert path["Path"]["Unit"] == "cave-update-request.service"
    assert path["Install"]["WantedBy"] == "paths.target"


def test_the_request_service_recovers_however_it_ends_and_stops_after_a_burst(repo_root):
    service = unit(repo_root, "cave-update-request.service")

    args = cave_arguments(service["Service"]["ExecStopPost"])
    assert (args.command, args.recover) == ("update", True)
    assert "docker.service" in service["Unit"]["Requires"]
    # A request that cannot be taken starts it again and again: systemd stops after 30 a minute.
    assert service["Unit"]["StartLimitIntervalSec"] == "1min"
    assert service["Unit"]["StartLimitBurst"] == "30"
    # The wait for the lock and the update's own 3 hours; the stop as cave-update.service's.
    nightly = unit(repo_root, "cave-update.service")["Service"]
    assert service["Service"]["TimeoutStartSec"] == "3h30min"
    assert service["Service"]["TimeoutStopSec"] == nightly["TimeoutStopSec"]


def test_the_release_check_runs_as_the_service_user_hourly_by_day(repo_root):
    service = unit(repo_root, "cave-release-check.service")
    timer = unit(repo_root, "cave-release-check.timer")

    args = cave_arguments(service["Service"]["ExecStart"])
    assert (args.command, args.check, args.request, args.auto) == ("update", True, False, False)
    assert service["Service"]["Type"] == "oneshot"
    assert service["Service"]["User"] == "cave"
    assert service["Service"]["WorkingDirectory"] == CHECKOUT
    assert service["Unit"]["ConditionPathExists"] == f"{CHECKOUT}/.env"
    # Review N5: no setuid program gives it more, and it has a /tmp of its own.
    assert service["Service"]["NoNewPrivileges"] == "yes"
    assert service["Service"]["PrivateTmp"] == "yes"
    # Busy and a half-done state are no failures of the check.
    assert service["Service"]["SuccessExitStatus"].split() == [
        str(update.CHECK_BUSY),
        str(update.CHECK_UNFINISHED),
    ]
    # The backstop is longer than the check's own alarm.
    assert service["Service"]["TimeoutStartSec"] == "2min"
    assert update.CHECK_LIMIT < 120
    assert timer["Timer"]["OnCalendar"] == "*-*-* 06..23:00:00"
    assert timer["Timer"]["Persistent"] == "false"
    assert timer["Install"]["WantedBy"] == "timers.target"


def _bash_unit_text(repo_root, name, user, state_dir):
    """``unit_text`` of provision-host.sh, run by bash on its own: the lines from the escaping of
    the state directory to the end of the function."""
    script = (repo_root / "scripts/provision-host.sh").read_text().splitlines()
    start = next(i for i, line in enumerate(script) if line.startswith("STATE_IN_UNIT="))
    end = next(i for i in range(start, len(script)) if script[i] == "}")
    body = "\n".join(script[start : end + 1])
    done = subprocess.run(
        ["bash", "-c", f'{body}\nunit_text "$1"', "bash", name],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "SERVICE_USER": user,
            "STATE_DIR": state_dir,
            "UNITS_DIR": str(repo_root / "scripts/systemd"),
        },
        check=True,
    )
    return done.stdout


@pytest.mark.parametrize("state_dir", ["/var/lib/cave", "/srv/c%v&e|x"])
def test_the_server_compares_units_as_provisioning_writes_them(repo_root, state_dir):
    """``cave update`` and ``cave status`` find a unit out of date by comparing it with the
    release's own as provision-host.sh installs it: both must write the same text."""
    for name in button.UNITS:
        released = (repo_root / "scripts/systemd" / name).read_text()
        expected = button.unit_text(released, "heating", Path(state_dir))
        assert _bash_unit_text(repo_root, name, "heating", state_dir) == expected
    path_unit = button.unit_text(
        (repo_root / "scripts/systemd/cave-update-request.path").read_text(),
        "heating",
        Path("/srv/c%v&e|x"),
    )
    assert "PathExists=/srv/c%%v&e|x/.cave/update/request/request.json" in path_unit


# ------------------------------------------------------------------------------ provisioning
@pytest.fixture
def stubs(tmp_path):
    """Recording stubs for every program that could change the system, first on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    record = tmp_path / "calls.txt"
    for name in ("apt-get", "curl", "install", "chmod", "useradd", "usermod", "systemctl"):
        stub = bin_dir / name
        stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{record}"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return bin_dir, record


def dry_run(script, bin_dir):
    return subprocess.run(
        ["bash", str(script), "--dry-run"],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
        check=False,
    )


def test_provisioning_installs_and_enables_the_units(repo_root, stubs):
    bin_dir, record = stubs

    done = dry_run(repo_root / "scripts/provision-host.sh", bin_dir)

    assert done.returncode == 0, done.stderr
    for name in UNITS:
        assert (
            f"would run: install -m 0644 {repo_root}/scripts/systemd/{name} "
            f"/etc/systemd/system/{name}" in done.stdout
        )
    assert "would run: systemctl daemon-reload" in done.stdout
    assert "would run: systemctl enable --now cave-update.timer" in done.stdout
    assert "would run: systemctl enable --now cave-backup.timer" in done.stdout
    assert "would run: systemctl enable cave-recover.service" in done.stdout
    assert "would run: systemctl enable --now cave-watch.timer" in done.stdout
    assert "would run: systemctl enable --now cave-update-request.path" in done.stdout
    assert "would run: systemctl enable --now cave-release-check.timer" in done.stdout
    # A path unit stopped by systemd is started afresh, and Home Assistant shows the button at
    # once, not after the first hourly check.
    assert "would run: systemctl restart cave-update-request.path" in done.stdout
    assert "would run: systemctl start cave-release-check.service" in done.stdout
    assert not record.exists(), record.read_text()


def test_the_watch_runs_as_the_service_user_given_with_user(repo_root, stubs):
    bin_dir, record = stubs

    done = subprocess.run(
        ["bash", str(repo_root / "scripts/provision-host.sh"), "--dry-run", "--user", "heating"],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert (
        f"would run: install -m 0644 {repo_root}/scripts/systemd/cave-watch.service "
        "(with User=heating) /etc/systemd/system/cave-watch.service" in done.stdout
    )
    # The root units are installed as they are.
    assert (
        f"would run: install -m 0644 {repo_root}/scripts/systemd/cave-update.service "
        "/etc/systemd/system/cave-update.service" in done.stdout
    )
    assert not record.exists(), record.read_text()


def test_a_script_copied_alone_says_to_run_it_again_from_the_checkout(repo_root, stubs, tmp_path):
    bin_dir, _record = stubs
    alone = tmp_path / "copied" / "provision-host.sh"
    alone.parent.mkdir()
    shutil.copy(repo_root / "scripts/provision-host.sh", alone)

    done = dry_run(alone, bin_dir)

    assert done.returncode == 0, done.stderr
    assert "skipped" in done.stdout
    assert "Run /opt/cave/scripts/provision-host.sh again" in done.stdout
