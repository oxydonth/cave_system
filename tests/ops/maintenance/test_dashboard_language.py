"""The dashboard's language (work package 79, rules N9 and N10): ``cave`` writes the language of
the messages, asked once per run, and keeps the language of the file when there is no answer.

The fake generator (``fake_dashboard``) writes the options it was given and, as the real one, the
line that names a language that is not English.
"""

from __future__ import annotations

import json
import socket
import threading
import time

import pytest

from cave_ops import dashboard, language
from cave_ops.commands import update
from cave_ops.ha import urllib_transport

from .conftest import FIRST, FIRST_GENERATOR, fake_dashboard
from .test_update_dashboard import (
    APPLIED,
    NEW,
    forget_stamp,
    made_by,
    stamp,
    with_new_generator,
)

SETTING = "/api/states/input_select.cave_message_language"
GERMAN = ["--language", "de"]
ENGLISH_BEFORE = "title: Heizung\n"


def file(server):
    return server.data / "homeassistant/dashboards/heating.yaml"


def text(server):
    return file(server).read_text()


def setting(fake_ha, option):
    fake_ha.states[language.ENTITY] = {"state": option}


def german(generator=FIRST_GENERATOR):
    return fake_dashboard(generator, APPLIED, GERMAN)


def asked(fake_ha):
    return [r for r in fake_ha.requests if r[1] == SETTING]


@pytest.fixture
def german_home(server, run_cave, fake_ha):
    """A home that has been German for a while: the file, the record and the setting."""
    setting(fake_ha, "Deutsch")
    assert run_cave("update", "--recover").code == 0
    assert text(server) == german()
    server.stack.generated.clear()


# ------------------------------------------------------------------------- the setting changed
def test_apply_makes_the_dashboard_german_and_back_the_bytes_of_before(server, run_cave, fake_ha):
    fake_ha.services["cave_heating"] = ["reload"]
    assert run_cave("apply").code == 0
    before = file(server).read_bytes()
    assert before == made_by(FIRST_GENERATOR).encode()

    setting(fake_ha, "Deutsch")
    assert run_cave("apply").code == 0
    assert text(server) == german()

    setting(fake_ha, "English")
    assert run_cave("apply").code == 0
    assert file(server).read_bytes() == before


@pytest.mark.parametrize("auto_update", ["1", "0"])
def test_without_an_apply_the_nightly_units_two_commands_make_it_and_only_once(
    server, run_cave, ctx, fake_ha, auto_update
):
    ctx.env["CAVE_AUTO_UPDATE"] = auto_update
    assert run_cave("update", "--auto").code == 0
    assert run_cave("update", "--recover").code == 0
    server.stack.generated.clear()
    setting(fake_ha, "Deutsch")

    for _night in range(2):
        assert run_cave("update", "--auto").code == 0
        assert run_cave("update", "--recover").code == 0

    assert text(server) == german()
    assert server.stack.generated == [FIRST]

    setting(fake_ha, "English")
    assert run_cave("update", "--auto").code == 0
    assert run_cave("update", "--recover").code == 0
    assert text(server) == made_by(FIRST_GENERATOR)
    assert server.stack.generated == [FIRST, FIRST]


def test_a_dashboard_that_says_no_language_is_german_after_an_update(server, run_cave, fake_ha):
    """The release before work package 79 wrote no line: its file counts as English."""
    generator = with_new_generator(server)
    setting(fake_ha, "Deutsch")

    assert run_cave("update").code == 0

    assert text(server) == german(generator)


def test_english_is_not_given_to_the_generator_as_an_option(server, run_cave, fake_ha):
    """A release from before knows no ``--language``."""
    setting(fake_ha, "English")
    forget_stamp(server)

    assert run_cave("update", "--recover").code == 0

    assert text(server) == made_by(FIRST_GENERATOR)


def test_home_assistant_is_asked_once_per_run(server, run_cave, fake_ha):
    setting(fake_ha, "Deutsch")

    assert run_cave("update", "--recover").code == 0
    assert len(asked(fake_ha)) == 1
    assert run_cave("update", "--recover").code == 0
    assert len(asked(fake_ha)) == 2


# --------------------------------------------------------------------------------- no answer
def down(fake_ha, ctx, monkeypatch):
    fake_ha.down = True


def slow(fake_ha, ctx, monkeypatch):
    def transport(method, url, headers, body, timeout):
        if url.endswith(SETTING):
            assert timeout == language.TIMEOUT
            raise TimeoutError("timed out")
        return fake_ha(method, url, headers, body, timeout)

    monkeypatch.setattr(ctx, "transport", transport)


def wrong_token(fake_ha, ctx, monkeypatch):
    fake_ha.token = "another one"


def no_token(fake_ha, ctx, monkeypatch):
    ctx.paths.token.unlink()


def no_setting(fake_ha, ctx, monkeypatch):
    del fake_ha.states[language.ENTITY]


def unknown(fake_ha, ctx, monkeypatch):
    setting(fake_ha, "unknown")


def unavailable(fake_ha, ctx, monkeypatch):
    setting(fake_ha, "unavailable")


def another_option(fake_ha, ctx, monkeypatch):
    setting(fake_ha, "Français")


def not_an_object(fake_ha, ctx, monkeypatch):
    def transport(method, url, headers, body, timeout):
        if url.endswith(SETTING):
            return 200, json.dumps(["Deutsch"]).encode()
        return fake_ha(method, url, headers, body, timeout)

    monkeypatch.setattr(ctx, "transport", transport)


NO_ANSWER = [
    down,
    slow,
    wrong_token,
    no_token,
    no_setting,
    unknown,
    unavailable,
    another_option,
    not_an_object,
]


@pytest.mark.parametrize("case", NO_ANSWER)
def test_without_an_answer_a_german_dashboard_owes_nothing_and_stays_german(
    server, run_cave, ctx, fake_ha, monkeypatch, german_home, case
):
    case(fake_ha, ctx, monkeypatch)

    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == []

    forget_stamp(server)  # as after a restore onto a new machine: owed for another reason
    assert run_cave("update", "--recover").code == 0
    assert server.stack.generated == [FIRST]
    assert text(server) == german()


@pytest.mark.parametrize("case", NO_ANSWER)
def test_without_an_answer_an_english_dashboard_stays_english(
    server, run_cave, ctx, fake_ha, monkeypatch, case
):
    setting(fake_ha, "English")
    case(fake_ha, ctx, monkeypatch)
    forget_stamp(server)

    assert run_cave("update", "--recover").code == 0

    assert text(server) == made_by(FIRST_GENERATOR)


# An update goes through only with a healthy Home Assistant: here it is the language alone that
# it does not tell.
@pytest.mark.parametrize("case", [slow, unknown, no_setting])
def test_without_an_answer_an_install_and_an_apply_keep_german(
    server, run_cave, ctx, fake_ha, monkeypatch, german_home, case
):
    generator = with_new_generator(server)
    case(fake_ha, ctx, monkeypatch)

    result = run_cave("update")
    assert result.code == 0, result.err
    assert text(server) == german(generator)

    fake_ha.services["cave_heating"] = ["reload"]
    assert run_cave("apply").code == 0
    assert text(server) == german(generator)


def test_a_rollback_keeps_german(server, run_cave, fake_ha, german_home):
    with_new_generator(server)
    server.stack.unhealthy.add(NEW)
    fake_ha.states[language.ENTITY] = {"state": "unavailable"}

    assert run_cave("update").code == update.ROLLED_BACK
    assert run_cave("update", "--recover").code == 0

    assert text(server) == german()
    assert server.stack.generated == []


def test_an_answer_that_trickles_in_is_given_up_on_after_the_time_limit(
    request, server, ctx, monkeypatch
):
    """A byte every tenth of a second keeps every single read inside its timeout."""
    if request.config.pluginmanager.hasplugin("socket"):  # as `alert_endpoint` does
        request.getfixturevalue("socket_enabled")
    before = set(threading.enumerate())
    listener = socket.create_server(("127.0.0.1", 0))
    stop = threading.Event()

    def serve():
        connection, _address = listener.accept()
        with connection:
            connection.recv(4096)
            body = b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n"
            connection.sendall(body)
            while not stop.wait(0.1):
                try:
                    connection.sendall(b" ")
                except OSError:
                    return

    receiver = threading.Thread(target=serve, daemon=True)
    receiver.start()
    monkeypatch.setattr(language, "TIMEOUT", 0.5)
    monkeypatch.setattr(ctx, "transport", urllib_transport)
    monkeypatch.setattr(ctx, "ha_url", f"http://127.0.0.1:{listener.getsockname()[1]}")
    started = time.monotonic()
    try:
        assert language.answered_language(ctx) is None
        assert time.monotonic() - started < 3
    finally:
        stop.set()
        listener.close()
        for thread in set(threading.enumerate()) - before:  # the question ends with the answer
            thread.join(5)


def test_without_a_file_and_without_an_answer_it_is_english(server, run_cave, fake_ha):
    file(server).unlink()
    fake_ha.down = True

    assert run_cave("update", "--recover").code == 0

    assert text(server) == made_by(FIRST_GENERATOR)


# ------------------------------------------------------------------------------------ failures
def test_a_change_of_language_that_fails_keeps_the_file_and_is_told_once(
    server, run_cave, fake_ha, notifications
):
    assert run_cave("update", "--recover").code == 0
    setting(fake_ha, "Deutsch")
    server.stack.fail["dashboard"] = 1

    assert run_cave("update", "--recover").code == 0
    assert run_cave("update", "--recover").code == 0

    assert text(server) == ENGLISH_BEFORE
    [message] = notifications()
    assert message.startswith("Das Heizungs-Dashboard wurde nicht mit"), message
    server.stack.fail.clear()
    assert run_cave("update", "--recover").code == 0
    assert text(server) == german()
    assert stamp(server) is not None


def test_the_language_is_read_from_the_header_of_the_heating_dashboard(server, ctx):
    path = file(server)
    for content, expected in (
        ("# made\n# Language: de\ntitle: x\n", "de"),
        ("title: x\n# Language: de\n", "en"),
        ("# Language: fr\ntitle: x\n", "en"),
        ("# made\ntitle: x\n", "en"),
    ):
        path.write_text(content)
        assert dashboard.file_language(ctx) == expected, content
    path.unlink()
    other = path.with_name("other.yaml")
    other.write_text("# Language: de\n")
    path.symlink_to(other)
    assert dashboard.file_language(ctx) == "en"
