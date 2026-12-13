"""``pull.pull``: the stack's images, tried again after a failure that may pass (issue #170)."""

from __future__ import annotations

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


def test_an_image_the_registry_does_not_have_is_not_tried_again(ctx, fake_runner, clock):
    missing = (
        "Error response from daemon: manifest for eclipse-mosquitto:9.9.9 not found: "
        "manifest unknown: manifest unknown\n"
    )
    fake_runner.on(PULL, sequence=[(1, "", missing), (0, "", "")])

    result = pull(ctx, "the images", budget=3600.0)

    assert not result.ok
    assert len(pulls(fake_runner)) == 1
    assert clock.sleeps == []
    assert "Not trying again: the registry does not have an image it names" in ctx.err.getvalue()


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
