"""The table of the optional integrations (``cave_ops/integrations.py``): every reader of it reads
the rows of the moment, so a row added to ``ROWS`` reaches the health check, ``update``'s check of
a release, ``restore``'s check of the applied copies, ``apply``, ``demo``, ``status`` and the
dashboard's arguments without a change of any of them. The made-up row here is a "pump": a file
``cave/pump.yaml`` read by an integration ``cave_pump``. Nothing here runs Docker or Home Assistant;
the pump's validator is a function of this file that records what it was asked.

The rule for the release that would be installed is tested beside it."""

from __future__ import annotations

import dataclasses
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from cave_ops import dashboard, health, integrations, logins
from cave_ops.commands import _releases as releases
from cave_ops.commands.demo import _apply_row, prepare_state
from cave_ops.paths import Paths

from .test_backup import archives

NEW = "v2026.11.15.1"


def edited(server: Any) -> Path:
    return server.data / "homeassistant" / "cave" / "pump.yaml"


def applied(server: Any) -> Path:
    return server.data / "homeassistant" / "cave" / ".applied" / "pump.yaml"


# ------------------------------------------------------------------------------------- health
def test_the_health_check_asks_for_a_made_up_row_and_its_repair_issues(pump, server, ctx, fake_ha):
    assert health.check_health(ctx).healthy  # no applied copy: not asked
    applied(server).write_text(pump.TEXT)
    assert health.check_health(ctx).problems == (
        "Home Assistant has not set up cave_pump: it has no config entry of it",
    )
    fake_ha.components.append("cave_pump")
    assert health.check_health(ctx).healthy
    fake_ha.issues.add(("cave_pump", "pump_broken"))
    assert health.check_health(ctx).problems == (
        "cave_pump refused its applied file cave/.applied/pump.yaml: Home Assistant's "
        "repair notice of it says why",
    )


# ------------------------------------------------------------------------------------ update
def test_the_update_checks_a_made_up_row_with_the_new_release_and_names_its_file(
    pump, server, run_cave, fake_ha, notifications
):
    applied(server).write_text(pump.TEXT)
    fake_ha.components.append("cave_pump")
    server.release(NEW)
    pump.accepts = False

    result = run_cave("update")

    assert result.code == 1
    assert "Validating the applied pump.yaml with" in result.out
    assert pump.asked == [("validation_result", (str(server.root),))]
    assert "down" not in server.stack.names()
    message = notifications()[0]
    assert f"Not updating to {NEW}: it does not accept the applied pump.yaml" in message
    assert pump.BAD in message
    assert "Adapt cave/pump.yaml as the messages say" in message


def test_the_update_skips_a_made_up_row_without_its_applied_copy(pump, server, run_cave, fake_ha):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert pump.asked == []


# ------------------------------------------------------------------------------------ restore
def test_restore_checks_a_made_up_row_and_says_which_file_to_fix(
    pump, server, run_cave, fake_ha, ctx, tmp_path
):
    applied(server).write_text(pump.TEXT)
    fake_ha.components.append("cave_pump")
    ctx.env["CAVE_BACKUP_DIR"] = str(tmp_path / "backups")
    assert run_cave("backup").code == 0
    [archive] = archives(tmp_path / "backups")
    pump.accepts = False

    result = run_cave("restore", str(archive))

    assert "The applied pump.yaml from the archive is not accepted by this release:" in result.err
    assert f"  {pump.BAD}" in result.err
    assert "REJECTS the applied pump.yaml" in result.out + result.err
    assert "cave/pump.yaml" in result.out + result.err


# ------------------------------------------------------------------------------------- apply
def test_apply_validates_stores_reloads_and_reports_a_made_up_row(
    pump, server, run_cave, fake_ha, write_token
):
    write_token()
    edited(server).write_text(pump.TEXT)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert f"{edited(server)} is valid." in result.out
    assert "  pump validate fine" in result.out
    assert applied(server).read_text() == pump.TEXT
    assert ("cave_pump", "reload", {}) in fake_ha.service_calls
    assert re.search(r"^Applied pump:\s+updated$", result.out, re.MULTILINE)
    # The files it needs are passed by key, whether or not the home has them.
    assert pump.asked[0] == ("validate", (str(edited(server)), pump.TEXT, "garage"))
    assert "--pump" in " ".join(" ".join(call.args) for call in server.runner.fake.calls)


def test_apply_refuses_an_invalid_made_up_row_and_changes_nothing(
    pump, server, run_cave, fake_ha, write_token
):
    write_token()
    edited(server).write_text(pump.TEXT)
    pump.accepts = False
    before = server.data / "homeassistant" / "cave" / ".applied" / "heating.yaml"
    old = before.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert f"{edited(server)} is not valid:" in result.err
    assert f"  {pump.BAD}" in result.err
    assert "Nothing was changed: the applied copies, the dashboard and Home Assistant" in result.err
    assert not applied(server).exists()
    assert before.read_bytes() == old
    assert fake_ha.service_calls == []


def test_apply_takes_out_a_made_up_row_that_was_removed(
    pump, server, run_cave, fake_ha, write_token
):
    write_token()
    applied(server).write_text(pump.TEXT)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not applied(server).exists()
    assert "removed: there is no cave/pump.yaml any more" in result.out
    assert ("cave_pump", "reload", {}) in fake_ha.service_calls


def test_the_help_of_apply_names_every_file_and_integration(run_cave, capsys):
    assert run_cave("apply", "--help").code == 0
    words = " ".join(capsys.readouterr().out.split())
    for row in integrations.ROWS:
        assert f"cave/{row.name}" in words
        assert row.component is None or row.component in words


# ------------------------------------------------------------------------------------ status
def test_status_has_a_line_for_a_made_up_row(pump, server, run_cave):
    assert "pump.yaml" not in run_cave("status").out  # neither file: no line
    edited(server).write_text(pump.TEXT)
    assert re.search(r"pump\.yaml:\s+never applied", run_cave("status").out)
    applied(server).write_text(pump.TEXT)
    assert re.search(r"pump\.yaml:\s+applied, no changes since", run_cave("status").out)
    edited(server).unlink()
    assert "the pump stays in effect until `./cave apply` takes them out" in run_cave("status").out


# ------------------------------------------------------------------------------------- dashboard
def test_the_dashboard_gets_the_option_of_a_made_up_row_where_its_copy_exists(pump, server):
    paths = Paths(root=server.root, data=server.data)
    assert "--pump" not in dashboard.generator_arguments(paths)
    applied(server).write_text(pump.TEXT)
    arguments = dashboard.generator_arguments(paths)
    at = arguments.index("--pump")
    assert arguments[at + 1] == "/config/cave/.applied/pump.yaml"
    assert arguments[-2:][0] == "--automations"


# ----------------------------------------------------------------------------------------- demo
def test_demo_copies_validates_and_stores_the_demo_file_of_a_made_up_row(
    pump, server, ctx, fake_ha
):
    root = ctx.paths.root
    (root / "sim" / "demo").mkdir(parents=True)
    (root / "sim" / "demo" / "heating.yaml").write_text("version: 1\nrooms: []\n")
    (root / "sim" / "demo" / "pump.yaml").write_text(pump.TEXT)
    row = integrations.ROWS[-1]
    assert row.key == "pump"
    for login in logins.DEMO_LOGINS:
        ctx.env[login.variable] = "a-password-for-tests"

    prepare_state(ctx)
    assert edited(server).read_text() == pump.TEXT

    assert _apply_row(ctx, row) is True
    assert applied(server).read_text() == pump.TEXT
    assert pump.asked == [("validate", ("sim/demo/pump.yaml", pump.TEXT, "garage"))]
    assert "Validating sim/demo/pump.yaml and storing it as the demo's applied copy ..." in (
        ctx.out.getvalue()
    )

    pump.accepts = False
    assert _apply_row(ctx, row) is False
    assert pump.BAD in ctx.err.getvalue()


def test_demo_without_the_file_of_a_made_up_row_has_no_copy_of_it(pump, server, ctx):
    applied(server).write_text(pump.TEXT)
    row = integrations.ROWS[-1]

    assert _apply_row(ctx, row) is True
    assert not applied(server).exists()
    assert pump.asked == []


# ------------------------------------------------------------------------- the table itself
def test_every_row_needs_rows_of_the_table_and_names_files_of_its_own():
    keys = [row.key for row in integrations.ROWS]
    names = [row.name for row in integrations.ROWS]
    assert len(set(keys)) == len(keys)
    assert len(set(names)) == len(names)
    for row in integrations.ROWS:
        assert set(row.needs) <= set(keys) - {row.key}, row.key


def test_every_row_has_files_where_concept_section_4_2_puts_them(tmp_path: Path):
    paths = Paths(root=tmp_path, data=tmp_path / "data")
    for row in integrations.ROWS:
        assert row.edited(paths) == paths.ha_config / "cave" / row.name
        assert row.applied(paths) == paths.ha_config / "cave" / ".applied" / row.name
        assert row.applied_in_container == f"/config/cave/.applied/{row.name}"


def test_every_component_is_mounted_by_the_compose_file_and_has_a_repair_issue(
    repo_root: Path,
):
    compose = (repo_root / "compose.yaml").read_text()
    for row in integrations.components():
        assert f"./custom_components/{row.component}:" in compose, row.key
        assert "applied_file_invalid" in row.refusals, row.key
    for row in integrations.ROWS:
        if row.component is None:
            assert row.refusals == ()


def test_every_generator_option_is_one_of_the_generators(repo_root: Path):
    source = (repo_root / "tools" / "render_dashboard.py").read_text()
    for row in integrations.ROWS:
        assert row.generator_flag is not None
        assert f'"{row.generator_flag}"' in source, row.key


def test_the_table_and_the_health_check_agree_on_the_components():
    assert set(health.refusals()) == {
        health.HEATING_COMPONENT,
        *(row.component for row in integrations.components()),
    }
    assert health.applied_names()["cave_laundry"] == "laundry.yaml"


# ---------------------------------------------------------------------------- the release rule
def versions(*names: str) -> list[releases.Version]:
    found = [releases.parse_tag(name) for name in names]
    assert None not in found
    return [version for version in found if version is not None]


@pytest.mark.parametrize(
    ("failed", "force", "chosen"),
    [
        ((), False, "v2026.12.03.1"),
        (("v2026.12.03.1",), False, "v2026.12.02.1"),
        (("v2026.12.03.1", "v2026.12.02.1"), False, "v2026.12.01.1"),
        (("v2026.12.03.1", "v2026.12.02.1", "v2026.12.01.1"), False, None),
        (("v2026.12.03.1", "v2026.12.02.1"), True, "v2026.12.03.1"),
    ],
)
def test_the_release_that_would_be_installed_skips_failed_ones_unless_forced(
    failed: tuple[str, ...], force: bool, chosen: str | None
):
    newer = versions("v2026.12.03.1", "v2026.12.02.1", "v2026.12.01.1")
    record = {tag: {"time": "", "reason": "not healthy"} for tag in failed}
    found = releases.installable(newer, record, force=force)
    assert (found.tag if found else None) == chosen


def test_there_is_no_release_to_install_when_none_is_newer():
    assert releases.installable([], {}) is None
    assert releases.installable([], {}, force=True) is None


def test_a_release_that_failed_over_an_unhealthy_one_ends_the_search_for_older_ones():
    newer = versions("v2026.12.03.1", "v2026.12.02.1", "v2026.12.01.1")
    failed = {"v2026.12.02.1": {"reason": "not healthy", "over": "unhealthy"}}

    assert str(releases.installable(newer, failed)) == "v2026.12.03.1"
    assert releases.installable(newer[1:], failed) is None
    assert str(releases.installable(newer[1:], failed, force=True)) == "v2026.12.02.1"


# ------------------------------------------- loaded before the checkout can change under a command
LATER = """
import importlib
import os
import sys
sys.path.insert(0, sys.argv[1])
importlib.import_module(sys.argv[2])
# The checkout is replaced by another release: its rows' modules, written against helpers
# that the running code does not have (this release's code is in memory, the other's on disk).
from cave_ops import integrations
names = [row.module for row in integrations.ROWS]
for name in names:
    path = os.path.join(sys.argv[1], "cave_ops", name + ".py")
    open(path, "w").write("from .heating import a_helper_of_the_other_release\\n")
try:
    for name in names:
        integrations._module(name)
except ImportError as error:
    print("late:", error)
else:
    print("loaded")
"""


@pytest.mark.parametrize(
    ("command", "outcome"),
    [
        ("cave_ops.commands.restore", "loaded"),
        ("cave_ops.commands.update", "loaded"),
        ("cave_ops.integrations", "late:"),  # the control: a command that did not load them
    ],
)
def test_the_validators_are_loaded_before_a_checkout_can_replace_them(
    command: str, outcome: str, repo_root: Path, tmp_path: Path
):
    """``restore`` and ``update`` (also ``update --request``, which waits for the lock while
    another update switches the checkout) may be running when a checkout replaces ``cave_ops``
    under them. A validator's module imported only then would be the other release's, written
    against helpers this one lacks: ``restore`` over an interrupted update ends with an
    ImportError, the state restored and nothing running."""
    copy = tmp_path / "ops"
    shutil.copytree(repo_root / "ops", copy, ignore=shutil.ignore_patterns("__pycache__"))
    done = subprocess.run(
        [sys.executable, "-c", LATER, str(copy), command],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith(outcome), done.stdout


def test_every_row_of_the_table_is_loaded_early_also_a_new_one(monkeypatch: pytest.MonkeyPatch):
    """The modules come from the table itself, so a row added later cannot be left out."""
    new = dataclasses.replace(integrations.BINS, key="pump", module="pump")
    rows = (*integrations.ROWS, new)
    loaded: list[str] = []
    monkeypatch.setattr(integrations, "ROWS", rows)
    monkeypatch.setattr(integrations, "_module", loaded.append)

    integrations.load_validators()

    assert loaded == [row.module for row in rows]
    assert loaded[-1] == "pump"


@pytest.mark.parametrize("row", integrations.ROWS, ids=lambda row: row.key)
def test_a_rows_module_validates_and_stores_its_file(row: integrations.Integration):
    module = integrations._module(row.module)
    assert callable(module.validate)
    assert callable(module.validation_result)
    assert callable(module.store_applied)


# ---------------------------------------------------------------------------- apply's refusal
@pytest.mark.parametrize(
    ("row", "untouched"),
    [
        ("lamps", "the dashboard, the lamps' automations and Home Assistant"),
        ("laundry", "the dashboard and Home Assistant"),
    ],
)
def test_apply_names_what_a_refused_file_leaves_as_it_was(
    row: str, untouched: str, server: Any, run_cave: Any, write_token: Any
):
    """The lamps' file also leaves the lamps' automations alone (``Integration.also_untouched``)."""
    write_token()
    (server.data / "homeassistant" / "cave" / f"{row}.yaml").write_text("version: 1\n")
    server.stack.fail[f"validate_{row}"] = 1

    result = run_cave("apply")

    assert result.code == 1
    assert f"Nothing was changed: the applied copies, {untouched} are as they were." in result.err
