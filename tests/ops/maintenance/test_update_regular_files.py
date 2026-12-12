"""``cave update`` reads the applied copies it has the new release validate only as regular files
reached without following a symbolic link (``cave_ops.nofollow``). A link in their place, or in
place of ``cave/``, ends the update as any applied copy the new release rejects: nothing is
staged, nothing is changed, the release is remembered as failed, and the message names the path.
"""

from __future__ import annotations

NEW = "v2026.11.15.1"
OLD = "v2026.11.14.1"
OUTSIDE = "outside-the-state-directory\n"


def staged_while_validating(server):
    """What the staged copies hold whenever the new release's validator runs."""
    seen: list[str] = []
    cave = server.data / "homeassistant" / "cave"

    def record(release):
        seen.extend(path.read_text() for path in cave.glob(".validating-*"))

    server.stack.before["validate"] = record
    return seen


def refused(server, result, notifications, before, state_tree):
    assert result.code == 1
    assert "validate" not in server.stack.names()
    assert "down" not in server.stack.names()
    assert server.checked_out() == OLD
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied heating.yaml" in message
    assert NEW in server.record()["failed"]
    assert OUTSIDE.strip() not in message + result.out + result.err
    return message


def test_a_linked_applied_heating_yaml_is_refused_and_never_read(
    server, run_cave, notifications, state_tree, tmp_path
):
    outside = tmp_path / "outside.yaml"
    outside.write_text(OUTSIDE)
    applied = server.data / "homeassistant" / "cave" / ".applied" / "heating.yaml"
    applied.unlink()
    applied.symlink_to(outside)
    seen = staged_while_validating(server)
    before = state_tree(server.data)
    server.release(NEW)

    result = run_cave("update")

    message = refused(server, result, notifications, before, state_tree)
    assert f"{applied} is not a regular file" in message
    assert seen == []


def test_a_linked_cave_directory_is_refused_and_gets_no_staged_copy(
    server, run_cave, notifications, state_tree, tmp_path
):
    cave = server.data / "homeassistant" / "cave"
    outside = tmp_path / "outside"
    cave.rename(outside)
    (outside / ".applied" / "heating.yaml").write_text(OUTSIDE)
    cave.symlink_to(outside)
    listed = sorted(path.name for path in outside.iterdir())
    seen = staged_while_validating(server)
    before = state_tree(server.data)
    server.release(NEW)

    result = run_cave("update")

    message = refused(server, result, notifications, before, state_tree)
    assert f"{cave} is a symbolic link or not a directory" in message
    assert sorted(path.name for path in outside.iterdir()) == listed
    assert seen == []
