"""Issue #167 (the architecture review's findings F3.5 to F3.7): a backup that fails or degrades is
reported, ``cave watch`` alerts when no backup was made for two nights, a restore that ends "not
healthy" can be undone, the restore checks the applied copies it puts in place, and the checkout's
``compose.override.yaml`` is in the archive and comes back with the restore.

The server is the fake one of ``conftest.py``: real state, Git and archives, Docker faked, the
wall clock the fake clock (``receiver``)."""

from __future__ import annotations

import io
import json
import os
import shutil
import stat
import tarfile

import pytest

from cave_ops import alert, records
from cave_ops.commands import _archives, _server, _update_state, restore

from .test_backup import archives, make_database, new_host
from .test_watch import START, headlines

FIRST = "v2026.11.14.1"
HOUR = 3600.0
OVERRIDE = "compose.override.yaml"


@pytest.fixture
def backups(ctx, tmp_path):
    """``CAVE_BACKUP_DIR`` of the test, as in ``test_backup``."""
    directory = tmp_path / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(directory)
    return directory


@pytest.fixture
def receiver(ctx, alert_endpoint, clock):
    """``CAVE_ALERT_URL`` set to the local receiver, and the wall clock the fake clock from
    ``START``, as in ``test_watch``."""
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    ctx.wall = lambda: START + clock.now
    return alert_endpoint


@pytest.fixture
def watch(run_cave, clock):
    """``watch(minute)``: a run of the watch that many minutes after the first one, as in
    ``test_watch``."""
    origin = []

    def run(minute, code=0):
        if not origin:
            origin.append(clock.now)
        clock.now = max(clock.now, origin[0] + minute * 60.0)
        result = run_cave("watch")
        assert result.code == code, result.err
        return result

    return run


def marker(server):
    return server.data / ".cave" / "ops" / "restore.json"


def written(path, when):
    """Make ``path`` look written at ``when`` (seconds since the epoch)."""
    os.utime(path, (when, when))


# ------------------------------------------------------------------------- backup: reported
def test_an_unusable_value_in_env_is_notified_and_alerted(
    server, run_cave, backups, ctx, receiver, notifications
):
    """F3.5: the settings were read before the part that turns a failure into a notification and
    an alert, so the nightly run ended with a line in the journal only."""
    ctx.env["CAVE_BACKUP_KEEP"] = "fourteen"

    result = run_cave("backup")

    assert result.code == 1
    assert notifications() == [
        "The backup failed: CAVE_BACKUP_KEEP=fourteen in .env must be a whole number of at least "
        "1. No new archive was written; older ones are kept."
    ]
    assert headlines(receiver) == ["backup failed"]
    assert "fourteen" not in receiver.received[0].body  # fixed words only (4.5)
    assert not backups.exists()


def test_a_database_archived_as_it_is_is_alerted(server, run_cave, backups, receiver):
    """F3.5: the outcome's message is a warning, so it goes out as an alert too (concept 4.5); the
    archive is written all the same."""
    damaged = "homeassistant/home-assistant_v2.db.corrupt.2026-11-15T03:00:00"
    (server.data / damaged).write_bytes(b"SQLite format 3\x00" + b"garbage" * 100)

    result = run_cave("backup")

    assert result.code == 0
    assert len(archives(backups)) == 1
    assert f"WARNING: {damaged} could not be read" in result.err
    assert headlines(receiver) == ["backup with an unreadable database"]
    assert damaged not in receiver.received[0].body


def test_a_backup_without_a_warning_sends_no_alert(server, run_cave, backups, receiver):
    make_database(server.data / "homeassistant/home-assistant_v2.db")

    assert run_cave("backup").code == 0
    assert receiver.received == []


# ----------------------------------------------------------------- backup: the override file
def test_the_override_file_is_archived_beside_env(server, run_cave, backups):
    text = "services:\n  zigbee2mqtt:\n    devices:\n      - /dev/serial/by-id/usb-x:/dev/ttyACM0\n"
    (server.root / OVERRIDE).write_text(text)
    (server.root / OVERRIDE).chmod(0o640)

    assert run_cave("backup").code == 0

    [archive] = archives(backups)
    with tarfile.open(archive) as tar:
        member = tar.getmember(OVERRIDE)
        assert member.isreg()
        assert member.mode == 0o640
        assert tar.extractfile(member).read().decode() == text
        manifest = json.loads(tar.extractfile("manifest.json").read())
    assert manifest["compose_override"] == "file"


def test_an_override_link_into_the_checkout_is_archived_as_the_link(server, run_cave, backups):
    """The Bluetooth guide's link: archived as a link, not as what it points to."""
    (server.root / "compose.bluetooth.yaml").write_text("services: {}\n")
    (server.root / OVERRIDE).symlink_to("compose.bluetooth.yaml")

    assert run_cave("backup").code == 0

    [archive] = archives(backups)
    with tarfile.open(archive) as tar:
        member = tar.getmember(OVERRIDE)
        manifest = json.loads(tar.extractfile("manifest.json").read())
    assert member.issym()
    assert member.linkname == "compose.bluetooth.yaml"
    assert manifest["compose_override"] == "link"


def test_an_override_link_out_of_the_checkout_is_left_out_and_named(
    server, run_cave, backups, tmp_path, notifications
):
    """Root never archives what a link in the checkout points to elsewhere."""
    secret = tmp_path / "secret.yaml"
    secret.write_text("not for the archive\n")
    (server.root / OVERRIDE).symlink_to(secret)

    assert run_cave("backup").code == 0

    [archive] = archives(backups)
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        manifest = json.loads(tar.extractfile("manifest.json").read())
    assert OVERRIDE not in names
    assert manifest["compose_override"] is None
    assert f"; {OVERRIDE} was left out (it is a symbolic link to {secret}" in notifications()[-1]


def test_without_an_override_the_archive_has_none(server, run_cave, backups):
    assert run_cave("backup").code == 0

    [archive] = archives(backups)
    with tarfile.open(archive) as tar:
        assert OVERRIDE not in tar.getnames()
        assert json.loads(tar.extractfile("manifest.json").read())["compose_override"] is None


# ---------------------------------------------------------------------------- status: age
def test_status_shows_the_newest_archive_with_its_age(server, run_cave, backups, ctx, receiver):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    written(archive, START - 7 * HOUR - 60)

    result = run_cave("status")

    size = archive.stat().st_size / 2**20
    assert f"Last backup:  {archive}, {size:.1f} MiB, 7 h old; 1 kept" in result.out


# -------------------------------------------------------------------- watch: two nights
def make_archive(directory, when):
    directory.mkdir(parents=True, exist_ok=True)
    stamp = "20270113T023000Z"
    path = directory / f"{_archives.PREFIX}{stamp}{_archives.SUFFIX}"
    path.write_bytes(b"an archive\n")
    written(path, when)
    return path


def every_five_hours(watch, until_hours):
    for hours in range(0, until_hours + 1, 5):
        watch(hours * 60)


def test_no_backup_for_two_nights_is_alerted_once_at_once_and_its_return_once(
    server, backups, receiver, watch
):
    watch(0)
    make_archive(backups, START + 60)

    every_five_hours(watch, 45)
    watch(50 * 60)  # the archive 49 h 59 min old
    assert receiver.received == []
    watch(50 * 60 + 5)  # 50 h 04 min: at once, without waiting fifteen minutes
    watch(50 * 60 + 10)
    watch(52 * 60)
    assert headlines(receiver) == ["no backup for two nights"]
    body = receiver.received[0].body
    assert "The newest backup archive is 50 hours old: no backup was made for two nights." in body
    assert "Stack: running and healthy" in body
    assert str(backups) not in body

    make_archive(backups, START + 52 * HOUR + 60).rename(
        backups / "cave-backup-20270115T050500Z.tar.gz"
    )
    watch(52 * 60 + 5)
    watch(52 * 60 + 10)
    assert headlines(receiver) == ["no backup for two nights", "a backup was made again"]


def test_the_alert_is_tried_again_when_it_could_not_be_sent(server, backups, receiver, watch):
    make_archive(backups, START - 60 * HOUR)
    every_five_hours(watch, 50)
    receiver.mode = "error"

    watch(50 * 60 + 5)
    receiver.mode = "ok"
    watch(50 * 60 + 10)
    watch(50 * 60 + 15)

    assert headlines(receiver) == ["no backup for two nights"] * 2  # the refused one, then sent


def test_an_old_archive_found_at_the_first_run_is_measured_from_that_run(
    server, backups, receiver, watch
):
    """The first run after an install or an update to this release has no record of how long the
    watch has looked: it gives the backup two nights from then, as it gives a new home."""
    make_archive(backups, START - 60 * HOUR)

    every_five_hours(watch, 50)
    assert receiver.received == []
    watch(50 * 60 + 5)

    assert headlines(receiver) == ["no backup for two nights"]
    assert "The newest backup archive is 110 hours old" in receiver.received[0].body


def test_a_new_home_without_an_archive_hears_nothing_for_two_nights(
    server, backups, receiver, watch
):
    """Measured from the watch's first run: a new home has had no night to make a backup yet."""
    every_five_hours(watch, 50)
    assert receiver.received == []

    watch(50 * 60 + 5)

    assert headlines(receiver) == ["no backup for two nights"]
    assert "There is no backup archive, and cave watch has looked for two nights" in (
        receiver.received[0].body
    )


def test_a_server_that_was_off_is_measured_from_its_return(server, backups, receiver, watch):
    """After a break longer than six hours the watch looks afresh: the backup a night switched
    off owes is made after the start, and two nights without one are counted from there."""
    make_archive(backups, START - 30 * HOUR)
    watch(0)
    for hours in range(10, 61, 5):  # off for ten hours, then on again
        watch(hours * 60)
    assert receiver.received == []

    watch(60 * 60 + 5)

    assert headlines(receiver) == ["no backup for two nights"]


def test_a_backup_directory_the_watch_cannot_read_counts_as_none(
    server, backups, receiver, watch, monkeypatch
):
    make_archive(backups, START)

    def refused(directory, now, not_counted=()):
        raise PermissionError(13, "Permission denied", str(directory))

    monkeypatch.setattr(_archives, "newest", refused)
    every_five_hours(watch, 50)
    watch(50 * 60 + 5)

    assert headlines(receiver) == ["no backup for two nights"]
    assert "cannot read the backup directory (CAVE_BACKUP_DIR)" in receiver.received[0].body


def test_an_unwritable_memory_repeats_an_overdue_backup_and_sends_no_all_clear(
    server, backups, receiver, watch, monkeypatch
):
    """As for an incident: the memory cannot say what was sent, so the archive's age alone decides
    and the alert repeats, saying so; without any archive the watch cannot know how long it has
    looked, and says nothing."""
    import errno

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(alert, "write_atomic", full)
    watch(0, code=1)
    assert receiver.received == []
    old = make_archive(backups, START - 51 * HOUR)

    watch(5, code=1)
    watch(10, code=1)
    assert headlines(receiver) == ["no backup for two nights"] * 2
    assert "this repeats every five minutes until a backup is made" in receiver.received[0].body
    written(old, START + 11 * 60)
    watch(15, code=1)
    assert len(receiver.received) == 2


# ---------------------------------------------------------- restore: the undo after "not healthy"
def unhealthy_restore(server, run_cave, backups, receiver_or_none=None):
    """A backup, a file written after it, then a restore whose stack is not healthy at its end."""
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    after = server.data / "homeassistant/written-after-the-backup"
    after.write_text("from before the restore\n")
    server.stack.unhealthy.add(FIRST)
    result = run_cave("restore", str(archive), "--timeout", "10")
    return archive, after, result


def test_a_restore_that_ends_not_healthy_can_be_undone(
    server, run_cave, backups, receiver, notifications
):
    archive, after, result = unhealthy_restore(server, run_cave, backups)

    assert result.code == 1
    assert not after.exists()
    series = json.loads(marker(server).read_text())
    assert series["started"] is True
    assert "start_owed" not in series
    assert (
        "`sudo ./cave restore --undo` puts the state from before the restore back"
        in (notifications()[-1])
    )
    assert headlines(receiver) == ["restored stack not healthy"]
    assert "`sudo ./cave restore --undo` puts the state" in receiver.received[0].body
    status = run_cave("status")
    assert "RESTORED:     the restore of" in status.out

    server.stack.unhealthy.discard(FIRST)
    undone = run_cave("restore", "--undo")

    assert undone.code == 0, undone.err
    assert after.read_text() == "from before the restore\n"
    assert not marker(server).exists()
    assert (
        f"The restore of {archive} had put the state in place and started the stack, which was "
        "not healthy at its end; it was undone"
    ) in undone.out
    assert server.stack.names()[-2:] == ["down", "up"]


def test_a_restore_that_ends_healthy_leaves_no_marker(server, run_cave, backups):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)

    assert run_cave("restore", str(archive)).code == 0

    assert not marker(server).exists()
    result = run_cave("restore", "--undo")
    assert result.code == 1
    assert "there is no restore to undo" in result.err


def test_nothing_refuses_after_a_restore_that_ends_not_healthy(server, run_cave, backups, ctx):
    """The marker is kept for `--undo` only: apply, up, restart, backup and update run, so that the
    owner can fix what is wrong instead."""
    unhealthy_restore(server, run_cave, backups)
    ctx.env["CAVE_BACKUP_DIR"] = str(backups)  # the restored .env names the default

    assert _server.restore_in_progress(ctx) is None
    assert _update_state.maintenance_pending(ctx) is None
    assert run_cave("backup").code == 0
    up = run_cave("up")
    assert "Not started" not in up.err
    assert "a restore" not in run_cave("update", "--recover").err


def test_the_next_update_forgets_the_restore_once_the_stack_is_healthy(server, run_cave, backups):
    unhealthy_restore(server, run_cave, backups)

    run_cave("update", "--recover")
    assert marker(server).exists(), "forgotten while the stack is still not healthy"

    server.stack.unhealthy.discard(FIRST)
    result = run_cave("update", "--recover")

    assert not marker(server).exists()
    assert "is healthy now: `cave restore --undo` no longer applies to it" in result.out
    assert "RESTORED" not in run_cave("status").out


def test_a_new_restore_that_cannot_unpack_keeps_the_marker_of_the_one_before(
    server, run_cave, backups, monkeypatch
):
    archive, after, _ = unhealthy_restore(server, run_cave, backups)
    before = json.loads(marker(server).read_text())

    def disk_full(self, target, owners):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(restore._Archive, "extract", disk_full)
    result = run_cave("restore", str(archive), "--timeout", "10")

    assert result.code == 1
    # A new restore, not a repeat: nothing was changed, so the stack runs again as it was.
    assert "Nothing was restored. The stack was started again unchanged." in result.err
    assert server.stack.running == FIRST
    assert json.loads(marker(server).read_text()) == before
    monkeypatch.undo()
    server.stack.unhealthy.discard(FIRST)
    assert run_cave("restore", "--undo").code == 0
    assert after.exists()


def test_a_start_owed_that_the_boot_finishes_not_healthy_can_still_be_undone(
    server, run_cave, backups, killed
):
    """The boot's `update --recover` starts a restore whose start was owed; if the stack is not
    healthy, the marker moves on to "started" as at the end of the restore itself."""
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    after = server.data / "homeassistant/written-after-the-backup"
    after.write_text("from before the restore\n")

    def cut(release):
        del server.stack.before["up"]
        raise killed

    server.stack.before["up"] = cut
    with pytest.raises(killed):
        run_cave("restore", str(archive))
    assert json.loads(marker(server).read_text())["start_owed"] is True
    server.stack.unhealthy.add(FIRST)

    result = run_cave("update", "--recover", "--timeout", "10")

    assert "`sudo ./cave restore --undo` puts the state from before the restore back" in (
        result.err + result.out
    )
    assert json.loads(marker(server).read_text())["started"] is True
    server.stack.unhealthy.discard(FIRST)
    assert run_cave("restore", "--undo").code == 0
    assert after.exists()


def test_an_undo_that_ends_not_healthy_leaves_no_marker(server, run_cave, backups):
    """There is nothing left to undo after an undo: its marker goes once the start is issued."""
    unhealthy_restore(server, run_cave, backups)

    result = run_cave("restore", "--undo", "--timeout", "10")

    assert result.code == 1
    assert not marker(server).exists()


# ------------------------------------------------------- restore: the applied copies checked
def test_a_rejected_applied_copy_is_reported_and_alerted_and_the_stack_started(
    server, run_cave, backups, receiver, notifications
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate"] = 1

    result = run_cave("restore", str(archive))

    assert result.code == 1
    assert server.stack.names() == ["down", "validate", "up"]
    assert "Room 'Bad room': the field 'thermostats' must list at least one thermostat." in (
        result.err
    )
    assert "This release's validator REJECTS the applied heating.yaml" in notifications()[-1]
    assert "cave/heating.yaml is fixed and `sudo -u cave ./cave apply` run" in notifications()[-1]
    assert headlines(receiver) == ["restored copy rejected"]
    assert "Bad room" not in receiver.received[0].body


def test_every_applied_copy_is_checked(server, run_cave, backups, fake_ha):
    for domain in ("cave_costs", "cave_garage", "cave_cooling", "cave_laundry"):
        fake_ha.entries[domain] = ["loaded"]
    applied = server.data / "homeassistant/cave/.applied"
    names = ("costs.yaml", "garage.yaml", "cooling.yaml", "lamps.yaml", "laundry.yaml", "plan.yaml")
    for name in names:
        (applied / name).write_text("version: 1\n")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert server.stack.names() == [
        "down",
        "validate",
        "validate_costs",
        "validate_garage",
        "validate_cooling",
        "validate_lamps",
        "validate_laundry",
        "validate_plan",
        "up",
    ]
    assert "The applied copies pass this release's validators." in result.out


def test_a_validator_that_cannot_run_is_named_and_is_no_rejection(
    server, run_cave, backups, receiver
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate"] = 125

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert "Not checked, because the validator could not run: heating.yaml (" in result.out
    assert receiver.received == []


def test_a_rejected_copy_with_no_start_is_reported_too(server, run_cave, backups, receiver):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate"] = 1

    result = run_cave("restore", str(archive), "--no-start")

    assert result.code == 1
    assert "REJECTS the applied heating.yaml" in result.err
    assert "up" not in server.stack.names()
    assert headlines(receiver) == ["restored copy rejected"]


# ---------------------------------------------------------------- restore: the override file
def test_the_override_comes_back_and_the_one_before_is_kept(server, run_cave, backups):
    here = server.root / OVERRIDE
    here.write_text("# from the backup\n")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    here.write_text("# written after the backup\n")

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert here.read_text() == "# from the backup\n"
    [kept] = server.root.glob(f"{OVERRIDE}.before-restore-*")
    assert kept.read_text() == "# written after the backup\n"
    assert stat.S_IMODE(here.stat().st_mode) & 0o600 == 0o600
    assert f"{OVERRIDE} is the archive's (a file); the one from before is kept as {kept.name}" in (
        result.out
    )


def test_the_undo_puts_the_override_from_before_back(server, run_cave, backups):
    here = server.root / OVERRIDE
    here.write_text("# from the backup\n")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    here.write_text("# written after the backup\n")
    server.stack.unhealthy.add(FIRST)
    assert run_cave("restore", str(archive), "--timeout", "10").code == 1
    assert here.read_text() == "# from the backup\n"
    server.stack.unhealthy.discard(FIRST)

    assert run_cave("restore", "--undo").code == 0

    assert here.read_text() == "# written after the backup\n"
    assert list(server.root.glob(f"{OVERRIDE}.before-restore-*")) == []


def test_the_undo_removes_an_override_the_restore_added(server, run_cave, backups):
    here = server.root / OVERRIDE
    here.write_text("# from the backup\n")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    here.unlink()
    server.stack.unhealthy.add(FIRST)
    assert run_cave("restore", str(archive), "--timeout", "10").code == 1
    assert here.read_text() == "# from the backup\n"
    assert json.loads(marker(server).read_text())["override_added"] is True
    server.stack.unhealthy.discard(FIRST)

    assert run_cave("restore", "--undo").code == 0

    assert not os.path.lexists(here)


def test_an_archive_without_an_override_leaves_the_one_here(server, run_cave, backups):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    here = server.root / OVERRIDE
    here.write_text("# made after the backup\n")

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert here.read_text() == "# made after the backup\n"
    assert list(server.root.glob(f"{OVERRIDE}.before-restore-*")) == []
    assert f"The archive holds no {OVERRIDE}" in result.out


def test_an_override_link_comes_back_as_the_link(server, run_cave, backups):
    (server.root / "compose.bluetooth.yaml").write_text("services: {}\n")
    here = server.root / OVERRIDE
    here.symlink_to("compose.bluetooth.yaml")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    here.unlink()
    here.write_text("# a file now\n")

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert here.is_symlink()
    assert os.readlink(here) == "compose.bluetooth.yaml"
    [kept] = server.root.glob(f"{OVERRIDE}.before-restore-*")
    assert kept.read_text() == "# a file now\n"


def test_an_override_here_that_cannot_be_kept_is_refused_before_anything_changes(
    server, run_cave, backups, state_tree
):
    (server.root / OVERRIDE).write_text("# from the backup\n")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    (server.root / OVERRIDE).unlink()
    (server.root / OVERRIDE).mkdir()
    before = state_tree(server.data)

    result = run_cave("restore", str(archive))

    assert result.code == 1
    assert "is neither a file nor a symbolic link" in result.err
    assert server.stack.ops == []
    assert state_tree(server.data) == before


def test_an_archive_whose_override_link_leaves_the_checkout_is_refused(
    server, run_cave, tmp_path, state_tree
):
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        for name, text in (("manifest.json", json.dumps({"format": 1})), ("env", "")):
            info = tarfile.TarInfo(name)
            info.size = len(text)
            tar.addfile(info, io.BytesIO(text.encode()))
        link = tarfile.TarInfo(OVERRIDE)
        link.type = tarfile.SYMTYPE
        link.linkname = "/etc/shadow"
        tar.addfile(link)
    before = state_tree(server.data)

    result = run_cave("restore", str(evil))

    assert result.code == 1
    assert "is absolute or contains '..'" in result.err
    assert server.stack.ops == []
    assert state_tree(server.data) == before
    assert not os.path.lexists(server.root / OVERRIDE)


def test_a_marker_naming_another_file_as_the_override_copy_is_not_used(server, ctx):
    """Root replaces the override with the file the marker names: only a name of the form the
    restore gives it is taken."""
    marker(server).parent.mkdir(parents=True, exist_ok=True)
    marker(server).write_text(
        json.dumps(
            {
                "archive": "x",
                "aside": "before-restore-20270101T000000Z",
                "original_entries": [],
                "override_backup": "../../etc/passwd",
                "started": True,
            }
        )
    )

    series = _server.read_restore_marker(marker(server))

    assert series is not None
    assert "override_backup is not the name of a copy of compose.override.yaml" in series["problem"]
    assert _server.restore_unconfirmed(ctx) is None


# ------------------------------------------------------------------ the review's second round
def test_a_break_after_the_alert_sends_no_all_clear_until_an_archive_is_written(
    server, backups, receiver, watch
):
    """A break longer than six hours measures afresh, which ends the overdue state without any
    archive: no "a backup was made again" then, only once a newer archive exists."""
    make_archive(backups, START - 60 * HOUR)
    every_five_hours(watch, 50)
    watch(50 * 60 + 5)
    assert headlines(receiver) == ["no backup for two nights"]

    watch(57 * 60 + 10)  # after a break of seven hours
    watch(57 * 60 + 15)
    assert headlines(receiver) == ["no backup for two nights"]

    newer = make_archive(backups, START + 57 * HOUR + 20 * 60)
    newer.rename(backups / "cave-backup-20270117T110000Z.tar.gz")
    watch(57 * 60 + 25)
    assert headlines(receiver) == ["no backup for two nights", "a backup was made again"]


def test_after_an_unhealthy_end_the_set_aside_state_is_to_be_kept(
    server, run_cave, backups, notifications
):
    unhealthy_restore(server, run_cave, backups)

    assert "remove it when all is well" not in notifications()[-1]
    assert (
        "from where `--undo` puts it back: keep it until the stack is healthy"
        in (notifications()[-1])
    )


def test_after_a_healthy_end_the_set_aside_state_may_be_removed(
    server, run_cave, backups, notifications
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)

    assert run_cave("restore", str(archive)).code == 0

    assert "; remove it when all is well." in notifications()[-1]
    assert "--undo" not in notifications()[-1]


def test_a_rejected_copy_with_no_start_does_not_offer_the_undo(
    server, run_cave, backups, receiver, notifications
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate"] = 1

    result = run_cave("restore", str(archive), "--no-start")

    assert result.code == 1
    assert "--undo" not in result.err + result.out
    assert "Or restore another archive" in result.err
    assert "undone" not in receiver.received[0].body
    assert run_cave("restore", "--undo").code == 1  # and indeed there is none


def test_a_rejected_copy_with_a_healthy_end_does_not_offer_the_undo(
    server, run_cave, backups, notifications
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate"] = 1

    result = run_cave("restore", str(archive))

    assert result.code == 1
    assert not marker(server).exists()
    assert "--undo" not in notifications()[-1]


def test_a_rejected_copy_with_an_unhealthy_end_offers_the_undo_that_works(
    server, run_cave, backups, notifications
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate"] = 1
    server.stack.unhealthy.add(FIRST)

    assert run_cave("restore", str(archive), "--timeout", "10").code == 1

    assert "`sudo ./cave restore --undo` puts the state from before" in notifications()[-1]
    server.stack.unhealthy.discard(FIRST)
    assert run_cave("restore", "--undo").code == 0


def test_the_undo_refuses_when_the_set_aside_state_is_gone(server, run_cave, backups, state_tree):
    unhealthy_restore(server, run_cave, backups)
    [aside] = (server.data / ".cave/ops").glob("before-restore-*")
    shutil.rmtree(aside)
    before = state_tree(server.data)
    ops = list(server.stack.ops)

    result = run_cave("restore", "--undo")

    assert result.code == 1
    assert "is not complete in" in result.err
    assert "so `--undo` cannot put it back" in result.err
    assert state_tree(server.data) == before
    assert server.stack.ops == ops, "nothing was stopped"
    assert marker(server).exists()


def test_the_undo_refuses_when_the_set_aside_state_lacks_an_entry(
    server, run_cave, backups, state_tree
):
    unhealthy_restore(server, run_cave, backups)
    [aside] = (server.data / ".cave/ops").glob("before-restore-*")
    shutil.rmtree(aside / "zigbee2mqtt")
    before = state_tree(server.data)

    result = run_cave("restore", "--undo")

    assert result.code == 1
    assert "(missing: zigbee2mqtt)" in result.err
    assert state_tree(server.data) == before


def test_a_restore_onto_a_new_server_that_ends_not_healthy_offers_no_undo(
    server, run_cave, backups, ctx, tmp_path, notifications, state_tree
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    _, data = new_host(server, ctx, tmp_path)
    server.stack.unhealthy.add(FIRST)

    result = run_cave("restore", str(archive), "--data", str(data), "--timeout", "10")

    assert result.code == 1
    assert not (data / ".cave/ops/restore.json").exists()
    assert "--undo" not in notifications()[-1]
    restored = state_tree(data)
    assert run_cave("restore", "--undo", "--data", str(data)).code == 1
    assert state_tree(data) == restored


def test_the_undo_of_an_owed_start_on_a_new_server_refuses_to_empty_the_state(
    server, run_cave, backups, ctx, tmp_path, killed, state_tree
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    _, data = new_host(server, ctx, tmp_path)

    def cut(release):
        del server.stack.before["up"]
        raise killed

    server.stack.before["up"] = cut
    with pytest.raises(killed):
        run_cave("restore", str(archive), "--data", str(data))
    restored = state_tree(data)

    result = run_cave("restore", "--undo", "--data", str(data))

    assert result.code == 1
    assert "had no state before it" in result.err
    assert "`--undo` would leave an empty state" in result.err
    assert state_tree(data) == restored


def test_a_failed_new_restore_over_an_owed_start_keeps_that_restore_undoable(
    server, run_cave, backups, killed, monkeypatch
):
    """The new restore changes nothing and starts the stack on the owed state; while that stack
    is not healthy, the owed restore's marker moves on to "started" instead of going."""
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    after = server.data / "homeassistant/written-after-the-backup"
    after.write_text("from before the restore\n")

    def cut(release):
        del server.stack.before["up"]
        raise killed

    server.stack.before["up"] = cut
    with pytest.raises(killed):
        run_cave("restore", str(archive))
    server.stack.unhealthy.add(FIRST)

    def disk_full(self, target, owners):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(restore._Archive, "extract", disk_full)
    result = run_cave("restore", str(archive), "--timeout", "10")

    assert result.code == 1
    assert "started on the state of the restore before this one" in result.err
    assert "`sudo ./cave restore --undo` puts the state from before that restore back" in (
        result.err
    )
    assert json.loads(marker(server).read_text())["started"] is True
    monkeypatch.undo()
    server.stack.unhealthy.discard(FIRST)
    assert run_cave("restore", "--undo").code == 0
    assert after.exists()


def test_a_repeat_with_an_archive_without_override_names_the_earlier_attempt_s(
    server, run_cave, backups, killed, monkeypatch
):
    here = server.root / OVERRIDE
    here.write_text("# the owner's\n")
    assert run_cave("backup").code == 0
    with_override = archives(backups)[-1]
    here.unlink()
    assert run_cave("backup").code == 0
    without = archives(backups)[-1]
    here.write_text("# the owner's\n")

    real = restore.load_env
    calls = []

    def cut_after_the_override(path):
        calls.append(path)
        if len(calls) == 1:  # the restored .env, read right after the override
            raise killed
        return real(path)

    monkeypatch.setattr(restore, "load_env", cut_after_the_override)
    with pytest.raises(killed):
        run_cave("restore", str(with_override))
    monkeypatch.undo()
    assert json.loads(marker(server).read_text())["override_backup"]

    result = run_cave("restore", str(without))

    assert result.code == 0, result.err
    assert "the one an earlier attempt of this restore put in place stays" in result.out
    assert "the one here was left as it is" not in result.out


def test_the_kept_override_copy_is_written_0600_whatever_the_original_s_mode(
    server, run_cave, backups
):
    here = server.root / OVERRIDE
    here.write_text("# from the backup\n")
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    here.write_text("# written after the backup\n")
    here.chmod(0o755)

    assert run_cave("restore", str(archive)).code == 0

    [kept] = server.root.glob(f"{OVERRIDE}.before-restore-*")
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert kept.read_text() == "# written after the backup\n"


@pytest.mark.parametrize("umask", [0o022, 0o077])
def test_write_atomic_sets_the_mode_on_its_open_file(tmp_path, monkeypatch, umask):
    """The mode is set on the open file, whatever the umask: setting it by a name fails here."""

    def by_name(*args, **kwargs):
        raise AssertionError("the mode is set by a name")

    monkeypatch.setattr(os, "chmod", by_name)
    target = tmp_path / "record.json"
    old = os.umask(umask)
    try:
        records.write_atomic(target, b"{}\n", 0o640)
    finally:
        os.umask(old)

    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert target.read_bytes() == b"{}\n"


def test_write_atomic_gives_the_file_its_mode(tmp_path):
    target = tmp_path / "record.json"
    old = os.umask(0o077)
    try:
        records.write_atomic(target, b"{}\n", 0o644)
    finally:
        os.umask(old)

    assert stat.S_IMODE(target.stat().st_mode) == 0o644
    assert target.read_bytes() == b"{}\n"


# ---------------------------------------------------- restore: the logins of the backup's day
OLD_LOGINS = (
    "It brought back the passwords and sign-ins of the backup's day: change again what you changed "
    "in Home Assistant or on the server since, enter again what you changed at the FRITZ!Box, a "
    "device or a provider, and end a lost phone's sign-in again (docs/when-a-secret-leaks.md)."
)


@pytest.mark.parametrize("options", [(), ("--no-start",)])
def test_a_restore_says_that_the_old_logins_are_back(server, run_cave, backups, options):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)

    result = run_cave("restore", str(archive), *options)

    assert result.code == 0, result.err
    assert result.out.count(OLD_LOGINS) == 1


def test_an_undo_does_not_say_that_the_old_logins_are_back(server, run_cave, backups):
    """It puts back the state from before the restore, with the logins that are in use."""
    _, _, restored = unhealthy_restore(server, run_cave, backups)
    assert OLD_LOGINS in restored.err
    server.stack.unhealthy.discard(FIRST)

    undone = run_cave("restore", "--undo")

    assert undone.code == 0, undone.err
    assert "sign-ins" not in undone.out + undone.err
