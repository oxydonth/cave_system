"""The silence alarm in ``cave status``, ``cave backup`` and ``cave restore`` (work package
101). The alarm itself is in ``tests/ops/test_silence.py``."""

from __future__ import annotations

import tarfile

import pytest

from cave_ops.commands import _server

from .test_backup import archives, backups  # noqa: F401  (backups is a fixture)

TOKEN = "tk_notarealtokennotarealtoken"
URL = f"https://:{TOKEN}@ntfy.example.invalid/example-4f9c27d1b8e3"
OTHER = "https://ntfy.example.invalid/example-other"


@pytest.fixture(autouse=True)
def steady_free_space(monkeypatch):
    """Two runs of ``status`` are compared line by line here, and what other programs write in
    between must not show in the line with the free space."""
    real = _server.free_bytes

    def steady(path):
        real(path)  # an unknown place stays unknown
        return 82 * 1024**3

    monkeypatch.setattr(_server, "free_bytes", steady)


def set_variable(server, ctx, value: str) -> None:
    env = server.root / ".env"
    kept = [
        line for line in env.read_text().splitlines() if not line.startswith("CAVE_SILENCE_URL")
    ]
    env.write_text("\n".join([*kept, f"CAVE_SILENCE_URL='{value}'"]) + "\n")
    ctx.env["CAVE_SILENCE_URL"] = value


def test_status_without_the_variable_says_nothing_of_the_alarm(server, run_cave, ctx):
    before = run_cave("status")

    set_variable(server, ctx, "")
    after = run_cave("status")

    assert (after.code, after.out, after.err) == (before.code, before.out, before.err)
    assert "Silence" not in before.out + before.err
    assert not (server.data / ".cave" / "silence.json").exists()


def test_status_shows_one_line_more_without_the_address_and_the_same_exit_status(
    server, run_cave, ctx
):
    before = run_cave("status")
    set_variable(server, ctx, URL)

    after = run_cave("status")

    assert after.code == before.code
    added = [line for line in after.out.splitlines() if line not in before.out.splitlines()]
    assert added == ["Silence alarm: NOT ARMED: no report has worked yet"]
    assert "ntfy.example" not in after.out + after.err


def test_status_goes_on_when_the_line_cannot_be_made(server, run_cave, ctx, monkeypatch):
    from cave_ops import silence

    def explode(ctx):
        raise RuntimeError(URL)

    before = run_cave("status")
    monkeypatch.setattr(silence, "describe", explode)

    after = run_cave("status")

    assert after.code == before.code
    assert "Silence alarm: could not be looked at: RuntimeError" in after.out
    assert TOKEN not in after.out + after.err


def test_the_record_is_in_no_backup(server, run_cave, backups):  # noqa: F811
    (server.data / ".cave" / "silence.json").write_text("{}\n")
    (server.data / ".cave" / ".silence.json.123.tmp").write_text("{}\n")

    assert run_cave("backup").code == 0

    [archive] = archives(backups)
    with tarfile.open(archive) as tar:
        names = tar.getnames()
    assert "data/.cave/mqtt-credentials" in names
    assert not [name for name in names if "silence" in name]


def test_a_restore_leaves_the_running_alarm(server, run_cave, backups):  # noqa: F811
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    record = server.data / ".cave" / "silence.json"
    record.write_text("running\n")

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    assert record.read_text() == "running\n"
    assert "CAVE_SILENCE_URL" not in result.out + result.err


@pytest.mark.parametrize(
    ("archived", "current", "said"),
    [
        (
            "",
            URL,
            "CAVE_SILENCE_URL is now the archive's (empty: no silence alarm); check it in .env. "
            "The old address gets one last alarm.",
        ),
        (
            OTHER,
            URL,
            "CAVE_SILENCE_URL is now the archive's (set); check it in .env. The old address gets "
            "one last alarm.",
        ),
        (URL, "", "CAVE_SILENCE_URL is now the archive's (set); check it in .env."),
        (URL, URL, None),
    ],
)
def test_a_restore_says_that_the_address_changed_without_printing_it(
    server,
    run_cave,
    ctx,
    journal,
    backups,  # noqa: F811
    archived,
    current,
    said,
):
    set_variable(server, ctx, archived)
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    set_variable(server, ctx, current)

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    printed = result.out + result.err
    if said is None:
        assert "CAVE_SILENCE_URL" not in printed
    else:
        assert said in printed
        assert ("one last alarm" in printed) == ("one last alarm" in said)
    assert TOKEN not in printed + "\n".join(journal)
    assert "example-other" not in printed + "\n".join(journal)
