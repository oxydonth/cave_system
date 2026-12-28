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
NEON = card_check.LOOK
MONTH = card_check.MONTH_CARD
PARCELS = card_check.PARCELS_CARD
PLAN_NEON = card_check.PLAN_LOOK
LOOKS = sorted(card_check.LOOKS)
FONTS = sorted(path.name for path in (WWW / "fonts").iterdir())


def source(name: str) -> str:
    return (WWW / name).read_text(encoding="utf-8")


def test_the_directory_holds_the_cards_and_their_font_and_nothing_else() -> None:
    assert sorted(path.name for path in WWW.iterdir()) == [*CARDS, "fonts"]
    assert FONTS == [
        "OFL.txt",
        "rajdhani-Bold.woff2",
        "rajdhani-Medium.woff2",
        "rajdhani-SemiBold.woff2",
    ]
    licence = (WWW / "fonts" / "OFL.txt").read_text(encoding="utf-8")
    assert "Indian Type Foundry" in licence
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence
    for name in FONTS[1:]:
        assert (WWW / "fonts" / name).read_bytes()[:4] == b"wOF2"
        assert "rajdhani-${cut}.woff2" in source(NEON)
        assert name.removeprefix("rajdhani-").removesuffix(".woff2") in card_check.FONTS


@pytest.mark.parametrize("name", CARDS)
def test_a_card_passes_the_check(name: str) -> None:
    assert card_check.problems(name, source(name)) == []


def test_every_card_escapes_with_one_and_the_same_line() -> None:
    """The cards share no file, so the line is copied (work package 119): the five signs of HTML,
    once in each card."""
    for name in CARDS:
        lines = [text.strip() for text in source(name).splitlines()]
        assert lines.count(card_check.ESC) == 1, name
        assert source(name).count("/[&<>") == 1, name


def test_the_wall_and_the_tv_card_clean_a_text_with_the_same_line() -> None:
    """The TV's title and app at most 80 characters, an appointment's title 60; the rule itself is
    held to ``shown.py`` in ``tests/e2e/test_cards_browser.py``."""

    def rule(name: str) -> str:
        (line,) = (text for text in source(name).splitlines() if "const cut = " in text)
        return line.strip()

    tv = rule("cave-tv-card.js")
    assert (tv.count("> 80 "), tv.count("slice(0, 79)")) == (1, 1)
    assert rule(WALL) == tv.replace("> 80 ", "> 60 ").replace("slice(0, 79)", "slice(0, 59)")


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
        (r"PATH = /^(\/cave-heating(", r"PATH = /^(\/(", "own pages"),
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


def _in_the_neon_cards_class(member: str) -> str:
    changed = source(NEON).replace("  _build() {", f"  {member}\n  _build() {{")
    assert changed != source(NEON)
    return changed


@pytest.mark.parametrize(
    "member",
    [
        "setConfig(c) { super.setConfig(c); }",
        "set hass(h) { super.hass = h; }",
        "_call(domain, service, data) { return super._call(domain, service, data); }",
        '"_call"(domain, service, data) {}',
        "_click(e) { super._click(e); }",
        "_set(t) { super._set(t); }",
        "_flush() {}",
        "_ask(text, fn) { fn(); }",
        "_go(path) {}",
        "_x() { this._may = {}; }",
        'x() { this._call("homeassistant", "toggle", {entity_id: "lock.door"}); }',
        'x() { this._h.callService("lock", "unlock", {}); }',
        'x() { this._may["homeassistant.toggle"].push("lock.door"); }',
        "x() { this._pending = {entity_id: 1}; }",
        'x() { this.shadowRoot.querySelector("button").click(); }',
        'x() { this.dispatchEvent(new Event("ll-rebuild")); }',
        "[name]() {}",
    ],
)
def test_the_neon_card_takes_over_nothing_that_acts(member: str) -> None:
    """What calls a service, says what may be switched or takes a tap stays the wall card's."""
    assert card_check.problems(NEON, _in_the_neon_cards_class(member))


@pytest.mark.parametrize(
    "member",
    [
        # A tap or a listener of its own.
        'x() { this.$(".w").addEventListener("click", e => this._select(1)); }',
        'x() { window.addEventListener("pointermove", e => this._select(1)); }',
        'x() { this.$(".w").removeEventListener("pointerup", null); }',
        # Pressing by code, in any form.
        'x() { this.$("[data-lamp]").click?.(); }',
        'x() { this.$("[data-lamp]").click (); }',
        'x() { const b = this.$("[data-lamp]"); b.click.call(b); }',
        # The font's way to another address.
        'x() { new FontFace("x", this._c.font).load(); }',
        'x() { new FontFace("x", "u" + "rl(ht" + "tps:/" + "/evil.example/)").load(); }',
        # A protected name spelled so that no reading for the name finds it.
        'x() { const {"_ma\\x79": m} = this; }',
        '"_cal\\x6c"(d, s, data) { return 1; }',
        'set "hass"(h) { const {"callServic\\x65": f} = h; }',
        'x() { return "a\\x62"; }',
        '"x"(a) {}',
        "set  hass(h) {}",
        "get hass() { return 1; }",
        # What it has no use for.
        'x() { this.shadowRoot.innerHTML = this._n("a"); }',
        'x() { this.$(".w").innerHTML = ""; }',
        'x() { history.pushState(null, "", "/x"); }',
        "x() { setInterval(() => this._select(1), 10); }",
        "x() { setTimeout(() => this._select(1), 10); }",
        "x() { requestAnimationFrame(() => this._select(1)); }",
        "x() { new MutationObserver(() => this._select(1)).observe(this, {}); }",
        "x() { new ResizeObserver(() => this._select(1)).observe(this); }",
        'x() { customElements.get("cave-wall-card").prototype._st = null; }',
        'x() { customElements.define("cave-wall-card", class extends HTMLElement {}); }',
        "x() { this._local = 28; }",
        "x() { this._e = 1; }",
        'x() { this._c.home_mode = "x"; }',
        "x() { this._sel++; }",
        "x() { this._endDrag(); }",
        "x() { clearTimeout(this._send); }",
    ],
)
def test_the_neon_card_is_refused_what_it_has_no_use_for(member: str) -> None:
    assert card_check.problems(NEON, _in_the_neon_cards_class(member))


@pytest.mark.parametrize("name", CARDS)
def test_no_card_makes_a_font_of_its_own(name: str) -> None:
    """The neon card's one block is cut out before the rules are read."""
    text = source(name) + '\nnew FontFace("x", u).load();\n'
    assert any("`FontFace`" in problem for problem in card_check.problems(name, text))


@pytest.mark.parametrize(
    "member",
    [
        "_disc() { super._disc(); }",
        "_fit() {}",
        "_ticks(n) { return this._fmt(n) + this._h?.locale?.language; }",
    ],
)
def test_the_neon_card_may_draw_its_own_frame(member: str) -> None:
    assert card_check.problems(NEON, _in_the_neon_cards_class(member)) == []


@pytest.mark.parametrize(
    "added",
    [
        "document.body.append(x)",
        "document.fonts.add(x)",
        "fetch(x)",
        "window.x = 1",
        'const u = "https://example.org/x.js"',
        'const u = "url(/local/x.png)"',
        'el.setAttribute("onclick", x)',
        'customElements.get("hui-button-card")',
    ],
)
def test_every_cards_rules_hold_for_the_neon_card(added: str) -> None:
    assert card_check.problems(NEON, source(NEON) + f"\n{added};\n")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("document.fonts.add(face)", "document.body.append(face)"),
        ("url(/local/cave/fonts/", "url(/local/other/"),
        ("url(/local/cave/fonts/", "url(https://example.org/"),
    ],
)
def test_another_form_of_the_fonts_registration_is_refused(old: str, new: str) -> None:
    text = source(NEON)
    assert old in text
    assert card_check.problems(NEON, text.replace(old, new))


def _in_the_neon_plan_cards_class(member: str) -> str:
    changed = source(PLAN_NEON).replace("  _build() {", f"  {member}\n  _build() {{")
    assert changed != source(PLAN_NEON)
    return changed


#: What is the plan card's alone (rule D6), and what no look may use: each tried as a member.
NOT_THE_PLAN_LOOKS = [
    "setConfig(c) { super.setConfig(c); }",
    "set hass(h) { super.hass = h; }",
    "get hass() { return 1; }",
    "x() { this.hass = 1; }",
    "x(o) { return o.hass; }",
    "_call(domain, service, data) { return super._call(domain, service, data); }",
    '"_call"(domain, service, data) {}',
    "_go(path) {}",
    "_listen() {}",
    "_more(e) {}",
    "_full() {}",
    "_size() {}",
    "x() { this._may = {}; }",
    'x() { const {_may: m} = this; m["homeassistant.toggle"].push("lock.door"); }',
    'x() { this._call("homeassistant", "toggle", {entity_id: "lock.door"}); }',
    'x() { this._h.callService("lock", "unlock", {}); }',
    'x() { this._h.callWS({type: "config/auth/list"}); }',
    'x() { this._go("/cave-neon/plan"); }',
    'x() { this._more("lock.door"); }',
    "x() { this._listen(); }",
    "x() { this._full(); }",
    "x() { this._size(); }",
    "x() { this._down = 0; }",
    "x() { this._held = false; }",
    "x() { clearTimeout(this._hold); }",
    "x() { this._up(); }",
    "x() { clearInterval(this._tm); }",
    "connectedCallback() {}",
    "disconnectedCallback() {}",
    'x() { this.$("[data-switch]").click(); }',
    'x() { this.shadowRoot.addEventListener("click", () => this._draw()); }',
    'x() { this.dispatchEvent(new Event("hass-more-info")); }',
    'x() { this.shadowRoot.innerHTML = ""; }',
    'x() { history.pushState(null, "", "/x"); }',
    "x() { setInterval(() => this._draw(), 10); }",
    "x() { setTimeout(() => this._draw(), 10); }",
    "x() { new ResizeObserver(() => this._draw()).observe(this); }",
    "x() { this._c = {}; }",
    "x() { this._sig = {}; }",
    "[name]() {}",
    'x() { const {"_ma\\x79": m} = this; }',
    'x() { customElements.get("cave-plan-card").prototype._go = null; }',
    'x() { customElements.define("cave-plan-card", class extends HTMLElement {}); }',
    'x() { customElements.get("cave-wall-card"); }',
    'x() { customElements.define("cave-neon-card", class extends HTMLElement {}); }',
    "x() { document.body.append(this); }",
    'x() { new FontFace("Rajdhani", "url(/local/cave/fonts/x.woff2)").load(); }',
    "x(k) { return this._c[k]; }",
    'x() { this.$(".p").setAttribute("onclick", "1"); }',
]


@pytest.mark.parametrize("member", NOT_THE_PLAN_LOOKS)
def test_the_neon_plan_card_takes_over_nothing_that_acts(member: str) -> None:
    assert card_check.problems(PLAN_NEON, _in_the_neon_plan_cards_class(member))


def test_the_neon_plan_card_may_not_register_the_fonts() -> None:
    text = source(PLAN_NEON) + "\n" + card_check.FONTS
    assert any("`document`" in problem for problem in card_check.problems(PLAN_NEON, text))


@pytest.mark.parametrize(
    "member",
    [
        "_draw() { super._draw(); }",
        "_more_words(n) { return this._fmt(n) + this._lang; }",
    ],
)
def test_the_neon_plan_card_may_draw_its_own_frame(member: str) -> None:
    assert card_check.problems(PLAN_NEON, _in_the_neon_plan_cards_class(member)) == []


#: A member named by a composed name, taken through something that only looks like a table of
#: words: the review's line first.
COMPOSED = [
    "x(o, key) { return [o][0][key]; }",
    "x(o, key) { return o[this._lang][key]; }",
    "x(o, key) { return {en: o}.en[key]; }",
    "x(o, key) { return this.WORDS[this._lang][key]; }",
    "x(o, key) { const WORDS = {en: o, de: o}; return WORDS[this._lang][key]; }",
    "x(o, key) { const TEXT = {en: o}; return TEXT.en[key]; }",
    "x(o, key, PLAN_WORDS) { return PLAN_WORDS[this._lang][key]; }",
    "x(o, key) { const {a: TEXT} = {a: {en: o}}; return TEXT.en[key]; }",
    "x(o, key) { TEXT.en = o; return TEXT.en[key]; }",
    "x(o, key) { TEXT[this._lang] = o; return TEXT[this._lang][key]; }",
    "x(o, key) { [TEXT.en] = [o]; return TEXT.en[key]; }",
    "x(o, key) {\nconst TEXT = {en: o, de: o};\nreturn TEXT[this._lang][key]; }",
    # The lookup of the line that escapes, anywhere else.
    "x(c) { return {x: 1}[c]; }",
    "x(c) { return ({x: 1}[c]); }",
]


@pytest.mark.parametrize("member", COMPOSED)
@pytest.mark.parametrize("name", CARDS)
def test_a_member_by_a_composed_name_is_refused(name: str, member: str) -> None:
    if name in LOOKS:
        text = source(name).replace("  _build() {", f"  {member}\n  _build() {{")
    elif name == card_check.TV:
        text = source(name).replace("    show(h, c) {", f"    {member}\n    show(h, c) {{")
    else:
        text = source(name).replace("  getCardSize() {", f"  {member}\n  getCardSize() {{")
    assert text != source(name)
    found = card_check.problems(name, text)
    assert any("is not allowed" in problem for problem in found), found


@pytest.mark.parametrize("member", ['({a: "b"})[s.state]', '{a: "b"}[s.state]'])
def test_the_wall_card_looks_up_no_table_without_a_name_but_its_one(member: str) -> None:
    assert source(WALL).count(card_check.MACHINE_CLASS) == 1
    for added in (member, card_check.MACHINE_CLASS):
        found = card_check.problems(WALL, source(WALL) + f"\nconst m = {added};\n")
        assert any("the computed member" in problem for problem in found), added


@pytest.mark.parametrize("after", ["[s.attributes.k]", '["constructor"]', "[s.attributes.k](s.a)"])
def test_nothing_is_looked_up_in_what_the_wall_cards_table_gives(after: str) -> None:
    table = card_check.MACHINE_CLASS
    found = card_check.problems(WALL, source(WALL).replace(table, table + after))
    assert any("the computed member" in problem for problem in found)


#: The end of an allowed chain on another object: the card, the member, the chain that is named.
OTHER_CHAINS = [
    (WALL, "o._hist[id]", "o._hist"),
    (WALL, "this._c._hist[id]", "this._c._hist"),
    (WALL, "f().this._hist[id]", ".this._hist"),
    (WALL, "o.rooms[this._sel]", "o.rooms"),
    (WALL, "o.states[e]", "o.states"),
    (WALL, "this._h.x.states[e]", "this._h.x.states"),
    (WALL, "o._may[`${domain} ${service}`]", "o._may"),
    (WALL, "o.sum[k]", "o.sum"),
    (WALL, "f().sum[k]", ".sum"),
    (WALL, "f()?.sum[k]", ".sum"),
    (WALL, "o[0]\n.cnt[k]", ".cnt"),
    ("cave-plan-card.js", "o._sig[key]", "o._sig"),
    ("cave-plan-card.js", "o.polygon[i]", "o.polygon"),
    (NEON, "o._hist[id]", "o._hist"),
    (NEON, "this.rooms[this._sel]", "this.rooms"),
    (card_check.MONTH_CARD, "o._data[part]", "o._data"),
    (card_check.MONTH_CARD, "o.low[side]", "o.low"),
    (card_check.TV, "o.states[e]", "o.states"),
]


@pytest.mark.parametrize(("name", "member", "chain"), OTHER_CHAINS)
def test_the_end_of_a_longer_chain_is_not_the_allowed_member(
    name: str, member: str, chain: str
) -> None:
    found = card_check.problems(name, source(name) + f"\n{member};\n")
    assert any(f"the computed member `{chain}[...]`" in problem for problem in found), found


@pytest.mark.parametrize(
    "added",
    [
        "(may, key) => may[key]",
        'const may = {"lock.unlock": []}; may[key]',
        "let may = o; may[key]",
        "const {may} = o",
        "may = o",
        "send(...may)",
        'may[key] = ["lock.x"]',
        'may[key].push("lock.door")',
        "const list = may[key]",
    ],
)
def test_another_table_of_what_may_be_controlled_is_refused(added: str) -> None:
    found = card_check.problems(WALL, source(WALL) + f"\n{added};\n")
    assert any("this use of `may` is not allowed" in problem for problem in found), found


@pytest.mark.parametrize("name", CARDS)
def test_no_card_reads_or_writes_json(name: str) -> None:
    found = card_check.problems(name, source(name) + "\nJSON.parse(x);\n")
    assert any("`JSON` is not allowed" in problem for problem in found), found


def test_every_look_is_one_of_a_card_that_is_checked() -> None:
    for name, look in card_check.LOOKS.items():
        assert card_check.SERVICES[name] == frozenset()
        assert f'"{look.base}"' in source(name)
        assert look.base + ".js" in card_check.SERVICES
        assert {"_full", "_size"} <= set(look.of_the_base)


@pytest.mark.parametrize("name", ["cave-wall-card.js", "cave-plan-card.js"])
@pytest.mark.parametrize(
    ("old", "new"),
    [
        (r"\/cave-neon\/(neon|plan)", r"\/cave-neon\/[a-z]+"),
        (r"\/cave-neon\/(neon|plan)", r"\/cave-neon(\/[a-z0-9_-]+)*"),
        (r"\/cave-neon\/(neon|plan)", r"\/cave-neon\/(neon|plan|wall)"),
        (r")$/, COLOR", r")/, COLOR"),
    ],
)
def test_a_wider_path_pattern_is_refused(name: str, old: str, new: str) -> None:
    text = source(name)
    if old not in text:  # the plan card declares no colour
        old, new = r")$/;", r")/;"
    assert old in text
    found = card_check.problems(name, text.replace(old, new))
    assert any("PATH must allow only" in problem for problem in found), found


def test_the_fonts_are_registered_once() -> None:
    assert source(NEON).count(card_check.FONTS) == 1
    assert card_check.problems(NEON, source(NEON) + card_check.FONTS)


@pytest.mark.parametrize("name", [name for name in CARDS if name not in (NEON, card_check.TV)])
def test_no_other_card_may_use_the_fonts_registration(name: str) -> None:
    text = source(name) + "\n" + card_check.FONTS
    assert any("`document`" in problem for problem in card_check.problems(name, text))


@pytest.mark.parametrize(("name", "constant"), [(NEON, "NEON"), (PLAN_NEON, "PLAN_LOOK")])
def test_the_neon_look_animates_only_briefly_and_only_where_motion_is_wanted(
    name: str, constant: str
) -> None:
    """Cheap tablets on a wall: nothing moves for good."""
    style = re.search(rf"const {constant} = `([^`]*)`", source(name))
    assert style is not None
    css = style.group(1)
    before = css.partition("@media (prefers-reduced-motion:no-preference){")[0]
    assert "animation:" not in before.replace("animation:none", "")
    assert "infinite" not in css
    durations = re.findall(r"animation:[\w-]+ (\d*\.?\d+)s", css)
    assert all(float(duration) < 0.5 for duration in durations)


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
        for name in (
            "cave-wall-card.js",
            "cave-plan-card.js",
            "cave-neon-card.js",
            "cave-neon-plan-card.js",
            "cave-month-card.js",
            "cave-tv-card.js",
            "cave-parcels-card.js",
        )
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


def test_the_neon_dashboard_is_declared_beside_the_wall_dashboard() -> None:
    assert _configuration()["lovelace"]["dashboards"]["cave-neon"] == {
        "mode": "yaml",
        "title": "Neon",
        "icon": "mdi:lightning-bolt",
        "show_in_sidebar": True,
        "filename": "dashboards/neon.yaml",
    }


def _list(name: str, constant: str) -> list[str]:
    match = re.search(rf"const {constant} = \[(.*?)\];", source(name), re.DOTALL)
    assert match is not None
    return re.findall(r'"([^"]+)"', match.group(1))


def test_the_wall_cards_reasons_are_the_integrations() -> None:
    assert sorted(_list(WALL, "REASONS")) == sorted(reason.value for reason in Reason)


@pytest.mark.parametrize(
    "name", [n for n in CARDS if n not in (*LOOKS, card_check.TV, MONTH, PARCELS)]
)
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


# ------------------------------------------------ the TV's part, a file of its own (WP82)

TV = card_check.TV


def test_only_the_tv_card_may_call_the_media_players_services() -> None:
    four = {name for name in card_check.SERVICES[TV] if name.startswith("media_player.")}
    assert len(four) == 4
    for name in CARDS:
        if name != TV:
            assert not four & card_check.SERVICES[name]
    pressed = 'x() { this._call("media_player", "volume_up", {}); }'
    assert any(
        "media_player.volume_up is not allowed" in problem
        for problem in card_check.problems(WALL, source(WALL) + f"\n{pressed}\n")
    )


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('"media_player", "volume_up"', '"media_player", "turn_off"', "turn_off is not allowed"),
        (
            "this._may = may; this._tv = t;",
            "this._tv = t;",
            "`_may` is set once, by `show`",
        ),
        (
            "if (!this._may[`${domain}.${service}`]?.includes(data.entity_id)) return",
            "if (false) return",
            "`_call` must check `_may` first",
        ),
        ("this._h = h;", "this._h = h; history.pushState(null, '', '/x');", "`history`"),
        ("this._h = h;", "this._h = h; window.dispatchEvent(1);", "`window`"),
        ("this._h = h;", "this._h = h; this._h.callWS({});", "this use of `_h`"),
        ("this._h = h;", "this._h = h; other(this._h);", "this use of `_h`"),
        ("this._h = h;", "this._h = h; other(h);", "may only keep `hass`"),
        ("this._h = h;", "this._h = h; this.parentElement.x = h;", "may only keep `hass`"),
        ("this._h = h;", "this.parentElement.x = this._h = h;", "may only keep `hass`"),
        ("this._h = h;", "this._h = h; other(arguments[0]);", "may only keep `hass`"),
        ("this._h = h;", "this._h = h; other(...arguments);", "may only keep `hass`"),
        ("this._h = h;", "this._h = h; other(...h);", "may only keep `hass`"),
        ("show(h, c) {", "show(x, c) { other(x);", "by that signature"),
        # The later of two replaces the one that is checked.
        ("handleEvent(e) {", "show(x, c) { other(x); }\n handleEvent(e) {", "by that signature"),
        ("handleEvent(e) {", "async show(x) { other(x); }\n handleEvent(e) {", "by that signature"),
        ("handleEvent(e) {", '"show"(x) { other(x); }\n handleEvent(e) {', "by that signature"),
        ("handleEvent(e) {", "show = x => other(x);\n handleEvent(e) {", "by that signature"),
    ],
)
def test_the_tv_card_is_refused_anything_more(old: str, new: str, said: str) -> None:
    text = source(TV)
    assert old in text
    found = card_check.problems(TV, text.replace(old, new, 1))
    assert any(said in problem for problem in found), found


def test_the_tv_card_has_a_small_limit_of_its_own() -> None:
    lines, size = card_check.LIMITS[TV]
    assert lines <= 60
    assert size <= 5_000
    for over in (source(TV) + "\n" * lines, source(TV) + " " * size):
        assert any("larger than" in problem for problem in card_check.problems(TV, over))


@pytest.mark.parametrize(
    "added",
    [
        "other(this._h)",
        'this.$("cave-tv-card").hass = this._h',
        'this.$("other-card")?.show(this._h, this._c)',
    ],
)
def test_the_wall_card_hands_hass_to_the_tv_card_and_to_nothing_else(added: str) -> None:
    found = card_check.problems(WALL, source(WALL) + f"\nx() {{ {added}; }}\n")
    assert any("this use of `_h`" in problem for problem in found), found
    for name in (NEON, "cave-plan-card.js"):
        handed = 'x() { this.$("cave-tv-card")?.show(this._h, this._c); }'
        assert card_check.problems(name, source(name) + f"\n{handed}\n")


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        (
            card_check.ASKED,
            'const PARTS = ["cave_heating", "cave_costs", "cave_laundry", "lock"];',
            "PARTS",
        ),
        ("if (!PARTS.includes(domain))", "if (false && !PARTS.includes(domain))", "`_ask`"),
        ('callService(domain, "month"', 'callService(domain, "reload"', "`_ask`"),
        ("  _wanted() {", "  _open() { this._h.callService('lock', 'unlock'); }\n  _wanted() {", "`callService`"),  # noqa: E501
        ("  _wanted() {", "  _hook() { this._ask = x => x; }\n  _wanted() {", "replaced"),
        (r"PATH = /^\/cave-heating(", r"PATH = /^\/(", "own pages"),
        ("  _wanted() {", "  _more() { this._h.callWS({type: 'x'}); }\n  _wanted() {", "websocket"),
    ],
)  # fmt: skip
def test_a_weakened_month_card_is_refused(old: str, new: str, said: str) -> None:
    text = source(MONTH)
    assert old in text
    found = card_check.problems(MONTH, text.replace(old, new))
    assert any(said in problem for problem in found), found


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('"cave_parcels", "details", {}', '"cave_parcels", "reload", {}', "`_ask`"),
        ('"cave_parcels", "details", {}', '"lock", "unlock", {}', "`_ask`"),
        ('"cave_parcels", "done", {parcel}', '"lock", "unlock", {parcel}', "`_done`"),
        ('"cave_parcels", "done", {parcel}', '"cave_parcels", "reload", {parcel}', "`_done`"),
        ("  _check() {", "  _hook() { this._done = x => x; }\n  _check() {", "`_done` may not"),
        ("  _check() {", "  _more() { this._done(1); }\n  _check() {", "`_done` must be there 2"),
        ("this._listen(); }\n", "}\n    this._listen();\n", "once in the card's life"),
        ("this._seen = state;", "this._seen = state; this._tap(1);", "`_tap` must be there 2"),
        ("this._armed !== id", "false", "`_tap`"),
        (" < 400) return;", " < 0) return;", "`_tap`"),
        ('e.key === "Enter"', 'e.key === "x"', "`_listen`"),
        ("_disarm() { this._armed = null;", "_disarm() { this._check();", "`_disarm`"),
        ("  _check() {", "  get _wait() { return 1; }\n  _check() {", "accessor"),
        ("  _check() {", "  set x(y) {}\n  _check() {", "accessor"),
        ("  _check() {", "  '_done'(x) {}\n  _check() {", "quoted name"),
        ("  _check() {", "  ['_do' + 'ne'](x) {}\n  _check() {", "computed name"),
        ("  _check() {", "  _more(p) { this._armed = p.id; }\n  _check() {", "only a tap"),
        ("this._armed = this._failed = null", "this._armed = this._failed = 1", "only a tap"),
        ("  _check() {", "  _more(id) { this._armed ??= id; }\n  _check() {", "only a tap"),
        ("  _check() {", "  _more(id) { [this._armed] = [id]; }\n  _check() {", "only a tap"),
        ("  _check() {", "  _more() { this._at = 0; }\n  _check() {", "only a tap"),
        ("  _check() {", "  _more() { this._sent = null; }\n  _check() {", "only a tap"),
        ("  _check() {", "  _more(id) { const {'_tap': go} = this; go.call(this, id); }\n  _check() {", "`_tap` in a string"),  # noqa: E501
        ("  _check() {", "  _more(id) { const {'_done': go} = this; go.call(this, id); }\n  _check() {", "`_done` in a string"),  # noqa: E501
        ("  _check() {", "  '_tap' = x => x;\n  _check() {", "`_tap` in a string"),
        ("  _check() {", "  _more(b) { this.__defineGetter__(b, 1); }\n  _check() {", "__define"),
        ("  _check() {", "  _more(b) { b.dispatchEvent(new Event('c' + 'lick')); }\n  _check() {", "no event but"),  # noqa: E501
        ('e.target.closest("button")?.dataset.id', "e.target.dataset.id", "`_listen`"),
        ("this._disarm(), 5000", "this._tap(this._armed), 5000", "`_wait`"),
        ("  _check() {", "  _open() { this._h.callService('lock', 'unlock'); }\n  _check() {", "`callService`"),  # noqa: E501
        ("  _check() {", "  _hook() { this._ask = x => x; }\n  _check() {", "replaced"),
        ("  _check() {", "  _more() { this._h.callWS({type: 'x'}); }\n  _check() {", "websocket"),
        ("  _check() {", "  _more() { history.pushState(null, '', '/x'); }\n  _check() {", "`history`"),  # noqa: E501
        ("  _check() {", "  _more() { this.addEventListener('click', 1); }\n  _check() {", "listener"),  # noqa: E501
        ("  _check() {", "  _more() { window.dispatchEvent(1); }\n  _check() {", "`window`"),
        ('new CustomEvent("card-visibility-changed",', 'new CustomEvent("hass-more-info",', "`CustomEvent`"),  # noqa: E501
        ("  _check() {", "  _more() { localStorage.setItem(1, this._h); }\n  _check() {", "localStorage"),  # noqa: E501
        ("    } catch {", "      console.log(this._answer);\n    } catch {", "console"),
        ("  _check() {", "  _more() { console.warn(this._h); }\n  _check() {", "console"),
        ("  _check() {", "  _more() { setInterval(() => this._check(), 1); }\n  _check() {", "setInterval"),  # noqa: E501
        ("  _check() {", "  _more() { setTimeout(() => this._check(), 1); }\n  _check() {", "setTimeout"),  # noqa: E501
        ("  _check() {", "  _more() { this.title = 'x'; }\n  _check() {", "title"),
        ("  _check() {", "  _more() { this.setAttribute('title', 'x'); }\n  _check() {", "title"),
        ("<li><div", '<li title="${esc(what)}"><div', "title"),
    ],
)  # fmt: skip
def test_a_weakened_parcels_card_is_refused(old: str, new: str, said: str) -> None:
    text = source(PARCELS)
    assert old in text
    found = card_check.problems(PARCELS, text.replace(old, new))
    assert any(said in problem for problem in found), found


@pytest.mark.parametrize(
    ("card", "form", "changed", "said"),
    [
        (PARCELS, card_check.ASK_DONE, ('"cave_parcels", "done", {parcel}', '"lock", "unlock", {}'), "`_done`"),  # noqa: E501
        (PARCELS, card_check.ASK_DETAILS, ('"cave_parcels", "details"', '"lock", "unlock"'), "`_ask`"),  # noqa: E501
        (PARCELS, card_check.TAPS, ("this._armed !== id", "false"), "`_tap`"),
        (PARCELS, card_check.LISTEN_ONCE, ("{ this.attach", "this.attach"), "once in the card's life"),  # noqa: E501
        (MONTH, card_check.ASK, ('"month"', '"reload"'), "`_ask`"),
    ],
)  # fmt: skip
def test_a_form_copied_into_a_comment_does_not_count(
    card: str, form: str, changed: tuple[str, str], said: str
) -> None:
    text = source(card)
    assert text.count(form) == 1
    assert changed[0] in form
    weakened = text.replace(form, f"/*\n{form}*/\n{form.replace(*changed)}")
    found = card_check.problems(card, weakened)
    assert any(said in problem for problem in found), found


def test_no_other_card_may_ask_what_is_in_the_parcels() -> None:
    for name in CARDS:
        assert ("cave_parcels.details" in card_check.SERVICES[name]) == (name == PARCELS)
        if name != PARCELS:
            assert "cave_parcels" not in source(name).replace('"sensor.cave_parcels"', "")


def test_the_month_dashboard_is_declared_in_the_sidebar() -> None:
    assert _configuration()["lovelace"]["dashboards"]["cave-month"] == {
        "mode": "yaml",
        "title": "Trends",
        "icon": "mdi:chart-bar",
        "show_in_sidebar": True,
        "filename": "dashboards/month.yaml",
    }


def test_behind_a_receiver_the_tv_card_draws_no_volume_keys() -> None:
    """``receiver: true`` (concept section 23.3): both volume keys, and only they, wait for a TV
    that can turn itself up."""
    lines = source(TV).splitlines()
    assert any("const loud = t.receiver !== true" in line for line in lines)
    for key in ("volume_down", "volume_up"):
        (drawn,) = [line for line in lines if f'"{key}", "mdi:' in line]
        assert drawn.strip().startswith("if (loud) "), key
    (both,) = [line for line in lines if '"media_play", "mdi:play"' in line]
    assert "if (loud)" not in both
    assert '"media_pause", "mdi:pause"' in both
