"""What the text of ``shelly/server-silent.js`` may hold (work package 99).

Its behaviour is tested in ``tests/e2e/test_server_silent_script.py``, in a browser. Here is what
needs none: that nothing in it can switch the plug or set anything, that it holds no address, that
the plug's own JavaScript can run it, and that Home Assistant has the page it asks.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.typing import ClientSessionGenerator

SCRIPT = Path(__file__).resolve().parents[2] / "shelly" / "server-silent.js"
TEXT = SCRIPT.read_text(encoding="utf-8")
CODE = re.sub(r"\s*//(?!CHANGE|ntfy).*", "", TEXT)


def test_it_calls_two_http_methods_and_nothing_else_of_the_plug() -> None:
    assert re.findall(r"Shelly\.(\w+)", CODE).count("call") == 2
    assert sorted(re.findall(r'Shelly\.call\(\s*"([^"]+)"', CODE)) == ["HTTP.GET", "HTTP.Request"]
    assert set(re.findall(r"\bShelly\.(\w+)", CODE)) == {
        "call",
        "getComponentStatus",
        "getUptimeMs",
    }
    assert set(re.findall(r"\bScript\.([\w.]+)", CODE)) == {"storage.setItem", "storage.getItem"}
    assert set(re.findall(r"\bTimer\.(\w+)", CODE)) == {"set"}


@pytest.mark.parametrize(
    "word",
    # The relay, by whichever way, and what sets the plug up or reaches it from outside.
    ["switch", "relay", "toggle", "setconfig", "virtual", "kvs", "ble", "mqtt", "reboot", "eval",
     "/rpc", "registerendpoint", "addeventhandler", "addstatushandler", "schedule", "webhook",
     "ssl_ca", "shelly["],
)  # fmt: skip
def test_no_word_of_what_it_must_not_do_is_in_its_code(word: str) -> None:
    found = re.search(rf"(?<![a-z]){re.escape(word)}", CODE.lower())

    assert found is None


def test_the_repository_holds_no_address() -> None:
    assert 'var SERVER = "http://CHANGE-ME:8123";' in TEXT
    assert 'var NTFY = "https://ntfy.sh/CHANGE-ME";' in TEXT
    assert re.findall(r"https?://[^\"\s]+", TEXT) == [
        "http://CHANGE-ME:8123",
        "https://ntfy.sh/CHANGE-ME",
    ]


def test_the_first_start_is_a_dry_run() -> None:
    assert re.search(r"^var TEST = true;$", TEXT, re.M)


def test_it_can_be_pasted_and_the_plug_can_run_it() -> None:
    """Shelly's JavaScript has no hoisting, classes or promises, and crashes on functions nested
    without a name; ``\\u`` is not read. ASCII survives every way of copying."""
    assert TEXT.isascii()
    assert len(TEXT) < 8000
    for missing in ("`", "=>", "class ", "async ", "await ", "Promise", "\\u", "const "):
        assert missing not in CODE
    assert re.findall(r"function\s*\(", CODE) == []
    # Every function is there before the one line that starts the script.
    assert TEXT.rstrip().endswith("\n}\n\nstart();")
    assert len(re.findall(r"^\w+\(.*\);$", CODE, re.M)) == 1


async def test_home_assistant_answers_the_question_without_a_login(
    hass: HomeAssistant, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """The page is Home Assistant's own, so a release that changes it fails here."""
    page = re.search(r'^var PAGE = "([^"]+)";', TEXT, re.M)
    assert page
    assert await async_setup_component(hass, "auth", {})
    client = await hass_client_no_auth()

    answer = await client.get(page[1])

    assert answer.status == 200
    assert answer.content_type == "application/json"
    text = await answer.text()
    assert '"providers"' in text
    assert len(text) < 1000
    assert (await client.get("/dry-run-no-such-page")).status == 404
