"""``cave update`` and the heating dashboard (``commands/_update_dashboard.py``).

After an install the new release's generator makes the dashboard from the applied copies; a
dashboard that comes out the same is left alone; a generator that fails changes no outcome and is
notified once; a rollback leaves the dashboard of the release it returns to; an interruption at
any point ends, after the next run or recovery, with the dashboard of the release that runs.

The fake generator (``FakeStack.generate``) writes which generator made the file and from which
applied copy; a release with its own ``tools/render_dashboard.py`` has another generator.
"""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from cave_ops.commands import _server, update
from cave_ops.commands import _update_button as button
from cave_ops.lock import Lock

from .conftest import FIRST, FIRST_GENERATOR, GENERATOR_FILE, fake_dashboard
from .test_update_button import fetched, put_request, status_file

NEW = "v2026.11.15.1"
NEWER = "v2026.11.16.1"
APPLIED = "version: 1\nrooms: []\n"
OLD_DASHBOARD = "title: Heizung\n"


def dashboard(server):
    return (server.data / "homeassistant/dashboards/heating.yaml").read_text()


def made_by(generator, applied=APPLIED):
    return fake_dashboard(generator, applied)


def stamp(server):
    path = server.data / ".cave/dashboard.json"
    return json.loads(path.read_text()) if path.exists() else None


def with_new_generator(server, tag=NEW, generator="the generator of release 2"):
    """Publish ``tag`` with a generator whose dashboard differs from the first release's."""
    server.release(tag, {GENERATOR_FILE: generator + "\n"})
    return generator


def dashboard_notifications(notifications):
    return [m for m in notifications() if m.startswith("The heating dashboard")]


def forget_stamp(server):
    """The state after an install by a version of `cave` without this step."""
    (server.data / ".cave/dashboard.json").unlink()


# ------------------------------------------------------------------------------- an install
def test_an_install_regenerates_the_dashboard_with_the_new_release_after_its_health_check(
    server, run_cave, notifications, journal
):
    generator = with_new_generator(server)
    seen = []
    server.stack.before["dashboard"] = lambda release: seen.append(
        (release, server.stack.running, server.record()["switch"], server.record()["last_result"])
    )

    result = run_cave("update")

    assert result.code == 0, result.err
    assert dashboard(server) == made_by(generator)
    assert server.stack.generated == [NEW]
    # Only once the new release ran healthy and its install was recorded.
    [(release, running, switch, last)] = seen
    assert (release, running, switch) == (NEW, NEW, None)
    assert last["outcome"] == "installed"
    assert f"The heating dashboard was regenerated with {NEW}." in result.out
    assert f"cave update: The heating dashboard was regenerated with {NEW}." in journal
    assert notifications() == [server.record()["last_result"]["message"]]
    assert stamp(server)["commit"] == server.commit_of(NEW)


def test_the_dashboard_comes_from_the_applied_copies_never_from_edits_not_applied(server, run_cave):
    generator = with_new_generator(server)
    edited = server.data / "homeassistant/cave/heating.yaml"
    edited.write_text("version: 1\nrooms:\n  - {id: office, name: Office}\n")
    applied = (server.data / "homeassistant/cave/.applied/heating.yaml").read_bytes()

    assert run_cave("update").code == 0

    assert dashboard(server) == made_by(generator, APPLIED)
    assert (server.data / "homeassistant/cave/.applied/heating.yaml").read_bytes() == applied
    assert "Office" not in dashboard(server)


def test_the_options_of_apply_reach_the_generator_where_their_applied_copies_exist(
    server, run_cave, fake_ha
):
    generator = with_new_generator(server)
    for name in ("costs", "cooling"):
        (server.data / f"homeassistant/cave/.applied/{name}.yaml").write_text("version: 1\n")
        fake_ha.components.append(f"cave_{name}")  # as "Healthy" then requires

    assert run_cave("update").code == 0

    options = ["--costs", "/config/cave/.applied/costs.yaml"]
    options += ["--cooling", "/config/cave/.applied/cooling.yaml"]
    assert dashboard(server) == fake_dashboard(generator, APPLIED, options)


def test_forced_install_of_a_failed_release_regenerates_too(server, run_cave):
    generator = with_new_generator(server)
    server.stack.fail["validate"] = 1
    assert run_cave("update").code == 1  # rejected and remembered as failed
    server.stack.fail.clear()

    assert run_cave("update", "--force").code == 0

    assert server.checked_out() == NEW
    assert dashboard(server) == made_by(generator)


def test_a_dashboard_that_comes_out_the_same_is_left_as_it_is(server, run_cave, journal):
    generator = with_new_generator(server)
    assert run_cave("update").code == 0
    file = server.data / "homeassistant/dashboards/heating.yaml"
    os.utime(file, (1_000_000_000, 1_000_000_000))
    before = file.stat()
    server.release(NEWER)  # the same generator

    result = run_cave("update")

    assert result.code == 0
    assert server.stack.generated == [NEW, NEWER]
    after = file.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert dashboard(server) == made_by(generator)
    assert f"The heating dashboard is already the one {NEWER} makes; it was left as it is." in (
        result.out
    )
    assert stamp(server)["commit"] == server.commit_of(NEWER)


def test_a_dashboard_whose_mode_the_generator_corrects_counts_as_regenerated(server, run_cave):
    """The same bytes with another mode: the generator writes the file again, and the run says it
    regenerated it, not that it left it as it was."""
    forget_stamp(server)
    assert run_cave("update", "--recover").code == 0
    file = server.data / "homeassistant/dashboards/heating.yaml"
    assert dashboard(server) == made_by(FIRST_GENERATOR)
    file.chmod(0o600)
    forget_stamp(server)

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert file.stat().st_mode & 0o777 == 0o644
    assert f"The heating dashboard was regenerated with {FIRST}." in result.out
    assert "left as it is" not in result.out


def test_a_right_dashboard_is_not_made_again(server, run_cave):
    """Up to date, and a recovery with nothing to do: the record says the dashboard is right."""
    assert run_cave("update").code == 0
    assert run_cave("update", "--recover").code == 0

    assert server.stack.generated == []
    assert dashboard(server) == OLD_DASHBOARD


@pytest.mark.parametrize("failure", ["unhealthy", "validate", "pull", "up"])
def test_an_update_that_installs_nothing_makes_no_dashboard_even_one_owed(
    server, run_cave, failure
):
    """Not repaired, a check failed, the download failed, or rolled back: the run's own end does not
    regenerate, not even a dashboard that is owed; the recovery after it does, with the release
    that runs."""
    forget_stamp(server)
    with_new_generator(server)
    if failure == "unhealthy":
        server.stack.unhealthy.update({FIRST, NEW})
    elif failure == "up":
        server.stack.fail_up.add(NEW)
    else:
        server.stack.fail[failure] = 1

    assert run_cave("update").code in (update.NOT_UPDATED, update.ROLLED_BACK)

    assert server.checked_out() == FIRST
    assert server.stack.generated == []
    assert dashboard(server) == OLD_DASHBOARD
    server.stack.unhealthy.clear()
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [FIRST]
    assert dashboard(server) == made_by(FIRST_GENERATOR)


def test_what_a_successful_generator_says_is_passed_on_and_notified_once(
    server, run_cave, journal, notifications
):
    with_new_generator(server)
    lines = [
        "render_dashboard: the cards for garage.yaml could not be made: KeyError",
        "render_dashboard: the page Extras could not be made: KeyError",
    ]
    server.stack.said = "\n".join([" Container cave-run Created", *lines, ""])

    result = run_cave("update")

    assert result.code == 0
    for line in lines:
        assert line in result.err
        assert f"cave update: {line}" in journal
    assert "Container cave-run" not in result.err
    [message] = dashboard_notifications(notifications)
    assert f"made with {NEW}" in message
    assert "what belongs to garage.yaml, Extras." in message
    assert "KeyError" not in message
    assert stamp(server)["commit"] == server.commit_of(NEW)

    (server.data / "homeassistant/dashboards/heating.yaml").write_text("edited\n")
    assert run_cave("update", "--recover").code == 0  # made again, the same part missing

    assert len(server.stack.generated) == 2
    assert len(dashboard_notifications(notifications)) == 1


MISSING = "render_dashboard: the cards for tv.yaml could not be made: KeyError\n"


@pytest.mark.parametrize(
    ("runs", "said"),
    [
        (("missing", "failed", "failed"), ["was made", "was not regenerated"]),
        (("failed", "missing", "missing"), ["was not regenerated", "was made"]),
        (("failed", "whole", "failed"), ["was not regenerated", "was not regenerated"]),
        (("missing", "whole", "missing"), ["was made", "was made"]),
    ],
)
def test_a_notification_never_hides_that_it_got_worse_or_better(
    server, run_cave, notifications, runs, said
):
    """All for one release: the notification that stands is the last run's."""
    forget_stamp(server)
    for run in runs:
        server.stack.fail.clear()
        server.stack.said = MISSING if run == "missing" else ""
        if run == "failed":
            server.stack.fail["dashboard"] = 1
        (server.data / "homeassistant/dashboards/heating.yaml").write_text("edited\n")
        assert run_cave("update", "--recover").code == 0

    shown = dashboard_notifications(notifications)
    assert len(shown) == len(said), shown
    for message, words in zip(shown, said, strict=True):
        assert message.startswith(f"The heating dashboard {words}")


def test_a_page_that_could_not_be_written_is_no_fault_of_the_release(
    server, run_cave, notifications
):
    forget_stamp(server)
    line = "render_dashboard: cannot write extras.yaml: OSError"
    server.stack.said = f"{line}\n"

    result = run_cave("update", "--recover")

    assert line in result.err
    assert dashboard_notifications(notifications) == []
    assert stamp(server)["commit"] == server.commit_of(FIRST)


def test_a_missing_part_that_reached_only_the_journal_is_notified_by_the_next_run(
    server, run_cave, fake_ha, notifications
):
    forget_stamp(server)
    server.stack.said = "render_dashboard: the cards for tv.yaml could not be made: KeyError\n"
    fake_ha.down = True
    assert run_cave("update", "--recover").code == 0
    fake_ha.down = False

    assert run_cave("update", "--recover").code == 0
    assert run_cave("update", "--recover").code == 0

    assert len(dashboard_notifications(notifications)) == 1
    assert server.stack.generated == [FIRST, FIRST]
    assert stamp(server)["commit"] == server.commit_of(FIRST)


# --------------------------------------------------------------------- a generator that fails
def test_a_generator_that_fails_leaves_the_old_dashboard_and_the_install_stands(
    server, run_cave, notifications, journal, alert_endpoint, ctx
):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    with_new_generator(server)
    server.stack.fail["dashboard"] = 1

    result = run_cave("update")

    assert result.code == 0
    assert server.checked_out() == NEW
    assert server.stack.running == NEW
    assert server.record()["last_result"]["outcome"] == "installed"
    assert dashboard(server) == OLD_DASHBOARD
    [message] = dashboard_notifications(notifications)
    assert message.startswith(f"The heating dashboard was not regenerated with {NEW} (")
    assert "render_dashboard: rooms[0]: broken in the fake" in message
    assert "the heating is not affected" in message
    assert "`sudo -u cave ./cave apply` on the server regenerates it" in message
    assert notifications()[0].startswith(f"Installed {NEW}")
    assert any(line == f"cave update: {message}" for line in journal)
    assert alert_endpoint.received == [], "the home works: a notification, not an alert"
    assert stamp(server)["commit"] == server.commit_of(FIRST)
    assert stamp(server)["notified"] == server.commit_of(NEW), "it reached Home Assistant"


def test_a_failure_is_notified_once_tried_again_and_a_later_success_says_so(
    server, run_cave, notifications, journal
):
    generator = with_new_generator(server)
    server.stack.fail["dashboard"] = 1
    assert run_cave("update").code == 0
    journal.clear()

    again = run_cave("update", "--recover")  # the recovery after the unit's run

    assert again.code == 0
    assert server.stack.generated == [NEW, NEW]
    assert len(dashboard_notifications(notifications)) == 1
    assert any(line.startswith("cave update: The heating dashboard was not") for line in journal)
    assert "No interrupted update: nothing to recover." in again.out
    server.stack.fail.clear()

    healed = run_cave("update")  # the next night: up to date

    assert healed.code == 0
    assert dashboard(server) == made_by(generator)
    assert len(dashboard_notifications(notifications)) == 1
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [NEW, NEW, NEW]


def test_a_failure_that_reached_only_the_journal_is_notified_by_the_next_run_that_fails(
    server, run_cave, fake_ha, notifications, journal
):
    """Home Assistant down (a boot's recovery before it is up): the notification reaches only the
    journal and is not counted as told; the next failure with Home Assistant up notifies, once."""
    forget_stamp(server)
    server.stack.fail["dashboard"] = 1
    fake_ha.down = True

    unheard = run_cave("update", "--recover")

    assert unheard.code == 0
    assert server.stack.generated == [FIRST]
    assert any(line.startswith("cave update: The heating dashboard was not") for line in journal)
    assert stamp(server) is None, "neither made nor told: nothing to record"
    fake_ha.down = False

    told = run_cave("update", "--recover")

    assert told.code == 0
    [message] = dashboard_notifications(notifications)
    assert message.startswith(f"The heating dashboard was not regenerated with {FIRST} (")
    assert stamp(server)["notified"] == server.commit_of(FIRST)
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [FIRST, FIRST, FIRST]
    assert len(dashboard_notifications(notifications)) == 1


def test_a_failure_at_a_run_that_installs_nothing_is_in_its_last_check_too(server, run_cave):
    """`cave status` and the Install button show the last check: it names the failure."""
    forget_stamp(server)
    server.stack.fail["dashboard"] = 1

    result = run_cave("update")  # up to date

    assert result.code == 0
    message = server.record()["last_check"]["message"]
    assert message.startswith(f"Up to date: {FIRST} is installed")
    assert f"The heating dashboard was not regenerated with {FIRST} (" in message


def test_a_generator_that_cannot_be_started_changes_no_outcome(
    server, run_cave, monkeypatch, notifications
):
    from cave_ops.commands import _update_dashboard

    with_new_generator(server)

    def broken(*args, **kwargs):
        raise OSError("no space left on device")

    monkeypatch.setattr(_update_dashboard.dashboard, "regenerate", broken)

    result = run_cave("update")

    assert result.code == 0
    assert server.record()["last_result"]["outcome"] == "installed"
    [message] = dashboard_notifications(notifications)
    assert "(OSError: no space left on device)" in message
    assert dashboard(server) == OLD_DASHBOARD


# ----------------------------------------------------------------------------- a rollback
def test_a_rollback_leaves_the_dashboard_of_the_release_it_returns_to(server, run_cave, state_tree):
    with_new_generator(server)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update").code == update.ROLLED_BACK

    assert server.checked_out() == FIRST
    assert server.stack.generated == []
    assert dashboard(server) == OLD_DASHBOARD
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == []


def test_a_rollback_puts_back_the_dashboard_of_the_snapshot(server, run_cave, state_tree):
    """Whatever the new release did to the file before it failed, the snapshot's comes back."""
    with_new_generator(server)

    def touch_and_fail(release):
        if release == NEW:
            (server.data / "homeassistant/dashboards/heating.yaml").write_text("half\n")
            server.stack.unhealthy.add(NEW)

    server.stack.after["up"] = touch_and_fail

    assert run_cave("update").code == update.ROLLED_BACK

    assert dashboard(server) == OLD_DASHBOARD
    assert server.stack.generated == []


# ------------------------------------------------------------------------ an interruption
def test_killed_after_the_install_was_recorded_the_recovery_makes_the_dashboard(
    server, run_cave, killed, notifications
):
    generator = with_new_generator(server)

    def power_cut(release):
        raise killed

    server.stack.before["dashboard"] = power_cut
    with pytest.raises(killed):
        run_cave("update")
    assert server.record()["switch"] is None
    assert server.record()["last_result"]["outcome"] == "installed"
    assert dashboard(server) == OLD_DASHBOARD
    server.stack.before.clear()
    server.stack.ops.clear()

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert dashboard(server) == made_by(generator)
    assert server.stack.ops == [], "the recovery stopped and started nothing"
    assert server.stack.running == NEW
    assert "No interrupted update: nothing to recover." in result.out
    assert dashboard_notifications(notifications) == []


def test_killed_after_the_generator_wrote_before_it_was_recorded(server, run_cave, killed):
    generator = with_new_generator(server)

    def power_cut(release):
        raise killed

    server.stack.after["dashboard"] = power_cut
    with pytest.raises(killed):
        run_cave("update")
    server.stack.after.clear()
    file = server.data / "homeassistant/dashboards/heating.yaml"
    assert file.read_text() == made_by(generator)
    os.utime(file, (1_000_000_000, 1_000_000_000))
    before = file.stat()

    assert run_cave("update", "--recover").code == 0

    assert file.stat().st_mtime_ns == before.st_mtime_ns, "the same bytes are not written again"
    assert stamp(server)["commit"] == server.commit_of(NEW)
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [NEW, NEW]


def test_killed_after_the_health_check_before_the_install_was_recorded(
    server, run_cave, killed, monkeypatch
):
    """The release was found healthy: the recovery records the install and makes the dashboard with
    the new release's generator, as the update would have."""
    from cave_ops.commands import _update_state

    generator = with_new_generator(server)
    real_prune = _update_state.prune_snapshots

    def power_cut(ctx, *args, **kwargs):  # conclude prunes right before it records the outcome
        if server.stack.running == NEW:
            raise killed
        return real_prune(ctx, *args, **kwargs)

    monkeypatch.setattr(_update_state, "prune_snapshots", power_cut)
    with pytest.raises(killed):
        run_cave("update")
    monkeypatch.undo()
    assert server.record()["switch"]["phase"] == "switching"
    server.stack.ops.clear()

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert server.record()["last_result"]["outcome"] == "installed"
    assert server.checked_out() == NEW
    assert dashboard(server) == made_by(generator)
    assert server.stack.ops == [], "the recovery stopped and started nothing"


@pytest.mark.parametrize("signal", [SystemExit(143), KeyboardInterrupt()], ids=["SIGTERM", "^C"])
def test_stopped_while_the_dashboard_is_made_the_install_stands_and_the_recovery_makes_it(
    server, run_cave, notifications, signal
):
    generator = with_new_generator(server)

    def stop(release):
        raise signal

    server.stack.before["dashboard"] = stop

    result = run_cave("update")

    assert result.code == 0
    assert server.record()["last_result"]["outcome"] == "installed"
    assert "The regeneration of the heating dashboard was interrupted" in result.err
    assert dashboard(server) == OLD_DASHBOARD
    assert dashboard_notifications(notifications) == []
    server.stack.before.clear()

    assert run_cave("update", "--recover").code == 0
    assert dashboard(server) == made_by(generator)


# -------------------------------------------------------------- owed for any other reason
def test_a_release_installed_by_a_version_without_this_step_gets_its_dashboard_at_recovery(
    server, run_cave, notifications
):
    """The first night: the update that installs this release runs the old code, then the
    unit's ExecStopPost runs this release's `--recover`."""
    forget_stamp(server)

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert dashboard(server) == made_by(FIRST_GENERATOR)
    assert server.stack.generated == [FIRST]
    assert server.stack.ops == []
    assert result.out.rstrip().endswith("No interrupted update: nothing to recover.")
    assert notifications() == []
    assert stamp(server)["commit"] == server.commit_of(FIRST)


def test_a_dashboard_changed_by_hand_or_by_a_restore_is_made_again(server, run_cave):
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == []
    (server.data / "homeassistant/dashboards/heating.yaml").write_text("from a backup\n")

    assert run_cave("update").code == 0  # up to date

    assert dashboard(server) == made_by(FIRST_GENERATOR)
    assert server.stack.generated == [FIRST]


@pytest.mark.parametrize("look", ["wall", "neon", "month", "extras"])
def test_a_wall_dashboard_changed_or_lost_is_made_again(server, run_cave, look):
    """The heating's file is right and the wall's is not: the dashboard is owed all the same."""
    wall = server.data / f"homeassistant/dashboards/{look}.yaml"
    setattr(server.stack, look, "title: Wall\n")
    wall.write_text("title: Wall\n")
    forget_stamp(server)
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [FIRST]

    for change in (lambda: wall.write_text("from a backup\n"), wall.unlink):
        server.stack.generated.clear()
        change()
        assert run_cave("update", "--recover").code == 0
        assert server.stack.generated == [FIRST]
        assert wall.read_text() == "title: Wall\n"


def test_an_update_from_a_release_without_the_floor_plans_file_makes_it(server, run_cave):
    """The record of such a release names no floor plan, and no file is there."""
    with_new_generator(server)
    file = server.data / "homeassistant/dashboards/floor_plan.yaml"
    server.stack.floor_plan = "title: Plan\n"
    assert not file.exists()

    assert run_cave("update").code == 0

    assert file.read_text() == "title: Plan\n"
    assert stamp(server)["floor_plan"] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [NEW]


def test_a_floor_plan_dashboard_changed_or_lost_is_made_again(server, run_cave):
    file = server.data / "homeassistant/dashboards/floor_plan.yaml"
    server.stack.floor_plan = "title: Plan\n"
    file.write_text(server.stack.floor_plan)
    forget_stamp(server)
    assert run_cave("update", "--recover").code == 0

    for change in (lambda: file.write_text("from a backup\n"), file.unlink):
        server.stack.generated.clear()
        change()
        assert run_cave("update", "--recover").code == 0
        assert server.stack.generated == [FIRST]
        assert file.read_text() == "title: Plan\n"


def test_a_rollback_puts_back_the_floor_plans_file_from_before(server, run_cave, state_tree):
    """Whatever the new release wrote there before it failed, the snapshot's file comes back."""
    file = server.data / "homeassistant/dashboards/floor_plan.yaml"
    file.write_text("title: Plan\n# from before\n")
    with_new_generator(server)

    def write_and_fail(release):
        if release == NEW:
            file.write_text("title: of the new release\n")
            server.stack.unhealthy.add(NEW)

    server.stack.after["up"] = write_and_fail

    assert run_cave("update").code == update.ROLLED_BACK

    assert file.read_text() == "title: Plan\n# from before\n"
    assert server.stack.generated == []


@pytest.mark.parametrize("look", ["wall", "neon", "month", "extras"])
def test_an_install_records_the_wall_dashboard_so_that_it_is_not_made_twice(server, run_cave, look):
    with_new_generator(server)
    setattr(server.stack, look, "title: Wall\n")

    assert run_cave("update").code == 0
    assert run_cave("update", "--recover").code == 0

    assert server.stack.generated == [NEW]


@pytest.mark.parametrize("file", ["wall", "neon", "floor_plan", "month", "extras"])
def test_a_run_that_writes_only_one_other_dashboard_says_it_regenerated(server, run_cave, file):
    assert run_cave("update").code == 0
    forget_stamp(server)
    assert run_cave("update", "--recover").code == 0  # the heating's file is now the generator's
    setattr(server.stack, file, "title: other\n")
    forget_stamp(server)

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert f"The heating dashboard was regenerated with {FIRST}." in result.out
    assert "left as it is" not in result.out


def test_without_an_applied_heating_yaml_nothing_is_owed(server, run_cave):
    forget_stamp(server)
    (server.data / "homeassistant/cave/.applied/heating.yaml").unlink()

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert result.out == "No interrupted update: nothing to recover.\n"
    assert server.stack.generated == []


def test_a_recovery_that_finds_an_unfinished_restore_makes_no_dashboard(server, run_cave):
    """The state may be half restored: the recovery refuses, as it does with nothing owed, and
    does not start the generator on it."""
    forget_stamp(server)
    marker = server.data / ".cave/ops/restore.json"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text('{"archive": "cave-backup-20261201T023000Z.tar.gz"}\n')

    result = run_cave("update", "--recover")

    assert result.code == update.NOT_UPDATED
    assert "a restore of cave-backup-20261201T023000Z.tar.gz was interrupted" in result.err
    assert server.stack.generated == []
    assert dashboard(server) == OLD_DASHBOARD
    assert stamp(server) is None


def test_the_record_is_in_no_snapshot_and_no_backup(server):
    """It lies in `.cave`, where the service user can write it; a rollback or a restore must not
    bring back an older one, nor its temporary file."""
    (server.data / ".cave/.dashboard.json.tmp").write_text("{}\n")

    entries = _server.state_entries(server.data)

    assert (server.data / ".cave/dashboard.json").is_file()
    assert ".cave/mqtt-credentials" in entries
    assert not [name for name in entries if "dashboard.json" in name]


def test_written_by_root_the_record_is_given_to_the_owner_of_its_directory(
    server, ctx, monkeypatch
):
    """The update runs as root, `apply` as the service user, who must be able to replace it."""
    from cave_ops import records
    from cave_ops.commands import _update_dashboard

    given = []
    monkeypatch.setattr(records.os, "geteuid", lambda: 0)
    monkeypatch.setattr(records.os, "lchown", lambda path, uid, gid: given.append(path))

    _update_dashboard.save(ctx, _update_dashboard.Stamp(commit="abc", dashboard="def"))

    assert given == [server.data / ".cave/dashboard.json"]
    assert stamp(server) == {
        "commit": "abc",
        "dashboard": "def",
        "notified": None,
        "automations": None,
        "wall": None,
        "floor_plan": None,
        "neon": None,
        "month": None,
        "extras": None,
    }


# ---------------------------------------------------------------------------------- apply
def test_after_an_apply_nothing_is_owed_so_the_recovery_at_boot_leaves_the_lock_alone(
    server, run_cave, ctx, fake_ha, clock
):
    """`apply` records what it made. Before, the boot's recovery found the dashboard owed after
    every apply and held the lock for the generator while the backup a night switched off owes
    started beside it, which gave up after two seconds and alerted."""
    forget_stamp(server)  # owed before the apply, say after a failed regeneration
    fake_ha.services["cave_heating"] = ["reload"]
    edited = server.data / "homeassistant/cave/heating.yaml"
    edited.write_text("version: 1\nrooms:\n  - {id: office, name: Office}\n")

    assert run_cave("apply").code == 0

    assert len(server.stack.generated) == 1
    assert "Office" in dashboard(server)
    made = stamp(server)
    assert made["commit"] == server.commit_of(FIRST)
    assert made["dashboard"] == hashlib.sha256(dashboard(server).encode()).hexdigest()
    with Lock(ctx.paths.lock_file, "backup"):
        result = run_cave("update", "--recover")
    assert result.code == 0
    assert result.out == "No interrupted update: nothing to recover.\n"
    assert len(server.stack.generated) == 1


def test_a_dashboard_that_apply_could_not_make_stays_owed(server, run_cave, fake_ha):
    forget_stamp(server)
    fake_ha.services["cave_heating"] = ["reload"]
    server.stack.fail["dashboard"] = 1

    assert run_cave("apply").code != 0

    assert stamp(server) is None, "nothing made, nothing recorded"
    assert dashboard(server) == OLD_DASHBOARD
    server.stack.fail.clear()
    assert run_cave("update", "--recover").code == 0
    assert len(server.stack.generated) == 2
    assert dashboard(server) == made_by(FIRST_GENERATOR)


def test_an_owed_dashboard_never_makes_the_recovery_wait_for_the_lock(
    server, run_cave, ctx, clock, notifications
):
    forget_stamp(server)
    with Lock(ctx.paths.lock_file, "backup"):
        result = run_cave("update", "--recover")

    assert result.code == 0
    assert "The heating dashboard is owed, and is left for the next run" in result.out
    assert server.stack.generated == []
    assert clock.now < 10, "it did not wait for the backup"
    assert notifications() == []


def test_the_nightly_run_without_automatic_updates_leaves_it_to_the_recovery(server, run_cave, ctx):
    forget_stamp(server)
    ctx.env["CAVE_AUTO_UPDATE"] = "0"

    assert run_cave("update", "--auto").code == 0
    assert server.stack.generated == []

    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [FIRST]


# ------------------------------------------------------------------------- the Install button
def test_an_install_from_home_assistant_regenerates_the_dashboard(server, run_cave):
    generator = with_new_generator(server)
    fetched(server)
    put_request(server)

    assert run_cave("update", "--request").code == 0

    assert dashboard(server) == made_by(generator)
    assert status_file(server, button.LAST_REQUEST_FILE)["outcome"] == "installed"


def test_an_install_from_home_assistant_whose_dashboard_failed_says_so_in_the_last_request(
    server, run_cave, notifications
):
    with_new_generator(server)
    fetched(server)
    put_request(server)
    server.stack.fail["dashboard"] = 1

    assert run_cave("update", "--request").code == 0

    last = status_file(server, button.LAST_REQUEST_FILE)
    assert last["outcome"] == "installed"
    assert last["message"].startswith(f"Installed {NEW} (was {FIRST})")
    assert f"The heating dashboard was not regenerated with {NEW} (" in last["message"]
    assert len(dashboard_notifications(notifications)) == 1
    assert dashboard(server) == OLD_DASHBOARD


def test_a_request_stopped_while_the_dashboard_is_made_is_still_installed(server, run_cave):
    with_new_generator(server)
    fetched(server)
    put_request(server)

    def stop(release):
        raise SystemExit(143)

    server.stack.before["dashboard"] = stop

    assert run_cave("update", "--request").code == 0

    assert status_file(server, button.LAST_REQUEST_FILE)["outcome"] == "installed"
