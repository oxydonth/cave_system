"""``cave update``: the new release's ``check_config`` runs on a copy of the state (issue #168).

``check_config`` loads Home Assistant's registries, and a newer Home Assistant migrates a stored
file it reads and writes it back. The check's one-off container gets a stand-in state directory
(``CAVE_DATA``) with a copy of ``/config``, never the live one, and the copy is gone afterwards,
whatever the outcome (``ops/cave_ops/commands/_update_precheck.py``).
"""

from __future__ import annotations

import errno
import os
import stat
import sys
import threading
from pathlib import Path

import pytest

from cave_ops import nofollow
from cave_ops.commands import _update_precheck as precheck
from cave_ops.commands import update
from cave_ops.errors import CaveError

NEW = "v2026.11.15.1"
MIGRATED = '{"version": 1, "minor_version": 9, "key": "core.area_registry"}\n'
LEFT_OUT = (
    "home-assistant_v2.db",
    "home-assistant_v2.db-wal",
    "home-assistant_v2.db-shm",
    "home-assistant.log",
    "home-assistant.log.1",
    "backups/one.tar",
)


def precheck_dir(server) -> Path:
    return server.data / ".cave/ops/precheck"


def check_config_calls(server):
    return [
        call
        for call in server.runner.fake.calls
        if call.args[:2] == ("docker", "compose") and "check_config" in call.args
    ]


def stand_in(server) -> Path:
    """The ``CAVE_DATA`` of the check now running: the last call recorded is the check's."""
    return Path(server.runner.fake.calls[-1].env["CAVE_DATA"])


def files_with_modes(path: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(p.relative_to(path)): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
        for p in sorted(path.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def write_left_out(server) -> None:
    for name in LEFT_OUT:
        path = server.data / "homeassistant" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name}: large, and not read by check_config\n")


def migrate(server):
    """``before["check_config"]``: what a newer Home Assistant's check does to the ``/config`` it
    is given, as in issue #168: it writes a registry back in its own format."""

    def write(release):
        registry = stand_in(server) / "homeassistant/.storage/core.area_registry"
        registry.write_text(MIGRATED)

    return write


# ------------------------------------------------------------------------- what is mounted
def test_the_check_never_gets_the_live_state_directory(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0

    (call,) = check_config_calls(server)
    assert call.env["CAVE_DATA"] == str(precheck_dir(server))
    live = (str(server.data), str(server.data / "homeassistant"))
    assert not [word for word in call.args if word.startswith(live)]
    assert not [value for value in call.env.values() if value in live]


def test_the_check_gets_a_copy_of_config_with_its_modes_without_the_database(server, run_cave):
    write_left_out(server)
    live = server.data / "homeassistant"
    seen: dict[str, object] = {}

    def look(release):
        copy = stand_in(server) / "homeassistant"
        seen["files"] = files_with_modes(copy)
        seen["live"] = files_with_modes(live)
        seen["mode"] = stat.S_IMODE(copy.stat().st_mode)
        seen["mounts"] = [(stand_in(server) / mount).is_dir() for mount in precheck.UPDATE_MOUNTS]
        seen["mount modes"] = [
            stat.S_IMODE((stand_in(server) / path).stat().st_mode)
            for path in (".cave", ".cave/update", *precheck.UPDATE_MOUNTS)
        ]

    server.stack.before["check_config"] = look
    server.release(NEW)

    assert run_cave("update").code == 0

    live_files = seen["live"]
    assert isinstance(live_files, dict)
    expected = {name: content for name, content in live_files.items() if name not in LEFT_OUT}
    assert seen["files"] == expected
    assert ".storage/core.config_entries" in expected
    assert expected[".storage/core.config_entries"][1] == 0o600
    assert ".cave/token" in expected
    assert seen["mode"] == stat.S_IMODE(live.stat().st_mode)
    assert seen["mounts"] == [True, True]
    assert seen["mount modes"] == [0o700] * 4
    # The live files left out are still there, untouched.
    for name in LEFT_OUT:
        assert (live / name).is_file()


# ------------------------------------------------------------------- the live state unchanged
def test_a_check_that_writes_what_it_reads_changes_nothing_in_the_live_state(
    server, run_cave, state_tree
):
    registry = server.data / "homeassistant/.storage/core.area_registry"
    registry.write_text('{"version": 1, "minor_version": 8, "key": "core.area_registry"}\n')
    before = state_tree(server.data)
    server.stack.before["check_config"] = migrate(server)
    server.stack.fail["check_config"] = 1  # and then it refuses the configuration
    server.release(NEW)

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert "its Home Assistant rejects the configuration" in result.err + result.out
    assert state_tree(server.data) == before
    assert not precheck_dir(server).exists()


# ------------------------------------------------------------------- the copy is removed
def test_the_copy_is_gone_after_an_install(server, run_cave):
    server.release(NEW)
    made: list[bool] = []
    server.stack.before["check_config"] = lambda release: made.append(precheck_dir(server).is_dir())

    assert run_cave("update").code == 0

    assert made == [True]
    assert not precheck_dir(server).exists()


@pytest.mark.parametrize(
    ("status", "outcome"),
    [(1, "rejects the configuration"), (125, "could not run")],
    ids=["refused", "error"],
)
def test_the_copy_is_gone_after_a_refusal_or_an_error(server, run_cave, status, outcome):
    server.stack.fail["check_config"] = status
    server.release(NEW)

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert outcome in result.err + result.out
    assert not precheck_dir(server).exists()
    assert server.stack.running == "v2026.11.14.1"


@pytest.mark.parametrize(
    ("signal", "code"), [(SystemExit(143), 143), (KeyboardInterrupt(), 130)], ids=["SIGTERM", "^C"]
)
def test_the_copy_is_gone_after_an_interrupt(server, run_cave, signal, code):
    def stop(release):
        assert precheck_dir(server).is_dir()
        raise signal

    server.stack.before["check_config"] = stop
    server.release(NEW)

    assert run_cave("update").code == code

    assert not precheck_dir(server).exists()
    assert server.stack.running == "v2026.11.14.1"


def test_a_copy_left_by_a_kill_is_removed_by_the_next_update(server, run_cave):
    # SIGKILL or a power cut during the check: no `finally` ran.
    leftover = precheck_dir(server) / "homeassistant/.storage/core.config_entries"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("a copy of the state\n")
    server.stack.fail["pull"] = 1  # the next run ends before it makes a copy of its own
    server.release(NEW)

    assert run_cave("update").code == update.NOT_UPDATED

    assert ("check_config", NEW) not in server.stack.ops
    assert not precheck_dir(server).exists()


def test_a_copy_of_roots_cave_check_left_by_a_kill_is_removed_by_the_next_update(server, run_cave):
    leftover = server.data / ".cave/ops/check/homeassistant/.storage/core.config_entries"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("a copy of the state\n")
    server.stack.fail["pull"] = 1
    server.release(NEW)

    assert run_cave("update").code == update.NOT_UPDATED

    assert not (server.data / ".cave/ops/check").exists()


def test_a_stand_in_the_update_cannot_remove_refuses_it_in_one_message(
    server, run_cave, monkeypatch
):
    """The update says once that nothing was changed, and promises no removal that has just
    failed as root."""
    real_remove = precheck.remove_stand_in
    tries: list[Path] = []

    def remove(path, data):
        if path == precheck_dir(server):
            tries.append(path)
            if len(tries) == 1:  # when the copy is to be made, after clean_leftovers
                raise PermissionError(13, "Permission denied", str(path))
        return real_remove(path, data)

    monkeypatch.setattr(precheck, "remove_stand_in", remove)
    server.release(NEW)

    result = run_cave("update")

    output = result.err + result.out
    assert result.code == update.NOT_UPDATED
    assert f"{precheck_dir(server)} is left from an earlier configuration check" in output
    assert output.count("Nothing was changed") == 1
    assert "The next update removes it" not in output


def test_a_copy_that_cannot_be_made_refuses_the_update_and_is_not_remembered(
    server, run_cave, state_tree
):
    if os.geteuid() == 0:
        pytest.skip("root reads a file of mode 000")
    before = state_tree(server.data)
    unreadable = server.data / "homeassistant/.storage/core.config_entries"
    unreadable.chmod(0)
    server.release(NEW)

    try:
        result = run_cave("update")
    finally:
        unreadable.chmod(0o600)

    assert result.code == update.NOT_UPDATED
    assert "the copy of the state for the configuration check could not be made" in (
        result.err + result.out
    )
    assert ("check_config", NEW) not in server.stack.ops
    assert not precheck_dir(server).exists()
    assert NEW not in server.record()["failed"]
    assert state_tree(server.data) == before
    assert server.stack.running == "v2026.11.14.1"


# ------------------------------------------------------- how the live state is read
def live_tree(tmp_path: Path) -> tuple[Path, Path]:
    """A state directory with ``homeassistant/`` (``/config``), and a directory outside it."""
    data = tmp_path / "data"
    config = data / "homeassistant"
    (config / ".storage").mkdir(parents=True)
    (config / ".storage/core.config_entries").write_text("entries\n")
    (config / "x").mkdir()
    (config / "x/secret").write_text("decoy\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_text("not of the state\n")
    return config, outside


def copy_to(config: Path, target: Path) -> list[str]:
    """``copy_config`` of ``config`` to the new directory ``target``."""
    into = os.open(target.parent, nofollow.DIRECTORY)
    try:
        return precheck.copy_config(config, config.parent, into, target.name)
    finally:
        os.close(into)


def copied_text(target: Path) -> str:
    return "".join(p.read_text() for p in sorted(target.rglob("*")) if p.is_file())


def make_link(config: Path, outside: Path) -> None:
    """``x`` becomes a link to the outside directory; the directory itself moves aside."""
    os.rename(config / "x", config / "x.moved")
    os.symlink(outside, config / "x")


@pytest.mark.parametrize("when", ["listed", "looked-at", "opened"])
def test_a_directory_that_becomes_a_link_while_the_copy_runs_is_not_followed(
    tmp_path, monkeypatch, when
):
    config, outside = live_tree(tmp_path)
    real_listdir, real_stat = os.listdir, os.stat
    done: list[bool] = []

    def listdir(path=".", *args, **kwargs):
        names = real_listdir(path, *args, **kwargs)
        wanted = (when == "listed" and "x" in names) or (when == "opened" and names == ["secret"])
        if not done and isinstance(path, int) and wanted:
            make_link(config, outside)
            done.append(True)
        return names

    def stat_(path, *args, **kwargs):
        info = real_stat(path, *args, **kwargs)
        if not done and when == "looked-at" and path == "x" and kwargs.get("dir_fd") is not None:
            make_link(config, outside)
            done.append(True)
        return info

    monkeypatch.setattr(os, "listdir", listdir)
    monkeypatch.setattr(os, "stat", stat_)
    target = tmp_path / "copy"

    skipped = copy_to(config, target)

    monkeypatch.undo()
    assert done == [True]
    assert "not of the state" not in copied_text(target)
    assert (target / ".storage/core.config_entries").read_text() == "entries\n"
    if when == "opened":  # the directory that was opened is the one copied
        assert (target / "x/secret").read_text() == "decoy\n"
    else:
        assert not os.path.lexists(target / "x")
    assert skipped == (["x"] if when == "listed" else [])


def stack_depth() -> int:
    frame, depth = sys._getframe(), 0
    while frame is not None:
        frame, depth = frame.f_back, depth + 1
    return depth


def test_a_tree_deeper_than_the_recursion_limit_is_copied(tmp_path):
    """The walk keeps its own stack: a tree nested deeper than Python's recursion limit is copied
    whole, with no ``RecursionError``, which neither the update nor ``cave check`` would catch."""
    config, _outside = live_tree(tmp_path)
    levels = 300
    deepest = config.joinpath(*["d"] * levels)
    deepest.mkdir(parents=True)
    (deepest / "file").write_text("at the bottom\n")
    target = tmp_path / "copy"
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(stack_depth() + levels // 3)
    try:
        skipped = copy_to(config, target)
    finally:
        sys.setrecursionlimit(limit)

    assert skipped == []
    assert target.joinpath(*["d"] * levels, "file").read_text() == "at the bottom\n"
    assert (target / ".storage/core.config_entries").read_text() == "entries\n"


def test_a_link_as_the_configuration_directory_refuses_the_copy(tmp_path):
    config, outside = live_tree(tmp_path)
    config.rename(tmp_path / "moved")
    os.symlink(outside, config)

    with pytest.raises(nofollow.NotRegularFile):
        copy_to(config, tmp_path / "copy")

    assert not (tmp_path / "copy").exists()


def in_a_thread(function):
    """Run ``function`` in a thread; its result, or ``None`` when it is still running after 10
    seconds."""
    result: list[object] = []
    thread = threading.Thread(target=lambda: result.append(function()), daemon=True)
    thread.start()
    thread.join(10)
    return result[0] if result else None


@pytest.mark.parametrize("when", ["there", "replaced"])
def test_a_pipe_is_left_out_without_waiting_for_a_writer(tmp_path, monkeypatch, when):
    config, _outside = live_tree(tmp_path)
    pipe = config / ".storage/pipe"
    real_stat = os.stat
    if when == "there":
        os.mkfifo(pipe)
    else:
        pipe.write_text("a regular file when it is looked at\n")

        def stat_(path, *args, **kwargs):
            info = real_stat(path, *args, **kwargs)
            if path == "pipe" and kwargs.get("dir_fd") is not None and pipe.is_file():
                pipe.unlink()
                os.mkfifo(pipe)
            return info

        monkeypatch.setattr(os, "stat", stat_)
    target = tmp_path / "copy"

    skipped = in_a_thread(lambda: copy_to(config, target))

    monkeypatch.undo()
    if skipped is None:  # let the waiting copy go on before failing
        os.close(os.open(pipe, os.O_WRONLY | os.O_NONBLOCK))
    assert skipped == [".storage/pipe"]
    assert not os.path.lexists(target / ".storage/pipe")


def test_a_file_is_copied_up_to_the_size_it_had_when_it_was_opened(tmp_path, monkeypatch):
    config, _outside = live_tree(tmp_path)
    growing = config / ".storage/core.restore_state"
    growing.write_text("as opened\n")
    real = os.set_blocking

    def set_blocking(fd, blocking):
        if os.fstat(fd).st_ino == growing.stat().st_ino:
            with growing.open("a") as more:
                more.write("written after it was opened\n")
        return real(fd, blocking)

    monkeypatch.setattr(os, "set_blocking", set_blocking)
    target = tmp_path / "copy"

    copy_to(config, target)

    monkeypatch.undo()
    assert (target / ".storage/core.restore_state").read_text() == "as opened\n"
    assert growing.read_text().endswith("written after it was opened\n")


def test_a_file_that_disappears_while_the_copy_runs_is_left_out_without_a_word(
    tmp_path, monkeypatch
):
    config, _outside = live_tree(tmp_path)
    (config / ".storage/core.restore_state.tmp").write_text("being written\n")
    real_stat = os.stat

    def stat_(path, *args, **kwargs):
        info = real_stat(path, *args, **kwargs)
        if path == "core.restore_state.tmp" and kwargs.get("dir_fd") is not None:
            os.unlink(path, dir_fd=kwargs["dir_fd"])  # renamed into place meanwhile
        return info

    monkeypatch.setattr(os, "stat", stat_)
    target = tmp_path / "copy"

    skipped = copy_to(config, target)

    monkeypatch.undo()
    assert skipped == []
    assert (target / ".storage/core.config_entries").is_file()
    assert not (target / ".storage/core.restore_state.tmp").exists()


def test_a_link_in_config_is_left_out_and_named(server, run_cave):
    os.symlink("configuration.yaml", server.data / "homeassistant/linked.yaml")
    copied: list[bool] = []
    server.stack.before["check_config"] = lambda release: copied.append(
        os.path.lexists(stand_in(server) / "homeassistant/linked.yaml")
    )
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0
    assert copied == [False]
    assert (
        "Left out of the copy for the configuration check, as neither regular files nor "
        "directories: 'linked.yaml'." in result.out
    )


def test_the_names_left_out_are_quoted_and_at_most_twenty(server, run_cave):
    """A name in ``/config`` may hold a line break or a terminal's control sequence: the output
    shows each quoted, and of many only the first ones and how many more there are."""
    config = server.data / "homeassistant"
    odd = "evil\n\x1b[2Jname"
    os.symlink("configuration.yaml", config / odd)
    for number in range(24):
        os.symlink("configuration.yaml", config / f"link-{number:02}.yaml")
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0
    [line] = [line for line in result.out.splitlines() if line.startswith("Left out of the copy")]
    shown = ", ".join([repr(odd), *(repr(f"link-{number:02}.yaml") for number in range(19))])
    assert line == (
        "Left out of the copy for the configuration check, as neither regular files nor "
        f"directories: {shown} and 5 more."
    )
    assert "\x1b" not in result.out


def test_a_stand_in_that_is_not_a_directory_of_its_own_refuses_the_update(
    server, run_cave, monkeypatch
):
    real = precheck._server.require_own_descriptor

    def require(fd, path):
        if path.name == precheck.PRECHECK_DIR:
            raise CaveError(f"{path} belongs to uid 4711, not to uid 0, who runs this command")
        return real(fd, path)

    monkeypatch.setattr(precheck._server, "require_own_descriptor", require)
    server.release(NEW)

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert "the copy of the state for the configuration check could not be made" in (
        result.err + result.out
    )
    assert NEW not in server.record()["failed"]


# ------------------------------------------------------- how the copy is written
def elsewhere(tmp_path: Path) -> Path:
    """A directory beside the state, with a file, mode 0755 and a time of its own."""
    place = tmp_path / "elsewhere"
    place.mkdir()
    (place / "keep").write_text("not of the copy\n")
    place.chmod(0o755)
    os.utime(place, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
    return place


def as_it_is(place: Path) -> tuple[list[str], str, int, int]:
    info = place.stat()
    return (
        sorted(os.listdir(place)),
        (place / "keep").read_text(),
        stat.S_IMODE(info.st_mode),
        info.st_mtime_ns,
    )


def swap(path: Path, place: Path) -> None:
    """``path`` becomes a link to ``place``; the directory itself moves aside."""
    os.rename(path, path.with_name(f"{path.name}.moved"))
    os.symlink(place, path)


def after(monkeypatch, owner, function: str, when, then) -> None:
    """Run ``then()`` once, right after ``owner.function`` returned for a call ``when`` accepts."""
    real = getattr(owner, function)
    done: list[bool] = []

    def hooked(*args, **kwargs):
        result = real(*args, **kwargs)
        if not done and when(*args, **kwargs):
            done.append(True)
            then()
        return result

    monkeypatch.setattr(owner, function, hooked)


def named_as(name: str):
    """Whether the first argument, a name or a path, ends in ``name``."""
    return lambda path, *args, **kwargs: os.path.basename(os.fspath(path)) == name


@pytest.mark.parametrize("as_root", [False, True], ids=["user", "root"])
@pytest.mark.parametrize("when", ["made", "opened"])
def test_a_directory_of_the_copy_that_becomes_a_link_is_not_written_through(
    tmp_path, monkeypatch, when, as_root
):
    """The copy is written through open directories, as it is read: a directory of the copy
    that becomes a link once made gets no file, owner, mode or time through the link."""
    config, _outside = live_tree(tmp_path)
    (config / "x").chmod(0o750)
    os.utime(config / "x", ns=(1_500_000_000_000_000_000, 1_500_000_000_000_000_000))
    place = elsewhere(tmp_path)
    before = as_it_is(place)
    target = tmp_path / "copy"
    monkeypatch.setattr(precheck._server, "is_root", lambda: as_root)
    if when == "made":
        after(monkeypatch, os, "mkdir", named_as("x"), lambda: swap(target / "x", place))
    else:
        after(
            monkeypatch,
            nofollow,
            "make_directory",
            lambda parent, name, *args, **kwargs: name == "x",
            lambda: swap(target / "x", place),
        )

    if when == "made":
        refused = "|".join(rf"\[Errno {n}\]" for n in (errno.ENOTDIR, *nofollow.LINK_ERRORS))
        with pytest.raises(OSError, match=refused):
            copy_to(config, target)
    else:
        assert copy_to(config, target) == []

    monkeypatch.undo()
    assert os.path.islink(target / "x")
    assert as_it_is(place) == before
    if when == "opened":  # the directory opened is the one written, with the live one's details
        moved = target / "x.moved"
        assert (moved / "secret").read_text() == "decoy\n"
        assert stat.S_IMODE(moved.stat().st_mode) == 0o750
        assert moved.stat().st_mtime_ns == 1_500_000_000_000_000_000


@pytest.mark.parametrize("when", ["before", "after"])
def test_a_stand_in_that_becomes_a_link_is_not_written_through(
    server, run_cave, tmp_path, monkeypatch, when
):
    """The stand-in is made and opened from its directory's descriptor without following a link
    and written through its own descriptor."""
    place = elsewhere(tmp_path)
    before = as_it_is(place)
    if when == "before":  # made, not yet opened
        owner, function, when_called = os, "mkdir", named_as(precheck.PRECHECK_DIR)
    else:
        owner, function = precheck._server, "require_own_descriptor"

        def when_called(fd, path):
            return path.name == precheck.PRECHECK_DIR

    after(monkeypatch, owner, function, when_called, lambda: swap(precheck_dir(server), place))
    server.release(NEW)

    result = run_cave("update")

    monkeypatch.undo()
    assert as_it_is(place) == before
    assert not os.path.lexists(precheck_dir(server))
    moved = precheck_dir(server).with_name(f"{precheck.PRECHECK_DIR}.moved")
    if when == "before":
        assert result.code == update.NOT_UPDATED
        assert "the copy of the state for the configuration check could not be made" in (
            result.err + result.out
        )
        assert ("check_config", NEW) not in server.stack.ops
        assert os.listdir(moved) == []
    else:  # the copy went into the directory that was opened
        assert (moved / "homeassistant/.storage/core.config_entries").is_file()
        assert [(moved / mount).is_dir() for mount in precheck.UPDATE_MOUNTS] == [True, True]


@pytest.mark.parametrize("name", [".cave", "update", "status"])
def test_a_directory_for_the_mounts_that_becomes_a_link_is_not_written_through(
    server, run_cave, tmp_path, monkeypatch, name
):
    place = elsewhere(tmp_path)
    before = as_it_is(place)
    parents = {".cave": "", "update": ".cave", "status": ".cave/update"}

    made = precheck_dir(server) / parents[name] / name

    def link() -> None:
        swap(made, place)

    after(monkeypatch, os, "mkdir", lambda *args, **kwargs: made.is_dir(), link)
    server.release(NEW)

    result = run_cave("update")

    monkeypatch.undo()
    assert result.code == update.NOT_UPDATED
    assert ("check_config", NEW) not in server.stack.ops
    assert as_it_is(place) == before
    assert not os.path.lexists(precheck_dir(server))


@pytest.mark.parametrize("what", ["stand-in", "homeassistant", ".storage"])
def test_a_link_in_the_copy_is_removed_not_followed(server, run_cave, tmp_path, what):
    place = elsewhere(tmp_path)
    before = as_it_is(place)
    paths = {"stand-in": "", "homeassistant": "homeassistant", ".storage": "homeassistant/.storage"}

    def link(release):
        swap(precheck_dir(server) / paths[what], place)

    server.stack.before["check_config"] = link
    server.release(NEW)

    assert run_cave("update").code == 0

    assert as_it_is(place) == before
    assert not os.path.lexists(precheck_dir(server))


def test_a_stand_in_is_checked_on_its_descriptor(server, run_cave, monkeypatch):
    """What is written to is the directory opened, and it is checked to be the commands' own on
    its descriptor."""
    after(
        monkeypatch,
        nofollow,
        "make_directory",
        lambda parent, name, *args, **kwargs: name == precheck.PRECHECK_DIR,
        lambda: precheck_dir(server).chmod(0o777),
    )
    server.release(NEW)

    result = run_cave("update")

    monkeypatch.undo()
    assert result.code == update.NOT_UPDATED
    assert f"{precheck_dir(server)} can be written by its group or others" in (
        result.err + result.out
    )
    assert ("check_config", NEW) not in server.stack.ops
    assert not os.path.lexists(precheck_dir(server))


def test_leftovers_are_not_removed_through_a_linked_ops_directory(
    server, run_cave, tmp_path, monkeypatch
):
    """A copy left behind is removed through open directories as well: once ``.cave/ops`` is a
    link, the update removes nothing through it."""
    names = ("tmp", "discard", precheck.PRECHECK_DIR, "check")
    place = tmp_path / "elsewhere"
    for name in names:
        (place / name).mkdir(parents=True)
        (place / name / "keep").write_text("not of the copy\n")
    ops = server.data / ".cave/ops"
    after(
        monkeypatch,
        update.state,
        "remove_partial_snapshots",
        lambda *args, **kwargs: True,
        lambda: swap(ops, place),
    )
    server.release(NEW)

    result = run_cave("update")

    monkeypatch.undo()
    assert result.code == 1
    assert f"Not updating: {ops} is a symbolic link or not a directory" in result.err
    assert ("check_config", NEW) not in server.stack.ops
    assert sorted(os.listdir(place)) == sorted(names)
    for name in names:
        assert (place / name / "keep").read_text() == "not of the copy\n"
