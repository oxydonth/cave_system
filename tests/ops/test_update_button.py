"""The server's half of the update in Home Assistant (concept section 4.6), without a server:
taking and checking a request, the two directories, the status files, whether the Install button
is set up, and the lock's patience with the release check."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import stat
from pathlib import PurePosixPath

import pytest

from cave_ops import lock as lock_module
from cave_ops.commands import _server
from cave_ops.commands import _update_button as button
from cave_ops.lock import CHECK_NAME, Lock, LockBusy, holder_words

NOW = 1_800_000_000.0
RELEASE = "v2026.12.03.2"
ID = "0123456789abcdef0123456789abcdef"
USER = "fedcba9876543210fedcba9876543210"


def request(**changes):
    value = {
        "format": 1,
        "kind": "install",
        "release": RELEASE,
        "id": ID,
        "requested_at": button.iso(NOW),
        "user": USER,
    }
    value.update(changes)
    return button.Taken(json.dumps(value).encode())


def raw(text):
    return button.Taken(text.encode() if isinstance(text, str) else text)


# --------------------------------------------------------------------------- checking (step 2)
def test_a_valid_request_passes_and_its_id_is_remembered():
    memory = button.Memory()

    found = button.parse_request(request(), NOW, memory)

    assert found == button.Request("install", RELEASE, ID, button.iso(NOW), USER)
    assert memory.taken == {ID: NOW}


@pytest.mark.parametrize(
    "requested_at", ["2027-01-15T08:00:00Z", "2027-01-15T08:00:00+00:00"], ids=["Z", "offset"]
)
def test_a_check_with_either_utc_spelling_and_no_user_passes(requested_at):
    now = 1_800_000_000.0  # 2027-01-15 08:00:00 UTC
    taken = request(kind="check", release=None, user=None, requested_at=requested_at)

    found = button.parse_request(taken, now, button.Memory())

    assert (found.kind, found.release, found.user) == ("check", None, None)


DEEP = '{"a":' * 17 + "1" + "}" * 17
DEEPEST = "[" * 512 + "]" * 512  # the deepest nesting that fits in 1 KiB
WITH_KEYS = (
    '{"format": 1, "kind": "install", "release": "v2026.12.03.2", "id": "%s", '
    '"requested_at": "%s", "user": null%s}'
)


@pytest.mark.parametrize(
    ("taken", "rule"),
    [
        (button.Taken(None, "a FIFO"), "it was a FIFO, not a regular file"),
        (button.Taken(None, "a symbolic link"), "it was a symbolic link, not a regular file"),
        (
            button.Taken(None, button.SWAPPED),
            "it was replaced between being looked at and being opened",
        ),
        (raw(b" " * 1025), "it was larger than 1 KiB"),
        (raw(b"\xff\xfe{}"), "it was not UTF-8"),
        (raw(DEEP), "it was nested too deeply"),
        (raw(DEEPEST), "it was nested too deeply"),
        (raw('{"format": 1, "format": 1}'), "a key occurred twice"),
        (raw('{"format": NaN}'), "it contained NaN or Infinity"),
        (raw('{"format": -Infinity}'), "it contained NaN or Infinity"),
        (raw("{"), "it was not JSON"),
        (raw("[1]"), "it was not one JSON object"),
        (
            raw(WITH_KEYS % (ID, button.iso(NOW), ', "force": true')),
            "its keys were not exactly format, kind, release, id, requested_at and user",
        ),
        (
            raw('{"format": 1, "kind": "install"}'),
            "its keys were not exactly format, kind, release, id, requested_at and user",
        ),
        (request(format=True), "its format was not the JSON integer 1"),
        (request(format=1.0), "its format was not the JSON integer 1"),
        (request(format="1"), "its format was not the JSON integer 1"),
        (request(kind="update"), "its kind was neither install nor check"),
        (request(kind=["install"]), "its kind was neither install nor check"),
        (request(release=RELEASE + "\n"), "its release was not a whole release tag"),
        (request(release="v2026.12.03.0"), "its release was not a whole release tag"),
        (request(release="v2026.13.03.1"), "its release was not a whole release tag"),
        (request(release="main"), "its release was not a whole release tag"),
        (request(release="--force"), "its release was not a whole release tag"),
        # Digits of other scripts, which ``\d`` and ``int`` would take (review N5).
        (
            request(release="v\uff12\uff10\uff12\uff16.12.03.2"),
            "its release was not a whole release tag",
        ),
        (request(release="v2026.12.03.2\u0662"), "its release was not a whole release tag"),
        (request(release=None), "its release was not a whole release tag"),
        (request(kind="check"), "a check names no release"),
        (request(id=ID.upper()), "its id was not 32 lower-case hexadecimal characters"),
        (request(id=ID[:-1]), "its id was not 32 lower-case hexadecimal characters"),
        (
            request(requested_at="2027-01-15 08:00:00"),
            "its time was not ISO 8601 with a UTC offset",
        ),
        (
            request(requested_at="2027-01-15T09:00:00+01:00"),
            "its time was not ISO 8601 with a UTC offset",
        ),
        (request(requested_at=NOW), "its time was not ISO 8601 with a UTC offset"),
        (request(requested_at=button.iso(NOW - 601)), "it was older than 10 minutes"),
        (
            request(requested_at=button.iso(NOW + 120)),
            "its time was more than a minute ahead of the server's clock",
        ),
        (request(user="Max"), "its user was neither null nor a Home Assistant user id"),
        (request(user=1), "its user was neither null nor a Home Assistant user id"),
    ],
)
def test_every_rule_refuses_in_fixed_words(taken, rule):
    with pytest.raises(button.Refused) as refused:
        button.parse_request(taken, NOW, button.Memory())

    assert refused.value.rule == rule


def test_a_refusal_never_repeats_the_content():
    taken = request(user="<script>secret</script>")

    with pytest.raises(button.Refused) as refused:
        button.parse_request(taken, NOW, button.Memory())

    assert "secret" not in refused.value.rule
    # What was valid before the broken rule is kept for the last request; nothing after it.
    assert (refused.value.id, refused.value.kind, refused.value.release) == (ID, "install", RELEASE)


def test_an_id_is_taken_once_within_eleven_minutes():
    memory = button.Memory()
    button.parse_request(request(kind="check", release=None), NOW, memory)

    with pytest.raises(button.Refused, match="its id was taken in the last 11 minutes"):
        button.parse_request(request(requested_at=button.iso(NOW + 540)), NOW + 540, memory)
    # An id is remembered even when a later rule refuses its request.
    other = "1" * 32
    with pytest.raises(button.Refused, match="older than 10 minutes"):
        button.parse_request(request(id=other, requested_at=button.iso(NOW - 700)), NOW, memory)
    assert other in memory.taken
    # After eleven minutes it is forgotten, and the record does not grow: a request with it would
    # be refused by its age anyway.
    later = NOW + 661
    button.parse_request(request(id="4" * 32, requested_at=button.iso(later)), later, memory)
    assert memory.taken == {"4" * 32: later}
    button.parse_request(request(requested_at=button.iso(later)), later, memory)


@pytest.mark.parametrize(
    ("after", "rule"),
    [
        (601, "its id was taken in the last 11 minutes"),
        (660, "its id was taken in the last 11 minutes"),
        (661, "it was older than 10 minutes"),
    ],
)
def test_a_request_a_minute_ahead_is_not_taken_twice(after, rule):
    """Review N2: a request whose time is a minute ahead is young enough until 11 minutes after
    it was taken; with its id kept for 10, the same bytes were taken again at 601 seconds."""
    memory = button.Memory()
    ahead = request(requested_at=button.iso(NOW + 60))
    button.parse_request(ahead, NOW, memory)

    with pytest.raises(button.Refused) as refused:
        button.parse_request(ahead, NOW + after, memory)

    assert refused.value.rule == rule


def test_an_install_comes_at_most_every_five_minutes_after_the_last_accepted_one():
    memory = button.Memory(install=NOW - 299)

    with pytest.raises(button.Refused, match="less than 5 minutes after the last install"):
        button.parse_request(request(), NOW, memory)

    memory = button.Memory(install=NOW - 300)
    assert button.parse_request(request(), NOW, memory).kind == "install"


def test_the_minute_between_checks_counts_from_the_end_of_the_last_one():
    """Point c of the plan's round-3 review: a check that took 50 seconds and ended 30 seconds
    ago blocks the next one, although it began 80 seconds ago."""
    began, ended = NOW - 80, NOW - 30
    memory = button.Memory(check_ended=ended)
    check = request(kind="check", release=None)

    with pytest.raises(button.Refused, match="less than a minute after the last check ended"):
        button.parse_request(check, NOW, memory)
    with pytest.raises(button.Refused, match="less than a minute after the last check ended"):
        button.parse_request(
            request(kind="check", release=None, id="5" * 32, requested_at=button.iso(ended + 59)),
            ended + 59,
            memory,
        )

    assert NOW - began > button.CHECK_SPACING
    later = request(kind="check", release=None, id="2" * 32, requested_at=button.iso(ended + 60))
    assert button.parse_request(later, ended + 60, memory).kind == "check"
    # A check does not wait for an install, nor an install for a check.
    assert button.parse_request(request(id="3" * 32), NOW, button.Memory(check_ended=NOW)).kind


# --------------------------------------------------------------------------- taking (step 1)
@pytest.fixture
def paths(ctx):
    ctx.paths.data.mkdir(parents=True, exist_ok=True)
    button.create_directories(ctx.paths)
    return ctx.paths


def request_path(paths):
    return paths.data / button.UPDATE_DIR / button.REQUEST / button.REQUEST_FILE


def test_a_regular_request_is_taken_out_of_the_containers_reach_and_removed(ctx, paths):
    request_path(paths).write_bytes(b'{"format": 1}')

    taken = button.take_request(ctx)

    assert taken == button.Taken(b'{"format": 1}')
    assert not os.path.lexists(request_path(paths))
    assert os.listdir(button.taken_dir(ctx)) == []
    assert stat.S_IMODE(button.taken_dir(ctx).stat().st_mode) == 0o700


def test_no_request_is_nothing_to_take(ctx, paths):
    assert button.take_request(ctx) is None


def test_at_most_a_kibibyte_and_one_byte_is_read(ctx, paths):
    request_path(paths).write_bytes(b"x" * 100_000)

    taken = button.take_request(ctx)

    assert taken is not None
    assert taken.data == b"x" * (button.REQUEST_MAX + 1)


def test_a_fifo_is_never_opened(ctx, paths):
    """Opening a FIFO without a writer would block, and a device would be reset by it."""
    os.mkfifo(request_path(paths))

    taken = button.take_request(ctx)

    assert taken == button.Taken(None, "a FIFO")
    assert not os.path.lexists(request_path(paths))


def test_a_link_is_not_followed_and_what_it_points_at_stays(ctx, paths, tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("root's file\n")
    request_path(paths).symlink_to(secret)

    taken = button.take_request(ctx)

    assert taken == button.Taken(None, "a symbolic link")
    assert secret.read_text() == "root's file\n"
    assert not os.path.lexists(request_path(paths))


def test_a_socket_is_never_opened(ctx, paths, monkeypatch):
    monkeypatch.chdir(request_path(paths).parent)  # a socket's address is short
    with socket.socket(socket.AF_UNIX) as listening:
        listening.bind(button.REQUEST_FILE)

        taken = button.take_request(ctx)

    assert taken == button.Taken(None, "a socket")
    assert not os.path.lexists(request_path(paths))


def test_a_character_device_is_never_opened(ctx, paths, monkeypatch):
    """Opening a serial device resets many USB adapters. Only root can make a device, so the test
    makes the request look like one and watches every ``open``."""
    request_path(paths).write_text("{}")
    real_stat, real_open = os.stat, os.open
    opened = []

    def device_stat(path, *args, **kwargs):
        found = real_stat(path, *args, **kwargs)
        if str(path).startswith("request-"):
            return os.stat_result((stat.S_IFCHR | 0o600, *tuple(found)[1:]))
        return found

    def watched_open(path, *args, **kwargs):
        opened.append(str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(button.os, "stat", device_stat)
    monkeypatch.setattr(button.os, "open", watched_open)

    taken = button.take_request(ctx)

    assert taken == button.Taken(None, "a character device")
    assert not [name for name in opened if name.startswith("request-")]


@pytest.mark.parametrize("instead", ["a FIFO", "another file"])
def test_what_is_opened_is_checked_again_against_what_was_looked_at(
    ctx, paths, monkeypatch, instead
):
    """Between the look and the open, something else may have taken the request's place: the
    look is made to see a regular file, and only ``fstat`` on the descriptor tells them apart."""
    if instead == "a FIFO":
        os.mkfifo(request_path(paths))
    else:
        request_path(paths).write_text('{"format": 1}')
    real_stat = os.stat

    def looked_at(path, *args, **kwargs):
        found = real_stat(path, *args, **kwargs)
        if not str(path).startswith("request-"):
            return found
        fields = list(found)
        fields[stat.ST_MODE] = stat.S_IFREG | 0o644
        fields[stat.ST_INO] = found.st_ino if instead == "a FIFO" else found.st_ino + 1
        return os.stat_result(fields)

    monkeypatch.setattr(button.os, "stat", looked_at)

    taken = button.take_request(ctx)

    assert taken == button.Taken(None, button.SWAPPED)
    assert not os.path.lexists(request_path(paths))
    assert os.listdir(button.taken_dir(ctx)) == []


def test_a_directory_is_removed_with_what_it_holds_following_no_link(ctx, paths, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("kept\n")
    request_path(paths).mkdir()
    (request_path(paths) / "inner").write_text("x")
    (request_path(paths) / "link").symlink_to(outside)

    taken = button.take_request(ctx)

    assert taken == button.Taken(None, "a directory")
    assert (outside / "keep").read_text() == "kept\n"
    assert os.listdir(button.taken_dir(ctx)) == []


def test_what_a_killed_run_left_in_taken_is_cleared_first(ctx, paths):
    button.taken_dir(ctx).mkdir(parents=True)
    (button.taken_dir(ctx) / "request-1").write_text("old")

    assert button.take_request(ctx) is None
    assert os.listdir(button.taken_dir(ctx)) == []


def test_a_tree_deeper_than_python_can_recurse_is_taken_and_removed(ctx, paths, deep_tree):
    """Review N1: ``shutil.rmtree`` raised ``RecursionError`` (Python 3.11) or ran out of
    descriptors (3.14) on such a tree, and then every later run failed on the leftover."""
    deep_tree(request_path(paths))

    taken = button.take_request(ctx)

    assert taken == button.Taken(None, "a directory")
    assert os.listdir(button.taken_dir(ctx)) == []


def _writable_again(folder):
    for directory, _, _ in os.walk(folder):
        os.chmod(directory, 0o700)


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes what it may not write")
def test_a_leftover_that_cannot_be_removed_stops_neither_the_rest_nor_the_next_request(
    ctx, paths, journal
):
    """Review N1: a leftover is said, without the names the container chose, and left; the
    others go, and the request is taken."""
    folder = button.taken_dir(ctx)
    stuck = folder / "request-1"
    (stuck / "secret-name").mkdir(parents=True)
    (folder / "request-2").write_text("old")
    stuck.chmod(0o500)
    request_path(paths).write_bytes(b'{"format": 1}')
    try:
        taken = button.take_request(ctx)
    finally:
        _writable_again(folder)

    assert taken == button.Taken(b'{"format": 1}')
    assert os.listdir(folder) == ["request-1"]
    assert journal == [
        "cave update: What was taken could not all be removed (Permission denied); it is left in "
        f"{folder}, and the next request tries again."
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes what it may not write")
def test_a_taken_tree_that_cannot_be_removed_is_still_judged(ctx, paths, journal):
    """Review N1: what was taken is judged although it could not all be removed."""
    inner = request_path(paths) / "inner"
    (inner / "deeper").mkdir(parents=True)
    inner.chmod(0o500)
    try:
        taken = button.take_request(ctx)
    finally:
        _writable_again(button.taken_dir(ctx))

    assert taken == button.Taken(None, "a directory")
    assert len(journal) == 1
    assert "could not all be removed (Permission denied)" in journal[0]
    assert "inner" not in journal[0]
    assert "deeper" not in journal[0]
    assert os.listdir(button.taken_dir(ctx)) != []


# ----------------------------------------------------------------------------- the directories
def test_the_directories_get_their_modes_whatever_the_umask(ctx, tmp_path):
    ctx.paths.data.mkdir(parents=True)
    old = os.umask(0o077)
    try:
        made = button.create_directories(ctx.paths)
    finally:
        os.umask(old)

    assert [path.relative_to(ctx.paths.data).as_posix() for path in made] == [
        ".cave/update",
        ".cave/update/status",
        ".cave/update/request",
    ]
    assert button.directory_problems(ctx.paths) == []
    assert button.create_directories(ctx.paths) == []


def test_a_wrong_mode_is_put_right_on_the_same_directory(ctx, paths):
    """The running container's bind mount holds the inode: it must stay."""
    directory = paths.data / button.UPDATE_DIR / button.REQUEST
    directory.chmod(0o755)
    inode = directory.stat().st_ino
    assert button.directory_problems(paths) == [(directory, "has mode 0755, not 0700")]

    assert button.put_right(paths) == []

    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert directory.stat().st_ino == inode
    assert button.directory_problems(paths) == []


def test_a_link_in_place_of_a_directory_is_refused_and_left(ctx, paths, tmp_path):
    status = paths.data / button.UPDATE_DIR / button.STATUS
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o777)
    elsewhere.chmod(0o777)
    status.rmdir()
    status.symlink_to(elsewhere)

    refused = button.put_right(paths)

    assert len(refused) == 1
    assert f"{status} is a symbolic link or not a directory" in refused[0]
    assert button.PROVISION in refused[0]
    assert status.is_symlink()
    assert stat.S_IMODE(elsewhere.stat().st_mode) == 0o777
    assert button.directory_problems(paths)[0] == (status, "is a symbolic link")
    # Nothing is written through it either.
    with pytest.raises(OSError):  # noqa: PT011 - ELOOP or ENOTDIR, as the system says
        button.write_status_file(paths, button.RELEASE_FILE, {"format": 1})
    assert list(elsewhere.iterdir()) == []


def test_as_root_every_run_puts_the_directories_right_with_the_same_inodes(ctx, paths, monkeypatch):
    """As Docker leaves them after the first update to this release: mode 0755 (and root's, which
    a test cannot make)."""
    request_dir = paths.data / button.UPDATE_DIR / button.REQUEST
    request_dir.chmod(0o755)
    inodes = [path.stat().st_ino for path, _ in button.directories(paths)]
    monkeypatch.setattr(_server, "current_uid", lambda: 0)

    button.make_directories(ctx)

    assert button.directory_problems(paths) == []
    assert [path.stat().st_ino for path, _ in button.directories(paths)] == inodes


def test_no_snapshot_backup_or_restore_contains_the_directories(ctx, paths):
    (paths.data / "homeassistant").mkdir()
    entries = _server.state_entries(paths.data)

    assert "homeassistant" in entries
    assert not [entry for entry in entries if entry.startswith(".cave/update")]
    assert _server.touches_reserved(PurePosixPath(".cave/update/request")) == (".cave/update")


def test_up_and_init_say_what_is_wrong_and_the_command(ctx, paths):
    (paths.data / button.UPDATE_DIR / button.STATUS).chmod(0o700)

    button.report_directories(ctx)

    said = ctx.out.getvalue()
    assert "has mode 0700, not 0755" in said
    assert button.PROVISION in said


# --------------------------------------------------------------------------- the status files
def test_a_status_file_is_replaced_whole_and_a_planted_temporary_file_is_not_followed(
    paths, tmp_path
):
    target = tmp_path / "target"
    target.write_text("untouched\n")
    status = paths.data / button.UPDATE_DIR / button.STATUS
    (status / ".release.json.tmp").symlink_to(target)

    button.write_status_file(paths, button.RELEASE_FILE, {"format": 1, "installed": "v1"})

    assert target.read_text() == "untouched\n"
    assert json.loads((status / button.RELEASE_FILE).read_text()) == {
        "format": 1,
        "installed": "v1",
    }
    assert sorted(os.listdir(status)) == [button.RELEASE_FILE]
    assert stat.S_IMODE((status / button.RELEASE_FILE).stat().st_mode) == 0o644


# ------------------------------------------------------------------- is the Install button set up
@pytest.fixture
def systemd(monkeypatch, ctx, fake_runner, tmp_path, paths):
    """A systemd that knows the button's units, installed as provision-host.sh installs them."""
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    (ctx.paths.root / button.UNIT_DIR).mkdir(parents=True, exist_ok=True)
    installed = tmp_path / "etc"
    installed.mkdir()
    user = button.service_user(ctx.paths)
    properties = {}
    for unit in button.UNITS:
        text = (
            f"[Unit]\nDescription={unit}\n[Path]\nPathExists={button.DEFAULT_DATA}/x\nUser=cave\n"
        )
        (ctx.paths.root / button.UNIT_DIR / unit).write_text(text)
        (installed / unit).write_text(button.unit_text(text, user, ctx.paths.data))
        properties[unit] = {
            "LoadState": "loaded",
            "UnitFileState": "enabled" if unit in button.ENABLED_UNITS else "static",
            "ActiveState": "active" if unit in button.ENABLED_UNITS else "inactive",
            "FragmentPath": str(installed / unit),
        }

    def answer(call):
        found = properties[call.args[2]]
        return "".join(f"{key}={value}\n" for key, value in found.items())

    fake_runner.on(("systemctl", "show"), out=answer)
    return properties, installed


def test_a_server_with_everything_in_place_is_ready(ctx, systemd):
    assert button.button_state(ctx) == button.ButtonState("ready")


def test_without_systemd_the_button_is_not_available(ctx, monkeypatch, fake_runner):
    monkeypatch.setattr(button, "has_systemd", lambda: False)

    assert button.button_state(ctx) == button.ButtonState("no-systemd")
    assert not fake_runner.calls
    assert not button.ButtonState("no-systemd").needs_provisioning


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            lambda p, i: p[button.PATH_UNIT].update(LoadState="not-found"),
            ("missing", (button.PATH_UNIT,)),
        ),
        (
            lambda p, i: p[button.CHECK_TIMER].update(UnitFileState="disabled"),
            ("disabled", (button.CHECK_TIMER,)),
        ),
        (
            lambda p, i: p[button.PATH_UNIT].update(ActiveState="failed"),
            ("failed", (button.PATH_UNIT,)),
        ),
        (
            lambda p, i: (i / button.CHECK_SERVICE).write_text("[Service]\nUser=cave\n"),
            ("outdated", (button.CHECK_SERVICE,)),
        ),
        (
            lambda p, i: p[button.REQUEST_SERVICE].update(FragmentPath=""),
            ("outdated", (button.REQUEST_SERVICE,)),
        ),
    ],
    ids=["missing", "disabled", "failed", "outdated", "no-file"],
)
def test_the_first_thing_wrong_is_the_answer(ctx, systemd, change, expected):
    properties, installed = systemd
    change(properties, installed)

    found = button.button_state(ctx)

    assert (found.state, found.concerned) == expected
    assert found.needs_provisioning
    assert button.PROVISION in found.describe()


def test_wrong_directories_count_as_not_set_up(ctx, systemd):
    request_dir = ctx.paths.data / button.UPDATE_DIR / button.REQUEST
    request_dir.chmod(0o755)

    assert button.button_state(ctx) == button.ButtonState("directories", (str(request_dir),))


def test_an_error_while_asking_systemd_is_never_ready(ctx, systemd, fake_runner):
    fake_runner.on(("systemctl", "show"), rc=1, err="Failed to connect to bus")

    assert button.button_state(ctx) == button.ButtonState("missing", button.UNITS)


# ------------------------------------------------------------------------- the release notes
def _log(*commits):
    """``git log --first-parent --format=%D%x00%s`` over ``commits``: (tags, subject), newest
    first."""
    return "".join(
        f"{', '.join(f'tag: {tag}' for tag in tags)}\0{subject}\n" for tags, subject in commits
    )


def test_each_note_names_the_release_that_brought_it():
    log = _log(
        (["v2026.12.10.1"], "WP40: dashboard rework (#113)"),
        (["v2026.12.09.3", "not-a-release"], "Fix: releases wait (#114)"),
        ([], "A change released with v2026.12.09.3"),
        (["v2026.12.09.2", "v2026.12.09.1"], "Two tags on one commit: the older brought it"),
        (["v2026.12.08.1"], "A tag on a side branch is no release in between"),
    )
    between = {"v2026.12.10.1", "v2026.12.09.3", "v2026.12.09.2", "v2026.12.09.1"}

    notes = button.release_notes(log, between, "v2026.12.10.1")

    assert notes == [
        "v2026.12.10.1: WP40: dashboard rework (#113)",
        "v2026.12.09.3: Fix: releases wait (#114)",
        "v2026.12.09.3: A change released with v2026.12.09.3",
        "v2026.12.09.1: Two tags on one commit: the older brought it",
        "v2026.12.09.1: A tag on a side branch is no release in between",
    ]


def test_beyond_thirty_notes_the_last_counts_the_rest_and_names_their_releases():
    commits = [([f"v2026.12.{day:02d}.1"], f"change {day}") for day in range(31, 0, -1)]
    commits.insert(1, ([], "x" * 300))
    between = {tags[0] for tags, _ in commits if tags}

    notes = button.release_notes(_log(*commits), between, "v2026.12.31.1")

    assert len(notes) == button.NOTES_MAX
    assert notes[0] == "v2026.12.31.1: change 31"
    assert notes[1] == f"v2026.12.31.1: {'x' * 104}\N{HORIZONTAL ELLIPSIS}"
    assert len(notes[1]) == button.NOTE_LENGTH
    assert notes[-2] == "v2026.12.04.1: change 4"
    assert notes[-1] == "and 3 earlier changes, in v2026.12.01.1 to v2026.12.03.1"
    one = [*commits[:-2], ([], "another change of v2026.12.03.1")]
    assert len(one) == button.NOTES_MAX + 1  # the least that is cut: two changes
    notes = button.release_notes(_log(*one), between, "v2026.12.31.1")
    assert notes[-1] == "and 2 earlier changes, in v2026.12.03.1"
    assert len(button.release_notes(_log(*commits[:-2]), between, "v2026.12.31.1")) == 30


def _noted(subject):
    """The one note of a release with this ``subject``, after its release."""
    note = button.release_notes(_log(([RELEASE], subject)), {RELEASE}, RELEASE)
    return note[0].removeprefix(f"{RELEASE}: ")


def test_characters_that_do_not_show_vanish_from_a_note():
    assert _noted("dash\N{SOFT HYPHEN}bo\N{ZERO WIDTH SPACE}ard") == "dashboard"
    assert _noted("a\tb  \N{RIGHT-TO-LEFT OVERRIDE} c") == "a b c"
    assert _noted("e" + "\u0301" * 5) == "e\u0301\u0301"


def test_a_long_note_ends_in_a_sign_that_says_so_and_is_cut_after_it_is_cleaned():
    room = button.NOTE_LENGTH - len(f"{RELEASE}: ")
    assert _noted("y" * room) == "y" * room
    assert _noted("y" * (room + 1)) == "y" * (room - 1) + "\N{HORIZONTAL ELLIPSIS}"
    # Cut first, what does not show would use up the room.
    assert _noted("\N{ZERO WIDTH SPACE}" * room + "Fix") == "Fix"


# --------------------------------------------- an earlier release's unit, renewed by an update
EARLIER_TIMER_SHA256 = "533dad3a91e02481f2ab91a1f9a87a6a92010d367317f58861ee6e3f44632afd"
"""``scripts/systemd/cave-release-check.timer`` as work package 34 released it, from commit d5345e4
until work package 44 (``git show d5345e4:scripts/systemd/cave-release-check.timer``): the file
that provisioned servers have. A change to the copy in ``EARLIER_UNITS`` would leave theirs."""


@pytest.fixture
def renewal(ctx, systemd, monkeypatch):
    """As root, with an earlier release's timer installed and this release's in the checkout."""
    _, installed = systemd
    monkeypatch.setattr(_server, "is_root", lambda: True)
    monkeypatch.setattr(button, "SYSTEM_UNITS", installed)
    [earlier] = button.EARLIER_UNITS[button.CHECK_TIMER]
    (installed / button.CHECK_TIMER).write_text(earlier)
    return installed


def test_the_earlier_timer_is_the_one_provisioned_servers_have():
    [earlier] = button.EARLIER_UNITS[button.CHECK_TIMER]

    assert hashlib.sha256(earlier.encode()).hexdigest() == EARLIER_TIMER_SHA256
    assert list(button.EARLIER_UNITS) == [button.CHECK_TIMER]


def test_an_earlier_releases_timer_counts_as_up_to_date_until_it_is_renewed(ctx, renewal):
    """It works, only less often: the button stays ready, and nobody is told to provision."""
    assert button.button_state(ctx) == button.ButtonState("ready")


def test_a_root_run_renews_an_earlier_releases_timer_and_reloads_systemd(
    ctx, renewal, fake_runner, journal
):
    fake_runner.on(("systemctl", "daemon-reload"))
    fake_runner.on(("systemctl", "try-restart"))
    released = (ctx.paths.root / button.UNIT_DIR / button.CHECK_TIMER).read_text()

    button.renew_quietly(ctx)

    timer = renewal / button.CHECK_TIMER
    # As provision-host.sh writes it: the service user's name and the state directory put in.
    assert timer.read_text() == button.unit_text(
        released, button.service_user(ctx.paths), ctx.paths.data
    )
    assert timer.read_text() != released
    assert stat.S_IMODE(timer.stat().st_mode) == 0o644
    reloads = [call.args for call in fake_runner.calls if call.args[1] != "show"]
    assert reloads == [
        ("systemctl", "daemon-reload"),
        ("systemctl", "try-restart", button.CHECK_TIMER),
    ]
    assert journal == [
        f"cave update: {button.CHECK_TIMER} renewed: systemd now runs it as this release's "
        f"scripts/systemd/{button.CHECK_TIMER} says."
    ]
    assert button.button_state(ctx) == button.ButtonState("ready")
    fake_runner.calls.clear()
    button.renew_quietly(ctx)  # nothing left to renew
    assert not [call for call in fake_runner.calls if call.args[1] != "show"]


def _changed_by_hand(installed, ctx):
    (installed / button.CHECK_TIMER).write_text("[Timer]\nOnCalendar=daily\n")


def _the_releases_own(installed, ctx):
    released = ctx.paths.root / button.UNIT_DIR / button.CHECK_TIMER
    (installed / button.CHECK_TIMER).write_text(released.read_text())


def _a_link(installed, ctx):
    target = installed.parent / "elsewhere.timer"
    target.write_text((installed / button.CHECK_TIMER).read_text())
    (installed / button.CHECK_TIMER).unlink()
    (installed / button.CHECK_TIMER).symlink_to(target)


def _missing(installed, ctx):
    (installed / button.CHECK_TIMER).unlink()


@pytest.mark.parametrize(
    "change",
    [_changed_by_hand, _the_releases_own, _a_link, _missing],
    ids=["changed-by-hand", "the-releases-own", "a-link", "missing"],
)
def test_any_other_timer_is_left_as_it_is(ctx, renewal, fake_runner, journal, change):
    change(renewal, ctx)
    before = os.readlink(renewal / button.CHECK_TIMER) if change is _a_link else None
    text = (renewal / button.CHECK_TIMER).read_text() if change is not _missing else None

    button.renew_quietly(ctx)

    assert not fake_runner.calls
    assert journal == []
    if change is _missing:
        assert not os.path.lexists(renewal / button.CHECK_TIMER)
    else:
        assert (renewal / button.CHECK_TIMER).read_text() == text
    if before is not None:
        assert os.readlink(renewal / button.CHECK_TIMER) == before


def test_only_root_renews(ctx, renewal, fake_runner, monkeypatch):
    monkeypatch.setattr(_server, "is_root", lambda: False)
    [earlier] = button.EARLIER_UNITS[button.CHECK_TIMER]

    button.renew_quietly(ctx)

    assert (renewal / button.CHECK_TIMER).read_text() == earlier
    assert not fake_runner.calls


def test_a_reload_that_fails_is_a_warning_that_names_the_command(
    ctx, renewal, fake_runner, journal
):
    """The file is the release's by then, so no later run reloads for it: the warning says that
    systemd keeps the earlier schedule until it reloads its units (review O3)."""
    fake_runner.on(("systemctl", "daemon-reload"), rc=1, err="Failed to connect to bus")

    button.renew_quietly(ctx)

    assert not fake_runner.matching("systemctl", "try-restart")
    assert len(journal) == 1
    assert "`systemctl daemon-reload` failed" in journal[0]
    assert "systemd keeps running the earlier schedule until it reloads its units" in journal[0]
    assert button.PROVISION in journal[0]
    assert "not renewed" not in journal[0]
    assert "`systemctl daemon-reload` failed" in ctx.err.getvalue()
    released = (ctx.paths.root / button.UNIT_DIR / button.CHECK_TIMER).read_text()
    user = button.service_user(ctx.paths)
    expected = button.unit_text(released, user, ctx.paths.data)
    assert (renewal / button.CHECK_TIMER).read_text() == expected


def test_the_releases_timer_is_read_without_following_a_link(ctx, renewal, fake_runner, journal):
    """Hardening from the review: a link in the checkout is not read as root."""
    released = ctx.paths.root / button.UNIT_DIR / button.CHECK_TIMER
    target = ctx.paths.root / "elsewhere.timer"
    target.write_text(released.read_text())
    released.unlink()
    released.symlink_to(target)

    button.renew_quietly(ctx)

    assert (renewal / button.CHECK_TIMER).read_text() == button.EARLIER_UNITS[button.CHECK_TIMER][0]
    assert not fake_runner.calls
    assert len(journal) == 1
    assert "were not renewed" in journal[0]
    assert "not a regular file" in journal[0]


def test_the_path_unit_names_the_state_directory_as_provisioning_writes_it(tmp_path):
    text = (
        "[Path]\nPathExists=/var/lib/cave/.cave/update/request/request.json\n[Service]\nUser=cave\n"
    )

    written = button.unit_text(text, "heating", tmp_path / "100%")

    assert f"PathExists={tmp_path}/100%%/.cave/update/request/request.json\n" in written
    assert "User=heating\n" in written


# ----------------------------------------------------------- the lock and the release check
def clock():
    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    return now, sleep


def test_a_command_waits_for_the_release_check_but_not_much_longer(tmp_path):
    path = tmp_path / ".cave" / "lock"
    now, sleep = clock()

    with Lock(path, "update", name=CHECK_NAME):
        assert lock_module.held_by(path).startswith("release check (pid ")
        with pytest.raises(LockBusy, match="release check"):
            Lock(path, "apply", sleep=sleep, monotonic=lambda: now[0]).acquire()

    assert lock_module.CHECK_WAIT <= now[0] < lock_module.CHECK_WAIT + 1


def test_a_command_gets_the_lock_when_the_release_check_ends(tmp_path):
    path = tmp_path / ".cave" / "lock"
    now = [0.0]
    check = Lock(path, "update", name=CHECK_NAME)
    check.acquire()

    def sleep(seconds):
        now[0] += seconds
        if now[0] >= 40:
            check.release()

    with Lock(path, "backup", sleep=sleep, monotonic=lambda: now[0]):
        assert lock_module.held_by(path).startswith("`cave backup` (pid ")
    assert 40 <= now[0] < 41


def test_a_waiter_reads_the_holder_again_and_gives_up_two_seconds_after_another_took_it(tmp_path):
    """Point c of the plan's round-3 review: waiting for the release check, a command finds that
    a backup took the lock right after it; it does not wait 130 seconds for the backup."""
    path = tmp_path / ".cave" / "lock"
    now = [0.0]
    holders = {"check": Lock(path, "update", name=CHECK_NAME)}
    holders["check"].acquire()

    def sleep(seconds):
        now[0] += seconds
        if now[0] >= 20 and "backup" not in holders:
            holders["check"].release()
            holders["backup"] = Lock(path, "backup")
            holders["backup"].acquire()

    with pytest.raises(LockBusy, match="`cave backup`"):
        Lock(path, "update", sleep=sleep, monotonic=lambda: now[0]).acquire()
    holders["backup"].release()

    assert 20 + lock_module.PATIENCE <= now[0] < 20 + lock_module.PATIENCE + 1


def test_the_release_check_itself_waits_for_nothing(tmp_path):
    path = tmp_path / ".cave" / "lock"

    with Lock(path, "backup"):
        holder = Lock(path, "update", name=CHECK_NAME, wait_for_check=False).try_acquire()

    assert holder is not None
    assert holder.startswith("`cave backup` (pid ")


@pytest.mark.parametrize(
    ("holder", "words"),
    [
        ("`cave backup` (pid 1, since 2026-12-03 02:30:00)", "a backup"),
        ("`cave restore` (pid 1, since 2026-12-03 02:30:00)", "a restore"),
        ("`cave apply` (pid 1, since 2026-12-03 02:30:00)", "apply"),
        ("`cave bootstrap` (pid 1, since 2026-12-03 02:30:00)", "bootstrap"),
        ("`cave update` (pid 1, since 2026-12-03 02:30:00)", "another update"),
        ("`cave check` (pid 1, since 2026-12-03 02:30:00)", "a configuration check"),
        ("release check (pid 1, since 2026-12-03 02:30:00)", "the release check"),
        ("another cave command", "another command"),
    ],
)
def test_the_holder_is_said_in_fixed_words(holder, words):
    assert holder_words(holder) == words


# ------------------------------------------------------------------------- init and up make them
def test_init_makes_the_directories_and_a_second_init_has_nothing_to_do(run_cave, ctx):
    first = run_cave("init")
    second = run_cave("init")

    assert first.code == 0
    assert "created  data/.cave/update/request\n" in first.out
    assert button.directory_problems(ctx.paths) == []
    assert "Nothing to do: already initialised." in second.out


def test_up_makes_a_missing_directory_before_compose_would(run_cave, ctx, fake_runner):
    assert run_cave("init").code == 0
    request_dir = ctx.paths.data / button.UPDATE_DIR / button.REQUEST
    request_dir.rmdir()
    made_before_compose = []
    fake_runner.on(["docker", "compose", "config", "--services"], out="mosquitto\nhomeassistant\n")
    fake_runner.on(
        ["docker", "compose", "up"],
        side_effect=lambda call: made_before_compose.append(request_dir.is_dir()),
    )

    result = run_cave("up", "--no-wait")

    assert result.code == 0, result.err
    assert made_before_compose == [True]
    assert stat.S_IMODE(request_dir.stat().st_mode) == 0o700


# ------------------------------------------------- apply, backup and restore wait for the check
@pytest.mark.parametrize(
    ("holder", "waited"),
    [(CHECK_NAME, lock_module.CHECK_WAIT), (None, lock_module.PATIENCE)],
    ids=["release check", "cave update"],
)
def test_apply_waits_for_the_release_check_and_refuses_naming_it(
    run_cave, ctx, clock, holder, waited
):
    assert run_cave("init").code == 0

    with Lock(ctx.paths.lock_file, "update", name=holder):
        result = run_cave("apply")

    assert result.code == 1
    assert ("release check" if holder else "`cave update`") in result.err
    assert waited <= clock.now < waited + 1
