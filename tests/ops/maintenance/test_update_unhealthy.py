"""``cave update`` over an installed release that is not healthy (docs/operations.md, "The
installed release does not work"): a newer one may repair it, with the same checks, snapshot and
way back; when it does not, the server ends where it was and does not try the same every night. And
the two levels of health: a part the heating does not need is told and decides nothing, unless it
was in order before.

The server is the fake one of ``conftest.py``, with real Git and state."""

from __future__ import annotations

import argparse

import pytest

from cave_ops import records
from cave_ops.commands import _update_state as state
from cave_ops.commands import update

from .test_update_button import put_request

OLD = "v2026.11.14.1"
NEW = "v2026.11.15.1"
NEWER = "v2026.11.16.1"
NEWEST = "v2026.11.17.1"
GARAGE = ("cave_garage", "applied_file_invalid")
COSTS = ("cave_costs", "applied_file_invalid")
REFUSED = "refused its applied file"


def optional_file(server, name="garage"):
    (server.data / f"homeassistant/cave/.applied/{name}.yaml").write_text("applied: true\n")
    server.stack.ha.entries[f"cave_{name}"] = ["loaded"]


def refuses(server, release, *issues):
    """``release``, whenever it starts (and now, when it runs), refuses these files."""
    server.stack.refusing[release] = set(issues)
    if server.stack.running == release:
        server.stack.ha.issues = set(issues)


def failed(server):
    return server.record()["failed"]


# ----------------------------------------------------------------------------- it is repaired
@pytest.mark.parametrize("how", ["--auto", "by hand", "--request"])
def test_a_newer_release_is_installed_over_one_that_is_not_healthy(
    server, run_cave, notifications, how
):
    server.release(NEW)
    server.stack.unhealthy.add(OLD)
    if how == "--request":
        assert run_cave("update", "--check").code == 0
        put_request(server)

    result = run_cave("update", *([] if how == "by hand" else [how]))

    assert result.code == 0, result.err
    assert server.checked_out() == server.stack.running == NEW
    assert f"Installed {NEW} over {OLD}, which was not healthy" in notifications()[-1]
    # The whole stack restarts, with a snapshot of the whole state, also for a release that
    # changes nothing a service runs.
    assert server.stack.names()[-2:] == ["down", "up"]
    assert server.record()["previous"]["release"] == OLD
    [snapshot] = (server.data / ".cave/ops/snapshots").iterdir()
    assert (snapshot / "data/homeassistant/schema").read_text().strip() == OLD


def test_a_stack_that_nobody_stopped_is_started_by_a_newer_release(server, run_cave):
    server.release(NEW)
    server.stack.running = None

    assert run_cave("update", "--auto").code == 0

    assert server.stack.running == NEW


def test_a_repair_is_one_also_when_a_part_the_heating_does_not_need_is_not_in_order(
    server, run_cave, notifications
):
    """While the heating was down nobody could say whether that part was in order: it is told and
    does not undo the repair."""
    server.release(NEW)
    optional_file(server)
    server.stack.unhealthy.add(OLD)
    refuses(server, NEW, GARAGE)

    assert run_cave("update", "--auto").code == 0

    assert server.stack.running == NEW
    assert f"Installed {NEW} over {OLD}, which was not healthy" in notifications()[-1]
    assert f"the heating does not need it: cave_garage {REFUSED}" in notifications()[-1]


def test_the_checks_of_the_new_release_come_first_as_always(server, run_cave):
    server.release(NEW)
    server.stack.unhealthy.add(OLD)
    server.stack.fail["check_config"] = 1

    assert run_cave("update", "--auto").code == 1

    assert "down" not in server.stack.names()
    assert server.stack.running == OLD


def test_a_home_assistant_that_is_only_starting_is_no_repair(server, run_cave, notifications):
    server.release(NEW)
    server.stack.start(OLD)
    server.stack._polls_left = 5

    assert run_cave("update", "--auto").code == 0

    assert notifications()[-1].startswith(f"Installed {NEW} (was {OLD}); the stack is healthy.")


# --------------------------------------------------------------- the new one is no healthier
def test_without_a_repair_the_stack_ends_as_it_was_and_the_release_is_not_tried_every_night(
    server, run_cave, notifications, state_tree, ctx, alert_endpoint
):
    ctx.env["CAVE_ALERT_URL"] = alert_endpoint.url
    server.release(NEW)
    server.release(NEWER)
    server.stack.unhealthy.update({OLD, NEWER})
    before = state_tree(server.data)

    result = run_cave("update", "--auto")

    assert result.code == 2
    assert server.checked_out() == server.stack.running == OLD
    after = state_tree(server.data)
    assert {name: after.get(name) for name in before if "started-" not in name} == {
        name: text for name, text in before.items() if "started-" not in name
    }
    message = notifications()[-1]
    assert f"The release before it, {OLD}, was not healthy either and runs again" in message
    assert server.record()["switch"] is None
    assert failed(server)[NEWER]["over"] == "unhealthy"
    assert [title.split(": ", 1)[1] for title in alert_endpoint.titles()] == [
        "an update did not repair the stack"
    ]

    # The following nights: neither it nor the release before it, which was never tried.
    server.stack.ops.clear()
    for _night in range(3):
        again = run_cave("update", "--auto")
        assert again.code == 0, again.err
        assert f"{NEWER} failed on" in again.out
    assert server.stack.ops == []

    # A newer one is tried.
    server.release(NEWEST)
    assert run_cave("update", "--auto").code == 0
    assert server.stack.running == NEWEST


def test_once_the_stack_is_healthy_again_the_release_gets_one_more_try(server, run_cave):
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    assert run_cave("update", "--auto").code == 2
    server.stack.unhealthy.discard(OLD)  # repaired by hand; NEW is really broken

    assert run_cave("update", "--auto").code == 2
    assert "over" not in failed(server)[NEW], "a failure over a healthy release counts"
    server.stack.ops.clear()
    assert run_cave("update", "--auto").code == 0

    assert server.stack.ops == []
    assert server.stack.running == OLD


def test_a_repair_that_is_killed_ends_as_it_was(server, run_cave, killed, notifications):
    server.release(NEW)
    server.stack.unhealthy.add(OLD)

    def die(release):
        if release == NEW:
            raise killed

    server.stack.before["up"] = die
    with pytest.raises(killed):
        run_cave("update", "--auto")
    server.stack.before.clear()

    assert run_cave("update", "--recover").code == 2

    assert server.checked_out() == server.stack.running == OLD
    assert "was not healthy either and runs again" in notifications()[-1]
    assert server.record()["switch"] is None
    assert failed(server)[NEW]["over"] == "unhealthy"


def test_when_the_release_from_before_does_not_start_again_a_newer_one_still_may(server, run_cave):
    server.release(NEW)
    server.stack.unhealthy.update({OLD, NEW})
    server.stack.fail_up.add(OLD)

    result = run_cave("update", "--auto")
    assert result.code == 3
    assert "NOTHING IS RUNNING" in result.err
    assert "The way back is tried again" in result.err

    # The boot and every night try it again, and neither tries NEW again.
    assert run_cave("update", "--recover").code == 3
    server.stack.ops.clear()
    assert run_cave("update", "--auto").code == 3
    assert ("check_config", NEW) not in server.stack.ops
    assert server.record()["switch"]["to_release"] == NEW
    assert server.record()["last_result"]["outcome"] == "broken"

    server.release(NEWER)
    assert run_cave("update", "--auto").code == 0
    assert server.stack.running == NEWER
    assert server.record()["switch"] is None


def test_a_repair_that_cannot_stop_the_stack_is_not_tried_every_night(server, run_cave):
    server.release(NEW)
    server.stack.unhealthy.add(OLD)
    server.stack.fail_times["down"] = 1

    assert run_cave("update", "--auto").code == 1
    assert server.stack.running == OLD
    server.stack.ops.clear()
    assert run_cave("update", "--auto").code == 0

    assert server.stack.ops == []
    assert failed(server)[NEW]["over"] == "unhealthy"


def test_a_request_for_a_release_before_the_failed_one_is_refused(server, run_cave):
    server.release(NEW)
    server.release(NEWER)
    server.stack.unhealthy.update({OLD, NEWER})
    assert run_cave("update", "--auto").code == 2
    put_request(server, release=NEW)

    result = run_cave("update", "--request")

    assert result.code == 1
    assert "a newer release failed while the installed one was not healthy" in result.err


def test_a_request_accepted_before_the_newer_one_failed_installs_nothing(server, run_cave, ctx):
    """While it waited for the lock, the nightly run tried the newer release."""
    server.release(NEW)
    server.release(NEWER)
    server.stack.unhealthy.update({OLD, NEWER})
    assert run_cave("update", "--auto").code == 2

    run = update._Update(ctx, _arguments(), kind="request", target=NEW)

    assert run.run() == 1
    assert f"but {NEWER}, which is newer, failed while" in run.message


def _arguments():
    return argparse.Namespace(auto=False, recover=False, back=False, force=False, timeout=900.0)


# ------------------------------------------------------------------ what no release can change
@pytest.mark.parametrize("why", ["stopped on purpose", "Docker", "no applied copy"])
def test_what_a_release_cannot_change_is_left_alone(server, run_cave, ctx, why):
    server.release(NEW)
    if why == "stopped on purpose":
        assert run_cave("down").code == 0
    elif why == "Docker":
        server.stack.docker_down = True
    else:
        (server.data / "homeassistant/cave/.applied/heating.yaml").unlink()
        server.stack.start(OLD)
    server.stack.ops.clear()

    result = run_cave("update")

    assert result.code == 1
    assert "the running stack is not healthy" in result.err
    assert "A newer release cannot change that" in result.err
    assert server.stack.ops == []
    assert NEW not in failed(server)
    if why == "stopped on purpose":
        assert records.stopped(ctx.paths) is not None


# -------------------------------------------------------------------------- the two levels
def test_a_part_the_heating_does_not_need_holds_no_release_back(server, run_cave, notifications):
    server.release(NEW)
    optional_file(server)
    refuses(server, OLD, GARAGE)
    refuses(server, NEW, GARAGE)

    result = run_cave("update", "--auto")

    assert result.code == 0, result.err
    assert server.stack.running == NEW
    message = notifications()[-1]
    assert message.startswith(f"Installed {NEW} (was {OLD}); the heating runs.")
    assert f"the heating does not need it: cave_garage {REFUSED}" in message


def test_a_part_that_was_in_order_before_rolls_the_release_back(server, run_cave, notifications):
    server.release(NEW)
    optional_file(server)
    optional_file(server, "costs")
    refuses(server, OLD, COSTS)
    refuses(server, NEW, COSTS, GARAGE)
    server.stack.disagreeing.add(NEW)

    result = run_cave("update", "--auto")

    assert result.code == 2, "the previous release runs again, as healthy as before"
    assert server.stack.running == OLD
    message = notifications()[-1]
    assert f"{NEW} did not become healthy within 900 s: cave_garage {REFUSED}" in message
    assert "is running and healthy" in message
    assert f"the heating does not need it: cave_costs {REFUSED}" in message
    assert "over" not in failed(server)[NEW]


def test_the_heating_s_own_file_refused_only_by_the_new_release_rolls_back(server, run_cave):
    server.release(NEW)
    refuses(server, NEW, ("cave_heating", "applied_file_invalid"))
    server.stack.disagreeing.add(NEW)

    assert run_cave("update", "--auto").code == 2

    assert server.stack.running == OLD


def test_an_update_killed_after_its_way_back_accepts_what_was_not_in_order(
    server, run_cave, killed, monkeypatch
):
    """The way back finished and could not be recorded (a full disk): the next run records it,
    and the part that was not in order before does not make it run again."""
    server.release(NEW)
    optional_file(server)
    refuses(server, OLD, GARAGE)
    server.stack.unhealthy.add(NEW)

    real = state.save

    def full_at_the_end(ctx, record):
        if record.switch is None:
            raise OSError(28, "No space left on device")
        real(ctx, record)

    monkeypatch.setattr(state, "save", full_at_the_end)
    assert run_cave("update", "--auto").code == 2
    monkeypatch.undo()
    assert server.record()["switch"] is not None
    server.stack.ops.clear()

    assert run_cave("update", "--recover").code == 2

    assert server.stack.ops == [], "the way back ran again"
    assert server.record()["switch"] is None


def test_old_images_go_also_while_a_part_the_heating_does_not_need_is_not_in_order(
    server, run_cave
):
    server.release(NEW)
    optional_file(server)
    for release in (OLD, NEW):
        refuses(server, release, GARAGE)

    result = run_cave("update", "--auto")

    assert result.code == 0
    assert "the stack is not running and healthy" not in result.out
