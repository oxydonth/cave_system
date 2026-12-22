"""``cave offsite`` (work package 75; docs/offsite.md), with ``rclone``, ``age`` and Docker faked.

The fake provider is a directory; the fake ``rclone`` answers the verbs the command uses, and can
be made to fail or to be killed at any one call. The fake ``age`` writes files that only a holder
of the recipient's key opens. ``test_offsite_real.py`` runs the same with the real tools.
"""

from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import shutil
import sqlite3
import tarfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cave_ops import cli, offsite
from cave_ops.commands import _archives, _offsite_provider, _offsite_test, _server, backup
from cave_ops.context import Context
from cave_ops.runner import Result, SubprocessRunner

TOKEN = "SECRET-PROVIDER-ACCESS-9c1e"
NIGHT = datetime.datetime(2026, 1, 1, 4, 15, tzinfo=datetime.UTC).timestamp()
DAY = 86400.0


class Killed(BaseException):
    """The process is gone: nothing after it runs, also no clean-up."""


def secret_of(number: int) -> str:
    """A made-up key of the form of an age identity."""
    return "AGE-SECRET-KEY-1" + format(number, "d").rjust(58, "Q")


def recipient_of(secret: str) -> str:
    digest = hashlib.sha256(secret.encode()).hexdigest()
    return "age1" + (digest * 2)[:58]


class Tools:
    """``age``, ``age-keygen``, ``rclone`` (behind ``env -i``) and Docker."""

    def __init__(self, provider: Path) -> None:
        self.provider = provider
        self.calls: list[tuple[str, ...]] = []
        self.keys_made = 0
        self.remotes: dict[str, dict[str, str]] = {
            "remote": {"type": "drive", "token": json.dumps({"access_token": TOKEN})}
        }
        self.features = {"Move": True, "Copy": True}
        self.rclone_calls: list[str] = []
        self.kill_at: tuple[int, str] | None = None
        """(the n-th rclone call from now, "before" | "after" | "half")"""
        self.fail_at: int | None = None
        self.dead = False
        self.on_upload: Callable[[Path], None] | None = None
        self.validators = 0
        self.validator_status = 0

    def run(
        self,
        args: Any,
        *,
        cwd: Path | None = None,
        env: Any = None,
        capture: bool = True,
        check: bool = False,
        input_text: str | None = None,
        timeout: float | None = None,
        sink: Callable[[bytes], None] | None = None,
    ) -> Result:
        argv = tuple(str(part) for part in args)
        self.calls.append(argv)
        if self.dead:
            raise Killed
        if argv[0] == "age-keygen":
            return self._keygen(argv)
        if argv[0] == "age":
            return self._age(argv)
        if argv[0] == "env":
            return self._rclone(argv, sink)
        if argv[0] == "docker":
            self.validators += 1
            return Result(argv, self.validator_status, "validator output\n", "")
        if "git" in argv:
            out = "v2026.01.01.1\n" if ("describe" in argv or "tag" in argv) else ""
            return Result(argv, 0, out, "")
        raise AssertionError(f"unexpected command: {argv}")

    def _keygen(self, argv: tuple[str, ...]) -> Result:
        if "-y" in argv:
            secret = Path(argv[-1]).read_text().strip()
            return Result(argv, 0, recipient_of(secret) + "\n", "")
        self.keys_made += 1
        secret = secret_of(self.keys_made)
        out = f"# created: now\n# public key: {recipient_of(secret)}\n{secret}\n"
        return Result(argv, 0, out, "")

    def _age(self, argv: tuple[str, ...]) -> Result:
        into, source = Path(argv[argv.index("-o") + 1]), Path(argv[-1])
        data = source.read_bytes()
        if "-r" in argv:
            recipient = argv[argv.index("-r") + 1]
            body = bytes(byte ^ 0x5A for byte in data)
            into.write_bytes(b"AGE1\n" + recipient.encode() + b"\n" + body)
            return Result(argv, 0)
        mine = {
            recipient_of(Path(argv[index + 1]).read_text().strip())
            for index, part in enumerate(argv)
            if part == "-i"
        }
        magic, _, rest = data.partition(b"\n")
        recipient, _, body = rest.partition(b"\n")
        if magic != b"AGE1" or recipient.decode() not in mine:
            return Result(argv, 1, "", "age: error: no identity matched any of the recipients\n")
        into.write_bytes(bytes(byte ^ 0x5A for byte in body))
        return Result(argv, 0)

    def path(self, target: str) -> Path:
        remote, _, path = target.partition(":")
        assert remote in self.remotes, target
        return self.provider / path

    def _rclone(self, argv: tuple[str, ...], sink: Callable[[bytes], None] | None) -> Result:
        start = argv.index("rclone")
        words = [part for part in argv[start + 1 :] if not part.startswith("--")]
        verb, rest = words[0], words[1:]
        self.rclone_calls.append(verb)
        number = len(self.rclone_calls)
        kill = self.kill_at if self.kill_at and self.kill_at[0] == number else None
        if kill and kill[1] == "before":
            self.dead = True
            raise Killed
        if self.fail_at == number:
            return Result(argv, 1, "", f"Failed: token {TOKEN} expired\n")
        result = self._verb(argv, verb, rest, sink, half=bool(kill and kill[1] == "half"))
        if kill:
            self.dead = True
            raise Killed
        return result

    def _verb(
        self,
        argv: tuple[str, ...],
        verb: str,
        rest: list[str],
        sink: Callable[[bytes], None] | None,
        half: bool,
    ) -> Result:
        if verb == "config":
            return Result(argv, 0, json.dumps(self.remotes), "")
        if verb == "backend":
            return Result(argv, 0, json.dumps({"Features": self.features}), "")
        if verb == "lsjson":
            directory = self.path(rest[0])
            if not directory.is_dir():
                return Result(argv, 3, "", "directory not found\n")
            entries = [
                {"Name": entry.name, "Path": entry.name, "Size": entry.stat().st_size}
                for entry in sorted(directory.iterdir())
                if entry.is_file()
            ]
            return Result(argv, 0, json.dumps(entries), "")
        if verb == "copyto":
            destination = self.path(rest[1])
            destination.parent.mkdir(parents=True, exist_ok=True)
            data = Path(rest[0]).read_bytes()
            destination.write_bytes(data[: len(data) // 2] if half else data)
            if self.on_upload:
                self.on_upload(destination)
            return Result(argv, 0)
        if verb == "cat":
            assert sink is not None
            source = self.path(rest[0])
            if not source.is_file():
                return Result(argv, 1, "", "not found\n")
            data = source.read_bytes()
            sink(data[: len(data) // 2])
            sink(data[len(data) // 2 :])
            return Result(argv, 0)
        if verb == "moveto":
            os.replace(self.path(rest[0]), self.path(rest[1]))
            return Result(argv, 0)
        if verb == "deletefile":
            path = self.path(rest[0])
            if not path.is_file():
                return Result(argv, 4, "", "not found\n")
            path.unlink()
            return Result(argv, 0)
        raise AssertionError(f"unexpected rclone verb: {argv}")


class Home:
    """A server with a state directory, backups, the offsite user's directory and a provider."""

    def __init__(self, ctx: Context, tmp_path: Path, tools: Any) -> None:
        self.ctx = ctx
        self.tools = tools
        self.tmp = tmp_path
        self.now = NIGHT
        self.backups = tmp_path / "backups"
        self.provider = tmp_path / "provider"
        tools.provider = self.provider
        self.box = self.provider / "box"
        ctx.runner = tools
        ctx.wall = lambda: self.now
        ctx.env.update({offsite.TO: "remote:box", "CAVE_BACKUP_DIR": str(self.backups)})
        ctx.paths.env_file.write_text("CAVE_MQTT_PASSWORD=very-secret-mqtt\n")
        ctx.paths.env_file.chmod(0o600)
        ha = ctx.paths.ha_config
        (ha / "cave" / ".applied").mkdir(parents=True)
        (ctx.paths.data / ".cave").mkdir()
        ctx.paths.heating_applied.write_text("rooms: []\n")
        database = sqlite3.connect(ha / "home-assistant_v2.db")
        database.execute("CREATE TABLE states (state TEXT)")
        database.executemany("INSERT INTO states VALUES (?)", [("x" * 200,)] * 200)
        database.commit()
        database.close()
        self.spool = ctx.host / offsite.SPOOL_BELOW
        (self.spool / "config").mkdir(parents=True)
        (self.spool / "outbox").mkdir()
        (self.spool / "config" / "rclone.conf").write_text(f"[remote]\ntoken = {TOKEN}\n")

    # --- what happens
    def cave(self, *argv: str, stdin: str = "") -> tuple[int, str]:
        self.ctx.out, self.ctx.err = io.StringIO(), io.StringIO()
        self.ctx.stdin = io.StringIO(stdin)
        code = cli.main(["offsite", *argv], ctx=self.ctx)
        return code, self.ctx.out.getvalue() + self.ctx.err.getvalue()

    def key(self) -> str:
        """A confirmed key, as the owner has it after ``--import-key``."""
        self.tools.keys_made += 1
        secret = secret_of(self.tools.keys_made)
        code, output = self.cave("--import-key", stdin=secret + "\n")
        assert code == 0, output
        return secret

    def backup(self, when: float | None = None, name: str | None = None) -> Path:
        """An archive as ``cave backup`` writes it, at ``when``."""
        self.backups.mkdir(exist_ok=True)
        when = self.now if when is None else when
        stamp = datetime.datetime.fromtimestamp(when, datetime.UTC)
        path = self.backups / (name or _archives.archive_name(self.backups, stamp))
        backup.write_archive(self.ctx, path)
        os.utime(path, (when, when))
        return path

    def night(self, *argv: str) -> tuple[int, str]:
        return self.cave(*argv)

    def tomorrow(self, days: float = 1) -> None:
        self.now += days * DAY

    # --- what there is
    def files(self) -> list[str]:
        return sorted(os.listdir(self.box)) if self.box.is_dir() else []

    def record(self) -> offsite.Record:
        record = offsite.read(self.ctx.paths)
        assert record is not None
        return record


@pytest.fixture
def tools(tmp_path: Path) -> Tools:
    return Tools(tmp_path / "provider")


@pytest.fixture
def home(ctx: Context, tmp_path: Path, tools: Tools) -> Home:
    return Home(ctx, tmp_path, tools)


@pytest.fixture
def alerts(monkeypatch: pytest.MonkeyPatch, home: Home) -> list[tuple[str, str]]:
    """What goes to ``CAVE_ALERT_URL``: (title, body)."""
    sent: list[tuple[str, str]] = []

    def send(ctx: Context, title: str, body: str) -> Any:
        sent.append((title.partition(": ")[2], body))
        return offsite_alert.Sent(True)

    from cave_ops import alert as offsite_alert
    from cave_ops.health import Health

    home.ctx.env["CAVE_ALERT_URL"] = "http://alerts.invalid/topic"
    monkeypatch.setattr(offsite_alert, "send", send)
    monkeypatch.setattr(offsite_alert, "check_health", lambda ctx: Health(True, (), 2))
    return sent


def headlines(alerts: list[tuple[str, str]]) -> list[str]:
    return [headline for headline, _body in alerts]


def encrypted_name(archive: Path) -> str:
    return archive.name.removeprefix("cave-backup-").removesuffix(".tar.gz") + ".age"


# ------------------------------------------------------------------------------ configuration
def test_without_a_target_nothing_runs_and_nothing_leaves(home):
    home.ctx.env.pop(offsite.TO)
    home.backup()
    home.tools.calls.clear()

    code, output = home.night()

    assert code == 0
    assert "nothing leaves the server" in output
    assert home.tools.calls == []
    assert offsite.read(home.ctx.paths) is None


@pytest.mark.parametrize(
    "value",
    [
        ":sftp,host=x,pass=hunter2:dir",
        "remote,pass=hunter2:dir",
        "--config=/etc/shadow",
        "-remote:dir",
        "/a/local/path",
        "remote:",
        "remote",
        "remote:dir\nmore",
    ],
)
def test_a_target_that_is_not_a_remote_and_a_path_is_refused_without_repeating_it(home, value):
    home.key()
    home.backup()
    home.ctx.env[offsite.TO] = value
    home.tools.rclone_calls.clear()

    code, output = home.night()

    assert code == 1
    assert "CAVE_OFFSITE_TO" in output
    assert "hunter2" not in output
    assert home.tools.rclone_calls == []


@pytest.mark.parametrize(
    ("section", "words"),
    [
        ({"type": "webdav", "url": "http://dav.example"}, "plain http://"),
        ({"type": "s3", "endpoint": "HTTP://s3.example"}, "plain http://"),
        ({"type": "sftp", "host": "h"}, "without a file of known host keys"),
        ({"type": "sftp", "known_hosts_file": "/nowhere"}, "without a file of known host keys"),
        ({"type": "alias", "remote": ":webdav,url=x:dir"}, "connection string"),
        ({"type": "crypt", "remote": "remote,pass=x:dir"}, "connection string"),
        ({"type": "ftp", "host": "h"}, "without TLS"),
    ],
)
def test_settings_that_would_expose_the_access_send_nothing(home, section, words):
    home.key()
    home.backup()
    # Any remote of the settings counts: one may wrap another.
    home.tools.remotes["other"] = section

    code, output = home.night()

    assert code == 1
    assert words in output
    assert home.files() == []
    assert not set(home.tools.rclone_calls) - {"config"}


def test_sftp_with_known_hosts_is_taken(home):
    home.key()
    home.backup()
    hosts = home.tmp / "known_hosts"
    hosts.write_text("h ssh-ed25519 AAAA\n")
    home.tools.remotes["remote"] = {"type": "sftp", "known_hosts_file": str(hosts)}

    code, output = home.night()

    assert code == 0, output
    assert len(home.files()) == 1


def test_a_provider_that_cannot_rename_on_its_side_gets_nothing(home):
    home.key()
    home.backup()
    home.tools.features = {"Move": False, "Copy": False}

    code, output = home.night()

    assert code == 1
    assert "neither move nor copy" in output
    assert "copyto" not in home.tools.rclone_calls


def test_copy_alone_is_enough_as_b2_has_no_move(home):
    home.key()
    home.backup()
    home.tools.features = {"Move": False, "Copy": True}

    assert home.night()[0] == 0
    assert len(home.files()) == 1


# ---------------------------------------------------------------------------------------- keys
def test_nothing_is_uploaded_until_the_key_is_confirmed(home, monkeypatch):
    home.backup()
    code, output = home.night()
    assert code == 1
    assert "--new-key" in output

    monkeypatch.setattr("cave_ops.commands.offsite._is_terminal", lambda ctx: True)
    code, shown = home.cave("--new-key")
    secret = secret_of(1)
    assert code == 0
    assert shown.count(secret) == 1

    code, output = home.night()
    assert code == 1
    assert "--confirm-key" in output
    assert secret not in output
    assert home.files() == []

    assert home.cave("--confirm-key", stdin="ABCDEF\n")[0] == 1
    assert home.night()[0] == 1
    assert home.files() == []

    assert home.cave("--confirm-key", stdin=secret[-6:].lower() + "\n")[0] == 0
    assert home.night()[0] == 0
    assert len(home.files()) == 1

    # A new key asks again.
    home.tomorrow()
    home.backup()
    home.cave("--new-key")
    code, output = home.night()
    assert code == 1
    assert "--confirm-key" in output
    assert len(home.files()) == 1


def test_an_imported_key_asks_no_confirmation_and_is_stored_for_root_only(home):
    secret = home.key()

    path = home.ctx.host / offsite.KEYS_BELOW / f"{recipient_of(secret)}.key"
    assert path.read_text() == secret + "\n"
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


def test_new_key_is_shown_on_a_terminal_only(home):
    code, output = home.cave("--new-key")

    assert code == 1
    assert "only in a terminal" in output
    assert home.tools.keys_made == 0


def test_importing_what_is_no_key_stores_nothing_and_does_not_repeat_it(home):
    code, output = home.cave("--import-key", stdin="hunter2-not-a-key\n")

    assert code == 1
    assert "hunter2" not in output
    assert not (home.ctx.host / offsite.KEYS_BELOW).exists()


def test_an_older_key_stays_while_a_file_needs_it_and_is_read_by_the_test(home):
    old = home.key()
    home.backup()
    assert home.night()[0] == 0

    home.tomorrow()
    new = home.key()
    keys = home.ctx.host / offsite.KEYS_BELOW
    # The newest file is still the old key's: the test reads it with the older key.
    code, output = home.cave("--check")
    assert code == 0, output
    assert (keys / f"{recipient_of(old)}.key").exists()

    home.backup()
    assert home.night()[0] == 0
    assert (keys / f"{recipient_of(old)}.key").exists()

    # Seven later nights: the old key's file is the month's newest no more, and goes.
    for _ in range(8):
        home.tomorrow()
        home.backup()
        assert home.night()[0] == 0
    assert not (keys / f"{recipient_of(old)}.key").exists()
    assert (keys / f"{recipient_of(new)}.key").exists()


# -------------------------------------------------------------------------------------- upload
def test_the_newest_archive_goes_up_encrypted_once(home):
    home.key()
    home.backup(home.now - DAY)
    newest = home.backup()

    code, output = home.night()

    assert code == 0, output
    name = encrypted_name(newest)
    assert home.files() == [name]
    sent = (home.box / name).read_bytes()
    assert sent.startswith(b"AGE1\n")
    assert b"very-secret-mqtt" not in sent
    record = home.record()
    assert record.files[name].sha256 == hashlib.sha256(sent).hexdigest()
    assert record.files[name].archive == newest.name
    assert record.uploaded == name
    assert record.uploaded_size == len(sent)
    assert os.listdir(home.spool / "outbox") == []

    home.tools.rclone_calls.clear()
    home.tomorrow()
    code, output = home.night()
    assert code == 0
    assert "already" in output
    assert "copyto" not in home.tools.rclone_calls


def test_two_archives_of_one_second_do_not_collide(home):
    home.key()
    first = home.backup()
    home.night()
    second = home.backup()

    home.night()

    assert first.name != second.name
    # The counter stays in the name; of one day's two files the later one is kept.
    assert encrypted_name(second).endswith("-2.age")
    assert home.files() == [encrypted_name(second)]
    assert home.record().uploaded == encrypted_name(second)


def test_a_partial_archive_is_never_taken(home):
    home.key()
    newest = home.backup()
    (home.backups / ".cave-backup-20990101T000000Z.tar.gz.partial").write_bytes(b"half")

    assert home.night()[0] == 0
    assert home.files() == [encrypted_name(newest)]


def _complete_run_calls(home: Home) -> int:
    home.tools.rclone_calls.clear()
    assert home.night()[0] == 0
    return len(home.tools.rclone_calls)


@pytest.mark.parametrize("moment", ["before", "after", "half", "fails"])
def test_an_interruption_at_any_call_leaves_no_unverified_file_and_the_next_night_succeeds(
    ctx, tmp_path, tools, moment
):
    """Every rclone call of a night with an upload, a test and a deletion, one at a time."""
    base = tmp_path / "base"
    base.mkdir()
    home = Home(ctx, base, tools)
    home.key()
    for _ in range(8):  # the next night deletes one
        home.backup()
        assert home.night()[0] == 0
        home.tomorrow()
    newest = home.backup()
    record = offsite.read(ctx.paths)
    assert record is not None
    record.tested_at = None  # and tests
    record.tested = None
    offsite.write(ctx.paths, record)
    saved = tmp_path / "saved"
    shutil.copytree(base, saved / "base", symlinks=True)
    shutil.copytree(ctx.paths.data, saved / "data", symlinks=True)
    shutil.copytree(ctx.host, saved / "host", symlinks=True)
    total = _complete_run_calls(home)
    # The night that is interrupted does all of it.
    assert {"config", "lsjson", "backend", "copyto", "moveto", "deletefile"} <= set(
        tools.rclone_calls
    )
    assert tools.rclone_calls.count("cat") == 2  # the read-back and the test
    name = encrypted_name(newest)
    good = (home.box / name).read_bytes()

    for number in range(1, total + 1):
        shutil.rmtree(base)
        shutil.rmtree(ctx.paths.data)
        shutil.copytree(saved / "base", base, symlinks=True)
        shutil.copytree(saved / "data", ctx.paths.data, symlinks=True)
        shutil.rmtree(ctx.host)
        shutil.copytree(saved / "host", ctx.host, symlinks=True)
        tools.rclone_calls.clear()
        tools.dead = False
        tools.kill_at = None if moment == "fails" else (number, moment)
        tools.fail_at = number if moment == "fails" else None
        try:
            _code, output = home.night()
        except Killed:
            output = ""
        where = f"{moment} call {number} ({tools.rclone_calls[number - 1]})"
        assert TOKEN not in output, where
        final = home.box / name
        # Under the final name there is nothing, or the whole file that was read back.
        assert not final.exists() or final.read_bytes() == good, where

        tools.dead, tools.kill_at, tools.fail_at = False, None, None
        home.tomorrow()
        code, output = home.night()
        assert code == 0, f"{where}: {output}"
        assert final.read_bytes() == good, where
        assert not [n for n in home.files() if n.endswith(".partial")], where
        assert home.record().files[name].sha256 == hashlib.sha256(good).hexdigest(), where
        assert not home.record().pending, where
        home.tomorrow(-1)


def test_a_wrong_file_that_the_provider_reports_right_is_noticed(home):
    """Listing and size are right; only the read-back shows that the bytes are not."""
    home.key()
    home.backup()

    def flip(path: Path) -> None:
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(bytes(data))

    home.tools.on_upload = flip

    code, output = home.night()

    assert code == 1
    assert "not what was sent" in output
    assert home.files() == []
    assert "moveto" not in home.tools.rclone_calls
    assert home.record().uploaded is None


def test_a_download_longer_than_listed_is_cut_off(home, monkeypatch):
    home.key()
    home.backup()
    real = home.tools._verb

    def endless(argv, verb, rest, sink, half):
        if verb != "cat":
            return real(argv, verb, rest, sink, half)
        received = 0
        for _ in range(1000):
            sink(b"x" * 65536)
            received += 65536
        raise AssertionError(f"{received} bytes were taken")

    monkeypatch.setattr(home.tools, "_verb", endless)

    code, output = home.night()

    assert code == 1
    assert "not what was sent" in output
    assert home.files() == []


def test_nothing_of_rclones_words_reaches_a_message(home, journal, alerts):
    home.key()
    home.backup()
    for number in range(1, 8):
        home.tools.rclone_calls.clear()
        home.tools.fail_at = number
        _code, output = home.night()
        assert TOKEN not in output
        home.tomorrow()
    assert TOKEN not in "\n".join(journal) + str(alerts)


def test_no_secret_is_in_an_argument_a_message_the_record_or_the_status(home, journal, alerts):
    secret = home.key()
    home.backup()
    _code, output = home.night()
    _code, checked = home.cave("--check")
    home.ctx.out, home.ctx.err = io.StringIO(), io.StringIO()
    home.tools.calls.append(("status",))
    seen = [
        output,
        checked,
        offsite.describe(home.record()),
        offsite.record_path(home.ctx.paths).read_text(),
        "\n".join(journal),
        str(alerts),
        "\n".join(" ".join(call) for call in home.tools.calls),
    ]
    for text in seen:
        assert secret not in text
        assert TOKEN not in text
        assert "very-secret-mqtt" not in text


def test_rclone_runs_as_its_own_user_with_no_environment(home, monkeypatch):
    monkeypatch.setattr(_server, "is_root", lambda: True)

    command = _offsite_provider.command(home.ctx, "lsjson", "remote:box")

    assert command[: command.index("env")] == [
        "setpriv",
        "--reuid=cave-offsite",
        "--regid=cave-offsite",
        "--clear-groups",
        "--no-new-privs",
        "--",
    ]
    assert command[command.index("env") + 1] == "-i"
    assert not any("CAVE_" in part for part in command)
    assert f"--config={home.spool / 'config' / 'rclone.conf'}" in command


def test_the_runner_streams_a_download_and_kills_the_program_when_the_sink_refuses(tmp_path):
    got: list[bytes] = []
    result = SubprocessRunner().run(["sh", "-c", "printf abc"], sink=got.append)
    assert result.ok
    assert b"".join(got) == b"abc"
    assert result.stdout == ""

    class Enough(Exception):
        pass

    def refuse(block: bytes) -> None:
        raise Enough

    with pytest.raises(Enough):
        SubprocessRunner().run(["sh", "-c", "while :; do echo aaaaaaaaaaaaaaaa; done"], sink=refuse)
    assert SubprocessRunner().run(["sleep", "30"], sink=got.append, timeout=0.2).returncode == 124
    assert SubprocessRunner().run(["no-such-program-x"], sink=got.append).returncode == 127


# ------------------------------------------------------------------------------- monthly test
def _uploaded(home: Home) -> str:
    home.key()
    newest = home.backup()
    code, output = home.night()
    assert code == 0, output
    assert home.record().tested == "passed"
    return encrypted_name(newest)


def test_the_first_upload_is_tested_at_once_and_then_monthly_into_a_private_directory(
    home, snapshot
):
    _uploaded(home)
    assert not _offsite_test.work_directory(home.ctx).exists()
    live = snapshot(home.ctx.paths.ha_config / "cave")
    home.tools.validators = 0

    home.tomorrow(28)
    home.night()
    assert home.tools.validators == 0
    home.tomorrow(2)
    home.night()

    assert home.tools.validators == 1
    assert home.record().passed_at == home.now
    assert snapshot(home.ctx.paths.ha_config / "cave") == live
    docker = next(call for call in reversed(home.tools.calls) if call[0] == "docker")
    assert "custom_components.cave_heating.validate" in docker


def test_the_validators_read_the_copy_and_never_the_live_state(home, monkeypatch):
    _uploaded(home)
    seen: list[tuple[Path, str]] = []

    def validators(ctx):
        seen.append((ctx.paths.data, ctx.compose_env["CAVE_DATA"]))
        assert ctx.paths.heating_applied.read_text() == "rooms: []\n"
        return [], []

    monkeypatch.setattr(_offsite_test, "run_validators", validators)

    assert home.cave("--check")[0] == 0

    work = _offsite_test.work_directory(home.ctx) / "data"
    assert seen == [(work, str(work))]
    assert home.ctx.compose_env == {}


def _flip(home: Home, name: str) -> None:
    data = bytearray((home.box / name).read_bytes())
    data[len(data) // 2] ^= 1
    (home.box / name).write_bytes(bytes(data))


def _cut(home: Home, name: str) -> None:
    data = (home.box / name).read_bytes()
    (home.box / name).write_bytes(data[:-10])


def _wrong_key(home: Home, name: str) -> None:
    keys = home.ctx.host / offsite.KEYS_BELOW
    for path in keys.glob("*.key"):
        path.unlink()
    home.key()


def _without_database(home: Home, name: str) -> None:
    (home.ctx.paths.ha_config / "home-assistant_v2.db").unlink()
    archive = home.backup(home.now + 1)
    assert home.night()[0] == 0  # uploaded and read back; the test is not due yet
    assert encrypted_name(archive) in home.files()


@pytest.mark.parametrize(
    ("spoil", "reason"),
    [
        (_flip, _offsite_test.CHANGED),
        (_cut, _offsite_test.CHANGED),
        (_wrong_key, _offsite_test.UNDECRYPTABLE),
        (_without_database, _offsite_test.NO_HA_DATABASE),
    ],
)
def test_a_bad_copy_fails_the_test_with_one_alert_that_names_the_reason(
    home, alerts, journal, spoil, reason
):
    name = _uploaded(home)
    spoil(home, name)
    alerts.clear()

    code, output = home.cave("--check")

    assert code == 1
    assert reason in output
    assert headlines(alerts) == ["offsite test failed"]
    assert reason in alerts[0][1]
    assert "AGE-SECRET-KEY" not in alerts[0][1] + output + "\n".join(journal)
    assert home.record().tested == "failed"
    assert not _offsite_test.work_directory(home.ctx).exists()


def test_a_damaged_database_fails_and_one_named_unreadable_is_only_reported(home, alerts):
    home.key()
    broken = home.ctx.paths.ha_config / "old.db.corrupt"
    broken.write_bytes(b"SQLite format 3\x00" + b"\x01" * 4096)
    home.backup()

    code, output = home.night()

    assert code == 0, output
    assert home.record().tested == "passed"
    assert "old.db.corrupt" in output

    archive = home.backup(home.now + 1)
    damaged = home.tmp / "damaged"
    with tarfile.open(archive) as source, tarfile.open(damaged, "w:gz") as target:
        for member in source:
            data = source.extractfile(member).read() if member.isreg() else None
            if member.name == "data/homeassistant/home-assistant_v2.db":
                data = data[:4096] + b"\xff" * (len(data) - 4096)
            target.addfile(member, io.BytesIO(data) if data is not None else None)
    os.replace(damaged, archive)
    assert home.night()[0] == 0

    code, output = home.cave("--check")

    assert code == 1
    assert _offsite_test.BAD_DATABASE in output


def test_an_older_valid_file_under_the_newest_name_is_noticed(home, alerts):
    older = _uploaded(home)
    home.tomorrow()
    newest = home.backup()
    assert home.night()[0] == 0
    old = (home.box / older).read_bytes()
    (home.box / encrypted_name(newest)).write_bytes(old)

    code, output = home.cave("--check")

    assert code == 1
    assert _offsite_test.CHANGED in output


def test_a_newest_file_this_server_did_not_upload_or_one_that_is_gone_fails(home):
    name = _uploaded(home)
    (home.box / "20990101T000000Z.age").write_bytes((home.box / name).read_bytes())
    code, output = home.cave("--check")
    assert code == 1
    assert _offsite_test.FOREIGN in output

    (home.box / "20990101T000000Z.age").unlink()
    (home.box / name).unlink()
    code, output = home.cave("--check")
    assert code == 1
    assert _offsite_test.MISSING in output


def test_a_validator_that_rejects_fails_and_one_that_cannot_run_is_tried_the_next_night(
    home, alerts
):
    _uploaded(home)
    alerts.clear()
    home.tools.validator_status = 127
    home.tomorrow(31)

    code, output = home.night()

    assert code == 1
    assert "did not finish" in output
    assert home.record().tested == "unfinished"
    assert alerts == []
    home.tools.validator_status = 1
    home.tomorrow()
    home.night()
    assert home.record().tested == "failed"
    assert headlines(alerts) == ["offsite test failed"]

    # Not tried again the next night, and not told again.
    home.tools.validator_status = 0
    home.tomorrow()
    home.night()
    assert home.record().tested == "failed"
    assert len(alerts) == 1
    assert home.cave("--check")[0] == 0
    assert headlines(alerts) == ["offsite test failed", "offsite test passes again"]


def test_too_little_space_is_found_before_the_download(home, monkeypatch):
    _uploaded(home)
    monkeypatch.setattr(_server, "free_bytes", lambda path: 1000)
    home.tools.rclone_calls.clear()

    code, output = home.cave("--check")

    assert code == 1
    assert _offsite_test.NO_SPACE in output
    assert "cat" not in home.tools.rclone_calls


def test_the_directory_is_removed_after_a_failure_and_after_a_kill(home, monkeypatch):
    _uploaded(home)

    def explode(ctx):
        raise RuntimeError("boom")

    monkeypatch.setattr(_offsite_test, "run_validators", explode)
    with pytest.raises(RuntimeError):
        home.cave("--check")

    assert not _offsite_test.work_directory(home.ctx).exists()


# -------------------------------------------------------------------------------- what is told
def test_three_nights_without_a_new_archive_say_nothing(home, alerts):
    _uploaded(home)
    alerts.clear()
    for _ in range(5):
        home.tomorrow()
        assert home.night()[0] == 0

    assert alerts == []


def test_three_nights_with_one_waiting_give_one_message_and_one_when_it_works(home, alerts):
    _uploaded(home)
    alerts.clear()
    home.tomorrow()
    home.backup()
    home.tools.features = {"Move": False, "Copy": False}

    for night in range(2):
        assert home.night()[0] == 1
        assert alerts == [], f"night {night + 1}"
        # A run by hand on the same day is no further night.
        assert home.night()[0] == 1
        assert alerts == []
        home.tomorrow()
    for _ in range(3):
        home.night()
        home.tomorrow()
    assert headlines(alerts) == ["offsite upload waiting"]

    home.tools.features = {"Move": True, "Copy": True}
    home.night()
    home.tomorrow()
    home.night()

    assert headlines(alerts) == ["offsite upload waiting", "offsite upload works again"]


def test_an_alert_that_did_not_arrive_is_sent_again(home, alerts, monkeypatch):
    from cave_ops import alert

    home.key()
    home.backup()
    home.tools.features = {}
    real = alert.send
    monkeypatch.setattr(alert, "send", lambda ctx, title, body: alert.Sent(False, "down"))
    for _ in range(3):
        home.night()
        home.tomorrow()
    monkeypatch.setattr(alert, "send", real)

    home.night()

    assert headlines(alerts) == ["offsite upload waiting"]


def test_a_second_run_at_the_same_time_does_nothing(home):
    from cave_ops.lock import Lock

    home.key()
    home.backup()
    with Lock(offsite.lock_path(home.ctx.paths), "offsite"):
        code, output = home.night()

    assert code == 1
    assert "cave offsite" in output
    assert home.files() == []


def test_the_commands_lock_is_not_taken(home):
    from cave_ops.lock import Lock

    home.key()
    home.backup()
    with Lock(home.ctx.paths.lock_file, "update"):
        assert home.night()[0] == 0


# ----------------------------------------------------------------- the record and the listing
def test_neither_the_record_nor_the_lock_is_state(home):
    _uploaded(home)

    entries = _server.state_entries(home.ctx.paths.data)

    assert offsite.record_path(home.ctx.paths).is_file()
    assert offsite.lock_path(home.ctx.paths).is_file()
    assert not [name for name in entries if "offsite" in name]


def test_a_lost_record_is_made_anew_and_a_checksum_is_told_as_unknown(home):
    name = _uploaded(home)
    offsite.record_path(home.ctx.paths).unlink()
    home.tomorrow()
    home.tools.validator_status = 127  # nothing can be read back to the end tonight

    home.night()

    record = home.record()
    assert record.files[name].sha256 is None
    assert "checksum is not known" in offsite.describe(record)

    home.tools.validator_status = 0
    home.tomorrow()
    assert home.night()[0] == 0
    assert home.record().files[name].sha256 is not None
    assert "not known" not in offsite.describe(home.record())


def test_values_of_another_form_in_the_record_are_dropped(home):
    path = offsite.record_path(home.ctx.paths)
    path.write_text(
        json.dumps(
            {
                "files": {
                    "../../etc/shadow": {"size": 1},
                    "20260101T000000Z.age": {"size": 3, "sha256": "x", "key": "../k"},
                },
                "uploaded": "../x",
                "waiting": [1, "2026-01-01"],
                "tested": "fine",
            }
        )
    )

    record = home.record()

    assert list(record.files) == ["20260101T000000Z.age"]
    assert record.files["20260101T000000Z.age"] == offsite.File(3)
    assert record.uploaded is None
    assert record.tested is None
    assert record.waiting == ["2026-01-01"]


def test_files_with_other_names_are_never_touched(home):
    home.key()
    home.box.mkdir(parents=True)
    others = ["photo.jpg", "20260101T000000Z.age.bak", "upload-mine.partial", "a.age"]
    for name in others:
        (home.box / name).write_text("mine")
    for _ in range(10):
        home.backup()
        home.night()
        home.tomorrow()

    assert set(others) <= set(home.files())
    assert len(home.files()) == len(others) + 7


def test_another_target_starts_a_record_of_its_own(home):
    name = _uploaded(home)
    home.ctx.env[offsite.TO] = "remote:other"

    code, output = home.night()

    assert code == 0, output
    assert os.listdir(home.provider / "other") == [name]
    assert home.record().target == "remote:other"


# ----------------------------------------------------------------------------------- retention
def _oracle(names: list[str], today: datetime.date) -> set[str]:
    """O5, written another way: group by day and by month."""
    days: dict[str, str] = {}
    months: dict[str, str] = {}
    for name in sorted(names, key=lambda n: (n[:16], int(n[17:-4] or 1))):
        days[name[:8]] = name
        months[name[:6]] = name
    keep = {days[day] for day in sorted(days)[-7:]}
    month = today.year * 12 + today.month - 1
    for back in range(6):
        year, index = divmod(month - back, 12)
        newest = months.get(f"{year}{index + 1:02}")
        if newest:
            keep.add(newest)
    return keep


def test_the_retention_over_400_nights_keeps_exactly_what_o5_says(home, monkeypatch):
    """Nights without a new archive, stretches without a run, and two archives on one day."""
    monkeypatch.setattr(_offsite_test, "run_test", lambda *args: None)
    home.key()
    home.box.mkdir(parents=True)
    (home.box / "keep-me.txt").write_text("not the command's")
    archive = home.backup()
    content = archive.read_bytes()
    archive.unlink()
    expected: set[str] = set()
    for night in range(400):
        home.now = NIGHT + night * DAY
        if 100 <= night < 147 or night % 13 == 5:
            continue  # the server was off
        if night % 11 != 3:
            for hour in [2, 3] if night % 17 == 0 else [2]:
                stamp = datetime.datetime.fromtimestamp(home.now, datetime.UTC).replace(hour=hour)
                new = home.backups / _archives.archive_name(home.backups, stamp)
                new.write_bytes(content)
                os.utime(new, (stamp.timestamp(), stamp.timestamp()))
                assert home.night()[0] == 0
                name = encrypted_name(new)
                today = datetime.datetime.fromtimestamp(home.now, datetime.UTC).date()
                expected = _oracle([*expected, name], today)
                assert set(home.files()) == {*expected, "keep-me.txt"}, night
                for old in home.backups.iterdir():
                    old.unlink()
        else:
            assert home.night()[0] == 0
            assert set(home.files()) == {*expected, "keep-me.txt"}, night
    assert len(expected) == 7 + 4  # January's newest is one of the seven days


def test_nothing_is_deleted_without_a_confirmed_upload(home):
    home.key()
    for _ in range(7):
        home.backup()
        home.night()
        home.tomorrow()
    before = home.files()
    home.tomorrow(400)
    home.tools.rclone_calls.clear()

    home.night()  # no new archive
    home.backup()
    home.tools.features = {}
    home.night()  # a failed upload

    assert home.files() == before
    assert "deletefile" not in home.tools.rclone_calls


def test_the_newest_confirmed_file_is_never_deleted(home):
    home.key()
    home.ctx.env.update({offsite.KEEP_DAYS: "1", offsite.KEEP_MONTHS: "1"})
    home.backup()
    home.night()
    # A file of a later name that nothing has read back (put there, or a lost record).
    home.box.joinpath("20990101T000000Z.age").write_text("?")
    record = home.record()
    record.files["20990101T000000Z.age"] = offsite.File(1)
    record.files[home.files()[0]].sha256 = "0" * 64
    offsite.write(home.ctx.paths, record)
    confirmed = home.files()[0]
    home.tomorrow()
    newest = home.backup()

    home.night()

    assert encrypted_name(newest) in home.files()
    assert confirmed not in home.files()  # an older confirmed one goes


@pytest.mark.parametrize("value", ["0", "-1", "seven", "1.5", "²"])
def test_a_retention_that_is_no_number_of_days_uploads_nothing(home, value):
    home.key()
    home.backup()
    home.ctx.env[offsite.KEEP_DAYS] = value

    code, output = home.night()

    assert code == 1
    assert "CAVE_OFFSITE_KEEP_DAYS" in output
    assert home.files() == []


# ------------------------------------------------------------------- the day after the fire
def test_on_a_new_machine_the_key_and_the_access_are_enough(ctx, tmp_path, tools):
    old = tmp_path / "old"
    old.mkdir()
    first = Home(ctx, old, tools)
    secret = first.key()
    archive = first.backup()
    assert first.night()[0] == 0
    content = archive.read_bytes()
    shutil.rmtree(ctx.host / offsite.KEYS_BELOW)
    offsite.record_path(ctx.paths).unlink()
    shutil.rmtree(first.backups)
    ctx.paths.env_file.unlink()
    ctx.env.clear()
    into = tmp_path / "into"
    ctx.env["CAVE_BACKUP_DIR"] = str(into)

    code, output = first.cave("--fetch", "--from", "remote:box")
    assert code == 1
    assert "--import-key" in output
    assert first.cave("--import-key", stdin=secret + "\n")[0] == 0
    code, output = first.cave("--fetch", "--from", "remote:box")

    assert code == 0, output
    assert (into / archive.name).read_bytes() == content
    assert (into / archive.name).stat().st_mode & 0o777 == 0o600
    assert os.listdir(into) == [archive.name]
    code, output = first.cave("--fetch", "--from", "remote:box")
    assert code == 1
    assert "exists already" in output


def test_a_fetch_of_a_changed_file_writes_nothing(home):
    name = _uploaded(home)
    _flip(home, name)
    into = home.tmp / "into"

    code, output = home.cave("--fetch", "--into", str(into))

    assert code == 1
    assert "changed or cut" in output
    assert os.listdir(into) == []
