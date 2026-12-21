"""The host's files against the checkout's: ``cave status`` names the installed units and scripts
that differ, ``cave watch`` alerts once (docs/operations.md, "The host's files").

The host is a directory of the test (``Context.host``), a Debian server run by systemd as in
``test_os_updates``; the checkout is the server's, with ``scripts/systemd`` and ``scripts/host``
written into it. A unit that runs as the service user names ``User=cave`` in the checkout and the
checkout's owner on the host, as the provisioning installs it."""

from __future__ import annotations

import json
import os
import stat

import pytest

from cave_ops.commands import _host_files as host_files
from cave_ops.commands import _update_button as button
from cave_ops.lock import Lock

from .test_os_updates import ON, OsHost
from .test_watch import START, headlines

TITLE = "installed units or scripts differ from the checkout's"
BACK = "the host's files are the checkout's again"
ALERTS = {TITLE, BACK}
DAY = 24 * 60
WATCH_UNIT = "[Service]\nUser=cave\nExecStart=/opt/cave/cave watch\n"
BACKUP_UNIT = "[Service]\nExecStart=/opt/cave/cave backup\n"
SCRIPT = "#!/bin/sh\necho guard\n"


@pytest.fixture
def host(host_root, fake_runner):
    found = OsHost(host_root, fake_runner)
    found.debian(settings=ON)
    return found


@pytest.fixture
def receiver(ctx, alert_endpoint, clock):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    ctx.wall = lambda: START + clock.now
    return alert_endpoint


@pytest.fixture
def watch(run_cave, clock):
    origin = []

    def run(minute, code=0):
        if not origin:
            origin.append(clock.now)
        clock.now = max(clock.now, origin[0] + minute * 60.0)
        result = run_cave("watch")
        assert result.code == code, result.err
        return result

    return run


class Release:
    """The checkout's scripts and the host's copies of them."""

    def __init__(self, server, host, ctx):
        self.root, self.host, self.ctx = server.root, host, ctx
        self.user = button.service_user(ctx.paths)

    def released(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def installed_unit(self, name, text):
        """The unit as the provisioning installs it: with the service user's name."""
        self.host.file(
            f"{host_files.SYSTEM_UNITS}/{name}", text.replace("User=cave", f"User={self.user}")
        )

    def unit(self, name, text, installed=None):
        self.released(f"scripts/systemd/{name}", text)
        if installed is not False:
            self.installed_unit(name, text if installed is None else installed)

    def script(self, name, text, installed=None):
        self.released(f"scripts/host/{name}.sh", text)
        if installed is not False:
            self.host.file(f"{host_files.SBIN}/{name}", text if installed is None else installed)


@pytest.fixture
def release(server, host, ctx):
    found = Release(server, host, ctx)
    found.unit("cave-watch.service", WATCH_UNIT)
    found.unit("cave-backup.service", BACKUP_UNIT)
    found.unit("docker.service.d/cave-wait-for-dns.conf", "[Service]\nTimeoutStartSec=0\n")
    found.script("cave-power-guard", SCRIPT)
    return found


def line(result):
    [found] = [row for row in result.out.splitlines() if row.startswith("Host files:")]
    return found.split(":", 1)[1].strip()


def alerts(receiver):
    return [title for title in headlines(receiver) if title in ALERTS]


# ---------------------------------------------------------------------------------- the status
def test_status_says_that_what_is_installed_is_the_checkouts(run_cave, release):
    result = run_cave("status")

    assert line(result) == "the installed units and scripts are the checkout's (4 compared)"
    assert result.code == 0


def test_status_names_a_unit_a_drop_in_and_a_script_that_differ(run_cave, release):
    release.installed_unit("cave-backup.service", BACKUP_UNIT + "After=old.service\n")
    release.host.file(f"{host_files.SYSTEM_UNITS}/docker.service.d/cave-wait-for-dns.conf", "x\n")
    release.host.file(f"{host_files.SBIN}/cave-power-guard", SCRIPT + "# old\n")

    text = line(run_cave("status"))

    assert text.startswith(
        "3 of 4 installed differ from the checkout's: cave-backup.service, "
        "docker.service.d/cave-wait-for-dns.conf, cave-power-guard. "
    )
    assert "sudo /opt/cave/scripts/provision-host.sh" in text
    assert "cave-watch.service" not in text


def test_a_status_with_differences_still_exits_with_the_stacks_status(run_cave, release):
    release.installed_unit("cave-backup.service", "old\n")

    assert run_cave("status").code == 0


def test_a_unit_is_compared_as_the_provisioning_installs_it(run_cave, release):
    """The service user's name is not a difference; another name is."""
    assert line(run_cave("status")).startswith("the installed")

    release.host.file(
        f"{host_files.SYSTEM_UNITS}/cave-watch.service",
        WATCH_UNIT.replace("User=cave", "User=somebody-else-entirely"),
    )

    assert "1 of 4 installed differ from the checkout's: cave-watch.service" in line(
        run_cave("status")
    )


def test_a_file_that_is_not_installed_is_not_compared(run_cave, release):
    """The Bluetooth drop-in is installed only when the owner asked for it."""
    release.unit("bluetooth.service.d/cave-passive-scanning.conf", "[Service]\n", installed=False)
    release.script("cave-bluetooth", SCRIPT, installed=False)

    assert line(run_cave("status")) == (
        "the installed units and scripts are the checkout's (4 compared)"
    )


def test_a_file_that_changed_with_the_release_is_named_as_soon_as_the_checkout_has_it(
    run_cave, release
):
    release.released("scripts/systemd/cave-backup.service", BACKUP_UNIT + "After=new.service\n")

    assert "1 of 4 installed differ from the checkout's: cave-backup.service" in line(
        run_cave("status")
    )


def test_an_earlier_release_timer_the_update_renews_is_not_named(run_cave, release):
    """As for the Install button: ``cave update`` renews it itself, so until then it counts."""
    name = button.CHECK_TIMER
    release.unit(name, "[Timer]\nOnCalendar=*:0/15\n", installed=False)
    release.installed_unit(name, button.EARLIER_UNITS[name][0])

    assert line(run_cave("status")).startswith("the installed units and scripts are")


def test_a_link_in_place_of_an_installed_file_differs_and_is_not_followed(
    run_cave, release, tmp_path
):
    target = tmp_path / "elsewhere.service"
    target.write_text(BACKUP_UNIT)
    installed = release.host.root / host_files.SYSTEM_UNITS / "cave-backup.service"
    installed.unlink()
    installed.symlink_to(target)

    assert "1 of 4 installed differ from the checkout's: cave-backup.service" in line(
        run_cave("status")
    )


def test_a_directory_in_place_of_an_installed_script_differs(run_cave, release):
    installed = release.host.root / host_files.SBIN / "cave-power-guard"
    installed.unlink()
    installed.mkdir()

    assert "cave-power-guard" in line(run_cave("status"))


def test_a_file_the_reader_may_not_read_is_said_and_names_nothing(run_cave, release):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    installed = release.host.root / host_files.SYSTEM_UNITS / "cave-backup.service"
    installed.chmod(0)
    try:
        text = line(run_cave("status"))
    finally:
        installed.chmod(stat.S_IRUSR | stat.S_IWUSR)

    assert text.startswith("could not be compared")


def test_without_debian_and_systemd_there_is_no_line(run_cave, release):
    (release.host.root / "etc/os-release").write_text("ID=fedora\n")

    assert "Host files" not in run_cave("status").out


# ------------------------------------------------------------------------------- the watch
def test_the_watch_alerts_once_that_files_differ_and_once_when_they_do_not(
    run_cave, receiver, watch, release
):
    watch(0)
    release.installed_unit("cave-backup.service", "old\n")
    for minute in (5, 10, 15, 20):
        result = watch(minute)

    assert alerts(receiver) == [TITLE]
    assert "Host files: 1 of 4 installed differ" in result.out
    assert "Host files: 1 of 4 installed differ" in result.out

    release.installed_unit("cave-backup.service", BACKUP_UNIT)
    watch(25)
    watch(30)

    assert alerts(receiver) == [TITLE, BACK]


def test_a_second_difference_while_the_first_is_open_is_not_alerted_again(
    run_cave, receiver, watch, release
):
    release.installed_unit("cave-backup.service", "old\n")
    watch(0)
    release.host.file(f"{host_files.SBIN}/cave-power-guard", "old\n")
    watch(5)

    assert alerts(receiver) == [TITLE]


def test_the_alert_names_the_files_and_the_command(run_cave, receiver, watch, release):
    release.installed_unit("cave-backup.service", "old\n")

    watch(0)

    [message] = [item for item in receiver.received if TITLE in item.headers.get("Title", "")]
    assert "cave-backup.service" in message.body
    assert "sudo /opt/cave/scripts/provision-host.sh" in message.body


def test_a_run_that_could_not_compare_alerts_nothing_and_does_not_close_an_alert(
    run_cave, receiver, watch, release
):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    release.installed_unit("cave-backup.service", "old\n")
    watch(0)
    installed = release.host.root / host_files.SYSTEM_UNITS / "cave-watch.service"
    installed.chmod(0)
    try:
        watch(5)
    finally:
        installed.chmod(stat.S_IRUSR | stat.S_IWUSR)

    assert alerts(receiver) == [TITLE]


def test_the_memory_keeps_when_it_was_alerted(run_cave, receiver, watch, release, ctx):
    release.installed_unit("cave-backup.service", "old\n")

    watch(0)

    assert json.loads(ctx.paths.watch_record.read_text())["host_alerted"] == START


def test_where_it_does_not_apply_the_watch_says_nothing_of_it(run_cave, receiver, watch, release):
    (release.host.root / "etc/os-release").write_text("ID=fedora\n")
    release.installed_unit("cave-backup.service", "old\n")

    result = watch(0)

    assert alerts(receiver) == []
    assert "Host files" not in result.out


def test_the_watch_says_nothing_while_a_command_holds_the_lock(receiver, watch, release, ctx):
    """An update moves the checkout first and the host's files stay where they were."""
    release.installed_unit("cave-backup.service", "old\n")

    with Lock(ctx.paths.lock_file, "update"):
        watch(0)
    assert receiver.received == []

    watch(5)
    assert alerts(receiver) == [TITLE]
