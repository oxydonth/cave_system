"""The lock of concept section 4.5 for root and the service user, in either order, and the
owner commands (`apply`, `bootstrap`, `up`, `restart`) refusing while an update or a restore is
unfinished."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import pytest

from cave_ops import lock as lock_module
from cave_ops.commands import up
from cave_ops.errors import CaveError
from cave_ops.lock import Lock, LockBusy

VALID = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)


@pytest.fixture
def home(ctx, run_cave):
    """An initialised state directory (as in test_apply.py, which cannot be imported in the
    Python 3.11 run of these tests)."""
    assert run_cave("init").code == 0
    return ctx.paths


@pytest.fixture
def initialised(run_cave, ctx):
    assert run_cave("init").code == 0
    return ctx.env


def edit(home, text=VALID):
    home.heating.write_text(text)


@pytest.fixture
def as_root(monkeypatch):
    """Pretend to be root, with CAVE_DATA and .cave owned by uid/gid 4321, and record every
    change of owner and mode instead of making it."""
    changes = []
    monkeypatch.setattr(lock_module, "_euid", lambda: 0)
    monkeypatch.setattr(lock_module, "_owner_of", lambda path: (4321, 4321))
    monkeypatch.setattr(lock_module.os, "lchown", lambda p, u, g: changes.append(("chown", u, g)))
    monkeypatch.setattr(lock_module.os, "fchown", lambda fd, u, g: changes.append(("fchown", u, g)))
    return changes


def test_root_first_gives_the_lock_and_its_directory_to_the_owner_of_the_state(tmp_path, as_root):
    path = tmp_path / "data" / ".cave" / "lock"
    (tmp_path / "data").mkdir()

    with Lock(path, "backup"):
        pass

    # The test's files belong to the test's user, not 4321: both were handed over.
    assert ("chown", 4321, 4321) in as_root  # .cave
    assert ("fchown", 4321, 4321) in as_root  # the lock file
    assert oct(path.stat().st_mode & 0o777) == "0o644"


def test_the_service_user_first_then_root_changes_no_owner(tmp_path, monkeypatch):
    path = tmp_path / "data" / ".cave" / "lock"
    (tmp_path / "data").mkdir()
    with Lock(path, "apply"):  # the service user creates it
        pass
    me = (os.getuid(), os.getgid())
    changes = []
    monkeypatch.setattr(lock_module, "_euid", lambda: 0)
    monkeypatch.setattr(lock_module, "_owner_of", lambda p: me)
    monkeypatch.setattr(lock_module.os, "fchown", lambda fd, u, g: changes.append((u, g)))
    monkeypatch.setattr(lock_module.os, "lchown", lambda p, u, g: changes.append((u, g)))

    with Lock(path, "update"):  # then root
        pass

    assert changes == []


def test_a_lock_file_the_user_cannot_write_is_still_an_exclusive_lock(tmp_path):
    path = tmp_path / ".cave" / "lock"
    path.parent.mkdir()
    path.write_text("`cave backup` (pid 1, since 2026-11-22 02:30:00)\n")
    path.chmod(0o444)  # root's 0644 file, seen by the service user

    with Lock(path, "apply"), pytest.raises(LockBusy):
        Lock(path, "update").acquire()
    assert path.read_text().startswith("`cave backup`")  # not writable: not rewritten


def test_a_directory_the_user_cannot_write_and_no_lock_file_says_what_to_do(tmp_path):
    directory = tmp_path / ".cave"
    directory.mkdir()
    directory.chmod(0o555)  # root's .cave, from an earlier version, and no lock file yet
    try:
        with pytest.raises(CaveError, match="the next root command that takes the lock"):
            Lock(directory / "lock", "apply").acquire()
    finally:
        directory.chmod(0o755)


# ---------------------------------------------------- apply and bootstrap refuse while unfinished
def unfinished_update(ctx):
    record = ctx.paths.data / ".cave" / "ops" / "update.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    switch = {
        "phase": "switching",
        "from_commit": "a" * 40,
        "from_label": "v2026.11.14.1",
        "to_release": "v2026.11.15.1",
        "to_commit": "b" * 40,
        "snapshot": "0001-x",
    }
    record.write_text(json.dumps({"switch": switch, "failed": {}}))


def unfinished_restore(ctx):
    marker = ctx.paths.data / ".cave" / "ops" / "restore.json"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"archive": "/var/backups/cave/x.tar.gz"}))


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (unfinished_update, "an update to v2026.11.15.1 was interrupted"),
        (unfinished_restore, "a restore of /var/backups/cave/x.tar.gz stopped half-way"),
    ],
)
def test_apply_refuses_while_an_update_or_restore_is_unfinished(
    run_cave,
    home,
    ctx,
    fake_runner,
    make,
    says,
):
    edit(home)
    applied = home.heating_applied.read_bytes()
    make(ctx)

    result = run_cave("apply")

    assert result.code == 1
    assert says in result.err
    assert "Nothing was changed." in result.err
    assert home.heating_applied.read_bytes() == applied
    assert fake_runner.calls == []


def test_apply_names_a_half_restored_state_even_when_heating_yaml_is_set_aside(
    run_cave, home, ctx, fake_runner
):
    """A restore that stops half-way may have moved Home Assistant's directory, and with it
    heating.yaml, aside. apply said "does not exist; run `./cave init` first", which in a
    half-restored state is the wrong advice (found by the server rehearsal). It says what
    docs/operations.md promises: "Not applied: …" and the way out."""
    home.heating.unlink()
    unfinished_restore(ctx)

    result = run_cave("apply")

    assert result.code == 1
    assert "Not applied: a restore of /var/backups/cave/x.tar.gz stopped half-way" in result.err
    assert "cave init" not in result.err + result.out
    assert fake_runner.calls == []


@pytest.mark.parametrize(
    ("make", "says"),
    [
        (unfinished_update, "an update to v2026.11.15.1 was interrupted"),
        (unfinished_restore, "stopped half-way"),
    ],
)
def test_bootstrap_refuses_while_an_update_or_restore_is_unfinished(
    initialised,
    run_cave,
    ctx,
    fake_runner,
    make,
    says,
):
    make(ctx)

    result = run_cave("bootstrap")

    assert result.code == 1
    assert says in result.err
    assert fake_runner.calls == []


def test_bootstrap_holds_the_shared_lock(initialised, run_cave, ctx, fake_runner):
    with Lock(ctx.paths.lock_file, "update"):
        result = run_cave("bootstrap")

    assert result.code == 1
    assert "`cave update`" in result.err
    assert fake_runner.calls == []


# ------------------------------------------------- up and restart refuse as apply does
STARTS = [
    (("up",), "Not started"),
    (("up", "--no-wait"), "Not started"),
    (("restart",), "Not restarted"),
    (("restart", "homeassistant"), "Not restarted"),
]
HEALTHY = "\n".join(
    json.dumps({"Service": name, "State": "running", "Health": "healthy"})
    for name in ("homeassistant", "mosquitto")
)


@pytest.mark.parametrize("make", [unfinished_update, unfinished_restore])
@pytest.mark.parametrize(("argv", "not_done"), STARTS)
def test_up_and_restart_refuse_while_an_update_or_restore_is_unfinished(
    initialised, run_cave, ctx, fake_runner, make, argv, not_done
):
    """The stack would start on a state that is half switched or half restored. They say what
    `apply` says, with its way out, and start nothing."""
    make(ctx)
    stopped = ctx.paths.stopped_record.read_bytes()  # init's: the stack has not run yet
    applied = run_cave("apply")
    assert applied.code == 1
    assert "Not applied: " in applied.err

    result = run_cave(*argv)

    assert result.code == 1
    assert result.err == applied.err.replace("Not applied: ", f"{not_done}: ")
    assert result.out == ""
    assert fake_runner.calls == [], "Compose was run"
    assert ctx.paths.stopped_record.read_bytes() == stopped


def test_up_refuses_before_it_makes_or_writes_anything(
    initialised, run_cave, ctx, fake_runner, monkeypatch
):
    """Not even the Install button's directories or the radio's configuration: the refusal
    comes first."""
    calls = []
    monkeypatch.setattr(up.button, "make_directories", lambda ctx: calls.append("directories"))
    monkeypatch.setattr(up.radio, "prepare", lambda ctx: calls.append("radio"))
    unfinished_update(ctx)

    assert run_cave("up").code == 1

    assert calls == []
    assert fake_runner.calls == []


def start_owed(ctx):
    """A restore whose state is in place, only the start of the stack is owed."""
    marker = ctx.paths.data / ".cave" / "ops" / "restore.json"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"archive": "/var/backups/cave/x.tar.gz", "start_owed": True}))


def finished_update(ctx):
    record = ctx.paths.data / ".cave" / "ops" / "update.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    failed = {"v2026.11.15.1": {"time": "2026-11-15 03:40 UTC", "reason": "not healthy"}}
    record.write_text(json.dumps({"switch": None, "failed": failed}))


@pytest.mark.parametrize("make", [lambda ctx: None, finished_update, start_owed])
@pytest.mark.parametrize(("argv", "not_done"), STARTS)
def test_up_and_restart_still_start_on_a_state_that_is_whole(
    initialised, run_cave, ctx, fake_runner, make, argv, not_done
):
    make(ctx)
    fake_runner.on(["docker", "compose", argv[0]])
    fake_runner.on(["docker", "compose", "config", "--services"], out="homeassistant\nmosquitto\n")
    fake_runner.on(["docker", "compose", "ps"], out=HEALTHY)

    result = run_cave(*argv)

    assert result.code == 0, result.err
    assert not_done not in result.err
    assert len(fake_runner.matching("docker", "compose", argv[0])) == 1


def test_root_refuses_a_linked_cave_directory(tmp_path, as_root):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    (data / ".cave").symlink_to(elsewhere)

    with pytest.raises(CaveError, match="is a symbolic link"):
        Lock(data / ".cave" / "lock", "backup").acquire()

    assert list(elsewhere.iterdir()) == []
    assert as_root == []


def test_a_holder_that_could_not_write_its_name_is_not_named_after_one_that_has_ended(tmp_path):
    """Issue #25: the service user cannot write a lock file that is still root's, so the name in
    it is whoever wrote last. A refused command named that one, long gone; now only a holder whose
    process lives is named."""
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait()
    path = tmp_path / ".cave" / "lock"
    path.parent.mkdir()
    path.write_text(f"`cave backup` (pid {ended.pid}, since 2026-11-22 02:30:00)\n")
    path.chmod(0o444)
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    with Lock(path, "apply"):  # holds it, and cannot write its name
        assert lock_module.held_by(path) == "another cave command"
        with pytest.raises(LockBusy) as busy:
            Lock(path, "update", sleep=sleep, monotonic=lambda: now[0]).acquire()

    assert "`cave backup`" not in str(busy.value)
    assert "another cave command is running" in str(busy.value)


def test_a_holder_whose_process_lives_is_named(tmp_path):
    path = tmp_path / ".cave" / "lock"
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    with Lock(path, "backup"):
        assert lock_module.held_by(path).startswith("`cave backup` (pid ")
        with pytest.raises(LockBusy, match="`cave backup`"):
            Lock(path, "update", sleep=sleep, monotonic=lambda: now[0]).acquire()
    assert now[0] >= lock_module.PATIENCE, "it gave up before its patience was over"


def test_a_holder_whose_number_a_later_process_has_is_not_named(tmp_path, monkeypatch):
    """The name in the file is believed only for the process that wrote it: one with the same
    number that started after the name was written (after a reboot) is another process."""
    path = tmp_path / ".cave" / "lock"
    path.parent.mkdir()
    path.write_text(f"`cave backup` (pid {os.getpid()}, since 2026-11-22 02:30:00)\n")
    path.chmod(0o444)
    started = []
    monkeypatch.setattr(lock_module, "_started_at", lambda pid: started[0])
    written = time.mktime(time.strptime("2026-11-22 02:30:00", "%Y-%m-%d %H:%M:%S"))

    with Lock(path, "apply"):
        started[:] = [written + 3600]
        assert lock_module.held_by(path) == "another cave command"
        started[:] = [written - 5]
        assert lock_module.held_by(path).startswith("`cave backup`")


@pytest.mark.skipif(not os.path.exists("/proc/self/stat"), reason="only Linux's /proc says it")
def test_the_start_of_a_process_is_read_on_linux():
    started = lock_module._started_at(os.getpid())

    assert started is not None
    assert started <= time.time()
    assert time.time() - started < 24 * 3600, "the test process started within the day"
