"""With ``Deutsch`` set, the messages of real runs of ``update``, ``backup`` and ``restore`` reach
the phone in German, with no English sentence in them; the journal and the record stay English
(work package 73)."""

from __future__ import annotations

import re

import pytest

from cave_ops.lock import Lock

NEW = "v2026.11.15.1"
ENGLISH_WORDS = re.compile(
    r"\b(the|was|were|is|not|and|nothing|failed|update to|installed|restored|backup|with)\b",
    re.IGNORECASE,
)


@pytest.fixture(autouse=True)
def german(fake_ha):
    fake_ha.states["input_select.cave_message_language"] = {"state": "Deutsch"}


@pytest.fixture
def phone(fake_ha):
    """The (title, message) pairs sent so far."""

    def read():
        return [
            (data["title"], data["message"])
            for domain, service, data in fake_ha.service_calls
            if (domain, service) == ("script", "cave_notify")
        ]

    return read


def assert_german(message: str) -> None:
    # Commands, headings, paths and file names stay as they are.
    quoted = re.sub(r"`[^`]*`|'[^']*'|/\S+|\S+\.tar\.gz", "", message)
    assert not ENGLISH_WORDS.search(quoted), message


def only(phone) -> tuple[str, str]:
    [sent] = phone()
    assert_german(sent[1])
    return sent


def test_an_installed_update(server, run_cave, phone, journal):
    server.release(NEW)

    assert run_cave("update").code == 0

    title, message = only(phone)
    assert title == "cave: Update"
    assert message.startswith(f"{NEW} installiert (vorher v2026.11.14.1); alles läuft. Der Stand")
    assert server.record()["last_result"]["message"].startswith(f"Installed {NEW}")
    assert any(f"cave update: Installed {NEW}" in line for line in journal)


def test_a_rolled_back_update(server, run_cave, phone):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update", "--timeout", "30").code == 2

    _, message = only(phone)
    assert message.startswith(f"Update auf {NEW} fehlgeschlagen: {NEW} lief nach 30 s noch")
    assert "Zustandsprüfung" in message
    assert "Zurückgesetzt: die vorige Version v2026.11.14.1" in message


def test_a_refused_update(server, run_cave, phone):
    server.release(NEW)
    (server.root / "compose.yaml").write_text("name: changed\nservices: {}\n")

    assert run_cave("update").code == 1

    _, message = only(phone)
    assert message.startswith(f"Kein Update auf {NEW}: Die Arbeitskopie")


def test_a_rejected_configuration(server, run_cave, phone):
    server.release(NEW)
    server.stack.fail["validate"] = 1

    assert run_cave("update").code == 1

    [(_, sent)] = phone()
    # What the validator printed is quoted as it is.
    message = re.sub(r"heating.yaml is not valid: .*?\.\.", "<quoted>.", sent)
    assert_german(message)
    assert (
        f"Kein Update auf {NEW}: die neue Version akzeptiert die angewendete Datei heating.yaml"
        in message
    )
    assert "`sudo ./cave update --force`" in message


def test_backups_and_a_busy_lock(server, run_cave, phone, ctx):
    ctx.env["CAVE_BACKUP_DIR"] = str(server.root.parent / "backups")

    assert run_cave("backup").code == 0
    with Lock(ctx.paths.lock_file, "apply"):
        assert run_cave("backup").code == 1

    written, busy = [message for _, message in phone()]
    assert_german(written)
    assert written.startswith("Sicherung cave-")
    assert "Datenbanken im Betrieb kopiert: " in written
    assert re.search(r"\(\d+,\d MiB", written)
    assert_german(busy)
    assert busy == "Keine Sicherung: Gerade läuft `cave apply`; danach erneut versuchen."
    assert [title for title, _ in phone()] == ["cave: Sicherung"] * 2


def test_a_restore(server, run_cave, phone, ctx):
    directory = server.root.parent / "backups"
    ctx.env["CAVE_BACKUP_DIR"] = str(directory)
    assert run_cave("backup").code == 0
    [archive] = directory.glob("cave-*.tar.gz")

    result = run_cave("restore", str(archive))

    assert result.code == 0, result.err
    title, message = phone()[-1]
    assert title == "cave: Wiederherstellung"
    assert_german(message)
    assert message.startswith(f"{archive.name} nach {server.data} wiederhergestellt (erstellt ")
    assert re.search(r"\d\d\.\d\d\.\d{4}, \d\d:\d\d UTC", message)
    assert "Das System ist in Ordnung." in message
