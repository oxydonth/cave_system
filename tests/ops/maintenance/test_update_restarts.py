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

import dataclasses
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from cave_ops.commands import _server, _update_state
from cave_ops.commands import _update_plan as planning
from cave_ops.commands import update as update_command
from cave_ops.paths import Paths

from .conftest import FIRST, SEPARATE_MOUNTS, git, image_line

OLD = FIRST
NEW = "v2026.11.15.1"
MIDDLE = "v2026.11.14.2"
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
    assert manifest(server)["copied"] == ["homeassistant"]
    assert "mosquitto" in manifest(server)["entries"]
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


def test_going_back_restarts_everything_and_puts_back_what_the_snapshot_holds(server, run_cave):
    """The snapshot of an update that restarted Home Assistant alone holds its state alone."""
    server.release(NEW, HOME_ASSISTANT)
    assert run_cave("update").code == 0
    ids = container_ids(server)
    broker = server.data / "mosquitto" / "data" / "since-the-update"
    broker.parent.mkdir(parents=True, exist_ok=True)
    broker.write_text("kept\n")
    learnt = server.data / "homeassistant" / "since-the-update"
    learnt.write_text("gone\n")

    result = run_cave("update", "--back", "--state", "snapshot")

    assert result.code == 0, result.err
    assert "puts back the state of homeassistant from before the update" in result.out
    assert server.stack.running == server.checked_out() == OLD
    assert server.schema() == OLD
    assert not learnt.exists()
    assert broker.read_text() == "kept\n"
    now = container_ids(server)
    assert all(now[service] != ids[service] for service in ("mosquitto", "homeassistant"))


def test_the_snapshot_of_an_earlier_update_is_not_offered_for_going_back(server, run_cave):
    """The last update restarted nothing and took none; the newest here is the one before's."""
    server.release(NEW, HOME_ASSISTANT)
    assert run_cave("update").code == 0
    server.release("v2026.11.16.1", NOTHING)
    assert run_cave("update").code == 0
    assert snapshots(server) == [SNAPSHOT]

    result = run_cave("update", "--back", "--state", "snapshot")

    assert result.code == 1
    assert "There is no whole snapshot of the state from before the update to" in result.out
    assert server.checked_out() == "v2026.11.16.1"
    assert snapshots(server) == [SNAPSHOT]


def test_a_release_that_may_repair_the_stack_restarts_all_of_it(server, run_cave):
    """What does not run well is not known, so also for one that changes nothing a service runs."""
    ids = container_ids(server)
    server.release(NEW, NOTHING)
    server.stack.unhealthy.add(OLD)

    assert run_cave("update").code == 0

    now = container_ids(server)
    assert all(now[service] != ids[service] for service in ("mosquitto", "homeassistant"))


def test_a_change_to_the_broker_restarts_the_whole_stack(server, run_cave, notifications):
    """Home Assistant depends on the broker, so both restart: the whole stack, as before."""
    server.release(NEW, BROKER)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert compose_calls(server, "up") == [("up", "--detach", "--force-recreate")]
    assert manifest(server)["copied"] == manifest(server)["entries"]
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
    assert server.stack.ops == CHECKS, "nothing was stopped for it"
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
    assert server.stack.ops == CHECKS, "nothing was stopped for it"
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
    assert manifest(server)["copied"] == ["homeassistant"]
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
    passwd = (server.data / "mosquitto/passwd").read_text()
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
    assert (server.data / "mosquitto/passwd").read_text() == passwd


# ------------------------------------------------------------------------------ the snapshot
def test_a_snapshot_of_some_entries_puts_back_only_those(ctx, server):
    name = _update_state.take_snapshot(ctx, "some", ["homeassistant"])
    found = manifest(server, name)
    assert found["copied"] == ["homeassistant"]
    assert "mosquitto" in found["entries"]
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
    assert found["copied"] == found["entries"]
    assert {"homeassistant", "mosquitto", "zigbee2mqtt"} <= set(found["entries"])


def test_a_snapshot_written_before_work_package_47_is_put_back_as_before(ctx, server):
    """Its manifest has no ``copied``: it copied all its ``entries``, and an entry it does not
    hold is the new release's."""
    name = _update_state.take_snapshot(ctx, "old")
    path = server.data / ".cave/ops/snapshots" / name / "snapshot.json"
    old = json.loads(path.read_text())
    del old["copied"]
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


def test_a_switch_that_restarts_nothing_looks_at_the_health_after_the_checkout(server, run_cave):
    """Nothing restarts, and still the stack is looked at once the release is checked out: Home
    Assistant reading a changed file it does not mount would show there."""
    server.release(NEW, NOTHING)
    looked = []

    def look(running):
        # Which release is checked out, and whether the switch is still in flight.
        record = server.data / ".cave/ops/update.json"
        switching = record.is_file() and server.record()["switch"] is not None
        looked.append((server.checked_out(), switching))

    server.stack.before["ps"] = look

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == CHECKS
    assert (NEW, True) in looked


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
    assert manifest(server)["copied"] == manifest(server)["entries"]


def test_a_release_that_adds_a_service_restarts_the_whole_stack(server, run_cave):
    server.release(NEW, {"compose.yaml": "name: cave\nservices: {}\n# service extra\n"})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "the whole stack, because the release adds extra" in result.out


# ------------------------------------------------------- where the state is (review finding 1)
def spell_state_directory(server, written):
    """``.env`` names the state directory as ``written``, and Compose writes it so; the
    containers are made from that definition."""
    env = server.root / ".env"
    env.write_text(env.read_text().replace(f"CAVE_DATA={server.data}\n", f"CAVE_DATA={written}\n"))
    server.stack.data_spelling = written
    server.stack.start(OLD)


@pytest.mark.parametrize(
    "spelling", ["{data}/", "{parent}//{name}", "{parent}/./{name}"], ids=["slash", "two", "dot"]
)
def test_a_state_directory_written_otherwise_is_still_put_back(
    server, run_cave, notifications, state_tree, spelling
):
    """``CAVE_DATA=/var/lib/cave/`` makes Compose write ``/var/lib/cave//homeassistant``: still
    Home Assistant's state entry, which its snapshot copies and the way back puts back."""
    written = spelling.format(data=server.data, parent=server.data.parent, name=server.data.name)
    spell_state_directory(server, written)
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)
    server.stack.unhealthy.add(NEW)

    result = run_cave("update", "--timeout", "10")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert compose_calls(server, "stop") == [("stop", "homeassistant")]
    assert f"Putting back the snapshot {SNAPSHOT}" in result.out
    assert server.schema() == OLD
    assert not (server.data / f"homeassistant/started-{NEW}").exists()
    assert without_dashboard_and_starts(state_tree(server.data)) == without_dashboard_and_starts(
        before
    )
    assert f"with the state from before the update (snapshot {SNAPSHOT})" in notifications()[-1]


def test_a_mount_outside_the_checkout_and_the_state_restarts_the_whole_stack(
    server, run_cave, tmp_path
):
    """A writable mount of a host path, or a state directory spelled in a way no normalisation
    finds: a snapshot of Home Assistant's entries would not account for it. (Read-only, as
    ``/run/dbus`` of compose.bluetooth.yaml, it would not count: below.)"""
    elsewhere = {"type": "bind", "source": str(tmp_path / "dbus"), "target": "/run/dbus"}
    server.release(NEW, with_compose(f"# volume homeassistant {json.dumps(elsewhere)}"))

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert f"homeassistant mounts {tmp_path / 'dbus'}, which is neither in the checkout" in (
        result.out
    )


def test_a_mount_of_the_state_directory_that_is_no_state_entry_restarts_the_whole_stack(
    server, run_cave
):
    absent = {"type": "bind", "source": f"{server.data}/absent", "target": "/absent"}
    server.release(NEW, with_compose(f"# volume homeassistant {json.dumps(absent)}"))

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "homeassistant mounts CAVE_DATA/absent, which is neither in the checkout" in result.out


def test_a_mount_of_the_updates_own_directories_restarts_home_assistant_alone(server, run_cave):
    """The release file's directory is one of the commands' records, in no snapshot: Home
    Assistant mounts it (compose.yaml), and it is restarted alone all the same."""
    status = {"type": "bind", "source": f"{server.data}/.cave/update/status", "target": "/status"}
    server.release(NEW, with_compose(f"# volume homeassistant {json.dumps(status)}"))

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("stop", OLD), ("up", NEW)]


def test_a_partial_switch_whose_state_entries_are_gone_changes_nothing(
    server, run_cave, monkeypatch, notifications
):
    """A snapshot that copies nothing is never taken: it would be taken for one that holds Home
    Assistant's state."""
    monkeypatch.setattr(
        planning,
        "plan",
        lambda *args: planning.Plan(
            ("homeassistant", "mosquitto"), ("homeassistant",), {}, ("gone",)
        ),
    )
    server.release(NEW, HOME_ASSISTANT)

    result = run_cave("update")

    assert result.code == update_command.NOT_UPDATED, result.err
    assert "the snapshot of the state failed" in notifications()[-1]
    assert server.checked_out() == OLD
    assert snapshots(server) == []
    assert server.stack.containers["homeassistant"].up


def test_a_snapshot_that_holds_nothing_is_never_said_to_be_put_back(
    server, run_cave, killed, notifications
):
    server.release(NEW, HOME_ASSISTANT)

    def power_cut(argv):
        raise killed

    server.runner.git_before["checkout"] = once(power_cut)
    with pytest.raises(killed):
        run_cave("update")
    # As the code before the fix left it: a manifest that copied none of the entries.
    folder = server.data / ".cave/ops/snapshots" / SNAPSHOT
    emptied = manifest(server)
    emptied["copied"] = []
    (folder / "snapshot.json").write_text(json.dumps(emptied))
    (folder / "data/homeassistant").rename(server.data.parent / "moved-away")

    result = run_cave("update", "--recover")

    assert result.code == update_command.BROKEN, result.err
    assert f"the snapshot {SNAPSHOT} holds none of the state entries" in notifications()[-1]
    assert "with the state from before the update" not in notifications()[-1]
    assert server.checked_out() == OLD
    assert server.stack.running == OLD


def test_a_snapshot_that_copied_nothing_counts_as_not_put_back(ctx, server):
    name = _update_state.take_snapshot(ctx, "some", ["homeassistant"])
    path = server.data / ".cave/ops/snapshots" / name / "snapshot.json"
    found = json.loads(path.read_text())
    found["copied"] = []
    path.write_text(json.dumps(found))

    assert not _update_state.snapshot_put_back(ctx, name)
    assert _update_state.holds_nothing(ctx, name)


# ------------------------------------------------------- every source of doubt (review finding 2)
def whole_stack(server, result, reason):
    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)], result.out
    assert f"the whole stack, because {reason}" in result.out


def test_a_difference_outside_the_services_restarts_the_whole_stack(server, run_cave):
    server.release(NEW, {"compose.yaml": "name: cave\nservices: {}\n# top networks extra\n"})

    whole_stack(server, run_cave("update"), "the release changes the stack's networks")


@pytest.mark.parametrize("recursive", [False, True], ids=["entries", "links"])
def test_a_failing_git_ls_tree_restarts_the_whole_stack(server, run_cave, recursive):
    """Git fails while the switch is planned (after the checks; the release file's forecast has
    been written before)."""

    def refuse(release):
        server.runner.git_refuse.append(
            (
                lambda argv: argv[1] == "ls-tree" and ("-r" in argv) is recursive,
                128,
                "fatal: broken",
            )
        )

    server.stack.after["validate"] = refuse
    server.release(NEW, HOME_ASSISTANT)

    result = run_cave("update")

    whole_stack(server, result, "what the release changes could not be found out: `git ls-tree")
    assert not server.runner.git_refuse  # used


def test_an_image_that_cannot_be_inspected_restarts_the_whole_stack(server, run_cave):
    server.stack.uninspectable.add("example/homeassistant:1")
    server.release(NEW, NOTHING)

    whole_stack(
        server,
        run_cave("update"),
        "what the release changes could not be found out: the image example/homeassistant:1 "
        "could not be inspected",
    )


def test_a_release_that_removes_a_service_restarts_the_whole_stack(server, run_cave):
    server.release(MIDDLE, {"compose.yaml": "name: cave\nservices: {}\n# service extra\n"})
    assert run_cave("update").code == 0
    server.stack.ops.clear()
    server.release(NEW, {"compose.yaml": "name: cave\nservices: {}\n"})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", MIDDLE), ("up", NEW)]
    assert "the whole stack, because the release removes extra" in result.out


def test_a_container_without_compose_s_hash_label_restarts_the_whole_stack(server, run_cave):
    server.stack.containers["homeassistant"].config_hash = None
    server.release(NEW, NOTHING)

    whole_stack(
        server,
        run_cave("update"),
        "what the release changes could not be found out: the container of homeassistant has no "
        "label com.docker.compose.config-hash",
    )


def test_a_stopped_container_restarts_the_whole_stack(server, run_cave):
    """Stopped after the look at the stack before the update, while the release is pulled."""

    def stop_the_broker(release):
        server.stack.containers["mosquitto"].up = False

    server.stack.before["pull"] = stop_the_broker
    server.release(NEW, NOTHING)

    whole_stack(
        server,
        run_cave("update"),
        "what the release changes could not be found out: the container of mosquitto does not run",
    )


# ----------------------------------------------------- what the comparison does not follow (5)
def with_compose(*lines):
    return {"compose.yaml": "name: cave\nservices: {}\n" + "".join(f"{line}\n" for line in lines)}


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ("# top configs app", "the stack uses top-level configs"),
        ("# top secrets key", "the stack uses top-level secrets"),
        ('# set homeassistant network_mode "service:mosquitto"', "homeassistant has network_mode"),
        ('# set homeassistant ipc "container:other"', "homeassistant has ipc container:other"),
        ('# set homeassistant volumes_from ["mosquitto"]', "homeassistant uses volumes_from"),
    ],
)
def test_what_the_comparison_does_not_follow_restarts_the_whole_stack(
    server, run_cave, line, reason
):
    server.release(NEW, with_compose(line))

    whole_stack(server, run_cave("update"), reason)


def test_a_named_volume_of_two_services_restarts_the_whole_stack(server, run_cave):
    """Both mount it before and after; the release changes Home Assistant alone."""
    shared = json.dumps({"type": "volume", "source": "shared", "target": "/shared"})
    lines = (f"# volume homeassistant {shared}", f"# volume mosquitto {shared}")
    server.release(MIDDLE, with_compose(*lines))
    assert run_cave("update").code == 0
    server.stack.ops.clear()
    server.release(NEW, {**with_compose(*lines), **HOME_ASSISTANT})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", MIDDLE), ("up", NEW)]
    assert "homeassistant, mosquitto share the named volume shared" in result.out


def test_a_changed_project_name_restarts_the_whole_stack(server, run_cave):
    server.release(NEW, {"compose.yaml": "name: other\nservices: {}\n"})

    whole_stack(server, run_cave("update"), "the release changes the project's name")


def test_a_symbolic_link_a_service_reads_through_restarts_the_whole_stack(server, run_cave):
    """Home Assistant mounts ``linked``, a link to ``docs`` in Git: the release changes only what
    the link points to, which Git's entry for the link does not show."""
    server.stack.mounts["homeassistant"] = (*SEPARATE_MOUNTS["homeassistant"], "linked")
    server.stack.start(OLD)
    (server.origin / "docs").mkdir()
    (server.origin / "docs/target.yaml").write_text("one: 1\n")
    (server.origin / "linked").symlink_to("docs")
    server.release(MIDDLE)
    assert run_cave("update").code == 0
    server.stack.ops.clear()
    server.release(NEW, {"docs/target.yaml": "one: 2\n"})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", MIDDLE), ("up", NEW)]
    assert "linked is a symbolic link or submodule in Git" in result.out


# ------------------------------------------------------------------ the forecast's limit (4)
def test_the_forecast_lets_the_release_checks_time_limit_end_the_check(
    server, run_cave, monkeypatch
):
    """The check's alarm (``_CheckTooLong``) arriving while the forecast runs ends the check, as
    anywhere else in it: the forecast does not take it for a forecast that cannot be told."""

    def alarm(*args, **kwargs):
        raise update_command._CheckTooLong

    monkeypatch.setattr(planning, "configuration", alarm)
    server.release(NEW, HOME_ASSISTANT)

    result = run_cave("update", "--check")

    assert result.code == update_command.CHECK_FAILED, result.out
    assert f"ended itself after {update_command.CHECK_LIMIT} s" in result.err


# ------------------------------------------------- a way back cut off before it stopped (6)
def cut_off_before_the_way_back_stops(server, run_cave, killed, half_written):
    """A switch that restarts nothing: its checkout fails (after writing ``half_written`` files,
    as a checkout cut off half-way does), and the way back is killed before it stops anything."""

    def half(argv):
        for name, text in half_written.items():
            (server.root / name).write_text(text)

    def power_cut(release):
        raise killed

    server.runner.git_before["checkout"] = once(half)
    server.runner.git_fail["checkout"] = [(1, "error: unable to write file")]
    server.stack.before["down"] = once(power_cut)
    server.release(NEW, NOTHING)
    with pytest.raises(killed):
        run_cave("update")
    switch = server.record()["switch"]
    assert (switch["phase"], switch["restarts"], switch["snapshot"]) == ("rolling-back", [], None)
    server.stack.ops.clear()


def test_a_way_back_of_a_switch_that_restarted_nothing_is_recorded_without_a_stop(
    server, run_cave, killed, notifications
):
    cut_off_before_the_way_back_stops(server, run_cave, killed, {})

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.stack.ops == []
    assert "Nothing was stopped" in notifications()[-1]
    assert server.record()["switch"] is None


def test_a_way_back_whose_checkout_is_not_clean_runs_again(server, run_cave, killed, notifications):
    cut_off_before_the_way_back_stops(server, run_cave, killed, {"RELEASE": NEW + "\n"})
    assert server.head() == server.commit_of(OLD)

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert server.stack.ops == [("down", NEW), ("up", OLD)]  # RELEASE says NEW until checked out
    assert server.checked_out() == OLD
    assert "Nothing was stopped" not in notifications()[-1]
    assert run_git_status(server) == ""


def run_git_status(server):
    return git("status", "--porcelain", "--untracked-files=no", cwd=server.root)


# --------------------------------------------------------------- the whole stack on request (7)
@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("all", "CAVE_UPDATE_RESTART=all in .env"),
        ("some", "CAVE_UPDATE_RESTART=some in .env, which is not `all` but not empty either"),
    ],
)
def test_the_env_file_can_ask_for_the_whole_stack(server, run_cave, ctx, value, reason):
    ctx.env["CAVE_UPDATE_RESTART"] = value
    server.release(NEW, NOTHING)
    assert run_cave("update", "--check").code == 0
    assert release_file(server)["restarts"] == ["homeassistant", "mosquitto"]

    result = run_cave("update")

    whole_stack(server, result, reason)
    assert server.record()["last_result"]["restarted"] == ["homeassistant", "mosquitto"]
    assert manifest(server)["copied"] == manifest(server)["entries"]


def test_an_empty_restart_key_restarts_only_what_changes(server, run_cave, ctx):
    ctx.env["CAVE_UPDATE_RESTART"] = ""
    server.release(NEW, NOTHING)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == CHECKS


# ------------------------------------------- a snapshot read by the code before this (finding 3)
def restore_before_work_package_47(ctx, name):
    """``restore_snapshot`` and ``snapshot_put_back`` as releases before work package 47 have
    them (``_update_state.py`` at v2026.12.10.8), word for word but the docstrings: what a
    server running such a release does with a snapshot this release took."""
    source = _update_state.snapshots_dir(ctx) / name
    entries = json.loads((source / "snapshot.json").read_text(encoding="utf-8"))["entries"]
    discard = _server.ops_dir(ctx) / "discard"
    discard.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = ctx.paths.data

    def set_aside(entry):
        target = discard / entry
        _server.remove(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.rename(data / entry, target)

    for entry in entries:
        saved = source / "data" / entry
        if not os.path.lexists(saved):
            continue  # already put back
        if os.path.lexists(data / entry):
            set_aside(entry)
        (data / entry).parent.mkdir(parents=True, exist_ok=True)
        os.rename(saved, data / entry)
    for entry in _server.state_entries(data):
        if entry not in entries:
            set_aside(entry)
    _server.sync()
    return not any(os.path.lexists(source / "data" / entry) for entry in entries)


def test_a_release_before_this_one_puts_back_a_snapshot_of_some_services_as_this_one_does(
    ctx, server
):
    """A later release without this package, cut off in a switch of its own, would finish the
    way back with its own code: it must not set aside the state of the services that kept
    running, the broker's and the MQTT credentials among them."""
    stamp = (server.data / ".cave/mqtt-credentials").read_text()
    name = _update_state.take_snapshot(ctx, "some", ["homeassistant"])
    (server.data / "homeassistant/schema").write_text("changed\n")
    (server.data / "mosquitto/passwd").write_text("changed by a running broker\n")
    (server.data / "new-entry").write_text("made by the new release\n")

    assert restore_before_work_package_47(ctx, name)

    assert server.schema() == OLD
    assert (server.data / "mosquitto/passwd").read_text() == "changed by a running broker\n"
    assert (server.data / ".cave/mqtt-credentials").read_text() == stamp
    assert (server.data / "zigbee2mqtt/database.db").is_file()
    assert not (server.data / "new-entry").exists()


# ------------------------------------------------------------------ a service without state
def test_a_service_to_restart_that_mounts_no_state_restarts_the_whole_stack(server, run_cave):
    """A snapshot of no entry would hold nothing; the whole stack's holds everything."""
    server.stack.stateless = {"homeassistant"}
    server.stack.start(OLD)
    server.release(NEW, HOME_ASSISTANT)

    whole_stack(
        server, run_cave("update"), "homeassistant mount no state entry a snapshot could hold"
    )


# ---------------------------------------------- the remaining fall-back rules (issue #129, 1, 2)
def test_a_second_container_of_a_service_restarts_the_whole_stack(server, run_cave):
    """Home Assistant scaled up by hand: which container's image and hash are the service's is
    not known, so the update does not guess, though the release changes nothing it runs."""
    first = server.stack.containers["homeassistant"]
    server.stack.extra.append(
        ("homeassistant", dataclasses.replace(first, id="cave-homeassistant-second"))
    )
    server.release(NEW, NOTHING)

    whole_stack(
        server,
        run_cave("update"),
        "what the release changes could not be found out: homeassistant has 2 containers, not one",
    )
    assert container_ids(server)["homeassistant"] != first.id
    assert not server.stack.extra  # `down` removed it


@pytest.mark.parametrize("running", [True, False], ids=["scaled", "left-behind"])
def test_one_container_of_a_service_is_never_picked_out_of_two(running):
    found = {"running": True, "image": "sha256:" + "a" * 64, "hash": "abc"}
    other = {**found, "running": running}

    for containers in ([found, other], [other, found]):
        with pytest.raises(planning.Unknown, match="homeassistant has 2 containers, not one"):
            planning._container("homeassistant", containers)
    with pytest.raises(planning.Unknown, match="homeassistant has 0 containers, not one"):
        planning._container("homeassistant", [])
    assert planning._container("homeassistant", [found]) is found


def test_a_service_that_compose_s_hash_does_not_name_restarts_the_whole_stack(server, run_cave):
    """Whether its container was made from the checkout's definition cannot be told."""
    server.stack.unhashed.add("homeassistant")
    server.release(NEW, NOTHING)

    whole_stack(
        server,
        run_cave("update"),
        "what the release changes could not be found out: `docker compose config --hash` names "
        "no homeassistant",
    )


# ---------------------------------------------- a state directory through a link (issue #129, 3)
def link_state_directory(server, ctx, tmp_path, env_names):
    """A link to the state directory; ``.env`` names the link (so do the commands) and Compose
    writes the directory (``env_names == "link"``, as Compose may resolve it), or the other way
    round. The containers are made from that definition."""
    link = tmp_path / "state-link"
    link.symlink_to(server.data, target_is_directory=True)
    in_env, by_compose = (link, server.data) if env_names == "link" else (server.data, link)
    env = server.root / ".env"
    env.write_text(env.read_text().replace(f"CAVE_DATA={server.data}\n", f"CAVE_DATA={in_env}\n"))
    ctx.env["CAVE_DATA"] = str(in_env)
    ctx.paths = Paths(root=ctx.paths.root, data=in_env)
    server.stack.data_spelling = str(by_compose)
    server.stack.start(OLD)


@pytest.mark.parametrize("env_names", ["link", "directory"])
def test_a_state_directory_through_a_link_gets_a_snapshot_of_home_assistant_alone(
    server, ctx, run_cave, state_tree, tmp_path, env_names
):
    link_state_directory(server, ctx, tmp_path, env_names)
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert compose_calls(server, "stop") == [("stop", "homeassistant")]
    assert manifest(server)["copied"] == ["homeassistant"]
    copied = state_tree(server.data / ".cave/ops/snapshots" / SNAPSHOT / "data")
    assert copied == {
        name: data for name, data in before.items() if name.startswith("homeassistant/")
    }


@pytest.mark.parametrize("env_names", ["link", "directory"])
def test_a_state_directory_through_a_link_is_put_back(
    server, ctx, run_cave, notifications, state_tree, tmp_path, env_names
):
    link_state_directory(server, ctx, tmp_path, env_names)
    before = state_tree(server.data)
    server.release(NEW, HOME_ASSISTANT)
    server.stack.unhealthy.add(NEW)

    result = run_cave("update", "--timeout", "10")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert compose_calls(server, "stop") == [("stop", "homeassistant")]
    assert server.schema() == OLD
    assert not (server.data / f"homeassistant/started-{NEW}").exists()
    assert without_dashboard_and_starts(state_tree(server.data)) == without_dashboard_and_starts(
        before
    )
    assert f"with the state from before the update (snapshot {SNAPSHOT})" in notifications()[-1]


# ---------------------------------------------- a read-only mount from outside (issue #129, 4)
def bind(source, read_only):
    """A line of the fake ``compose.yaml`` that bind-mounts ``source`` into Home Assistant;
    ``read_only`` ``None`` leaves the key out."""
    volume = {"type": "bind", "source": str(source), "target": "/run/dbus"}
    if read_only is not None:
        volume["read_only"] = read_only
    return f"# volume homeassistant {json.dumps(volume)}"


def test_a_read_only_mount_from_outside_lets_home_assistant_restart_alone(
    server, run_cave, notifications, tmp_path
):
    """``/run/dbus:/run/dbus:ro`` of compose.bluetooth.yaml: no snapshot holds the host's D-Bus,
    of Home Assistant or of the whole stack, and Home Assistant cannot write into it."""
    dbus = tmp_path / "run/dbus"
    dbus.mkdir(parents=True)
    server.release(MIDDLE, with_compose(bind(dbus, True)))
    assert run_cave("update").code == 0
    ids = container_ids(server)
    server.stack.ops.clear()
    server.release(NEW, {**with_compose(bind(dbus, True)), **HOME_ASSISTANT})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("stop", MIDDLE), ("up", NEW)]
    assert container_ids(server)["mosquitto"] == ids["mosquitto"]
    assert manifest(server, f"0002-{MIDDLE}-to-{NEW}")["copied"] == ["homeassistant"]
    assert notifications()[-1].startswith(
        f"Installed {NEW} (was {MIDDLE}); the stack is healthy. Only homeassistant restarted"
    )


@pytest.mark.parametrize("read_only", [False, None], ids=["writable", "unsaid"])
def test_a_writable_mount_from_outside_restarts_the_whole_stack(
    server, run_cave, tmp_path, read_only
):
    dbus = tmp_path / "run/dbus"
    server.release(NEW, {**with_compose(bind(dbus, read_only)), **HOME_ASSISTANT})

    whole_stack(
        server,
        run_cave("update"),
        f"homeassistant mounts {dbus}, which is neither in the checkout nor a state entry",
    )


def test_a_read_only_mount_of_the_state_directory_counts_as_state(server, run_cave):
    """Read-only or not, a path of the state directory is a state entry the snapshot has to
    hold, or one it would not account for."""
    server.release(NEW, {**with_compose(bind(f"{server.data}/absent", True)), **HOME_ASSISTANT})

    whole_stack(
        server,
        run_cave("update"),
        "homeassistant mounts CAVE_DATA/absent, which is neither in the checkout nor a state entry",
    )


def test_a_read_only_mount_of_another_service_s_state_restarts_both(server, run_cave):
    server.release(NEW, {**with_compose(bind(f"{server.data}/mosquitto", True)), **HOME_ASSISTANT})

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.ops == [*CHECKS, ("down", OLD), ("up", NEW)]
    assert "mosquitto, because it shares state with homeassistant" in result.out


def test_a_read_only_mount_that_holds_the_checkout_and_the_state_restarts_the_whole_stack(
    server, run_cave, tmp_path
):
    server.release(NEW, {**with_compose(bind(tmp_path, True)), **HOME_ASSISTANT})

    whole_stack(
        server,
        run_cave("update"),
        f"homeassistant mounts {tmp_path}, which is neither in the checkout nor a state entry",
    )


def place(tmp_path, where):
    """A checkout, a state directory, a host path apart from both, links to each, and the
    source named by ``where``."""
    root, data, host = tmp_path / "opt/cave", tmp_path / "var/lib/cave", tmp_path / "run/dbus"
    for directory in (root / "homeassistant", data / "homeassistant", host):
        directory.mkdir(parents=True)
    links = tmp_path / "links"
    links.mkdir()
    for name, target in (("checkout", root / "homeassistant"), ("state", data), ("host", host)):
        (links / name).symlink_to(target, target_is_directory=True)
    sources = {
        "host": host,
        "host through a link": links / "host",
        "host, not there yet": tmp_path / "run/other",
        "the checkout's parent": root.parent,
        "the state's parent": data.parent,
        "the root": Path("/"),
        "the state": data,
        "in the state": data / "homeassistant",
        "the checkout": root,
        "in the checkout": root / "homeassistant",
        "a link into the checkout": links / "checkout",
        "a link to the state": links / "state",
        "in the state through a link": links / "state/homeassistant",
    }
    return root, data, str(sources[where])


@pytest.mark.parametrize(
    ("where", "apart"),
    [
        ("host", True),
        ("host through a link", True),
        ("host, not there yet", True),
        ("the checkout's parent", False),
        ("the state's parent", False),
        ("the root", False),
        ("the state", False),
        ("in the state", False),
        ("the checkout", False),
        ("in the checkout", False),
        ("a link into the checkout", False),
        ("a link to the state", False),
        ("in the state through a link", False),
    ],
)
def test_which_read_only_mounts_count_as_from_outside(tmp_path, where, apart):
    root, data, source = place(tmp_path, where)
    volume = {"type": "bind", "source": source, "target": "/mounted", "read_only": True}

    assert planning.read_only_from_outside(volume, data, root) is apart
    assert not planning.read_only_from_outside({**volume, "read_only": False}, data, root)
    assert not planning.read_only_from_outside({**volume, "type": "volume"}, data, root)
    loose = planning.unaccounted({"volumes": [volume]}, data, ["homeassistant"], root)
    state = ("the state", "in the state", "a link to the state", "in the state through a link")
    if apart or where in state:
        # From outside; or the state entries it mounts, as before (all of them for the state
        # directory itself, which then shares state with every other service).
        assert loose == []
    else:
        assert loose, where


def test_a_mount_of_the_checkout_written_as_such_is_never_from_outside(tmp_path):
    root, data, _ = place(tmp_path, "host")
    volume = {"type": "bind", "source": planning.CHECKOUT + "/x", "read_only": True}

    assert not planning.read_only_from_outside(volume, data, root)


# ---------------------------------------- the forecast while a switch is in flight (issue #129, 5)
def test_no_forecast_is_made_while_a_switch_is_in_flight(server, run_cave, killed, monkeypatch):
    """The checkout may be half the new release's then: the release file says nothing of what
    installing restarts (``null``) until the switch is finished, and the forecast is not made."""
    real = planning.forecast
    in_flight = []

    def recorded(ctx, installed, release):
        record = server.data / ".cave/ops/update.json"
        in_flight.append(record.is_file() and server.record()["switch"] is not None)
        return real(ctx, installed, release)

    monkeypatch.setattr(planning, "forecast", recorded)
    server.release(NEW, HOME_ASSISTANT)

    def power_cut(release):
        if release == NEW:
            raise killed

    server.stack.after["up"] = power_cut
    with pytest.raises(killed):
        run_cave("update")
    assert server.checked_out() == NEW  # half switched
    assert server.record()["switch"]["phase"] == "switching"
    assert release_file(server)["restarts"] is None
    server.stack.after.clear()
    written = []
    server.stack.before["down"] = once(lambda release: written.append(release_file(server)))

    result = run_cave("update", "--recover")

    assert result.code == update_command.ROLLED_BACK, result.err
    assert written[0]["run"]["kind"] == "recover"
    assert written[0]["restarts"] is None
    assert in_flight == [False]  # the first run's, before its switch
