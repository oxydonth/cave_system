"""A dropped SSH session (review finding F6.3): the commands that change the home finish.

Each command runs in a process of its own on a real terminal, as its session's leader. While a real
program that it started runs, the terminal goes away: the test closes its other end, for which the
kernel sends SIGHUP, and sends SIGHUP to the whole group, as a login shell does to its jobs. Every
later write to the terminal then fails (EIO). Only Docker and Home Assistant are fakes.
"""

import contextlib
import json
import os
import pty
import signal
import subprocess
import sys
import time
import warnings

import pytest

from cave_ops import cli
from cave_ops.lock import held_by
from cave_ops.runner import SubprocessRunner

FIRST = "v2026.11.14.1"
NEW = "v2026.11.15.1"
DEADLINE = 30.0
PROGRAM = 'echo started > "$1/started"; while [ ! -e "$1/go" ]; do sleep 0.02; done; echo finished'


class Dropped:
    """How a command whose connection dropped ended."""

    def __init__(self, status, told):
        self.status = status
        """Its exit status; negative: the signal that ended it."""
        self.told = told

    def __getattr__(self, name):
        return self.told[name]


@pytest.fixture
def drop(server, ctx, tmp_path, fake_ha, notifications):
    """``drop(argv, hook)``: run ``cave`` with ``argv`` in a process of its own; ``hook(wait)``
    puts ``wait`` where the connection is to drop. With ``then``, that signal follows once the
    program has ended."""
    children = []

    def _told():
        told = tmp_path / "told.json"
        return json.loads(told.read_text()) if told.exists() else {}

    def _until(done, pid):
        """Wait for ``done()`` or the process's end, whose status is returned."""
        deadline = time.monotonic() + DEADLINE
        while not done():
            assert time.monotonic() < deadline, "the command did not get there"
            ended, status = os.waitpid(pid, os.WNOHANG)
            if ended:
                children.remove(pid)
                return os.waitstatus_to_exitcode(status)
            time.sleep(0.01)
        return None

    def run(argv, hook, *, then=None):
        meeting = tmp_path / "meeting"
        meeting.mkdir()
        master, slave = pty.openpty()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)  # pytest's own threads
            pid = os.fork()
        if pid == 0:
            status = 70
            try:
                os.close(master)
                os.login_tty(slave)  # a session of its own, on this terminal
                signal.signal(signal.SIGHUP, signal.SIG_DFL)
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                ctx.out, ctx.err = os.fdopen(1, "w"), os.fdopen(2, "w")
                programs = []

                def wait(*_args):
                    if programs:
                        return  # the connection drops once
                    programs.append(None)
                    done = SubprocessRunner().run(["sh", "-c", PROGRAM, "sh", str(meeting)])
                    programs[0] = (done.returncode, done.stdout)
                    if then is not None:
                        os.kill(os.getpid(), then)

                hook(wait)
                status = cli.main(argv, ctx=ctx)
                told = {
                    "running": server.stack.running,
                    "program": programs[0],
                    "notified": notifications(),
                    "reloaded": ("cave_heating", "reload", {}) in fake_ha.service_calls,
                    "handler": signal.getsignal(signal.SIGHUP) == signal.SIG_DFL,
                }
                (tmp_path / "told.json").write_text(json.dumps(told))
            finally:
                os._exit(status)
        os.close(slave)
        children.append(pid)
        ended = _until((meeting / "started").exists, pid)
        assert ended is None, f"the command ended before the connection dropped: {_told()}"
        os.close(master)
        with contextlib.suppress(ProcessLookupError, PermissionError):  # ended by the first one
            os.killpg(pid, signal.SIGHUP)
        # Long enough for a process that the signal ends to end.
        time.sleep(0.2)
        (meeting / "go").touch()
        return Dropped(_until(lambda: False, pid), _told())

    yield run
    for pid in children:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(pid, signal.SIGKILL)
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)


def finished(dropped, status=0):
    """It ran to its end, and so did the program it had started when the connection dropped."""
    assert dropped.status == status
    assert dropped.program == [0, "finished\n"]
    assert dropped.handler, "what SIGHUP did before the command is not back"


# ------------------------------------------------------------------------------------- update
@pytest.mark.parametrize("phase", ["pull", "down", "up"])
def test_an_update_whose_connection_drops_installs(server, drop, phase):
    """Before the switch, while it stops the stack, and while it starts the new release."""
    server.release(NEW)

    dropped = drop(["update"], lambda wait: server.stack.before.update({phase: wait}))

    finished(dropped)
    assert dropped.running == NEW
    assert server.checked_out() == NEW
    record = server.record()
    assert record["switch"] is None
    assert record["failed"] == {}
    assert any(NEW in message for message in dropped.notified), "the person is not told"
    assert held_by(server.data / ".cave/lock") is None


def test_the_way_back_whose_connection_drops_finishes(server, drop):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    def hook(wait):
        # The way back's `down`: the checkout is the new release.
        server.stack.before["down"] = lambda release: wait() if release == NEW else None

    dropped = drop(["update"], hook)

    finished(dropped, 2)
    assert dropped.running == FIRST
    assert server.checked_out() == FIRST
    assert server.schema() == FIRST
    assert server.record()["switch"] is None
    assert list(server.record()["failed"]) == [NEW]


def test_sigterm_still_stops_an_update_whose_connection_dropped(server, drop):
    """The way to stop it from another session: a clean way back, as without the hangup."""
    server.release(NEW)

    def hook(wait):
        server.stack.before["up"] = lambda release: wait() if release == NEW else None

    dropped = drop(["update"], hook, then=signal.SIGTERM)

    finished(dropped, 2)
    assert dropped.running == FIRST
    assert "interrupted (SystemExit: 143)" in dropped.notified[-1]
    assert server.record()["switch"] is None


# --------------------------------------------------------------------------- backup and restore
@pytest.fixture
def backups(server, ctx, tmp_path):
    directory = tmp_path / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(directory)
    env = server.root / ".env"
    env.write_text(env.read_text() + f"CAVE_BACKUP_DIR={directory}\n")
    return directory


def test_a_backup_whose_connection_drops_is_written(server, drop, backups):
    def hook(wait):
        def describe(argv):
            assert list(backups.glob(".*.partial")), "the archive is not begun yet"
            wait()

        server.runner.git_before["describe"] = describe

    dropped = drop(["backup"], hook)

    finished(dropped)
    [archive] = os.listdir(backups)
    assert archive.startswith("cave-backup-"), "a partial archive is left"
    assert archive in dropped.notified[-1]


@pytest.mark.parametrize("phase", ["down", "up"])
def test_a_restore_whose_connection_drops_starts_the_stack(server, drop, backups, run_cave, phase):
    """While it stops the stack, before anything is unpacked, and while it starts it again. Cut off
    in between, the home would stay without its heating control until somebody came back."""
    assert run_cave("backup").code == 0
    [archive] = backups.glob("cave-backup-*.tar.gz")
    automations = server.data / "homeassistant/automations.yaml"
    before = automations.read_text()
    automations.write_text("- changed: since\n")

    dropped = drop(
        ["restore", str(archive)], lambda wait: server.stack.before.update({phase: wait})
    )

    finished(dropped)
    assert dropped.running == FIRST
    assert automations.read_text() == before
    assert not (server.data / ".cave/ops/restore.json").exists()
    assert not (server.data / ".cave/ops/restore-staging").exists()


# ------------------------------------------------------------------- the stack, by hand, and apply
@pytest.mark.parametrize(
    ("argv", "phase", "running"),
    [
        (["up"], "up", FIRST),
        (["down"], "down", None),
        (["restart", "homeassistant"], "restart", FIRST),
        (["apply"], "dashboard", FIRST),
    ],
    ids=lambda value: value[0] if isinstance(value, list) else "",
)
def test_the_other_commands_that_change_the_home_finish(
    server, drop, fake_ha, argv, phase, running
):
    fake_ha.services["cave_heating"] = ["reload"]

    dropped = drop(argv, lambda wait: server.stack.before.update({phase: wait}))

    finished(dropped)
    assert dropped.running == running
    assert (server.data / ".cave/stopped.json").exists() == (argv == ["down"])
    assert dropped.reloaded == (argv == ["apply"])


# ---------------------------------------------------------------------- the terminal that is gone
TALKS = """
import os, sys
os.login_tty(int(sys.argv[1]))
import signal
signal.signal(signal.SIGHUP, signal.SIG_IGN)
from cave_ops.context import write_line
os.write(int(sys.argv[2]), b"x")
os.read(int(sys.argv[3]), 1)
for _ in range(3):
    write_line(sys.stdout, "to nobody")
gone = os.path.samestat(os.fstat(1), os.stat(os.devnull))
sys.exit(0 if gone else 3)
"""


def test_a_terminal_that_hung_up_is_replaced_by_dev_null(repo_root):
    """The line that could not be written stays in Python's buffer: without /dev/null in its place
    the flush at exit fails on it, and a command that ended well would exit with 120."""
    master, slave = pty.openpty()
    ready, ready_end = os.pipe()
    go_end, go = os.pipe()
    process = subprocess.Popen(
        [sys.executable, "-c", TALKS, str(slave), str(ready_end), str(go_end)],
        env={**os.environ, "PYTHONPATH": str(repo_root / "ops")},
        pass_fds=(slave, ready_end, go_end),
    )
    try:
        for fd in (slave, ready_end, go_end):
            os.close(fd)
        assert os.read(ready, 1) == b"x"
        os.close(master)
        os.write(go, b"x")
        assert process.wait(timeout=DEADLINE) == 0
    finally:
        process.kill()
        process.wait()
        os.close(ready)
        os.close(go)
