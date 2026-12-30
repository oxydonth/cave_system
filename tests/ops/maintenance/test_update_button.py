"""The update in Home Assistant on a server (concept section 4.6): the release file at every stage
of ``cave update``, the release check (``--check``) and the request service (``--request``)."""

from __future__ import annotations

import itertools
import json
import os
import re
import subprocess
import time
import uuid

import pytest

from cave_ops import integrations
from cave_ops.commands import _server, update
from cave_ops.commands import _update_button as button
from cave_ops.commands import _update_progress as progress
from cave_ops.commands import _update_state as state
from cave_ops.lock import CHECK_NAME, CHECK_WAIT, Lock, held_by

from .conftest import SEPARATE_MOUNTS, git

FIRST = "v2026.11.14.1"
NEW = "v2026.11.15.1"
NEWER = "v2026.11.16.1"
WITH_BOTH = ("lamps", "laundry")
USER = "fedcba9876543210fedcba9876543210"


def status_file(server, name=button.RELEASE_FILE):
    return json.loads((server.data / button.UPDATE_DIR / button.STATUS / name).read_text())


def put_request(server, when=None, **changes):
    """Leave a request as ``cave_update`` does: a temporary name, renamed into place."""
    value = {
        "format": 1,
        "kind": "install",
        "release": NEW,
        "id": uuid.uuid4().hex,
        "requested_at": button.iso(time.time() if when is None else when),
        "user": USER,
    }
    value.update(changes)
    directory = server.data / button.UPDATE_DIR / button.REQUEST
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".request-{value['id']}.tmp"
    temporary.write_text(json.dumps(value))
    temporary.rename(directory / button.REQUEST_FILE)
    return value


def stages(written):
    """The stages in order; a stage is written again at each of its steps."""
    each = [document["run"]["stage"] if document["run"] else None for document in written]
    return [stage for stage, _ in itertools.groupby(each)]


def spans(written):
    """``run.progress`` of every write of a run."""
    return [document["run"]["progress"] for document in written if document["run"]]


@pytest.fixture
def written(monkeypatch):
    """Every release file written, in order."""
    documents = []
    real = button.write_status_file

    def record(paths, name, data):
        if name == button.RELEASE_FILE:
            documents.append(json.loads(json.dumps(data)))
        real(paths, name, data)

    monkeypatch.setattr(button, "write_status_file", record)
    return documents


@pytest.fixture
def wall(ctx):
    """The context's wall clock, set by the test: ``wall[0]``."""
    now = [time.time()]
    ctx.wall = lambda: now[0]
    return now


def in_flight(ctx, server, phase=state.BEFORE_SWITCH):
    record = state.load(ctx)
    record.switch = state.Switch(phase, server.head(), FIRST, NEW, server.commit_of(NEW))
    state.save(ctx, record)


# ------------------------------------------------------------------------ the release file
def test_every_stage_of_an_update_and_its_end_is_written(server, run_cave, written, notifications):
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert stages(written) == ["checking", "preparing", "switching", "starting", None]
    assert {document["run"]["kind"] for document in written if document["run"]} == {"manual"}
    # While the update is in flight, the release it started from; at its end, the new one.
    assert {document["installed"] for document in written[:-1]} == {FIRST}
    assert written[-1]["installed"] == NEW
    assert written[1]["latest"] == NEW
    end = written[-1]
    assert (end["format"], end["latest"], end["run"], end["failed"]) == (1, NEW, None, [])
    assert end["checked"] == end["written"] or end["checked"] < end["written"]
    assert end["button"] == {"state": "no-systemd", "concerned": []}
    assert end["auto_update"] is True
    assert status_file(server) == end
    assert not [message for message in notifications() if "Install button" in message]


def checked(written):
    """Where the bar stands when every check has passed."""
    return [
        document["run"]["progress"]["to"]
        for document in written
        if document["run"] and document["run"]["stage"] == "preparing"
    ][-1]


def test_the_bar_moves_at_every_step_and_reaches_the_end_only_there(server, run_cave, written):
    """The owner, 30 December 2026: the bar stood at 30 percent for the whole preparation."""
    server.release(NEW)

    assert run_cave("update").code == 0

    found = spans(written)
    assert found[0]["from"] == 0
    for before, after in itertools.pairwise(found):
        assert before["from"] < before["to"] == after["from"]
    assert found[-1]["to"] == 100
    preparing = [
        document["run"]["progress"]
        for document in written
        if document["run"] and document["run"]["stage"] == "preparing"
    ]
    # The export, the pull, the configuration check and the heating's validator at least.
    assert len(preparing) >= 4
    assert max(span["to"] - span["from"] for span in preparing) < 50


def test_an_image_to_fetch_gets_its_time_on_the_bar(server, run_cave, written, monkeypatch):
    server.release(NEW)
    monkeypatch.setattr(update.planning, "images_here", lambda *_: False)
    assert run_cave("update").code == 0
    fetched = max(spans(written), key=lambda span: span["seconds"])
    assert fetched["seconds"] == progress.PULL
    assert fetched["to"] - fetched["from"] > 25


def test_without_a_restart_the_checks_take_the_bar_nearly_to_the_end(server, run_cave, written):
    """Where Home Assistant keeps running, the bar is seen to its end: the minutes of a restart
    that does not come must not be kept for it."""
    server.stack.mounts = dict(SEPARATE_MOUNTS)
    server.stack.start(FIRST)
    server.release(NEW, {"docs/notes.md": "A release that changes no service.\n"})
    assert run_cave("update").code == 0
    assert checked(written) > 90

    written.clear()
    server.release(NEWER, {"custom_components/cave_heating/new.py": "VALUE = 1\n"})
    assert run_cave("update").code == 0
    assert checked(written) < 60


def test_each_optional_file_is_a_step_of_the_bar(server, run_cave, written, fake_ha):
    applied = server.data / "homeassistant" / "cave" / ".applied"
    (applied / "laundry.yaml").write_text("version: 1\nmachines: []\n")
    (applied / "lamps.yaml").write_text("version: 1\nlamps: []\n")
    fake_ha.components.append("cave_laundry")
    server.release(NEW)

    assert run_cave("update").code == 0

    steps = [d["run"]["progress"]["seconds"] for d in written if d["run"]]
    after = steps[steps.index(progress.HEATING) + 1 :]
    assert after == [
        *(progress.validator(row.component) for row in integrations.ROWS if row.key in WITH_BOTH),
        *progress.switching(True),
    ]


def test_a_way_back_by_itself_says_no_progress_but_its_stage(server, run_cave, ctx, written):
    server.release(NEW)
    in_flight(ctx, server, state.BEFORE_SWITCH)
    run_cave("update", "--recover")
    by_stage = {d["run"]["stage"]: d["run"]["progress"] for d in written if d["run"]}
    assert by_stage["rolling-back"] is None


def test_the_directories_keep_their_inodes_over_a_rollback(server, run_cave, ctx):
    """A bind mount holds the inode: the running container must keep seeing its directories."""
    run_cave("update", "--check")
    before = [(p.stat().st_ino, p.stat().st_mode) for p, _ in button.directories(ctx.paths)]
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update").code == 2

    after = [(p.stat().st_ino, p.stat().st_mode) for p, _ in button.directories(ctx.paths)]
    assert after == before


def test_the_recovery_writes_its_stages_and_its_end(server, run_cave, ctx, written):
    server.release(NEW)
    in_flight(ctx, server, state.BEFORE_SWITCH)

    result = run_cave("update", "--recover")

    assert result.code == update.NOT_UPDATED
    assert stages(written) == ["checking", "rolling-back", None]
    assert {document["run"]["kind"] for document in written if document["run"]} == {"recover"}
    assert written[-1]["installed"] == FIRST


def test_a_rollback_is_written_and_the_failed_release_is_no_longer_offered(
    server, run_cave, written
):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    result = run_cave("update")

    assert result.code == 2
    assert stages(written) == [
        "checking",
        "preparing",
        "switching",
        "starting",
        "rolling-back",
        None,
    ]
    end = written[-1]
    assert (end["installed"], end["latest"]) == (FIRST, FIRST)
    assert [failure["release"] for failure in end["failed"]] == [NEW]


def test_the_release_notes_are_the_subjects_between_installed_and_latest(server, run_cave):
    server.release(NEW)
    server.release(NEWER)
    run_cave("update", "--check")

    offered = status_file(server)

    assert offered["latest"] == NEWER
    assert offered["notes"] == [f"{NEWER}: release {NEWER}", f"{NEW}: release {NEW}"]
    assert offered["notes_url"] == ""  # origin is not GitHub


def test_the_notes_name_every_release_in_between_for_each_change(server, run_cave, ctx):
    """Work package 44: the notes cover every release between the installed and the offered one,
    a failed one too, each change after the release that brought it; a newer release that failed
    is not offered, and its change is not in the notes."""
    server.release(NEW)
    (server.origin / "a-fix").write_text("1\n")
    git("add", "a-fix", cwd=server.origin)
    git("commit", "-qm", "A fix without its own release", cwd=server.origin)
    server.release(NEWER)
    for tag in ("v2026.11.17.1", "v2026.11.18.1", NEWEST := "v2026.11.19.1"):
        server.release(tag)
    record = state.load(ctx)
    for failed in ("v2026.11.17.1", NEWEST):
        record.failed[failed] = {"time": "2026-12-03 03:30 UTC", "reason": "did not become healthy"}
    state.save(ctx, record)

    run_cave("update", "--check")

    offered = status_file(server)
    assert offered["latest"] == "v2026.11.18.1"
    assert offered["notes"] == [
        "v2026.11.18.1: release v2026.11.18.1",
        "v2026.11.17.1: release v2026.11.17.1",
        f"{NEWER}: release {NEWER}",
        f"{NEWER}: A fix without its own release",
        f"{NEW}: release {NEW}",
    ]
    assert not any(NEWEST in note for note in offered["notes"])


def test_without_automatic_updates_the_nightly_run_writes_the_file_without_fetching(
    server, run_cave, written, fake_runner, ctx
):
    ctx.env["CAVE_AUTO_UPDATE"] = "0"
    server.release(NEW)
    put_request(server)  # the nightly run never looks into the request directory

    result = run_cave("update", "--auto")

    assert result.code == 0
    assert not fake_runner.matching("git", "fetch")
    assert (server.data / button.UPDATE_DIR / button.REQUEST / button.REQUEST_FILE).exists()
    assert stages(written) == ["checking", None]
    assert written[0]["run"]["kind"] == "nightly"
    assert written[-1]["auto_update"] is False


def test_a_release_file_that_cannot_be_written_changes_no_outcome(server, run_cave):
    status = server.data / button.UPDATE_DIR / button.STATUS
    status.parent.mkdir(parents=True)
    status.write_text("not a directory\n")
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0
    assert server.checked_out() == NEW
    assert "The release file for Home Assistant was not written" in result.err


def test_recover_with_nothing_to_finish_does_not_wait_for_the_lock(server, run_cave, ctx, clock):
    """It runs after every request (ExecStopPost); a backup must not keep that unit waiting."""
    with Lock(ctx.paths.lock_file, "backup"):
        result = run_cave("update", "--recover")

    assert result.code == 0
    assert "nothing to recover" in result.out
    assert clock.sleeps == []


def test_recover_with_nothing_to_finish_still_puts_the_directories_right(server, run_cave, ctx):
    """Review N5: concept section 4.6 has every run of ``cave update`` prepare the button,
    ``--recover`` included, also when it has nothing to finish."""
    for path, _ in reversed(button.directories(ctx.paths)):
        if path.exists():
            path.rmdir()

    result = run_cave("update", "--recover")

    assert "nothing to recover" in result.out
    assert [path for path, _ in button.directories(ctx.paths) if not path.is_dir()] == []


@pytest.mark.parametrize("argv", [("--recover",), ("--request",)])
def test_the_release_check_timer_reaches_a_provisioned_server_with_the_update(
    server, run_cave, ctx, monkeypatch, fake_runner, repo_root, tmp_path, journal, argv
):
    """Work package 44: the update that installs the new timer runs the release before's code,
    which installs no unit; the recovery after it (the unit's ExecStopPost=) runs the new
    release's and renews the timer, as the next nightly run and a request run would, while the
    release check offers nothing to provision meanwhile. The recovery and a request run renew
    before they wait for the lock, a backup's here; the nightly run, once it holds the lock, calls
    the same ``prepare_button`` (the rehearsal starts it as its timer would)."""
    timer = (repo_root / "scripts/systemd" / button.CHECK_TIMER).read_text()
    server.release(NEW, files={f"scripts/systemd/{button.CHECK_TIMER}": timer})
    assert run_cave("update").code == 0  # not as root: it renews nothing
    assert server.checked_out() == NEW
    installed = as_root_with_the_earlier_timer(monkeypatch, fake_runner, tmp_path)
    journal.clear()

    with Lock(ctx.paths.lock_file, "backup"):
        result = run_cave("update", *argv)

    assert (installed / button.CHECK_TIMER).read_text() == timer  # no name or path to put in
    assert fake_runner.ran("systemctl", "try-restart", button.CHECK_TIMER)
    assert f"{button.CHECK_TIMER} renewed" in result.out
    assert f"cave update: {button.CHECK_TIMER} renewed" in "\n".join(journal)
    assert server.checked_out() == NEW


EARLIER_TIMER = button.EARLIER_UNITS[button.CHECK_TIMER][0]


def as_root_with_the_earlier_timer(monkeypatch, fake_runner, tmp_path):
    """Root, with systemd, and the release check's timer of work package 34 installed."""
    installed = tmp_path / "system"
    installed.mkdir()
    (installed / button.CHECK_TIMER).write_text(EARLIER_TIMER)
    monkeypatch.setattr(button, "SYSTEM_UNITS", installed)
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    monkeypatch.setattr(_server, "is_root", lambda: True)
    fake_runner.on(("systemctl", "show"), out="LoadState=not-found\n")
    fake_runner.on(("systemctl", "daemon-reload"))
    fake_runner.on(("systemctl", "try-restart"))
    return installed


class GitAsTheOwner:
    """As root, Git runs through ``runuser -u <owner> --``; here everything is the owner's."""

    def __init__(self, runner):
        self.runner = runner

    def run(self, args, **kwargs):
        if list(args[:1]) == ["runuser"]:
            args = args[4:]
        return self.runner.run(args, **kwargs)


def test_a_recovery_that_returns_to_the_release_before_leaves_its_timer_alone(
    server, run_cave, ctx, monkeypatch, fake_runner, repo_root, tmp_path, killed
):
    """Review O1: the update that brings the new timer is killed after the switch. The recovery
    runs the new release's code, but it may return to the release before, whose button would find
    a renewed timer out of date. So no unit is renewed until the switch is settled."""
    timer = (repo_root / "scripts/systemd" / button.CHECK_TIMER).read_text()
    unit_path = f"scripts/systemd/{button.CHECK_TIMER}"
    server.release(NEW, files={unit_path: EARLIER_TIMER})
    assert run_cave("update").code == 0
    server.release(NEWER, files={unit_path: timer})

    def kill(release):
        if release == NEWER:
            raise killed

    server.stack.before["up"] = kill
    with pytest.raises(killed):
        run_cave("update")
    server.stack.before.clear()
    assert server.checked_out() == NEWER
    assert server.record()["switch"] is not None
    installed = as_root_with_the_earlier_timer(monkeypatch, fake_runner, tmp_path)
    ctx.runner = GitAsTheOwner(ctx.runner)
    monkeypatch.setattr(_server.os, "lchown", lambda *_: None)
    monkeypatch.setattr(_server.os, "chown", lambda *_: None)

    result = run_cave("update", "--recover")

    assert server.checked_out() == NEW
    assert server.record()["switch"] is None
    assert (installed / button.CHECK_TIMER).read_text() == EARLIER_TIMER
    assert not fake_runner.matching("systemctl", "daemon-reload")
    assert "renewed" not in result.out


def test_a_restore_left_to_finish_holds_the_renewal_back_until_it_is_finished(
    server, run_cave, ctx, monkeypatch, fake_runner, repo_root, tmp_path
):
    timer = (repo_root / "scripts/systemd" / button.CHECK_TIMER).read_text()
    server.release(NEW, files={f"scripts/systemd/{button.CHECK_TIMER}": timer})
    assert run_cave("update").code == 0
    installed = as_root_with_the_earlier_timer(monkeypatch, fake_runner, tmp_path)
    marker = _server.ops_dir(ctx) / _server.RESTORE_MARKER
    marker.write_text("{}")

    update.prepare_button(ctx)

    assert (installed / button.CHECK_TIMER).read_text() == EARLIER_TIMER
    assert not fake_runner.matching("systemctl", "daemon-reload")

    marker.unlink()
    update.prepare_button(ctx)

    assert (installed / button.CHECK_TIMER).read_text() == timer
    assert fake_runner.ran("systemctl", "daemon-reload")


def leave_last_request(ctx, **fields):
    """``last-request.json`` as a request run left it when it was killed."""
    value = {
        "format": 1,
        "id": "c" * 32,
        "kind": "install",
        "release": NEW,
        "taken": "2026-12-04T09:00:00+00:00",
        "waiting": "a backup",
        "outcome": "accepted",
        "message": f"Accepted: installing {NEW}.",
        "newer": None,
        "ended": None,
        "written": "2026-12-04T09:00:05+00:00",
    }
    value.update(fields)
    button.create_directories(ctx.paths)
    button.write_status_file(ctx.paths, button.LAST_REQUEST_FILE, value)
    return value


@pytest.mark.parametrize(
    ("kind", "outcome"), [("install", "accepted"), ("check", "checking")], ids=["install", "check"]
)
def test_recover_ends_a_request_that_a_kill_left_under_way(
    server, run_cave, ctx, journal, wall, kind, outcome
):
    """Review N3: after a kill or a power cut the last request said ``accepted`` or ``checking``
    for hours, and Home Assistant showed it waiting and refused Install. ``--recover``, which
    runs after every request run and at boot, ends it."""
    left = leave_last_request(ctx, kind=kind, outcome=outcome)

    result = run_cave("update", "--recover")

    assert result.code == 0
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last == {
        **left,
        "outcome": "interrupted",
        "waiting": None,
        "message": update.INTERRUPTED[kind],
        "ended": button.iso(wall[0]),
        "written": button.iso(wall[0]),
    }
    assert f"cave update: request {'c' * 32}: interrupted. {update.INTERRUPTED[kind]}" in journal


@pytest.mark.parametrize("outcome", ["installed", "refused", "checked"])
def test_recover_leaves_a_request_that_ended(server, run_cave, ctx, outcome):
    left = leave_last_request(ctx, outcome=outcome, ended="2026-12-04T09:10:00+00:00")

    run_cave("update", "--recover")

    assert status_file(server, button.LAST_REQUEST_FILE) == left


def test_recover_leaves_the_request_of_a_request_run_that_is_alive(server, run_cave, ctx):
    """The nightly unit's ``ExecStopPost=`` runs ``--recover`` while a request run may wait for
    the lock: its request is under way, not interrupted."""
    left = leave_last_request(ctx)

    with button.request_run(ctx, wait=0) as alone:
        assert alone
        result = run_cave("update", "--recover")

    assert result.code == 0
    assert status_file(server, button.LAST_REQUEST_FILE) == left


def test_a_second_request_run_takes_nothing_while_the_first_is_alive(server, run_cave, ctx, clock):
    put_request(server)

    with button.request_run(ctx, wait=0):
        result = run_cave("update", "--request")

    assert result.code != 0
    assert "Another `cave update --request` is under way. Nothing was taken" in result.err
    assert button.request_waits(ctx.paths)
    assert sum(clock.sleeps) == pytest.approx(update.REQUEST_RUN_WAIT, abs=0.1)


# -------------------------------------------------------------------------- the release check
def test_the_release_check_offers_a_new_release_and_installs_nothing(
    server, run_cave, ctx, fake_runner, notifications
):
    server.release(NEW)
    holders = []
    server.runner.git_before["fetch"] = lambda argv: holders.append(held_by(ctx.paths.lock_file))

    result = run_cave("update", "--check")

    assert result.code == update.CHECKED, result.err
    assert holders[0].startswith("release check (pid ")
    (fetch,) = fake_runner.matching("git", "fetch")
    assert fetch.timeout == update.CHECK_FETCH_TIMEOUT
    offered = status_file(server)
    assert (offered["installed"], offered["latest"], offered["run"]) == (FIRST, NEW, None)
    assert server.checked_out() == FIRST
    assert server.stack.ops == []
    assert notifications() == []
    assert held_by(ctx.paths.lock_file) is None
    assert f"{NEW} is available" in result.out


def test_the_release_check_needs_no_root(server, run_cave, monkeypatch):
    """Another user than the owner of the state: every other mode refuses at once."""
    monkeypatch.setattr(_server, "current_uid", lambda: 4321)
    server.release(NEW)

    refused = run_cave("update")
    checked = run_cave("update", "--check")

    assert refused.code == 1
    assert "must run as root" in refused.err
    assert checked.code == update.CHECKED, checked.err
    assert status_file(server)["latest"] == NEW


def test_the_release_check_does_not_wait_for_the_lock(server, run_cave, ctx, clock, written):
    with Lock(ctx.paths.lock_file, "backup"):
        result = run_cave("update", "--check")

    assert result.code == update.CHECK_BUSY
    assert written == []
    assert clock.sleeps == []


@pytest.mark.parametrize("unfinished", ["update", "restore"])
def test_the_release_check_writes_nothing_on_a_half_done_state(
    server, run_cave, ctx, written, fake_runner, unfinished
):
    server.release(NEW)
    run_cave("update", "--check")
    before = status_file(server)
    if unfinished == "update":
        in_flight(ctx, server, state.SWITCHING)
    else:
        ops = ctx.paths.data / ".cave" / "ops"
        ops.mkdir(parents=True, exist_ok=True)
        (ops / "restore.json").write_text('{"archive": "cave-backup.tar.gz"}\n')
    fake_runner.calls.clear()

    result = run_cave("update", "--check")

    assert result.code == update.CHECK_UNFINISHED
    assert status_file(server) == before
    assert not fake_runner.matching("git", "fetch")


def test_the_release_check_ends_itself_after_its_limit(server, run_cave, ctx, monkeypatch, written):
    monkeypatch.setattr(update, "CHECK_LIMIT", 1)
    server.runner.git_before["fetch"] = lambda argv: time.sleep(5)
    started = time.monotonic()

    result = run_cave("update", "--check")

    assert result.code == update.CHECK_FAILED
    assert time.monotonic() - started < 4
    assert "ended itself after 1 s" in result.err
    assert written == []
    assert held_by(ctx.paths.lock_file) is None


def test_the_limit_is_not_taken_for_an_answer_about_the_button(
    server, run_cave, ctx, monkeypatch, written, fake_runner
):
    """Review finding F4.3: whoever asks whether the button is set up takes any error for "not set
    up". The limit that ran out there was taken for that too, and the check went on without one."""
    monkeypatch.setattr(update, "CHECK_LIMIT", 1)
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    fake_runner.on(("systemctl", "show"), side_effect=lambda call: time.sleep(5))
    started = time.monotonic()

    result = run_cave("update", "--check")

    assert result.code == update.CHECK_FAILED
    assert time.monotonic() - started < 4
    assert "ended itself after 1 s" in result.err
    assert written == []
    assert held_by(ctx.paths.lock_file) is None


def test_the_limit_while_the_release_file_is_written_leaves_the_one_before(
    server, run_cave, ctx, monkeypatch
):
    assert run_cave("update", "--check").code == update.CHECKED
    before = status_file(server)
    directory = server.data / button.UPDATE_DIR / button.STATUS
    files = sorted(os.listdir(directory))
    server.release(NEW)
    monkeypatch.setattr(update, "CHECK_LIMIT", 1)
    monkeypatch.setattr(button.os, "fsync", lambda fd: time.sleep(5))

    result = run_cave("update", "--check")

    assert result.code == update.CHECK_FAILED
    assert "ended itself after 1 s" in result.err
    assert status_file(server) == before
    assert sorted(os.listdir(directory)) == files, "a half-written file is left"


def test_a_failed_fetch_keeps_when_it_was_last_checked(server, run_cave, ctx):
    run_cave("update", "--check")
    checked = status_file(server)["checked"]
    server.runner.git_fail["fetch"] = [(128, "fatal: unable to access")]

    result = run_cave("update", "--check")

    assert result.code == update.CHECK_FAILED
    assert status_file(server)["checked"] == checked


# ---------------------------------------------------------------------- an install request
def test_an_install_request_installs_exactly_that_release_also_without_automatic_updates(
    server, run_cave, ctx, written, notifications, journal
):
    ctx.env["CAVE_AUTO_UPDATE"] = "0"  # the owner's decision 1
    server.release(NEW)
    fetched(server)
    asked = put_request(server)

    result = run_cave("update", "--request")

    assert result.code == 0, result.err
    assert server.checked_out() == NEW
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["id"], last["kind"], last["release"], last["outcome"]) == (
        asked["id"],
        "install",
        NEW,
        "installed",
    )
    assert last["waiting"] is None
    assert last["ended"] is not None
    assert last["message"] == notifications()[-1]
    assert last["message"].startswith(f"Installed {NEW}")
    assert {(d["run"]["kind"], d["run"]["id"]) for d in written if d["run"]} == {
        ("request", asked["id"])
    }
    assert any(
        f"install request {asked['id']} for {NEW} from Home Assistant user {USER} accepted" in line
        for line in journal
    )
    assert not (server.data / button.UPDATE_DIR / button.REQUEST / button.REQUEST_FILE).exists()


def test_a_requested_install_that_is_rolled_back_says_so_in_both_files(
    server, run_cave, ctx, notifications, state_tree
):
    before = state_tree(server.data)
    server.release(NEW)
    fetched(server)
    server.stack.unhealthy.add(NEW)
    put_request(server)

    result = run_cave("update", "--request")

    assert result.code == update.ROLLED_BACK
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "rolled-back"
    assert last["message"] == notifications()[-1]
    offered = status_file(server)
    assert (offered["installed"], offered["latest"], offered["run"]) == (FIRST, FIRST, None)
    assert [failure["release"] for failure in offered["failed"]] == [NEW]
    after = state_tree(server.data)
    after.pop(f"homeassistant/started-{FIRST}")
    before.pop(f"homeassistant/started-{FIRST}")
    assert after == before  # the snapshot is back


def test_a_request_removed_before_it_was_taken_installs_nothing(
    server, run_cave, monkeypatch, journal
):
    """Home Assistant withdrew it between the path unit's start and the rename."""
    server.release(NEW)
    put_request(server)
    real_clear = button.clear_taken

    def withdrawn_meanwhile(ctx):
        (ctx.paths.data / button.UPDATE_DIR / button.REQUEST / button.REQUEST_FILE).unlink()
        real_clear(ctx)

    monkeypatch.setattr(button, "clear_taken", withdrawn_meanwhile)

    result = run_cave("update", "--request")

    assert result.code == 0
    assert server.checked_out() == FIRST
    assert "no request to take" in journal[-1]


def fetched(server):
    """The server has fetched what origin has, as its last release check did."""
    subprocess.run(["git", "fetch", "-q", "--tags", "origin"], cwd=server.root, check=True)


def _side_branch_release(server):
    """A release tag on a commit that is not on main."""
    subprocess.run(["git", "checkout", "-q", "-b", "side"], cwd=server.origin, check=True)
    server.release(NEW)
    subprocess.run(["git", "checkout", "-q", "main"], cwd=server.origin, check=True)


def _failed_release(server, ctx):
    server.release(NEW)
    record = state.load(ctx)
    record.failed[NEW] = {"time": "2026-12-03 03:30 UTC", "reason": "did not become healthy"}
    state.save(ctx, record)


def _tags_cannot_be_listed(server, ctx):
    """Git fails to list the release tags, as with a damaged checkout."""
    server.release(NEW)
    server.runner.git_fail["tag"] = [(128, "fatal: bad object HEAD")]


NOT_NEWER = "its release is not newer than the installed one"
NOT_LISTED = "its release is not a release on main that is listed here"


@pytest.mark.parametrize(
    ("setup", "asked", "rule"),
    [
        (lambda server, ctx: None, FIRST, NOT_NEWER),
        (lambda server, ctx: server.release("v2026.11.13.1"), "v2026.11.13.1", NOT_NEWER),
        (lambda server, ctx: _side_branch_release(server), NEW, NOT_LISTED),
        (lambda server, ctx: server.release(NEW), "v2027.01.01.1", NOT_LISTED),
        (_failed_release, NEW, "its release failed before and is skipped"),
        (
            _tags_cannot_be_listed,
            NEW,
            "its release could not be compared with the releases listed here",
        ),
    ],
    ids=["installed", "older", "not-on-main", "unknown", "failed", "uncomparable"],
)
def test_a_request_for_a_release_the_server_would_never_choose_is_refused_when_taken(
    server, run_cave, ctx, notifications, fake_runner, setup, asked, rule
):
    """The request never forces and never installs an older release, a release that failed or
    anything that is not a release on main: refused at once, without a fetch or the lock."""
    setup(server, ctx)
    fetched(server)
    put_request(server, release=asked)

    result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["outcome"], last["release"]) == ("refused", asked)
    assert last["message"] == f"Request refused: {rule}. Nothing was done."
    assert not fake_runner.matching("git", "fetch")
    assert server.checked_out() == FIRST
    assert server.stack.ops == []
    assert notifications() == []


def test_a_newer_release_since_the_button_was_shown_installs_nothing_and_says_why(
    server, run_cave, ctx, notifications
):
    """The owner's decision 4: nothing is installed, and the newer release is offered."""
    server.release(NEW)
    fetched(server)
    server.release(NEWER)
    put_request(server, release=NEW)

    result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    assert server.checked_out() == FIRST
    assert "down" not in server.stack.names()
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "not-updated"
    assert f"a newer release, {NEWER}, has appeared since the button was shown" in last["message"]
    assert "press Install again" in last["message"]
    assert notifications()[-1] == last["message"]
    assert status_file(server)["latest"] == NEWER


def test_an_interrupted_update_is_finished_first_and_the_request_is_not_carried_out(
    server, run_cave, ctx
):
    server.release(NEW)
    fetched(server)
    in_flight(ctx, server)
    put_request(server, release=NEW)

    result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    assert server.checked_out() == FIRST
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "not-updated"
    assert "stopped before the switch" in last["message"]
    assert f"The request for {NEW} was not carried out" in last["message"]


def test_an_install_waits_for_a_backup_and_says_so(server, run_cave, ctx, clock):
    server.release(NEW)
    fetched(server)
    put_request(server)
    backup = Lock(ctx.paths.lock_file, "backup")
    backup.acquire()
    seen = []

    def sleep(seconds):
        seen.append(status_file(server, button.LAST_REQUEST_FILE))
        clock.now += seconds
        if len(seen) == 3:
            backup.release()

    ctx.sleep = sleep

    result = run_cave("update", "--request")

    assert result.code == 0, result.err
    assert [(s["outcome"], s["waiting"]) for s in seen] == [("accepted", "a backup")] * 3
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["outcome"], last["waiting"]) == ("installed", None)
    assert server.checked_out() == NEW


@pytest.mark.parametrize("command", ["backup", "restore"])
def test_backup_and_restore_wait_for_the_release_check_and_refuse_naming_it(
    server, run_cave, ctx, clock, tmp_path, command
):
    """As `apply` does (tests/ops/test_update_button.py): a command that finds the release check
    holding the lock waits for it up to ``CHECK_WAIT`` seconds, then refuses naming it."""
    backups = tmp_path / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(backups)
    argv = ["backup"]
    if command == "restore":
        assert run_cave("backup").code == 0
        [archive] = [name for name in os.listdir(backups) if name.endswith(".tar.gz")]
        argv = ["restore", str(backups / archive)]
    ops_before = list(server.stack.ops)
    started = clock.now

    with Lock(ctx.paths.lock_file, "update", name=CHECK_NAME):
        result = run_cave(*argv)

    assert result.code == 1
    assert "release check" in result.err
    assert CHECK_WAIT <= clock.now - started < CHECK_WAIT + 1
    assert server.stack.ops == ops_before


def test_an_install_gives_up_after_thirty_minutes_naming_the_holder(
    server, run_cave, ctx, clock, notifications
):
    server.release(NEW)
    fetched(server)
    put_request(server)

    with Lock(ctx.paths.lock_file, "apply"):
        result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    assert clock.now >= update.INSTALL_WAIT
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "not-updated"
    assert "`cave apply`" in last["message"]
    assert "30 minutes" in last["message"]
    assert notifications()[-1] == last["message"]
    assert server.checked_out() == FIRST


def test_installs_come_at_most_every_five_minutes(server, run_cave, ctx, wall, fake_runner):
    server.release(NEW)
    fetched(server)
    put_request(server, when=wall[0])
    assert run_cave("update", "--request").code == 0
    wall[0] += 120
    fake_runner.calls.clear()
    put_request(server, when=wall[0])

    result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "refused"
    assert last["message"] == (
        "Request refused: it came less than 5 minutes after the last install the server "
        "accepted. Nothing was done."
    )
    assert not fake_runner.matching("git")


def test_pressing_again_for_the_release_offered_after_a_stale_press_installs_at_once(
    server, run_cave, ctx, wall, journal
):
    """Work package 44, as it happened: Home Assistant still offered NEW when NEWER had appeared;
    the press for NEW changed nothing and offered NEWER, and the press for NEWER 15 seconds later
    installs it instead of being refused for the 5 minutes."""
    server.release(NEW)
    fetched(server)
    server.release(NEWER)
    put_request(server, release=NEW, when=wall[0])
    stale = run_cave("update", "--request")
    assert stale.code == update.NOT_UPDATED
    assert status_file(server, button.LAST_REQUEST_FILE)["outcome"] == "not-updated"
    assert status_file(server)["latest"] == NEWER
    assert any("does not count for the 5 minutes between installs" in line for line in journal)
    wall[0] += 15
    put_request(server, release=NEWER, when=wall[0])

    result = run_cave("update", "--request")

    assert result.code == 0, result.err
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["outcome"], last["release"]) == ("installed", NEWER)
    assert server.checked_out() == NEWER


def test_pressing_again_after_the_wait_for_the_lock_ran_out_installs_at_once(
    server, run_cave, ctx, clock
):
    """The press that waited counts, but its wait (``INSTALL_WAIT``, 30 minutes) is longer than
    the 5 minutes between installs: the press after it is not too soon. The wall clock moves as
    the wait does."""
    start = time.time()
    ctx.wall = lambda: start + clock.now
    server.release(NEW)
    fetched(server)
    put_request(server, when=ctx.wall())
    with Lock(ctx.paths.lock_file, "apply"):
        assert run_cave("update", "--request").code == update.NOT_UPDATED
    assert status_file(server, button.LAST_REQUEST_FILE)["outcome"] == "not-updated"
    assert button.load_memory(ctx).install == start  # it counts
    assert clock.now >= update.INSTALL_WAIT
    clock.sleep(15)
    put_request(server, when=ctx.wall())

    result = run_cave("update", "--request")

    assert result.code == 0, result.err
    assert status_file(server, button.LAST_REQUEST_FILE)["outcome"] == "installed"
    assert server.checked_out() == NEW


def test_after_a_press_that_changed_nothing_the_spacing_still_counts_from_the_last_install(
    server, run_cave, ctx, wall
):
    """The 5 minutes go back to the install that ran, not to nothing. A request is taken only 5
    minutes after that install, so what this changes is the server's record of the last install
    it accepted, which the refusal names."""
    server.release(NEW)
    fetched(server)
    put_request(server, release=NEW, when=wall[0])
    assert run_cave("update", "--request").code == 0  # installed: it counts
    installed_at = wall[0]
    server.release(NEWER)
    server.release("v2026.11.17.1")
    fetched(server)
    server.release("v2026.11.18.1")
    wall[0] += 60
    put_request(server, release="v2026.11.17.1", when=wall[0])
    assert run_cave("update", "--request").code == update.NOT_UPDATED  # too soon
    wall[0] += 240
    put_request(server, release="v2026.11.17.1", when=wall[0])
    run_cave("update", "--request")  # 300 s after the install: taken, and stale
    assert (
        "has appeared since the button was shown"
        in (status_file(server, button.LAST_REQUEST_FILE)["message"])
    )
    assert button.load_memory(ctx).install == installed_at
    wall[0] += 15
    put_request(server, release="v2026.11.18.1", when=wall[0])

    assert run_cave("update", "--request").code == 0
    assert server.checked_out() == "v2026.11.18.1"
    assert button.load_memory(ctx).install == wall[0]


def test_a_request_for_a_release_older_than_the_one_offered_is_refused_without_a_fetch(
    server, run_cave, ctx, wall, fake_runner, notifications
):
    """So that a request repeated by a forged file, which no longer counts for the spacing once
    it changed nothing, fetches at most once for each release that appears."""
    server.release(NEW)
    fetched(server)
    server.release(NEWER)
    put_request(server, release=NEW, when=wall[0])
    assert run_cave("update", "--request").code == update.NOT_UPDATED  # fetched NEWER
    fake_runner.calls.clear()
    sent = len(notifications())
    wall[0] += 15
    put_request(server, release=NEW, when=wall[0])

    result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["outcome"], last["release"]) == ("refused", NEW)
    assert last["message"] == "Request refused: a newer release is offered now. Nothing was done."
    assert not fake_runner.matching("git", "fetch")
    assert len(notifications()) == sent
    assert server.checked_out() == FIRST


def test_a_release_below_a_failed_one_is_still_the_one_to_choose(server, run_cave, ctx, wall):
    server.release(NEW)
    server.release(NEWER)
    fetched(server)
    record = state.load(ctx)
    record.failed[NEWER] = {"time": "2026-12-03 03:30 UTC", "reason": "did not become healthy"}
    state.save(ctx, record)
    put_request(server, release=NEW, when=wall[0])

    assert run_cave("update", "--request").code == 0
    assert server.checked_out() == NEW


@pytest.mark.parametrize("ending", ["installed", "fetch-failed"])
def test_an_install_that_ran_or_failed_to_fetch_still_counts(
    server, run_cave, ctx, wall, fake_runner, ending
):
    server.release(NEW)
    fetched(server)
    if ending == "fetch-failed":
        server.runner.git_fail["fetch"] = [(128, "fatal: unable to access")]
    put_request(server, when=wall[0])
    run_cave("update", "--request")
    assert server.checked_out() == (NEW if ending == "installed" else FIRST)
    wall[0] += 120
    server.release(NEWER)
    fetched(server)
    put_request(server, release=NEWER if ending == "installed" else NEW, when=wall[0])

    run_cave("update", "--request")

    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "refused"
    assert "less than 5 minutes after the last install" in last["message"]


MARKER = "forged-4f1c"
"""Content of a forged request that must appear in no journal line and no file the server writes."""


def _write(content):
    """A forged request with this content, in place of ``request.json``."""

    def put(directory, ctx, outside):
        data = content if isinstance(content, bytes) else content.encode()
        (directory / button.REQUEST_FILE).write_bytes(data)

    return put


def _valid(**changes):
    """A request as ``cave_update`` writes it, but for ``changes``; ``requested_at`` may be a
    number of seconds from now."""

    def put(directory, ctx, outside):
        value = {
            "format": 1,
            "kind": "install",
            "release": NEW,
            "id": uuid.uuid4().hex,
            "requested_at": button.iso(time.time()),
            "user": USER,
        }
        value.update(changes)
        if isinstance(value["requested_at"], int | float) and value["requested_at"] is not True:
            value["requested_at"] = button.iso(time.time() + value["requested_at"])
        (directory / button.REQUEST_FILE).write_text(json.dumps(value))

    return put


def _link(directory, ctx, outside):
    (directory / button.REQUEST_FILE).symlink_to(outside)


def _fifo(directory, ctx, outside):
    os.mkfifo(directory / button.REQUEST_FILE)


def _tree(directory, ctx, outside):
    (directory / button.REQUEST_FILE).mkdir()
    (directory / button.REQUEST_FILE / "inner").write_text(MARKER)
    (directory / button.REQUEST_FILE / "link").symlink_to(outside)


def _remembered(kind, *, taken=None, install=None, check_ended=None, **changes):
    """A request after the server took one before: ``taken`` (an id), ``install`` and
    ``check_ended`` are seconds before now."""

    def put(directory, ctx, outside):
        now = time.time()
        memory = button.Memory(
            taken={taken: now - 630} if taken else {},
            install=None if install is None else now - install,
            check_ended=None if check_ended is None else now - check_ended,
        )
        button.save_memory(ctx, memory)
        release = None if kind == "check" else NEW
        _valid(kind=kind, release=release, id=taken or uuid.uuid4().hex, **changes)(
            directory, ctx, outside
        )

    return put


REUSED = "0123456789abcdef0123456789abcdef"
FORGED = [
    (_link, "it was a symbolic link, not a regular file"),
    (_fifo, "it was a FIFO, not a regular file"),
    (_tree, "it was a directory, not a regular file"),
    (_write(b"{" + MARKER.encode() * 100 + b"}"), "it was larger than 1 KiB"),
    (_write(b"\xff\xfe" + MARKER.encode()), "it was not UTF-8"),
    (_write("[" * 17 + f'"{MARKER}"' + "]" * 17), "it was nested too deeply"),
    (_write(f'{{"format": 1, "format": "{MARKER}"}}'), "a key occurred twice"),
    (_write(f'{{"format": NaN, "{MARKER}": 1}}'), "it contained NaN or Infinity"),
    (_write(f'{{"format": 1, "kind": "install; {MARKER}"'), "it was not JSON"),
    (_write(f'["{MARKER}"]'), "it was not one JSON object"),
    (
        _valid(marker=MARKER),
        "its keys were not exactly format, kind, release, id, requested_at and user",
    ),
    (_valid(format=True), "its format was not the JSON integer 1"),
    (_valid(kind=MARKER), "its kind was neither install nor check"),
    (_valid(release=NEW + "\n"), "its release was not a whole release tag"),
    (_valid(release="--force"), "its release was not a whole release tag"),
    (_valid(kind="check"), "a check names no release"),
    (_valid(id=uuid.uuid4().hex.upper()), "its id was not 32 lower-case hexadecimal characters"),
    (_valid(id=uuid.uuid4().hex[:31]), "its id was not 32 lower-case hexadecimal characters"),
    (_remembered("install", taken=REUSED), "its id was taken in the last 11 minutes"),
    (_valid(requested_at="2026-12-03T09:00:00"), "its time was not ISO 8601 with a UTC offset"),
    (_valid(requested_at=-601), "it was older than 10 minutes"),
    (_valid(requested_at=120), "its time was more than a minute ahead of the server's clock"),
    (_valid(user=MARKER), "its user was neither null nor a Home Assistant user id"),
    (
        _remembered("install", install=299),
        "it came less than 5 minutes after the last install the server accepted",
    ),
    (
        _remembered("check", check_ended=59),
        "it came less than a minute after the last check ended",
    ),
]


@pytest.mark.parametrize(("put", "rule"), FORGED, ids=[rule for _, rule in FORGED])
def test_a_forged_request_is_refused_by_its_rule_and_nothing_else_happens(
    server, run_cave, ctx, journal, fake_runner, notifications, tmp_path, put, rule
):
    """Every rule of taking a request (concept section 4.6, steps 1 and 2), by a request that
    breaks it: refused with the rule in fixed words, removed, nothing fetched, started, installed
    or notified, and none of its content in the journal or the last request."""
    outside = tmp_path / "outside"
    outside.write_text(MARKER)
    directory = server.data / button.UPDATE_DIR / button.REQUEST
    directory.mkdir(parents=True)
    put(directory, ctx, outside)

    result = run_cave("update", "--request")

    assert result.code == update.NOT_UPDATED
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "refused"
    assert last["message"] == f"Request refused: {rule}. Nothing was done."
    assert any(f"Request refused: {rule}." in line for line in journal)
    assert not any(MARKER in line for line in journal)
    assert MARKER not in json.dumps(last)
    assert os.listdir(directory) == []
    assert os.listdir(button.taken_dir(ctx)) == []
    assert outside.read_text() == MARKER
    assert not fake_runner.matching("git")
    assert not fake_runner.matching("systemctl", "start")
    assert server.stack.ops == []
    assert notifications() == []


def test_a_tree_deeper_than_python_can_recurse_never_denies_the_button(
    server, run_cave, ctx, journal, deep_tree, monkeypatch
):
    """Review N1: such a tree was refused, then left in ``taken/`` by an error, and every later
    request failed on it, even after ``provision-host.sh``. Now it goes, and so does the next."""
    # As root, as the service runs: a user's check of the state directory walks every path, and
    # this tree's are longer than a path may be.
    monkeypatch.setattr(_server, "is_root", lambda: True)
    directory = server.data / button.UPDATE_DIR / button.REQUEST
    directory.mkdir(parents=True)
    deep_tree(directory / button.REQUEST_FILE)

    first = run_cave("update", "--request")
    refused = status_file(server, button.LAST_REQUEST_FILE)
    put_request(server, kind="check", release=NEW)
    second = run_cave("update", "--request")

    assert (first.code, second.code) == (update.NOT_UPDATED, update.NOT_UPDATED)
    assert refused["message"] == (
        "Request refused: it was a directory, not a regular file. Nothing was done."
    )
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["message"] == "Request refused: a check names no release. Nothing was done."
    assert os.listdir(button.taken_dir(ctx)) == []
    assert not [line for line in journal if "could not" in line]


def test_no_request_to_take_is_nothing_to_do(server, run_cave, journal):
    result = run_cave("update", "--request")

    assert result.code == 0
    assert "no request to take" in journal[-1]
    assert not (server.data / button.UPDATE_DIR / button.STATUS / button.LAST_REQUEST_FILE).exists()


# ------------------------------------------------------------------------ a check request
@pytest.fixture
def check_unit(server, ctx, fake_runner, wall):
    """``cave-release-check.service``: ``systemctl start`` runs the check (as systemd would, in
    a process of its own as the service user) for ``took`` seconds and leaves ``status``."""
    unit = {"status": "0", "took": 0.0, "started": 0}

    def start(call):
        unit["started"] += 1
        wall[0] += unit["took"]
        if unit["status"] == "0":
            offered = button.offer(ctx, update._server.git, {})
            document = button.release_document(
                offered,
                written=wall[0],
                checked=button.iso(wall[0]),
                auto_update=True,
                button=button.ButtonState("ready"),
                run=None,
            )
            button.write_status_file(ctx.paths, button.RELEASE_FILE, document)

    fake_runner.on(("systemctl", "start", button.CHECK_SERVICE), side_effect=start)
    fake_runner.on(
        ("systemctl", "show", button.CHECK_SERVICE, "--property=ExecMainStatus", "--value"),
        out=lambda call: unit["status"] + "\n",
    )
    return unit


def test_a_check_request_runs_the_check_unit_and_reports_a_newer_release(
    server, run_cave, ctx, check_unit, fake_runner, notifications, wall
):
    """Point b of the plan's round-3 review: the request service, which runs as root, never
    checks itself; it starts cave-release-check.service, which runs as the service user."""
    server.release(NEW)
    subprocess.run(["git", "fetch", "-q", "--tags", "origin"], cwd=server.root, check=True)
    asked = put_request(server, kind="check", release=None, user=None, when=wall[0])

    result = run_cave("update", "--request")

    assert result.code == 0, result.err
    assert check_unit["started"] == 1
    assert not fake_runner.matching("git", "fetch")
    assert held_by(ctx.paths.lock_file) is None
    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["id"], last["kind"], last["outcome"], last["newer"]) == (
        asked["id"],
        "check",
        "checked",
        True,
    )
    assert last["message"] == f"Checked: {NEW} is available."
    assert notifications() == []  # a check notifies nothing


@pytest.mark.parametrize(
    ("status", "outcome"),
    [("75", "busy"), ("76", "busy"), ("1", "failed")],
)
def test_a_check_that_found_the_lock_taken_is_busy_and_one_that_failed_says_so(
    server, run_cave, check_unit, fake_runner, wall, status, outcome
):
    check_unit["status"] = status
    if status == "1":
        fake_runner.on(("systemctl", "start", button.CHECK_SERVICE), rc=1, err="Job failed")
    put_request(server, kind="check", release=None, when=wall[0])

    run_cave("update", "--request")

    last = status_file(server, button.LAST_REQUEST_FILE)
    assert (last["outcome"], last["newer"]) == (outcome, None)
    assert last["ended"] is not None


def test_the_next_check_waits_a_minute_from_the_end_of_the_last(server, run_cave, check_unit, wall):
    """Point c of the plan's round-3 review, on the server: a check that took 50 seconds."""
    check_unit["took"] = 50.0
    began = wall[0]
    put_request(server, kind="check", release=None, when=began)
    run_cave("update", "--request")
    ended = began + 50

    wall[0] = began + 80  # 80 seconds after it began, 30 after it ended
    put_request(server, kind="check", release=None, when=wall[0])
    run_cave("update", "--request")
    refused = status_file(server, button.LAST_REQUEST_FILE)

    wall[0] = ended + 60
    put_request(server, kind="check", release=None, when=wall[0])
    run_cave("update", "--request")

    assert refused["outcome"] == "refused"
    assert "less than a minute after the last check ended" in refused["message"]
    assert status_file(server, button.LAST_REQUEST_FILE)["outcome"] == "checked"
    assert check_unit["started"] == 2


# ----------------------------------------------------------------- when the button is not set up
def test_a_button_that_is_not_set_up_is_said_every_run_and_notified_once_a_release(
    server, run_cave, monkeypatch, fake_runner, notifications, journal
):
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    fake_runner.on(("systemctl", "show"), out="LoadState=not-found\n")

    first = run_cave("update")
    second = run_cave("update")
    server.release(NEW)
    third = run_cave("update")

    said = [message for message in notifications() if "Install button" in message]
    assert len(said) == 2  # once for the first release, once for the new one
    assert button.PROVISION in said[0]
    for result in (first, second, third):
        assert "The Install button in Home Assistant is not set up" in result.err
    said_in_journal = "cave update: The Install button in Home Assistant is not set up"
    assert sum(line.startswith(said_in_journal) for line in journal) == 3
    assert status_file(server)["button"] == {"state": "missing", "concerned": list(button.UNITS)}


@pytest.mark.parametrize(
    ("answer", "state_name"),
    [
        ("LoadState=not-found\n", "missing"),
        ("LoadState=loaded\nUnitFileState=disabled\nActiveState=inactive\n", "disabled"),
        ("LoadState=loaded\nUnitFileState=enabled\nActiveState=failed\n", "failed"),
        (
            "LoadState=loaded\nUnitFileState=enabled\nActiveState=active\nFragmentPath=/x\n",
            "outdated",
        ),
    ],
)
def test_a_button_not_set_up_is_in_the_file_and_status_and_changes_no_exit_status(
    server, run_cave, monkeypatch, fake_runner, answer, state_name
):
    healthy = run_cave("status").code
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    fake_runner.on(("systemctl", "show"), out=answer)

    updated = run_cave("update")
    status = run_cave("status")

    assert updated.code == 0
    assert status_file(server)["button"]["state"] == state_name
    assert status.code == healthy == 0
    line = next(line for line in status.out.splitlines() if line.startswith("Install button:"))
    assert "NOT SET UP" in line
    assert button.PROVISION in line


def test_status_names_the_units_and_the_directories_and_the_command(
    server, run_cave, ctx, monkeypatch, fake_runner
):
    """As after the first update to this release, with the directories Docker made: both are
    named, and the command that puts them right."""
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    fake_runner.on(("systemctl", "show"), out="LoadState=not-found\n")
    button.create_directories(ctx.paths)
    os.chmod(server.data / button.UPDATE_DIR / button.STATUS, 0o700)

    result = run_cave("status")

    line = next(line for line in result.out.splitlines() if line.startswith("Install button:"))
    units = ", ".join(button.UNITS)
    folder = server.data / button.UPDATE_DIR / button.STATUS
    assert line == (
        f"Install button: NOT SET UP: {units} missing; {folder} has mode 0700, not 0755. "
        f"`{button.PROVISION}` sets it up."
    )
    assert result.code == 0


def test_status_shows_the_offer_the_button_and_the_last_request(server, run_cave, wall):
    server.release(NEW)
    run_cave("update", "--check")
    put_request(server, release=FIRST, when=wall[0])
    run_cave("update", "--request")
    put_request(server, when=wall[0] + 1)

    result = run_cave("status")

    assert result.code == 0, result.out
    assert re.search(
        rf"^Available: +{NEW}, which Install in Home Assistant installs; checked 20\d\d-",
        result.out,
        re.MULTILINE,
    )
    assert re.search(
        r"^Install button: not available: this machine has no systemd", result.out, re.M
    )
    assert re.search(r"^Request: +one waits", result.out, re.MULTILINE)
    assert re.search(
        rf"^Last request: +\S+: install of {FIRST}, refused\. Request refused: its release is not",
        result.out,
        re.MULTILINE,
    )
