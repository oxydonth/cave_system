"""``cave apply`` with allocators received by radio (work package 30, ``cave_ops.radio``):
wmbusmeters' configuration and one meter file per radiator, written into the state directory
from the integration's list of the allocators in service, with the keys readable by their owner
only and never printed; an exchange replaces the radiator's file; the service is restarted when
a file changed and it runs, and stopped when the radio block is removed. Nothing here imports
Home Assistant: the integration's answers are given by the fake runner.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from cave_ops import radio

CONTAINER = ["docker", "compose", "run"]
PROFILE_PS = ["docker", "compose", "--profile", "radio", "ps"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
COSTS = (
    "version: 1\nreference_date: '12-31'\nradio: {driver: qcaloric}\nradiators:\n"
    "  - id: desk\n    room: office\n    allocator: {serial: '10000001', from: 2025-01-01}\n"
)
KEY = "00112233445566778899AABBCCDDEEFF"  # invented
OTHER_KEY = "FFEEDDCCBBAA99887766554433221100"
RADIO_LINE = "Received by radio: 2 allocators in service, 1 with a key (driver qcaloric)."


class Integration:
    """The answers of the one-off Home Assistant containers."""

    def __init__(self, home: Path) -> None:
        self.home = home
        self.radio = True
        self.meters: list[dict[str, str | None]] = [
            {"radiator": "desk", "serial": "10000001", "key": KEY},
            {"radiator": "shelf", "serial": "10000002", "key": None},
        ]
        self.exported_after: list[bool] = []

    def answer(self, call) -> str:
        if "custom_components.cave_costs.validate" in call.args:
            valid = "cave/costs.yaml is valid: version 1, 2 radiators, 2 allocators, 0 bills.\n"
            return valid + (RADIO_LINE + "\n" if self.radio else "")
        if "custom_components.cave_costs.meters" in call.args:
            # It reads the applied copy, so that has to be stored by then.
            self.exported_after.append(self.home.applied("costs").is_file())
            driver = "qcaloric" if self.radio else None
            return json.dumps({"radio": driver, "meters": self.meters if self.radio else []})
        if "/cave/tools/render_dashboard.py" in call.args:
            self.home.dashboard.write_text("# generated\n")
        return ""


@pytest.fixture
def home(ctx, run_cave, fake_ha, write_token):
    assert run_cave("init").code == 0
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_costs"] = ["reload"]
    write_token()
    ctx.paths.heating.write_text(HEATING)
    ctx.paths.edited("costs").write_text(COSTS)
    return ctx.paths


@pytest.fixture
def integration(home, fake_runner):
    answers = Integration(home)
    fake_runner.on(CONTAINER, out=answers.answer)
    return answers


def running(fake_runner, is_running: bool) -> None:
    fake_runner.on(PROFILE_PS, out="0123abcd\n" if is_running else "")
    fake_runner.on(["docker", "compose", "--profile", "radio", "restart"])
    fake_runner.on(["docker", "compose", "--profile", "radio", "stop"])


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_apply_writes_the_configuration_and_one_meter_file_per_radiator(
    home, integration, run_cave, fake_runner
):
    running(fake_runner, False)

    result = run_cave("apply")

    assert result.code == 0, result.err
    directory = home.data / "wmbusmeters"
    assert sorted(p.name for p in (directory / "wmbusmeters.d").iterdir()) == ["desk", "shelf"]
    assert (directory / "wmbusmeters.d" / "desk").read_text() == (
        "# Written by ./cave apply from cave/costs.yaml (work package 30).\n"
        "name=desk\nid=10000001.M=QDS.T=08\ndriver=qcaloric\n"
        f"key={KEY}\n"
    )
    assert "key=" not in (directory / "wmbusmeters.d" / "shelf").read_text()
    conf = (directory / "wmbusmeters.conf").read_text()
    for line in (
        "loglevel=normal",
        "logtelegrams=false",
        "format=json",
        'shell=mosquitto_pub -t "cave/radio/telegram/$METER_ID" -m "$METER_JSON"',
        'shell=mosquitto_pub -r -t "cave/radio/problem/$METER_ID" -m ""',
    ):
        assert line in conf.splitlines()
    assert "device=" not in conf
    assert "meterfiles" not in conf
    # The keys: readable by their owner only, never shown.
    assert mode(directory) == 0o700
    assert mode(directory / "wmbusmeters.d") == 0o700
    assert {mode(p) for p in directory.rglob("*") if p.is_file()} == {0o600}
    assert KEY not in result.out + result.err
    assert "Radio:           written for 2 allocators" in result.out
    assert "COMPOSE_PROFILES" in result.out  # how to start the service
    assert integration.exported_after == [True]
    # Not running: nothing to restart.
    assert not fake_runner.ran("docker", "compose", "--profile", "radio", "restart")


def test_the_applied_copy_with_its_keys_is_readable_by_its_owner_only(
    home, integration, run_cave, fake_runner
):
    running(fake_runner, False)
    integration.radio = True
    run_cave("apply")

    assert mode(home.applied("costs")) == 0o600


def test_an_exchange_replaces_the_radiators_file_and_restarts_the_running_service(
    home, integration, run_cave, fake_runner
):
    running(fake_runner, True)
    assert run_cave("apply").code == 0
    assert len(fake_runner.matching("docker", "compose", "--profile", "radio", "restart")) == 1

    integration.meters[0] = {"radiator": "desk", "serial": "10000009", "key": OTHER_KEY}
    result = run_cave("apply")

    assert result.code == 0, result.err
    meters = home.data / "wmbusmeters" / "wmbusmeters.d"
    assert sorted(p.name for p in meters.iterdir()) == ["desk", "shelf"]
    desk = (meters / "desk").read_text()
    assert "id=10000009.M=QDS.T=08" in desk
    assert f"key={OTHER_KEY}" in desk
    assert "10000001" not in desk
    assert KEY not in desk
    assert len(fake_runner.matching("docker", "compose", "--profile", "radio", "restart")) == 2
    assert "wmbusmeters restarted" in result.out
    assert OTHER_KEY not in result.out + result.err


def test_unchanged_files_restart_nothing(home, integration, run_cave, fake_runner):
    running(fake_runner, True)
    run_cave("apply")

    result = run_cave("apply")

    assert "Radio:           unchanged (2 allocators" in result.out
    assert len(fake_runner.matching("docker", "compose", "--profile", "radio", "restart")) == 1


def test_a_radiator_taken_out_loses_its_meter_file(home, integration, run_cave, fake_runner):
    running(fake_runner, False)
    run_cave("apply")
    integration.meters.pop()

    run_cave("apply")

    meters = home.data / "wmbusmeters" / "wmbusmeters.d"
    assert [p.name for p in meters.iterdir()] == ["desk"]


def test_removing_the_radio_block_removes_the_files_and_stops_the_service(
    home, integration, run_cave, fake_runner
):
    running(fake_runner, True)
    run_cave("apply")
    integration.radio = False

    result = run_cave("apply")

    assert result.code == 0, result.err
    directory = home.data / "wmbusmeters"
    assert not (directory / "wmbusmeters.conf").exists()
    assert list((directory / "wmbusmeters.d").iterdir()) == []
    assert fake_runner.ran("docker", "compose", "--profile", "radio", "stop", "wmbusmeters")
    assert "Radio:           configuration removed" in result.out


def test_a_home_without_radio_never_asks_for_the_meters(home, integration, run_cave, fake_runner):
    integration.radio = False

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert "Radio:" not in result.out
    assert not any("custom_components.cave_costs.meters" in call.args for call in fake_runner.calls)
    assert not (home.data / "wmbusmeters").exists()


def test_a_failed_list_is_reported_without_its_output_and_changes_no_file(
    home, integration, run_cave, fake_runner
):
    running(fake_runner, False)
    run_cave("apply")
    before = (home.data / "wmbusmeters" / "wmbusmeters.d" / "desk").read_text()
    # The integration's own output would hold the keys; only its standard error is shown.
    fake_runner.on(
        [
            *CONTAINER,
            "--rm",
            "--no-deps",
            "-T",
            "--workdir",
            "/config",
            "--entrypoint",
            "python3",
            "homeassistant",
            "-m",
            "custom_components.cave_costs.meters",
        ],
        rc=1,
        out=json.dumps({"radio": "qcaloric", "meters": [{"key": OTHER_KEY}]}),
        err="cave/.applied/costs.yaml is not valid; run ./cave apply to see why.\n",
    )

    result = run_cave("apply")

    assert result.code == 1
    assert "Radio:           NOT written: the list of allocators could not be made" in result.out
    assert "is not valid; run ./cave apply to see why" in result.out
    assert OTHER_KEY not in result.out + result.err
    assert (home.data / "wmbusmeters" / "wmbusmeters.d" / "desk").read_text() == before


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ("not json", "could not be read"),
        (json.dumps({"radio": "qcaloric"}), "could not be read"),
        (
            json.dumps({"radio": "qcaloric", "meters": [{"radiator": "a", "serial": "1"}]}),
            "could not be read",
        ),
        (
            json.dumps(
                {"radio": "qcaloric", "meters": [{"radiator": "a", "serial": "1", "key": None}]}
            ),
            "not eight digits",
        ),
        (
            json.dumps(
                {
                    "radio": "qcaloric",
                    "meters": [{"radiator": "a/../b", "serial": "12345678", "key": None}],
                }
            ),
            "not a valid id",
        ),
        (
            json.dumps(
                {
                    "radio": "qcaloric",
                    "meters": [{"radiator": "a", "serial": "12345678", "key": KEY + "\nx=1"}],
                }
            ),
            "not 32 hexadecimal digits",
        ),
    ],
)
def test_an_answer_that_is_not_a_list_of_meters_is_refused_without_quoting_it(answer, message):
    with pytest.raises(radio.RadioError, match=message) as raised:
        radio.parse_export(answer)

    assert KEY not in str(raised.value)


def test_up_with_the_radio_profile_makes_the_directory_before_compose(ctx, run_cave, fake_runner):
    assert run_cave("init").code == 0
    env = ctx.paths.env_file.read_text().replace("COMPOSE_PROFILES=\n", "COMPOSE_PROFILES=radio\n")
    ctx.paths.env_file.write_text(env)
    ctx.env["COMPOSE_PROFILES"] = "radio"
    seen: list[bool] = []
    fake_runner.on(["docker", "compose", "config", "--services"], out="mosquitto\nwmbusmeters\n")
    fake_runner.on(
        ["docker", "compose", "up"],
        side_effect=lambda call: seen.append((ctx.paths.data / "wmbusmeters").is_dir()),
    )

    run_cave("up", "--no-wait")

    assert seen == [True, True], "what the heating needs, and the receiver"
    assert mode(ctx.paths.data / "wmbusmeters") == 0o700


def test_as_root_the_directory_goes_back_to_the_owner_of_the_state(ctx, run_cave, monkeypatch):
    """The nightly update and a restore run as root and start the stack: wmbusmeters' directory,
    left root's by Docker or an earlier run, is given to the owner of CAVE_DATA before Compose
    starts, so that apply, run as the service user, can write into it."""
    assert run_cave("init").code == 0
    ctx.env["COMPOSE_PROFILES"] = "zigbee,radio"
    directory = ctx.paths.data / "wmbusmeters"
    (directory / "wmbusmeters.d").mkdir(parents=True)
    directory.chmod(0o755)
    (directory / "wmbusmeters.d" / "desk").write_text("left by an earlier run\n")
    owner = ctx.paths.data.stat()
    chowned = record_chown(monkeypatch)
    monkeypatch.setattr(radio, "_is_root", lambda: True)

    radio.prepare(ctx)

    meters = directory / "wmbusmeters.d"
    assert len(chowned) == 3
    assert set(chowned) == {
        (directory.stat().st_ino, None, owner.st_uid, owner.st_gid),
        (meters.stat().st_ino, None, owner.st_uid, owner.st_gid),
        (meters.stat().st_ino, "desk", owner.st_uid, owner.st_gid),
    }
    assert mode(directory) == 0o700
    assert mode(meters) == 0o700


def record_chown(monkeypatch) -> list[tuple[int, str | None, int, int]]:
    """Every change of owner, as (the directory's inode, the name in it or None for the
    directory itself, uid, gid); the changes are still made."""
    chowned: list[tuple[int, str | None, int, int]] = []
    real_chown, real_fchown = os.chown, os.fchown

    def fchown(fd, uid, gid):
        chowned.append((os.fstat(fd).st_ino, None, uid, gid))
        real_fchown(fd, uid, gid)

    def chown(path, uid, gid, *, dir_fd=None, follow_symlinks=True):
        # A name in an opened directory only, never a path, never through a link.
        assert dir_fd is not None
        assert not follow_symlinks
        chowned.append((os.fstat(dir_fd).st_ino, path, uid, gid))
        real_chown(path, uid, gid, dir_fd=dir_fd, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(radio.os, "chown", chown)
    monkeypatch.setattr(radio.os, "fchown", fchown)
    return chowned


@pytest.mark.parametrize("linked", ["wmbusmeters", "wmbusmeters/wmbusmeters.d"])
def test_as_root_a_link_in_place_of_a_directory_is_left_and_its_target_untouched(
    ctx, run_cave, monkeypatch, tmp_path, linked
):
    """A link where wmbusmeters' directory or its meters directory belongs, to /etc say, is
    never followed: as root, neither the mode nor the owner of its target or of anything in it
    changes, and the warning says what to do."""
    assert run_cave("init").code == 0
    ctx.env["COMPOSE_PROFILES"] = "radio"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir(mode=0o755)
    elsewhere.chmod(0o755)
    (elsewhere / "passwd").write_text("not wmbusmeters'\n")
    (elsewhere / "passwd").chmod(0o644)
    link = ctx.paths.data / linked
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(elsewhere)
    chowned = record_chown(monkeypatch)
    monkeypatch.setattr(radio, "_is_root", lambda: True)

    radio.prepare(ctx)

    assert mode(elsewhere) == 0o755
    assert mode(elsewhere / "passwd") == 0o644
    assert elsewhere.stat().st_ino not in {inode for inode, *_ in chowned}
    assert link.is_symlink()
    said = ctx.err.getvalue() + ctx.out.getvalue()
    assert f"{link} is a symbolic link or not a directory; it must be a directory" in said
    assert "remove it" in said


def test_apply_neither_writes_nor_removes_through_a_linked_meters_directory(
    home, integration, run_cave, fake_runner, tmp_path
):
    running(fake_runner, False)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "shelf").write_text("not wmbusmeters'\n")
    (home.data / "wmbusmeters").mkdir(mode=0o700)
    (home.data / "wmbusmeters" / "wmbusmeters.d").symlink_to(elsewhere)

    written = run_cave("apply")
    integration.radio = False
    (home.data / "wmbusmeters" / "wmbusmeters.conf").write_text("left\n")
    removed = run_cave("apply")

    assert sorted(p.name for p in elsewhere.iterdir()) == ["shelf"]
    assert (elsewhere / "shelf").read_text() == "not wmbusmeters'\n"
    for result in (written, removed):
        assert "Radio:           NOT written:" in result.out
        assert "is a symbolic link or not a directory" in result.out
        assert "Traceback" not in result.out + result.err


def test_without_the_profile_nothing_is_made(ctx, run_cave):
    assert run_cave("init").code == 0
    ctx.env["COMPOSE_PROFILES"] = "zigbee"

    radio.prepare(ctx)

    assert not (ctx.paths.data / "wmbusmeters").exists()


def test_a_directory_apply_cannot_write_is_reported_with_the_command_that_puts_it_right(
    home, integration, run_cave, fake_runner, monkeypatch
):
    running(fake_runner, False)

    def refuse(directory, _files):
        raise PermissionError(13, "Permission denied", str(directory))

    monkeypatch.setattr(radio, "write_files", refuse)

    result = run_cave("apply")

    owner = home.data.stat()
    said = result.out + result.err
    assert "Radio:           NOT written:" in said
    assert "(Permission denied)" in said
    assert f"sudo chown -R {owner.st_uid}:{owner.st_gid} {home.data / 'wmbusmeters'}" in said
    assert "Traceback" not in said


def test_a_link_in_place_of_a_meter_file_is_replaced_and_its_target_left_alone(tmp_path):
    """A link where a meter file belongs, even to a file with the same content, is replaced by
    the file itself: its target is never read as the meter file nor given mode 0600."""
    directory = tmp_path / "wmbusmeters"
    radio.make_directory(directory)
    content = "name=desk\nid=10000001.M=QDS.T=08\ndriver=qcaloric\n"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_text(content)
    elsewhere.chmod(0o644)
    (directory / "wmbusmeters.d" / "desk").symlink_to(elsewhere)

    changed = radio.write_files(directory, {"wmbusmeters.d/desk": content})

    assert changed
    meter = directory / "wmbusmeters.d" / "desk"
    assert not meter.is_symlink()
    assert meter.read_text() == content
    assert mode(meter) == 0o600
    assert mode(elsewhere) == 0o644
