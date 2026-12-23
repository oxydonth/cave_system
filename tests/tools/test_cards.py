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


#: Ways past the check that a review found, and their like: each has to be refused on its line.
BYPASSES = [
    "const {_h: q} = this",
    "const {callWS: f} = q",
    "const {_may: m} = this",
    "const {_call: f} = this",
    'open("x")',
    "const f = open",
    "const {open: f} = q",
    'const h = "<video/src=x>"',
    'const h = "<svg><image href=x>"',
    'const h = "<input type=image src=x>"',
    "new Audio(x)",
    "new RTCPeerConnection()",
    'cookieStore.set("a", "b")',
    "img.srcset = x",
    'const h = "<video src=x>"',
    'const h = "<svg/onload=x>"',
    'const h = `<img srcset="x">`',
    'this._h["callService"]("lock", "unlock", {})',
    "this._h['callService'](x)",
    "this._h[`callService`](x)",
    'this._h?.["callService"](x)',
    'this._h["call" + "Service"](x)',
    "this._h[name](x)",
    'this._h["callWS"]({type: "config/auth/list"})',
    'this._h["connection"].x()',
    'this._h["auth"]',
    'this._h["fetchWithAuth"](x)',
    "this._h.services",
    "this._h?.callService(x)",
    "const h2 = this._h",
    "send(this._h)",
    "const {_h} = this",
    'const {["call" + "Service"]: c} = x',
    "el.hass.states",
    "el.setAttribute('onclick', x)",
    "el.setAttribute(`onclick`, x)",
    "el.setAttribute(name, x)",
    "el.setAttribute(\n  'onclick', x)",
    "el.setAttributeNS(null, 'onclick', x)",
    "el.onclick = x",
    "el.onerror ||= x",
    'el["onclick"] = x',
    'el["innerHTML"] = x',
    "el.innerHTML += x",
    "const w = window",
    'w["fetch"](x)',
    "const {fetch: f} = window",
    "send(window)",
    "window.top.x()",
    "const d = e.target.ownerDocument.defaultView",
    'this.ownerDocument.defaultView["fetch"](x)',
    "e.view.x()",
    "const h = history",
    "const l = location",
    "with (x) {}",
    'Reflect.get(this._h, "x")',
    "Object.assign(el, {onclick: x})",
    'this._may["lock.unlock"] = ["lock.x"]',
    "this._may[`${a}.${b}`] = x",
    "this._may.x = y",
    "this._may = {}",
    "const m = this._may",
    'this._call?.("lock", "unlock", {})',
    "const c = this._call",
    'this._call.bind(this)("lock", "unlock", {})',
    'setTimeout("x()", 1)',
    'this.dispatchEvent(new CustomEvent("hass-action", {detail: x}))',
    "this.dispatchEvent(new CustomEvent(name, {detail: x}))",
    'this.dispatchEvent(new Event("ll-rebuild"))[x]',
    "const E = CustomEvent",
    'customElements.get("hui-button-card")',
    'x.\\u0066etch("y")',
]


@pytest.mark.parametrize("added", BYPASSES)
def test_a_way_around_the_allow_list_is_refused_on_its_line(added: str) -> None:
    text = source(WALL) + f"\n{added};\n"
    first = len(source(WALL).splitlines()) + 2
    found = card_check.problems(WALL, text)
    on_it = [f"{WALL}:{line}: " for line in (first, first + 1)]
    assert any(problem.startswith(tuple(on_it)) for problem in found), found


def test_hass_is_not_passed_on_by_its_setter() -> None:
    text = source(WALL).replace("this._h = h;", "this._h = h; keep(h);")
    found = card_check.problems(WALL, text)
    assert any("only be kept" in problem for problem in found), found


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        (
            '"input_button.press": []};',
            '"input_button.press": [], "lock.unlock": []};',
            "`_may`",
        ),
        ("if (!PATH.test(path)) return;", "", "`_go` must check"),
        (r"PATH = /^\/cave-heating(", r"PATH = /^\/(", "own pages"),
        ("if (!this._may[", "if (false && !this._may[", "`_call` must check"),
    ],
)
def test_a_weakened_guard_is_refused(old: str, new: str, said: str) -> None:
    text = source(WALL)
    assert old in text
    found = card_check.problems(WALL, text.replace(old, new))
    assert any(said in problem for problem in found), found


def test_a_card_over_either_size_bound_is_refused() -> None:
    text = source(WALL)
    for over in (text + "\n" * card_check.MAX_LINES, text + " " * card_check.MAX_BYTES):
        assert any("larger than" in problem for problem in card_check.problems(WALL, over))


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
