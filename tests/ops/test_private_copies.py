"""The files ``cave`` takes to mode 0600 and their owners (rule U21 of concept section 22.7,
T7 of the bins): a file of another user than its directory keeps its mode, and the applied copy
that root writes belongs to the owner of its directory. Root and a file of root's are played:
``geteuid``, ``fchown`` and the owner ``stat`` and ``fstat`` report are patched (``owners``,
``conftest.py``). Python 3.11,
no Home Assistant.
"""

from __future__ import annotations

import stat
from pathlib import Path

import pytest

from cave_ops import bins, dwd, integrations
from cave_ops.commands import restore

CONTAINER = ["docker", "compose", "run"]
HEATING = (
    "version: 1\nrooms:\n  - id: office\n    name: Office\n    trvs:\n      - entity: climate.a\n"
)
WEATHER = b"version: 1\nrecipients:\n  - notify.mobile_app_example\n"
BINS = b"version: 1\nbins: {}\n"


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def put(path: Path, content: bytes, permissions: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(permissions)


def chown_command(path: Path) -> str:
    owner = path.parent.stat()
    return f"`sudo chown {owner.st_uid}:{owner.st_gid} {path}`"


@pytest.fixture
def home(ctx, run_cave, fake_runner, fake_ha, write_token):
    assert run_cave("init").code == 0
    write_token()
    fake_ha.services["cave_heating"] = ["reload"]
    fake_ha.services["cave_dwd"] = ["reload"]
    ctx.paths.heating.write_text(HEATING)
    put(ctx.paths.edited("dwd"), WEATHER)

    def record(call):
        if "/cave/tools/render_dashboard.py" in call.args:
            ctx.paths.dashboard.write_text("# generated\n")

    fake_runner.on(CONTAINER, out="", side_effect=record)
    return ctx.paths


@pytest.mark.parametrize("root", [False, True])
def test_an_edited_file_of_root_keeps_its_mode_and_apply_runs(home, run_cave, owners, root):
    owners.roots.add(home.edited("dwd"))
    if root:
        owners.as_root()

    result = run_cave("apply")

    assert result.code == 0, result.err
    assert mode(home.edited("dwd")) == 0o644
    assert owners.of(home.edited("dwd")) == 0
    said = result.out + result.err
    assert chown_command(home.edited("dwd")) in said
    assert "chmod" not in said
    assert home.applied("dwd").read_bytes() == WEATHER
    assert mode(home.applied("dwd")) == 0o600
    assert owners.of(home.applied("dwd")) == owners.me
    assert home.heating_applied.read_text() == HEATING


@pytest.mark.parametrize("content", [WEATHER, b"version: 1\n"], ids=["unchanged", "changed"])
def test_root_gives_the_copy_it_left_earlier_to_the_directorys_owner(ctx, owners, content):
    target = ctx.paths.applied("dwd")
    put(target, WEATHER)
    owners.roots.add(target)
    owners.as_root()

    assert integrations.DWD.store_applied(ctx, content) is (content != WEATHER)

    assert target.read_bytes() == content
    assert mode(target) == 0o600
    assert owners.of(target) == owners.me


def test_the_service_user_leaves_the_copy_of_root_readable(ctx, owners):
    target = ctx.paths.applied("dwd")
    put(target, WEATHER)
    owners.roots.add(target)

    assert integrations.DWD.store_applied(ctx, WEATHER) is False

    assert mode(target) == 0o644
    assert owners.of(target) == 0
    assert chown_command(target) in ctx.out.getvalue() + ctx.err.getvalue()


@pytest.mark.parametrize("root", [False, True])
def test_a_file_of_root_that_is_0600_already_is_named_too(ctx, owners, root):
    put(ctx.paths.edited("dwd"), WEATHER, 0o600)
    owners.roots.add(ctx.paths.edited("dwd"))
    if root:
        owners.as_root()

    bins.tighten(ctx, ctx.paths.edited("dwd"), dwd.HOLDS)

    assert (mode(ctx.paths.edited("dwd")), owners.of(ctx.paths.edited("dwd"))) == (0o600, 0)
    said = ctx.out.getvalue() + ctx.err.getvalue()
    assert chown_command(ctx.paths.edited("dwd")) in said
    assert "others may read it" not in said


def test_a_file_of_the_right_owner_at_0600_is_not_named(ctx, owners):
    put(ctx.paths.edited("dwd"), WEATHER, 0o600)

    bins.tighten(ctx, ctx.paths.edited("dwd"), dwd.HOLDS)

    assert ctx.out.getvalue() + ctx.err.getvalue() == ""


@pytest.mark.parametrize("root", [False, True])
def test_the_bins_copy_of_root_is_treated_the_same(ctx, owners, root):
    target = ctx.paths.applied("bins")
    put(target, BINS)
    owners.roots.add(target)
    if root:
        owners.as_root()

    assert integrations.BINS.store_applied(ctx, BINS) is False

    assert target.read_bytes() == BINS
    assert (mode(target), owners.of(target)) == ((0o600, owners.me) if root else (0o644, 0))


def updates_check(ctx) -> None:
    result, _messages = integrations.DWD.validation_result(ctx)
    assert result.ok


def restores_check(ctx) -> None:
    put(ctx.paths.heating_applied, HEATING.encode())
    assert restore.run_validators(ctx) == ([], [])


@pytest.mark.parametrize("check", [updates_check, restores_check])
@pytest.mark.parametrize("root", [False, True])
def test_the_check_of_the_applied_copy_locks_nobody_out(ctx, fake_runner, owners, root, check):
    """What ``update`` and ``restore`` run on the applied copies."""
    put(ctx.paths.edited("dwd"), WEATHER)
    put(ctx.paths.applied("dwd"), WEATHER)
    owners.roots.update({ctx.paths.edited("dwd"), ctx.paths.applied("dwd")})
    if root:
        owners.as_root()
    fake_runner.on(CONTAINER, out="")

    check(ctx)

    assert mode(ctx.paths.edited("dwd")) == 0o644
    assert mode(ctx.paths.applied("dwd")) == 0o644
    assert chown_command(ctx.paths.edited("dwd")) in ctx.out.getvalue() + ctx.err.getvalue()
