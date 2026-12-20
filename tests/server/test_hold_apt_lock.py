"""The rehearsal's holder of apt's locks (tests/server/hold-apt-lock.py), on files of its own.

In the part "provision" it holds the lock of apt's package lists and dpkg's lock while the
provisioning script runs. apt locks with ``fcntl``; a holder that took another kind of lock (as
``flock(1)`` does) would not hold apt up on Linux, and the part would prove nothing.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

HOLDER = Path(__file__).resolve().parent / "hold-apt-lock.py"


def lock_is_free(path: Path) -> bool:
    """Whether this process can take ``path``'s lock as apt does (``fcntl``), without waiting."""
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        fcntl.lockf(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    else:
        return True
    finally:
        os.close(descriptor)


def words(record: Path) -> list[str]:
    return [line.split()[0] for line in record.read_text().splitlines()] if record.exists() else []


def wait_for(condition: Callable[[], bool], limit: float = 10.0) -> bool:
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


@contextmanager
def holder(seconds: float, record: Path, *locks: Path) -> Iterator[subprocess.Popen[bytes]]:
    process = subprocess.Popen(
        [sys.executable, str(HOLDER), str(seconds), str(record), *map(str, locks)]
    )
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def test_the_locks_are_held_as_apt_takes_them_and_let_go_after_the_time(tmp_path: Path) -> None:
    lists, frontend, record = tmp_path / "lists-lock", tmp_path / "lock-frontend", tmp_path / "rec"
    with holder(1.5, record, lists, frontend) as process:
        assert wait_for(lambda: words(record) == ["held"])
        assert not lock_is_free(lists)
        assert not lock_is_free(frontend)
        assert process.wait(timeout=10) == 0
    assert words(record) == ["held", "released"]
    (_, held, held_ns), (_, released, released_ns) = (
        line.split() for line in record.read_text().splitlines()
    )
    assert float(released) - float(held) >= 1.5
    # The monotonic readings, in whole nanoseconds, never less than the time it was asked to hold
    # them: the part "provision" measures the hold with them, at least its seconds.
    assert int(released_ns) - int(held_ns) >= 1_500_000_000
    assert lock_is_free(lists)
    assert lock_is_free(frontend)


def test_it_says_held_only_once_it_holds_a_lock_another_process_had(tmp_path: Path) -> None:
    lock, record = tmp_path / "lock-frontend", tmp_path / "rec"
    descriptor = os.open(lock, os.O_RDWR | os.O_CREAT)
    fcntl.lockf(descriptor, fcntl.LOCK_EX)
    try:
        with holder(0.5, record, lock) as process:
            time.sleep(1)
            assert words(record) == []
            assert process.poll() is None
            os.close(descriptor)
            descriptor = -1
            assert process.wait(timeout=10) == 0
        assert words(record) == ["held", "released"]
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def test_without_locks_it_explains_its_arguments(tmp_path: Path) -> None:
    done = subprocess.run(
        [sys.executable, str(HOLDER), "1", str(tmp_path / "rec")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert "usage: hold-apt-lock.py SECONDS RECORD LOCK..." in done.stderr
    assert not (tmp_path / "rec").exists()
