"""The broker's logins, one per client (concept section 4.2): created by ``init``, completed on a
server that has none, never changed once they are right, and never in the way of a server that
has not yet run this code. No client uses them yet; the broker's file and ``.env`` are all that
change.
"""

from __future__ import annotations

import os
import stat

import pytest

from cave_ops import logins
from cave_ops.envfile import load_env
from cave_ops.errors import CaveError
from cave_ops.mosquitto import accepts, password_line
from cave_ops.paths import Paths

NEW_PASSWORDS = ("CAVE_MQTT_Z2M_PASSWORD", "CAVE_MQTT_WMBUS_PASSWORD", "CAVE_MQTT_HEALTH_PASSWORD")


def users(text):
    return [line.partition(":")[0] for line in text.splitlines()]


def every_login_is_accepted(passwd_text, env, extra=()):
    return all(
        accepts(passwd_text, user, password) for user, password in logins.resolve(env, extra)
    )


def an_installed_server_before_the_logins(tmp_path, *, alert="https://ntfy.invalid/topic?x=1#y"):
    """What a server has after the release before the logins: one login, its stamp, an owner's
    setting in ``.env`` that must stay as it is."""
    data = tmp_path / "state"
    (data / "mosquitto").mkdir(parents=True)
    (data / ".cave").mkdir()
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"CAVE_DATA={data}\nCAVE_MQTT_USER=home\nCAVE_MQTT_PASSWORD=old-home-password\n"
        f"CAVE_ALERT_URL='{alert}'\n"
    )
    env_file.chmod(0o600)
    passwd = data / "mosquitto" / "passwd"
    passwd.write_text(password_line("home", "old-home-password"))
    passwd.chmod(0o600)
    paths = Paths(root=tmp_path, data=data)
    paths.mqtt_stamp.write_text("stamp-of-the-one-login-of-the-release-before\n")
    return paths


# ------------------------------------------------------------------------------------ init
def test_init_makes_a_login_for_every_client_with_a_password_of_its_own(run_cave, checkout):
    assert run_cave("init").code == 0

    env = load_env(checkout / ".env")
    text = (checkout / "data/mosquitto/passwd").read_text()
    assert users(text) == [env["CAVE_MQTT_USER"], "zigbee2mqtt", "wmbusmeters", "healthcheck"]
    assert every_login_is_accepted(text, env)
    passwords = [env["CAVE_MQTT_PASSWORD"], *(env[name] for name in NEW_PASSWORDS)]
    assert all(len(password) >= 24 for password in passwords)
    assert len(set(passwords)) == 4
    assert stat.S_IMODE((checkout / "data/mosquitto/passwd").stat().st_mode) == 0o600
    assert "simulator" not in text


def test_init_again_changes_nothing_and_a_missing_login_is_added_without_touching_the_rest(
    run_cave, checkout
):
    run_cave("init")
    passwd = checkout / "data/mosquitto/passwd"
    before = passwd.read_text()
    assert run_cave("init").out.startswith("Nothing to do")
    assert passwd.read_text() == before

    lines = before.splitlines(keepends=True)
    passwd.write_text("".join(line for line in lines if not line.startswith("wmbusmeters:")))
    result = run_cave("init")

    assert "Nothing to do" not in result.out
    assert users(passwd.read_text()).count("wmbusmeters") == 1
    assert accepts(
        passwd.read_text(), "wmbusmeters", load_env(checkout / ".env")["CAVE_MQTT_WMBUS_PASSWORD"]
    )
    for kept in lines:
        if not kept.startswith("wmbusmeters:"):
            assert kept in passwd.read_text()  # the other logins' lines are the same bytes


def test_a_changed_password_in_env_is_written_to_the_file(run_cave, checkout):
    run_cave("init")
    env_file = checkout / ".env"
    env = load_env(env_file)
    env_file.write_text(
        env_file.read_text().replace(env["CAVE_MQTT_Z2M_PASSWORD"], "z2m-password-changed-by-hand")
    )

    result = run_cave("init")

    assert "Nothing to do" not in result.out
    text = (checkout / "data/mosquitto/passwd").read_text()
    assert accepts(text, "zigbee2mqtt", "z2m-password-changed-by-hand")
    assert every_login_is_accepted(text, load_env(env_file))


def test_a_login_name_used_twice_is_refused_by_init(run_cave, checkout):
    run_cave("init")
    env_file = checkout / ".env"
    env_file.write_text(
        env_file.read_text().replace("CAVE_MQTT_USER=cave", "CAVE_MQTT_USER=healthcheck")
    )

    result = run_cave("init")

    assert result.code == 1
    assert "login of another client" in result.err
    assert "fixed at cave" in result.err
    assert load_env(env_file)["CAVE_MQTT_HEALTH_PASSWORD"] not in result.err + result.out


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_a_file_the_service_user_cannot_read_is_trusted_for_every_login_by_the_stamp(
    run_cave, checkout
):
    run_cave("init")
    passwd = checkout / "data/mosquitto/passwd"
    passwd.chmod(0o000)  # as after the broker's container took the file over
    try:
        assert run_cave("init").out.startswith("Nothing to do")

        env_file = checkout / ".env"
        env = load_env(env_file)
        env_file.write_text(
            env_file.read_text().replace(
                env["CAVE_MQTT_HEALTH_PASSWORD"], "another-health-password"
            )
        )
        directory = checkout / "data/mosquitto"
        directory.chmod(0o555)
        try:
            result = run_cave("init")
        finally:
            directory.chmod(0o755)
    finally:
        passwd.chmod(0o600)

    assert result.code == 1
    assert "sudo chown -R" in result.err
    assert "another-health-password" not in result.err + result.out


# ------------------------------------------------------ a server that has not run this code
def test_a_server_with_one_login_gets_the_others_and_keeps_what_it_has(tmp_path):
    paths = an_installed_server_before_the_logins(tmp_path)
    old_line = paths.mosquitto_passwd.read_text()
    env = load_env(paths.env_file)

    changes = logins.ensure(paths, env)

    assert changes
    after = load_env(paths.env_file)
    assert after["CAVE_MQTT_USER"] == "home"
    assert after["CAVE_MQTT_PASSWORD"] == "old-home-password"
    assert after["CAVE_ALERT_URL"] == "https://ntfy.invalid/topic?x=1#y"
    assert all(len(after[name]) >= 24 for name in NEW_PASSWORDS)
    assert env == {**env, **{name: after[name] for name in NEW_PASSWORDS}}
    text = paths.mosquitto_passwd.read_text()
    assert users(text) == ["home", "zigbee2mqtt", "wmbusmeters", "healthcheck"]
    assert text.startswith(old_line)  # Home Assistant's line is the same bytes: its entry holds
    assert every_login_is_accepted(text, after)
    assert stat.S_IMODE(paths.env_file.stat().st_mode) == 0o600
    assert paths.mqtt_stamp.read_text().strip() == logins.stamp_of(logins.resolve(after))


def test_ensure_again_changes_nothing(tmp_path):
    paths = an_installed_server_before_the_logins(tmp_path)
    logins.ensure(paths, load_env(paths.env_file))
    files = (paths.env_file, paths.mosquitto_passwd, paths.mqtt_stamp)
    before = [(f.read_bytes(), f.stat().st_mtime_ns) for f in files]

    assert logins.ensure(paths, load_env(paths.env_file)) == []

    assert [(f.read_bytes(), f.stat().st_mtime_ns) for f in files] == before


def test_ensure_without_an_env_file_does_nothing(tmp_path):
    paths = Paths(root=tmp_path, data=tmp_path / "state")

    assert logins.ensure(paths, {}) == []
    assert not (tmp_path / "state").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_server_whose_file_only_root_can_replace_is_told_what_to_do(tmp_path):
    paths = an_installed_server_before_the_logins(tmp_path)
    paths.mosquitto_passwd.chmod(0o000)
    paths.mosquitto_data.chmod(0o555)  # as when the broker's container owns them
    try:
        with pytest.raises(CaveError) as error:
            logins.ensure(paths, load_env(paths.env_file))
    finally:
        paths.mosquitto_data.chmod(0o755)
        paths.mosquitto_passwd.chmod(0o600)

    assert "sudo ./cave update" in str(error.value)
    assert "sudo chown -R" in str(error.value)
    assert "old-home-password" not in str(error.value)


def test_a_login_without_its_password_is_not_guessed():
    with pytest.raises(CaveError, match="CAVE_MQTT_Z2M_PASSWORD"):
        logins.resolve({"CAVE_MQTT_PASSWORD": "a", "CAVE_MQTT_WMBUS_PASSWORD": "b"})


def test_the_simulator_login_is_only_where_it_is_asked_for():
    env = {name: f"password-{name}" for name in ("CAVE_MQTT_PASSWORD", *NEW_PASSWORDS)}
    env["CAVE_MQTT_SIM_PASSWORD"] = "password-sim"

    assert [user for user, _ in logins.resolve(env)] == [
        "cave",
        "zigbee2mqtt",
        "wmbusmeters",
        "healthcheck",
    ]
    assert logins.resolve(env, logins.DEMO_LOGINS)[-1] == ("simulator", "password-sim")


# ------------------------------------------------- a link where a file should be, and the writes
@pytest.mark.parametrize("which", ["env", "passwd", "stamp"])
def test_a_link_in_place_of_a_file_is_refused_and_its_target_untouched(tmp_path, which):
    paths = an_installed_server_before_the_logins(tmp_path)
    target = tmp_path / "target"
    target.write_text("untouched\n")
    place = {
        "env": paths.env_file,
        "passwd": paths.mosquitto_passwd,
        "stamp": paths.mqtt_stamp,
    }[which]
    kept = place.read_text()
    place.unlink()
    place.symlink_to(target)

    with pytest.raises(CaveError, match="not a regular file"):
        logins.ensure(paths, {})

    assert target.read_text() == "untouched\n"
    assert place.is_symlink()
    assert kept  # the file was a real one before the link replaced it


def test_a_new_file_is_made_exclusively_and_set_up_on_its_descriptor(tmp_path, monkeypatch):
    target = tmp_path / "file"
    opened, by_name = [], []
    real_open = os.open
    monkeypatch.setattr(
        os,
        "open",
        lambda p, flags, *a, **k: (opened.append(flags), real_open(p, flags, *a, **k))[1],
    )
    for name in ("chmod", "chown", "lchown"):
        monkeypatch.setattr(os, name, lambda *a, _n=name, **k: by_name.append(_n))
    fchmods = []
    real_fchmod = os.fchmod
    monkeypatch.setattr(
        os, "fchmod", lambda fd, mode: (fchmods.append(mode), real_fchmod(fd, mode))[1]
    )

    logins.replace_file(target, tmp_path, "text\n", 0o600, keep_owner=True)

    assert target.read_text() == "text\n"
    created = [f for f in opened if f & os.O_CREAT]
    assert created
    assert all(f & os.O_EXCL and f & os.O_NOFOLLOW and f & os.O_CREAT for f in created)
    assert fchmods == [0o600]
    assert by_name == []  # nothing was set up by the temporary file's name


@pytest.mark.parametrize("directory", ["mosquitto", ".cave"])
def test_a_link_in_place_of_a_directory_on_the_way_is_refused_and_nothing_is_made_behind_it(
    tmp_path, directory
):
    paths = an_installed_server_before_the_logins(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = paths.data / directory
    for entry in link.iterdir():
        entry.unlink()
    link.rmdir()
    link.symlink_to(elsewhere)

    with pytest.raises(CaveError, match="symbolic link"):
        logins.ensure(paths, {})

    assert list(elsewhere.iterdir()) == []
    assert link.is_symlink()
