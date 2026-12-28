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


def small_cave(repo_root, tag, **modules):
    """The files of a release: another ``cave``, and modules that are renamed, added and gone."""
    module = f'"""{"The same text in both releases. " * 9}"""\nTAG = "{tag}"\n'
    last = modules["last"]
    entry = (repo_root / "cave").read_text() + f"# the entry script of {tag}\n"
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


@pytest.fixture
def releases(server, repo_root):
    """``BASE`` installed by hand, ``NEW`` published."""

    def publish(tag, files):
        git("rm", "-rq", "--ignore-unmatch", "ops", cwd=server.origin)
        for name, text in files.items():
            path = server.origin / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        (server.origin / "cave").chmod(0o755)
        server.release(tag)

    publish(BASE, small_cave(repo_root, BASE, last="y_last", command="gone"))
    git("fetch", "-q", "--tags", cwd=server.root)
    git("checkout", "-q", "--detach", BASE, cwd=server.root)
    server.stack.start(BASE)
    publish(NEW, small_cave(repo_root, NEW, last="z_last", command="added"))
    return server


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
    git("fetch", "-q", "--tags", cwd=root)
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
    git("fetch", "-q", "--tags", cwd=root)
    broken = 0
    for after in range(11):
        assert _server.check_out(ctx, new, releases.commit_of(BASE)).ok
        assert_whole(root, NEW, "added")
        cut(after)
        with pytest.raises(killed):
            _server.check_out_exactly(ctx, releases.commit_of(BASE), new, remove_added=True)
        let_the_locks_go(root)
        # First of all: the other release may be one whose script repairs nothing.
        assert (root / "cave").read_text().endswith(f"# the entry script of {BASE}\n")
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
    for path in written:
        path.write_bytes(b"")


@pytest.mark.parametrize(
    "damage", [torn, index_empty, index_damaged, head_empty, head_moved_files_lost]
)
@pytest.mark.parametrize("after", [7, 20])
def test_what_else_a_power_cut_leaves(releases, cut, killed, ctx, damage, after):
    root = releases.root
    git("fetch", "-q", "--tags", cwd=root)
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


def test_git_itself_killed_while_it_writes(releases, ctx):
    """The files as Git leaves them, not as this file believes: a filter kills it at one file."""
    root = releases.root
    git("fetch", "-q", "--tags", cwd=root)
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
    git("fetch", "-q", "--tags", cwd=root)
    assert _server.check_out(ctx, new, base).ok
    (root / ".git" / _server.CHECKOUT_MARKER).write_text(f"{base} {new}\n")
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
    git("fetch", "-q", "--tags", cwd=root)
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
    marker.write_text(f"{releases.head()} {releases.head()}\n")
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


@pytest.mark.parametrize("text", ["", "--force main\n", f"{'a' * 40} --help\n", "a" * 40 + "\n"])
def test_a_marker_of_another_form_reaches_no_git(releases, text):
    root = releases.root
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.write_text(text)
    (root / ".git" / "index.lock").write_text("")

    ran = run_entry(root)

    assert (ran.returncode, ran.stdout) == (0, f"{BASE} gone\n")  # it goes on, as whole as it is
    assert "does not name two commits" in ran.stderr
    assert "git checkout --force --detach" in ran.stderr
    assert marker.exists()
    assert (root / ".git" / "index.lock").exists()  # nothing was touched


def test_a_commit_that_is_not_there_is_said_and_ends_nothing(releases):
    root = releases.root
    marker = root / ".git" / _server.CHECKOUT_MARKER
    marker.write_text(f"{'a' * 40} {'b' * 40}\n")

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
    git("fetch", "-q", "--tags", cwd=root)
    assert "R0" in git("diff", "--name-status", base, new, cwd=root)
    git("restore", f"--source={new}", "--worktree", "ops/cave_ops/commands/added.py", cwd=root)

    error, kept, removed = _server.check_out_exactly(ctx, base, new, remove_added=True)

    assert (error, kept, removed) == (None, [], ["ops/cave_ops/commands/added.py"])
