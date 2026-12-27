"""``cave update --back``: return to the release before the installed one, from the update record,
its images and a snapshot (docs/operations.md, "The installed release does not work").

The server is the fake one of ``conftest.py``, with real Git and state. ``schema`` in its state
says up to which release Home Assistant has migrated it."""

from __future__ import annotations

import json

import pytest

from cave_ops import records
from cave_ops.commands import _update_state as state
from cave_ops.commands import update

from .conftest import git, recorder_database

FIRST = "v2026.11.14.1"
MIDDLE = "v2026.11.15.1"
"""Published, and jumped over: the server never installed it."""
BAD = "v2026.11.16.1"
NEXT = "v2026.11.17.1"


@pytest.fixture
def bad(server, run_cave):
    """The server went from FIRST to BAD, which was healthy then; a thing was learnt since."""
    server.release(MIDDLE)
    server.release(BAD)
    assert run_cave("update").code == 0
    assert server.stack.running == BAD
    learnt(server).write_text("learnt with BAD\n")
    server.stack.ops.clear()
    server.stack.configured.clear()
    return server


def learnt(server):
    return server.data / "homeassistant" / "learnt"


def snapshots(server):
    return sorted(path.name for path in (server.data / ".cave/ops/snapshots").iterdir())


def nothing_left_behind(server):
    assert server.record()["switch"] is None
    assert not (server.data / ".cave/ops/discard").exists()


# --------------------------------------------------------------------- told before it is done
def test_without_a_choice_it_only_tells_what_each_choice_means(bad, run_cave, state_tree):
    before = state_tree(bad.data)
    record = bad.record()

    result = run_cave("update", "--back")

    assert result.code == 0
    assert f"{BAD} is installed; the update came from {FIRST}" in result.out
    assert "--back --state keep\n      keeps today's state" in result.out
    assert "--back --state snapshot\n      puts back the state from before" in result.out
    assert snapshots(bad)[0] in result.out
    assert "gone from the running system" in result.out
    assert "Nothing was changed." in result.out
    assert bad.stack.ops == []
    assert bad.checked_out() == BAD
    assert state_tree(bad.data) == before
    assert bad.record() == record


def test_the_same_is_told_before_it_goes_back(bad, run_cave):
    result = run_cave("update", "--back", "--state", "keep")

    told = result.out.index("puts back the state from before the update")
    assert told < result.out.index("Stopping the stack")


# ------------------------------------------------------------------------------ it goes back
def test_it_goes_back_with_todays_state(bad, run_cave, notifications):
    bad.stack.unhealthy.add(BAD)  # it does not work any more

    result = run_cave("update", "--back", "--state", "keep")

    assert result.code == 0, result.err
    assert bad.checked_out() == bad.stack.running == FIRST
    assert learnt(bad).read_text() == "learnt with BAD\n"
    assert bad.stack.names() == ["check_config", "validate", "down", "up"], (
        "the older release checked the state first; its images are here and nothing is pulled"
    )
    message = notifications()[-1]
    assert message.startswith(f"Went back from {BAD} to {FIRST}. The state was kept")
    assert f"{BAD}, {MIDDLE} are skipped" in message
    [_old, kept] = snapshots(bad)
    assert kept in message
    assert kept.endswith(f"-{BAD}-to-{FIRST}")
    nothing_left_behind(bad)


def test_it_goes_back_with_the_state_from_before_the_update(bad, run_cave, notifications):
    assert bad.schema() == BAD
    [old] = snapshots(bad)

    result = run_cave("update", "--back", "--state", "snapshot")

    assert result.code == 0, result.err
    assert bad.checked_out() == bad.stack.running == FIRST
    assert bad.schema() == FIRST, "the state is the one from before the update"
    assert not learnt(bad).exists()
    assert bad.stack.names() == ["down", "up"], "that state ran with that release"
    assert f"The state from before the update to {BAD} was put back" in notifications()[-1]
    [kept] = snapshots(bad)
    assert kept != old
    today = bad.data / ".cave/ops/snapshots" / kept / "data/homeassistant/learnt"
    assert today.read_text() == "learnt with BAD\n", "today's state is kept"
    nothing_left_behind(bad)


@pytest.mark.parametrize("choice", ["keep", "snapshot"])
def test_the_next_nights_do_not_come_back_to_it(bad, run_cave, choice):
    assert run_cave("update", "--back", "--state", choice).code == 0
    bad.stack.ops.clear()

    for _night in range(2):
        assert run_cave("update", "--auto").code == 0
    assert bad.stack.ops == [], "neither the bad release nor one it had jumped over"
    assert bad.stack.running == FIRST

    bad.release(NEXT)
    assert run_cave("update", "--auto").code == 0
    assert bad.stack.running == NEXT


def test_a_stack_stopped_on_purpose_is_started_by_going_back(bad, run_cave, ctx):
    assert run_cave("down").code == 0

    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert bad.stack.running == FIRST
    assert records.stopped(ctx.paths) is None


def test_missing_images_are_pulled(bad, run_cave):
    bad.stack.uninspectable.add("example/homeassistant:1")

    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert "pull" in bad.stack.names()


# --------------------------------------------------------------------------- it is refused
def refused(server, result, says):
    assert result.code == 1
    assert "Not going back" in result.err
    assert says in result.err
    assert "down" not in server.stack.names()
    assert server.checked_out() == BAD
    assert server.record()["switch"] is None
    assert server.record()["failed"] == {}


def test_without_a_recorded_release_it_is_refused(server, run_cave):
    result = run_cave("update", "--back", "--state", "keep")

    assert result.code == 1
    assert "no update is recorded that installed the release checked out here" in result.err


def test_a_second_way_back_is_refused(bad, run_cave):
    assert run_cave("update", "--back", "--state", "keep").code == 0

    result = run_cave("update", "--back", "--state", "keep")

    assert result.code == 1
    assert "no update is recorded" in result.err
    assert bad.stack.running == FIRST


def test_a_recorded_release_that_is_not_older_is_refused(bad, run_cave):
    path = bad.data / ".cave/ops/update.json"
    record = json.loads(path.read_text())
    record["previous"]["commit"] = bad.head()
    path.write_text(json.dumps(record))

    refused(bad, run_cave("update", "--back", "--state", "keep"), "is not older than the one")


@pytest.mark.parametrize("damage", ["gone", "entry gone"])
def test_without_a_whole_snapshot_only_today_s_state_is_offered(bad, run_cave, damage):
    [name] = snapshots(bad)
    snapshot = bad.data / ".cave/ops/snapshots" / name
    (snapshot / "snapshot.json").unlink() if damage == "gone" else (
        (snapshot / "data/homeassistant").rename(snapshot / "elsewhere")
    )

    asked = run_cave("update", "--back")
    assert "There is no whole snapshot" in asked.out
    assert "puts back the state" not in asked.out
    refused(bad, run_cave("update", "--back", "--state", "snapshot"), "there is no whole snapshot")

    assert run_cave("update", "--back", "--state", "keep").code == 0


@pytest.mark.parametrize("failing", ["check_config", "validate"])
def test_the_older_release_refuses_today_s_state(bad, run_cave, failing):
    bad.stack.fail[failing] = 1

    refused(bad, run_cave("update", "--back", "--state", "keep"), f"Not going back to {FIRST}")

    bad.stack.fail.clear()
    assert run_cave("update", "--back", "--state", "snapshot").code == 0


def test_images_that_are_gone_and_cannot_be_pulled_refuse_it(bad, run_cave):
    bad.stack.uninspectable.add("example/homeassistant:1")
    bad.stack.fail["pull"] = 1

    refused(bad, run_cave("update", "--back", "--state", "keep"), "pulling its images failed")


def test_docker_that_does_not_answer_refuses_it(bad, run_cave):
    bad.stack.docker_down = True

    refused(bad, run_cave("update", "--back", "--state", "keep"), "what runs cannot be found out")


@pytest.mark.parametrize("args", [["--state", "keep"], ["--back", "--force"], ["--back", "--auto"]])
def test_options_that_do_not_go_together_change_nothing(bad, run_cave, args):
    try:
        code = run_cave("update", *args).code
    except SystemExit as stop:
        code = stop.code

    assert code != 0
    assert bad.stack.ops == []


# --------------------------------------------------------------------------------- it fails
@pytest.mark.parametrize("choice", ["keep", "snapshot"])
def test_when_the_older_release_does_not_work_either_everything_is_put_back(
    bad, run_cave, state_tree, choice, notifications
):
    bad.stack.unhealthy.add(FIRST)
    before = {k: v for k, v in state_tree(bad.data).items() if "started-" not in k}

    result = run_cave("update", "--back", "--state", choice)

    assert result.code == 2
    assert bad.checked_out() == bad.stack.running == BAD
    assert {k: v for k, v in state_tree(bad.data).items() if "started-" not in k} == before
    assert f"Going back to {FIRST} failed" in notifications()[-1]
    assert f"{BAD} runs again, with the state it had." in notifications()[-1]
    assert bad.record()["failed"] == {}
    assert bad.record()["previous"]["release"] == FIRST, "it can be tried again"
    nothing_left_behind(bad)
    # Only a snapshot that still holds the state from before may be offered again.
    assert ("There is no whole snapshot" in run_cave("update", "--back").out) == (
        choice == "snapshot"
    )


def test_from_one_that_is_not_healthy_to_one_that_is_not_either(bad, run_cave, notifications):
    bad.stack.unhealthy.update({FIRST, BAD})

    assert run_cave("update", "--back", "--state", "keep").code == 2

    assert bad.stack.running == BAD
    assert f"{BAD} runs again as it did, not healthy" in notifications()[-1]
    assert bad.record()["failed"] == {}
    nothing_left_behind(bad)


@pytest.mark.parametrize("choice", ["keep", "snapshot"])
@pytest.mark.parametrize("moment", ["down", "checkout", "up"])
def test_a_way_back_cut_off_ends_at_the_installed_release(
    bad, run_cave, killed, state_tree, moment, choice
):
    before = {k: v for k, v in state_tree(bad.data).items() if "started-" not in k}

    def die(what):
        raise killed

    if moment == "checkout":
        bad.runner.git_before["checkout"] = die
    else:
        bad.stack.before[moment] = die
    with pytest.raises(killed):
        run_cave("update", "--back", "--state", choice)
    bad.stack.before.clear()
    bad.runner.git_before.clear()

    assert run_cave("update", "--recover").code in (1, 2)

    assert bad.checked_out() == bad.stack.running == BAD
    assert {k: v for k, v in state_tree(bad.data).items() if "started-" not in k} == before
    assert bad.record()["failed"] == {}
    nothing_left_behind(bad)


def test_a_snapshot_cut_off_while_it_was_put_back_is_not_offered_again(
    bad, run_cave, killed, monkeypatch, state_tree
):
    before = {k: v for k, v in state_tree(bad.data).items() if "started-" not in k}
    real, renames = state.os.rename, []

    def cut(source, target):
        if ".cave/ops/discard" in str(target) or "/snapshots/" in str(source):
            renames.append(source)
            if len(renames) == 4:
                raise killed
        real(source, target)

    monkeypatch.setattr(state.os, "rename", cut)
    with pytest.raises(killed):
        run_cave("update", "--back", "--state", "snapshot")
    monkeypatch.undo()

    assert run_cave("update", "--recover").code == 2

    assert {k: v for k, v in state_tree(bad.data).items() if "started-" not in k} == before
    [kept] = snapshots(bad)
    assert "until-back" in kept, "both were used up; what the way back replaced is kept"
    assert "There is no whole snapshot" in run_cave("update", "--back").out
    nothing_left_behind(bad)


def test_a_record_that_names_no_snapshot_never_reaches_the_disk(bad, run_cave):
    path = bad.data / ".cave/ops/update.json"
    record = json.loads(path.read_text())
    commit = bad.head()
    record["switch"] = {
        "phase": "switching",
        "from_commit": commit,
        "from_label": BAD,
        "to_release": FIRST,
        "to_commit": commit,
        "back": True,
        "put_back": "../../homeassistant",
    }
    path.write_text(json.dumps(record))

    result = run_cave("update", "--recover")

    assert "switch.put_back is not the name of a snapshot" in result.err
    assert (bad.data / "homeassistant").is_dir()


# --------------------------------------------------------------------- the recorder's database
@pytest.fixture
def recorded(server, run_cave):
    """As ``bad``, with a real recorder's database, whose schema BAD raised."""
    recorder_database(server.data, 52)
    server.stack.recorder.update({FIRST: 52, BAD: 53})
    server.release(BAD)
    assert run_cave("update").code == 0
    server.stack.ops.clear()
    return server


def test_a_database_the_older_release_does_not_read_is_not_kept(recorded, run_cave):
    """It would start, look healthy and record nothing."""
    result = run_cave("update", "--back", "--state", "keep")

    refused(recorded, result, "the database has the schema 53")
    assert "`sudo ./cave update --back --state snapshot` goes back" in result.err
    assert not (recorded.data / ".cave/ops/recorder").exists()

    assert run_cave("update", "--back", "--state", "snapshot").code == 0
    assert recorded.stack.running == FIRST
    assert recorded.stack.recording


def test_without_a_snapshot_the_advice_is_a_backup(recorded, run_cave):
    [name] = snapshots(recorded)
    (recorded.data / ".cave/ops/snapshots" / name / "snapshot.json").unlink()

    result = run_cave("update", "--back", "--state", "keep")

    refused(recorded, result, "`sudo ./cave restore` puts back a backup")


def test_a_database_with_the_same_schema_is_kept(recorded, run_cave):
    recorded.stack.recorder[FIRST] = 53

    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert recorded.stack.running == FIRST
    assert recorded.stack.recording
    assert ("recorder_schema", FIRST) in recorded.stack.ops


def test_the_fake_older_release_records_nothing_in_a_newer_database(recorded):
    recorded.stack.start(FIRST)
    assert not recorded.stack.recording


@pytest.mark.parametrize("why", ["release", "database"])
def test_when_the_schema_cannot_be_found_out_nothing_changes(recorded, run_cave, monkeypatch, why):
    if why == "release":
        recorded.stack.fail["recorder_schema"] = 1
    else:

        def refuse(*args):
            raise update._databases.NotCopied("home-assistant_v2.db was in use")

        monkeypatch.setattr(update._databases, "schema_version", refuse)

    refused(
        recorded,
        run_cave("update", "--back", "--state", "keep"),
        "Whether its Home Assistant reads the database as it is now could not be found out",
    )


def test_a_damaged_database_is_told_and_holds_nothing(bad, run_cave, notifications):
    """The fake's database is no database: no release reads it."""
    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert "the database cannot be read" in notifications()[-1]


# ------------------------------------------------------------------------ a withdrawn release
def test_the_snapshot_is_found_when_the_release_was_withdrawn(bad, run_cave):
    git("tag", "--delete", BAD, cwd=bad.root)

    assert run_cave("update", "--back", "--state", "snapshot").code == 0

    assert bad.stack.running == bad.schema() == FIRST


def test_a_snapshot_from_before_its_commits_were_recorded_is_found_by_its_name(bad, run_cave):
    [name] = snapshots(bad)
    path = bad.data / ".cave/ops/snapshots" / name / "snapshot.json"
    manifest = json.loads(path.read_text())
    del manifest["commits"]
    path.write_text(json.dumps(manifest))

    assert run_cave("update", "--back", "--state", "snapshot").code == 0


def test_a_snapshot_of_other_commits_is_not_offered(bad, run_cave):
    [name] = snapshots(bad)
    path = bad.data / ".cave/ops/snapshots" / name / "snapshot.json"
    manifest = json.loads(path.read_text())
    manifest["commits"].reverse()
    path.write_text(json.dumps(manifest))

    assert "There is no whole snapshot" in run_cave("update", "--back").out
