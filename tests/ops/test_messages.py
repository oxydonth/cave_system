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

from cave_ops import texts as table
from cave_ops.commands import _update_state
from cave_ops.commands.restore import _stopped_why
from cave_ops.integrations import ROWS
from cave_ops.language import ENTITY, message_language
from cave_ops.lock import _HOLDER_KEYS, HOLDER_WORDS, LockBusy, holder_text
from cave_ops.notify import notify
from cave_ops.offsite import REASONS
from cave_ops.runner import Result, tail
from cave_ops.texts import ENGLISH, GERMAN, TEXTS, join, msg, render, when, word

# Keys that the code builds from a value: each is checked against that value's source below.
BUILT_PREFIXES = (
    "lock.holder.",
    "button.problem.",
    "docker.",
    "what.",
    "phase.",
    "offsite.reason.",
)
# The two f-string keys, and the key that is a loop variable over ``restore._STOPPED_NOTES``.
BUILT_KEYS = {"f'button.problem.{state}'", "f'offsite.reason.{name}'", "key"}
# The German of these leaves out a value that is an English sentence of its own.
NO_GERMAN = {
    "backup.env_irregular": {("cause", ""), ("override", "")},
    "reason.stopped_run": {("cause", "")},
}


def fields(template):
    return sorted((name, spec) for _, name, spec, _ in Formatter().parse(template) if name)


def trees(repo_root):
    for path in sorted((repo_root / "ops/cave_ops").rglob("*.py")):
        if path.name != "texts.py":
            yield path.name, ast.parse(path.read_text(encoding="utf-8"))


def calls(tree, name):
    """Each call of ``name`` with the innermost function it is in."""
    functions = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == name:
            around = [f for f in functions if node in ast.walk(f)]
            yield node, max(around, key=lambda f: f.lineno, default=tree)


def keys_of(expression, scope):
    """Every key a first argument of ``msg`` can be; ``None`` for one that cannot be read."""
    if isinstance(expression, ast.Constant):
        return [expression.value]
    if isinstance(expression, ast.IfExp):
        both = [keys_of(expression.body, scope), keys_of(expression.orelse, scope)]
        return None if None in both else [*both[0], *both[1]]
    if isinstance(expression, ast.Name):
        assigned = [
            keys_of(node.value, scope)
            for node in ast.walk(scope)
            if isinstance(node, ast.Assign)
            and any(getattr(target, "id", None) == expression.id for target in node.targets)
        ]
        if assigned and None not in assigned:
            return [key for keys in assigned for key in keys]
    return None


# ----------------------------------------------------------------------------------------- table
def test_every_key_has_both_languages_with_the_same_placeholders():
    for key, texts in TEXTS.items():
        assert set(texts) == {ENGLISH, GERMAN}, key
        assert texts[GERMAN].strip(), key
        german = set(fields(texts[GERMAN])) | NO_GERMAN.get(key, set())
        assert set(fields(texts[ENGLISH])) == german, key


def test_no_key_is_in_the_table_twice(repo_root):
    source = (repo_root / "ops/cave_ops/texts.py").read_text(encoding="utf-8")
    keys = [node.args[0].value for node, _ in calls(ast.parse(source), "_add")]
    assert sorted(keys) == sorted(TEXTS)


def test_every_message_the_code_makes_has_its_key_and_values_and_no_key_is_unused(repo_root):
    literals, unread = set(), set()
    for name, tree in trees(repo_root):
        literals |= {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        for node, scope in calls(tree, "msg"):
            where = f"{name}:{node.lineno}"
            keys = keys_of(node.args[0], scope)
            if keys is None:
                unread.add(ast.unparse(node.args[0]))
                continue
            given = {keyword.arg for keyword in node.keywords}
            for key in keys:
                assert key in TEXTS, f"{where}: {key}"
                needed = {field for field, _ in fields(TEXTS[key][ENGLISH])}
                assert None in given or needed <= given, f"{where}: {key}"
    assert unread == BUILT_KEYS
    unused = [key for key in TEXTS if key not in literals and not key.startswith(BUILT_PREFIXES)]
    assert unused == []


def test_no_sentence_is_written_into_a_message_as_a_plain_string(repo_root):
    for name, tree in trees(repo_root):
        for node, _ in calls(tree, "msg"):
            for keyword in node.keywords:
                value = keyword.value
                parts = value.values if isinstance(value, ast.JoinedStr) else [value]
                words = [p.value for p in parts if isinstance(p, ast.Constant)]
                sentence = any(isinstance(w, str) and " " in w.strip() for w in words)
                assert not sentence, f"{name}:{node.lineno}: {keyword.arg}"


def test_every_built_key_is_in_the_table():
    built = {
        "lock.holder.": {words for _, words in HOLDER_WORDS} | {"the release check"},
        "button.problem.": {"missing", "disabled", "failed", "outdated", "directories", "other"},
        "phase.": {
            _update_state.BEFORE_SWITCH,
            _update_state.SWITCHING,
            _update_state.ROLLING_BACK,
        },
        "docker.": {"unhealthy", "starting", "exited", "restarting", "paused", "created"}
        | {"dead", "removing"},
        "what.": {"validator", "check_config", *(row.validator for row in ROWS)},
        "offsite.reason.": set(REASONS.values()),
    }
    built["lock.holder."] = {_HOLDER_KEYS[words] for words in built["lock.holder."]} | {"other"}
    for prefix, names in built.items():
        for name in names:
            assert f"{prefix}{name}" in TEXTS, f"{prefix}{name}"


def test_a_reason_of_the_offsite_test_reads_in_the_journal_as_it_is_recorded():
    for sentence, name in REASONS.items():
        assert TEXTS[f"offsite.reason.{name}"][ENGLISH] == sentence


def test_a_lock_holder_without_words_of_its_own_is_another_command(monkeypatch):
    monkeypatch.setattr("cave_ops.lock.HOLDER_WORDS", (*HOLDER_WORDS, ("`cave demo`", "a demo")))
    busy = LockBusy("`cave demo` (pid 1, since x)")
    other = msg("lock.busy", holder=msg("lock.holder.other"))
    assert str(busy).startswith("`cave demo` (pid 1, since x) is running")
    assert busy.text.render(GERMAN) == other.render(GERMAN)


def test_a_missing_language_value_or_key_never_raises():
    assert render("backup.busy", "Klingonisch", {"busy": "x"}) == "No backup was made: x."
    assert render("backup.busy", GERMAN, {}) == "Keine Sicherung: ."
    assert render("no.such.key", GERMAN, {"a": "b"}) == "no.such.key b"


def test_a_value_of_any_type_never_raises():
    class Odd:
        def __str__(self):
            raise RuntimeError("no words")

        def __format__(self, spec):
            raise RuntimeError("no words")

    for value in (None, 5, 1.5, ["a"], {"a": 1}, b"x", Odd()):
        for message in (
            msg("backup.busy", busy=value),
            msg("health.check", service=value, health=word("docker", value)),
            join([value, word("phase", value)], "; "),
            table.quoted(value),
            when(value),
        ):
            assert isinstance(str(message), str)
            assert isinstance(message.render(GERMAN), str)
    assert word("docker", None).render(GERMAN) == "None"
    assert msg("health.state", service="a", state=table.Text(lambda *_: 5)) == "a: 5"


def test_a_program_that_prints_nothing_has_its_exit_status_in_german():
    silent = tail(Result(("git",), 128, "", ""))
    assert (
        silent,
        msg("reason.stop_failed", cause=silent).render(GERMAN).count("Exit-Status"),
    ) == (
        "exit status 128",
        1,
    )


def test_german_writes_numbers_times_and_nested_messages():
    size = msg("backup.written", name="a.tar.gz", directory="/b", size=1.25, databases=2)
    assert "(1.2 MiB" in size
    assert "(1,2 MiB" in size.render(GERMAN)
    nested = msg("backup.busy", busy=msg("lock.busy", holder=holder_text("`cave apply` (pid 1)")))
    assert nested == (
        "No backup was made: `cave apply` (pid 1) is running; try again when it has finished."
    )
    assert nested.render(GERMAN) == (
        "Keine Sicherung: Gerade läuft `cave apply`. Versuche es danach noch einmal."
    )
    both = join([msg("healthy"), "a.b"], "; ")
    assert (both, both.render(GERMAN)) == ("healthy; a.b", "in Ordnung; a.b")
    for raw in ("2026-12-22 14:03 UTC", "2026-12-22T14:03:11+00:00"):
        assert when(raw) == raw
        assert when(raw).render(GERMAN) == "22.12.2026, 14:03 UTC"
    assert when("2026-12-22T15:03:00+01:00").render(GERMAN) == "22.12.2026, 14:03 UTC"
    assert when(None).render(GERMAN) == "None"


def test_a_value_is_quoted_as_it_is():
    name = "Büro {0} 100 % \"x\" 'y' 1.5"
    values = dict.fromkeys((field for field, _ in fields(TEXTS["update.dirty"][ENGLISH])), name)
    assert name in msg("update.dirty", **values).render(GERMAN)


@pytest.mark.parametrize(
    "note",
    [
        "`./cave down` stopped it",
        "`./cave init` created the state, and it has not been started yet",
        "the restore of a.tar.gz finished with --no-start",
        "the undo of the restore of a.tar.gz finished with --no-start",
        "the restore of a.tar.gz failed while unpacking, run with --no-start",
    ],
)
def test_the_note_of_a_stack_stopped_on_purpose_is_translated(repo_root, note):
    why = _stopped_why(note)
    assert why == f" ({note})"
    assert why.render(GERMAN).startswith(" (")
    assert "stopped" not in why.render(GERMAN)
    assert "restore of" not in why.render(GERMAN)


def test_a_note_that_is_not_caves_is_left_out_of_the_german():
    assert (_stopped_why("by hand"), _stopped_why("by hand").render(GERMAN)) == (" (by hand)", "")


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

    assert "disk full" in fake_ha.service_calls[0][2]["message"]
    assert fake_ha.service_calls[0][2] == {
        "title": "cave: Sicherung",
        "message": table.render("backup.failed", GERMAN, {"cause": "disk full"}),
    }
    assert journal == [
        "cave backup: The backup failed: disk full. No new archive was written; older ones are "
        "kept."
    ]


def test_a_german_that_cannot_be_written_sends_the_english(ctx, fake_ha, write_token):
    write_token()
    fake_ha.services["script"] = ["cave_notify"]
    fake_ha.states[ENTITY] = {"state": "Deutsch"}

    def write(language, _quote):
        if language == GERMAN:
            raise ZeroDivisionError
        return "all is well"

    assert notify(ctx, msg("title.backup"), table.Text(write)).delivered
    assert fake_ha.service_calls[0][2] == {"title": "cave: Sicherung", "message": "all is well"}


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
