"""``cave update`` and ``cave restore`` in a home with an indoor camera: the applied cameras.yaml is
checked by the release's validator, against the other applied files (concept sections 4.4, 9 and
20.4)."""

from __future__ import annotations

from .test_backup import archives, backups  # noqa: F401  (fixture)

NEW = "v2026.11.15.1"
CAMERAS = (
    "version: 1\ncameras:\n  - {id: hall, name: Hall, motion: event.hall_motion, "
    "detection: switch.hall_detection}\n"
)


def with_cameras(server):
    applied = server.data / "homeassistant/cave/.applied"
    (applied / "cameras.yaml").write_text(CAMERAS)
    return applied


def test_the_update_and_restore_check_the_cameras_against_the_other_applied_files(
    server,
    run_cave,
    fake_ha,
    backups,  # noqa: F811  (fixture)
):
    applied = with_cameras(server)
    (applied / "garage.yaml").write_text("version: 1\nrelay: switch.garage\n")
    fake_ha.components.append("cave_garage")

    server.release(NEW)
    result = run_cave("update")
    assert result.code == 0, result.err
    assert server.stack.ops.index(("validate_cameras", NEW)) < server.stack.ops.index(("up", NEW))
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    assert run_cave("restore", str(archive)).code == 0

    calls = [c.args for c in server.runner.fake.calls if "/cave/tools/cameras.py" in c.args]
    assert len(calls) == 2  # the update's check, then the restore's
    for args in calls:
        assert args[-4] == "--heating"
        assert args[-2] == "--garage"


def test_a_release_that_refuses_the_applied_cameras_is_not_installed(
    server, run_cave, notifications, state_tree
):
    with_cameras(server)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_cameras"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert "down" not in server.stack.names()
    assert state_tree(server.data) == before
    assert (
        f"Not updating to {NEW}: it does not accept the applied cameras.yaml" in notifications()[0]
    )
