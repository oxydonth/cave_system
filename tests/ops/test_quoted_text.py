"""What a message of ``cave`` quotes, a name or the output of a command, is shown as plain text:
in Home Assistant's notification and on a phone. The terminal and the journal have it as it is."""

from __future__ import annotations

import re

import pytest

from cave_ops.language import ENTITY
from cave_ops.notify import in_ui, notify, on_phone
from cave_ops.texts import ENGLISH, TEXTS, Text, english_only, join, msg, quoted, render, when, word

SIGNS = "*a* <b> [x](y)"
#: What nobody would write with a sign that means something: an error as it usually reads.
ORDINARY = "Küche-2: No space left on device, 3 of 12 files (exit status 1)"


def read(text: str) -> str:
    """As a reader of Markdown sees it: without the backslash before a sign."""
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text)


@pytest.fixture
def script(fake_ha, write_token):
    write_token()
    fake_ha.services["script"] = ["cave_notify"]


def sent(fake_ha, call: int = 0) -> dict[str, object]:
    return fake_ha.service_calls[call][2]


def test_a_quoted_error_is_plain_text_in_the_ui_and_on_a_phone(ctx, fake_ha, script, journal):
    message = msg("backup.failed", cause=quoted(SIGNS))

    assert notify(ctx, msg("title.backup"), message).delivered

    data = sent(fake_ha)
    assert (
        r"failed: \*a\* \<b\> \[x\]\(y\). No new archive was written; older" in data["ui_message"]
    )
    assert data["ui_message"] == message.replace(SIGNS, r"\*a\* \<b\> \[x\]\(y\)")
    assert data["message"] == message.replace("<b>", "b")
    # The journal and what is printed say it as it is.
    assert journal == [
        f"cave backup: The backup failed: {SIGNS}. No new archive was written; older ones are kept."
    ]
    assert SIGNS in str(message)


@pytest.mark.parametrize(
    "message",
    [
        msg("backup.failed", cause=SIGNS),
        msg("backup.failed", cause=quoted(SIGNS)),
        msg("backup.failed", cause=msg("health.state", service="x", state=SIGNS)),
        msg("backup.failed", cause=word("no such words", SIGNS)),
        msg("backup.failed", cause=when(SIGNS)),
        join([msg("healthy"), SIGNS], " "),
        join([msg("healthy"), quoted(SIGNS)], " "),
        join([msg("healthy"), english_only(SIGNS)], " "),
    ],
)
def test_whatever_way_a_text_comes_into_a_message(ctx, fake_ha, script, message):
    assert SIGNS in message

    notify(ctx, msg("title.backup"), message)

    assert r"\*a\* \<b\> \[x\]\(y\)" in sent(fake_ha)["ui_message"]
    assert "*a* b [x](y)" in sent(fake_ha)["message"]


def test_the_german_message_too(ctx, fake_ha, script):
    fake_ha.states[ENTITY] = {"state": "Deutsch"}

    notify(ctx, msg("title.backup"), msg("backup.failed", cause=when(SIGNS)))

    assert r"fehlgeschlagen: \*a\* \<b\>" in sent(fake_ha)["ui_message"]


def test_a_message_that_cannot_be_written_and_one_without_keys_are_plain_text_too(
    ctx, fake_ha, script
):
    def write(language, quote):
        if quote("", False) == "" and language == ENGLISH and wrong:
            raise ZeroDivisionError
        return SIGNS

    wrong = False
    text = Text(write)
    wrong = True
    notify(ctx, msg("title.backup"), text)
    notify(ctx, msg("title.backup"), SIGNS)

    for call in (0, 1):
        assert sent(fake_ha, call)["ui_message"] == r"\*a\* \<b\> \[x\]\(y\)"
        assert sent(fake_ha, call)["message"] == "*a* b [x](y)"


@pytest.mark.parametrize("scripted", [True, False])
def test_without_the_script_or_when_it_fails_the_ui_has_the_text_for_the_ui(
    ctx, fake_ha, write_token, scripted
):
    write_token()
    if scripted:
        fake_ha.services["script"] = ["cave_notify"]
        ordinary = ctx.transport

        def refusing(method, url, *rest):
            if url.endswith("/api/services/script/cave_notify"):
                return 500, b"refused"
            return ordinary(method, url, *rest)

        ctx.transport = refusing

    notify(ctx, msg("title.backup"), quoted(SIGNS))

    ((domain, service, data),) = fake_ha.service_calls
    assert (domain, service) == ("persistent_notification", "create")
    assert data == {"title": "cave backup", "message": r"\*a\* \<b\> \[x\]\(y\)"}


def test_a_name_between_backticks_has_no_backslash_and_no_backtick(monkeypatch):
    monkeypatch.setitem(TEXTS, "a.test", {ENGLISH: "`{a}` failed, {b}; `cave x` then `cave {a}`"})

    assert (
        render("a.test", ENGLISH, {"a": "*a*`<b>", "b": "*b*"}, in_ui)
        == r"`*a*<b>` failed, \*b\*; `cave x` then `cave *a*<b>`"
    )


def test_the_lines_of_a_commands_output_stay_lines_and_what_does_not_show_goes():
    text = " one\n\n  two\N{ZERO WIDTH SPACE}  *2*\N{RIGHT-TO-LEFT OVERRIDE}\n"

    assert in_ui(text, False) == " one\n\ntwo \\*2\\*\n "
    assert on_phone(text, False) == " one\n\ntwo *2*\n "


def test_the_values_of_a_key_that_is_not_there_are_plain_text_too():
    assert render("no.such.key", ENGLISH, {"a": "*a*"}, in_ui) == r"no.such.key \*a\*"


@pytest.mark.parametrize("blank", ["", " ", "\n", "\n\n"])
def test_a_blank_between_two_parts_stays(blank):
    assert (in_ui(blank, False), on_phone(blank, False)) == (blank, blank)


@pytest.mark.parametrize("language", ["Deutsch", "English"])
def test_an_ordinary_error_reads_as_before(ctx, fake_ha, script, language):
    fake_ha.states[ENTITY] = {"state": language}
    message = msg("backup.failed", cause=quoted(ORDINARY))

    notify(ctx, msg("title.backup"), message)
    notify(ctx, msg("title.backup"), msg("healthy"))

    data = sent(fake_ha)
    before = message.render("de" if language == "Deutsch" else "en")
    assert ORDINARY in before
    assert data["message"] == before
    assert read(data["ui_message"]) == before
    # Nothing quoted: one text for both.
    assert "ui_message" not in sent(fake_ha, 1)
