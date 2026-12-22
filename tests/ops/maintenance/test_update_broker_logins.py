"""Every run of ``cave update`` as root completes the broker's logins before it looks at a
release, and ``cave restore`` of a backup from before them ends with every login (concept
sections 4.2 and 4.4). A run as the service user creates nothing.
"""

from __future__ import annotations

import pytest

from cave_ops import lock, logins
from cave_ops.commands import update
from cave_ops.envfile import load_env
from cave_ops.mosquitto import accepts, password_line

from .test_backup import archives, backups  # noqa: F401  (backups is a fixture)

NEW = "v2026.11.15.1"
NEW_PASSWORDS = ("CAVE_MQTT_Z2M_PASSWORD", "CAVE_MQTT_WMBUS_PASSWORD", "CAVE_MQTT_HEALTH_PASSWORD")


def _before_the_logins(server, ctx):
    """The server as the release before the logins left it: one login of its own."""
    env_file = server.root / ".env"
    env_file.write_text(
        f"CAVE_DATA={server.data}\nCAVE_AUTO_UPDATE=1\nCAVE_MQTT_USER=home\n"
        "CAVE_MQTT_PASSWORD=the-homes-old-password\n"
    )
    env_file.chmod(0o600)
    passwd = server.data / "mosquitto/passwd"
    passwd.write_text(password_line("home", "the-homes-old-password"))
    ctx.env.update(load_env(env_file))
    return passwd


def _has_every_login(server):
    env = load_env(server.root / ".env")
    text = (server.data / "mosquitto/passwd").read_text()
    assert [line.partition(":")[0] for line in text.splitlines()] == [
        "home",
        "zigbee2mqtt",
        "wmbusmeters",
        "healthcheck",
    ]
    assert env["CAVE_MQTT_PASSWORD"] == "the-homes-old-password"
    assert all(accepts(text, user, password) for user, password in logins.resolve(env))
    stamp = (server.data / ".cave/mqtt-credentials").read_text().strip()
    assert stamp == logins.stamp_of(logins.resolve(env))


@pytest.fixture
def as_root(monkeypatch):
    monkeypatch.setattr(update, "runs_as_root", lambda: True)


@pytest.mark.parametrize(
    "argv",
    [
        ("update",),
        ("update", "--auto"),
        ("update", "--check"),
        ("update", "--recover"),
    ],
    ids=["by hand", "timer", "release check", "recovery"],
)
def test_a_run_as_root_with_nothing_to_install_creates_the_logins(
    server, ctx, run_cave, as_root, argv
):
    _before_the_logins(server, ctx)

    result = run_cave(*argv)

    assert result.code == 0, result.err
    assert server.stack.ops == []
    _has_every_login(server)
    for name in NEW_PASSWORDS:
        assert load_env(server.root / ".env")[name] not in result.out + result.err


def test_a_run_with_automatic_updates_off_creates_them_too(server, ctx, run_cave, as_root):
    _before_the_logins(server, ctx)
    ctx.env["CAVE_AUTO_UPDATE"] = "0"

    assert run_cave("update", "--auto").code == 0

    _has_every_login(server)


def test_a_run_as_the_service_user_creates_nothing(server, ctx, run_cave, state_tree):
    _before_the_logins(server, ctx)
    before = state_tree(server.data), (server.root / ".env").read_text()

    assert run_cave("update").code == 0

    assert (state_tree(server.data), (server.root / ".env").read_text()) == before


def test_the_logins_survive_an_update_and_every_run_after_it(
    server, ctx, run_cave, as_root, state_tree
):
    _before_the_logins(server, ctx)
    server.release(NEW)

    assert run_cave("update").code == 0

    assert server.stack.running == NEW
    _has_every_login(server)

    def files():
        return (server.root / ".env").read_bytes(), (server.data / "mosquitto/passwd").read_bytes()

    settled = files()
    assert run_cave("update").code == 0
    assert run_cave("update", "--auto").code == 0
    assert files() == settled


def test_a_login_that_cannot_be_completed_is_a_warning_and_the_update_goes_on(
    server, ctx, run_cave, as_root, monkeypatch
):
    _before_the_logins(server, ctx)
    server.release(NEW)

    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(logins, "replace_file", refuse)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.running == NEW
    assert "The broker's logins were not completed" in result.err


def test_a_restore_of_a_backup_from_before_the_logins_ends_with_every_login(
    server,
    ctx,
    run_cave,
    backups,  # noqa: F811
):
    _before_the_logins(server, ctx)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    (server.data / "mosquitto/passwd").write_text("")  # the state to restore over

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    _has_every_login(server)


@pytest.mark.parametrize(
    "argv",
    [("update",), ("update", "--check"), ("update", "--recover")],
    ids=["by hand", "release check", "recovery"],
)
def test_the_logins_are_completed_while_update_holds_the_lock(
    server, ctx, run_cave, as_root, monkeypatch, argv
):
    """Work package 62: no other command runs beside it (PR #216, deviation 5)."""
    _before_the_logins(server, ctx)
    real = logins.ensure
    holders = []

    def ensure(paths, env):
        holders.append(lock.held_by(paths.lock_file))
        return real(paths, env)

    monkeypatch.setattr(logins, "ensure", ensure)

    assert run_cave(*argv).code == 0

    assert holders
    assert holders[0] is not None
    assert holders[0].startswith("`cave update` (pid ")
    _has_every_login(server)
    # Released again: the run itself, and the release check under its own name, took it after.
    assert lock.held_by(ctx.paths.lock_file) is None


def test_while_another_command_holds_the_lock_the_logins_are_left_for_the_next_run(
    server, ctx, run_cave, as_root
):
    _before_the_logins(server, ctx)
    env_before = (server.root / ".env").read_text()
    backup = lock.Lock(ctx.paths.lock_file, "backup")
    backup.acquire()
    try:
        result = run_cave("update", "--check")
    finally:
        backup.release()

    assert "The broker's logins were not checked: `cave backup`" in result.out
    assert "The next run of update does it." in result.out
    assert (server.root / ".env").read_text() == env_before

    assert run_cave("update", "--check").code == 0
    _has_every_login(server)


def test_an_other_login_name_for_home_assistant_is_warned_of_and_the_update_goes_on(
    server, ctx, run_cave, as_root, notifications
):
    _before_the_logins(server, ctx)  # CAVE_MQTT_USER=home, not the login the access list names
    server.release(NEW)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.running == NEW
    assert "CAVE_MQTT_USER is home" in result.err
    assert any("CAVE_MQTT_USER is home" in message for message in notifications())
    env = load_env(server.root / ".env")
    shown = result.out + result.err + "".join(notifications())
    assert not any(value in shown for name, value in env.items() if name.endswith("_PASSWORD"))


def test_the_login_the_access_list_names_is_not_warned_of(
    server, ctx, run_cave, as_root, notifications
):
    server.release(NEW)

    assert run_cave("update").code == 0

    assert not any("CAVE_MQTT_USER" in message for message in notifications())


def test_a_run_as_the_service_user_does_not_warn_of_the_login(server, ctx, run_cave, notifications):
    _before_the_logins(server, ctx)

    assert run_cave("update").code == 0

    assert not any("CAVE_MQTT_USER" in message for message in notifications())
