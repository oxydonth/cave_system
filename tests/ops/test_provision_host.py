"""``scripts/provision-host.sh --dry-run`` must describe the work and do none of it."""

from __future__ import annotations

import grp
import os
import pwd
import select
import stat
import subprocess
import time
from pathlib import Path

import pytest

# Every program the script could use to change the system. In the test they are stubs that
# only record that they were called.
CHANGING_PROGRAMS = [
    "apt-get",
    "curl",
    "install",
    "chmod",
    "useradd",
    "usermod",
    "systemctl",
    "tee",
    "mkdir",
]


@pytest.fixture
def stubs(tmp_path):
    """A directory of recording stubs to put first on PATH, and the file they record to."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    record = tmp_path / "calls.txt"
    for name in CHANGING_PROGRAMS:
        stub = bin_dir / name
        stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "{record}"\n')
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return bin_dir, record


def run_script(repo_root, args, path_prefix=None):
    env = dict(os.environ)
    if path_prefix is not None:
        env["PATH"] = f"{path_prefix}:{env['PATH']}"
    return subprocess.run(
        ["bash", str(repo_root / "scripts/provision-host.sh"), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_dry_run_lists_every_step_and_runs_nothing_that_changes_the_system(repo_root, stubs):
    bin_dir, record = stubs

    done = run_script(repo_root, ["--dry-run"], bin_dir)

    assert done.returncode == 0, done.stderr
    assert "Dry run finished: nothing was changed." in done.stdout
    for step in (
        "docker-ce",
        "docker-compose-plugin",
        "download.docker.com/linux/debian",
        "git",
        "python3",
        "useradd",
        "--home-dir /var/lib/cave-home",  # not the checkout: a clone needs an empty directory
        "9DC858229FC7DD38854AE2D88D81803C0EBFCD88",  # Docker's published key fingerprint
        "/opt/cave",
        "/var/lib/cave",
    ):
        assert step in done.stdout, step
    assert not record.exists(), f"the dry run called: {record.read_text()}"


def test_dry_run_needs_no_root(repo_root):
    done = run_script(repo_root, ["--dry-run"])

    assert done.returncode == 0, done.stderr


def test_dry_run_respects_the_service_user_option(repo_root):
    done = run_script(repo_root, ["--dry-run", "--user", "heating"])

    assert done.returncode == 0
    assert "useradd" in done.stdout
    assert "heating" in done.stdout


@pytest.mark.skipif(os.geteuid() == 0, reason="the refusal is for non-root users")
def test_a_real_run_without_root_is_refused_before_changing_anything(repo_root, stubs):
    bin_dir, record = stubs

    done = run_script(repo_root, [], bin_dir)

    assert done.returncode == 1
    assert "root" in done.stderr
    assert not record.exists()


def test_unknown_options_are_refused(repo_root):
    done = run_script(repo_root, ["--bogus"])

    assert done.returncode == 1
    assert "unknown option" in done.stderr


# --- the script's own apt_get, run as the script runs it: under `set -euo pipefail`, with the
# script's temporary-file cleanup, with an apt-get stub that fails as a test says.
LOCK = "E: Could not get lock /var/lib/apt/lists/lock."
OTHER = "E: Unable to locate package x"


def _prelude(repo_root):
    text = (repo_root / "scripts/provision-host.sh").read_text()
    function = text[text.index("apt_get() {") :]
    function = function[: function.index("\n}\n") + 3]
    cleanup = next(line for line in text.splitlines() if line.startswith("cleanup() {"))
    return (
        "set -euo pipefail\n"
        'APT_CAPTURE=""\nkey_tmp=""\nunattended_tmp=""\n'
        f"{cleanup}\ntrap cleanup EXIT\n"
        "say() { printf '%s\\n' \"$*\"; }\n"
        # macOS's mktemp ignores TMPDIR when it gets no template; GNU's follows it.
        'mktemp() { command mktemp "${TMPDIR}/capture.XXXXXX"; }\n'
        f"{function}"
    )


def _apt_get_stub(tmp_path, body):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "apt-get"
    stub.write_text("#!/bin/sh\n" + body)
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return bin_dir


def _failing_apt_get(tmp_path, fail_times, message, status=100):
    """An apt-get that prints a line, then fails ``fail_times`` times with ``message``."""
    count = tmp_path / "count"
    count.write_text("0")
    bin_dir = _apt_get_stub(
        tmp_path,
        f'n=$(cat "{count}"); echo $((n + 1)) > "{count}"; echo "apt-get $*"\n'
        f'if [ "$n" -lt {fail_times} ]; then echo "{message}" >&2; exit {status}; fi\n',
    )
    return bin_dir, count


def _bash(repo_root, tmp_path, bin_dir, script, **kwargs):
    """Run ``script`` after the prelude; the temporary files go to ``tmp_path/tmp``."""
    tmp = tmp_path / "tmp"
    tmp.mkdir(exist_ok=True)
    return subprocess.Popen(
        ["bash", "-c", _prelude(repo_root) + script],
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "TMPDIR": str(tmp)},
        **kwargs,
    )


def _run_apt_get(repo_root, tmp_path, fail_times, message, status=100, after="sleep() { :; }\n"):
    bin_dir, count = _failing_apt_get(tmp_path, fail_times, message, status)
    done = subprocess.run(
        ["bash", "-c", _prelude(repo_root) + after + "apt_get update\n"],
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "TMPDIR": str(tmp_path / "tmp"),
        },
        check=False,
    )
    return done, int(count.read_text())


@pytest.fixture
def tmp_dir(tmp_path):
    (tmp_path / "tmp").mkdir()
    return tmp_path / "tmp"


def test_apt_get_waits_for_a_package_lock_that_debians_daily_run_holds(
    repo_root, tmp_path, tmp_dir
):
    """Right after the first boot, apt-daily.timer may hold the lock of the package lists: the
    script waits for it instead of stopping (found in the review of the server rehearsal)."""
    done, calls = _run_apt_get(repo_root, tmp_path, 2, LOCK)

    assert done.returncode == 0, done.stdout + done.stderr
    assert calls == 3
    assert "apt-get -o DPkg::Lock::Timeout=600 update" in done.stdout
    assert done.stdout.count("the package lock is held") == 2
    assert list(tmp_dir.iterdir()) == []


def test_apt_get_does_not_try_again_after_another_failure(repo_root, tmp_path, tmp_dir):
    done, calls = _run_apt_get(repo_root, tmp_path, 5, OTHER, status=42)

    assert done.returncode == 42
    assert calls == 1
    assert OTHER in done.stdout  # shown, though it went to apt-get's standard error
    assert list(tmp_dir.iterdir()) == []


def test_apt_get_gives_up_when_the_lock_is_held_to_the_end(repo_root, tmp_path, tmp_dir):
    """Sixty tries after the first, then the status of the last one."""
    done, calls = _run_apt_get(repo_root, tmp_path, 10_000, LOCK)

    assert done.returncode == 100
    assert calls == 61
    assert done.stdout.count("the package lock is held") == 60
    assert list(tmp_dir.iterdir()) == []


def test_apt_get_removes_its_file_before_it_returns_not_only_when_the_script_ends(
    repo_root, tmp_path, tmp_dir
):
    """The script calls `apt_get` several times: a file kept until the end would pile up."""
    bin_dir, _ = _failing_apt_get(tmp_path, 0, LOCK)
    process = _bash(
        repo_root,
        tmp_path,
        bin_dir,
        'apt_get update\ntest -z "$(ls "$TMPDIR")"\napt_get install x\ntest -z "$(ls "$TMPDIR")"\n',
        stdout=subprocess.DEVNULL,
    )

    assert process.wait(timeout=30) == 0


def test_apt_get_leaves_no_file_when_the_script_ends_in_the_middle_of_it(
    repo_root, tmp_path, tmp_dir
):
    """`set -e`, a signal or `die` ends the script between two tries: the script's own cleanup
    removes the captured output."""
    done, calls = _run_apt_get(repo_root, tmp_path, 10_000, LOCK, after="sleep() { exit 7; }\n")

    assert done.returncode == 7
    assert calls == 1
    assert list(tmp_dir.iterdir()) == []


def test_apt_get_shows_its_output_while_it_runs(repo_root, tmp_path, tmp_dir):
    """The Docker install takes minutes, and a dpkg prompt must not wait unseen: what apt-get has
    printed reaches the terminal (a pipe here) before it ends, not after."""
    go = tmp_path / "go"
    bin_dir = _apt_get_stub(
        tmp_path,
        'echo "first line"\n'
        'echo "a warning" >&2\n'
        f'i=0; while [ ! -e "{go}" ] && [ "$i" -lt 100 ]; do sleep 0.1; i=$((i + 1)); done\n'
        'echo "last line"\n',
    )
    process = _bash(repo_root, tmp_path, bin_dir, "apt_get install x\n", stdout=subprocess.PIPE)
    assert process.stdout is not None
    fd = process.stdout.fileno()
    seen = b""
    try:
        # apt-get has not ended (it waits for `go`); its first lines must be here within seconds.
        deadline = time.monotonic() + 5
        while b"a warning\n" not in seen and time.monotonic() < deadline:
            if select.select([fd], [], [], 0.2)[0]:
                seen += os.read(fd, 4096)
        assert seen == b"first line\na warning\n"
        assert process.poll() is None
    finally:
        go.write_text("")
        rest = process.stdout.read()
        process.wait(timeout=30)
    assert rest == b"last line\n"
    assert process.returncode == 0
    assert list(tmp_dir.iterdir()) == []


def test_apt_get_writes_to_a_log_file_without_truncating_it(repo_root, tmp_path, tmp_dir):
    """`sudo ./provision-host.sh > provision.log 2>&1`: what the script wrote before and after
    apt-get stays, and apt-get's lines are in between. Reopening standard output as a file
    (`tee /dev/fd/3`, `/dev/stdout`) truncates the log on Linux, where /dev/fd/N opens the file
    again instead of sharing the descriptor; this fails there, not on macOS."""
    bin_dir, _ = _failing_apt_get(tmp_path, 1, LOCK)
    log = tmp_path / "provision.log"
    with log.open("w") as handle:
        process = _bash(
            repo_root,
            tmp_path,
            bin_dir,
            "sleep() { :; }\necho before\napt_get update\necho after\n",
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
        assert process.wait(timeout=30) == 0
    assert log.read_bytes() == (
        b"before\n"
        b"apt-get -o DPkg::Lock::Timeout=600 update\n"
        b"E: Could not get lock /var/lib/apt/lists/lock.\n"
        b"  the package lock is held (Debian's daily apt run?); trying again in 10 s\n"
        b"apt-get -o DPkg::Lock::Timeout=600 update\n"
        b"after\n"
    )
    assert list(tmp_dir.iterdir()) == []


def test_apt_get_works_when_standard_output_is_a_socket(repo_root, tmp_path, tmp_dir):
    """systemd's journal and some SSH sessions give a socket: opening it again as a file fails
    on Linux (`tee` then exits 1 and, with pipefail, a good apt-get counts as a failure)."""
    import socket

    bin_dir, _ = _failing_apt_get(tmp_path, 0, LOCK)
    reader, writer = socket.socketpair()
    with reader, writer:
        process = _bash(
            repo_root,
            tmp_path,
            bin_dir,
            "echo before\napt_get update\necho after\n",
            stdout=writer.fileno(),
        )
        assert process.wait(timeout=30) == 0
        writer.close()
        got = b""
        while chunk := reader.recv(4096):
            got += chunk
    assert got == b"before\napt-get -o DPkg::Lock::Timeout=600 update\nafter\n"
    assert list(tmp_dir.iterdir()) == []


@pytest.mark.parametrize(
    ("fail_times", "message", "status", "expected"),
    [
        (0, LOCK, 100, 0),  # apt-get succeeds: success, not tee's failure
        (5, OTHER, 42, 42),  # its own status, not tee's 1
        (5, LOCK, 100, 100),  # a held lock cannot be seen: no retry, no blind waiting
    ],
)
def test_apt_get_keeps_its_own_status_when_its_output_cannot_be_captured(
    repo_root, tmp_path, tmp_dir, fail_times, message, status, expected
):
    """`tee` cannot write the capture file (a full or read-only temporary directory): with
    `pipefail` alone its failure would hide apt-get's status. It is said, not retried."""
    done, calls = _run_apt_get(
        repo_root,
        tmp_path,
        fail_times,
        message,
        status,
        after='sleep() { :; }\nmktemp() { echo "/nonexistent-directory/capture"; }\n',
    )

    assert done.returncode == expected, done.stdout + done.stderr
    assert calls == 1
    assert "the output of apt-get could not be captured" in done.stderr
    assert "the package lock is held" not in done.stdout


# --- the operating system's own updates (docs/operations.md, "The server's own updates")
DROP_IN = "52cave-unattended-upgrades"
# The owner's decision of 16 December 2026, as the file must read (below its two comment lines).
DROP_IN_SETTINGS = """APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename}-updates,label=Debian";
        "origin=Docker,label=Docker CE";
};
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-WithUsers "true";
Unattended-Upgrade::Automatic-Reboot-Time "05:00";
"""


def _step(output: str, first: str) -> list[str]:
    lines = output.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith(first))
    end = next(n for n, line in enumerate(lines) if n > start and line.startswith("["))
    return lines[start + 1 : end]


def test_dry_run_shows_the_os_updates_step_and_runs_nothing(repo_root, stubs):
    bin_dir, record = stubs

    done = run_script(repo_root, ["--dry-run"], bin_dir)

    assert done.returncode == 0, done.stderr
    step = _step(done.stdout, "[4/9] The operating system's own updates")
    assert step[0] in (
        "  unattended-upgrades: installed",  # a machine that has it (Ubuntu's runner)
        "  would run: apt-get update",
    )
    start = step.index(f"  would write /etc/apt/apt.conf.d/{DROP_IN}:")
    written = [line.removeprefix("    ") for line in step[start + 1 : start + 12]]
    assert written[2:] == DROP_IN_SETTINGS.splitlines()
    assert step[-2:] == [
        "  would run: systemctl enable --now apt-daily.timer",
        "  would run: systemctl enable --now apt-daily-upgrade.timer",
    ]
    assert not record.exists(), f"the dry run called: {record.read_text()}"


class Updates:
    """``unattended_upgrades_step`` of provision-host.sh, run by bash on its own, not as a dry run,
    with ``/etc/apt/apt.conf.d`` a directory of the test. apt-get, dpkg, install and systemctl are
    stubs that record their calls and keep their state in files."""

    def __init__(self, root: Path, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.conf = root / "apt.conf.d"
        self.conf.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.state = root / "state"
        self.state.mkdir()
        self.record = root / "calls"
        state, record = self.state, self.record
        stubs = {
            "apt-get": f'echo "apt-get $*" >> "{record}"\n'
            f'[ "$1" = install ] && echo "install ok installed" > "{state}/status"\nexit 0\n',
            # dpkg-query -W -f='${Status}' PACKAGE, as dpkg's: the status, or failure when dpkg
            # has never heard of the package.
            "dpkg-query": f'[ -e "{state}/status" ] || exit 1\n'
            f'printf %s "$(cat "{state}/status")"\n',
            # install -o OWNER -g GROUP -m MODE SOURCE TARGET, without the owner (not root here).
            "install": f'echo "install $*" >> "{record}"\ncp "$7" "$8" && chmod "$6" "$8"\n',
            "systemctl": 'case "$1" in\n'
            f'  is-enabled) [ -e "{state}/enabled-$3" ] ;;\n'
            f'  enable) echo "systemctl $*" >> "{record}"; : > "{state}/enabled-$3" ;;\n'
            "  *) exit 1 ;;\n"
            "esac\n",
        }
        for name, body in stubs.items():
            stub = self.bin / name
            stub.write_text("#!/bin/sh\n" + body)
            stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    @property
    def drop_in(self) -> Path:
        return self.conf / DROP_IN

    def run(self) -> tuple[list[str], list[str]]:
        script = (self.repo_root / "scripts/provision-host.sh").read_text()
        constants = script[script.index("UNATTENDED_DROP_IN=") : script.index("DRY_RUN=0")]
        function = script[script.index("unattended_upgrades_step() {") :]
        function = function[: function.index("\n}\n") + 3]
        mine = f"{pwd.getpwuid(os.getuid()).pw_name}:{grp.getgrgid(os.getgid()).gr_name}"
        prelude = (
            'set -euo pipefail\nDRY_RUN=0\nunattended_tmp=""\n'
            f"HOST_OWNER={mine}\nAPT_CONF_DIR={self.conf}\n{constants}"
            "say() { printf '%s\\n' \"$*\"; }\n"
            'run() { "$@"; }\n'
            # macOS's stat has no -c: GNU's format (the server's) translated to BSD's.
            "if ! command stat -c %a / >/dev/null 2>&1; then\n"
            "  stat() {\n"
            "    local format=${2//%U/%Su}; format=${format//%G/%Sg}; format=${format//%a/%Lp}\n"
            '    command stat -f "$format" "$3"\n'
            "  }\n"
            "fi\n"
        )
        if self.record.exists():
            self.record.unlink()
        done = subprocess.run(
            ["bash", "-c", prelude + function + "unattended_upgrades_step\n"],
            capture_output=True,
            text=True,
            env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"},
            check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        calls = self.record.read_text().splitlines() if self.record.exists() else []
        return done.stdout.splitlines(), calls


@pytest.fixture
def updates(tmp_path, repo_root):
    return Updates(tmp_path, repo_root)


def test_a_package_removed_but_not_purged_is_installed_again(updates):
    """`apt remove` leaves dpkg's record ("deinstall ok config-files"), which `dpkg -s` takes for
    installed: the watch's alert says to run the provisioning, and that run has to install it."""
    updates.run()
    (updates.state / "status").write_text("deinstall ok config-files")

    output, calls = updates.run()

    assert calls == ["apt-get update", "apt-get install -y unattended-upgrades"]
    assert "  unattended-upgrades: installed" not in output
    assert (updates.state / "status").read_text().strip() == "install ok installed"


def test_it_installs_unattended_upgrades_writes_its_drop_in_and_enables_the_timers(updates):
    debian = updates.conf / "50unattended-upgrades"
    debian.write_text('Unattended-Upgrade::Origins-Pattern { "origin=Debian"; };\n')

    output, calls = updates.run()

    assert calls[:2] == ["apt-get update", "apt-get install -y unattended-upgrades"]
    assert calls[2].startswith("install -o ")
    assert " -m 0644 " in calls[2]
    assert calls[2].endswith(f" {updates.drop_in}")
    assert not Path(calls[2].split()[-2]).exists(), "the temporary file was left"
    assert calls[3:] == [
        "systemctl enable --now apt-daily.timer",
        "systemctl enable --now apt-daily-upgrade.timer",
    ]
    text = updates.drop_in.read_text()
    assert text.splitlines()[0].startswith("// cave_system: written by scripts/provision-host.sh")
    assert text.split("\n", 2)[2] == DROP_IN_SETTINGS
    assert stat.S_IMODE(updates.drop_in.stat().st_mode) == 0o644
    assert debian.read_text() == 'Unattended-Upgrade::Origins-Pattern { "origin=Debian"; };\n'
    assert sorted(path.name for path in updates.conf.iterdir()) == [
        "50unattended-upgrades",
        DROP_IN,
    ]
    assert f"  {updates.drop_in}: written" in output


def test_a_second_run_has_nothing_to_do(updates):
    updates.run()

    output, calls = updates.run()

    assert calls == []
    assert output == [
        "  unattended-upgrades: installed",
        f"  {updates.drop_in}: up to date",
        "  apt-daily.timer: enabled",
        "  apt-daily-upgrade.timer: enabled",
    ]


@pytest.mark.parametrize(
    "change",
    [
        lambda path: path.write_text(path.read_text().replace('"05:00"', '"12:00"')),
        lambda path: path.chmod(0o666),
    ],
    ids=["text", "mode"],
)
def test_a_changed_drop_in_is_put_back(updates, change):
    updates.run()
    change(updates.drop_in)

    _output, calls = updates.run()

    assert len(calls) == 1
    assert calls[0].startswith("install -o ")
    assert updates.drop_in.read_text().split("\n", 2)[2] == DROP_IN_SETTINGS
    assert stat.S_IMODE(updates.drop_in.stat().st_mode) == 0o644


def test_a_timer_switched_off_is_enabled_again(updates):
    updates.run()
    (updates.state / "enabled-apt-daily-upgrade.timer").unlink()

    _output, calls = updates.run()

    assert calls == ["systemctl enable --now apt-daily-upgrade.timer"]


# ------------------------------------------------------------------ a timer the owner disabled
class Timers:
    """``disabled_timers`` and ``enable_units`` of provision-host.sh, run by bash on its own with
    ``/etc/systemd/system`` a directory of the test. ``systemctl`` is a stub that keeps what is
    enabled in files and records every ``enable``."""

    def __init__(self, root: Path, repo_root: Path) -> None:
        self.repo_root = repo_root
        self.system = root / "system"
        self.system.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.state = root / "state"
        self.state.mkdir()
        self.record = root / "calls"
        state, record = self.state, self.record
        body = (
            'case "$1" in\n'
            f'  is-enabled) if [ -e "{state}/enabled-${{!#}}" ]; then echo enabled; exit 0; fi\n'
            f'    if [ -e "{state}/masked-${{!#}}" ]; then echo masked; exit 1; fi\n'
            "    echo disabled; exit 1 ;;\n"
            f'  enable) echo "systemctl $*" >> "{record}"; : > "{state}/enabled-${{!#}}" ;;\n'
            "  *) exit 1 ;;\nesac\n"
        )
        stub = self.bin / "systemctl"
        stub.write_text("#!/bin/bash\n" + body)
        stub.chmod(stub.stat().st_mode | stat.S_IEXEC)

    def installed(self, name: str, *, enabled: bool = False, masked: bool = False) -> None:
        (self.system / name).write_text("[Unit]\n")
        if enabled:
            (self.state / f"enabled-{name}").write_text("")
        if masked:
            (self.state / f"masked-{name}").write_text("")

    def run(self) -> tuple[list[str], list[str]]:
        script = (self.repo_root / "scripts/provision-host.sh").read_text()
        constants = script[script.index("ENABLED_UNITS=") :].splitlines()[0]
        start = script.index("disabled_timers() {")
        end = script.index('say "[8/9]')
        functions = script[start:end]
        prelude = (
            f"set -euo pipefail\nDRY_RUN=0\nSYSTEM_UNITS={self.system}\n{constants}\n"
            "say() { printf '%s\\n' \"$*\"; }\n"
            'run() { "$@"; }\n'
        )
        if self.record.exists():
            self.record.unlink()
        done = subprocess.run(
            [
                "bash",
                "-c",
                prelude + functions + 'kept_off=$(disabled_timers)\nenable_units "$kept_off"\n',
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}"},
            check=False,
        )
        assert done.returncode == 0, done.stdout + done.stderr
        calls = self.record.read_text().splitlines() if self.record.exists() else []
        return done.stdout.splitlines(), calls


@pytest.fixture
def timers(tmp_path, repo_root):
    return Timers(tmp_path, repo_root)


ENABLES = {
    "cave-update.timer": "systemctl enable --now cave-update.timer",
    "cave-backup.timer": "systemctl enable --now cave-backup.timer",
    "cave-recover.service": "systemctl enable cave-recover.service",
    "cave-watch.timer": "systemctl enable --now cave-watch.timer",
    "cave-update-request.path": "systemctl enable --now cave-update-request.path",
    "cave-release-check.timer": "systemctl enable --now cave-release-check.timer",
    "cave-power-guard.timer": "systemctl enable --now cave-power-guard.timer",
}


def test_a_timer_the_owner_disabled_stays_disabled_and_the_run_says_so(timers):
    for name in ENABLES:
        timers.installed(name, enabled=name != "cave-backup.timer")

    out, calls = timers.run()

    assert calls == []
    assert "  cave-backup.timer: disabled, as it was left; not enabled again" in out
    assert "  (to switch it on: sudo systemctl enable --now cave-backup.timer)" in out
    assert "  cave-update.timer: enabled" in out


def test_units_that_are_not_there_yet_are_enabled(timers):
    out, calls = timers.run()

    assert calls == list(ENABLES.values())
    assert not any("disabled, as it was left" in line for line in out)


def test_a_service_and_a_path_unit_are_enabled_whatever_their_state(timers):
    timers.installed("cave-recover.service")
    timers.installed("cave-update-request.path")

    _out, calls = timers.run()

    assert "systemctl enable cave-recover.service" in calls
    assert "systemctl enable --now cave-update-request.path" in calls
    assert "systemctl enable --now cave-update.timer" in calls
