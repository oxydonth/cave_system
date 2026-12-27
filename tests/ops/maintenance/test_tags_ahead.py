"""A release tag dated more than a day ahead of the server's clock is no release: ``update``, the
release check, a request, ``status``, ``backup`` and ``restore`` leave it out and compare the
others, on a real checkout."""

from __future__ import annotations

import datetime
import json

import pytest

from cave_ops.commands import _releases, backup

from .conftest import git

FIRST = "v2026.11.14.1"
NEW = "v2026.11.15.1"
AHEAD = "v2099.01.01.1"
NOON = datetime.datetime(2026, 11, 15, 12, tzinfo=datetime.UTC).timestamp()
MINUTE, HOUR = 60.0, 3600.0


@pytest.fixture(autouse=True)
def noon(ctx):
    """It is noon on 15 November 2026 for the server; ``noon(seconds)`` moves its clock."""
    now = [NOON]
    ctx.wall = lambda: now[0]

    def move(seconds):
        now[0] = NOON + seconds

    return move


def tag_first(server, tag=AHEAD):
    """``tag`` on the commit of the release that the server has installed; annotated, which Git
    prefers when it describes a commit with several tags."""
    git("tag", "-a", "-m", "a mistake", tag, f"{FIRST}^{{commit}}", cwd=server.origin)


def offered(server):
    return json.loads((server.data / ".cave/update/status/release.json").read_text())


def test_the_newest_real_release_is_installed_and_the_tag_named(server, run_cave):
    server.release(NEW)
    server.release(AHEAD)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.checked_out() == NEW
    assert f"Leaving out {AHEAD}: it is dated more than a day ahead" in result.out
    assert (offered(server)["installed"], offered(server)["latest"]) == (NEW, NEW)


def test_a_tag_on_the_installed_commit_does_not_hold_the_next_release(
    server, run_cave, notifications
):
    tag_first(server)
    assert run_cave("update").code == 0, "nothing is newer yet, and the tag is fetched"
    assert offered(server)["installed"] == FIRST
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.checked_out() == NEW
    assert notifications()[0].startswith(f"Installed {NEW} (was {FIRST})")


def test_several_tags_are_all_named(server, run_cave):
    tag_first(server)
    tag_first(server, "v2098.01.01.3")

    result = run_cave("update")

    assert f"Leaving out v2098.01.01.3, {AHEAD}: they are dated" in result.out
    assert f"Up to date: {FIRST} is installed" in result.out


@pytest.mark.parametrize(
    ("tag", "after", "installed"),
    [
        ("v2026.11.16.1", 0.0, True),
        ("v2026.11.17.1", 0.0, False),
        ("v2026.11.17.1", 12 * HOUR - MINUTE, False),
        ("v2026.11.17.1", 12 * HOUR, True),
    ],
)
def test_one_day_ahead_is_allowed(server, run_cave, noon, tag, after, installed):
    """The pipeline's clock may be a day further around midnight; a release left out counts once
    its date is near."""
    server.release(tag)
    noon(after)

    result = run_cave("update")

    assert (server.checked_out() == tag) is installed
    assert ("Leaving out" in result.out) is not installed


def test_the_release_check_offers_the_real_release_and_names_the_tag(server, run_cave):
    tag_first(server)
    server.release(NEW)
    server.release("v2099.01.01.2")

    result = run_cave("update", "--check")

    assert result.code == 0, result.err
    assert (offered(server)["installed"], offered(server)["latest"]) == (FIRST, NEW)
    assert f"Release check: Leaving out {AHEAD}, v2099.01.01.2:" in result.out


def test_status_names_the_tag_and_offers_the_real_release(server, run_cave):
    tag_first(server)
    server.release(NEW)
    run_cave("update", "--check")

    out = run_cave("status").out

    lines = {line.split(":", 1)[0]: line for line in out.splitlines() if ":" in line}
    assert FIRST in lines["Release"]
    assert f"{NEW} is available and not installed" in lines["Newer"]
    assert AHEAD in lines["Left out"]
    server.release("v2026.11.15.2")
    git("tag", "-d", AHEAD, cwd=server.origin)
    run_cave("update", "--check")
    assert "Left out" not in run_cave("status").out


def test_a_backup_names_the_real_release(server, ctx, run_cave, tmp_path):
    """``restore`` compares the manifest's release with the one checked out."""
    from cave_ops.commands.backup import write_archive

    tag_first(server)
    run_cave("update")

    manifest = write_archive(ctx, tmp_path / "archive.tar.gz")

    assert (manifest["release"], manifest["release_tag"]) == (FIRST, FIRST)


@pytest.fixture
def archive(ctx, run_cave, tmp_path):
    """``archive()`` makes a backup of the server as it is and returns its archive."""
    ctx.env["CAVE_BACKUP_DIR"] = str(tmp_path / "backups")

    def make():
        assert run_cave("backup").code == 0
        [made] = (tmp_path / "backups").glob("*.tar.gz")
        return str(made)

    return make


@pytest.mark.parametrize("here", [True, False], ids=["in the checkout", "not in the checkout"])
def test_an_archive_that_names_a_tag_dated_ahead_is_restored_only_where_the_checkout_has_it(
    server, run_cave, archive, monkeypatch, here
):
    """Made by a release that still counted such a tag."""
    if here:
        tag_first(server)
        assert run_cave("update").code == 0
    monkeypatch.setattr(backup, "_release", lambda ctx: (AHEAD, AHEAD))
    made = archive()
    since = server.data / "homeassistant" / "since"
    since.write_text("x")

    result = run_cave("restore", made)

    assert f"he archive was taken with {AHEAD}, which" in result.err
    assert "this server's clock, 2026-11-15" in result.err
    if not here:
        assert (result.code, since.exists()) == (1, True)
        assert "pass --force. Nothing was changed." in result.err
        result = run_cave("restore", made, "--force")
    assert (result.code, since.exists()) == (0, False), result.err


def test_a_clock_that_is_behind_does_not_refuse_the_archive_of_the_release_checked_out(
    server, run_cave, archive, noon
):
    server.release(NEW)
    assert run_cave("update").code == 0
    made = archive()
    noon(-10 * 24 * HOUR)

    result = run_cave("restore", made)

    assert result.code == 0, result.err
    assert "this server's clock, 2026-11-05. The checkout has that release" in result.err


@pytest.mark.parametrize("ahead", [True, False])
def test_a_clock_that_is_behind_does_not_put_newer_state_under_an_older_release(
    server, run_cave, archive, noon, ahead
):
    """Also where the checkout has another tag dated ahead."""
    if ahead:
        tag_first(server)
    server.release(NEW)
    assert run_cave("update").code == 0
    made = archive()
    git("checkout", "-q", FIRST, cwd=server.root)
    since = server.data / "homeassistant" / "since"
    since.write_text("x")
    noon(-10 * 24 * HOUR)

    result = run_cave("restore", made)

    assert (result.code, since.exists()) == (1, True)
    assert f"taken with {NEW}, which the checkout does not have" in result.err
    assert "this server's clock, 2026-11-05" in result.err
    noon(0)
    assert f"but the checkout has {FIRST}" in run_cave("restore", made).err, "the clock is right"
    noon(-10 * 24 * HOUR)
    assert run_cave("restore", made, "--force").code == 0
    assert not since.exists()


@pytest.mark.parametrize("ahead", [True, False])
def test_an_archive_from_a_newer_release_is_refused_whatever_tag_is_ahead(
    server, run_cave, archive, ahead
):
    """The tag dated ahead in the checkout does not make it the newer one; the refusal names it
    and the clock."""
    if ahead:
        tag_first(server)
    server.release(NEW)
    assert run_cave("update").code == 0
    made = archive()
    git("checkout", "-q", FIRST, cwd=server.root)

    result = run_cave("restore", made)

    assert result.code == 1
    assert f"taken with {NEW}, but the checkout has {FIRST}:" in result.err
    said = f"The checkout has {AHEAD} too, dated more than a day ahead, which does not count: "
    assert (f"{said}this server's clock says 2026-11-15;" in result.err) is ahead
    assert ("clock" in result.err) is ahead
    assert result.err.rstrip().endswith("Nothing was changed.")


def test_a_date_is_compared_by_its_day():
    today = _releases.day(NOON)

    assert today == datetime.date(2026, 11, 15)
    names = ["v2026.11.15.9", "v2026.11.16.1", "v2026.11.17.1", "nonsense"]
    good, ahead = _releases.split_ahead(names, today)
    assert [version.tag for version in good] == ["v2026.11.15.9", "v2026.11.16.1"]
    assert [version.tag for version in ahead] == ["v2026.11.17.1"]
    newest = _releases.newest(names, today)
    assert newest is not None
    assert newest.tag == "v2026.11.16.1"
