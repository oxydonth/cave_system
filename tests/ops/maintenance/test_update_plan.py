"""``cave update`` and ``cave restore`` with a floor plan (work package 68, concept sections 4.4
and 4.5): the update's check of a new release validates the applied ``plan.yaml`` with it,
against the applied ``heating.yaml`` and, in a home with lamps, the applied ``lamps.yaml``,
before anything is stopped; a release that refuses it is not installed; a restore runs its
validator on the copy it put in place; a home without the file has nothing of it checked, and
the generator gets ``--plan`` exactly while the applied copy exists.
"""

from __future__ import annotations

from cave_ops.dashboard import generator_arguments
from cave_ops.paths import Paths

from .test_backup import archives, backups  # noqa: F401  (fixture)

NEW = "v2026.11.15.1"
PLAN = "version: 1\npicture: plan.png\n"
LAMPS = "version: 1\nlamps:\n  - {id: desk, name: Desk lamp, entity: switch.desk_lamp}\n"


def applied(server):
    return server.data / "homeassistant/cave/.applied"


def plan_validator_calls(server):
    return [call.args for call in server.runner.fake.calls if "/cave/tools/plan.py" in call.args]


def test_the_check_of_a_new_release_validates_the_applied_plan_with_it(server, run_cave):
    (applied(server) / "plan.yaml").write_text(PLAN)
    server.release(NEW)

    assert run_cave("update").code == 0

    ops = server.stack.ops
    assert ("validate_plan", NEW) in ops
    assert ops.index(("validate_plan", NEW)) < ops.index(("up", NEW))
    (staged,) = plan_validator_calls(server)
    assert staged[-3].startswith("/config/cave/.validating-")
    assert staged[-2] == "--heating"
    assert not list((server.data / "homeassistant/cave").glob(".validating-*"))


def test_in_a_home_with_lamps_the_check_gets_the_applied_lamps(server, run_cave, fake_ha):
    (applied(server) / "plan.yaml").write_text(PLAN)
    (applied(server) / "lamps.yaml").write_text(LAMPS)
    fake_ha.services["automation"] = ["reload"]
    server.release(NEW)

    assert run_cave("update").code == 0

    (staged,) = plan_validator_calls(server)
    assert staged[-4] == "--heating"
    assert staged[-2] == "--lamps"


def test_a_release_that_refuses_the_applied_plan_is_not_installed(
    server, run_cave, notifications, state_tree
):
    (applied(server) / "plan.yaml").write_text(PLAN)
    before = state_tree(server.data)
    server.release(NEW)
    server.stack.fail["validate_plan"] = 1

    result = run_cave("update")

    assert result.code == 1
    assert server.stack.running is not None
    assert ("up", NEW) not in server.stack.ops
    assert state_tree(server.data) == before
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied plan.yaml" in message
    assert "Adapt cave/plan.yaml as the messages say" in message


def test_a_home_without_a_plan_has_nothing_of_it_checked_or_passed(server, run_cave):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert "validate_plan" not in server.stack.names()
    paths = Paths(root=server.root, data=server.data)
    assert "--plan" not in generator_arguments(paths)
    (applied(server) / "plan.yaml").write_text(PLAN)
    arguments = generator_arguments(paths)
    assert arguments[arguments.index("--plan") + 1] == "/config/cave/.applied/plan.yaml"


def test_a_restore_validates_the_applied_plan_it_put_in_place(
    server,
    run_cave,
    backups,  # noqa: F811  (fixture)
):
    (applied(server) / "plan.yaml").write_text(PLAN)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert "validate_plan" in server.stack.names()
    assert len(plan_validator_calls(server)) == 1


def test_a_restored_plan_the_release_refuses_is_named(
    server,
    run_cave,
    backups,  # noqa: F811  (fixture)
):
    (applied(server) / "plan.yaml").write_text(PLAN)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    server.stack.fail["validate_plan"] = 1

    result = run_cave("restore", str(archive))

    assert "The applied plan.yaml from the archive is not accepted by this release" in result.err
    assert "cave/plan.yaml" in result.out + result.err
