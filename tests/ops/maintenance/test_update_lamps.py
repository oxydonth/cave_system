"""``cave update`` and the lamps' generated automations (concept section 18.4,
``commands/_update_dashboard.py``).

The package chose "reload after healthy": the generator that makes the dashboard after an install
also writes rule B3's automations, and Home Assistant is told to reload its automations when what
was written differs from what it was last told to load. These tests show, with the fake stack and
the fake generator of ``conftest.py`` (which writes ``cave/.automations/lamps.yaml`` naming the
generator that made it):

* a home without ``lamps.yaml``, as every home was before work package 64, gets nothing: no
  directory, no reload, a record that is the same as before, also one written before the key;
* after an install whose generator changed, the new automations are written and loaded;
* ``update --recover`` and the next run finish a regeneration or a reload that was cut off or
  refused;
* a rollback leaves the automations the release it returns to made;
* a restore leaves them owed, and the next run makes and loads them;
* the update's check of a new release validates the applied ``lamps.yaml`` with it.
"""

from __future__ import annotations

import json

import pytest

from cave_ops import lamps
from cave_ops.commands import _update_dashboard, update
from cave_ops.paths import Paths

from .conftest import FIRST, FIRST_GENERATOR, GENERATOR_FILE, fake_automations
from .test_backup import archives, backups  # noqa: F401  (fixture)

NEW = "v2026.11.15.1"
NEWER = "v2026.11.16.1"
LAMPS = "version: 1\nlamps:\n  - {id: desk, name: Desk lamp, entity: switch.desk_lamp}\n"
OTHER_LAMPS = "version: 1\nlamps:\n  - {id: hall, name: Hall lamp, entity: switch.hall_lamp}\n"
RELOAD = ("automation", "reload", {})


def automations_dir(server):
    return server.data / "homeassistant/cave/.automations"


def automations(server):
    return (automations_dir(server) / "lamps.yaml").read_text()


def stamp(server):
    path = server.data / ".cave/dashboard.json"
    return json.loads(path.read_text()) if path.exists() else None


def with_lamps(server, fake_ha, text=LAMPS):
    """Lamps applied, their automations made by the first release's generator and loaded: a server
    that has run with lamps for a while."""
    (server.data / "homeassistant/cave/.applied/lamps.yaml").write_text(text)
    directory = automations_dir(server)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "lamps.yaml").write_text(fake_automations(FIRST_GENERATOR, text))
    record = stamp(server)
    record["automations"] = lamps.automations_digest(paths(server))
    (server.data / ".cave/dashboard.json").write_text(json.dumps(record) + "\n")
    fake_ha.services["automation"] = ["reload"]


def paths(server):
    return Paths(root=server.root, data=server.data)


def with_new_generator(server, tag=NEW, generator="the generator of release 2"):
    server.release(tag, {GENERATOR_FILE: generator + "\n"})
    return generator


def reloads(fake_ha):
    return [call for call in fake_ha.service_calls if call[:2] == RELOAD[:2]]


# ------------------------------------------------------------------ a home without lamps.yaml
def test_a_home_without_lamps_gets_no_directory_and_no_reload_from_an_install(
    server, run_cave, fake_ha
):
    generator = with_new_generator(server)

    result = run_cave("update")

    assert result.code == 0, result.err
    assert server.stack.generated == [NEW]  # the dashboard was made with the new generator
    assert not automations_dir(server).exists()
    assert reloads(fake_ha) == []
    assert "automations" not in result.out
    assert stamp(server)["automations"] is None
    assert generator in (server.data / "homeassistant/dashboards/heating.yaml").read_text()
    # Nothing is owed afterwards: the recovery after the unit's run does nothing.
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [NEW]


def test_a_record_written_before_the_lamps_owes_nothing_in_a_home_without_them(
    server, run_cave, fake_ha
):
    """The owner's server the night the release with the lamps comes: the record the earlier
    release wrote has no key `automations`, which reads as nothing loaded, and nothing is."""
    assert "automations" not in stamp(server)  # as `dashboard_made_by` writes it

    result = run_cave("update", "--recover")

    assert result.code == 0
    assert result.out == "No interrupted update: nothing to recover.\n"
    assert server.stack.generated == []
    assert reloads(fake_ha) == []
    assert not automations_dir(server).exists()


def test_an_empty_directory_left_behind_owes_nothing(server, run_cave, fake_ha):
    """A home whose lamps were taken out keeps an empty directory: no file, nothing to load."""
    automations_dir(server).mkdir(parents=True)

    assert run_cave("update", "--recover").code == 0

    assert server.stack.generated == []
    assert reloads(fake_ha) == []


# -------------------------------------------------------------------------- an install
def test_an_install_writes_the_new_automations_and_has_them_reloaded_after_its_health_check(
    server, run_cave, fake_ha, journal
):
    with_lamps(server, fake_ha)
    generator = with_new_generator(server)
    seen = []
    fake_ha.on_service(
        "automation",
        "reload",
        lambda data: seen.append(
            (server.stack.running, server.record()["switch"], automations(server))
        ),
    )

    result = run_cave("update")

    assert result.code == 0, result.err
    assert automations(server) == fake_automations(generator, LAMPS)
    # Once, after the new release ran healthy and its install was recorded, with its files there.
    assert seen == [(NEW, None, fake_automations(generator, LAMPS))]
    said = f"Home Assistant reloaded its automations, so the generated rules of {NEW} run."
    assert said in result.out
    assert f"cave update: {said}" in journal
    assert stamp(server)["automations"] == lamps.automations_digest(paths(server))
    assert run_cave("update", "--recover").code == 0
    assert len(reloads(fake_ha)) == 1, "nothing is owed after it"


def test_an_install_whose_generator_makes_the_same_automations_reloads_nothing(
    server, run_cave, fake_ha
):
    with_lamps(server, fake_ha)
    server.release(NEW)  # the first release's generator again

    assert run_cave("update").code == 0

    assert server.stack.generated == [NEW]
    assert automations(server) == fake_automations(FIRST_GENERATOR, LAMPS)
    assert reloads(fake_ha) == []


def test_the_check_of_a_new_release_validates_the_applied_lamps_with_it(server, run_cave, fake_ha):
    with_lamps(server, fake_ha)
    server.release(NEW)

    assert run_cave("update").code == 0

    assert ("validate_lamps", NEW) in server.stack.ops
    assert server.stack.ops.index(("validate_lamps", NEW)) < server.stack.ops.index(("up", NEW))
    staged = next(
        call.args for call in server.runner.fake.calls if "/cave/tools/lamps.py" in call.args
    )
    assert staged[-4].startswith("/config/cave/.validating-")
    assert staged[-3] == "--heating"
    assert staged[-1] == "--no-laundry"
    assert not list((server.data / "homeassistant/cave").glob(".validating-*"))


def test_a_release_that_refuses_the_applied_lamps_is_not_installed(
    server, run_cave, fake_ha, notifications, state_tree
):
    with_lamps(server, fake_ha)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_lamps"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert server.checked_out() == FIRST
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied lamps.yaml" in message
    assert "Adapt cave/lamps.yaml as the messages say" in message


def test_a_home_without_lamps_has_nothing_of_them_checked(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert "validate_lamps" not in server.stack.names()


# ------------------------------------------------------- a regeneration or reload cut off
def test_killed_before_the_automations_were_written_the_recovery_writes_and_loads_them(
    server, run_cave, ctx, fake_ha, killed
):
    with_lamps(server, fake_ha)
    generator = with_new_generator(server)

    def power_cut(release):
        raise killed

    server.stack.before["automations"] = power_cut
    with pytest.raises(killed):
        run_cave("update")
    server.stack.before.clear()
    assert server.record()["last_result"]["outcome"] == "installed"
    assert automations(server) == fake_automations(FIRST_GENERATOR, LAMPS)
    assert reloads(fake_ha) == []

    result = run_cave("update", "--recover")

    assert result.code == 0, result.err
    assert automations(server) == fake_automations(generator, LAMPS)
    assert reloads(fake_ha) == [RELOAD]
    assert server.stack.ops[-1] != ("down", NEW), "the recovery stopped nothing"
    assert _update_dashboard.owed(ctx) is None


def test_killed_after_the_automations_were_written_before_the_reload(
    server, run_cave, fake_ha, killed
):
    """Written, never loaded: the record still names what Home Assistant was told before, so the
    recovery finds them owed and has them reloaded, without writing them again."""
    with_lamps(server, fake_ha)
    generator = with_new_generator(server)

    def power_cut(data):
        raise killed

    fake_ha.on_service("automation", "reload", power_cut)
    with pytest.raises(killed):
        run_cave("update")
    fake_ha.on_service("automation", "reload", lambda data: None)
    assert automations(server) == fake_automations(generator, LAMPS)
    written = (automations_dir(server) / "lamps.yaml").stat().st_mtime_ns
    fake_ha.service_calls.clear()

    assert run_cave("update", "--recover").code == 0

    assert reloads(fake_ha) == [RELOAD]
    assert (automations_dir(server) / "lamps.yaml").stat().st_mtime_ns == written
    assert stamp(server)["automations"] == lamps.automations_digest(paths(server))


def test_a_reload_home_assistant_does_not_take_is_tried_again_by_the_next_run(
    server, run_cave, ctx, fake_ha, journal, notifications
):
    """Home Assistant refuses (here: no such service, as while it is still starting): the
    install stands, the run says so, and the next run that finds nothing to install tells it."""
    with_lamps(server, fake_ha)
    generator = with_new_generator(server)
    del fake_ha.services["automation"]

    result = run_cave("update")

    assert result.code == 0
    assert server.record()["last_result"]["outcome"] == "installed"
    assert automations(server) == fake_automations(generator, LAMPS)
    assert "could not be told to reload them" in result.err
    assert any("could not be told to reload them" in line for line in journal)
    assert not [m for m in notifications() if "reload" in m]
    fake_ha.services["automation"] = ["reload"]

    assert run_cave("update").code == 0  # up to date: it makes what is owed

    assert reloads(fake_ha) == [RELOAD]
    assert _update_dashboard.owed(ctx) is None


# ---------------------------------------------------------------------------- a rollback
def test_a_rollback_leaves_the_automations_the_release_it_returns_to_made(
    server, run_cave, fake_ha
):
    with_lamps(server, fake_ha)
    with_new_generator(server)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update").code == update.ROLLED_BACK

    assert server.checked_out() == FIRST
    assert automations(server) == fake_automations(FIRST_GENERATOR, LAMPS)
    assert reloads(fake_ha) == []
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == []


def test_a_rollback_puts_back_the_automations_of_the_snapshot(server, run_cave, fake_ha):
    """Whatever happened to the directory during the failed switch, the snapshot's comes back,
    and the stack that is started again loads it."""
    with_lamps(server, fake_ha)
    with_new_generator(server)

    def touch_and_fail(release):
        if release == NEW:
            (automations_dir(server) / "lamps.yaml").write_text("half\n")
            server.stack.unhealthy.add(NEW)

    server.stack.after["up"] = touch_and_fail

    assert run_cave("update").code == update.ROLLED_BACK

    assert automations(server) == fake_automations(FIRST_GENERATOR, LAMPS)
    assert server.stack.generated == []


# ---------------------------------------------------------------------------- a restore
def test_after_a_restore_the_automations_are_owed_and_made(
    server,
    run_cave,
    ctx,
    fake_ha,
    backups,  # noqa: F811  (fixture)
):
    """The archive holds other lamps, and the automations its release made of them: the record
    (in no backup) names what was loaded before, so the next run makes them with the release
    that is checked out and has them loaded."""
    with_lamps(server, fake_ha, OTHER_LAMPS)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    with_lamps(server, fake_ha, LAMPS)
    fake_ha.service_calls.clear()

    assert run_cave("restore", str(archive)).code == 0
    assert (server.data / "homeassistant/cave/.applied/lamps.yaml").read_text() == OTHER_LAMPS
    assert ("validate_lamps", FIRST) in server.stack.ops
    assert _update_dashboard.owed(ctx) == server.commit_of(FIRST)

    assert run_cave("update", "--recover").code == 0

    assert automations(server) == fake_automations(FIRST_GENERATOR, OTHER_LAMPS)
    assert reloads(fake_ha) == [RELOAD]
    assert _update_dashboard.owed(ctx) is None


# ------------------------------------------------------------------------------- cave status
def status_line(output: str) -> str | None:
    found = [line for line in output.splitlines() if line.startswith("lamps.yaml:")]
    return found[0].split(":", 1)[1].strip() if found else None


def test_status_names_the_lamps_file_only_in_a_home_with_lamps(server, run_cave, fake_ha):
    assert status_line(run_cave("status").out) is None  # a home without lamps, as before
    cave = server.data / "homeassistant/cave"
    (cave / "lamps.yaml").write_text(LAMPS)
    assert status_line(run_cave("status").out) == "never applied: run `./cave apply`"

    with_lamps(server, fake_ha)
    assert status_line(run_cave("status").out) == "applied, no changes since"
    (cave / "lamps.yaml").write_text(OTHER_LAMPS)
    assert status_line(run_cave("status").out).startswith("CHANGED since the last `./cave apply`")
    (cave / "lamps.yaml").unlink()
    assert status_line(run_cave("status").out).endswith(
        "was removed, but the lamps stay in effect until `./cave apply` takes them out"
    )


def test_a_restored_lamps_file_whose_automations_read_the_same_is_still_made_again(
    server,
    run_cave,
    ctx,
    fake_ha,
    backups,  # noqa: F811  (fixture)
):
    """The archive's release made, from other lamps, automations that read exactly as this
    release's do from the lamps of now (an older generator): the files alone would say nothing is
    owed. The record covers the applied copy too, so the restored lamps are made and loaded."""
    with_lamps(server, fake_ha, LAMPS)
    written = automations(server)
    (server.data / "homeassistant/cave/.applied/lamps.yaml").write_text(OTHER_LAMPS)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    with_lamps(server, fake_ha, LAMPS)
    fake_ha.service_calls.clear()

    assert run_cave("restore", str(archive)).code == 0
    assert automations(server) == written  # the same bytes as before the restore
    assert _update_dashboard.owed(ctx) == server.commit_of(FIRST)

    assert run_cave("update", "--recover").code == 0

    assert automations(server) == fake_automations(FIRST_GENERATOR, OTHER_LAMPS)
    assert reloads(fake_ha) == [RELOAD]


def test_automations_that_cannot_be_read_stay_owed_and_are_said_each_run(
    server, run_cave, ctx, fake_ha, journal
):
    """A directory in cave/.automations: the update never records the directory as loaded, says
    so at every run, and reloads nothing it cannot account for."""
    with_lamps(server, fake_ha)
    before = stamp(server)["automations"]
    (automations_dir(server) / "left").mkdir()

    for _ in range(2):
        result = run_cave("update", "--recover")
        assert result.code == 0
        assert "The generated automations are not known to be loaded" in result.err

    assert reloads(fake_ha) == []
    assert stamp(server)["automations"] == before
    assert _update_dashboard.owed(ctx) == server.commit_of(FIRST)


def test_the_update_and_restore_check_the_lamps_against_the_applied_garage_door(
    server,
    run_cave,
    fake_ha,
    backups,  # noqa: F811  (fixture)
):
    """Its relay is no lamp: the lamps' validator gets the applied garage.yaml, in the update's
    check of a new release and after a restore."""
    with_lamps(server, fake_ha)
    garage = "version: 1\nrelay: switch.garage\ncontact: binary_sensor.garage_input_0\n"
    (server.data / "homeassistant/cave/.applied/garage.yaml").write_text(garage)
    fake_ha.components.append("cave_garage")
    staged: list[str] = []

    def lamps_validator_calls():
        return [c.args for c in server.runner.fake.calls if "/cave/tools/lamps.py" in c.args]

    server.release(NEW)
    assert run_cave("update").code == 0
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    assert run_cave("restore", str(archive)).code == 0

    calls = lamps_validator_calls()
    assert len(calls) == 2  # the update's check, then the restore's
    for args in calls:
        assert args[-3] == "--garage"
        assert args[-1] == "--no-laundry"
        staged.append(args[-2])
    assert all(name.startswith("/config/cave/.validating-") for name in staged)


def test_the_update_and_restore_check_the_lamps_against_the_applied_laundry(
    server,
    run_cave,
    fake_ha,
    backups,  # noqa: F811  (fixture)
):
    """A machine's plug is no lamp: the lamps' validator gets the applied laundry.yaml, in the
    update's check of a new release and after a restore."""
    with_lamps(server, fake_ha)
    (server.data / "homeassistant/cave/.applied/laundry.yaml").write_text("version: 1\n")
    fake_ha.components.append("cave_laundry")

    server.release(NEW)
    result = run_cave("update")
    assert result.code == 0, result.err
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    assert run_cave("restore", str(archive)).code == 0

    calls = [c.args for c in server.runner.fake.calls if "/cave/tools/lamps.py" in c.args]
    assert len(calls) == 2  # the update's check, then the restore's
    for args in calls:
        assert args[-2] == "--laundry"
        assert args[-1].startswith("/config/cave/.validating-")
