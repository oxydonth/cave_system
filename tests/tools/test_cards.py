"""The system's own cards (work package 70): their allow-list (``card_check.py``), how they are
registered and served, and that their words are the system's."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
import yaml
from homeassistant.components import weather

from custom_components.cave_heating.logic import Reason
from tests.tools import card_check
from tools.render_dashboard import ATTENTION_KINDS

REPO = Path(__file__).parents[2]
WWW = REPO / "homeassistant" / "www"
CARDS = sorted(card_check.SERVICES)
WALL = "cave-wall-card.js"


def source(name: str) -> str:
    return (WWW / name).read_text(encoding="utf-8")


def test_the_directory_holds_the_two_cards_and_nothing_else() -> None:
    assert sorted(path.name for path in WWW.iterdir()) == CARDS


@pytest.mark.parametrize("name", CARDS)
def test_a_card_passes_the_check(name: str) -> None:
    assert card_check.problems(name, source(name)) == []


@pytest.mark.parametrize(
    "added",
    [
        'eval("1")',
        "new Function(x)",
        'import("./x.js")',
        "fetch(x)",
        "new XMLHttpRequest()",
        "new WebSocket(x)",
        "new EventSource(x)",
        "navigator.sendBeacon(x)",
        "new Worker(x)",
        "document.cookie = 1",
        "localStorage.setItem(1, 2)",
        "sessionStorage.x = 1",
        "indexedDB.open(x)",
        "window.postMessage(x)",
        "window.open(x)",
        'window["fe" + "tch"](x)',
        "globalThis.x()",
        "location.href = x",
        "location = x",
        "el.outerHTML = x",
        "el.insertAdjacentHTML(1, x)",
        "new Image().src = x",
        "this.constructor(x)",
        "this._h.connection.sendMessagePromise(x)",
        "this._h.callApi(x)",
        "this._h.auth.data",
        "const t = `a ${fetch(x)} b`",
    ],
)
def test_each_forbidden_call_and_sink_is_refused_with_its_line(added: str) -> None:
    text = source(WALL) + f"\n{added};\n"
    line = len(text.splitlines())
    found = card_check.problems(WALL, text)
    assert any(problem.startswith(f"{WALL}:{line}: ") for problem in found), found


@pytest.mark.parametrize(
    "added",
    [
        'const u = "https://example.org/x.js"',
        "const u = 'http://example.org'",
        'const u = "//example.org/x"',
        'const c = "@import url(x.css)"',
        "const c = `a{background:url(/local/x.png)}`",
        'const h = "<script>x</script>"',
        'const h = `<img src="x">`',
        "const h = `<div onclick=${x}>`",
        'const h = "javascript:x"',
    ],
)
def test_each_forbidden_string_is_refused(added: str) -> None:
    assert card_check.problems(WALL, source(WALL) + f"\n{added};\n")


@pytest.mark.parametrize(
    ("added", "said"),
    [
        ('this._call("lock", "unlock", {})', "the service lock.unlock is not allowed"),
        ('this._call("homeassistant", "restart", {})', "homeassistant.restart is not allowed"),
        ("this._call(d, s, {})", "two literal names"),
        ('this._h.callService("lock", "unlock", {})', "`callService` occurs 2 times"),
        ('this._h.callWS({type: "config/auth/list"})', "websocket calls"),
        ('history.pushState(null, "", x)', "`history` may be used once"),
        ("el.innerHTML = x", "`innerHTML` occurs 3 times"),
        ('el.setAttribute("onclick", x)', "setting `onclick` is not allowed"),
    ],
)
def test_a_widening_of_what_a_card_may_do_is_refused(added: str, said: str) -> None:
    found = card_check.problems(WALL, source(WALL) + f"\n{added};\n")
    assert any(said in problem for problem in found), found


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        (
            '"select.select_option": []};',
            '"select.select_option": [], "lock.unlock": []};',
            "`_may`",
        ),
        ("if (!PATH.test(path)) return;", "", "`_go` must check"),
        (r"PATH = /^\/cave-heating(", r"PATH = /^\/(", "own pages"),
    ],
)
def test_a_weakened_guard_is_refused(old: str, new: str, said: str) -> None:
    text = source(WALL)
    assert old in text
    found = card_check.problems(WALL, text.replace(old, new))
    assert any(said in problem for problem in found), found


def test_a_card_over_the_size_bound_is_refused() -> None:
    text = source(WALL) + "\n" * card_check.MAX_LINES
    assert any("larger than" in problem for problem in card_check.problems(WALL, text))


def test_another_file_is_not_a_card() -> None:
    assert card_check.problems("other.js", "1;")


def test_comments_and_strings_are_not_code() -> None:
    split = card_check.split('a = "fetch" /* eval */ + /ev\'al"/.source // fetch\n+ `x${b}y`;')
    assert "fetch" not in split.code
    assert "eval" not in split.code
    assert "${b}" in split.code
    assert [text for _, text in split.strings] == ["fetch", "x", "y"]


def _configuration() -> dict:  # type: ignore[type-arg]
    class Loader(yaml.SafeLoader):
        pass

    Loader.add_multi_constructor("!", lambda loader, suffix, node: None)
    text = (REPO / "homeassistant" / "configuration.yaml").read_text()
    return yaml.load(text, Loader=Loader)  # noqa: S506 - a SafeLoader that skips !include


def test_the_resources_are_the_cards_with_their_hashes() -> None:
    """A changed card needs its new hash here, or browsers keep the old file for a month."""
    lovelace = _configuration()["lovelace"]
    assert lovelace["resource_mode"] == "yaml"
    expected = [
        {
            "url": f"/local/cave/{name}?v="
            f"{hashlib.sha256((WWW / name).read_bytes()).hexdigest()[:12]}",
            "type": "module",
        }
        for name in ("cave-wall-card.js", "cave-plan-card.js")
    ]
    assert lovelace["resources"] == expected


def test_the_cards_are_mounted_read_only_where_the_resources_point() -> None:
    compose = yaml.safe_load((REPO / "compose.yaml").read_text())
    volumes = compose["services"]["homeassistant"]["volumes"]
    assert "./homeassistant/www:/config/www/cave:ro" in volumes


def test_the_wall_dashboard_is_declared_without_a_sidebar_entry() -> None:
    wall = _configuration()["lovelace"]["dashboards"]["cave-wall"]
    assert wall["filename"] == "dashboards/wall.yaml"
    assert wall["show_in_sidebar"] is False


def _list(name: str, constant: str) -> list[str]:
    match = re.search(rf"const {constant} = \[(.*?)\];", source(name), re.DOTALL)
    assert match is not None
    return re.findall(r'"([^"]+)"', match.group(1))


def test_the_wall_cards_reasons_are_the_integrations() -> None:
    assert sorted(_list(WALL, "REASONS")) == sorted(reason.value for reason in Reason)


@pytest.mark.parametrize("name", CARDS)
def test_the_weather_states_are_home_assistants(name: str) -> None:
    match = re.search(r"const WEATHER = \{(.*?)\};", source(name), re.DOTALL)
    assert match is not None
    conditions = {
        value
        for key, value in vars(weather.const).items()
        if key.startswith("ATTR_CONDITION_") and key != "ATTR_CONDITION_CLASS"
    }
    assert set(re.findall(r'"?([a-z-]+)"?: "mdi:', match.group(1))) == conditions


def test_the_banners_kinds_are_the_attention_sensors() -> None:
    """The generator's kinds, the card's and the notification package's sensors are the same."""
    match = re.search(r"const ALERTS = \{(.*?)\};", source(WALL))
    assert match is not None
    kinds = re.findall(r"(\w+): \"mdi:", match.group(1))
    package = (REPO / "homeassistant" / "packages" / "cave_notifications.yaml").read_text()
    sensors = re.findall(r"unique_id: cave_attention_(\w+)", package)
    assert sorted(kinds) == sorted(ATTENTION_KINDS) == sorted(sensors)
