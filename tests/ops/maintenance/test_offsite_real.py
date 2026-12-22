"""``cave offsite`` with the real ``age`` and the real ``rclone`` against its local backend
(work package 75): a night's upload and test, and the day after the fire, up to ``cave restore``.

Docker is faked as in the other tests here. The tools are Debian's and Ubuntu's ``age`` and
``rclone`` packages, which the pipeline installs; without them these tests are skipped, unless
``CAVE_REQUIRE_OFFSITE_TOOLS=1`` says that they have to be there.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cave_ops import offsite
from cave_ops.paths import Paths
from cave_ops.runner import SubprocessRunner

TOOLS = ("age", "age-keygen", "rclone")
MISSING = [
    tool for tool in TOOLS if shutil.which(tool, path="/usr/local/bin:/usr/bin:/bin") is None
]
pytestmark = pytest.mark.skipif(
    bool(MISSING) and os.environ.get("CAVE_REQUIRE_OFFSITE_TOOLS") != "1",
    reason=f"not installed: {', '.join(MISSING)}",
)
DB = "homeassistant/home-assistant_v2.db"


class RealTools:
    """``age``, ``age-keygen`` and ``rclone`` (behind ``env -i``) for real, the rest as before."""

    def __init__(self, others: Any) -> None:
        self.others = others

    def run(self, args: Any, **kwargs: Any) -> Any:
        if str(args[0]) in ("age", "age-keygen", "env"):
            return SubprocessRunner().run(args, **kwargs)
        kwargs.pop("sink", None)
        return self.others.run(args, **kwargs)


def make_database(path: Path) -> None:
    """A real database like Home Assistant's, large enough to span many pages."""
    path.unlink()
    database = sqlite3.connect(path)
    database.execute("CREATE TABLE states (payload BLOB)")
    database.executemany("INSERT INTO states VALUES (?)", [(os.urandom(512),)] * 500)
    database.commit()
    database.close()


def new_host(server, ctx, tmp_path: Path) -> Path:
    """A freshly provisioned server, as in ``test_backup``: a clone, no .env, no state. The
    state directory to restore into."""
    root = tmp_path / "new-host" / "checkout"
    root.parent.mkdir()
    subprocess.run(
        ["git", "clone", "-q", str(server.origin), str(root)],
        check=True,
        env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
    )
    data = tmp_path / "new-host" / "state"
    ctx.paths = Paths(root=root, data=root / "data")
    server.stack.running = None
    server.stack.data = data
    return data


@pytest.fixture
def provider(server, ctx, tmp_path, monkeypatch) -> Path:
    """A server with rclone's settings for a local provider, and the folder that is it."""
    assert not MISSING, f"required and not installed: {MISSING}"
    spool = ctx.host / offsite.SPOOL_BELOW
    (spool / "config").mkdir(parents=True)
    (spool / "outbox").mkdir()
    (spool / "config" / "rclone.conf").write_text("[remote]\ntype = local\n")
    folder = tmp_path / "provider" / "box"
    ctx.env[offsite.TO] = f"remote:{folder}"
    ctx.env["CAVE_BACKUP_DIR"] = str(tmp_path / "backups")
    ctx.runner = RealTools(ctx.runner)
    monkeypatch.setattr("cave_ops.commands.offsite._is_terminal", lambda ctx: True)
    make_database(server.data / DB)
    return folder


def typed(ctx, run_cave, secret_text: str, option: str) -> Any:
    ctx.stdin = io.StringIO(secret_text + "\n")
    return run_cave("offsite", option)


def new_key(ctx, run_cave) -> str:
    shown = run_cave("offsite", "--new-key")
    assert shown.code == 0, shown.err
    [secret] = re.findall(r"AGE-SECRET-KEY-1[0-9A-Z]{58}", shown.out)
    assert typed(ctx, run_cave, secret[-6:], "--confirm-key").code == 0
    return secret


def test_a_night_and_the_day_after_the_fire(server, run_cave, ctx, provider, tmp_path, state_tree):
    secret = new_key(ctx, run_cave)
    assert run_cave("backup").code == 0
    [archive] = (tmp_path / "backups").iterdir()
    content = archive.read_bytes()

    night = run_cave("offsite")

    assert night.code == 0, night.out + night.err
    [sent] = provider.iterdir()
    assert sent.name.endswith(".age")
    assert sent.read_bytes().startswith(b"age-encryption.org/v1\n")
    record = offsite.read(ctx.paths)
    assert record is not None
    assert record.tested == "passed", night.out
    assert run_cave("offsite", "--check").code == 0
    assert secret not in night.out + night.err

    # A byte changed at the provider is noticed, and put back for what follows.
    good = sent.read_bytes()
    sent.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
    assert run_cave("offsite", "--check").code == 1
    sent.write_bytes(good)

    # The house is gone: a fresh machine with the provider's access and the key.
    old_state = state_tree(server.data)
    shutil.rmtree(ctx.host / offsite.KEYS_BELOW)
    shutil.rmtree(tmp_path / "backups")
    shutil.rmtree(server.data / ".cave")
    data = new_host(server, ctx, tmp_path)
    into = tmp_path / "fetched"
    ctx.env = {"CAVE_BACKUP_DIR": str(into)}
    assert typed(ctx, run_cave, secret, "--import-key").code == 0

    fetched = run_cave("offsite", "--fetch", "--from", f"remote:{provider}")

    assert fetched.code == 0, fetched.out + fetched.err
    assert (into / archive.name).read_bytes() == content
    restored = run_cave("restore", str(into / archive.name), "--data", str(data), "--no-start")
    assert restored.code == 0, restored.out + restored.err
    with sqlite3.connect(data / DB) as database:
        assert database.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    new_state = state_tree(data)
    for name in (DB, f"{DB}-wal", f"{DB}-shm"):
        old_state.pop(name, None)
        new_state.pop(name, None)
    old_state = {k: v for k, v in old_state.items() if not k.startswith(".cave")}
    assert {k: v for k, v in new_state.items() if not k.startswith(".cave")} == old_state


def test_the_wrong_key_opens_nothing(server, run_cave, ctx, provider, tmp_path):
    new_key(ctx, run_cave)
    assert run_cave("backup").code == 0
    assert run_cave("offsite").code == 0
    shutil.rmtree(ctx.host / offsite.KEYS_BELOW)
    new_key(ctx, run_cave)

    checked = run_cave("offsite", "--check")

    assert checked.code == 1
    assert "no key on this server opens the file" in checked.out + checked.err
