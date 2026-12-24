"""The rolling backups (work package 78, step 2): real archives in temporary directories, and a
real small file system for the disk that is full.

Every way in which an archive can be deleted has a test here for the case in which it must not
be."""

from __future__ import annotations

import datetime
import errno
import gzip
import io
import json
import os
import shutil
import sqlite3
import tarfile
from pathlib import Path

import pytest

from cave_ops import retention
from cave_ops.commands import _archives, _places, _server, backup

from .small_disk import fill, small_disk
from .test_backup import DB, make_database

DAY = 86400
KIB = 1024
MIB = 1024 * 1024
UTC = datetime.UTC


# ------------------------------------------------------------------------------------ helpers
def name_of(when: float) -> str:
    stamp = datetime.datetime.fromtimestamp(when, UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"cave-backup-{stamp}.tar.gz"


def make_archive(
    directory: Path,
    when: float,
    *,
    size: int = 1000,
    unreadable: bool = False,
    env: bool = True,
    written: float | None = None,
) -> Path:
    """A real archive of the command's form, named ``when``, its file written at ``written``."""
    path = directory / name_of(when)
    manifest = {"format": 1, "unreadable_databases": ["x.db"] if unreadable else []}
    members = [("data/homeassistant/blob", os.urandom(size))]
    if env:
        members.insert(0, ("env", b"CAVE_DATA=/nowhere\n"))
    members.append(("manifest.json", json.dumps(manifest).encode()))
    with tarfile.open(path, "w:gz") as archive:
        for member, content in members:
            info = tarfile.TarInfo(member)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    at = when if written is None else written
    os.utime(path, (at, at))
    return path


def names(directory: Path) -> set[str]:
    return set(os.listdir(directory))


def damage(path: Path) -> None:
    content = bytearray(path.read_bytes())
    middle = len(content) // 2
    content[middle : middle + 64] = bytes(64)
    path.write_bytes(bytes(content))


@pytest.fixture
def now(ctx) -> float:
    return ctx.wall()


@pytest.fixture
def backups(ctx, tmp_path) -> Path:
    directory = tmp_path / "backups"
    directory.mkdir()
    ctx.env["CAVE_BACKUP_DIR"] = str(directory)
    return directory


@pytest.fixture
def disk(ctx, tmp_path, monkeypatch):
    """``CAVE_BACKUP_DIR`` on a file system of its own, with a state of a few hundred KiB."""
    monkeypatch.setattr(_places, "MARGIN", 8 * MIB)
    (ctx.paths.data / "homeassistant" / "zz_blob").write_bytes(os.urandom(600 * KIB))
    with small_disk(tmp_path / "disk", 48) as mounted:
        ctx.env["CAVE_BACKUP_DIR"] = str(mounted / "backups")
        (mounted / "backups").mkdir()
        yield mounted / "backups"


@pytest.fixture
def receiver(ctx, alert_endpoint):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    return alert_endpoint


def headlines(receiver) -> list[str]:
    return [title.split(": ", 1)[1] for title in receiver.titles()]


def seed(run_cave, directory: Path, now: float, days_ago: list[float]) -> list[str]:
    """Real backups of the state as it is, under older names, oldest first as given."""
    assert run_cave("backup").code == 0
    [made] = [p for p in directory.iterdir() if _archives._NAME.fullmatch(p.name)]
    found = []
    for days in days_ago:
        when = now - days * DAY
        target = directory / name_of(when)
        shutil.copyfile(made, target)
        os.utime(target, (when, when))
        found.append(target.name)
    made.unlink()
    return found


def wanted_bytes(ctx, directory: Path) -> int:
    """What the next backup will ask for."""
    record = retention.read_record(ctx.paths) or retention.Record()
    state, database = _places.measure(ctx.paths.data)
    needed = _places.needed(directory, record, state, database, ctx.wall())
    assert needed is not None
    return needed


def last_left(ctx, **counts: int) -> None:
    """Have the record say how many archives the last run left at each place."""
    record = retention.read_record(ctx.paths) or retention.Record()
    for key, count in counts.items():
        record.places.setdefault(key, retention.Place()).count = count
    retention.write_record(ctx.paths, record)


def frees(directory: Path, name: str) -> int:
    return (directory / name).stat().st_blocks * 512


def new_ones(directory: Path, before: set[str]) -> set[str]:
    return {n for n in names(directory) - before if _archives._NAME.fullmatch(n)}


# ------------------------------------------------------------------------- V8 over many nights
def oracle(files: dict[str, tuple[float, float]], keep, now: float, just: str) -> set[str]:
    """V8, written another way: ``files`` maps a name to the time in it and its file's time."""
    ahead = {n for n, (named, _) in files.items() if named > now + 3600}
    past = sorted((n for n in files if n not in ahead), key=lambda n: files[n][0])
    if len(past) > 1 and files[past[-1]][0] - files[past[-2]][0] > 45 * DAY:
        return set(files)
    result = set(ahead) | {just}
    result |= {n for n, (_, written) in files.items() if written > now - 7 * DAY}

    def day(n):
        return datetime.datetime.fromtimestamp(files[n][0], UTC).date()

    for key, count in (
        (day, keep.days),
        (lambda n: day(n).isocalendar()[:2], keep.weeks),
        (lambda n: (day(n).year, day(n).month), keep.months),
    ):
        newest = {key(n): n for n in past}  # the last one of each group wins
        if count:
            result |= {newest[group] for group in sorted(newest)[-count:]}
    return result


@pytest.mark.parametrize(
    "keep",
    [_places.Keep(14, 4, 3), _places.Keep(14, 0, 0), _places.Keep(1, 0, 0), _places.Keep(2, 9, 0)],
    ids=str,
)
def test_400_nights_keep_exactly_what_v8_says(tmp_path, keep):
    """Nights missing, two archives in one night, the ISO years 2026 (53 weeks) and 2027, a clock
    a year ahead for one night and one set back by six hours."""
    start = datetime.datetime(2026, 3, 1, 2, 30, tzinfo=UTC).timestamp()
    files: dict[str, tuple[float, float]] = {}
    for night in range(400):
        if 100 <= night < 147 or night % 13 == 5:
            continue  # the server was off
        clock = start + night * DAY
        if night == 200:
            clock += 365 * DAY
        if night == 250:
            clock -= 6 * 3600
        for hour in [0, 1] if night % 17 == 0 else [0]:
            at = clock + hour * 3600
            made = make_archive(tmp_path, at, size=10)
            files[made.name] = (at, at)
            _places.rotate(tmp_path, keep, at, made.name, frozenset(), pytest.fail)
            expected = oracle(files, keep, at, made.name)
            assert names(tmp_path) == expected, (night, hour)
            files = {n: files[n] for n in expected}


def test_the_iso_year_counts_in_the_week(tmp_path):
    days = ["20261228", "20270103", "20270104"]  # 2026-W53, 2026-W53, 2027-W01
    stems = [f"{day}T023000Z" for day in days]
    now = retention.stamp(stems[-1])
    assert retention.kept(stems, 0, 0, now, weeks=2) == {stems[1], stems[2]}


def test_an_old_archive_fetched_yesterday_stays_for_a_week(tmp_path, now):
    keep = _places.Keep(1, 0, 0)
    fetched = make_archive(tmp_path, now - 365 * DAY, written=now - DAY)
    make_archive(tmp_path, now - DAY)  # without it the 45-day jump would keep everything
    just = make_archive(tmp_path, now)

    _places.rotate(tmp_path, keep, now + 5 * DAY, just.name, frozenset(), pytest.fail)
    assert fetched.exists()

    _places.rotate(tmp_path, keep, now + 7 * DAY, just.name, frozenset(), pytest.fail)
    assert not fetched.exists()


def test_two_archives_of_one_night_stay_for_a_week(tmp_path, now):
    first = make_archive(tmp_path, now - 3600)
    just = make_archive(tmp_path, now)
    keep = _places.Keep(14, 4, 3)

    _places.rotate(tmp_path, keep, now, just.name, frozenset(), pytest.fail)
    assert first.exists()


def test_nothing_is_rotated_when_the_archive_just_written_is_not_there(tmp_path, now):
    old = [make_archive(tmp_path, now - d * DAY) for d in (40, 39)]

    removed = _places.rotate(
        tmp_path, _places.Keep(1, 0, 0), now, name_of(now), frozenset(), pytest.fail
    )

    assert removed == []
    assert all(p.exists() for p in old)


def test_what_is_not_the_commands_own_is_never_deleted(
    server, run_cave, backups, ctx, now, tmp_path
):
    ctx.env.update(CAVE_BACKUP_KEEP="1", CAVE_BACKUP_KEEP_WEEKS="0", CAVE_BACKUP_KEEP_MONTHS="0")
    elsewhere = tmp_path / "elsewhere.tar.gz"
    elsewhere.write_bytes(b"x")
    foreign = [
        backups / "cave-backup-20200101T000000Z.tar.gz.bak",
        backups / "other-20200101T000000Z.tar.gz",
        backups / ".cave-offsite-fetch-cave-backup-20200101T000000Z.tar.gz",
    ]
    for path in foreign:
        path.write_bytes(b"x")
        os.utime(path, (now - 99 * DAY, now - 99 * DAY))
    (backups / "cave-backup-20190101T000000Z.tar.gz").mkdir()
    link = backups / "cave-backup-20180101T000000Z.tar.gz"
    link.symlink_to(elsewhere)
    # Old by their own times, so that nothing but their kind keeps them.
    for path in (link, backups / "cave-backup-20190101T000000Z.tar.gz"):
        os.utime(path, (now - 99 * DAY, now - 99 * DAY), follow_symlinks=False)
    old = make_archive(backups, now - 40 * DAY)
    make_archive(backups, now - 20 * DAY)  # no jump of 45 days, which would keep everything

    assert run_cave("backup").code == 0

    assert not old.exists(), "the command's own old archive goes"
    assert all(p.exists() for p in foreign)
    assert link.is_symlink()
    assert elsewhere.exists()
    assert (backups / "cave-backup-20190101T000000Z.tar.gz").is_dir()


# ------------------------------------------------------------------- the newest good archive
def damaged_state(ctx) -> Path:
    broken = ctx.paths.data / "homeassistant" / "home-assistant_v2.db.corrupt.2026-01-01"
    broken.write_bytes(b"SQLite format 3\x00" + os.urandom(4000))
    return broken


def test_60_nights_with_a_damaged_database_stay_bounded_and_keep_the_last_good_one(
    server, run_cave, backups, ctx
):
    clock = [ctx.wall() - 61 * DAY]
    ctx.wall = lambda: clock[0]

    def night() -> str:
        before = names(backups)
        assert run_cave("backup").code == 0
        [made] = new_ones(backups, before)
        os.utime(backups / made, (clock[0], clock[0]))
        clock[0] += DAY
        return made

    good = night()
    damaged_state(ctx)
    for number in range(60):
        if number == 30:
            retention.record_path(ctx.paths).unlink()  # the record is lost on the way
        night()

    assert (backups / good).exists()
    assert len(names(backups)) <= 14 + 4 + 3 + 1
    assert retention.read_record(ctx.paths).places["directory"].good.name == good


@pytest.mark.parametrize("record", [True, False], ids=["record", "no record"])
def test_the_last_good_one_survives_a_place_that_is_too_small(
    server, run_cave, disk, ctx, now, record, monkeypatch
):
    """Nothing but the good one and damaged ones, and room only if nearly all go."""
    monkeypatch.setattr(_places, "MARGIN", 16 * MIB)
    [good] = seed(run_cave, disk, now, [90])
    for days in range(20, 0, -1):
        make_archive(disk, now - days * DAY, size=600 * KIB, unreadable=True)
    if record:
        places = {"directory": retention.Place(good=_places.known(disk / good))}
        retention.write_record(ctx.paths, retention.Record(places=places))
    else:
        retention.record_path(ctx.paths).unlink()
    bad = sorted(names(disk) - {good})
    candidates = sum(frees(disk, n) for n in bad[:-3])
    fill(disk.parent, wanted_bytes(ctx, disk) - candidates + 300 * KIB)

    assert run_cave("backup").code == 0

    assert (disk / good).exists()
    assert set(bad[:-3]) - names(disk), "room was made from the damaged ones"


def test_an_archive_that_cannot_be_read_at_all_may_be_the_good_one(tmp_path, now):
    older = make_archive(tmp_path, now - 40 * DAY)
    locked = make_archive(tmp_path, now - 30 * DAY)
    locked.chmod(0)
    just = make_archive(tmp_path, now, unreadable=True)
    place = retention.Place()

    good = _places.find_good(tmp_path, place, now)
    _places.rotate(tmp_path, _places.Keep(1, 0, 0), now, just.name, good, pytest.fail)

    assert older.exists()
    assert locked.exists()
    assert locked.name not in {seen.name for seen in place.bad}, "not remembered as bad"


# ----------------------------------------------------------------------------- V9: making room
def test_a_small_place_loses_the_oldest_first_and_says_what_is_left(
    server, run_cave, disk, ctx, now, notifications
):
    old = seed(run_cave, disk, now, [200, 150, 100, 60, 40, 30, 20, 15, 10, 9, 8, 2, 1])
    deficit = 2 * frees(disk, old[0]) + frees(disk, old[0]) // 2
    fill(disk.parent, wanted_bytes(ctx, disk) - deficit)

    assert run_cave("backup").code == 0

    assert set(old) - names(disk) == set(old[:3])
    message = notifications()[-1]
    assert "10 left there" in message
    record = retention.read_record(ctx.paths)
    assert record.places["directory"].room is True
    status = run_cave("status").out
    assert "Backup room:" in status
    assert "for room" in status


def test_never_below_three_and_a_fetched_archive_that_had_to_go_is_named(
    server, run_cave, disk, ctx, now, notifications
):
    old = seed(run_cave, disk, now, [100, 60, 30, 10, 9, 8])
    fetched = disk / name_of(now - 400 * DAY)
    shutil.copyfile(disk / old[0], fetched)
    candidates = [*old[:3], fetched.name]
    total = sum(frees(disk, n) for n in candidates)
    fill(disk.parent, wanted_bytes(ctx, disk) - total + 100 * KIB)

    assert run_cave("backup").code == 0

    left = names(disk)
    assert set(old[3:]) <= left
    assert not set(candidates) & left
    message = notifications()[-1]
    assert "3 left there" in message
    assert fetched.name in message
    assert "last 7 days" in message


def test_a_fetched_archive_goes_only_after_the_others(server, run_cave, disk, ctx, now):
    old = seed(run_cave, disk, now, [100, 60, 30, 10, 9, 8])
    fetched = disk / name_of(now - 400 * DAY)
    shutil.copyfile(disk / old[0], fetched)
    total = sum(frees(disk, n) for n in old[:3])
    fill(disk.parent, wanted_bytes(ctx, disk) - total + 100 * KIB)

    assert run_cave("backup").code == 0

    assert fetched.exists()
    assert not set(old[:3]) & names(disk)


def test_when_deleting_would_not_be_enough_nothing_is_deleted(
    server, run_cave, disk, ctx, now, receiver, notifications
):
    old = seed(
        run_cave, disk, now, [200, 150, 100, 60, 50, 45, 40, 35, 30, 25, 20, 15, 10, 9, 8, 7.5]
    )
    foreign = fill(disk.parent, 100 * KIB)
    size = foreign.stat().st_size

    result = run_cave("backup")

    assert result.code == 1
    assert names(disk) == set(old)
    assert foreign.stat().st_size == size
    assert headlines(receiver) == ["no room for the backup"]
    body = receiver.received[0].body
    assert str(disk) not in body
    assert str(disk.parent) not in body
    assert "MiB" not in body
    assert "MiB are needed" in notifications()[-1]
    assert retention.read_record(ctx.paths).places["directory"].needed > 0
    assert "did not fit" in run_cave("status").out


def test_a_file_with_another_name_is_not_deleted_for_room(tmp_path, now):
    """Deleting it would give nothing back."""
    linked = make_archive(tmp_path, now - 40 * DAY)
    os.link(linked, tmp_path / "kept-by-hand")
    [found] = _places.scan(tmp_path)
    assert found.frees == 0
    assert retention.room_order([found], set(), now, frozenset()) == []


def test_deleting_stops_when_it_gives_nothing_back(tmp_path, now, monkeypatch):
    """A file system with snapshots: the free space does not grow."""
    for days in range(30, 10, -1):
        make_archive(tmp_path, now - days * DAY)
    monkeypatch.setattr(_server, "free_bytes", lambda path: 1000)

    place = retention.Place()

    def night() -> _places.Room:
        return _places.make_room(
            tmp_path,
            2000,
            _places.Keep(14, 4, 3),
            now,
            frozenset(),
            pytest.fail,
            place=place,
            save=lambda: None,
            sleep=lambda seconds: None,
        )

    first, second = night(), night()

    assert len(first.deleted) == 1
    assert second.deleted == []
    assert first.held
    assert second.held
    assert not first.fits


@pytest.mark.parametrize("third_whole", [False, True], ids=["none of three", "the third"])
def test_nothing_is_deleted_for_room_before_one_of_the_newest_is_whole(
    server, run_cave, disk, ctx, now, receiver, third_whole
):
    old = seed(run_cave, disk, now, [100, 60, 30, 20, 10, 9, 8])
    damage(disk / old[-1])
    content = gzip.decompress((disk / old[-2]).read_bytes())
    (disk / old[-2]).unlink()
    make_archive(disk, now - 9 * DAY, size=600 * KIB, env=False)
    assert content
    if not third_whole:
        damage(disk / old[-3])
    before = names(disk)
    last_left(ctx, directory=len(before))
    fill(disk.parent, wanted_bytes(ctx, disk) - frees(disk, old[0]) * 3 // 2)

    run_cave("backup")

    gone = before - names(disk)
    if third_whole:
        assert gone == set(old[:2])
        assert headlines(receiver) == ["archives deleted for room"]
    else:
        assert gone == set()
        assert headlines(receiver)[0] == "no whole backup in the backup directory"


@pytest.mark.parametrize("left", [".partial", "spool"])
def test_what_a_killed_backup_left_goes_before_the_room_is_measured(
    server, run_cave, disk, ctx, now, left
):
    old = seed(run_cave, disk, now, [100, 60, 30, 20, 10])
    if left == ".partial":
        leftover = disk / f".{name_of(now - DAY)}.partial"
        leftover.write_bytes(os.urandom(6 * MIB))
    else:
        leftover = disk / ".cave-backup-spool-abc"
        leftover.mkdir()
        (leftover / "file").write_bytes(os.urandom(6 * MIB))
    fill(disk.parent, wanted_bytes(ctx, disk) - 4 * MIB)

    assert run_cave("backup").code == 0

    assert not leftover.exists()
    assert set(old) <= names(disk), "no archive was deleted for room"


@pytest.mark.parametrize("record", [True, False], ids=["record", "no record"])
def test_a_state_grown_fivefold_ends_in_an_archive_the_same_night(
    server, run_cave, disk, ctx, now, monkeypatch, record
):
    monkeypatch.setattr(_places, "MARGIN", 128 * KIB)
    old = seed(run_cave, disk, now, [float(d) for d in range(40, 10, -2)])
    make_database(ctx.paths.data / DB)
    con = sqlite3.connect(ctx.paths.data / DB)
    con.execute("INSERT INTO states VALUES (100000, ?)", (os.urandom(3 * MIB),))
    con.commit()
    con.close()
    if not record:
        retention.record_path(ctx.paths).unlink()
    before = names(disk)
    fill(disk.parent, 4 * MIB)

    assert run_cave("backup").code == 0

    assert len(new_ones(disk, before)) == 1
    assert set(old) - names(disk), "room was made"


# ------------------------------------------------------------------- V10: the disk fills up
def intruder(monkeypatch, disk: Path, leave: int) -> None:
    """Somebody else takes the room after the sum was made."""
    real = backup.write_archive

    def write(ctx, target):
        fill(disk.parent, leave, "intruder.bin")
        return real(ctx, target)

    monkeypatch.setattr(backup, "write_archive", write)


def test_a_disk_that_fills_while_writing_leaves_no_partial_and_deletes_nothing(
    server, run_cave, disk, now, monkeypatch, receiver
):
    old = seed(run_cave, disk, now, [100, 60, 30, 20, 10])
    intruder(monkeypatch, disk, 100 * KIB)

    assert run_cave("backup").code == 1

    assert names(disk) == set(old)
    assert headlines(receiver) == ["no room for the backup"]


def test_a_database_that_does_not_fit_is_not_archived_as_it_is(
    server, run_cave, disk, ctx, monkeypatch, receiver
):
    """The data is in the -wal file: the file itself would fit, and copying it would make an
    archive without the data."""
    (ctx.paths.data / "homeassistant" / "zz_blob").unlink()  # nothing else that would not fit
    path = ctx.paths.data / DB
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA wal_autocheckpoint=0")
    con.execute("CREATE TABLE t (x BLOB)")
    con.execute("INSERT INTO t VALUES (?)", (os.urandom(2 * MIB),))
    con.commit()
    intruder(monkeypatch, disk, 400 * KIB)
    try:
        result = run_cave("backup")
    finally:
        con.close()

    assert result.code == 1
    assert names(disk) == set()
    assert headlines(receiver) == ["no room for the backup"]


# --------------------------------------------------------------------- the new archive is whole
def corrupting(monkeypatch, where: Path) -> None:
    """The disk under ``where`` gives back something else than was written."""
    real = _archives.drop_cache

    def drop(path: Path) -> None:
        real(path)
        if path.parent == where:
            damage(path)

    monkeypatch.setattr(_archives, "drop_cache", drop)


def only_one(ctx) -> None:
    ctx.env.update(CAVE_BACKUP_KEEP="1", CAVE_BACKUP_KEEP_WEEKS="0", CAVE_BACKUP_KEEP_MONTHS="0")


def test_a_new_archive_damaged_on_the_disk_is_never_renamed_and_deletes_nothing(
    server, run_cave, backups, ctx, now, monkeypatch, receiver
):
    only_one(ctx)
    old = [make_archive(backups, now - d * DAY).name for d in (40, 30, 20)]
    corrupting(monkeypatch, backups)

    assert run_cave("backup").code == 1

    assert names(backups) == set(old)
    assert headlines(receiver) == ["new backup not whole"]


def test_a_copy_damaged_on_the_disk_is_never_renamed_and_deletes_nothing(
    server, run_cave, backups, ctx, now, monkeypatch, receiver, tmp_path
):
    only_one(ctx)
    second = tmp_path / "second"
    second.mkdir()
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(second)
    old = [make_archive(second, now - d * DAY).name for d in (40, 30, 20)]
    corrupting(monkeypatch, second)

    assert run_cave("backup").code == 1

    assert names(second) == set(old)
    assert len(names(backups)) == 1, "the backup itself was written"
    assert headlines(receiver) == ["backup copy failed"]


# ------------------------------------------------------------------------------- the two places
def test_a_full_second_place_costs_the_backup_directory_nothing(
    server, run_cave, backups, ctx, now, tmp_path, monkeypatch, receiver
):
    monkeypatch.setattr(_places, "MARGIN", 512 * KIB)
    old = [make_archive(backups, now - d * DAY).name for d in (40, 30, 20)]
    with small_disk(tmp_path / "stick", 16) as stick:
        ctx.env["CAVE_BACKUP_COPY_TO"] = str(stick)
        there = make_archive(stick, now - 40 * DAY).name
        fill(stick, 100 * KIB)

        assert run_cave("backup").code == 1

        assert {n for n in names(stick) if n.startswith("cave")} == {there}
    assert set(old) < names(backups)
    assert len(names(backups)) == 4
    assert headlines(receiver) == ["no room for the backup copy"]


def test_a_full_backup_directory_costs_the_second_place_nothing(
    server, run_cave, disk, ctx, now, tmp_path, receiver
):
    old = seed(run_cave, disk, now, [100, 60, 30, 20, 10])
    second = tmp_path / "second"
    second.mkdir()
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(second)
    there = [make_archive(second, now - d * DAY).name for d in (200, 150)]
    fill(disk.parent, 100 * KIB)

    assert run_cave("backup").code == 1

    assert names(disk) == set(old)
    # Served all the same: the newest archive there is goes there, and nothing of it is lost.
    assert names(second) == {*there, old[-1]}
    assert headlines(receiver) == ["no room for the backup"]


def test_an_older_archive_copied_late_does_not_release_the_good_one_there(
    server, run_cave, disk, ctx, now, tmp_path
):
    """The backup directory is full, so an older archive is copied: the second place has a newer
    good one and a damaged one after it."""
    seed(run_cave, disk, now, [100, 60, 30, 20, 10])
    second = tmp_path / "second"
    second.mkdir()
    only_one(ctx)
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(second)
    good = make_archive(second, now - 9 * DAY)
    make_archive(second, now - 8 * DAY, unreadable=True)
    fill(disk.parent, 100 * KIB)

    assert run_cave("backup").code == 1

    assert good.exists()


def test_a_stick_that_is_not_mounted_is_named_and_one_that_is_is_not(
    server, run_cave, backups, ctx, tmp_path, notifications, monkeypatch
):
    monkeypatch.setattr(_places, "MARGIN", 512 * KIB)
    mount_point = tmp_path / "mnt"
    mount_point.mkdir()
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(mount_point)

    assert run_cave("backup").code == 0
    assert "on the server's own disk" in notifications()[-1]
    assert "SERVER'S OWN DISK" in run_cave("status").out

    with small_disk(tmp_path / "stick", 16) as stick:
        ctx.env["CAVE_BACKUP_COPY_TO"] = str(stick)
        assert run_cave("backup").code == 0
        assert "own disk" not in notifications()[-1]
        assert "OWN DISK" not in run_cave("status").out


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
@pytest.mark.parametrize(
    ("closed", "permissions"),
    [("second", 0o000), ("second", 0o600), (".", 0o600)],
    ids=["not readable", "not searchable", "parent not searchable"],
)
def test_status_says_that_this_user_may_not_read_the_second_place(
    server, run_cave, ctx, tmp_path, closed, permissions
):
    mounted = tmp_path / "drive"
    second = mounted / "second"
    second.mkdir(parents=True)
    make_archive(second, 0)
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(second)
    locked = mounted / closed
    locked.chmod(permissions)
    try:
        said = run_cave("status").out
    finally:
        locked.chmod(0o755)

    assert f"{second}: this user may not read it: run `sudo ./cave status`" in said
    assert "not mounted?" not in said


@pytest.mark.parametrize("kind", ["missing", "a file"])
def test_status_calls_a_second_place_that_is_no_directory_not_mounted(
    server, run_cave, ctx, tmp_path, kind
):
    second = tmp_path / "second"
    if kind == "a file":
        second.write_bytes(b"")
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(second)

    said = run_cave("status").out

    assert f"{second}: cannot be read (not mounted?)" in said
    assert "may not read" not in said


def test_a_second_place_that_is_the_backup_directory_loses_nothing(
    server, run_cave, disk, ctx, now
):
    old = seed(run_cave, disk, now, [100, 60, 30, 20, 10])
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(disk)
    fill(disk.parent, wanted_bytes(ctx, disk) + 100 * KIB)

    assert run_cave("backup").code == 0

    assert set(old) <= names(disk)


# ------------------------------------------------- V9: room that does not show (snapshots)
def snapshots(monkeypatch, ctx, disk: Path) -> Path:
    """``disk`` as a file system with snapshots: a deleted archive's space stays taken, in the
    directory returned. Deleting it there later is the snapshot going."""
    held_by = disk.parent / "snapshot"
    held_by.mkdir()
    real = Path.unlink

    def unlink(self, missing_ok=False):
        if self.parent != disk or not _archives._NAME.fullmatch(self.name):
            real(self, missing_ok=missing_ok)
            return
        # A run killed right here has said already that no more may go.
        assert retention.read_record(ctx.paths).places["directory"].held is not None
        os.rename(self, held_by / self.name)

    monkeypatch.setattr(Path, "unlink", unlink)
    return held_by


def short_of_three(run_cave, disk: Path, ctx, now: float) -> list[str]:
    old = seed(run_cave, disk, now, [200, 150, 100, 60, 40, 30, 20, 15, 10, 9, 8, 2, 1])
    fill(disk.parent, wanted_bytes(ctx, disk) - frees(disk, old[0]) * 5 // 2)
    return old


def test_space_that_never_comes_back_costs_one_archive_however_many_nights(
    server, run_cave, disk, ctx, now, monkeypatch, receiver, notifications
):
    old = short_of_three(run_cave, disk, ctx, now)
    last_left(ctx, directory=len(old))
    clock = [now]
    ctx.wall = lambda: clock[0]
    waited = []
    ctx.sleep = waited.append
    held_by = snapshots(monkeypatch, ctx, disk)

    for night in range(6):
        receiver.received.clear()

        assert run_cave("backup").code == 1

        assert set(old) - names(disk) == {old[0]}, night
        lost = ["archives deleted for room"] if night == 0 else []
        assert headlines(receiver) == [*lost, "no room for the backup"]
        assert "did not free its space" in notifications()[-1]
        clock[0] += DAY
    assert sum(waited) == _places.SETTLE_TRIES, "waited for it once, a bounded time"

    monkeypatch.undo()
    monkeypatch.setattr(_places, "MARGIN", 8 * MIB)
    shutil.rmtree(held_by)
    assert run_cave("backup").code == 0
    assert retention.read_record(ctx.paths).places["directory"].held is None


def test_space_that_shows_late_is_waited_for(server, run_cave, disk, ctx, now, monkeypatch):
    short_of_three(run_cave, disk, ctx, now)
    held_by = snapshots(monkeypatch, ctx, disk)
    before = names(disk)
    waited = []

    def commit(seconds: float) -> None:
        waited.append(seconds)
        if len(waited) % 3 == 0:
            for path in held_by.iterdir():
                os.remove(path)

    ctx.sleep = commit

    assert run_cave("backup").code == 0

    assert len(new_ones(disk, before)) == 1
    assert waited
    assert retention.read_record(ctx.paths).places["directory"].held is None


def test_nothing_is_deleted_for_room_when_that_cannot_be_recorded(
    server, run_cave, disk, ctx, now, monkeypatch
):
    old = short_of_three(run_cave, disk, ctx, now)

    def refused(paths, record):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(retention, "write_record", refused)

    result = run_cave("backup")

    assert result.code == 1
    assert names(disk) == set(old)
    assert "could not be recorded" in result.err


def test_archives_deleted_for_room_are_alerted_once_for_both_places(
    server, run_cave, disk, ctx, now, tmp_path, receiver
):
    old = short_of_three(run_cave, disk, ctx, now)
    with small_disk(tmp_path / "stick", 16) as stick:
        ctx.env["CAVE_BACKUP_COPY_TO"] = str(stick)
        there = [make_archive(stick, now - d * DAY, size=600 * KIB).name for d in range(20, 12, -1)]
        fill(stick, 7 * MIB)
        last_left(ctx, directory=len(old), copy=len(there))

        assert run_cave("backup").code == 0

        assert set(there) - names(stick)
    assert set(old) - names(disk)
    assert headlines(receiver) == ["archives deleted for room"]
    body = receiver.received[0].body
    assert "history of the backups is getting shorter" in body
    assert str(tmp_path) not in body
    assert "cave-backup-" not in body


def test_a_small_disk_is_alerted_only_when_fewer_archives_are_left(
    server, run_cave, disk, ctx, now, receiver, notifications
):
    old = seed(run_cave, disk, now, [200, 150, 100, 60, 40, 30, 20, 15, 10, 9, 8, 2, 1])
    last_left(ctx, directory=len(old))
    one = frees(disk, old[0])
    fill(disk.parent, wanted_bytes(ctx, disk) - one // 2)
    clock = [now]
    ctx.wall = lambda: clock[0]

    def night() -> int:
        receiver.received.clear()
        clock[0] += DAY
        assert run_cave("backup").code == 0
        assert "for room" in notifications()[-1] or "to make room" in notifications()[-1]
        return len(names(disk))

    for _ in range(3):
        assert night() == len(old)
        assert headlines(receiver) == []
    for number, fewer in enumerate((len(old) - 2, len(old) - 4)):
        fill(disk.parent, wanted_bytes(ctx, disk) - 5 * one // 2, f"more-{number}.bin")
        assert night() == fewer
        assert headlines(receiver) == ["archives deleted for room"]


@pytest.mark.parametrize("counted", [0, 1, 3])
def test_more_archives_than_the_last_run_counted_are_missed_too(
    server, run_cave, disk, ctx, now, receiver, counted
):
    """The stick was missing last night and is back, for example."""
    old = short_of_three(run_cave, disk, ctx, now)
    last_left(ctx, directory=counted)

    assert run_cave("backup").code == 0

    assert len(names(disk)) < len(old)
    assert len(names(disk)) >= 3
    assert headlines(receiver) == ["archives deleted for room"]


# ----------------------------------------- V9: a run killed leaves nothing that blocks for good
class Killed(BaseException):
    """A power cut: nothing of the command catches it."""


def killed_once(monkeypatch, where, name: str, *, after: bool = True) -> None:
    real = getattr(where, name)
    done = []

    def die(*args, **kwargs):
        if done:
            return real(*args, **kwargs)
        done.append(True)
        if after:
            real(*args, **kwargs)
        raise Killed

    monkeypatch.setattr(where, name, die)


def nights_that_back_up(run_cave, disk: Path, ctx, now: float, count: int = 3) -> None:
    clock = [now]
    ctx.wall = lambda: clock[0]
    for night in range(count):
        clock[0] += DAY
        before = names(disk)
        assert run_cave("backup").code == 0, night
        assert len(new_ones(disk, before)) == 1, night
        assert retention.read_record(ctx.paths).places["directory"].held is None


def test_a_run_killed_during_the_copy_does_not_stay_held(
    server, run_cave, disk, ctx, now, tmp_path, monkeypatch
):
    short_of_three(run_cave, disk, ctx, now)
    second = tmp_path / "second"
    second.mkdir()
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(second)
    killed_once(monkeypatch, _archives, "copy_archive", after=False)

    with pytest.raises(Killed):
        run_cave("backup")

    nights_that_back_up(run_cave, disk, ctx, now)


def test_a_run_killed_while_the_archive_is_written_does_not_stay_held(
    server, run_cave, disk, ctx, now, monkeypatch
):
    old = short_of_three(run_cave, disk, ctx, now)
    killed_once(monkeypatch, backup, "write_archive")

    with pytest.raises(Killed):
        run_cave("backup")
    fill(disk.parent, wanted_bytes(ctx, disk) - 3 * frees(disk, old[-1]) // 2, "since.bin")

    nights_that_back_up(run_cave, disk, ctx, now)


def test_a_run_killed_between_the_record_and_the_deletion_does_not_stay_held(
    server, run_cave, disk, ctx, now, monkeypatch
):
    old = short_of_three(run_cave, disk, ctx, now)
    real = Path.unlink
    done = []

    def unlink(self, missing_ok=False):
        if not done and self.parent == disk and _archives._NAME.fullmatch(self.name):
            done.append(True)
            raise Killed
        real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)

    with pytest.raises(Killed):
        run_cave("backup")

    assert set(old) <= names(disk)
    assert retention.read_record(ctx.paths).places["directory"].held is not None
    nights_that_back_up(run_cave, disk, ctx, now)


def test_nothing_more_is_deleted_when_the_release_cannot_be_recorded(
    server, run_cave, disk, ctx, now, monkeypatch
):
    old = short_of_three(run_cave, disk, ctx, now)
    real = retention.write_record
    calls = []

    def write(paths, record):
        calls.append(True)
        if len(calls) == 2:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(paths, record)

    monkeypatch.setattr(retention, "write_record", write)

    result = run_cave("backup")

    assert result.code == 1
    assert set(old) - names(disk) == {old[0]}
    assert "could not be recorded" in result.err


def test_a_release_is_recorded_at_once(tmp_path, now):
    """Also where the space came back between two runs: this run's archive takes it again."""
    for days in range(20, 10, -1):
        make_archive(tmp_path, now - days * DAY)
    place = retention.Place(held=1, held_for=name_of(now - 30 * DAY))
    saved = []

    _places.make_room(
        tmp_path,
        2,
        _places.Keep(14, 4, 3),
        now,
        frozenset(),
        pytest.fail,
        place=place,
        save=lambda: saved.append(place.held),
    )

    assert saved == [None]


# ---------------------------------------------------------------- V11: a share that is gone
def gone(monkeypatch, share: Path, number: int, when=lambda: True) -> None:
    """Looking at anything of ``share`` fails, as for a network share that is away."""
    real = Path.stat

    def stat(self, *args, **kwargs):
        if (self == share or share in self.parents) and when():
            raise OSError(number, os.strerror(number), str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stat)


@pytest.mark.parametrize("number", [errno.EHOSTDOWN, errno.EIO, errno.EACCES])
@pytest.mark.parametrize("during", [False, True], ids=["before the copy", "during the copy"])
def test_a_second_place_that_cannot_be_looked_at_is_reported_and_recorded(
    server, run_cave, backups, ctx, tmp_path, monkeypatch, receiver, notifications, number, during
):
    share = tmp_path / "share"
    share.mkdir()
    ctx.env["CAVE_BACKUP_COPY_TO"] = str(share)
    went = [not during]
    if during:

        def copy_archive(*args):
            went[0] = True
            raise OSError(number, os.strerror(number))

        monkeypatch.setattr(_archives, "copy_archive", copy_archive)
    gone(monkeypatch, share, number, lambda: went[0])

    result = run_cave("backup")

    assert result.code == 1
    assert headlines(receiver) == ["backup copy failed"]
    assert "FAILED" in notifications()[-1]
    assert retention.read_record(ctx.paths).places["directory"].count == 1

    status = run_cave("status").out

    assert f"{share}: cannot be read" in status


# ----------------------------------------------------- V8: the record and a replaced file
@pytest.mark.parametrize("first", [True, False], ids=["was damaged", "was good"])
def test_an_archive_replaced_under_its_name_is_read_again(ctx, tmp_path, now, first):
    older = make_archive(tmp_path, now - 2 * DAY)
    newest = make_archive(tmp_path, now - DAY, unreadable=first)
    place = retention.Place()
    _places.find_good(tmp_path, place, now)
    retention.write_record(ctx.paths, retention.Record(places={"directory": place}))
    make_archive(tmp_path, now - DAY, unreadable=not first, size=2000)

    place = retention.read_record(ctx.paths).places["directory"]
    good = _places.find_good(tmp_path, place, now)

    assert good == {newest.name if first else older.name}


# -------------------------------------------------------------------------- the compact copy
def test_the_compact_copy_of_a_database_that_lost_rows_is_smaller(tmp_path):
    source = tmp_path / "db"
    make_database(source)
    con = sqlite3.connect(source)
    con.execute("DELETE FROM states WHERE n % 5 < 2")
    con.commit()
    con.close()

    _archives.compact_copy(source, tmp_path / "compact")
    _archives.online_copy(source, tmp_path / "online")

    assert (tmp_path / "compact").stat().st_size < 0.8 * (tmp_path / "online").stat().st_size


def test_a_database_vacuum_cannot_copy_is_copied_as_before(
    server, run_cave, backups, ctx, monkeypatch, notifications
):
    make_database(ctx.paths.data / DB)

    def refused(source, target):
        raise sqlite3.OperationalError("no such module")

    monkeypatch.setattr(_archives, "compact_copy", refused)

    assert run_cave("backup").code == 0

    assert "could not be read" not in notifications()[-1]


@pytest.mark.parametrize(
    ("variable", "value"),
    [("CAVE_BACKUP_KEEP_WEEKS", "-1"), ("CAVE_BACKUP_KEEP_MONTHS", "three")],
)
def test_an_unusable_number_of_weeks_or_months_deletes_nothing(
    server, run_cave, backups, ctx, now, variable, value
):
    old = make_archive(backups, now - 400 * DAY)
    ctx.env[variable] = value

    result = run_cave("backup")

    assert result.code == 1
    assert f"{variable}={value}" in result.err
    assert old.exists()


# ------------------------------------------------------------------------------------ watching
def test_the_watch_tells_of_a_disk_short_of_room_after_an_hour_and_once(
    server, run_cave, ctx, receiver, backups, monkeypatch
):
    free = [10 * 1024 * MIB]
    clock = [ctx.wall()]
    ctx.wall = lambda: clock[0]
    monkeypatch.setattr(_server, "free_bytes", lambda path: free[0])
    make_archive(backups, clock[0])

    def runs(minutes: int, room: int) -> list[str]:
        free[0] = room
        for _ in range(minutes // 5):
            clock[0] += 300
            os.utime(backups / next(iter(names(backups))), (clock[0], clock[0]))
            run_cave("watch")
        return headlines(receiver)

    low, enough, plenty = 1000 * MIB, 1300 * MIB, 2000 * MIB
    assert runs(90, low) == [], "without a record it judges nothing"
    retention.write_record(ctx.paths, retention.Record(state_size=100 * MIB))
    # The limit is 200 MiB and 1 GiB: 1224 MiB, and the all-clear from 1530 MiB.
    assert runs(50, low) == []
    assert runs(5, plenty) == []
    assert runs(55, low) == [], "a dip of 50 minutes starts the hour again"
    assert runs(20, low) == ["the server's disk is short of room"]
    assert runs(60, enough) == ["the server's disk is short of room"], "not yet a quarter more"
    assert runs(5, plenty)[1:] == ["the server's disk has room again"]
    body = receiver.received[0].body
    assert str(backups) not in body
    assert str(ctx.paths.data) not in body
    assert "MiB" not in body
