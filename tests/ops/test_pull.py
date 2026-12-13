"""``pull.pull``: the stack's images, tried again after a failure that may pass (issue #170)."""

from __future__ import annotations

import pytest

from cave_ops.pull import WAITS, pull

PULL = ("docker", "compose", "pull")
RESET = "failed to copy: read tcp 10.0.2.15:40206->192.0.2.1:443: read: connection reset by peer\n"


def pulls(fake_runner):
    return fake_runner.matching(*PULL)


def test_a_pull_that_works_at_once_does_not_wait(ctx, fake_runner, clock):
    fake_runner.on(PULL)

    result = pull(ctx, "the images of v2026.11.15.1", budget=3600.0)

    assert result.ok
    assert len(pulls(fake_runner)) == 1
    assert pulls(fake_runner)[0].timeout == 3600.0
    assert clock.sleeps == []
    assert ctx.err.getvalue() == ""


def test_a_pull_that_fails_once_is_tried_again_after_a_wait(ctx, fake_runner, clock):
    fake_runner.on(PULL, sequence=[(1, "", RESET), (0, "", "")])

    result = pull(ctx, "the images of v2026.11.15.1", budget=3600.0)

    assert result.ok
    assert clock.sleeps == [10.0]
    # The second try is given what is left of the time, the wait counted.
    assert [call.timeout for call in pulls(fake_runner)] == [3600.0, 3590.0]
    logged = ctx.err.getvalue().splitlines()
    assert logged == [
        "Pulling the images of v2026.11.15.1 failed (try 1 of 3): "
        f"{RESET.strip()}. Trying again in 10 seconds."
    ]


def test_a_pull_that_always_fails_gives_up_after_three_tries_with_the_last_output(
    ctx, fake_runner, clock
):
    fake_runner.on(PULL, sequence=[(1, "", "first\n"), (1, "", "second\n"), (18, "", "third\n")])

    result = pull(ctx, "the images", budget=3600.0)

    assert not result.ok
    assert (result.returncode, result.stderr) == (18, "third\n")
    assert len(pulls(fake_runner)) == 3
    assert clock.sleeps == [10.0, 30.0]
    assert WAITS == (10.0, 30.0)
    assert ctx.err.getvalue().splitlines() == [
        "Pulling the images failed (try 1 of 3): first. Trying again in 10 seconds.",
        "Pulling the images failed (try 2 of 3): second. Trying again in 30 seconds.",
        "Pulling the images failed (try 3 of 3): third. Giving up.",
    ]


MISSING = [
    "Error response from daemon: manifest for eclipse-mosquitto:9.9.9 not found: "
    "manifest unknown: manifest unknown",
    "no matching manifest for linux/arm64/v8 in the manifest list entries",
    "Error response from daemon: pull access denied for wmbusmeters/nothere, repository does "
    "not exist or may require 'docker login': denied: requested access to the resource is denied",
    "Error response from daemon: name unknown: repository name not known to registry",
    "Error response from daemon: repository docker.io/wmbusmeters/nothere not found: does not "
    "exist or no pull access",
    'failed to resolve reference "docker.io/library/eclipse-mosquitto:9.9.9": '
    "docker.io/library/eclipse-mosquitto:9.9.9: not found",
]
PASSING = [
    RESET,
    'Error response from daemon: Get "https://registry-1.docker.io/v2/": net/http: request '
    "canceled while waiting for connection (Client.Timeout exceeded while awaiting headers)",
    'failed to resolve reference "docker.io/library/eclipse-mosquitto:2.0.23": failed to do '
    'request: Head "https://registry-1.docker.io/v2/library/eclipse-mosquitto/manifests/2.0.23": '
    "dial tcp: lookup registry-1.docker.io: no such host",
    "toomanyrequests: You have reached your unauthenticated pull rate limit.",
]


@pytest.mark.parametrize("message", MISSING)
def test_an_image_the_registry_does_not_have_is_not_tried_again(ctx, fake_runner, clock, message):
    fake_runner.on(PULL, sequence=[(1, "", f"Image x Pulling\n{message}\n"), (0, "", "")])

    result = pull(ctx, "the images", budget=3600.0)

    assert not result.ok
    assert len(pulls(fake_runner)) == 1
    assert clock.sleeps == []
    assert "Not trying again: the registry does not have an image it names" in ctx.err.getvalue()


@pytest.mark.parametrize("message", PASSING)
def test_a_failure_that_may_pass_is_tried_again(ctx, fake_runner, clock, message):
    fake_runner.on(PULL, sequence=[(1, "", f"{message}\n"), (0, "", "")])

    result = pull(ctx, "the images", budget=3600.0)

    assert result.ok
    assert len(pulls(fake_runner)) == 2
    assert clock.sleeps == [10.0]


def test_the_tries_together_stay_within_the_budget(ctx, fake_runner, clock):
    """A try that ran into its timeout used up the time: no other try starts."""

    def run_out(call):
        clock.now += call.timeout

    fake_runner.on(PULL, rc=124, err="docker: timed out after 3600 seconds\n", side_effect=run_out)

    result = pull(ctx, "the images", budget=3600.0)

    assert result.returncode == 124
    assert len(pulls(fake_runner)) == 1
    assert clock.sleeps == []
    assert "Not trying again: the time for the pull is up" in ctx.err.getvalue()


def test_a_slow_failure_leaves_the_last_try_only_what_is_left(ctx, fake_runner, clock):
    def slow(call):
        clock.now += 1000.0

    fake_runner.on(PULL, sequence=[(1, "", "a\n"), (1, "", "b\n"), (0, "", "")], side_effect=slow)

    result = pull(ctx, "the images", budget=3600.0)

    assert result.ok
    assert [call.timeout for call in pulls(fake_runner)] == [3600.0, 2590.0, 1560.0]


@pytest.mark.parametrize(("left", "tried_again"), [(21.0, True), (20.0, False), (15.0, False)])
def test_a_try_starts_only_with_more_time_left_than_the_wait_before_it(
    ctx, fake_runner, clock, left, tried_again
):
    """After the first failure ``left`` seconds of the budget remain; the wait is 10 seconds, so
    the second try needs more than 10 seconds after it."""

    def use_up(call):
        clock.now += 3600.0 - left

    fake_runner.on(PULL, sequence=[(1, "", RESET), (0, "", "")], side_effect=use_up)

    pull(ctx, "the images", budget=3600.0)

    assert len(pulls(fake_runner)) == (2 if tried_again else 1)
    assert clock.sleeps == ([10.0] if tried_again else [])
    if tried_again:
        assert pulls(fake_runner)[1].timeout == left - 10.0
    else:
        assert "Not trying again: the time for the pull is up" in ctx.err.getvalue()
