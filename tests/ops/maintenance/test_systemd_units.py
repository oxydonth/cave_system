"""The systemd units in ``scripts/systemd`` and their installation by ``provision-host.sh``."""

from __future__ import annotations

import configparser
import grp
import os
import pwd
import re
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
    "cave-power-guard.service",
    "cave-power-guard.timer",
)
# Installed only with --offsite (work package 75), and by every run after that.
OFFSITE_UNITS = ("cave-offsite.service", "cave-offsite.timer")
# Beside the units: the drop-in of docker.service (work package 35).
DROP_IN = "docker.service.d/cave-wait-for-dns.conf"
# The drop-in of bluetooth.service, installed only with --bluetooth (work package 36,
# tests/ops/test_bluetooth.py).
BLUETOOTH_DROP_IN = "bluetooth.service.d/cave-passive-scanning.conf"
# scripts/host/NAME.sh, installed as /usr/local/sbin/NAME.
HOST_SCRIPTS = ("cave-wait-for-dns", "cave-power-guard", "cave-bluetooth")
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
    systemd = repo_root / "scripts/systemd"
    files = sorted(p.relative_to(systemd).as_posix() for p in systemd.rglob("*") if p.is_file())
    assert files == sorted((*UNITS, *OFFSITE_UNITS, DROP_IN, BLUETOOTH_DROP_IN))
    host = sorted(p.name for p in (repo_root / "scripts/host").iterdir())
    assert host == sorted(f"{name}.sh" for name in HOST_SCRIPTS)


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


def test_a_backup_at_boot_waits_for_the_recovery(repo_root):
    """A backup missed while the server was off runs at boot (Persistent=true). Started beside
    the boot's recovery, which holds the lock while it finishes an update or makes the heating
    dashboard, it would give up after two seconds and alert; ordered after it, it waits."""
    backup = unit(repo_root, "cave-backup.service")["Unit"]["After"].split()
    recover = unit(repo_root, "cave-recover.service")["Unit"]["After"].split()

    assert unit(repo_root, "cave-backup.timer")["Timer"]["Persistent"] == "true"
    assert "cave-recover.service" in backup
    assert {"docker.service", "time-sync.target"} <= set(backup)
    # No cycle: the recovery never waits for the backup's unit, only for its lock.
    assert not any(name.startswith("cave-backup") for name in recover)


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


# ------------------------------------------------------------ the battery guard (work package 35)
def test_the_power_guard_runs_every_minute_as_root_and_quietly(repo_root):
    service = unit(repo_root, "cave-power-guard.service")
    timer = unit(repo_root, "cave-power-guard.timer")

    assert service["Service"]["ExecStart"] == "/usr/local/sbin/cave-power-guard"
    assert service["Service"]["Type"] == "oneshot"
    assert service["Service"]["User"] == "root"  # systemctl poweroff
    # A minute with nothing to do leaves no line: systemd's own Started and Finished are info.
    assert service["Service"]["LogLevelMax"] == "notice"
    # Nothing to do before init: the guard needs no .env, it works on a bare server.
    assert "ConditionPathExists" not in service["Unit"]
    assert timer["Timer"]["OnCalendar"] == "*-*-* *:*:00"
    assert timer["Timer"]["Persistent"] == "false"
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


def test_the_release_check_runs_as_the_service_user(repo_root):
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
    assert timer["Timer"]["Persistent"] == "false"
    assert timer["Install"]["WantedBy"] == "timers.target"


def _seconds(span):
    """A systemd time span of one unit, as the timers here write them: ``10s``, ``1min``."""
    number, unit_name = re.fullmatch(r"(\d+)(s|min)", span).groups()
    return int(number) * (60 if unit_name == "min" else 1)


def test_the_release_check_runs_every_15_minutes_day_and_night_between_the_watchs_runs(repo_root):
    """Work package 44: a release is offered at most about 15 minutes after it appears, at any
    hour. A check, from its start (late by its random delay and its accuracy at most) to the end
    of its own alarm, never meets a run of the watch, which skips a run while the lock is held."""
    timer = unit(repo_root, "cave-release-check.timer")["Timer"]
    watch = unit(repo_root, "cave-watch.timer")["Timer"]
    first, step = map(
        int, re.fullmatch(r"\*-\*-\* \*:(\d\d)/(\d+):00", timer["OnCalendar"]).groups()
    )
    every = int(re.fullmatch(r"\*:0/(\d+)", watch["OnCalendar"]).group(1)) * 60
    starts = [minute * 60 for minute in range(first, 60, step)]
    late = _seconds(timer["RandomizedDelaySec"]) + _seconds(timer["AccuracySec"])

    assert step == 15
    assert len(starts) == 4  # every hour of the day: the hour is "*"
    assert first + 60 - starts[-1] // 60 == step  # and across the hour
    for start in starts:
        check = (start, start + late + update.CHECK_LIMIT)
        for mark in range(0, 3600 + every, every):
            run = (mark, mark + _seconds(watch["AccuracySec"]))
            assert check[1] < run[0] or run[1] < check[0], (check, run)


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
    for name in HOST_SCRIPTS:
        assert (
            f"would run: install -D -m 0755 {repo_root}/scripts/host/{name}.sh "
            f"/usr/local/sbin/{name}" in done.stdout
        )
    assert (
        f"would run: install -D -m 0644 {repo_root}/scripts/systemd/{DROP_IN} "
        f"/etc/systemd/system/{DROP_IN}" in done.stdout
    )
    assert "would run: systemctl daemon-reload" in done.stdout
    # Bluetooth only when asked (work package 36).
    assert BLUETOOTH_DROP_IN not in done.stdout
    assert "bluez" not in done.stdout
    assert "bluetooth.service" not in done.stdout
    # What the guard sees on this machine, at install time (a battery the firmware lists shows).
    guard = [line for line in done.stdout.splitlines() if line.startswith("  battery guard: ")]
    assert len(guard) == 1, done.stdout
    assert "dry run failed" not in guard[0]
    # The drop-in counts from Docker's next start: provisioning never restarts Docker, which
    # would stop the stack.
    assert not [line for line in done.stdout.splitlines() if "restart docker" in line]
    assert "would run: systemctl enable --now cave-power-guard.timer" in done.stdout
    assert "would run: systemctl enable --now cave-update.timer" in done.stdout
    assert "would run: systemctl enable --now cave-backup.timer" in done.stdout
    assert "would run: systemctl enable cave-recover.service" in done.stdout
    assert "would run: systemctl enable --now cave-watch.timer" in done.stdout
    assert "would run: systemctl enable --now cave-update-request.path" in done.stdout
    assert "would run: systemctl enable --now cave-release-check.timer" in done.stdout
    # A path unit stopped by systemd is started afresh, and Home Assistant shows the button at
    # once, not after the first scheduled release check.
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


def _install_file(repo_root, tmp_path, source, target, mode, owner):
    """``install_file`` of provision-host.sh, run by bash on its own for real (not a dry run),
    with ``install`` replaced by a function that records its arguments, and ``owner`` as the
    owner it requires (root:root in the script; a test does not run as root)."""
    script = (repo_root / "scripts/provision-host.sh").read_text()
    body = script[script.index("install_file() {") :]
    body = body[: body.index("\n}\n") + 3]
    record = tmp_path / "install-calls"
    prelude = (
        f"DRY_RUN=0\nchanged=0\nHOST_OWNER={owner}\n"
        "say() { printf '%s\\n' \"$*\"; }\n"
        'run() { "$@"; }\n'
        f'install() {{ echo "install $*" >> "{record}"; }}\n'
        # macOS's stat has no -c: GNU's format (the server's) translated to BSD's, field by field.
        "if ! command stat -c %a / >/dev/null 2>&1; then\n"
        "  stat() {\n"
        "    local format=${2//%U/%Su}; format=${format//%G/%Sg}; format=${format//%a/%Lp}\n"
        '    command stat -f "$format" "$3"\n'
        "  }\n"
        "fi\n"
    )
    done = subprocess.run(
        [
            "bash",
            "-c",
            f'{prelude}{body}install_file "$1" "$2" "$3"\necho "changed=$changed"\n',
            "bash",
            str(source),
            str(target),
            mode,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    calls = record.read_text().splitlines() if record.exists() else []
    return done.stdout, calls


def _owner(path):
    info = path.stat()
    return f"{pwd.getpwuid(info.st_uid).pw_name}:{grp.getgrgid(info.st_gid).gr_name}"


@pytest.mark.parametrize("name", HOST_SCRIPTS)
def test_a_host_script_in_place_is_left_and_another_put_right(repo_root, tmp_path, name):
    """Run again, provisioning changes nothing that is in place, and puts back a script whose
    text or mode differs, such as one made by hand before work package 35."""
    source = repo_root / "scripts/host" / f"{name}.sh"
    target = tmp_path / name
    install = f"install -D -m 0755 {source} {target}"
    mine = _owner(tmp_path)

    output, calls = _install_file(repo_root, tmp_path, source, target, "0755", mine)
    assert (calls, output.splitlines()[-1]) == ([install], "changed=1")  # missing

    target.write_text(source.read_text())
    target.chmod(0o755)
    assert _owner(target) == mine
    output, calls = _install_file(repo_root, tmp_path, source, target, "0755", mine)
    assert calls == [install]  # nothing more
    assert f"  {target}: up to date" in output
    assert output.splitlines()[-1] == "changed=0"

    target.chmod(0o644)
    _output, calls = _install_file(repo_root, tmp_path, source, target, "0755", mine)
    assert calls == [install, install]

    target.chmod(0o755)
    target.write_text("#!/bin/sh\nrtcwake -m no -s 1800\n")
    _output, calls = _install_file(repo_root, tmp_path, source, target, "0755", mine)
    assert calls == [install, install, install]


@pytest.mark.parametrize("name", HOST_SCRIPTS)
def test_a_host_script_of_another_owner_is_put_back(repo_root, tmp_path, name):
    """Review of WP35: the same text and mode, but a file another user owns, which root runs
    (the guard every minute), is not up to date."""
    source = repo_root / "scripts/host" / f"{name}.sh"
    target = tmp_path / name
    target.write_text(source.read_text())
    target.chmod(0o755)
    other = "root:root" if _owner(target) != "root:root" else "nobody:nogroup"

    output, calls = _install_file(repo_root, tmp_path, source, target, "0755", other)

    assert calls == [f"install -D -m 0755 {source} {target}"]
    assert "up to date" not in output
    assert output.splitlines()[-1] == "changed=1"


def test_the_script_requires_root_as_the_owner_of_the_host_files(repo_root):
    script = (repo_root / "scripts/provision-host.sh").read_text()

    assert "\nHOST_OWNER=root:root\n" in script
    assert """[ "$(stat -c '%U:%G %a' "$2" 2>/dev/null)" = "$HOST_OWNER ${3#0}" ]""" in script


# ----------------------------------------------- the backup outside the home (work package 75)
def test_the_offsite_timer_runs_after_the_backup_and_the_update_before_the_reboot(repo_root):
    service = unit(repo_root, "cave-offsite.service")
    timer = unit(repo_root, "cave-offsite.timer")

    args = cave_arguments(service["Service"]["ExecStart"])
    assert args.command == "offsite"
    assert not (args.check)
    assert not (args.new_key)
    assert not (args.fetch)
    assert service["Service"]["Type"] == "oneshot"
    assert service["Service"]["User"] == "root"
    assert service["Service"]["UMask"] == "0077"
    assert service["Service"]["Environment"] == "PYTHONDONTWRITEBYTECODE=1"
    assert service["Unit"]["ConditionPathExists"] == f"{CHECKOUT}/.env"
    assert {"cave-backup.service", "cave-update.service"} <= set(service["Unit"]["After"].split())
    assert timer["Timer"]["OnCalendar"] == "*-*-* 04:15"
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_provisioning_sets_up_the_backup_outside_the_home_only_when_asked(repo_root, stubs):
    bin_dir, record = stubs
    script = repo_root / "scripts/provision-host.sh"

    without = dry_run(script, bin_dir)
    asked = subprocess.run(
        ["bash", str(script), "--dry-run", "--offsite"],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
        check=False,
    )

    assert without.returncode == 0, without.stderr
    assert asked.returncode == 0, asked.stderr
    for text in ("cave-offsite", "rclone", "/etc/cave"):
        assert text not in without.stdout, text
    for name in OFFSITE_UNITS:
        assert (
            f"would run: install -m 0644 {repo_root}/scripts/systemd/{name} "
            f"/etc/systemd/system/{name}" in asked.stdout
        )
    assert "would run: systemctl enable --now cave-offsite.timer" in asked.stdout
    assert (
        "would run: useradd --system --user-group --home-dir /var/lib/cave-offsite "
        "--no-create-home --shell /usr/sbin/nologin cave-offsite" in asked.stdout
    )
    for directory, owner, group, mode in (
        ("/var/lib/cave-offsite", "root", "cave-offsite", "0750"),
        ("/var/lib/cave-offsite/config", "cave-offsite", "cave-offsite", "0700"),
        ("/var/lib/cave-offsite/outbox", "root", "cave-offsite", "0750"),
        ("/etc/cave/offsite", "root", "root", "0700"),
    ):
        assert (
            f"would run: install -d -o {owner} -g {group} -m {mode} {directory}\n" in asked.stdout
        ), directory
    assert not record.exists(), record.read_text()


def test_a_run_without_the_option_keeps_what_was_set_up(repo_root, tmp_path):
    script = (repo_root / "scripts/provision-host.sh").read_text()
    start = script.index('if [ -e "$SYSTEM_UNITS/cave-offsite.timer" ]')
    end = script.index("# --- what this host is")
    code = (
        "set -euo pipefail\nOFFSITE=0\nUNIT_FILES=a\nENABLED_UNITS=b\n"
        "OFFSITE_UNIT_FILES=c\n"
        f"SYSTEM_UNITS={tmp_path}\n{script[start:end]}"
        'printf "%s|%s|%s" "$OFFSITE" "$UNIT_FILES" "$ENABLED_UNITS"\n'
    )

    def run():
        return subprocess.run(
            ["bash", "-c", code], capture_output=True, text=True, check=True
        ).stdout

    assert run() == "0|a|b"
    (tmp_path / "cave-offsite.timer").write_text("[Timer]\n")
    assert run() == "1|a c|b cave-offsite.timer"


@pytest.mark.parametrize(
    ("groups", "refused"), [("cave-offsite", False), ("cave-offsite cave", True)]
)
def test_an_upload_user_in_another_group_is_refused(repo_root, groups, refused):
    script = (repo_root / "scripts/provision-host.sh").read_text()
    start = script.index("offsite_step() {")
    end = script.index('say "[7/9]')
    code = (
        "set -euo pipefail\nOFFSITE_USER=cave-offsite\nOFFSITE_DIR=/x\nOFFSITE_KEYS=/y\n"
        "say() { printf '%s\\n' \"$*\"; }\ndie() { printf '%s\\n' \"$*\" >&2; exit 1; }\n"
        "run() { :; }\nensure_directory() { :; }\ndpkg() { :; }\n"
        f'id() {{ if [ "$1" = -nG ]; then echo "{groups}"; fi; }}\n'
        f"{script[start:end]}offsite_step\n"
    )

    done = subprocess.run(["bash", "-c", code], capture_output=True, text=True, check=False)

    assert (done.returncode != 0) == refused, done.stderr
    assert ("it must be in none" in done.stderr) == refused
