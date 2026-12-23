"""A small real file system, for the tests of a disk that is full: a write beyond it fails with
``ENOSPC`` as on a server. A RAM-backed ``tmpfs`` on Linux (``sudo -n``, as the pipeline's
runners have), a disk image on macOS (no root). Without either the tests are skipped, but not in
the pipeline, where they must run."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest


def _run(*args: str) -> bool:
    return subprocess.run(args, capture_output=True, check=False).returncode == 0


@contextmanager
def small_disk(at: Path, mib: int) -> Iterator[Path]:
    """A file system of ``mib`` MiB mounted at ``at``."""
    at.mkdir()
    image = at.with_name(f"{at.name}.dmg")
    if sys.platform == "darwin":
        mounted = _run(
            "hdiutil", "create", "-size", f"{mib}m", "-fs", "HFS+", "-volname", "cave", str(image)
        ) and _run("hdiutil", "attach", "-nobrowse", "-mountpoint", str(at), str(image))
        unmount = ["hdiutil", "detach", "-force", str(at)]
    else:
        root = [] if os.geteuid() == 0 else ["sudo", "-n"]
        options = f"size={mib}m,uid={os.getuid()},gid={os.getgid()},mode=0700"
        mounted = _run(*root, "mount", "-t", "tmpfs", "-o", options, "tmpfs", str(at))
        unmount = [*root, "umount", "-l", str(at)]
    if not mounted:
        if os.environ.get("CI"):
            pytest.fail("no small file system could be mounted, and in the pipeline one must be")
        pytest.skip("no small file system can be mounted here")
    try:
        yield at
    finally:
        _run(*unmount)
        image.unlink(missing_ok=True)


def fill(disk: Path, leave: int, name: str = "foreign.bin") -> Path:
    """A file of someone else's on ``disk`` that leaves about ``leave`` bytes free."""
    path = disk / name
    size = shutil.disk_usage(disk).free - leave
    assert size > 0, (shutil.disk_usage(disk).free, leave)
    with open(path, "wb") as handle:
        while size > 0:
            block = min(size, 1 << 20)
            handle.write(b"\xa5" * block)
            size -= block
    return path
