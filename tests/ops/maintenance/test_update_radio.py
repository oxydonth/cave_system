"""``cave update`` and ``cave restore`` in a home with the allocators by radio (work package 30):
both start the stack, as root on a server, and Compose would make a missing
``CAVE_DATA/wmbusmeters`` as root's, where ``apply``, run as the service user, could not write.
They make it first, as ``up`` does."""

from __future__ import annotations

import shutil
import stat

from .test_backup import archives, backups  # noqa: F401  (backups is a fixture)

NEW = "v2026.11.15.1"


def with_radio(server, ctx):
    env = server.root / ".env"
    env.write_text(env.read_text() + "COMPOSE_PROFILES=radio\n")
    ctx.env["COMPOSE_PROFILES"] = "radio"


def watch_up(server, *, remove: bool = False):
    """Whether wmbusmeters' directory was there, 0700, each time the stack was started; with
    ``remove``, it is taken away after each check, so that the next start has to make it again."""
    seen: list[bool] = []
    directory = server.data / "wmbusmeters"

    def check(_release):
        seen.append(
            (directory / "wmbusmeters.d").is_dir()
            and stat.S_IMODE(directory.stat().st_mode) == 0o700
        )
        if remove:
            shutil.rmtree(directory)

    server.stack.before["up"] = check
    return seen


def test_an_update_makes_wmbusmeters_directory_before_it_starts_the_stack(server, run_cave, ctx):
    with_radio(server, ctx)
    seen = watch_up(server)
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert seen == [True]


def test_a_restore_makes_wmbusmeters_directory_before_it_starts_the_stack(
    server,
    run_cave,
    ctx,
    backups,  # noqa: F811
):
    with_radio(server, ctx)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    seen = watch_up(server)

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert seen == [True]


def test_the_previous_release_started_again_after_a_failed_update_has_it_too(server, run_cave, ctx):
    with_radio(server, ctx)
    seen = watch_up(server, remove=True)
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    result = run_cave("update")

    assert result.code == 2, result.err
    assert server.stack.names()[-1] == "up"
    assert seen == [True, True]


def test_without_the_profile_an_update_makes_no_directory(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert not (server.data / "wmbusmeters").exists()
