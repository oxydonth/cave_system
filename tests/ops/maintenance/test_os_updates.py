"""The server's own operating-system updates: ``cave watch`` alerts when they are stuck, ``cave
status`` shows a line (docs/operations.md, "The server's own updates").

The host's files are a directory of the test (``host_root``, ``Context.host``): ``OsHost`` makes it
a Debian server run by systemd and sets the times of unattended-upgrades' stamp, of
``/var/run/reboot-required`` and of the boot. ``apt-config`` is the fake runner's. The server is the
fake one of ``conftest.py``; each ``watch(minute)`` is a run of the watch that many minutes after
the first, whose wall clock is ``START`` (``test_watch``)."""

from __future__ import annotations

import json
import os
import stat

import pytest

from cave_ops import alert
from cave_ops.commands import _os_updates as os_updates

from .test_watch import START, headlines

HOUR = 60
"""Minutes."""
DAY = 24 * HOUR
OS_HEADLINES = {
    "a reboot is pending for 3 days",
    "the pending reboot was made",
    "OS updates are not switched on",
    "no OS updates for 3 days",
    "OS updates run again",
}
ON = "LISTS='1'\nUPGRADE='1'\n"


class OsHost:
    """The host's files below ``root``, as ``look`` reads them; times in seconds after ``START``."""

    def __init__(self, root, fake_runner):
        self.root = root
        self.fake = fake_runner

    def file(self, relative, text="", at=None):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if at is not None:
            os.utime(path, (START + at, START + at))
        return path

    def debian(self, *, installed=True, settings=ON, booted=-DAY * 60.0):
        self.file("etc/os-release", 'PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nID=debian\n')
        (self.root / "run/systemd/system").mkdir(parents=True)
        if installed:
            self.file("usr/bin/unattended-upgrade", "#!/usr/bin/python3\n")
        self.fake.on(["apt-config", "shell"], out=settings)
        self.boot(booted)

    def boot(self, at):
        self.file("proc/stat", f"cpu  1 2 3 4\nbtime {int(START + at)}\nprocesses 9\n")

    def ran(self, at):
        """unattended-upgrade finished a run ``at`` seconds after ``START``."""
        self.file(os_updates.STAMP, at=at)

    def reboot_required(self, at, packages=("linux-image-6.12.63+deb13-amd64",)):
        self.file(os_updates.REBOOT, "*** System restart required ***\n", at=at)
        self.file(os_updates.REBOOT_PACKAGES, "".join(f"{name}\n" for name in packages))

    def rebooted(self, at):
        (self.root / os_updates.REBOOT).unlink()
        (self.root / os_updates.REBOOT_PACKAGES).unlink()
        self.boot(at)


@pytest.fixture
def host(host_root, fake_runner):
    return OsHost(host_root, fake_runner)


@pytest.fixture
def receiver(ctx, alert_endpoint, clock):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    ctx.wall = lambda: START + clock.now
    return alert_endpoint


@pytest.fixture
def watch(run_cave, clock):
    """``watch(minute)``: a run of the watch that many minutes after the first one."""
    origin = []

    def run(minute, code=0):
        if not origin:
            origin.append(clock.now)
        clock.now = max(clock.now, origin[0] + minute * 60.0)
        result = run_cave("watch")
        assert result.code == code, result.err
        return result

    return run


def hourly(watch, start, end, running=None):
    """Runs every hour from minute ``start`` to ``end``; the output of the last. With ``running``
    (an ``OsHost``), unattended-upgrades finishes a run every morning, at the run at 06:00."""
    result = None
    for minute in range(start, end + 1, HOUR):
        if running is not None and minute % DAY == 6 * HOUR:
            running.ran(minute * 60.0)
        result = watch(minute)
    return result


def os_alerts(receiver):
    return [headline for headline in headlines(receiver) if headline in OS_HEADLINES]


def body_of(receiver, headline):
    """The body of the last alert with ``headline``: others may arrive in the same run."""
    pairs = zip(headlines(receiver), receiver.received, strict=True)
    return [one.body for said, one in pairs if said == headline][-1]


def os_line(output):
    [line] = [line for line in output.splitlines() if line.startswith("OS updates:")]
    return line


def status_line(run_cave):
    lines = run_cave("status").out.splitlines()
    [line] = [line for line in lines if line.startswith("OS updates:")]
    return line.split(":", 1)[1].strip()


# ------------------------------------------------------------------------- where it applies
def test_off_debian_nothing_is_asked_said_or_alerted(server, receiver, watch, fake_runner, host):
    """A development machine, a container: no os-release of Debian, or no systemd."""
    host.file("etc/os-release", "ID=fedora\n")
    (host.root / "run/systemd/system").mkdir(parents=True)

    result = hourly(watch, 0, 5 * DAY)

    assert os_alerts(receiver) == []
    assert "OS updates" not in result.out
    assert not fake_runner.ran("apt-config")


def test_debian_without_systemd_is_not_watched(server, receiver, watch, fake_runner, host):
    host.file("etc/os-release", "ID=debian\n")

    hourly(watch, 0, 4 * DAY)

    assert os_alerts(receiver) == []
    assert not fake_runner.ran("apt-config")


def test_status_says_where_it_is_not_watched(server, run_cave, host):
    assert status_line(run_cave) == (
        "not watched here (Debian or Raspberry Pi OS with systemd only)"
    )


# --------------------------------------------------------------------------- a healthy server
def test_a_healthy_server_is_quiet_for_days(server, receiver, watch, host):
    """A run every morning, a reboot asked for and made the next night: no alert."""
    host.debian()
    host.ran(-6 * 3600.0)
    for day in range(6):
        host.ran(day * 86400.0)
        if day == 2:
            host.reboot_required(day * 86400.0)
        if day == 3:
            host.rebooted(day * 86400.0)
        result = hourly(watch, day * DAY, (day + 1) * DAY - HOUR)

    assert os_alerts(receiver) == []
    assert os_line(result.out) == (
        f"OS updates: switched on; last run {os_updates.when(START + 5 * 86400.0)} "
        "(23 h ago); no reboot pending."
    )


def test_a_new_server_without_a_run_yet_is_quiet_until_its_first(server, receiver, watch, host):
    host.debian()

    result = watch(0)
    assert os_line(result.out) == "OS updates: switched on; no run recorded yet; no reboot pending."
    hourly(watch, HOUR, 5 * DAY, running=host)

    assert os_alerts(receiver) == []


# ------------------------------------------------------------------------ a pending reboot
def test_a_reboot_pending_for_three_days_is_alerted_once_and_its_reboot_once(
    server, receiver, watch, host, run_cave
):
    host.debian()
    host.reboot_required(0.0, ("linux-image-6.12.63+deb13-amd64", "libc6"))

    hourly(watch, 0, 3 * DAY, running=host)
    assert os_alerts(receiver) == [], "alerted before three days"
    hourly(watch, 3 * DAY + HOUR, 4 * DAY, running=host)
    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]
    body = body_of(receiver, "a reboot is pending for 3 days")
    assert f"since {os_updates.when(START)}" in body
    assert "the automatic reboot at 05:00 did not happen" in body
    assert "linux-image" not in body  # fixed words only (4.5): the packages are in the status
    assert status_line(run_cave).endswith(
        f"reboot pending since {os_updates.when(START)} for linux-image-6.12.63+deb13-amd64, libc6"
    )
    assert "A reboot is pending for 3 days: alerted already." in watch(4 * DAY + HOUR).out

    host.rebooted(4 * 86400.0 + 2 * 3600.0)
    hourly(watch, 4 * DAY + 3 * HOUR, 6 * DAY, running=host)

    assert os_alerts(receiver) == [
        "a reboot is pending for 3 days",
        "the pending reboot was made",
    ]


def test_a_newer_update_asking_again_is_no_reboot(server, receiver, watch, host):
    """The file is written again by the next update that asks for a reboot, while the machine has
    not rebooted: the alert stays open, without an all-clear."""
    host.debian()
    host.reboot_required(0.0)
    hourly(watch, 0, 3 * DAY + HOUR, running=host)
    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]

    host.reboot_required(3 * 86400.0 + 2 * 3600.0, ("linux-image-6.12.64+deb13-amd64",))
    hourly(watch, 3 * DAY + 3 * HOUR, 5 * DAY, running=host)

    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]


def test_without_a_boot_time_the_alert_stays_until_the_file_is_gone(server, receiver, watch, host):
    """``/proc/stat`` gives no boot time: the alert is neither cleared while the file is there
    (which would alternate alert and all-clear every run) nor kept once it is gone."""
    host.debian()
    host.file("proc/stat", "cpu  1 2 3 4\n")
    host.reboot_required(0.0)

    hourly(watch, 0, 5 * DAY, running=host)
    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]

    (host.root / os_updates.REBOOT).unlink()
    hourly(watch, 5 * DAY + HOUR, 6 * DAY, running=host)

    assert os_alerts(receiver) == ["a reboot is pending for 3 days", "the pending reboot was made"]


def test_after_a_reboot_a_reboot_pending_anew_is_alerted_anew(server, receiver, watch, host):
    host.debian()
    host.reboot_required(0.0)
    hourly(watch, 0, 3 * DAY + HOUR, running=host)
    host.rebooted(3 * 86400.0 + 2 * 3600.0)
    host.reboot_required(3 * 86400.0 + 3 * 3600.0)
    hourly(watch, 3 * DAY + 3 * HOUR, 7 * DAY, running=host)

    assert os_alerts(receiver) == [
        "a reboot is pending for 3 days",
        "the pending reboot was made",
        "a reboot is pending for 3 days",
    ]


def test_a_reboot_pending_from_before_the_watch_looked_waits_three_days_more(
    server, receiver, watch, host
):
    """The first release with this watch on a server that has waited for a reboot for a week: the
    automatic reboot gets its chance first."""
    host.debian()
    host.reboot_required(-7 * 86400.0)

    hourly(watch, 0, 3 * DAY, running=host)
    assert os_alerts(receiver) == []
    hourly(watch, 3 * DAY + HOUR, 3 * DAY + HOUR, running=host)

    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]
    assert f"since {os_updates.when(START - 7 * 86400.0)}" in body_of(
        receiver, "a reboot is pending for 3 days"
    )


# ------------------------------------------------------------------------- updates that stop
def test_no_run_for_three_days_is_alerted_once_and_the_next_run_once(server, receiver, watch, host):
    host.debian()
    host.ran(0.0)

    hourly(watch, 0, 3 * DAY)
    assert os_alerts(receiver) == []
    watch(3 * DAY + HOUR)
    assert os_alerts(receiver) == ["no OS updates for 3 days"]
    body = body_of(receiver, "no OS updates for 3 days")
    assert f"the last on {os_updates.when(START)}" in body
    assert "journalctl -u apt-daily-upgrade.service" in body
    hourly(watch, 3 * DAY + 2 * HOUR, 4 * DAY)
    assert os_alerts(receiver) == ["no OS updates for 3 days"]

    host.ran(4 * 86400.0 + 1800.0)
    hourly(watch, 4 * DAY + HOUR, 5 * DAY)

    assert os_alerts(receiver) == ["no OS updates for 3 days", "OS updates run again"]


def test_no_run_at_all_is_alerted_three_days_after_the_watch_began(server, receiver, watch, host):
    host.debian()

    hourly(watch, 0, 3 * DAY)
    assert os_alerts(receiver) == []
    watch(3 * DAY + HOUR)

    assert os_alerts(receiver) == ["no OS updates for 3 days"]
    assert "none since cave watch began to look" in body_of(receiver, "no OS updates for 3 days")


def test_the_first_release_with_this_watch_counts_from_its_first_run(
    server, receiver, watch, host, ctx
):
    """A server whose watch has run for weeks, with an old stamp: its memory has ``watching`` but
    no ``os_watching``, which starts now."""
    host.debian()
    host.ran(-20 * 86400.0)
    alert.save_memory(ctx.paths, alert.Memory(last=START - 300.0, watching=START - 30 * 86400.0))

    hourly(watch, 0, 3 * DAY)
    assert os_alerts(receiver) == []
    watch(3 * DAY + HOUR)

    assert os_alerts(receiver) == ["no OS updates for 3 days"]


def test_a_server_switched_on_after_a_long_break_starts_the_count_afresh(
    server, receiver, watch, host
):
    """Off for a week: the stamp is old, the timers catch up within the hour."""
    host.debian()
    host.ran(0.0)
    hourly(watch, 0, DAY)

    hourly(watch, 8 * DAY, 9 * DAY)
    assert os_alerts(receiver) == []
    hourly(watch, 9 * DAY + HOUR, 11 * DAY + HOUR)

    assert os_alerts(receiver) == ["no OS updates for 3 days"]


# --------------------------------------------------------------------------- not switched on
def test_not_installed_is_alerted_at_once_and_once(server, receiver, watch, host, fake_runner):
    host.debian(installed=False)

    result = watch(0)
    hourly(watch, HOUR, DAY)

    assert os_alerts(receiver) == ["OS updates are not switched on"]
    body = receiver.received[0].body
    assert "unattended-upgrades is not installed" in body
    assert "sudo /opt/cave/scripts/provision-host.sh" in body
    assert os_line(result.out).startswith(
        "OS updates: NOT switched on: unattended-upgrades is not installed "
        "(sudo /opt/cave/scripts/provision-host.sh switches them on)"
    )
    assert not fake_runner.ran("apt-config")

    # The provisioning ran: installed and on, and the next morning's run finished.
    host.file("usr/bin/unattended-upgrade")
    hourly(watch, DAY + HOUR, 2 * DAY)
    assert os_alerts(receiver) == ["OS updates are not switched on"], "cleared before a run"
    host.ran(2 * 86400.0 + 600.0)
    hourly(watch, 2 * DAY + HOUR, 3 * DAY)

    assert os_alerts(receiver) == ["OS updates are not switched on", "OS updates run again"]


def test_no_all_clear_while_apt_config_does_not_answer(server, receiver, watch, host, fake_runner):
    """A run finished after the alert, but whether the updates are still switched on is not known:
    the all-clear waits until apt-config answers."""
    host.debian()
    host.ran(0.0)
    hourly(watch, 0, 3 * DAY + HOUR)
    assert os_alerts(receiver) == ["no OS updates for 3 days"]

    fake_runner.on(["apt-config"], rc=100, err="E: Opening /etc/apt/apt.conf.d/99x: denied\n")
    host.ran(3 * 86400.0 + 2 * 3600.0)
    hourly(watch, 3 * DAY + 3 * HOUR, 3 * DAY + 6 * HOUR)
    assert os_alerts(receiver) == ["no OS updates for 3 days"]

    fake_runner.on(["apt-config"], out=ON)
    watch(3 * DAY + 7 * HOUR)

    assert os_alerts(receiver) == ["no OS updates for 3 days", "OS updates run again"]


@pytest.mark.parametrize(
    ("settings", "named"),
    [
        ("LISTS='1'\nUPGRADE='0'\n", "APT::Periodic::Unattended-Upgrade"),
        ("LISTS='0'\nUPGRADE='1'\n", "APT::Periodic::Update-Package-Lists"),
        ("LISTS='1'\n", "APT::Periodic::Unattended-Upgrade"),
        ("", "APT::Periodic::Update-Package-Lists"),
    ],
)
def test_a_switch_that_is_off_is_alerted(server, receiver, watch, host, settings, named):
    host.debian(settings=settings)
    host.ran(-3600.0)

    watch(0)

    assert os_alerts(receiver) == ["OS updates are not switched on"]
    assert f"{named} is not switched on" in receiver.received[0].body


def test_apt_config_asked_with_its_switches_and_a_time_limit(
    server, receiver, watch, host, fake_runner
):
    """``Enable`` unset is on, as for apt.systemd.daily; a hung apt-config cannot hold the watch
    up beyond its limit."""
    host.debian(settings="LISTS='always'\nUPGRADE='1d'\n")
    host.ran(-3600.0)

    watch(0)

    assert os_alerts(receiver) == []
    [call] = fake_runner.matching("apt-config")
    assert call.args == (
        "apt-config",
        "shell",
        "ENABLE",
        "APT::Periodic::Enable",
        "LISTS",
        "APT::Periodic::Update-Package-Lists",
        "UPGRADE",
        "APT::Periodic::Unattended-Upgrade",
    )
    assert call.timeout == os_updates.APT_CONFIG_TIMEOUT == 30.0


def test_periodic_switched_off_as_a_whole_is_alerted(server, receiver, watch, host):
    """``APT::Periodic::Enable "0"`` makes apt.systemd.daily end at once, whatever the others
    say."""
    host.debian(settings="ENABLE='0'\nLISTS='1'\nUPGRADE='1'\n")
    host.ran(-3600.0)

    watch(0)

    assert os_alerts(receiver) == ["OS updates are not switched on"]
    assert "APT::Periodic::Enable is 0" in receiver.received[0].body


# ---------------------------------------------------------------------- what cannot be read
def test_apt_config_failing_alerts_nothing_and_says_so(server, receiver, watch, host, fake_runner):
    host.debian()
    host.ran(-3600.0)
    fake_runner.on(["apt-config"], rc=100, err="E: Syntax error /etc/apt/apt.conf.d/99x:3\n")

    result = watch(0)
    hourly(watch, HOUR, DAY)

    assert os_alerts(receiver) == []
    assert os_line(result.out) == (
        f"OS updates: last run {os_updates.when(START - 3600.0)} (1 h ago); no reboot pending; "
        "apt-config could not be asked (E: Syntax error /etc/apt/apt.conf.d/99x:3)."
    )


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_files_that_cannot_be_read_alert_nothing(server, receiver, watch, host):
    host.debian()
    host.ran(-10 * 86400.0)
    host.reboot_required(-10 * 86400.0)
    periodic = host.root / os_updates.STAMP
    run_dir = host.root / os_updates.REBOOT
    for directory in (periodic.parent, run_dir.parent):
        directory.chmod(0)
    try:
        result = hourly(watch, 0, 4 * DAY)
    finally:
        for directory in (periodic.parent, run_dir.parent):
            directory.chmod(stat.S_IRWXU)

    assert os_alerts(receiver) == []
    assert "/var/lib/apt/periodic/upgrade-stamp could not be read" in os_line(result.out)
    assert "/var/run/reboot-required could not be read" in os_line(result.out)


def test_odd_files_do_not_stop_the_watch(server, receiver, watch, host):
    host.debian()
    host.file("proc/stat", "btime soon\n")
    host.file(os_updates.REBOOT, "", at=-5 * 86400.0)
    (host.root / os_updates.REBOOT_PACKAGES).write_bytes(b"\xff\xfe\x00bad\n\n" + b"x" * 100_000)
    host.file("etc/os-release", 'ID="debian"\nID_LIKE=\n=\nnonsense\n')
    host.ran(0.0)

    hourly(watch, 0, 3 * DAY + HOUR, running=host)

    assert os_alerts(receiver) == ["a reboot is pending for 3 days"]


def test_a_failure_in_looking_does_not_stop_the_watch(
    server, receiver, watch, host, fake_runner, monkeypatch
):
    """Whatever goes wrong (here apt-config cannot be started at all): said, nothing alerted, and
    the stack's incident is still alerted after its 15 minutes."""
    host.debian()

    def refuse(call):
        raise PermissionError(13, "Permission denied", "apt-config")

    fake_runner.on(["apt-config"], side_effect=refuse)
    server.stack.running = None

    results = [watch(minute) for minute in range(0, 16, 5)]

    assert "could not be looked at: PermissionError" in results[0].err
    assert headlines(receiver) == ["the stack is stopped"]


def test_a_failure_after_looking_does_not_stop_the_watch_or_the_status(
    server, receiver, watch, host, monkeypatch, run_cave
):
    """The guard covers the whole check, not only the reading: here deciding what is due fails,
    and in the status the line itself."""
    host.debian()

    def fail(*args, **kwargs):
        raise OverflowError("timestamp out of range")

    monkeypatch.setattr(os_updates, "stuck", fail)
    monkeypatch.setattr(os_updates, "describe", fail)
    server.stack.running = None

    results = [watch(minute) for minute in range(0, 16, 5)]

    assert "could not be looked at: OverflowError" in results[0].err
    assert headlines(receiver) == ["the stack is stopped"]
    result = run_cave("status")
    assert "OS updates:   could not be looked at: OverflowError" in result.out
    assert "Last backup:" in result.out


# ------------------------------------------------------------------ a memory that is not written
def test_while_the_memory_cannot_be_written_a_due_alert_repeats_and_nothing_clears(
    server, receiver, watch, host, ctx
):
    host.debian()
    host.reboot_required(-4 * 86400.0)
    watch(0)  # the reboot counts from the watch's first run: not due yet
    assert os_alerts(receiver) == []
    record = ctx.paths.watch_record
    record.unlink()
    record.mkdir()  # cannot be replaced by a file: the memory cannot be written

    watch(5, code=1)
    watch(10, code=1)

    assert os_alerts(receiver) == ["a reboot is pending for 3 days"] * 2
    assert "this repeats every five minutes" in body_of(receiver, "a reboot is pending for 3 days")


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes into any directory")
def test_while_the_memory_cannot_be_written_no_all_clear_goes_out(
    server, receiver, watch, host, ctx
):
    """Both alerts open, then the memory can be read but not written (its directory read-only)
    and both conditions end: no all-clear while it lasts (it would go out every five minutes);
    once it can be written again, one each."""
    host.debian()
    host.reboot_required(0.0)
    hourly(watch, 0, 3 * DAY + HOUR)
    assert os_alerts(receiver) == ["a reboot is pending for 3 days", "no OS updates for 3 days"]
    directory = ctx.paths.watch_record.parent
    host.rebooted(3 * 86400.0 + 2 * 3600.0)
    host.ran(3 * 86400.0 + 3 * 3600.0)
    directory.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        for minute in range(3 * DAY + 4 * HOUR, 3 * DAY + 5 * HOUR, 5):
            watch(minute, code=1)
    finally:
        directory.chmod(stat.S_IRWXU)
    assert os_alerts(receiver) == ["a reboot is pending for 3 days", "no OS updates for 3 days"]

    watch(3 * DAY + 5 * HOUR)
    watch(3 * DAY + 5 * HOUR + 5)

    assert sorted(os_alerts(receiver)[2:]) == [
        "OS updates run again",
        "the pending reboot was made",
    ]


def test_while_the_memory_cannot_be_written_no_run_recorded_alerts_nothing(
    server, receiver, watch, host, ctx
):
    host.debian()
    record = ctx.paths.watch_record
    record.parent.mkdir(parents=True, exist_ok=True)
    record.mkdir()

    for minute in (0, 4 * DAY):
        watch(minute, code=1)

    assert os_alerts(receiver) == []


def test_the_memory_keeps_what_was_alerted(server, receiver, watch, host, ctx):
    host.debian(installed=False)
    host.reboot_required(-4 * 86400.0)
    hourly(watch, 0, 3 * DAY + HOUR)

    memory = json.loads(ctx.paths.watch_record.read_text())

    assert memory["os_watching"] == START
    assert memory["reboot_alerted"] == START + 3 * 86400.0 + 3600.0
    assert memory["os_updates_alerted"] == START


# ---------------------------------------------------------------------------- cave status
def test_status_names_the_last_run_and_the_reboot_with_its_packages(
    server, run_cave, host, ctx, clock
):
    host.debian()
    host.ran(-2 * 3600.0)
    host.reboot_required(-3600.0, [f"package-{n}" for n in range(10)])
    ctx.wall = lambda: START + clock.now

    assert status_line(run_cave) == (
        f"switched on; last run {os_updates.when(START - 7200.0)} (2 h ago); reboot pending since "
        f"{os_updates.when(START - 3600.0)} for package-0, package-1, package-2, package-3, "
        "package-4, package-5, package-6, package-7 and 2 more"
    )


def test_status_does_not_change_its_exit_status(server, run_cave, host):
    host.debian(installed=False)

    result = run_cave("status")

    assert result.code == 0
    assert "NOT switched on: unattended-upgrades is not installed" in status_line(run_cave)
