"""The household's language for ``cave``'s messages (work package 73): the table, the setting and
what ``notify`` sends."""

from __future__ import annotations

import ast
import copy
import dataclasses
import json
import subprocess
import sys
from string import Formatter

import pytest

from cave_ops.language import ENTITY, message_language
from cave_ops.lock import holder_text
from cave_ops.notify import notify
from cave_ops.texts import ENGLISH, GERMAN, TEXTS, join, msg, render, when

# Keys that the code builds (f-strings, "a if x else b" over keys it names in full are literals).
BUILT_PREFIXES = ("lock.holder.", "button.problem.")


def fields(template):
    return sorted((name, spec) for _, name, spec, _ in Formatter().parse(template) if name)


# ----------------------------------------------------------------------------------------- table
def test_every_key_has_both_languages_with_the_same_placeholders():
    for key, texts in TEXTS.items():
        assert set(texts) == {ENGLISH, GERMAN}, key
        assert texts[GERMAN].strip(), key
        assert fields(texts[ENGLISH]) == fields(texts[GERMAN]), key


def test_every_message_the_code_makes_has_its_key_and_values_and_no_key_is_unused(repo_root):
    literals = set()
    for path in sorted((repo_root / "ops/cave_ops").rglob("*.py")):
        if path.name == "texts.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                literals.add(node.value)
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", None) == "msg"):
                continue
            first = node.args[0]
            if not isinstance(first, ast.Constant):
                continue
            assert first.value in TEXTS, f"{path.name}:{node.lineno}: {first.value}"
            given = {keyword.arg for keyword in node.keywords}
            needed = {name for name, _ in fields(TEXTS[first.value][ENGLISH])}
            assert needed <= given, f"{path.name}:{node.lineno}: {first.value}"
    unused = [key for key in TEXTS if key not in literals and not key.startswith(BUILT_PREFIXES)]
    assert unused == []


def test_a_missing_language_value_or_key_never_raises():
    assert render("backup.busy", "Klingonisch", {"busy": "x"}) == "No backup was made: x."
    assert render("backup.busy", GERMAN, {}) == "Keine Sicherung: ."
    assert render("no.such.key", GERMAN, {"a": "b"}) == "no.such.key b"


def test_german_writes_numbers_times_and_nested_messages():
    size = msg("backup.written", name="a.tar.gz", directory="/b", size=1.25, databases=2)
    assert "(1.2 MiB" in size
    assert "(1,2 MiB" in size.render(GERMAN)
    nested = msg("backup.busy", busy=msg("lock.busy", holder=holder_text("`cave apply` (pid 1)")))
    assert nested == (
        "No backup was made: `cave apply` (pid 1) is running; try again when it has finished."
    )
    assert nested.render(GERMAN) == (
        "Keine Sicherung: Gerade läuft `cave apply`; danach erneut versuchen."
    )
    both = join([msg("healthy"), "a.b"], "; ")
    assert (both, both.render(GERMAN)) == ("healthy; a.b", "in Ordnung; a.b")
    for raw in ("2026-12-22 14:03 UTC", "2026-12-22T14:03:11+00:00"):
        assert when(raw) == raw
        assert when(raw).render(GERMAN) == "22.12.2026, 14:03 UTC"
    assert when(None).render(GERMAN) == "None"


def test_a_value_is_quoted_as_it_is():
    name = "Büro {0} 100 % \"x\" 'y' 1.5"
    assert name in msg("update.dirty", release=name, detail=name).render(GERMAN)


def test_a_stored_or_copied_message_is_a_plain_string():
    message = msg("healthy")

    @dataclasses.dataclass
    class Record:
        text: str

    assert type(copy.deepcopy(message)) is str
    assert type(dataclasses.asdict(Record(message))["text"]) is str
    assert json.dumps(message) == '"healthy"'


# --------------------------------------------------------------------------------------- setting
def test_german_only_when_home_assistant_says_so(ctx, fake_ha, write_token):
    write_token()
    for state, language in [
        ("Deutsch", GERMAN),
        ("English", ENGLISH),
        ("unknown", ENGLISH),
        ("unavailable", ENGLISH),
        ("deutsch", ENGLISH),
    ]:
        fake_ha.states[ENTITY] = {"state": state}
        assert message_language(ctx) == language, state
    del fake_ha.states[ENTITY]
    assert message_language(ctx) == ENGLISH


@pytest.mark.parametrize(
    "answer",
    [TimeoutError("too slow"), OSError("down"), (500, b"boom"), (200, b"[1]"), (200, b"nope")],
)
def test_no_answer_means_english(ctx, fake_ha, write_token, answer):
    write_token()

    def transport(method, url, headers, body, timeout):
        if isinstance(answer, Exception):
            raise answer
        return answer

    ctx.transport = transport
    assert message_language(ctx) == ENGLISH


def test_without_a_token_it_is_english(ctx):
    assert message_language(ctx) == ENGLISH


def test_the_setting_is_waited_for_shortly(ctx, fake_ha, write_token):
    write_token()
    waited = {}

    def transport(method, url, headers, body, timeout):
        waited[url.rsplit("/", 1)[-1]] = timeout
        return fake_ha(method, url, headers, body, timeout)

    ctx.transport = transport
    notify(ctx, msg("title.backup"), msg("healthy"))
    assert waited[ENTITY] == 3.0


# ---------------------------------------------------------------------------------------- notify
@pytest.mark.parametrize("script", [True, False])
def test_the_phone_gets_german_and_the_journal_english(ctx, fake_ha, write_token, journal, script):
    write_token()
    if script:
        fake_ha.services["script"] = ["cave_notify"]
    fake_ha.states[ENTITY] = {"state": "Deutsch"}

    notify(ctx, msg("title.backup"), msg("backup.failed", cause="disk full"))

    assert fake_ha.service_calls[0][2] == {
        "title": "cave: Sicherung",
        "message": "Die Sicherung ist fehlgeschlagen: disk full. Kein neues Archiv; die älteren "
        "bleiben erhalten.",
    }
    assert journal == [
        "cave backup: The backup failed: disk full. No new archive was written; older ones are "
        "kept."
    ]


def test_a_setting_that_cannot_be_read_sends_the_english_message(ctx, fake_ha, write_token):
    write_token()
    fake_ha.services["script"] = ["cave_notify"]

    def transport(method, url, headers, body, timeout):
        if url.endswith(ENTITY):
            raise TimeoutError("too slow")
        return fake_ha(method, url, headers, body, timeout)

    ctx.transport = transport

    assert notify(ctx, msg("title.backup"), msg("healthy")).delivered
    assert fake_ha.service_calls[0][2] == {"title": "cave backup", "message": "healthy"}


def test_a_home_assistant_that_is_down_is_not_asked_for_the_language(ctx, fake_ha, write_token):
    write_token()
    asked = []

    def transport(method, url, headers, body, timeout):
        asked.append(url)
        raise ConnectionRefusedError("down")

    ctx.transport = transport

    assert not notify(ctx, msg("title.backup"), msg("healthy")).delivered
    assert not any(url.endswith(ENTITY) for url in asked)


@pytest.mark.parametrize("command", ["update", "restore", "backup"])
def test_the_texts_are_loaded_when_a_command_is(repo_root, command):
    """``update`` and ``restore`` replace their own checkout: a table imported only when a message
    is made would be the other release's (as ``integrations.load_validators`` says)."""
    program = (
        f"import sys, cave_ops.commands.{command}; "
        "sys.exit(not {'cave_ops.texts', 'cave_ops.language'} <= set(sys.modules))"
    )
    done = subprocess.run(
        [sys.executable, "-c", program], env={"PYTHONPATH": str(repo_root / "ops")}, check=False
    )
    assert done.returncode == 0
