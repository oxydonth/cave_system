"""The integration's own storage files (``storage.py``): written in one step and synced, the
directory too, so that a switch turned off stays off across a power cut (concept 13.4); read so
that a damaged file is told from a missing one."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

import pytest

from custom_components.cave_garage import storage


def test_a_write_replaces_the_file_and_syncs_it_and_its_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced: list[str] = []
    real_fsync = os.fsync

    def fsync(fd: int) -> None:
        synced.append("directory" if stat.S_ISDIR(os.fstat(fd).st_mode) else "file")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fsync)
    path = tmp_path / ".storage" / "cave_garage.arrival_opening"
    storage.write(path, "cave_garage.arrival_opening", {"on": False})
    assert storage.read(path) == storage.Loaded(exists=True, data={"on": False})
    assert synced == ["file", "directory"]  # the directory after the rename
    assert list(path.parent.iterdir()) == [path]  # no temporary file left


def test_a_failed_write_raises_and_leaves_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cave_garage.state"
    storage.write(path, "cave_garage.state", {"problem": ["x"]})

    def broken(*args: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError, match="No space"):
        storage.write(path, "cave_garage.state", {"problem": []})
    assert storage.read(path).data == {"problem": ["x"]}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cave_garage.state"]


@pytest.mark.parametrize(
    "text",
    [
        "{ not json",
        "[]",
        '{"version": 1}',
        # Of another version, or of none: what it means is not known (issue #166).
        '{"version": 2, "data": {"on": false}}',
        '{"version": true, "data": {"on": false}}',
        '{"data": {"on": false}}',
    ],
)
def test_a_damaged_file_is_told_from_a_missing_one(tmp_path: Path, text: str) -> None:
    path = tmp_path / "cave_garage.state"
    assert storage.read(path) == storage.Loaded(exists=False)
    path.write_text(text)
    assert storage.read(path).damaged
