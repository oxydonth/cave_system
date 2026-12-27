"""Files in the state directory are read and written only as regular files reached without
following a symbolic link (``cave_ops.nofollow``): the applied copies and the staged copies the
validators judge, the edited files ``apply`` reads, the dashboard, the script token and the files
a backup archives. Also: the client of Home Assistant's API goes to its URL directly.

Each test puts a link where a file or directory is expected, pointing to a file outside the state
directory whose content (``OUTSIDE``) must then appear nowhere: not in a staged copy, a call, a
message or an archive.
"""

from __future__ import annotations

import errno
import os
import tarfile
import threading

import pytest

from cave_ops import cooling, costs, garage, heating, nofollow
from cave_ops.commands import _archives, _server, _update_dashboard, status
from cave_ops.errors import CaveError
from cave_ops.ha import read_token, urllib_transport
from cave_ops.runner import SubprocessRunner

OUTSIDE = "outside-the-state-directory\n"
VALID = "version: 1\nrooms: []\n"
CONTAINER = ["docker", "compose", "run"]
LINK_REFUSED = "|".join(rf"\[Errno {n}\]" for n in (errno.ENOTDIR, *nofollow.LINK_ERRORS))
"""What opening a link in place of a directory without following it raises."""


@pytest.fixture
def home(ctx, run_cave):
    assert run_cave("init").code == 0
    return ctx.paths


@pytest.fixture
def outside(tmp_path):
    """A directory outside the state directory, with ``file`` in it."""
    directory = tmp_path / "outside"
    directory.mkdir()
    (directory / "file").write_text(OUTSIDE)
    return directory


def link(path, target):
    """Put a symbolic link to ``target`` where ``path`` is."""
    if path.is_dir() and not path.is_symlink():
        path.rename(path.with_name(path.name + ".moved"))
    else:
        path.unlink(missing_ok=True)
    path.symlink_to(target)


def staged_contents(fake_runner, home):
    """A runner answer that records what the staged copies hold while the validator runs."""
    seen: list[str] = []

    def record(call):
        seen.extend(path.read_text() for path in (home.ha_config / "cave").glob(".validating-*"))

    fake_runner.on(CONTAINER, side_effect=record)
    return seen


# ------------------------------------------------------------------------------- the module
def test_a_regular_file_is_read_with_its_mode(home):
    home.heating.write_text(VALID)
    home.heating.chmod(0o640)

    assert nofollow.read_bytes_and_mode(home.heating, home.data) == (VALID.encode(), 0o640)


def test_a_link_to_a_file_is_refused(home, outside):
    link(home.heating, outside / "file")

    with pytest.raises(nofollow.NotRegularFile, match="is not a regular file"):
        nofollow.read_bytes(home.heating, home.data)


def test_a_link_in_place_of_a_directory_is_refused(home, outside):
    (outside / "heating.yaml").write_text(OUTSIDE)
    link(home.ha_config / "cave", outside)

    with pytest.raises(nofollow.NotRegularFile, match="symbolic link or not a directory"):
        nofollow.read_bytes(home.heating, home.data)


def test_a_pipe_is_refused_without_waiting_for_a_writer(home):
    home.heating.unlink()
    os.mkfifo(home.heating)
    outcome: list[BaseException] = []

    def read():
        try:
            nofollow.read_bytes(home.heating, home.data)
        except BaseException as error:
            outcome.append(error)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(5)
    if reader.is_alive():  # still waiting: give it a writer, so that the thread ends
        with open(home.heating, "wb"):
            pass
        reader.join(5)
        pytest.fail("reading a pipe waited for a writer")
    assert isinstance(outcome[0], nofollow.NotRegularFile)


def test_a_missing_file_is_still_file_not_found_with_the_whole_path(home):
    with pytest.raises(FileNotFoundError) as caught:
        nofollow.read_bytes(home.ha_config / "cave" / "nothing" / "x.yaml", home.data)
    assert caught.value.filename == str(home.ha_config / "cave" / "nothing")


def test_the_state_directory_itself_may_be_reached_through_a_link(home, tmp_path):
    home.heating.write_text(VALID)
    alias = tmp_path / "alias"
    alias.symlink_to(home.data)

    assert nofollow.read_bytes(alias / "homeassistant/cave/heating.yaml", alias) == VALID.encode()


def test_replace_puts_a_file_in_place_of_a_link_and_leaves_its_target(home, outside):
    link(home.heating_applied, outside / "file")

    nofollow.replace(home.heating_applied, home.data, b"new\n", 0o644, ".heating-")

    assert not home.heating_applied.is_symlink()
    assert home.heating_applied.read_text() == "new\n"
    assert (outside / "file").read_text() == OUTSIDE


# ----------------------------------------------------------- what the validators are given
def test_a_linked_applied_heating_yaml_is_rejected_and_never_staged(
    ctx, home, outside, fake_runner
):
    seen = staged_contents(fake_runner, home)
    link(home.heating_applied, outside / "file")

    result, messages = heating.validation_result(ctx, home.heating_applied)

    assert result.returncode == 1
    assert messages == (
        f"{home.heating_applied} is not a regular file: it is a symbolic link, "
        "which is not followed",
    )
    assert fake_runner.matching(*CONTAINER) == []
    assert seen == []


@pytest.mark.parametrize(
    ("module", "applied"),
    [
        (costs, "costs_applied"),
        (garage, "garage_applied"),
        (cooling, "cooling_applied"),
        (costs, "heating_applied"),
        (cooling, "heating_applied"),
    ],
)
def test_a_linked_applied_copy_is_rejected_by_each_validation(
    ctx, home, outside, fake_runner, module, applied
):
    seen = staged_contents(fake_runner, home)
    for name in ("costs_applied", "garage_applied", "cooling_applied"):
        getattr(home, name).write_text(VALID)
    link(getattr(home, applied), outside / "file")

    result, messages = module.validation_result(ctx)

    assert result.returncode == 1
    assert "is not a regular file" in messages[0]
    assert fake_runner.matching(*CONTAINER) == []
    assert seen == []


def test_a_linked_cave_directory_gets_no_staged_copy(ctx, home, outside, fake_runner):
    seen = staged_contents(fake_runner, home)
    link(home.ha_config / "cave", outside)

    result, messages = heating.validate_bytes(ctx, VALID.encode(), "heating.yaml")

    assert result.returncode == 1
    assert "symbolic link or not a directory" in messages[0]
    assert fake_runner.matching(*CONTAINER) == []
    assert sorted(path.name for path in outside.iterdir()) == ["file"]
    assert seen == []


def test_a_regular_applied_copy_is_staged_byte_for_byte(ctx, home, fake_runner):
    seen = staged_contents(fake_runner, home)
    home.heating_applied.write_text(VALID)

    result, _ = heating.validation_result(ctx, home.heating_applied)

    assert result.ok
    assert seen == [VALID]
    assert not list((home.ha_config / "cave").glob(".validating-*"))


# ------------------------------------------------------------------------------------ apply
def test_apply_refuses_a_linked_edited_file(run_cave, home, outside, fake_runner):
    seen = staged_contents(fake_runner, home)
    before = home.heating_applied.read_bytes()
    link(home.heating, outside / "file")

    result = run_cave("apply")

    assert result.code == 1
    assert "is not a regular file" in result.err
    assert "Nothing was changed" in result.err
    assert seen == []
    assert home.heating_applied.read_bytes() == before


def test_apply_writes_nothing_through_a_linked_applied_directory(
    run_cave, home, outside, fake_runner
):
    home.heating.write_text(VALID)
    fake_runner.on(CONTAINER)
    link(home.heating_applied.parent, outside)

    result = run_cave("apply")

    assert result.code == 1
    assert "symbolic link or not a directory" in result.err
    assert sorted(path.name for path in outside.iterdir()) == ["file"]


# ------------------------------------------------------------------------- status, dashboard
def test_status_does_not_read_a_linked_applied_copy(ctx, home, outside):
    home.heating.write_text(OUTSIDE)
    link(home.heating_applied, outside / "file")

    line = status._heating(ctx)

    assert "is not a regular file" in line
    assert line != "applied, no changes since"


def test_the_dashboard_digest_does_not_read_a_link(ctx, home, outside):
    home.dashboard.write_text(OUTSIDE)
    assert _update_dashboard.digest(ctx) is not None
    link(home.dashboard, outside / "file")

    assert _update_dashboard.digest(ctx) is None


# -------------------------------------------------------------------------------- the token
def test_a_linked_token_is_refused_and_not_read(ctx, outside):
    (outside / "file").write_text("outside-token\n")
    ctx.paths.token.parent.mkdir(parents=True)
    ctx.paths.token.symlink_to(outside / "file")

    with pytest.raises(CaveError, match="is not a regular file") as caught:
        read_token(ctx.paths)
    assert "outside-token" not in str(caught.value)


def test_a_token_in_a_linked_directory_is_refused(ctx, outside):
    (outside / "token").write_text("outside-token\n")
    ctx.paths.ha_config.mkdir(parents=True)
    (ctx.paths.ha_config / ".cave").symlink_to(outside)

    with pytest.raises(CaveError, match="symbolic link or not a directory"):
        read_token(ctx.paths)


def test_a_regular_token_is_read_as_before(ctx, write_token):
    write_token("abc.def-ghi")

    assert read_token(ctx.paths) == "abc.def-ghi"


# -------------------------------------------------------------------------- the API client
def test_the_api_client_uses_no_proxy_from_the_environment(alert_endpoint, monkeypatch):
    refusing = alert_endpoint.refusing_url.rsplit("/", 1)[0]
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(name, refusing)
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)

    status, _ = urllib_transport("GET", f"{alert_endpoint.base}/api/", {}, None, 5.0)

    assert status == 200
    assert len(alert_endpoint.received) == 1


def test_the_api_client_follows_no_redirect(alert_endpoint):
    alert_endpoint.mode = "redirect"

    status, _ = urllib_transport(
        "GET", f"{alert_endpoint.base}/api/", {"Authorization": "Bearer t"}, None, 5.0
    )

    assert status == 302
    assert [received.path for received in alert_endpoint.received] == ["/api/"]


# ------------------------------------------------------------------------------- the backup
def test_a_backup_does_not_read_through_a_directory_that_became_a_link(home, outside, tmp_path):
    """The walk listed ``homeassistant/www/file``; ``www`` is a link by the time it is read."""
    (outside / "file").write_text(OUTSIDE)
    www = home.ha_config / "www"
    www.mkdir(exist_ok=True)  # `init` makes it, with the cards' mount point in it
    (www / "cave").rmdir()
    (www / "file").write_text("kept\n")
    (home.ha_config / "plain.txt").write_text("plain\n")
    listed = [home.ha_config / "plain.txt", www / "file"]
    link(www, outside)
    spool = tmp_path / "spool"
    spool.mkdir()
    target = tmp_path / "backup.tar"

    with tarfile.open(target, "w") as archive:
        count = _archives.add_tree(
            archive, home.data, iter(listed), spool, [], [], [], SubprocessRunner()
        )

    with tarfile.open(target) as archive:
        names = archive.getnames()
        assert names == ["data/homeassistant/plain.txt"]
        assert archive.extractfile(names[0]).read() == b"plain\n"
    assert count == 1


def test_a_backup_archives_a_link_as_a_link(home, tmp_path):
    (home.ha_config / "plain.txt").write_text("plain\n")
    (home.ha_config / "alias").symlink_to("plain.txt")
    spool = tmp_path / "spool"
    spool.mkdir()
    target = tmp_path / "backup.tar"
    paths = _server.walk_entries(home.data, ["homeassistant"])

    with tarfile.open(target, "w") as archive:
        _archives.add_tree(archive, home.data, paths, spool, [], [], [], SubprocessRunner())

    with tarfile.open(target) as archive:
        alias = archive.getmember("data/homeassistant/alias")
        assert alias.issym()
        assert alias.linkname == "plain.txt"
        assert archive.extractfile("data/homeassistant/plain.txt").read() == b"plain\n"


def test_a_file_saved_anew_during_the_backup_is_archived_as_it_is_then(home, tmp_path, monkeypatch):
    """A service replaces a file atomically after the backup looked at it, before it is read."""
    storage = home.ha_config / ".storage"
    storage.mkdir()
    saved = storage / "core.config"
    saved.write_text('{"old": true}\n')
    real_is_sidecar = _archives.is_sidecar

    def save_anew(name, directory):
        if name == saved.name:
            fresh = storage / "core.config.tmp"
            fresh.write_text('{"new": true}\n')
            fresh.chmod(0o600)
            os.replace(fresh, saved)
        return real_is_sidecar(name, directory)

    monkeypatch.setattr(_archives, "is_sidecar", save_anew)
    spool = tmp_path / "spool"
    spool.mkdir()
    target = tmp_path / "backup.tar"

    with tarfile.open(target, "w") as archive:
        _archives.add_tree(archive, home.data, iter([saved]), spool, [], [], [], SubprocessRunner())

    with tarfile.open(target) as archive:
        member = archive.getmember("data/homeassistant/.storage/core.config")
        assert archive.extractfile(member).read() == b'{"new": true}\n'
        assert member.mode == 0o600


# ------------------------------------------------------- removing an applied copy (apply)
@pytest.mark.parametrize(
    ("module", "applied", "linked"),
    [
        (costs, "costs_applied", ".applied"),
        (garage, "garage_applied", ".applied"),
        (cooling, "cooling_applied", ".applied"),
        (costs, "costs_applied", "cave"),
    ],
)
def test_removing_an_applied_copy_removes_nothing_through_a_linked_directory(
    ctx, home, outside, module, applied, linked
):
    name = getattr(home, applied).name
    if linked == "cave":
        (outside / ".applied").mkdir()
        kept = outside / ".applied" / name
        directory = home.ha_config / "cave"
    else:
        kept = outside / name
        directory = home.heating_applied.parent
    kept.write_text(OUTSIDE)
    link(directory, outside)

    assert module.store_applied(ctx, None) is False
    assert kept.read_text() == OUTSIDE


def test_removing_an_applied_copy_removes_a_regular_one(ctx, home):
    home.garage_applied.write_text(VALID)

    assert garage.store_applied(ctx, None) is True
    assert not home.garage_applied.exists()
    assert garage.store_applied(ctx, None) is False


def test_a_tree_is_removed_without_following_a_link_in_it(tmp_path, outside):
    top = tmp_path / "state"
    tree = top / "copy"
    (tree / "inner").mkdir(parents=True)
    (tree / "inner/file").write_text("of the copy\n")
    os.symlink(outside, tree / "inner/linked")

    nofollow.remove_tree(tree, top)

    assert not os.path.lexists(tree)
    assert (outside / "file").read_text() == OUTSIDE
    nofollow.remove_tree(tree, top)  # nothing there: nothing to do


def test_a_tree_below_a_linked_directory_is_not_removed(tmp_path, outside):
    top = tmp_path / "state"
    top.mkdir()
    (top / "parent").symlink_to(outside)

    with pytest.raises(nofollow.NotRegularFile):
        nofollow.remove_tree(top / "parent/file", top)

    assert (outside / "file").read_text() == OUTSIDE


def test_a_tree_that_becomes_a_link_before_its_removal_is_not_followed(
    tmp_path, outside, monkeypatch
):
    top = tmp_path / "state"
    tree = top / "copy"
    tree.mkdir(parents=True)
    real_stat = os.stat

    def stat_(path, *args, **kwargs):
        info = real_stat(path, *args, **kwargs)
        if path == "copy" and kwargs.get("dir_fd") is not None and not tree.is_symlink():
            tree.rename(top / "copy.moved")
            tree.symlink_to(outside)
        return info

    monkeypatch.setattr(os, "stat", stat_)

    # Python 3.11 says why; 3.14 names the entry.
    with pytest.raises(OSError, match=r"symbolic link|'copy'"):
        nofollow.remove_tree(tree, top)

    monkeypatch.undo()
    assert (outside / "file").read_text() == OUTSIDE


def test_make_directory_opens_a_new_directory_and_refuses_a_link(tmp_path, outside):
    parent = os.open(tmp_path, nofollow.DIRECTORY)
    try:
        made = nofollow.make_directory(parent, "new", 0o700)
        os.close(made)
        assert (tmp_path / "new").is_dir()
        with pytest.raises(FileExistsError):
            nofollow.make_directory(parent, "new", 0o700)
        os.close(nofollow.make_directory(parent, "new", 0o700, exist_ok=True))
        os.symlink(outside, tmp_path / "linked")
        with pytest.raises(OSError, match=LINK_REFUSED):
            nofollow.make_directory(parent, "linked", 0o700, exist_ok=True)
    finally:
        os.close(parent)
    assert sorted(os.listdir(outside)) == ["file"]
