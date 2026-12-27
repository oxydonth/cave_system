"""What copies and checks a database file: a program of its own, started by ``_databases``.

    python3 -I -S -B - copy|check|schema UID ROOM  < _database_child.py

It gets this text on its standard input, imports what it needs, and before it opens anything it
gives up what it does not need (``UID`` other than ``-``): the directory it was started in becomes
its whole file system, and it goes on as the user and group ``UID``, without capabilities. The
network, the other processes and new privileges its parent has taken from it before it started
(``_databases.confined``). When it has made sure of that (``walls``), it says ``confined`` on its
standard output, works on the files there, and says one word more:

``copy``
    ``db`` (with its ``db-wal`` or ``db-journal``) as the database it is at that moment into
    ``copy``: with ``VACUUM INTO``, without the free pages, else with SQLite's online backup; and
    ``PRAGMA quick_check`` on the result. ``ok``; ``full`` when there was no room for it;
    ``damaged`` when neither way gave a whole copy.
``check``
    ``PRAGMA integrity_check`` on ``db``, which nothing writes: ``ok`` or ``damaged``.
``schema``
    The version of the schema that Home Assistant's recorder left ``db`` with, a number; ``none``
    when it has none, ``damaged`` when SQLite says it is no whole database,
    and ``unknown`` when that could not be found out.

``ROOM`` is the most bytes a file it writes may have. Standard library only, and nothing is
imported from this repository: its files are out of reach by then.
"""

import os
import resource
import sqlite3
import sys
from collections.abc import Callable

FULL, IOERR = 13, 10
MEMORY = 1 << 30


def confine(uid: int) -> None:
    os.chroot(".")
    os.chdir("/")
    os.setgroups([])
    os.setgid(uid)
    os.setuid(uid)
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


def walls(uid: int, cell: os.stat_result) -> None:
    """That ``confine`` has done its work, by asking and by trying: ``OSError`` otherwise. The
    three calls need the three capabilities the parent leaves (``_databases.confined``)."""
    if {os.getuid(), os.geteuid(), os.getgid(), os.getegid()} != {uid} or os.getgroups():
        raise OSError("still another user")
    if not os.path.samestat(os.stat("/"), cell):
        raise OSError("still another file system")
    ways: dict[str, Callable[[], None]] = {
        "setuid": lambda: os.setuid(0),
        "setgid": lambda: os.setgid(0),
        "chroot": lambda: os.chroot("."),
    }
    for name, back in ways.items():
        try:
            back()
        except PermissionError:
            continue
        raise OSError(f"{name} is still allowed")


def compact() -> None:
    reader = sqlite3.connect("db", isolation_level=None)
    try:
        reader.execute("VACUUM INTO 'copy'")
    finally:
        reader.close()


def online() -> None:
    reader = sqlite3.connect("db", isolation_level=None)
    try:
        writer = sqlite3.connect("copy")
        try:
            reader.backup(writer)
        finally:
            writer.close()
    finally:
        reader.close()


def verdict(uri: str, check: str) -> str:
    database = sqlite3.connect(uri, uri=True)
    try:
        return "ok" if database.execute(check).fetchone()[0] == "ok" else "damaged"
    finally:
        database.close()


def full(error: sqlite3.Error) -> bool:
    """Whether what failed was the room: it says nothing about the database then."""
    code = getattr(error, "sqlite_errorcode", 0) & 0xFF
    if code != IOERR:
        return code == FULL
    disk = os.statvfs(".")
    return disk.f_bavail * disk.f_frsize < os.stat("db").st_size


def copy() -> str:
    for make in (compact, online):
        for name in ("copy", "copy-wal", "copy-shm", "copy-journal"):
            if os.path.lexists(name):
                os.unlink(name)
        try:
            make()
            if verdict("file:copy", "PRAGMA quick_check") == "ok":
                return "ok"
        except sqlite3.Error as error:
            if full(error):
                return "full"
    return "damaged"


def check() -> str:
    try:
        return verdict("file:db?mode=ro&immutable=1", "PRAGMA integrity_check")
    except sqlite3.Error:
        return "damaged"


def schema() -> str:
    """The newest entry of the recorder's table, as the recorder itself finds it."""
    database = sqlite3.connect("db")
    try:
        if not database.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_changes'"
        ).fetchone():
            return "none"
        row = database.execute(
            "SELECT schema_version FROM schema_changes ORDER BY change_id DESC LIMIT 1"
        ).fetchone()
        return str(int(row[0])) if row else "none"
    except sqlite3.Error as error:
        code = getattr(error, "sqlite_errorcode", 0) & 0xFF
        return "damaged" if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB) else "unknown"
    except (TypeError, ValueError):
        return "unknown"
    finally:
        database.close()


def main(task: str, uid: str, room: int) -> None:
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (room, room))
    if uid != "-":
        cell = os.stat(".")
        confine(int(uid))
        walls(int(uid), cell)
    print("confined", flush=True)
    print({"copy": copy, "check": check, "schema": schema}[task](), flush=True)


main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
