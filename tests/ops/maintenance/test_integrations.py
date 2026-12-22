"""The table of the optional integrations (``cave_ops/integrations.py``): every reader of it reads
the rows of the moment, so a row added to ``ROWS`` reaches the health check, ``update``'s check of
a release, ``restore``'s check of the applied copies, ``apply``, ``demo``, ``status`` and the
dashboard's arguments without a change of any of them. The made-up row here is a "pump": a file
``cave/pump.yaml`` read by an integration ``cave_pump``. Nothing here runs Docker or Home Assistant;
the pump's validator is a function of this file that records what it was asked.

The rule for the release that would be installed is tested beside it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from cave_ops import dashboard, health, integrations, logins
from cave_ops.commands import _releases as releases
from cave_ops.commands.demo import _apply_row, prepare_state
from cave_ops.paths import Paths
from cave_ops.runner import Result

from .test_backup import archives

NEW = "v2026.11.15.1"
PUMP = "version: 1\npump: yes\n"
BAD = "pump field wrong"


class Pump:
    """The pump's validator: what it was asked, and whether it accepts."""

    def __init__(self, paths: Paths) -> None:
        self.paths = paths
        self.asked: list[tuple[str, tuple[str, ...]]] = []
        self.accepts = True

    def verdict(self, what: str) -> tuple[Result, tuple[str, ...]]:
        if self.accepts:
            return Result((what,), 0, "", ""), (f"pump {what} fine",)
        return Result((what,), 1, BAD, ""), (BAD,)

    def validate(
        self, ctx: Any, content: bytes, label: str, heating: bytes, others: Any
    ) -> tuple[Result, tuple[str, ...]]:
        self.asked.append(("validate", (label, content.decode(), *sorted(others))))
        return self.verdict("validate")

    def validation_result(self, ctx: Any) -> tuple[Result, tuple[str, ...]]:
        self.asked.append(("validation_result", (str(ctx.paths.root),)))
        return self.verdict("check")

    def store_applied(self, ctx: Any, content: bytes | None) -> bool:
        target = ctx.paths.ha_config / "cave" / ".applied" / "pump.yaml"
        if content is None:
            existed = target.exists()
            target.unlink(missing_ok=True)
            return existed
        changed = not target.exists() or target.read_bytes() != content
        target.write_bytes(content)
        return changed


@pytest.fixture
def pump(server: Any, monkeypatch: pytest.MonkeyPatch, fake_ha: Any) -> Pump:
    """The table with one more row, and a home that can reload its integration."""
    fake = Pump(Paths(root=server.root, data=server.data))
    row = integrations.Integration(
        key="pump",
        name="pump.yaml",
        component="cave_pump",
        edited=lambda paths: paths.ha_config / "cave" / "pump.yaml",
        applied=lambda paths: paths.ha_config / "cave" / ".applied" / "pump.yaml",
        demo_source=Path("sim") / "demo" / "pump.yaml",
        validate=fake.validate,
        validation_result=fake.validation_result,
        store_applied=fake.store_applied,
        needs=("garage",),
        refusals=("applied_file_invalid", "pump_broken"),
        stay="the pump stays",
        generator_flag="--pump",
    )
    monkeypatch.setattr(integrations, "ROWS", (*integrations.ROWS, row))
    fake_ha.services.update(
        {"cave_pump": ["reload"], "cave_heating": ["reload"], "automation": ["reload"]}
    )
    return fake


def edited(server: Any) -> Path:
    return server.data / "homeassistant" / "cave" / "pump.yaml"


def applied(server: Any) -> Path:
    return server.data / "homeassistant" / "cave" / ".applied" / "pump.yaml"


# ------------------------------------------------------------------------------------- health
def test_the_health_check_asks_for_a_made_up_row_and_its_repair_issues(pump, server, ctx, fake_ha):
    assert health.check_health(ctx).healthy  # no applied copy: not asked
    applied(server).write_text(PUMP)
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
    applied(server).write_text(PUMP)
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
    assert BAD in message
    assert "Adapt cave/pump.yaml as the messages say" in message


def test_the_update_skips_a_made_up_row_without_its_applied_copy(pump, server, run_cave, fake_ha):
    server.release(NEW)

    assert run_cave("update").code == 0
    assert pump.asked == []


# ------------------------------------------------------------------------------------ restore
def test_restore_checks_a_made_up_row_and_says_which_file_to_fix(
    pump, server, run_cave, fake_ha, ctx, tmp_path
):
    applied(server).write_text(PUMP)
    fake_ha.components.append("cave_pump")
    ctx.env["CAVE_BACKUP_DIR"] = str(tmp_path / "backups")
    assert run_cave("backup").code == 0
    [archive] = archives(tmp_path / "backups")
    pump.accepts = False

    result = run_cave("restore", str(archive))

    assert "The applied pump.yaml from the archive is not accepted by this release:" in result.err
    assert f"  {BAD}" in result.err
    assert "REJECTS the applied pump.yaml" in result.out + result.err
    assert "cave/pump.yaml" in result.out + result.err


# ------------------------------------------------------------------------------------- apply
def test_apply_validates_stores_reloads_and_reports_a_made_up_row(
    pump, server, run_cave, fake_ha, write_token
):
    write_token()
    edited(server).write_text(PUMP)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert f"{edited(server)} is valid." in result.out
    assert "  pump validate fine" in result.out
    assert applied(server).read_text() == PUMP
    assert ("cave_pump", "reload", {}) in fake_ha.service_calls
    assert re.search(r"^Applied pump:\s+updated$", result.out, re.MULTILINE)
    # The files it needs are passed by key, whether or not the home has them.
    assert pump.asked[0] == ("validate", (str(edited(server)), PUMP, "garage"))
    assert "--pump" in " ".join(" ".join(call.args) for call in server.runner.fake.calls)


def test_apply_refuses_an_invalid_made_up_row_and_changes_nothing(
    pump, server, run_cave, fake_ha, write_token
):
    write_token()
    edited(server).write_text(PUMP)
    pump.accepts = False
    before = server.data / "homeassistant" / "cave" / ".applied" / "heating.yaml"
    old = before.read_bytes()

    result = run_cave("apply")

    assert result.code == 1
    assert f"{edited(server)} is not valid:" in result.err
    assert f"  {BAD}" in result.err
    assert "Nothing was changed: the applied copies, the dashboard and Home Assistant" in result.err
    assert not applied(server).exists()
    assert before.read_bytes() == old
    assert fake_ha.service_calls == []


def test_apply_takes_out_a_made_up_row_that_was_removed(
    pump, server, run_cave, fake_ha, write_token
):
    write_token()
    applied(server).write_text(PUMP)

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert not applied(server).exists()
    assert "removed: there is no cave/pump.yaml any more" in result.out
    assert ("cave_pump", "reload", {}) in fake_ha.service_calls


# ------------------------------------------------------------------------------------ status
def test_status_has_a_line_for_a_made_up_row(pump, server, run_cave):
    assert "pump.yaml" not in run_cave("status").out  # neither file: no line
    edited(server).write_text(PUMP)
    assert re.search(r"pump\.yaml:\s+never applied", run_cave("status").out)
    applied(server).write_text(PUMP)
    assert re.search(r"pump\.yaml:\s+applied, no changes since", run_cave("status").out)
    edited(server).unlink()
    assert "the pump stays in effect until `./cave apply` takes them out" in run_cave("status").out


# ------------------------------------------------------------------------------------- dashboard
def test_the_dashboard_gets_the_option_of_a_made_up_row_where_its_copy_exists(pump, server):
    paths = Paths(root=server.root, data=server.data)
    assert "--pump" not in dashboard.generator_arguments(paths)
    applied(server).write_text(PUMP)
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
    (root / "sim" / "demo" / "pump.yaml").write_text(PUMP)
    row = integrations.ROWS[-1]
    assert row.key == "pump"
    for login in logins.DEMO_LOGINS:
        ctx.env[login.variable] = "a-password-for-tests"

    prepare_state(ctx)
    assert edited(server).read_text() == PUMP

    assert _apply_row(ctx, row) is True
    assert applied(server).read_text() == PUMP
    assert pump.asked == [("validate", ("sim/demo/pump.yaml", PUMP, "garage"))]
    assert "Validating sim/demo/pump.yaml and storing it as the demo's applied copy ..." in (
        ctx.out.getvalue()
    )

    pump.accepts = False
    assert _apply_row(ctx, row) is False
    assert BAD in ctx.err.getvalue()


def test_demo_without_the_file_of_a_made_up_row_has_no_copy_of_it(pump, server, ctx):
    applied(server).write_text(PUMP)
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
    found = releases.installable(newer, failed, force=force)
    assert (found.tag if found else None) == chosen


def test_there_is_no_release_to_install_when_none_is_newer():
    assert releases.installable([], ()) is None
    assert releases.installable([], (), force=True) is None
