"""A checkout that a power cut ended half-way (issue #380): ``cave_ops`` holds modules of two
releases, or empty ones, and often cannot be imported. The entry script makes the checkout whole
again before it imports anything, and the recovery then goes on as after any cut-off.

The releases here carry the real ``cave`` and a small ``cave_ops``, whose modules can only be
imported together when all are of one release."""

from __future__ import annotations

import fcntl
import os
import runpy
import subprocess
import sys
import threading
import time
from functools import partial

import pytest

from cave_ops.commands import _server

from .conftest import git

OLD = "v2026.11.14.1"  # FIRST of conftest.py
BASE = "v2026.11.15.1"
NEW = "v2026.11.16.1"

CLI = """\
import pkgutil
from . import commands, middle
from .{last} import TAG as last
def main(root):
    names = [info.name for info in pkgutil.iter_modules(commands.__path__)]
    for name in names:
        assert __import__("cave_ops.commands." + name, fromlist=["TAG"]).TAG == "{tag}"
    assert middle.TAG == last == "{tag}", (middle.TAG, last)
    print("{tag}", *names)
    return 0
"""


IGNORANT = """\
#!/usr/bin/env python3
import sys
from pathlib import Path
root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "ops"))
from cave_ops.cli import main
sys.exit(main(root=root))
"""
"""The ``cave`` of a release from before the marker, as far as it matters here."""


def small_cave(repo_root, tag, *, knows=True, **modules):
    """The files of a release: another ``cave``, and modules that are renamed, added and gone."""
    module = f'"""{"The same text in both releases. " * 9}"""\nTAG = "{tag}"\n'
    last = modules["last"]
    script = (repo_root / "cave").read_text() if knows else IGNORANT
    entry = script + f"# the entry script of {tag}\n"
    return {
        "cave": entry,
        "ops/cave_ops/__init__.py": "",
        "ops/cave_ops/cli.py": CLI.format(tag=tag, last=last),
        "ops/cave_ops/commands/__init__.py": "",
        f"ops/cave_ops/commands/{modules['command']}.py": module,
        "ops/cave_ops/middle.py": module,
        f"ops/cave_ops/{last}.py": module,
        "zz_the_last_file.txt": tag,
    }


def publish(server, tag, files):
    git("rm", "-rq", "--ignore-unmatch", "ops", cwd=server.origin)
    for name, text in files.items():
        path = server.origin / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    (server.origin / "cave").chmod(0o755)
    server.release(tag)
    git("fetch", "-q", "--tags", cwd=server.root)


@pytest.fixture
def two_releases(server, repo_root):
    """``BASE`` installed by hand, ``NEW`` published; whether each one's ``cave`` knows the
    marker."""

    def make(base_knows=True, new_knows=True):
        base = small_cave(repo_root, BASE, knows=base_knows, last="y_last", command="gone")
        publish(server, BASE, base)
        git("checkout", "-q", "--detach", BASE, cwd=server.root)
        server.stack.start(BASE)
        new = small_cave(repo_root, NEW, knows=new_knows, last="z_last", command="added")
        publish(server, NEW, new)
        return server

    return make


@pytest.fixture
def releases(two_releases):
    return two_releases()


@pytest.fixture
def cut(releases, killed):
    """``cut(after)``: Git's next checkout writes ``after`` files, in its order, and is killed with
    everything else. ``damage`` is what else the cut leaves."""
    server = releases

    def install(after, damage=None):
        def checkout(argv):
            server.runner.git_before.clear()
            target = argv[-1]
            listed = git(
                "diff-index", "--cached", "--no-renames", "--name-status", target, cwd=root
            )
            changes = sorted(
                (line.split("\t") for line in listed.splitlines()),
                key=lambda change: (change[0] != "A", change[1]),  # Git removes first
            )
            written = []
            for state, name in changes[:after]:
                (root / name).unlink(missing_ok=True)
                if state != "A":
                    (root / name).parent.mkdir(parents=True, exist_ok=True)
                    (root / name).write_text(git("show", f"{target}:{name}", cwd=root) + "\n")
                    written.append(root / name)
            (root / ".git" / "index.lock").write_text("")
            if damage is not None:
                damage(root, written, target)
            raise killed

        server.runner.git_before["checkout"] = checkout

    root = server.root
    return install


def let_the_locks_go(root):
    """What the kernel does when a process ends: the marker's lock goes. (The one of ``cave`` went
    as the exception left the command.)"""
    marker = (root / ".git" / _server.CHECKOUT_MARKER).stat()
    for fd in range(3, 256):
        try:
            if os.path.samestat(os.fstat(fd), marker):
                os.close(fd)
        except OSError:
            continue


def run_entry(root):
    return subprocess.run(
        [sys.executable, "-B", str(root / "cave")], capture_output=True, text=True, check=False
    )


def assert_whole(root, tag, command):
    """``cave`` starts, all of it from ``tag``, and Git finds nothing changed, added or left."""
    ran = run_entry(root)
    assert (ran.returncode, ran.stdout) == (0, f"{tag} {command}\n"), ran.stderr
    assert git("describe", "--tags", "--exact-match", cwd=root) == tag
    assert git("status", "--porcelain", "--untracked-files=all", cwd=root) == ""
    assert os.access(root / "cave", os.X_OK)
    left = [path.name for path in (root / ".git").iterdir()]
    assert not [name for name in left if name.endswith(".lock") or "cave-checkout" in name]


def import_fails(root):
    """What the entry script of before did: import, and end there."""
    code = "from cave_ops.cli import main; main(None)"
    done = subprocess.run(
        [sys.executable, "-B", "-c", code], cwd=root / "ops", capture_output=True, check=False
    )
    return done.returncode != 0


def test_cut_off_after_any_file_on_the_way_to_a_release(releases, cut, killed, ctx):
    root, new = releases.root, releases.commit_of(NEW)
    broken = 0
    for after in range(11):
        cut(after)
        with pytest.raises(killed):
            _server.check_out(ctx, new, releases.commit_of(BASE))
        let_the_locks_go(root)
        assert (root / "cave").read_text().endswith(f"# the entry script of {BASE}\n")
        broken += import_fails(root)

        assert_whole(root, BASE, "gone")

    assert (root / "zz_the_last_file.txt").read_text() == BASE
    assert broken >= 5  # else the cuts above cut nothing that matters


def test_cut_off_after_any_file_on_the_way_back(releases, cut, killed, ctx):
    root, new = releases.root, releases.commit_of(NEW)
    broken = 0
    for after in range(11):
        assert _server.check_out(ctx, new, releases.commit_of(BASE)).ok
        assert_whole(root, NEW, "added")
        cut(after)
        with pytest.raises(killed):
            _server.check_out_exactly(ctx, releases.commit_of(BASE), new, remove_added=True)
        let_the_locks_go(root)
        assert (root / "cave").read_text().endswith(f"# the entry script of {NEW}\n")
        broken += import_fails(root)

        assert_whole(root, BASE, "gone")

    assert broken >= 5


def torn(root, written, target):
    """The files Git wrote last had not reached the disk: a part, a name only, a length only."""
    for number, path in enumerate(written):
        text = path.read_bytes()
        path.write_bytes([text[: len(text) // 2], b"", b"\0" * len(text)][number % 3])


def index_empty(root, written, target):
    (root / ".git" / "index").write_bytes(b"")


def index_damaged(root, written, target):
    (root / ".git" / "index").write_bytes(b"DIRC and no more")


def head_empty(root, written, target):
    (root / ".git" / "HEAD").write_bytes(b"")


def head_moved_files_lost(root, written, target):
    """Git had ended, and nothing but its HEAD had reached the disk."""
    (root / ".git" / "HEAD").write_text(target + "\n")
    (root / ".git" / "HEAD.lock").write_text("")
    (root / ".git" / "AUTO_MERGE.lock").write_text("")
    for path in written:
        path.write_bytes(b"")


def begun_beside(root, written, target):
    """What the change of the release, or a repair, had written into ``.git`` for itself."""
    for end in (".tmp", "-HEAD", "-cave"):
        (root / ".git" / f"{_server.CHECKOUT_MARKER}{end}").write_text("half of")
    (root / ".git" / "HEAD").write_bytes(b"")


@pytest.mark.parametrize(
    "damage", [begun_beside, torn, index_empty, index_damaged, head_empty, head_moved_files_lost]
)
@pytest.mark.parametrize("after", [7, 20])
def test_what_else_a_power_cut_leaves(releases, cut, killed, ctx, damage, after):
    root = releases.root
    cut(after, damage)
    with pytest.raises(killed):
        _server.check_out(ctx, releases.commit_of(NEW), releases.commit_of(BASE))
    let_the_locks_go(root)

    assert_whole(root, BASE, "gone")


def test_an_update_cut_off_in_its_checkout_is_undone(releases, cut, killed, run_cave):
    root = releases.root
    cut(6)
    with pytest.raises(killed):
        run_cave("update")
    let_the_locks_go(root)
    assert import_fails(root)
    assert releases.record()["switch"]["phase"] == "switching"

    assert_whole(root, BASE, "gone")  # what the recovery at boot begins with
    result = run_cave("update", "--recover")

    assert result.code == 2, result.err
    assert "Rolled back" in result.err
    assert releases.record()["switch"] is None
    assert_whole(root, BASE, "gone")
    assert releases.schema() == BASE


def test_a_way_back_cut_off_in_its_checkout_is_finished(releases, cut, killed, run_cave):
    releases.stack.after["up"] = lambda release: cut(6) if release == NEW else None
    releases.stack.unhealthy.add(NEW)
    with pytest.raises(killed):
        run_cave("update")
    let_the_locks_go(releases.root)
    assert import_fails(releases.root)
    assert releases.record()["switch"]["phase"] == "rolling-back"

    assert_whole(releases.root, BASE, "gone")
    result = run_cave("update", "--recover")

    assert result.code == 2, result.err
    assert_whole(releases.root, BASE, "gone")
    assert releases.schema() == BASE


@pytest.mark.parametrize("new_knows", [True, False])
@pytest.mark.parametrize("way", ["to a release", "back"])
def test_one_whole_release_with_the_script_of_the_other_is_put_right(
    two_releases, monkeypatch, killed, run_cave, way, new_knows
):
    """A cut just before ``cave`` is renamed. Either script starts either release, and the update
    is still under way in the record, so the recovery ends it."""
    server = two_releases(new_knows=new_knows)
    root, real, cut_at = server.root, os.replace, 1
    if way == "back":
        server.stack.unhealthy.add(NEW)
        cut_at = 2
    renames = []

    def replace(source, target, **more):
        if str(target) == str(root / "cave"):
            renames.append(source)
            if len(renames) == cut_at:
                raise killed
        return real(source, target, **more)

    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(killed):
        run_cave("update")
    monkeypatch.setattr(os, "replace", real)
    assert server.record()["switch"] is not None
    if (root / ".git" / _server.CHECKOUT_MARKER).exists():
        let_the_locks_go(root)
    assert run_entry(root).returncode == 0

    result = run_cave("update", "--recover")

    assert result.code == 2, result.err
    assert server.record()["switch"] is None
    assert run_entry(root).stdout == f"{BASE} gone\n"
    assert git("describe", "--tags", "--exact-match", cwd=root) == BASE
    assert git("status", "--porcelain", "--untracked-files=all", cwd=root) == ""
    assert server.schema() == server.stack.running == BASE


def test_git_itself_killed_while_it_writes(releases, ctx):
    """The files as Git leaves them, not as this file believes: a filter kills it at one file."""
    root = releases.root
    (root / ".git" / "info" / "attributes").write_text("ops/cave_ops/z_last.py filter=cut\n")
    git("config", "filter.cut.smudge", "kill -9 $PPID", cwd=root)

    done = _server.check_out(ctx, releases.commit_of(NEW), releases.commit_of(BASE))
    let_the_locks_go(root)

    assert not done.ok
    assert (root / ".git" / "index.lock").exists()
    assert (root / "cave").read_text().endswith(f"# the entry script of {BASE}\n")
    assert import_fails(root)
    assert_whole(root, BASE, "gone")


def test_a_repair_that_is_cut_off_itself_is_done_again(releases, ctx):
    """The script stays the one that can repair until every other file is back."""
    root, base, new = releases.root, releases.commit_of(BASE), releases.commit_of(NEW)
    assert _server.check_out(ctx, new, base).ok
    (root / ".git" / _server.CHECKOUT_MARKER).write_text(f"{base} {new} {new}\n")
    (root / ".git" / "info" / "attributes").write_text("ops/cave_ops/y_last.py filter=cut\n")
    git("config", "filter.cut.smudge", "kill -9 $PPID", cwd=root)

    ran = run_entry(root)

    assert ran.returncode != 0
    assert "could not be made whole" in ran.stderr
    assert (root / "cave").read_text().endswith(f"# the entry script of {NEW}\n")

    git("config", "--remove-section", "filter.cut", cwd=root)
    assert_whole(root, BASE, "gone")


def test_an_update_that_ends_leaves_nothing_to_finish(releases, run_cave):
    result = run_cave("update")

    assert result.code == 0, result.err
    assert_whole(releases.root, NEW, "added")
    assert run_entry(releases.root).stderr == ""


def test_the_owners_changes_stay_without_a_cut(releases):
    """Only the marker says that a checkout was cut off; no other state of Git's does."""
    root = releases.root
    (root / "zz_the_last_file.txt").write_text("the owner's\n")
    (root / ".git" / "index.lock").write_text("")

    ran = run_entry(root)

    assert ran.stderr == ""
    assert (root / "zz_the_last_file.txt").read_text() == "the owner's\n"
    assert (root / ".git" / "index.lock").exists()


def test_a_file_of_the_owners_is_never_removed(releases, cut, killed, ctx):
    root = releases.root
    cut(20)
    with pytest.raises(killed):
        _server.check_out(ctx, releases.commit_of(NEW), releases.commit_of(BASE))
    let_the_locks_go(root)
    (root / "ops/cave_ops/z_last.py").write_text("# the owner's, where the release has one\n")
    (root / "notes.txt").write_text("the owner's\n")

    ran = run_entry(root)

    assert ran.returncode == 0, ran.stderr
    status = git("status", "--porcelain", "--untracked-files=all", cwd=root)
    assert status.splitlines() == ["?? notes.txt", "?? ops/cave_ops/z_last.py"]


def test_a_checkout_at_work_is_waited_for_and_left_alone(releases):
    root = releases.root
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.write_text(" ".join([releases.head()] * 3) + "\n")
    (root / "zz_the_last_file.txt").write_text("being written\n")
    entry = runpy.run_path(str(root / "cave"), run_name="cave_under_test")
    entry["_claim"].__globals__["MARKER_WAIT"] = 0.5
    with marker.open() as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        entry["_finish_checkout"](str(root))
        assert (root / "zz_the_last_file.txt").read_text() == "being written\n"
        assert marker.exists()

    entry["_finish_checkout"](str(root))
    assert (root / "zz_the_last_file.txt").read_text() == BASE
    assert not marker.exists()


@pytest.mark.parametrize(
    "text", ["", "--force main\n", f"{'a' * 40} {'b' * 40} --help\n", "a" * 40 + "\n"]
)
def test_a_marker_of_another_form_reaches_no_git(releases, text):
    root = releases.root
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.write_text(text)
    (root / ".git" / "index.lock").write_text("")

    ran = run_entry(root)

    assert (ran.returncode, ran.stdout) == (0, f"{BASE} gone\n")  # it goes on, as whole as it is
    assert "does not name three commits" in ran.stderr
    assert "git checkout --force --detach" in ran.stderr
    assert marker.exists()
    assert (root / ".git" / "index.lock").exists()  # nothing was touched


def test_a_commit_that_is_not_there_is_said_and_ends_nothing(releases):
    root = releases.root
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.write_text(f"{'a' * 40} {'b' * 40} {releases.head()}\n")

    ran = run_entry(root)

    assert (ran.returncode, ran.stdout) == (0, f"{BASE} gone\n")
    assert "could not be made whole" in ran.stderr
    assert marker.exists()
    assert git("describe", "--tags", "--exact-match", cwd=root) == BASE


def test_without_the_marker_nothing_is_checked_out(releases, run_cave):
    """What could not be repaired after a cut is not begun; the release from before runs on."""
    (releases.root / ".git" / f"{_server.CHECKOUT_MARKER}.tmp").mkdir()

    result = run_cave("update")

    assert result.code == 2, result.err
    assert git("describe", "--tags", "--exact-match", cwd=releases.root) == BASE
    checkouts = [c.args for c in releases.runner.fake.calls if c.args[:2] == ("git", "checkout")]
    assert [args[-1] for args in checkouts] == [releases.commit_of(BASE)]


def test_a_module_the_release_renamed_goes_on_the_way_back(releases, ctx):
    """Git calls a renamed file neither added nor removed; left behind, it would be a command of
    another release."""
    root, new, base = releases.root, releases.commit_of(NEW), releases.commit_of(BASE)
    assert "R0" in git("diff", "--name-status", base, new, cwd=root)
    git("restore", f"--source={new}", "--worktree", "ops/cave_ops/commands/added.py", cwd=root)

    error, kept, removed = _server.check_out_exactly(ctx, base, new, remove_added=True)

    assert (error, kept, removed) == (None, [], ["ops/cave_ops/commands/added.py"])


# ------------------------------------------------------------------------------- the order
ONE_WAY = ["flush", "mark flushed", "mark", ".git flushed", "files"]
DONE = ["flush", "unmark", ".git flushed", "cave", "root flushed"]


@pytest.fixture
def steps(releases_root, monkeypatch, killed):
    """What reaches the disk, in its order. ``steps.stop`` is the number of the step before which
    the power goes."""

    class Steps(list):
        stop = None

        def add(self, step):
            if self.stop == len(self):
                raise killed
            self.append(step)

    root, seen = releases_root, Steps()
    real = {name: getattr(os, name) for name in ("sync", "fsync", "replace", "unlink")}
    marker = root / ".git" / _server.CHECKOUT_MARKER

    def fsync(fd):
        there = os.fstat(fd)
        name = "mark flushed"
        for directory, said in ((root, "root flushed"), (root / ".git", ".git flushed")):
            if os.path.samestat(there, directory.stat()):
                name = said
        seen.add(name)
        real["fsync"](fd)

    def replace(old, new):
        named = {str(marker): "mark", str(root / "cave"): "cave"}
        seen.add(named[str(new)])
        real["replace"](old, new)

    def unlink(path, *rest, **more):
        if str(path) == str(marker):
            seen.add("unmark")
        real["unlink"](path, *rest, **more)

    run = subprocess.run

    def files(argv, *rest, **more):
        if argv[:2] == ["git", "checkout-index"] and "--stdin" in argv:
            seen.add("files")  # the repair's
        return run(argv, *rest, **more)

    monkeypatch.setattr(os, "sync", lambda: seen.add("flush"))
    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(os, "unlink", unlink)
    monkeypatch.setattr(subprocess, "run", files)
    return seen


@pytest.fixture
def releases_root(server):
    server.runner.git_before.clear()
    return server.root


def one_way(server, ctx, steps, way):
    """The change of the release under test, from a clean checkout of the other one."""
    base, new = server.commit_of(BASE), server.commit_of(NEW)
    git("checkout", "-q", "--force", "--detach", new if way == "back" else base, cwd=server.root)
    server.runner.git_before["checkout"] = lambda argv: steps.add("files")
    steps.clear()
    if way == "back":
        assert _server.check_out_exactly(ctx, base, new, remove_added=True)[0] is None
    else:
        assert _server.check_out(ctx, new, base).ok


def test_the_order_of_what_reaches_the_disk(two_releases, steps, ctx):
    """Nothing is believed to be written before it is flushed, and ``cave`` is replaced when the
    marker is gone for good."""
    server = two_releases()
    one_way(server, ctx, steps, "forward")
    assert steps == ONE_WAY + DONE
    one_way(server, ctx, steps, "back")
    assert steps == ONE_WAY + DONE


def test_the_order_when_the_script_there_does_not_know_the_marker(two_releases, steps, ctx):
    """The way back to the release that ``cave update --back`` left."""
    server = two_releases(new_knows=False)
    one_way(server, ctx, steps, "back")
    assert steps == ["flush", "cave", "root flushed", *ONE_WAY, *DONE[:3]]


def test_the_order_of_the_repair(releases, steps):
    root = releases.root
    entry = runpy.run_path(str(root / "cave"), run_name="cave_under_test")
    base, new = releases.commit_of(BASE), releases.commit_of(NEW)
    git("checkout", "-q", "--detach", NEW, cwd=root)
    (root / ".git" / _server.CHECKOUT_MARKER).write_text(f"{base} {new} {new}\n")

    entry["_finish_checkout"](str(root))

    assert steps == ["files", *DONE]
    assert_whole(root, BASE, "gone")


@pytest.mark.parametrize(
    ("way", "base_knows", "new_knows"),
    [
        ("forward", True, True),
        ("forward", True, False),
        ("back", True, True),
        ("back", True, False),
        ("back", False, True),
    ],
    ids=["to one", "to one from before the marker", "back", "back from such a one", "back to such"],
)
def test_the_power_goes_at_any_step(two_releases, steps, ctx, killed, way, base_knows, new_knows):
    """Beside a marker there is always a ``cave`` that knows it, so none stays for later; and every
    ``cave`` that may be there starts."""
    server = two_releases(base_knows, new_knows)
    root = server.root
    one_way(server, ctx, steps, way)
    marker = root / ".git" / _server.CHECKOUT_MARKER
    for stop in range(len(steps)):
        steps.stop = stop
        with pytest.raises(killed):
            one_way(server, ctx, steps, way)
        steps.stop = None
        server.runner.git_before.clear()
        if marker.exists():
            let_the_locks_go(root)
            assert _server.CHECKOUT_MARKER in (root / "cave").read_text()

        ran = run_entry(root)

        assert (ran.returncode, marker.exists()) == (0, False), (stop, ran.stderr)
        # The update is in flight, so the recovery checks out BASE; one from before the marker does
        # it like this. Then BASE installs NEW, which it does the same way.
        for release, command in ((BASE, "gone"), (NEW, "added")):
            git("checkout", "--force", "--detach", release, cwd=root)
            for name in ("ops/cave_ops/z_last.py", "ops/cave_ops/commands/added.py"):
                if release == BASE:
                    (root / name).unlink(missing_ok=True)
            for beside in ("-cave", ".tmp"):  # may stay, and is written over
                (root / ".git" / f"{_server.CHECKOUT_MARKER}{beside}").unlink(missing_ok=True)
            assert_whole(root, release, command)


def test_a_marker_that_is_out_of_date_does_nothing(releases, repo_root):
    """Somebody has checked out another release since; it stays."""
    root, later = releases.root, "v2026.11.17.1"
    publish(releases, later, small_cave(repo_root, later, last="x_last", command="later"))
    marker = root / ".git" / _server.CHECKOUT_MARKER
    base, new = releases.commit_of(BASE), releases.commit_of(NEW)
    marker.write_text(f"{base} {new} {new}\n")
    git("checkout", "-q", "--detach", later, cwd=root)

    assert_whole(root, later, "later")
    assert not marker.exists()


def test_the_script_is_not_hidden_after_a_checkout_by_hand(releases, repo_root, cut, killed, ctx):
    """The update had told Git to pass over ``cave``. Somebody then checks out a third release with
    the ``cave`` of the new one, so Git leaves the old one there: it has to say so."""
    root, later = releases.root, "v2026.11.17.1"
    files = small_cave(repo_root, later, last="x_last", command="later")
    publish(releases, later, files | {"cave": git("show", f"{NEW}:cave", cwd=root) + "\n"})
    cut(0)
    with pytest.raises(killed):
        _server.check_out(ctx, releases.commit_of(NEW), releases.commit_of(BASE))
    let_the_locks_go(root)
    (root / ".git" / "index.lock").unlink()
    git("checkout", "-q", "--force", "--detach", later, cwd=root)
    assert git("status", "--porcelain", cwd=root) == ""

    assert run_entry(root).returncode == 0
    assert git("status", "--porcelain", cwd=root).split() == ["M", "cave"]
    assert not (root / ".git" / _server.CHECKOUT_MARKER).exists()


@pytest.mark.parametrize("after", [3, 6])  # 6: files that only the other release has are there
@pytest.mark.parametrize("way", ["to a release", "back"])
def test_the_way_by_hand(releases, cut, killed, ctx, way, after):
    """What docs/operations.md gives for a repair that fails, from the state a cut leaves."""
    root = releases.root
    base, new = releases.commit_of(BASE), releases.commit_of(NEW)
    if way == "back":
        git("checkout", "-q", "--detach", new, cwd=root)
    cut(after)
    change = {
        "back": partial(_server.check_out_exactly, ctx, base, new, remove_added=True),
        "to a release": partial(_server.check_out, ctx, new, base),
    }[way]
    with pytest.raises(killed):
        change()
    let_the_locks_go(root)
    marker = root / ".git" / _server.CHECKOUT_MARKER

    (root / ".git" / "index").unlink()
    (root / ".git" / "index.lock").unlink()
    whole, other, _start = marker.read_text().split()
    git("read-tree", other, cwd=root)
    git("checkout", "-q", "--force", "--detach", whole, cwd=root)
    marker.unlink()

    ran = run_entry(root)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, f"{BASE} gone\n", "")
    assert git("status", "--porcelain", "--untracked-files=all", cwd=root) == ""


def test_the_way_by_hand_without_a_marker(releases):
    """The update to the first release with the marker leaves none. Git itself is killed here."""
    root = releases.root
    (root / ".git" / "info" / "attributes").write_text("ops/cave_ops/z_last.py filter=kill\n")
    git("config", "filter.kill.smudge", "kill -9 $PPID; cat", cwd=root)
    again = ["git", "checkout", "-q", "--force", "--detach"]
    subprocess.run([*again, NEW], cwd=root, check=False, capture_output=True)
    assert (root / ".git" / "index.lock").exists()
    git("config", "--remove-section", "filter.kill", cwd=root)
    refused = subprocess.run([*again, BASE], cwd=root, check=False, capture_output=True)
    assert refused.returncode == 128  # so the lock has to go first

    (root / ".git" / "index").unlink()
    (root / ".git" / "index.lock").unlink()
    git("read-tree", NEW, cwd=root)
    git("checkout", "-q", "--force", "--detach", BASE, cwd=root)

    ran = run_entry(root)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, f"{BASE} gone\n", "")
    assert git("status", "--porcelain", "--untracked-files=all", cwd=root) == ""


def test_a_way_back_from_a_third_release_is_finished(releases, repo_root, cut, killed, ctx):
    """HEAD was neither of the two when it began: the marker says so, and it is not out of date."""
    root, later = releases.root, "v2026.11.17.1"
    publish(releases, later, small_cave(repo_root, later, last="x_last", command="later"))
    git("checkout", "-q", "--detach", later, cwd=root)
    cut(7)
    with pytest.raises(killed):
        _server.check_out_exactly(
            ctx, releases.commit_of(BASE), releases.commit_of(NEW), remove_added=True
        )
    let_the_locks_go(root)

    ran = run_entry(root)

    assert (ran.returncode, git("describe", "--tags", cwd=root)) == (0, BASE), ran.stderr
    assert git("status", "--porcelain", "--untracked-files=no", cwd=root) == ""


# ---------------------------------------------------------------------- two commands at once
def test_a_command_beside_an_update_waits_until_its_checkout_is_done(releases, ctx):
    """The watch runs every five minutes. Both are the real ones; a filter holds Git."""
    root, new = releases.root, releases.commit_of(NEW)
    reached, hold = root / ".git" / "reached", root / ".git" / "hold"
    hold.touch()
    (root / ".git" / "info" / "attributes").write_text("ops/cave_ops/z_last.py filter=slow\n")
    wait = "touch .git/reached; while test -e .git/hold; do sleep 0.05; done; cat"
    git("config", "filter.slow.smudge", wait, cwd=root)
    done = []
    update = threading.Thread(
        target=lambda: done.append(_server.check_out(ctx, new, releases.commit_of(BASE)))
    )
    update.start()
    try:
        until = time.monotonic() + 30
        while not reached.exists() and time.monotonic() < until:
            time.sleep(0.02)
        assert import_fails(root)
        with subprocess.Popen(
            [sys.executable, "-B", str(root / "cave")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as watch:
            with pytest.raises(subprocess.TimeoutExpired):
                watch.wait(2)
            hold.unlink()
            out, err = watch.communicate(timeout=60)
    finally:
        hold.unlink(missing_ok=True)
        update.join(60)

    assert [result.ok for result in done] == [True]
    assert (watch.returncode, out, err) == (0, f"{NEW} added\n", "")
    reached.unlink()
    assert_whole(root, NEW, "added")


def test_a_marker_that_goes_while_its_lock_is_taken_is_none(releases, monkeypatch):
    """The checkout ended between the look at the marker and the lock on it."""
    root = releases.root
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.write_text(" ".join([releases.head()] * 3) + "\n")
    entry = runpy.run_path(str(root / "cave"), run_name="cave_under_test")
    real = fcntl.flock

    def flock(fd, how):
        marker.unlink()
        real(fd, how)

    monkeypatch.setattr(fcntl, "flock", flock)

    assert entry["_claim"](str(marker)) == -1


@pytest.mark.parametrize(
    ("argv", "seconds"),
    [
        (["update", "--recover"], 600),  # runs once at boot
        (["update", "--check"], 30),  # its unit ends it after two minutes
        (["watch"], 30),
    ],
)
def test_how_long_a_command_waits(releases, monkeypatch, capfd, argv, seconds):
    marker = releases.root / ".git" / _server.CHECKOUT_MARKER
    marker.touch()
    entry = runpy.run_path(str(releases.root / "cave"), run_name="cave_under_test")
    clock = [1000.0]
    monkeypatch.setattr(sys, "argv", ["cave", *argv])
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(time, "sleep", lambda wait: clock.__setitem__(0, clock[0] + wait))
    with marker.open() as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert entry["_claim"](str(marker)) == -1

    assert clock[0] - 1000 == pytest.approx(seconds, abs=1)
    waiting = "cave: another command changes the release; waiting for it ...\n"
    assert capfd.readouterr().err == waiting  # once


def test_a_command_that_waits_runs_although_nobody_reads_its_errors(releases):
    root = releases.root
    entry = (root / "cave").read_text()
    (root / "cave").write_text(entry.replace("MARKER_NOTICE = 5.0", "MARKER_NOTICE = 0.0"))
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.touch()
    unread, stderr = os.pipe()
    os.close(unread)
    with marker.open() as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with subprocess.Popen(
            [sys.executable, "-B", str(root / "cave")], stdout=subprocess.PIPE, stderr=stderr
        ) as waiting:
            with pytest.raises(subprocess.TimeoutExpired):
                waiting.wait(1)
            marker.unlink()
            fcntl.flock(held, fcntl.LOCK_UN)
            out, _ = waiting.communicate(timeout=60)
    os.close(stderr)
    assert (waiting.returncode, out.decode()) == (0, f"{BASE} gone\n")


# ------------------------------------------------------------------------------ Git refuses
def refuse(server, *words):
    server.runner.git_refuse.append((lambda argv: argv[1 : 1 + len(words)] == words, 128, "no"))


def test_a_script_that_cannot_be_compared_is_not_taken_for_the_same(releases, ctx):
    base, new = releases.commit_of(BASE), releases.commit_of(NEW)
    refuse(releases, "diff-files")
    with pytest.raises(OSError, match="does not compare cave: no"):
        _server.check_out(ctx, new, base)
    refuse(releases, "diff-files")

    failed, _kept, _removed = _server.check_out_exactly(ctx, base, new, remove_added=True)

    assert failed == "Git does not compare cave: no"
    assert (releases.root / ".git" / _server.CHECKOUT_MARKER).exists()  # so the next one ends it
    let_the_locks_go(releases.root)
    assert_whole(releases.root, BASE, "gone")


def test_the_script_is_given_free_although_git_is_busy_for_a_moment(releases, ctx):
    refuse(releases, "update-index", "--no-skip-worktree")

    assert _server.check_out(ctx, releases.commit_of(NEW), releases.commit_of(BASE)).ok

    assert git("ls-files", "-v", "cave", cwd=releases.root) == "H cave"
    assert_whole(releases.root, NEW, "added")
