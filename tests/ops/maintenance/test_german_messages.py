"""With ``Deutsch`` set, the messages of real runs of ``update``, ``backup`` and ``restore`` reach
the phone in German, with no English sentence in them; the journal and the record stay English
(work package 73)."""

from __future__ import annotations

import re

import pytest

from cave_ops.commands import _update_button as button
from cave_ops.commands import _update_state, restore, update
from cave_ops.errors import CaveError
from cave_ops.lock import Lock
from cave_ops.runner import Result
from cave_ops.texts import GERMAN, msg

from .docker_answers import answer
from .test_backup import archives, backups  # noqa: F401  (backups is a fixture)
from .test_restore_start_owed import _cut_while_moving_in, _disk_full, _start_owed
from .test_update_dashboard import with_new_generator

NEW = "v2026.11.15.1"
OLD = "v2026.11.14.1"
ENGLISH_WORDS = re.compile(
    r"\b(the|was|were|is|not|and|nothing|failed|update to|installed|restored|backup|with|"
    r"unhealthy|exited|restarting|stopped|switching|loaded|enabled|out of date)\b",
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
    assert message.startswith(
        f"{NEW} installiert (vorher v2026.11.14.1); alles läuft. Die Daten von vor"
    )
    assert server.record()["last_result"]["message"].startswith(f"Installed {NEW}")
    assert any(f"cave update: Installed {NEW}" in line for line in journal)


def test_a_rolled_back_update(server, run_cave, phone):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)

    assert run_cave("update", "--timeout", "30").code == 2

    _, message = only(phone)
    assert message.startswith(f"Update auf {NEW} fehlgeschlagen: {NEW} lief nach 30 s noch")
    assert "meldet einen Fehler" in message
    assert "Die vorige Version v2026.11.14.1" in message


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
    message = re.sub(r"heating.yaml is not valid:.*?at least one thermostat\.", "<quoted>.", sent)
    assert_german(message)
    assert (
        f"Kein Update auf {NEW}: Die neue Version akzeptiert die angewendete Datei heating.yaml"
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
    assert busy == "Keine Sicherung: Gerade läuft `cave apply`. Versuche es danach noch einmal."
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
    assert "Damit gelten wieder die Passwörter und Anmeldungen vom Tag der Sicherung: " in message
    assert "eines verlorenen Handys erneut (docs/when-a-secret-leaks.md)." in message


def test_a_broken_update_says_what_is_wrong(server, run_cave, phone):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    # Once the new release has run, the previous one does not come back healthy either.
    server.stack.after["up"] = lambda release: server.stack.unhealthy.add(OLD)

    assert run_cave("update", "--timeout", "30").code == 3

    message = phone()[-1][1]
    assert_german(message)
    assert "meldet einen Fehler" in message


def test_an_integration_that_did_not_set_up(server, run_cave, phone):
    server.release(NEW)
    server.stack.entry_states[NEW] = ["setup_error"]

    assert run_cave("update").code == 2

    _, message = only(phone)
    assert "Home Assistant konnte cave_heating nicht laden (Zustand: setup_error)" in message


def test_a_button_that_is_not_set_up(server, run_cave, phone, monkeypatch, fake_runner):
    monkeypatch.setattr(button, "has_systemd", lambda: True)
    fake_runner.on(("systemctl", "show"), out="LoadState=not-found\n")

    run_cave("update")

    [sent] = [message for _, message in phone() if "Installieren-Knopf" in message]
    assert_german(sent)
    assert "es fehlt: " in sent


def test_a_dashboard_that_was_not_regenerated(server, run_cave, phone):
    with_new_generator(server)
    server.stack.fail["dashboard"] = 1

    assert run_cave("update").code == 0

    [sent] = [message for _, message in phone() if "Dashboard" in message]
    # What the generator printed is quoted as it is, in brackets.
    assert_german(re.sub(r"\(.*\)", "", sent))
    assert f"`{'sudo -u cave ./cave apply'}`" in sent


def test_a_backup_during_an_interrupted_update_names_the_phase(server, run_cave, phone, ctx):
    ctx.env["CAVE_BACKUP_DIR"] = str(server.root.parent / "backups")
    record = _update_state.load(ctx)
    record.switch = _update_state.Switch(
        from_commit=server.head(),
        from_label=OLD,
        to_release=NEW,
        to_commit=server.head(),
        phase=_update_state.ROLLING_BACK,
    )
    _update_state.save(ctx, record)

    assert run_cave("backup").code == 1

    _, message = only(phone)
    assert "beim Zurücksetzen" in message


def test_a_failed_unpack(server, run_cave, phone, backups, monkeypatch):  # noqa: F811
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    monkeypatch.setattr(restore._server, "extract", _disk_full)

    assert run_cave("restore", str(archive)).code == 1

    title, message = phone()[-1]
    assert title == "cave: Wiederherstellung"
    # The system's own words for the full disk are quoted.
    assert_german(message.replace("No space left on device", ""))


def test_an_owed_start(server, run_cave, phone, backups, killed):  # noqa: F811
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    _start_owed(server, run_cave, archive, killed)

    assert run_cave("update", "--recover").code == 0

    _, message = phone()[-1]
    assert_german(message)
    assert archive.name in message


# ------------------------------------------------------------------- what Docker and Git answer
@pytest.mark.parametrize(
    ("field", "value", "said"),
    [("Health", None, "health check None"), ("State", 5, "homeassistant: 5")],
)
def test_an_odd_answer_of_docker_about_the_new_release(
    server, run_cave, phone, monkeypatch, field, value, said
):
    server.release(NEW)
    answer(server.stack, monkeypatch, field, value, {NEW})

    assert run_cave("update", "--timeout", "30").code == 2

    reason = server.record()["failed"][NEW]["reason"]
    assert reason.startswith(f"{NEW} did not become healthy")
    assert said in reason
    assert_german(only(phone)[1])


def test_an_odd_answer_of_docker_about_both_releases(server, run_cave, phone, monkeypatch):
    server.release(NEW)
    odd: set[str] = set()
    answer(server.stack, monkeypatch, "Health", None, odd)
    server.stack.before["down"] = lambda release: odd.update({NEW, OLD})

    assert run_cave("update", "--timeout", "30").code == 3

    record = server.record()
    assert (record["last_result"]["status"], record["switch"]) == (3, None)
    assert "health check None" in record["last_result"]["message"]
    assert_german(phone()[-1][1])


# ----------------------------------------------------- cave's own causes keep their translation
CAUSE = "kein einzelnes JSON-Objekt"


def own_error(*args, **kwargs):
    raise CaveError(msg("record.not_object"))


def test_a_snapshot_that_cannot_be_put_back_says_why_in_german(
    server, run_cave, phone, monkeypatch
):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    monkeypatch.setattr(_update_state, "restore_snapshot", own_error)

    run_cave("update", "--timeout", "30")

    assert CAUSE in phone()[-1][1]


def test_an_unexpected_end_of_the_switch_says_why_in_german(server, run_cave, phone, monkeypatch):
    server.release(NEW)
    monkeypatch.setattr(update._Update, "do_switch", own_error)

    run_cave("update")

    assert CAUSE in phone()[-1][1]


def test_a_repeated_restore_that_fails_says_why_in_german(
    server,
    run_cave,
    backups,  # noqa: F811
    monkeypatch,
    killed,
):
    assert run_cave("backup").code == 0
    [archive] = archives(backups)
    _cut_while_moving_in(server, run_cave, archive, monkeypatch, killed)
    monkeypatch.setattr(restore._server, "extract", own_error)
    # The stack is stopped, so no phone is reached: what is handed to ``notify`` is read.
    sent = []
    monkeypatch.setattr(restore, "notify", lambda ctx, title, message: sent.append(message))

    assert run_cave("restore", str(archive)).code == 1

    [message] = sent
    assert CAUSE in message.render(GERMAN)


def test_a_checkout_that_fails_without_a_word(server, run_cave, phone, monkeypatch):
    server.release(NEW)
    server.stack.unhealthy.add(NEW)
    real = update._server.git

    def silent(ctx, *args, **kwargs):
        if args[0] in ("checkout", "reset") and args[-1] == server.commit_of(OLD):
            return Result(args, 128, "", "")
        return real(ctx, *args, **kwargs)

    monkeypatch.setattr(update._server, "git", silent)

    run_cave("update", "--timeout", "30")

    assert "Exit-Status 128" in phone()[-1][1]
