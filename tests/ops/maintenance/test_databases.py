"""How ``cave backup`` copies a database that Home Assistant is writing, and how a copy is checked
(``commands/_databases``, ``_database_child``): with real SQLite files, a writer in a process of
its own as Home Assistant is one, and the real child, which here runs as the user of the tests. As
root, with its walls, only the server rehearsal runs it (tests/server/04-backup.sh, walls.py)."""

from __future__ import annotations

import os
import signal
import socket
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from cave_ops.commands import _databases
from cave_ops.runner import Result, SubprocessRunner

NAME = "home-assistant_v2.db"
WRITER = """
    import os, sqlite3, sys
    path, checkpoint = sys.argv[1:]
    con = sqlite3.connect(path, timeout=30, isolation_level=None)
    con.execute(f"PRAGMA wal_autocheckpoint={checkpoint}")
    n = con.execute("SELECT max(n) FROM pairs").fetchone()[0]
    while True:
        n += 1
        con.execute("BEGIN IMMEDIATE")
        for table in ("pairs", "others"):
            con.execute(f"INSERT INTO {table} VALUES (?, ?)", (n, os.urandom(3000)))
        con.execute(f"UPDATE pairs SET payload = ? WHERE n = {n % 400 + 1}", (os.urandom(3000),))
        con.execute("COMMIT")
        print(n, flush=True)
"""


@pytest.fixture
def home(tmp_path):
    """The directory of the live database and one for the work."""
    (tmp_path / "config").mkdir()
    (tmp_path / "work").mkdir()
    return tmp_path


def make(path, *, wal=True, rows=400):
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    for table in ("pairs", "others"):
        con.execute(f"CREATE TABLE {table} (n INTEGER PRIMARY KEY, payload BLOB)")
        con.executemany(
            f"INSERT INTO {table} VALUES (?, ?)",  # noqa: S608 (the two names above)
            ((n, os.urandom(3000)) for n in range(1, rows + 1)),
        )
    con.commit()
    con.close()


def socket_at(path):
    """A Unix socket at ``path``; through its directory, as an address is at most 108 bytes."""
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        with socket.socket(socket.AF_UNIX) as one:
            one.bind(f"/proc/self/fd/{directory}/{path.name}")
    finally:
        os.close(directory)


def copied(home, runner=None):
    """``_databases.copy`` of the live database; the path of the copy."""
    target = home / "work" / "file"
    target.unlink(missing_ok=True)
    directory = os.open(home / "config", os.O_RDONLY)
    try:
        _databases.copy(runner or SubprocessRunner(), NAME, directory, home / "work", target)
    finally:
        os.close(directory)
    assert os.listdir(home / "work") == ["file"], "the cell is gone"
    return target


def numbers(path):
    """The rows of both tables, which every transaction of the writer adds to alike."""
    con = sqlite3.connect(path)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        pairs, others = (
            [n for (n,) in con.execute(f"SELECT n FROM {table} ORDER BY n")]  # noqa: S608
            for table in ("pairs", "others")
        )
    finally:
        con.close()
    assert pairs == others
    return pairs


@pytest.fixture
def writer(home):
    """``writer(checkpoint)`` starts Home Assistant: a process that commits without a break and
    folds its WAL in after ``checkpoint`` pages. ``writer.said()`` is the last row committed."""
    started = []

    class Writer:
        def __init__(self, checkpoint):
            self.last = 0
            self.process = subprocess.Popen(
                [
                    sys.executable,
                    "-c",
                    textwrap.dedent(WRITER),
                    str(home / "config" / NAME),
                    str(checkpoint),
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
            self.reader = threading.Thread(target=self.read, daemon=True)
            self.reader.start()
            started.append(self)
            self.wait_for(1)

        def read(self):
            for line in self.process.stdout:
                self.last = int(line)

        def wait_for(self, more):
            until = self.last + more
            deadline = time.monotonic() + 30
            while self.last < until:
                assert self.process.poll() is None, "the writer ended"
                assert time.monotonic() < deadline
                time.sleep(0.005)

    yield Writer
    for one in started:
        one.process.kill()
        one.process.wait()
        # The reader reads to the pipe's end and may go on a moment after the process is gone,
        # and Home Assistant's test plugin fails a test that leaves a thread behind.
        one.reader.join(30)
        assert not one.reader.is_alive(), "the writer's output is still being read"
        one.process.stdout.close()


# ----------------------------------------------------------------------- a live database
@pytest.mark.parametrize("wal", [True, False], ids=["wal", "journal"])
def test_a_database_being_written_is_copied_as_it_was_at_one_moment(home, writer, wal):
    """The writer folds its WAL in and starts it over all the time, and changes old rows, so that
    a copy of the bare files, or without the locks, is a mixture of moments."""
    make(home / "config" / NAME, wal=wal)
    home_assistant = writer(20)

    for _ in range(8):
        before = home_assistant.last
        found = numbers(copied(home))
        assert found == list(range(1, len(found) + 1))
        assert before <= len(found) <= home_assistant.last + 1
        home_assistant.wait_for(1)


def test_while_it_is_copied_the_writer_goes_on_but_does_not_start_its_wal_over(
    home, writer, monkeypatch
):
    path = home / "config" / NAME
    make(path)
    home_assistant = writer(20)
    real, grown = _databases._write, []

    def slowly(fd, target):
        real(fd, target)
        if target.name == "db":
            wal = path.with_name(f"{NAME}-wal")
            salt = wal.read_bytes()[16:24]
            size = wal.stat().st_size
            home_assistant.wait_for(60)
            assert wal.read_bytes()[16:24] == salt, "the WAL was started over"
            grown.append(wal.stat().st_size - size)

    monkeypatch.setattr(_databases, "_write", slowly)
    found = numbers(copied(home))

    assert found == list(range(1, len(found) + 1))
    [more] = grown
    assert more > 60 * 3000


def test_what_only_the_wal_holds_is_in_the_copy_also_after_a_crash(home, writer):
    make(home / "config" / NAME)
    home_assistant = writer(0)
    home_assistant.wait_for(20)
    home_assistant.process.send_signal(signal.SIGKILL)
    home_assistant.process.wait()
    time.sleep(0.2)

    found = numbers(copied(home))

    assert len(found) >= home_assistant.last > 400


def test_the_copy_has_no_free_pages(home):
    path = home / "config" / NAME
    make(path)
    con = sqlite3.connect(path)
    con.execute("DELETE FROM pairs WHERE n % 5 < 2")
    con.execute("DELETE FROM others WHERE n % 5 < 2")
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()

    assert copied(home).stat().st_size < 0.7 * path.stat().st_size


def test_a_database_vacuum_cannot_copy_is_copied_page_by_page(home, monkeypatch, tmp_path):
    """A stand-in for a database that ``VACUUM`` refuses: the child without that way."""
    make(home / "config" / NAME)
    text = _databases.CHILD.read_text()
    changed = text.replace("VACUUM INTO 'copy'", "VACUUM INTO NOTHING")
    assert changed != text
    child = tmp_path / "child.py"
    child.write_text(changed)
    monkeypatch.setattr(_databases, "CHILD", child)

    assert numbers(copied(home)) == list(range(1, 401))


# ------------------------------------------------------------- what cannot be copied as one
def test_a_damaged_database_is_not_copied(home):
    path = home / "config" / NAME
    make(path)
    content = bytearray(path.read_bytes())
    content[8192:200_000] = os.urandom(200_000 - 8192)
    path.write_bytes(content)

    with pytest.raises(_databases.NotCopied):
        copied(home)
    assert os.listdir(home / "work") == []


@pytest.mark.parametrize("held", ["pending", "exclusive"])
def test_a_database_that_stays_locked_is_given_up(home, monkeypatch, held):
    """Held by another process, as a writer that never ends holds it."""
    make(home / "config" / NAME, wal=False)
    monkeypatch.setattr(_databases, "PATIENCE", 0.5)
    start, length = {"pending": (0x40000000, 1), "exclusive": (0x40000002, 510)}[held]
    code = (
        "import fcntl, sys, time; f = open(sys.argv[1], 'r+b'); "
        f"fcntl.lockf(f, fcntl.LOCK_EX, {length}, {start}); print('held', flush=True); "
        "time.sleep(60)"
    )
    holder = subprocess.Popen(
        [sys.executable, "-c", code, str(home / "config" / NAME)], stdout=subprocess.PIPE
    )
    try:
        assert holder.stdout.readline() == b"held\n"
        with pytest.raises(_databases.NotCopied, match="in use"):
            copied(home)
    finally:
        holder.kill()
        holder.wait()
        holder.stdout.close()
    assert numbers(copied(home)) == list(range(1, 401)), "once it is free"


def test_a_database_replaced_while_it_is_copied_is_copied_anew(home, monkeypatch):
    """Home Assistant puts a damaged one aside and starts another under its name."""
    path = home / "config" / NAME
    make(path, rows=400)
    make(home / "config" / "new", rows=7)
    real = _databases._write

    def write(fd, target):
        real(fd, target)
        if (home / "config" / "new").exists():
            os.replace(home / "config" / "new", path)

    monkeypatch.setattr(_databases, "_write", write)

    assert numbers(copied(home)) == list(range(1, 8))


def test_a_database_opened_while_it_is_copied_is_copied_anew(home, monkeypatch):
    """Nobody had it open, so there was no ``-shm`` file whose lock would have kept what came in
    from folding its WAL in and starting it over between the two halves of the copy."""
    path = home / "config" / NAME
    make(path)
    real, opened = _databases._write, []
    code = (
        "import sqlite3, sys, os; c = sqlite3.connect(sys.argv[1]); "
        "c.execute('UPDATE pairs SET payload = zeroblob(3000)'); c.commit(); "
        "assert c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()[0] == 0; os._exit(0)"
    )

    def write(fd, target):
        if opened:
            real(fd, target)
            return
        half = os.fstat(fd).st_size // 2
        first = os.pread(fd, half, 0)
        subprocess.run([sys.executable, "-c", code, str(path)], check=True)
        target.write_bytes(first + os.pread(fd, 2 * half, half))
        opened.append(target)

    monkeypatch.setattr(_databases, "_write", write)

    con = sqlite3.connect(copied(home))
    try:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        new = con.execute("SELECT count(*) FROM pairs WHERE payload = zeroblob(3000)").fetchone()
    finally:
        con.close()
    assert opened
    assert new == (400,)


# -------------------------------------------------------------- opened while it is copied
FILLED = """
    import os, shutil, sqlite3, sys
    path, index = sys.argv[1:]
    con = sqlite3.connect(path, isolation_level=None)
    con.execute("PRAGMA wal_autocheckpoint=0")
    for n in range(401, 501):
        con.execute("BEGIN IMMEDIATE")
        for table in ("pairs", "others"):
            con.execute(f"DELETE FROM {table} WHERE n = {n - 400}")
            con.execute(f"INSERT INTO {table} VALUES (?, ?)", (n, os.urandom(3000)))
        con.execute("COMMIT")
        if n == 440:
            shutil.copyfile(f"{path}-shm", index)
    os._exit(0)
"""
OPENED = """
    import os, sqlite3, sys
    con = sqlite3.connect(sys.argv[1], timeout=30, isolation_level=None)
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    last = con.execute("SELECT max(n) FROM pairs").fetchone()[0]
    for n in (last + 1, last + 2):
        con.execute("BEGIN IMMEDIATE")
        for table in ("pairs", "others"):
            con.execute(f"INSERT INTO {table} VALUES (?, ?)", (n, os.urandom(3000)))
        con.execute("COMMIT")
        if n == last + 1:
            con.execute("PRAGMA busy_timeout=0")
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()
"""


def run_python(code, *args):
    done = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr


def after_a_power_cut(home, left):
    """The live database as a power cut may leave it, whoever had it open gone: 100 commits only
    in the WAL, each a new row for an old one, and the ``-shm`` file of another moment than the
    WAL, or none. Returns the rows that SQLite finds when it reads the WAL itself, as the first to
    open the database does."""
    path = home / "config" / NAME
    wal, index = (path.with_name(NAME + suffix) for suffix in ("-wal", "-shm"))
    make(path)
    run_python(FILLED, path, home / "older-index")
    size = wal.stat().st_size
    if left == "wal shorter than the index":
        os.truncate(wal, size // 2)
    elif left == "end of the wal zeroed":
        with wal.open("r+b") as file:
            file.seek(size // 2)
            file.write(bytes(size - size // 2))
    elif left == "index older than the wal":
        index.write_bytes((home / "older-index").read_bytes())
    elif left == "no index":
        index.unlink()
    (home / "truth").mkdir()
    for file in (path, wal):
        (home / "truth" / file.name).write_bytes(file.read_bytes())
    found = numbers(home / "truth" / NAME)
    whole = left in ("index older than the wal", "no index")
    assert found[-1] == 500 if whole else 400 < found[-1] < 500
    return found


STALE = ["wal shorter than the index", "end of the wal zeroed", "index older than the wal"]


def meanwhile(monkeypatch, act, name="db"):
    """``act()`` once, when half of the first copy of ``name`` is made."""
    real, done = _databases._write, []

    def write(fd, target):
        if done or target.name != name:
            real(fd, target)
            return
        half = os.fstat(fd).st_size // 2
        first = os.pread(fd, half, 0)
        done.append(target)
        act()
        target.write_bytes(first + os.pread(fd, os.fstat(fd).st_size, half))

    monkeypatch.setattr(_databases, "_write", write)
    return done


@pytest.mark.parametrize("left", [*STALE, "no index"])
def test_home_assistant_starts_after_a_power_cut_while_the_copy_is_made(home, monkeypatch, left):
    """The first to open the database makes the index anew from the WAL, also under the locks of
    the copy: it finds every row there is and adds its own, and the copy is whole."""
    found = after_a_power_cut(home, left)
    path = home / "config" / NAME
    opened = meanwhile(monkeypatch, lambda: run_python(OPENED, path))

    copy = numbers(copied(home))

    assert opened
    both = [*found, found[-1] + 1, found[-1] + 2]
    assert copy == both
    assert numbers(path) == both, "nothing of the live database is lost"


@pytest.mark.parametrize("left", [*STALE, "no index"])
def test_a_copy_made_after_a_power_cut_before_anybody_has_opened_it(home, left):
    found = after_a_power_cut(home, left)
    before = {file.name: file.read_bytes() for file in (home / "config").iterdir()}

    assert numbers(copied(home)) == found

    after = {file.name: file.read_bytes() for file in (home / "config").iterdir()}
    assert after == before, "the live files are as they were"


def test_an_index_exchanged_while_the_database_is_copied_is_seen(home, monkeypatch):
    """The lock is on the file that was there; who opens the new one does not see it."""
    found = after_a_power_cut(home, "index older than the wal")
    path = home / "config" / NAME

    def exchange():
        path.with_name(f"{NAME}-shm").unlink()
        run_python(OPENED, path)

    opened = meanwhile(monkeypatch, exchange)

    copy = numbers(copied(home))

    assert opened
    assert copy == [*found, found[-1] + 1, found[-1] + 2]


def test_a_wal_that_begins_anew_while_it_is_copied_is_copied_anew(home, monkeypatch):
    """Started over right before the copy, which only the index says until the commit that follows
    writes over the ones in it. Between the two is a moment; here the WAL is emptied, and gets back
    what it held, to stay in it."""
    path = home / "config" / NAME
    make(path)
    code = """
        import sqlite3, sys
        con = sqlite3.connect(sys.argv[1], isolation_level=None)
        con.execute("PRAGMA wal_autocheckpoint=0")
        def fill(value):
            con.execute("UPDATE pairs SET payload = ?", (bytes([value]) * 3000,))
        for value in range(1, 6):
            fill(value)
        with open(sys.argv[1] + "-wal", "r+b") as wal:
            held = wal.read()
            assert con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
            wal.seek(0)
            wal.write(held)
        print("started over", flush=True)
        sys.stdin.readline()
        fill(6)
        print("written", flush=True)
        sys.stdin.readline()
    """
    with subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(code), str(path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as other:
        try:
            assert other.stdout.readline() == "started over\n"

            def write_on():
                other.stdin.write("\n")
                other.stdin.flush()
                assert other.stdout.readline() == "written\n"

            opened = meanwhile(monkeypatch, write_on, "db-wal")
            con = sqlite3.connect(copied(home))
        finally:
            other.kill()
    try:
        assert opened
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        [value] = {payload for (payload,) in con.execute("SELECT payload FROM pairs")}
    finally:
        con.close()
    assert value == bytes([6]) * 3000


def test_a_link_in_the_place_of_the_database_is_not_followed(home):
    make(home / "elsewhere")
    (home / "config" / NAME).symlink_to(home / "elsewhere")

    with pytest.raises(_databases.NotCopied, match="not a regular file"):
        copied(home)


def test_a_wal_that_is_a_link_is_not_followed(home):
    make(home / "config" / NAME)
    (home / "secret").write_text("secret")
    (home / "config" / f"{NAME}-wal").symlink_to(home / "secret")

    with pytest.raises(_databases.NotCopied, match="not a regular file"):
        copied(home)


@pytest.mark.parametrize("odd", [socket_at, os.mkfifo])
@pytest.mark.parametrize(
    ("wal", "which"),
    [(True, NAME), (True, f"{NAME}-shm"), (True, f"{NAME}-wal"), (False, f"{NAME}-journal")],
)
def test_a_socket_or_a_pipe_in_the_place_of_a_file_is_no_reason_to_stop(home, odd, wal, which):
    make(home / "config" / NAME, wal=wal)
    (home / "config" / which).unlink(missing_ok=True)
    odd(home / "config" / which)

    with pytest.raises(_databases.NotCopied, match="not a regular file"):
        copied(home)


# ------------------------------------------------------------------------------ the child
class Answers(SubprocessRunner):
    """A runner that keeps how the child was started and answers for it."""

    def __init__(self, status=0, out="", err="", leave=None):
        self.answer, self.leave, self.calls = (status, out, err), leave, []

    def run(self, args, **options):
        self.calls.append((tuple(args), options))
        if self.leave is not None:
            self.leave(options["cwd"])
        return Result(tuple(args), *self.answer)


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ((124, "", ""), _databases.NotCopied),
        ((-9, "confined\n", ""), _databases.NotCopied),
        ((137, "confined\n", "Killed\n"), _databases.NotCopied),
        ((0, "confined\ndamaged\n", ""), _databases.NotCopied),
        ((0, "confined\nok\n", ""), _databases.NotCopied),  # it left no copy
        ((1, "", "unshare: unshare failed: Operation not permitted\n"), _databases.NotConfined),
        ((127, "", "env: command not found\n"), _databases.NotConfined),
        ((0, "ok\n", ""), _databases.NotConfined),
        ((0, "confined\nfull\n", ""), OSError),
    ],
)
def test_what_the_child_ends_with(home, answer, problem):
    make(home / "config" / NAME)

    with pytest.raises(problem):
        copied(home, Answers(*answer))
    assert os.listdir(home / "work") == []


AS_ROOT = """
import os, resource
real, done = os.stat, []
class Process:  # root in the file system of the machine
    user, group, groups, root = 0, 0, [0], "/etc"
def call(name, free):
    def called(*args):
        if Process.user != 0 and name not in KEPT:
            raise PermissionError(1, name)
        if name in done or name not in SKIPPED:
            free(*args)
        done.append(name)
    return called
os.chroot = call("chroot", lambda path: setattr(Process, "root", os.getcwd()))
os.setgroups = call("setgroups", lambda groups: setattr(Process, "groups", groups))
os.setgid = call("setgid", lambda group: setattr(Process, "group", group))
os.setuid = call("setuid", lambda user: setattr(Process, "user", user))
os.getuid = os.geteuid = lambda: Process.user
os.getgid = os.getegid = lambda: Process.group
os.getgroups = lambda: Process.groups
os.chdir = lambda path: None
os.stat = lambda path, **options: real(Process.root if path == "/" else path, **options)
resource.setrlimit = lambda what, limits: None
"""


def child_as_root(home, skipped=(), kept=(), change=lambda text: text):
    """What the child says as a root that the tests make up: a system that keeps its user, its
    groups and its root directory. The first call of one ``skipped`` does nothing; one ``kept`` is
    allowed to every user."""
    make(home / "work" / "db", wal=False)
    text = _databases.CHILD.read_text()
    changed = change(text)
    code = f"SKIPPED, KEPT = {tuple(skipped)!r}, {tuple(kept)!r}\n{AS_ROOT}\n{changed}"
    return subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-", "check", str(_databases.NOBODY), "1000000"],
        cwd=home / "work",
        input=code,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_the_child_gives_up_root_before_it_opens_anything(home):
    done = child_as_root(home)

    assert (done.stdout.split(), done.returncode) == (["confined", "ok"], 0), done.stderr


@pytest.mark.parametrize(
    ("system", "said"),
    [
        ({"skipped": ["chroot"]}, "still another file system"),
        ({"skipped": ["setgroups"]}, "still another user"),
        ({"skipped": ["setgid"]}, "still another user"),
        ({"skipped": ["setuid"]}, "still another user"),
        ({"kept": ["chroot"]}, "chroot is still allowed"),
        ({"kept": ["setgid"]}, "setgid is still allowed"),
        ({"kept": ["setuid"]}, "setuid is still allowed"),
    ],
)
def test_a_child_that_still_has_something_of_root_opens_nothing(home, system, said):
    done = child_as_root(home, **system)

    assert done.stdout == ""
    assert f"OSError: {said}" in done.stderr


def test_a_child_whose_walls_were_not_made_opens_nothing(home):
    def without(text):
        changed = text.replace("        confine(int(uid))\n", "")
        assert changed != text
        return changed

    assert child_as_root(home, change=without).stdout == ""


def test_the_child_ends_where_the_system_does_not_let_it_shut_itself_in(home):
    """Without root, as the tests run: nothing of what it is asked to give up is granted."""
    make(home / "work" / "db", wal=False)
    if os.geteuid() == 0:
        pytest.skip("root may: the server rehearsal looks at that (tests/server/walls.py)")

    done = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-", "check", str(_databases.NOBODY), "1000000"],
        cwd=home / "work",
        input=_databases.CHILD.read_text(),
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    assert done.stdout == ""
    assert "PermissionError" in done.stderr


def test_a_child_that_is_out_of_time_says_nothing_about_the_database(home, monkeypatch, tmp_path):
    """With the real ``timeout``, as ``confined`` starts it, and a child that is not done."""
    path = home / "config" / NAME
    make(path)
    text = _databases.CHILD.read_text()
    slow = text.replace("\nmain(", "\nimport time\ncopy = check = lambda: time.sleep(60)\nmain(")
    assert slow != text
    child = tmp_path / "child.py"
    child.write_text(slow)
    monkeypatch.setattr(_databases, "CHILD", child)
    monkeypatch.setattr(_databases, "TIMEOUT", 1.0)
    walls = _databases.confined()
    limit = walls[(at := walls.index("timeout")) : at + 3]
    statuses = []

    class Limited(SubprocessRunner):
        def run(self, args, **options):
            result = super().run([*limit, *args], **{**options, "timeout": 30.0})
            statuses.append((result.returncode, result.stdout))
            return result

    with pytest.raises(_databases.NotCopied, match="stopped before it was done"):
        copied(home, Limited())
    with pytest.raises(_databases.NotCopied, match="stopped before it was done"):
        _databases.is_whole(Limited(), path, home / "work")
    assert [said for _, said in statuses] == ["confined\n"] * 2
    assert {status for status, _ in statuses} <= {137, -signal.SIGKILL}


def test_only_a_regular_file_with_one_name_is_taken_from_the_cell(home):
    make(home / "config" / NAME)
    (home / "secret").write_text("secret")

    for leave in (
        lambda cell: (cell / "copy").symlink_to(home / "secret"),
        lambda cell: os.link(home / "secret", cell / "copy"),
        lambda cell: (cell / "copy").mkdir(),
    ):
        with pytest.raises(_databases.NotCopied):
            copied(home, Answers(0, "confined\nok\n", "", leave))


def test_root_starts_the_child_shut_in_and_gives_it_the_cell_only(home, monkeypatch):
    make(home / "config" / NAME)
    given = []
    monkeypatch.setattr(_databases, "is_root", lambda: True)
    monkeypatch.setattr(os, "chown", lambda path, *ids, **_: given.append((os.fspath(path), ids)))
    monkeypatch.setattr(os, "fchown", lambda fd, *ids: given.append(("file", ids)))
    runner = Answers(1, "", "setpriv: no\n")

    with pytest.raises(_databases.NotConfined, match="setpriv: no"):
        copied(home, runner)

    [(args, options)] = runner.calls
    cell = home / "work" / "database"
    walls = _databases.confined()
    assert args[: len(walls)] == walls
    assert {"--net", "--pid", "--no-new-privs", "timeout"} <= set(walls)
    assert args[len(walls) :][:6] == (sys.executable, "-I", "-S", "-B", "-", "copy")
    assert args[-2] == str(_databases.NOBODY) != "0"
    assert options["cwd"] == cell
    assert given == [
        ("file", (_databases.NOBODY,) * 2),
        (str(cell), (_databases.NOBODY,) * 2),
    ]


# ------------------------------------------------------------------------------ the check
def test_a_whole_copy_passes_the_check_and_a_damaged_one_does_not(home):
    make(home / "whole", wal=False)
    make(home / "damaged", wal=False)
    content = bytearray((home / "damaged").read_bytes())
    content[8192:200_000] = os.urandom(200_000 - 8192)
    (home / "damaged").write_bytes(content)
    runner = SubprocessRunner()

    assert _databases.is_whole(runner, home / "whole", home / "work")
    assert not _databases.is_whole(runner, home / "damaged", home / "work")
    assert os.listdir(home / "work") == []
    for answer in (
        (124,),
        (137, "confined\n"),
        (-9, "confined\n"),
        (1, "confined\n", "MemoryError"),
    ):
        with pytest.raises(_databases.NotCopied):
            _databases.is_whole(Answers(*answer), home / "whole", home / "work")


# ------------------------------------------------------------------------- the schema's number
def recorder(path, *versions, table="schema_changes"):
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute(f"CREATE TABLE {table} (change_id INTEGER PRIMARY KEY, schema_version INTEGER)")
    con.executemany(
        f"INSERT INTO {table} (schema_version) VALUES (?)",  # noqa: S608 (the names below)
        [(version,) for version in versions],
    )
    con.commit()
    return con


def schema(home):
    directory = os.open(home / "config", os.O_RDONLY)
    try:
        return _databases.schema_version(SubprocessRunner(), NAME, directory, home / "work")
    finally:
        os.close(directory)
        assert os.listdir(home / "work") == [], "the cell is gone"


def test_the_schema_is_the_newest_entry_also_while_only_the_wal_holds_it(home):
    con = recorder(home / "config" / NAME, 53)
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("INSERT INTO schema_changes (schema_version) VALUES (50)")
        con.commit()

        assert schema(home) == 50, "the last one written, as the recorder reads it, not the highest"
    finally:
        con.close()


@pytest.mark.parametrize("table", ["schema_changes", "states"])
def test_a_database_without_an_entry_has_no_schema(home, table):
    recorder(home / "config" / NAME, table=table).close()

    assert schema(home) is None


def test_the_schema_of_what_is_no_database_is_not_guessed(home):
    (home / "config" / NAME).write_bytes(os.urandom(20_000))

    with pytest.raises(_databases.Damaged):
        schema(home)


@pytest.mark.parametrize("schema_version", ["NULL", "'fifty'"])
def test_a_schema_that_is_no_number_is_not_known(home, schema_version):
    con = recorder(home / "config" / NAME)
    con.execute(f"INSERT INTO schema_changes (schema_version) VALUES ({schema_version})")  # noqa: S608
    con.commit()
    con.close()

    with pytest.raises(_databases.NotCopied) as raised:
        schema(home)
    assert not isinstance(raised.value, _databases.Damaged)


def test_a_table_of_another_form_is_no_damage(home):
    con = sqlite3.connect(home / "config" / NAME)
    con.execute("CREATE TABLE schema_changes (change_id INTEGER PRIMARY KEY, version INTEGER)")
    con.close()

    with pytest.raises(_databases.NotCopied) as raised:
        schema(home)
    assert not isinstance(raised.value, _databases.Damaged)


@pytest.mark.parametrize("answer", [(-9, "confined\n"), (0, "confined\nunknown\n")])
def test_a_child_that_does_not_say_leaves_the_schema_unknown(home, answer):
    recorder(home / "config" / NAME, 50).close()
    directory = os.open(home / "config", os.O_RDONLY)
    try:
        with pytest.raises(_databases.NotCopied) as raised:
            _databases.schema_version(Answers(*answer), NAME, directory, home / "work")
    finally:
        os.close(directory)
    assert not isinstance(raised.value, _databases.Damaged)
