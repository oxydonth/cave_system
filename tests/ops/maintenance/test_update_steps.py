"""The releases that an update must not jump over (``ops/update-steps.txt``, finding C3 of the
second architecture review): the oldest one not passed yet is installed first, alone."""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess

import pytest

from cave_ops.commands import _releases, update
from cave_ops.commands import _update_button as button
from cave_ops.commands import _update_state as state

from .conftest import FIRST, git

BETWEEN = "v2026.11.15.1"
STEP = "v2026.11.16.1"
AFTER = "v2026.11.17.1"
NEWEST = "v2026.11.18.1"
FILE = _releases.STEPS_FILE


@pytest.fixture(autouse=True)
def noon(ctx):
    """It is noon on 20 November 2026 for the server."""
    now = datetime.datetime(2026, 11, 20, 12, tzinfo=datetime.UTC).timestamp()
    ctx.wall = lambda: now


def publish(server, *tags, steps=f"{STEP} It writes what later ones need.\n"):
    """These releases; the last one is the first with the list ``steps``."""
    for tag in tags[:-1]:
        server.release(tag)
    server.release(tags[-1], {FILE: f"# A comment.\n{steps}"})


def offered(server):
    return json.loads((server.data / ".cave/update/status/release.json").read_text())


def last_request(server):
    return json.loads((server.data / ".cave/update/status/last-request.json").read_text())


def request(server, release, number=1):
    path = server.data / ".cave" / "update" / "request" / "request.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    asked = {
        "format": 1,
        "kind": "install",
        "release": release,
        "id": f"{number:032x}",
        "requested_at": "2026-11-20T12:00:00+00:00",
        "user": None,
    }
    path.write_text(json.dumps(asked))


def fetched(server):
    subprocess.run(["git", "fetch", "-q", "--tags", "origin"], cwd=server.root, check=True)


def waits(step, newest):
    """What every message about a failed step says."""
    return (
        f"{step} must not be jumped over, so it stays skipped when a newer release appears: "
        f"{newest} and every other release after it wait until {step} is installed (`sudo "
        "./cave update --force` tries it again) or a newer release names another one in its place"
    )


def failed_line(run_cave):
    [line] = [text for text in run_cave("status").out.splitlines() if text.startswith("Failed")]
    return re.sub(r" +", " ", line)


# --------------------------------------------------------------------------- the tracked list
def test_the_tracked_list_holds_releases_in_order_each_with_its_reason(repo_root):
    text = (repo_root / FILE).read_bytes().decode("ascii")
    entries = [line for line in text.splitlines() if not line.startswith("#")]

    assert entries, "the entries stay: a server may be older than any of them"
    for line in entries:
        assert re.fullmatch(r"v\S+ [A-Z].{20,}\.", line), line
    tags = [line.split(" ", 1)[0] for line in entries]
    found = [version.tag for version in _releases.steps(text)]
    assert found == tags, "a tag that is no release's, or not the oldest first"
    assert len(set(tags)) == len(tags)
    today = datetime.datetime.now(datetime.UTC).date()
    assert not any(_releases.dated_ahead(version, today) for version in _releases.steps(text))


# ------------------------------------------------------------------------------- the common case
def test_a_server_past_every_step_updates_to_the_newest_and_says_nothing_of_steps(
    server, run_cave, notifications
):
    """What every server on ``v2026.12.21.4`` or later does."""
    publish(server, AFTER, NEWEST, steps=f"{FIRST} Passed.\nv2026.11.13.1 Passed too.\n")

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.checked_out() == NEWEST
    assert "Note" not in notifications()[-1]
    assert "jumped over" not in result.out + result.err + notifications()[-1]


# ------------------------------------------------------------------------------------- the rule
def test_the_oldest_step_not_passed_is_installed_first_one_release_a_run(
    server, run_cave, notifications
):
    publish(
        server, BETWEEN, STEP, AFTER, NEWEST, steps=f"{FIRST} Passed.\n{STEP} One.\n{AFTER} Two.\n"
    )

    assert run_cave("update", "--check").code == 0
    assert offered(server)["latest"] == STEP
    first = run_cave("update", "--auto")

    assert first.code == 0, first.err
    assert server.checked_out() == STEP
    said = f"{STEP} must not be jumped over: {NEWEST} is installed only after it"
    assert said in first.out
    assert f"Installed {STEP} (was {FIRST})" in notifications()[-1]
    assert f"Note: {said}" in notifications()[-1]
    assert offered(server)["installed"] == STEP
    assert offered(server)["latest"] == AFTER

    assert run_cave("update", "--auto").code == 0
    assert server.checked_out() == AFTER
    assert run_cave("update", "--auto").code == 0
    assert server.checked_out() == NEWEST
    assert "jumped over" not in notifications()[-1]


def test_force_does_not_jump_over_a_step(server, run_cave):
    publish(server, STEP, NEWEST)

    assert run_cave("update", "--force").code == 0

    assert server.checked_out() == STEP


# ----------------------------------------------------------------------------- a step that failed
def test_a_failed_step_is_not_repeated_and_nothing_after_it_is_installed(
    server, run_cave, notifications
):
    publish(server, STEP, NEWEST)
    server.stack.unhealthy.add(STEP)
    assert run_cave("update").code == 2
    told = notifications()[-1]
    assert told.endswith(f" Note: {waits(STEP, NEWEST)}."), told
    assert f"{NEWEST} is installed only after it" not in told
    assert f"Failed: {STEP} on" in failed_line(run_cave)
    assert failed_line(run_cave).endswith(
        "; must not be jumped over, so nothing after it is installed; "
        "`sudo ./cave update --force` tries it again"
    )
    server.stack.ops.clear()

    night = run_cave("update")

    assert night.code == 0
    assert server.stack.ops == [], "nothing was stopped again"
    assert server.checked_out() == FIRST
    assert f"{STEP} failed on" in night.out
    assert f"). {waits(STEP, NEWEST)}." in night.out
    assert "until a newer release appears" not in night.out
    assert offered(server)["latest"] == FIRST
    assert server.record()["last_check"]["message"] in night.out

    server.stack.unhealthy.discard(STEP)
    assert run_cave("update", "--force").code == 0
    assert server.checked_out() == STEP
    assert run_cave("update").code == 0
    assert server.checked_out() == NEWEST


def test_a_release_before_a_failed_step_is_still_installed(server, run_cave, notifications):
    publish(server, BETWEEN, STEP, NEWEST)
    server.stack.unhealthy.add(STEP)
    assert run_cave("update").code == 2

    assert run_cave("update").code == 0

    assert server.checked_out() == BETWEEN
    assert notifications()[-1].endswith(
        f" Note: {STEP} failed before; {BETWEEN} is the newest release before {STEP} that has not "
        f"failed; {waits(STEP, NEWEST)}."
    )


def test_the_newest_release_can_replace_a_step_that_does_not_work(server, run_cave):
    """The list is read from the newest release, not from the one that would be installed."""
    publish(server, STEP, AFTER)
    server.stack.unhealthy.add(STEP)
    assert run_cave("update").code == 2
    publish(server, NEWEST, steps=f"{AFTER} It does what {STEP} should have done.\n")

    assert run_cave("update").code == 0

    assert server.checked_out() == AFTER


def test_the_list_of_a_newest_release_that_failed_still_counts(server, run_cave, ctx):
    publish(server, STEP, AFTER, NEWEST)
    record = state.load(ctx)
    record.failed[NEWEST] = {"time": "2026-11-19 03:30 UTC", "reason": "not healthy"}
    state.save(ctx, record)

    assert run_cave("update").code == 0

    assert server.checked_out() == STEP


def test_after_a_way_back_from_a_step_nothing_jumps_over_it(server, run_cave, notifications):
    publish(server, STEP, NEWEST)
    assert run_cave("update").code == 0
    assert "Failed" not in run_cave("status").out
    before = run_cave("update", "--back")
    assert f"are then skipped. {waits(STEP, NEWEST)}.\n" in before.out
    assert "until a newer one appears" not in before.out

    assert run_cave("update", "--back", "--state", "keep").code == 0

    assert server.checked_out() == FIRST
    assert notifications()[-1].startswith(f"Went back from {STEP} to {FIRST}.")
    assert notifications()[-1].endswith(f"; {waits(STEP, NEWEST)}.")

    night = run_cave("update")

    assert night.code == 0
    assert server.checked_out() == FIRST
    assert waits(STEP, NEWEST) in night.out


def test_a_way_back_says_nothing_of_a_step_that_was_not_tried(server, run_cave, notifications):
    server.release(BETWEEN)
    assert run_cave("update").code == 0
    publish(server, STEP, NEWEST)
    fetched(server)

    before = run_cave("update", "--back")
    assert "are then skipped until a newer one appears.\n" in before.out
    assert "jumped over" not in before.out

    assert run_cave("update", "--back", "--state", "keep").code == 0
    assert "jumped over" not in notifications()[-1]
    assert run_cave("update").code == 0
    assert server.checked_out() == STEP


def test_a_way_back_from_a_release_before_a_failed_step_names_the_step(server, run_cave):
    server.release(BETWEEN)
    assert run_cave("update").code == 0
    publish(server, STEP, NEWEST)
    server.stack.unhealthy.add(STEP)
    assert run_cave("update").code == 2

    said = run_cave("update", "--back").out

    assert waits(STEP, NEWEST) in said
    assert "until a newer one appears" not in said


def test_a_failure_over_an_unhealthy_release_says_what_a_step_waits_for(
    server, run_cave, notifications
):
    publish(server, BETWEEN, STEP, NEWEST)
    server.stack.unhealthy.update({FIRST, STEP})
    server.stack.start(FIRST)
    assert run_cave("update").code == 2
    assert notifications()[-1].endswith(f" Note: {waits(STEP, NEWEST)}.")
    fetched(server)

    request(server, BETWEEN)
    assert run_cave("update", "--request").code == update.NOT_UPDATED

    assert last_request(server)["message"] == (
        "Request refused: a release that must not be jumped over failed, and the installed one is "
        "not healthy. Nothing was done."
    )
    assert server.checked_out() == FIRST


def test_an_accepted_request_names_the_release_that_failed_not_one_after_it(ctx):
    """The last look before an install, under the lock, for what changed since the request."""
    run = update._Update(ctx, argparse.Namespace())
    run.record.failed[STEP] = {"time": "", "reason": "", "over": _releases.OVER_UNHEALTHY}
    every = versions(BETWEEN, STEP, NEWEST)

    said = run.not_the_request(BETWEEN, _releases.parse_tag(FIRST), every, every[1:])

    assert f"but {STEP}, which is newer, failed" in said


def test_a_release_after_a_failed_step_that_failed_too_is_not_what_is_skipped(
    server, run_cave, ctx
):
    publish(server, STEP, NEWEST)
    record = state.load(ctx)
    for tag in (STEP, NEWEST):
        record.failed[tag] = {"time": "2026-11-19 03:30 UTC", "reason": "not healthy"}
    state.save(ctx, record)

    night = run_cave("update")

    assert night.out.count(" failed on ") == 1
    assert f"{NEWEST} failed on" not in night.out


def test_an_ordinary_failed_release_is_told_as_ever(server, run_cave, notifications):
    publish(server, BETWEEN, AFTER, steps=f"{FIRST} Passed.\n")
    server.stack.unhealthy.add(AFTER)

    assert run_cave("update").code == 2

    assert notifications()[-1].endswith(
        f"{AFTER} is skipped until a newer release appears or `sudo ./cave update --force` is run."
    )
    assert failed_line(run_cave).endswith(
        "; skipped until a newer release or `sudo ./cave update --force`"
    )


# --------------------------------------------------------------- a step that cannot be installed
def test_the_release_after_a_withdrawn_step_takes_its_place(server, run_cave):
    publish(server, BETWEEN, STEP, AFTER, NEWEST)
    git("tag", "-d", STEP, cwd=server.origin)

    assert run_cave("update").code == 0
    assert server.checked_out() == AFTER
    assert run_cave("update").code == 0
    assert server.checked_out() == NEWEST


def test_a_step_dated_ahead_holds_nothing_back(server, run_cave):
    server.release("v2099.01.01.1")
    publish(server, NEWEST, steps="v2099.01.01.1 A mistake.\n")

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.checked_out() == NEWEST
    assert "jumped over" not in result.out


# ---------------------------------------------------------------------- a list that is not right
def test_a_line_that_names_no_release_holds_nothing_back_and_the_others_count(server, run_cave):
    huge = "v2026.11.15." + "9" * 5000  # more digits than int() takes
    publish(
        server,
        STEP,
        NEWEST,
        steps=f"release {BETWEEN}\n\nv2026.13.1.1 x\n{huge} x\n{STEP} It counts.\n",
    )

    assert run_cave("update").code == 0

    assert server.checked_out() == STEP


def test_with_a_list_that_is_no_text_nothing_is_installed_and_a_release_puts_it_right(
    server, run_cave, notifications
):
    server.release(STEP)
    (server.origin / FILE).parent.mkdir(exist_ok=True)
    (server.origin / FILE).write_bytes(b"\xff\xfe\x00")
    server.release(AFTER)

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert server.checked_out() == FIRST
    assert "down" not in server.stack.names()
    assert f"Could not list the releases: {FILE} of {AFTER} is not text" in notifications()[-1]
    assert run_cave("update", "--recover").code == 0, "a recovery never depends on the list"

    publish(server, NEWEST)
    assert run_cave("update").code == 0
    assert server.checked_out() == STEP


def test_when_git_cannot_give_the_list_nothing_is_installed(server, run_cave):
    publish(server, STEP, NEWEST)
    server.runner.git_fail["cat-file"] = [(128, "fatal: loose object is corrupt")] * 9

    result = run_cave("update")

    assert result.code == update.NOT_UPDATED
    assert server.checked_out() == FIRST


# ---------------------------------------------------------------- Install in Home Assistant
def test_install_takes_the_step_and_refuses_what_comes_after_it(server, run_cave, fake_runner):
    publish(server, STEP, NEWEST)
    fetched(server)
    request(server, NEWEST)

    assert run_cave("update", "--request").code == update.NOT_UPDATED
    assert last_request(server)["message"] == (
        "Request refused: another release has to be installed before it. Nothing was done."
    )
    assert not fake_runner.matching("git", "fetch")

    request(server, STEP, number=2)
    assert run_cave("update", "--request").code == 0
    assert server.checked_out() == STEP
    assert last_request(server)["outcome"] == "installed"


def test_a_step_listed_since_the_button_was_shown_installs_nothing_and_says_why(
    server, run_cave, notifications
):
    server.release(STEP)
    server.release(AFTER)
    fetched(server)
    publish(server, NEWEST)
    request(server, AFTER)

    assert run_cave("update", "--request").code == update.NOT_UPDATED

    assert server.checked_out() == FIRST
    assert last_request(server)["outcome"] == "not-updated"
    assert (
        f"asked for {AFTER}, but {STEP} must not be jumped over and has to be installed first"
        in notifications()[-1]
    )
    assert offered(server)["latest"] == STEP


# ------------------------------------------------------------------------------ the rule alone
def versions(*names):
    return _releases.releases(names)[::-1]


@pytest.mark.parametrize(
    ("installed", "listed", "far"),
    [
        (FIRST, (), NEWEST),
        (FIRST, (FIRST,), NEWEST),
        (FIRST, (NEWEST,), NEWEST),
        (FIRST, (AFTER, STEP), STEP),
        (None, (AFTER, STEP), STEP),
        (FIRST, ("v2026.11.15.2",), STEP),
        (FIRST, ("v2026.11.19.1",), NEWEST),
        (STEP, (STEP, AFTER), AFTER),
    ],
)
def test_how_far_one_update_goes(installed, listed, far):
    at = _releases.parse_tag(installed) if installed else None
    every = versions(BETWEEN, STEP, AFTER, NEWEST)
    newer = [version for version in every if at is None or version > at]

    found = _releases.reachable(newer, at, versions(*listed))

    assert found[0].tag == far
    assert found == [version for version in newer if version <= found[0]]


def test_there_is_nothing_to_reach_when_nothing_is_newer(ctx):
    assert button.reachable(ctx, None, [], None) == []
    assert _releases.reachable([], None, versions(STEP)) == []
