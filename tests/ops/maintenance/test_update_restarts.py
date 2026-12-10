"""``cave update`` restarts only the services that run something the release changes (work
package 47, ``_update_plan``), and keeps the update's safety: what is stopped is snapshotted, a
failed switch is rolled back to the state from before, and an interruption at any step is finished
by ``--recover``.

The fake stack's services mount ``SEPARATE_MOUNTS`` here: Home Assistant ``homeassistant/``,
``custom_components/`` and ``tools/`` of the checkout, the broker ``mosquitto/``; each its own
state directory; Home Assistant depends on the broker. A start of Home Assistant leaves its traces
in its state (``started-<release>``, ``schema``), as a migration would.
"""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from cave_ops.commands import _update_plan as planning
from cave_ops.commands import _update_state
from cave_ops.commands import update as update_command
from cave_ops.health import check_health

from .conftest import FIRST, SEPARATE_MOUNTS, image_line

OLD = FIRST
NEW = "v2026.11.15.1"
CHECKS = [("pull", NEW), ("check_config", NEW), ("validate", NEW)]
SNAPSHOT = f"0001-{OLD}-to-{NEW}"
NOTHING = {"docs/notes.md": "A release that changes no service.\n"}
HOME_ASSISTANT = {"custom_components/cave_heating/new.py": "VALUE = 1\n"}
BROKER = {
    "compose.yaml": "name: cave\nservices: {}\n" + image_line("mosquitto", "example/mosquitto:2")
}
NOTHING_RESTARTED = (
    f"Installed {NEW} (was {OLD}); the stack is healthy. Nothing was restarted: the release "
    "changes nothing a service runs, so Home Assistant kept running, and no snapshot was needed."
)


@pytest.fixture(autouse=True)
def separate_mounts(server):
    """The services mount only their own paths; their containers made from that definition."""
    server.stack.mounts = dict(SEPARATE_MOUNTS)
    server.stack.start(OLD)


def container_ids(server):
    return {name: container.id for name, container in server.stack.containers.items()}


def snapshots(server):
    folder = server.data / ".cave/ops/snapshots"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def manifest(server, name=SNAPSHOT):
    return json.loads((server.data / ".cave/ops/snapshots" / name / "snapshot.json").read_text())


def compose_calls(server, command):
    return [
        call.args[2:]
        for call in server.runner.fake.calls
        if call.args[:3] == ("docker", "compose", command)
    ]


def without_dashboard_and_starts(tree):
    """The state but the dashboard (made after every install) and Home Assistant's start
    markers."""
    return {
        name: content
        for name, content in tree.items()
        if name != "homeassistant/dashboards/heating.yaml" and "/started-" not in name
    }


def once(hook):
    """``hook``, run at its first call only."""
    done = []

    def run(*args):
        if not done:
            done.append(True)
            hook(*args)

    return run


# ----------------------------------------------------------------------- what is restarted
def test_a_release_that_changes_nothing_a_service_runs_restarts_nothing(
    server, run_cave, notifications, fake_ha, state_tree
):
    ids = container_ids(server)
    before = state_tree(server.data)
    server.release(NEW, NOTHING)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == CHECKS  # no down, no stop, no up
    assert container_ids(server) == ids
    assert not fake_ha.down
    assert server.checked_out() == NEW
    assert notifications() == [NOTHING_RESTARTED]
    assert snapshots(server) == []
    record = server.record()
    assert record["switch"] is None
    assert record["last_result"]["restarted"] == []
    assert record["previous"]["release"] == OLD
    assert "not homeassistant, which runs nothing the release changes" in result.out
    assert without_dashboard_and_starts(state_tree(server.data)) == without_dashboard_and_starts(
        before
    )


def test_a_release_that_changes_only_home_assistant_restarts_only_it(
    server, run_cave, notifications, state_tree
):
    ids = container_ids(server)
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("stop", OLD), ("up", NEW)]
    assert compose_calls(server, "stop") == [("stop", "homeassistant")]
    assert compose_calls(server, "up") == [
        ("up", "--detach", "--force-recreate", "--no-deps", "homeassistant")
    ]
    assert container_ids(server)["mosquitto"] == ids["mosquitto"]
    assert container_ids(server)["homeassistant"] != ids["homeassistant"]
    assert server.stack.containers["homeassistant"].release == NEW
    assert server.schema() == NEW
    # The snapshot holds Home Assistant's state alone, as it was before the switch.
    assert manifest(server)["entries"] == ["homeassistant"]
    copied = state_tree(server.data / ".cave/ops/snapshots" / SNAPSHOT / "data")
    assert copied == {
        name: data for name, data in before.items() if name.startswith("homeassistant/")
    }
    assert notifications() == [
        f"Installed {NEW} (was {OLD}); the stack is healthy. Only homeassistant restarted, the "
        "other services kept running: they run nothing the release changes. The snapshot of "
        f"homeassistant's state from before the update is kept as {SNAPSHOT}."
    ]
    assert server.record()["last_result"]["restarted"] == ["homeassistant"]
    assert "homeassistant, because the release changes what it reads: custom_components" in (
        result.out
    )


def test_a_change_to_the_broker_restarts_the_whole_stack(server, run_cave, notifications):
    """Home Assistant depends on the broker, so both restart: the whole stack, as before."""
    server.release(NEW, BROKER)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert compose_calls(server, "up") == [("up", "--detach", "--force-recreate")]
    assert manifest(server)["entries"] == manifest(server)["present"]
    assert notifications()[-1].endswith(
        f"The snapshot of the state from before the update is kept as {SNAPSHOT}."
    )
    assert server.record()["last_result"]["restarted"] == ["homeassistant", "mosquitto"]
    assert "homeassistant, because it depends on mosquitto" in result.out


def test_an_image_tag_moved_by_its_publisher_restarts_its_service(server, run_cave):
    server.stack.image_ids["example/homeassistant:1"] = "sha256:" + "f" * 64  # the pull moved it
    server.release(NEW, NOTHING)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert compose_calls(server, "stop") == [("stop", "homeassistant")]
    assert "its image example/homeassistant:1 is not the one it runs" in result.out
    assert server.stack.containers["homeassistant"].image_id == "sha256:" + "f" * 64


def test_a_container_made_from_another_definition_is_restarted(server, run_cave):
    """A .env edited since the start: the definition Compose would make now differs from the
    container's, and the start the edit waited for comes with the update, as before."""
    server.stack.containers["homeassistant"].config_hash = "the definition before an edit"
    server.release(NEW, NOTHING)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert compose_calls(server, "stop") == [("stop", "homeassistant")]
    assert "its container was made from another definition than the checkout's" in result.out


def test_a_release_that_cannot_be_compared_restarts_the_whole_stack(server, run_cave, monkeypatch):
    def broken(*args, **kwargs):
        raise planning.Unknown("Docker did not answer")

    monkeypatch.setattr(planning, "_running", broken)
    server.release(NEW, NOTHING)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "the whole stack, because what the release changes could not be found out" in (
        result.out
    )


def test_a_changed_override_target_in_the_checkout_restarts_the_whole_stack(server, run_cave):
    """compose.override.yaml linked to a tracked file (compose.bluetooth.yaml): the export's check
    read the old one, so the definitions cannot be compared."""
    (server.origin / "compose.bluetooth.yaml").write_text("# one\n")
    server.release("v2026.11.14.2")
    assert run_cave("update").code == 0
    (server.root / "compose.override.yaml").symlink_to("compose.bluetooth.yaml")
    server.stack.start("v2026.11.14.2")
    server.stack.ops.clear()
    server.release(NEW, {"compose.bluetooth.yaml": "# two\n"})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert ("down", "v2026.11.14.2") in server.stack.ops
    assert "compose.bluetooth.yaml, which compose.override.yaml links to" in result.out


# -------------------------------------------------------------------------------- the way back
def test_a_failed_start_after_recreating_home_assistant_rolls_back(
    server, run_cave, notifications, state_tree
):
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)
    server.stack.unhealthy.add(NEW)
    retained = server.data / "mosquitto/retained.db"
    # The broker keeps running and writing its own state while Home Assistant is away.
    server.stack.after["stop"] = lambda release: retained.write_text("kept running\n")

    result = run_cave("update", "--timeout", "10")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.stack.ops == [*CHECKS, ("stop", OLD), ("up", NEW), ("down", NEW), ("up", OLD)]
    assert server.checked_out() == OLD
    assert server.schema() == OLD
    assert not (server.data / f"homeassistant/started-{NEW}").exists()
    after = state_tree(server.data)
    assert after.pop("mosquitto/retained.db") == b"kept running\n"
    assert without_dashboard_and_starts(after) == without_dashboard_and_starts(before)
    assert f"with the state from before the update (snapshot {SNAPSHOT})" in notifications()[-1]
    assert NEW in server.record()["failed"]
    assert snapshots(server) == []  # used up
    assert check_health_of(server, run_cave)


def test_a_switch_that_restarted_nothing_and_ends_unhealthy_rolls_back_without_a_snapshot(
    server, run_cave, notifications
):
    server.release(NEW, NOTHING)
    # Something unrelated makes the stack unhealthy right after the checkout; the way back
    # restarts it.
    server.runner.git_before["checkout"] = once(lambda argv: server.stack.unhealthy.add(OLD))
    server.stack.after["down"] = lambda release: server.stack.unhealthy.discard(OLD)

    result = run_cave("update", "--timeout", "10")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.stack.ops == [*CHECKS, ("down", NEW), ("up", OLD)]
    assert server.checked_out() == OLD
    assert (
        "no state was put back, since the switch had restarted nothing and so changed none"
        in notifications()[-1]
    )
    assert snapshots(server) == []
    assert server.record()["switch"] is None


def check_health_of(server, run_cave):
    return run_cave("status").code == 0 and server.stack.running is not None


# --------------------------------------------------------------------------- interruptions
def test_killed_in_the_checkout_of_a_switch_that_restarts_nothing(
    server, run_cave, killed, notifications
):
    server.release(NEW, NOTHING)

    def power_cut(argv):
        raise killed

    server.runner.git_before["checkout"] = once(power_cut)
    with pytest.raises(killed):
        run_cave("update")
    switch = server.record()["switch"]
    assert (switch["phase"], switch["snapshot"], switch["restarts"]) == ("switching", None, [])
    assert server.stack.ops == CHECKS

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.checked_out() == OLD
    assert server.record()["switch"] is None
    assert server.record()["last_result"]["outcome"] == "rolled-back"
    assert "no state was put back" in notifications()[-1]
    assert server.stack.running == OLD


def test_killed_while_looking_at_the_health_after_a_switch_that_restarts_nothing(
    server, run_cave, killed
):
    server.release(NEW, NOTHING)

    def power_cut(running):
        if server.checked_out() == NEW:
            raise killed

    server.stack.before["ps"] = once_when(power_cut, lambda: server.checked_out() == NEW)
    with pytest.raises(killed):
        run_cave("update")
    assert server.checked_out() == NEW
    assert server.record()["switch"]["phase"] == "switching"

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.checked_out() == OLD
    assert server.record()["switch"] is None


def once_when(hook, condition):
    done = []

    def run(*args):
        if not done and condition():
            done.append(True)
            hook(*args)

    return run


def test_killed_while_stopping_home_assistant(server, run_cave, killed, notifications):
    server.release(NEW, HOME_ASSISTANT)

    def power_cut(release):
        raise killed

    server.stack.after["stop"] = once(power_cut)
    with pytest.raises(killed):
        run_cave("update")
    assert server.record()["switch"]["phase"] == "before-switch"
    assert not server.stack.containers["homeassistant"].up

    result = run_cave("update", "--recover")

    assert result.code == update_command.NOT_UPDATED, result.err
    assert "Nothing was changed" in notifications()[-1]
    assert server.checked_out() == OLD
    assert server.stack.containers["homeassistant"].up
    assert NEW not in server.record()["failed"]
    assert snapshots(server) == []


def test_killed_after_the_snapshot_of_home_assistant_alone(server, run_cave, killed, state_tree):
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)
    retained = server.data / "mosquitto/retained.db"
    server.stack.after["stop"] = lambda release: retained.write_text("kept running\n")

    def power_cut(argv):
        raise killed

    server.runner.git_before["checkout"] = once(power_cut)
    with pytest.raises(killed):
        run_cave("update")
    assert server.record()["switch"]["phase"] == "switching"
    assert manifest(server)["entries"] == ["homeassistant"]
    (server.data / "homeassistant/written-during-the-switch").write_text(
        "gone after the way back\n"
    )

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    after = state_tree(server.data)
    assert after.pop("mosquitto/retained.db") == b"kept running\n"
    assert without_dashboard_and_starts(after) == without_dashboard_and_starts(before)
    assert server.checked_out() == OLD
    assert server.stack.running == OLD


def test_killed_while_the_recreated_home_assistant_starts(server, run_cave, killed):
    server.release(NEW, HOME_ASSISTANT)

    def power_cut(release):
        if release == NEW:
            raise killed

    server.stack.after["up"] = power_cut
    with pytest.raises(killed):
        run_cave("update")
    assert server.schema() == NEW  # the new release has migrated Home Assistant's state
    server.stack.after.clear()

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.schema() == OLD
    assert not (server.data / f"homeassistant/started-{NEW}").exists()
    assert server.checked_out() == OLD


def test_killed_while_putting_home_assistants_snapshot_back(
    server, run_cave, killed, monkeypatch, state_tree
):
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)
    server.stack.unhealthy.add(NEW)
    real_rename = os.rename

    def power_cut(source, target):
        real_rename(source, target)
        if str(source) == str(server.data / "homeassistant"):
            # Home Assistant's state moved away, the snapshot's not back yet
            raise killed

    monkeypatch.setattr(_update_state.os, "rename", power_cut)
    with pytest.raises(killed):
        run_cave("update", "--timeout", "10")
    monkeypatch.undo()
    assert server.record()["switch"]["phase"] == "rolling-back"

    result = run_cave("update", "--recover", "--timeout", "10")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert without_dashboard_and_starts(state_tree(server.data)) == without_dashboard_and_starts(
        before
    )
    assert (server.data / "mosquitto/passwd").read_text() == "cave:$7$hash\n"


# ------------------------------------------------------------------------------ the snapshot
def test_a_snapshot_of_some_entries_puts_back_only_those(ctx, server):
    name = _update_state.take_snapshot(ctx, "some", ["homeassistant"])
    found = manifest(server, name)
    assert found["entries"] == ["homeassistant"]
    assert "mosquitto" in found["present"]
    (server.data / "homeassistant/schema").write_text("changed\n")
    (server.data / "mosquitto/passwd").write_text("changed by a running broker\n")
    (server.data / "new-entry").write_text("made by the new release\n")

    _update_state.restore_snapshot(ctx, name)

    assert server.schema() == OLD
    assert (server.data / "mosquitto/passwd").read_text() == "changed by a running broker\n"
    assert not (server.data / "new-entry").exists()  # set aside, as before
    assert _update_state.snapshot_put_back(ctx, name)


def test_a_snapshot_without_entries_named_copies_every_entry(ctx, server):
    name = _update_state.take_snapshot(ctx, "all")
    found = manifest(server, name)
    assert found["entries"] == found["present"]
    assert {"homeassistant", "mosquitto", "zigbee2mqtt"} <= set(found["entries"])


def test_a_snapshot_written_before_work_package_47_is_put_back_as_before(ctx, server):
    """Its manifest has no ``present``: an entry it does not hold is the new release's."""
    name = _update_state.take_snapshot(ctx, "old")
    path = server.data / ".cave/ops/snapshots" / name / "snapshot.json"
    old = json.loads(path.read_text())
    del old["present"]
    path.write_text(json.dumps(old))
    (server.data / "new-entry").write_text("made by the new release\n")

    _update_state.restore_snapshot(ctx, name)

    assert not (server.data / "new-entry").exists()


# --------------------------------------------------------------- the forecast for Home Assistant
@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (NOTHING, []),
        (HOME_ASSISTANT, ["homeassistant"]),
        (BROKER, ["homeassistant", "mosquitto"]),
    ],
)
def test_the_release_file_says_what_installing_restarts(server, run_cave, files, expected):
    server.release(NEW, files)

    assert run_cave("update", "--check").code == 0

    found = release_file(server)
    assert found["latest"] == NEW
    assert found["restarts"] == expected


def test_the_forecast_is_null_when_it_cannot_be_told(server, run_cave):
    server.release(NEW, NOTHING)
    server.runner.git_fail["show"] = [(128, "fatal: bad object")]

    assert run_cave("update", "--check").code == 0

    assert release_file(server)["restarts"] is None


def test_the_forecast_agrees_with_the_install(server, run_cave):
    server.release(NEW, HOME_ASSISTANT)
    run_cave("update", "--check")
    forecast = release_file(server)["restarts"]

    run_cave("update")

    assert server.record()["last_result"]["restarted"] == forecast
    assert release_file(server)["restarts"] is None  # nothing left to install


def release_file(server):
    return json.loads((server.data / ".cave/update/status/release.json").read_text())


def test_a_healthy_stack_is_still_checked_after_a_switch_that_restarts_nothing(ctx, server):
    """The look at the health after the checkout is the same check as everywhere."""
    assert check_health(ctx).healthy


def test_the_switch_asks_for_health_every_two_seconds(server, run_cave, clock):
    """Shorter downtime: a start that takes three polls is seen healthy 6 seconds later, not 15."""
    server.release(NEW, HOME_ASSISTANT)
    server.stack.starting[NEW] = 3

    result = run_cave("update")

    assert result.code == 0, result.err
    assert clock.sleeps.count(2.0) == 3
    assert 5.0 not in clock.sleeps


def test_a_state_directory_inside_the_checkout_restarts_the_whole_stack(
    server, run_cave, monkeypatch
):
    """``./data`` of a development checkout: its mounts would read as the checkout's."""
    monkeypatch.setattr(planning, "data_in_checkout", lambda ctx: True)
    server.release(NEW, NOTHING)
    assert run_cave("update", "--check").code == 0
    assert release_file(server)["restarts"] == ["homeassistant", "mosquitto"]

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "the whole stack, because the state directory is inside the checkout" in result.out


@pytest.mark.parametrize(
    ("data", "inside"),
    [("checkout/data", True), ("checkout", True), ("state", False), ("checkout-data", False)],
)
def test_where_the_state_directory_counts_as_inside_the_checkout(tmp_path, data, inside):
    paths = SimpleNamespace(root=tmp_path / "checkout", data=tmp_path / data)
    assert planning.data_in_checkout(SimpleNamespace(paths=paths)) is inside


def test_a_whole_stack_whose_services_are_unknown_names_none_as_restarted(
    server, run_cave, monkeypatch
):
    """Not even the checkout's services could be listed: the record does not guess them."""

    def broken(*args, **kwargs):
        raise planning.Unknown("`docker compose config` failed")

    monkeypatch.setattr(planning, "configuration", broken)
    server.release(NEW, NOTHING)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert server.record()["last_result"]["outcome"] == "installed"
    assert "restarted" not in server.record()["last_result"]


def test_a_service_that_shares_state_with_a_restarted_one_restarts_too(
    server, run_cave, notifications
):
    """The broker mounting Home Assistant's state as well: it would write into what the snapshot
    of Home Assistant copies, so it stops too, and with both the whole stack restarts."""
    server.stack.shared = {"mosquitto": ("homeassistant",)}
    server.stack.start(OLD)
    server.release(NEW, HOME_ASSISTANT)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "mosquitto, because it shares state with homeassistant" in result.out
    assert manifest(server)["entries"] == manifest(server)["present"]


def test_a_release_that_adds_a_service_restarts_the_whole_stack(server, run_cave):
    server.release(NEW, {"compose.yaml": "name: cave\nservices: {}\n# service extra\n"})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "the whole stack, because the release adds extra" in result.out
