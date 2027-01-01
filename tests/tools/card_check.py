"""The allow-list of the system's own cards (work package 70, concept section 10), as a static
check of ``homeassistant/www``: what a card's JavaScript may not contain, and the few things of
Home Assistant it may use. The code runs in the owner's browser with his session, so a change that
widens this list is a change of the contract.

The two neon cards (:data:`LOOKS`) are subclasses of the wall and the plan card that only draw:
each may name nothing by which a service is called, the list of what may be switched is changed, a
tap is taken or made, markup is written, the page navigates or something runs later
(:data:`NOT_A_LOOKS`), and nothing that is its base card's alone (:class:`Look`); it may define no
accessor and no member by a quoted or computed name, write no string with a backslash, set no
property of the card, and name only its own and its base card to the registry of elements. The
neon wall card alone may register the fonts beside it, in the one exact form of :data:`FONTS`, the
only use of ``document`` and of ``FontFace``.

The TV card (concept section 23) is the TV's part of the wall card, in a file of its own with a
limit of its own. It alone may call the TV's four ``media_player`` services; it has no websocket,
no navigation and no ``window``, and ``show`` is the one place that sets its ``_may``. The wall card
may hand ``hass`` to it, in one exact form, and to nothing else.

It reads the source in three parts: the code with comments, strings and regular expressions
blanked (the text of a template literal too, not the code inside ``${...}``), the strings, and the
source as a whole. Where it can, it refuses a whole form and allows the few uses the cards have
(computed member access, ``window``, ``location``, the ``hass`` object, ``_may``, events), so that
a new use needs a new entry here. It is still a reading of the text: a net for mistakes and plain
additions beside the review, not a sandbox, and code written to get past it can.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_LINES = 480
MAX_BYTES = 48_000

#: The TV's part of the wall card, and its own, smaller limits (lines, bytes).
TV = "cave-tv-card.js"
LIMITS = {TV: (60, 5_000)}
#: The card of the month (work package 84): it asks three services that change nothing, through
#: one method in the one form of :data:`ASK`, and takes no list of entities.
MONTH_CARD = "cave-month-card.js"
ASK = """\
  _ask(domain, month) {
    if (!PARTS.includes(domain)) return Promise.reject(new Error(`not allowed: ${domain}`));
    return this._h.callService(domain, "month", month ? {month} : {}, undefined, false, true);
  }
"""
ASKED = 'const PARTS = ["cave_heating", "cave_costs", "cave_laundry"];'
#: The card of what is in the parcels (work packages 92 and 105): it calls two actions that answer
#: only to a named person, one that changes nothing through one method in the one form of
#: :data:`ASK_DETAILS` and one that takes a parcel off the list in the one form of
#: :data:`ASK_DONE`. :data:`TAPS` is the whole of how it takes a tap: on its buttons only, two on
#: one button, with its one timer; :data:`LISTEN_ONCE` is where it starts to. It has no websocket
#: call and does not navigate.
PARCELS_CARD = "cave-parcels-card.js"
ASK_DETAILS = """\
  _ask() {
    return this._h.callService("cave_parcels", "details", {}, undefined, false, true);
  }
"""
ASK_DONE = """\
  _done(parcel) {
    return this._h.callService("cave_parcels", "done", {parcel}, undefined, false);
  }
"""
TAPS = """\
  _listen() {
    this.shadowRoot.addEventListener("keydown", e => { if (e.repeat && e.key === "Enter") e.preventDefault(); });
    this.shadowRoot.addEventListener("click", e => this._tap(e.target.closest("button")?.dataset.id));
  }
  _wait() {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._disarm(), 5000);
  }
  _disarm() { this._armed = null; this._draw(); }
  _tap(id) {
    if (!id || this._sent.has(id)) return;
    this._failed = null;
    if (this._armed !== id) { this._armed = id; this._at = performance.now(); this._wait(); this._draw(); return; }
    if (performance.now() - this._at < 400) return;
    clearTimeout(this._timer);
    this._sent.add(id);
    this._disarm();
    Promise.resolve().then(() => this._done(id)).catch(() => {
      this._sent.delete(id);
      this._failed = id;
      this._draw();
    });
  }
"""  # noqa: E501
LISTEN_ONCE = """\
    if (!this.shadowRoot) { this.attachShadow({mode: "open"}); this._listen(); }
"""
FORGET = "this._answer = this._armed = this._failed = null;"
#: How often each of these names stands in the card: its definition and its one use, and for
#: ``_disarm`` the timer and the second tap.
PARCELS_NAMES = {"_done": 2, "_listen": 2, "_wait": 2, "_tap": 2, "_disarm": 3}
#: How often what :data:`TAPS` remembers stands outside it: in :data:`FORGET` and ``_forget``, and
#: where the button is drawn; the moment of the first tap nowhere.
PARCELS_MEMORY = {"_armed": 2, "_sent": 2, "_at": 0}
#: The wall card drawn in another look, and the plan card: each a subclass of it in one file.
LOOK = "cave-neon-card.js"
PLAN_LOOK = "cave-neon-plan-card.js"
#: The one way a card uses ``document``: the fonts beside the card, from the same host. A font that
#: does not load changes nothing.
FONTS = """\
for (const [cut, weight] of [["Medium", "500"], ["SemiBold", "600"], ["Bold", "700"]]) {
  new FontFace("Rajdhani", `url(/local/cave/fonts/rajdhani-${cut}.woff2)`, {weight}).load()
    .then(face => document.fonts.add(face), () => {});   // without it the look keeps the usual font
}
"""
#: The one line with which every card escapes the five signs of HTML. Its table is looked up by a
#: name from outside, which no card may do anywhere else, so this exact line is taken out, once.
ESC = (
    "const esc = s => String(s).replace(/[&<>\"']/g, c => ({"
    '"&": "&amp;", "<": "&lt;", ">": "&gt;", \'"\': "&quot;", "\'": "&#39;"}[c]));'
)
#: The wall card's one table that is looked up where it stands, by a machine's state. A table
#: without a name could be any, so this exact text is taken out, once.
MACHINE_CLASS = '{running: "run", done: "on", stopped: "warn", idle: "off"}[s.state]'
#: What no look may name, in code or in a string: the ways to a service and to the list of what
#: may be switched, what takes a tap or a drag to them or makes one, and what Home Assistant gives
#: the card; and what a look has no use for, by which it could listen or press by itself, write
#: markup, navigate, change its base card for good or act later.
NOT_A_LOOKS = (
    "_may",
    "_call",
    "_go",
    "setConfig",
    "set hass",
    "callService",
    "callWS",
    "dispatchEvent",
    "click",
    "addEventListener",
    "removeEventListener",
    "innerHTML",
    "history",
    "prototype",
    "setTimeout",
    "setInterval",
    "requestAnimationFrame",
    "MutationObserver",
    "ResizeObserver",
    "connectedCallback",
    "disconnectedCallback",
)


@dataclass(frozen=True)
class Look:
    """A card that draws another one: its base card's element, its own, and the names that are the
    base's alone."""

    base: str
    own: str
    of_the_base: tuple[str, ...]


LOOKS = {
    LOOK: Look(
        "cave-wall-card",
        "cave-neon-card",
        # What the wall card does with a tap, a drag or a value on its way to a service.
        (
            *("_click", "_set", "_flush", "_ask", "_later", "_pending", "_yes", "_drag"),
            *("_endDrag", "_send", "_full", "_size"),
        ),
    ),
    PLAN_LOOK: Look(
        "cave-plan-card",
        "cave-neon-plan-card",
        # The listeners and their long press, the details dialog, the whole-screen rule and the
        # window with "Emptied".
        (
            *("_listen", "_more", "hass", "_hold", "_held", "_down", "_up", "_full", "_size"),
            *("_tm", "_machineTap", "_ended", "_asked", "_askedAt", "_shut", "_answer"),
            *("_says", "_early"),
        ),
    ),
}

# In the code: names that reach outside the card, the page or the list below.
FORBIDDEN_CODE = (
    r"\beval\b",
    r"\bFunction\b",
    r"\bimport\b",
    r"\bfetch\b",
    r"\bXMLHttpRequest\b",
    r"\bWebSocket\b",
    r"\bEventSource\b",
    r"\bsendBeacon\b",
    r"\bWorker\b",
    r"\bSharedWorker\b",
    r"\bimportScripts\b",
    r"\bcookie\b",
    r"\blocalStorage\b",
    r"\bsessionStorage\b",
    r"\bindexedDB\b",
    r"\bcaches\b",
    r"\bpostMessage\b",
    r"\bnavigator\b",
    r"\bJSON\b",
    r"\bglobalThis\b",
    r"\bdocument\b",
    r"\bFontFace\b",
    r"\b(window|self)\s*\[",
    r"\bwindow\s*\.\s*open\b",
    r"\blocation\s*\.\s*(assign|replace|reload|href)\b",
    r"\blocation\s*=[^=]",
    r"\binsertAdjacentHTML\b",
    r"\bouterHTML\b",
    r"\bsrcdoc\b",
    r"\.\s*src\b",
    r"\.\s*href\b",
    r"\bImage\b",
    r"\bcreateElement\b",
    r"\bloadCardHelpers\b",
    r"\bconstructor\b",
    r"__proto__",
    r"\bsetHTML",
    r"\bconnection\b",
    r"\bsendMessage",
    r"\bsubscribe",
    r"\bcallApi\b",
    r"\bfetchWithAuth\b",
    r"(?<![\w$])open\b",
    r"\b(Audio|RTCPeerConnection|cookieStore|srcset)\b",
    r"\bauth\b",
    # Ways to another object, or to a member by a name that is not written out.
    r"\bReflect\b",
    r"\bProxy\b",
    r"\bObject\b",
    r"(?<![.\w])(self|top|parent|frames|with)\b",
    r"\b(ownerDocument|defaultView|getRootNode|composedPath|contentWindow|contentDocument)\b",
    r"\.\s*(view|hass)\b",
    r"\\",
    # Further ways to markup, or to a handler written into an element.
    r"\.\s*on[a-z]+\s*[-+*|&?]*=(?!=)",
    r"\b(createContextualFragment|createRange|DOMParser|parseFromString|writeln?)\b",
    r"\b(setAttributeNS|setAttributeNode|createAttribute|toggleAttribute|setNamedItem)\b",
)
# Each use of these names in the code has to be one of the forms beside it.
ONLY_AS = {
    "window": r"(?<![.\w])window\.(addEventListener|removeEventListener|dispatchEvent)\(",
    "history": r"(?<![.\w])history\.pushState\(",
    "location": r"(?<![.\w])location\.search\b",
    "customElements": r'(?<![.\w])customElements\.(get|define)\("cave-(wall|plan|month)-card"',
    "CustomEvent": r'new CustomEvent\("(hass-more-info|hass-notification|location-changed)",',
    "_call": r"(\.|\n\s*)_call\(",
    "_h": r"(!this\._h\b(?!\s*[.\[?(])|this\._h\.(states\[|callWS\(|callService\()"
    r"|this\._h\?\.locale\b|if \(this\._h\)|&& this\._h \? |this\._h = h;)",
    "_may": r"(this\._may\[`[^`]*`\]\?\.includes\(|this\._may = (may;|\{\s*\"[^\"]*\": may\};))",
    "innerHTML": r"(this\.shadowRoot\.innerHTML = |\bel\.innerHTML = html;)",
}
#: The TV card's forms, in place of the ones above where it has less.
TV_ONLY_AS = ONLY_AS | {
    "_h": r"(this\._h\.(states\[|callService\()|this\._h\?\.locale\b"
    r"|&& this\._h \? |this\._h = h;)",
    "window": r"(?!)",
    "history": r"(?!)",
    "location": r"(?!)",
    "customElements": r'(?<![.\w])customElements\.(get|define)\("cave-tv-card"',
    "CustomEvent": r'new CustomEvent\("hass-notification",',
}
#: The parcels' card's forms: no navigation, and its own events and elements alone.
PARCELS_ONLY_AS = ONLY_AS | {
    "_h": r"(!this\._h\b(?!\s*[.\[?(])|this\._h\.(states\[|callService\()"
    r"|this\._h\?\.locale\b|this\._h = h;)",
    "window": r"(?!)",
    "history": r"(?!)",
    "location": r"(?!)",
    "customElements": r'(?<![.\w])customElements\.(get|define)\("cave-parcels-card"',
    "CustomEvent": r'new CustomEvent\("card-visibility-changed",',
}
#: The wall card's one form of its own: it hands ``hass`` and its configuration to the TV card.
WALL_OWN_AS = {"_h": ONLY_AS["_h"] + r'|this\.\$\("cave-tv-card"\)\?\.show\(this\._h, this\._c\)'}
#: The plan card's table: its lamps and switches, the TV's two buttons, and "Emptied" of its
#: machines, in one written form.
PLAN_OWN_AS = {
    "_may": ONLY_AS["_may"]
    + r'|this\._may = \{"homeassistant\.toggle": may, "input_button\.press": press, '
    r'"button\.press": empty\};'
}


def _look_only_as(look: Look) -> dict[str, str]:
    """A look's one form of its own: it waits for its base card and defines itself."""
    return {
        "customElements": r"customElements\."
        rf'(whenDefined\("{look.base}"\)|get\("({look.base}|{look.own})"\)|define\("{look.own}",)'
    }


# Computed member access, `base[index]`: a number, or one of these (the whole chain of names before
# the bracket, `?.` read as `.`, and the index as the code has it, strings blanked). A chain that
# goes on from anything but a name (`f().x`, `a[0].x`) starts with a dot and matches none. `[key]`
# is named by the whole table before it (:data:`TABLES`), never by a bracket alone.
INDEXED: dict[str, frozenset[tuple[str, str]]] = {
    TV: frozenset(
        {
            ("this._may", "`${domain} ${service}`"),
            ("a", "0"),
            ("this._h.states", "e"),
        }
    ),
    PLAN_LOOK: frozenset({("PLAN_WORDS", "this._lang"), ("PLAN_WORDS[this._lang]", "key")}),
    LOOK: frozenset(
        {
            ("WORDS", "this._lang"),
            ("WORDS[this._lang]", "key"),
            ("this._hist", "id"),
            ("d", "2 * i"),
            ("d", "2 * i + 1"),
            ("this._c.rooms", "this._sel"),
        }
    ),
    "cave-wall-card.js": frozenset(
        {
            ("ALERTS", "a.kind"),
            ("TEXT", "this._lang"),
            ("WEATHER", "w.state"),
            ("TEXT[this._lang]", "key"),
            ("this._hist", "id"),
            ("this._may", "`${domain} ${service}`"),
            ("cnt", "k"),
            ("TEXT.en", "key"),
            ("end_", "k"),
            ("may", "key"),
            ("res", "id"),
            ("this._c.rooms", "this._sel"),
            ("spans", "i"),
            ("this._h.states", "e"),
            ("sum", "k"),
        }
    ),
    MONTH_CARD: frozenset(
        {
            ("TEXT", "this._lang"),
            ("TEXT[this._lang]", "key"),
            ("TEXT.en", "key"),
            ("this._data", "part"),
            ("this._first", "part"),
            ("fig", "this._compare"),
            ("count", "this._compare"),
            ("ranges", "this._compare"),
            ("levels.low", "side"),
            ("levels.high", "side"),
        }
    ),
    PARCELS_CARD: frozenset(
        {
            ("TEXT", "this._lang"),
            ("TEXT[this._lang]", "key"),
            ("TEXT.en", "key"),
            ("this._h.states", "ENTITY"),
        }
    ),
    "cave-plan-card.js": frozenset(
        {
            ("TEXT", "this._lang"),
            ("WEATHER", "w.state"),
            ("TEXT[this._lang]", "key"),
            ("this._may", "`${domain} ${service}`"),
            ("this._sig", "key"),
            ("TEXT.en", "key"),
            ("s.polygon", "i"),
            ("s.polygon", "j"),
            ("this._h.states", "e"),
        }
    ),
}
#: The cards' tables of words. Each is declared once, at the start of a line, and otherwise only
#: read as a word, after ``return`` or ``??``: a name of this kind declared anew, or a language
#: of it written to, could hold any object.
TABLES = ("TEXT", "WORDS", "PLAN_WORDS")
# In strings and templates: no address, no resource, no markup that runs or loads.
FORBIDDEN_TEXT = (
    r"\bhttps?:",
    r"\bwss?:",
    r"\bdata:",
    r"\bjavascript:",
    r"(?<![:\w])//[\w-]+\.",
    r"@import",
    r"@font-face",
    r"url\((?!#)",
    r"<\s*(script|iframe|img|a|link|object|embed|form|meta|base)\b",
    r"[\s/]on[a-z]+\s*=",
    r"<\s*(video|audio|source|image)\b",
    r"\btype\s*=\s*[\"']?image\b",
    r"\bsrcset\b",
)
# Each card's services, all through its one `_call` (the month card's through `_ask`).
SERVICES: dict[str, frozenset[str]] = {
    LOOK: frozenset(),
    TV: frozenset(
        {
            "media_player.volume_down",
            "media_player.media_play",
            "media_player.media_pause",
            "media_player.volume_up",
            "input_button.press",
        }
    ),
    MONTH_CARD: frozenset({"cave_heating.month", "cave_costs.month", "cave_laundry.month"}),
    PLAN_LOOK: frozenset(),
    PARCELS_CARD: frozenset({"cave_parcels.details", "cave_parcels.done"}),
    "cave-wall-card.js": frozenset(
        {
            "climate.set_temperature",
            "climate.set_preset_mode",
            "button.press",
            "homeassistant.toggle",
            "select.select_option",
            "input_button.press",
            "switch.turn_on",
            "switch.turn_off",
        }
    ),
    # The TV on the plan only through its two buttons (concept section 23, F16); `button.press` is
    # a machine's "Emptied" (section 17.3, L4), which switches nothing.
    "cave-plan-card.js": frozenset({"homeassistant.toggle", "input_button.press", "button.press"}),
}
WEBSOCKET_CALLS: dict[str, tuple[str, ...]] = {
    TV: (),
    MONTH_CARD: (),
    PARCELS_CARD: (),
    "cave-wall-card.js": ("history/history_during_period",),
    "cave-plan-card.js": (),
}
ATTRIBUTES_SET = frozenset({"opacity", "d", "transform", "aria-label", "aria-pressed"})


@dataclass(frozen=True)
class Source:
    """The code with everything but code blanked (same lines), and the strings with their lines."""

    code: str
    strings: tuple[tuple[int, str], ...]


def split(text: str) -> Source:
    """``text`` in its code and its strings. Blanks keep every line where it was."""
    code: list[str] = []
    strings: list[tuple[int, str]] = []
    # One entry per open template literal: the depth of braces inside its current ``${``.
    templates: list[int] = []
    line, i, end = 1, 0, len(text)
    last = ""  # the last character of code that is not a space: decides what a `/` is

    def blank(piece: str) -> None:
        nonlocal line
        code.append("".join(c if c == "\n" else " " for c in piece))
        line += piece.count("\n")

    def template(start: int) -> int:
        """Blank the text of a template from ``start`` to its end or its next ``${``."""
        nonlocal last
        j = start
        while j < end and text[j] != "`" and not text.startswith("${", j):
            j += 2 if text[j] == "\\" else 1
        strings.append((line, text[start:j]))
        blank(text[start:j])
        if text.startswith("${", j):
            templates.append(0)
            code.append("${")
            last = "{"
            return j + 2
        code.append("`")
        last = "`"
        return j + 1

    while i < end:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = end if j < 0 else j
            blank(text[i:j])
            i = j
        elif text.startswith("/*", i):
            j = text.index("*/", i + 2) + 2
            blank(text[i:j])
            i = j
        elif c in "\"'":
            j = i + 1
            while text[j] != c:
                j += 2 if text[j] == "\\" else 1
            strings.append((line, text[i + 1 : j]))
            code.append(c)
            blank(text[i + 1 : j])
            code.append(c)
            i, last = j + 1, c
        elif c == "`":
            code.append("`")
            i = template(i + 1)
        elif c == "}" and templates and templates[-1] == 0:
            templates.pop()
            code.append("}")
            i = template(i + 1)
        elif c == "/" and (
            last in "(,=:[!&|?{};+-*%<>~^" or re.search(r"\breturn\s*$", "".join(code[-12:]))
        ):
            j, in_class = i + 1, False
            while text[j] != "/" or in_class:
                if text[j] == "\\":
                    j += 1
                elif text[j] == "[":
                    in_class = True
                elif text[j] == "]":
                    in_class = False
                j += 1
            code.append("/")
            blank(text[i + 1 : j])
            code.append("/")
            i, last = j + 1, ")"
        else:
            if templates and c in "{}":
                templates[-1] += 1 if c == "{" else -1
            code.append(c)
            line += c == "\n"
            if not c.isspace():
                last = c
            i += 1
    return Source("".join(code), tuple(strings))


def _closing(code: str, opening: int) -> int:
    """The position of the bracket that closes the one at ``opening``."""
    depth = 0
    for position in range(opening, len(code)):
        depth += {"[": 1, "]": -1}.get(code[position], 0)
        if depth == 0:
            return position
    return len(code)


def _computed(name: str, code: str) -> list[tuple[int, str]]:
    """Every member named by an expression that is not allowed, with its position."""
    found: list[tuple[int, str]] = []
    for match in re.finditer(r"\[", code):
        opening = match.start()
        closing = _closing(code, opening)
        before = code[:opening].rstrip().removesuffix("?.").rstrip()
        before = re.sub(r"(?<=[\w$)\]}])\s*\??\.\s*(?=[\w$])", ".", before)
        base = re.search(
            rf"(?<![.\w$])(?:(?:{'|'.join(TABLES)})(?:\[this\._lang\]|\.en))$"
            r"|((?<![\w$])(?:[\w$]+\.)*[\w$]+|[\)\]\}\"'`/])$",
            before,
        )
        if base is None or base.group() in ("const", "let", "of", "return", "in"):
            # An array, or a pattern; as a key of an object it would be a computed name.
            if before.endswith(("{", ",")) and code[closing + 1 :].lstrip().startswith(":"):
                found.append((opening, "a computed key"))
            continue
        index = code[opening + 1 : closing]
        chain = base.group()
        # The end of a longer chain is not the name it looks like; `...name` only spreads it.
        if re.search(r"(?<!\.\.)[.#]$", before[: base.start()]):
            chain = f".{chain}"
        if not re.fullmatch(r"\s*\d+\s*", index) and (chain, index) not in INDEXED[name]:
            found.append((opening, f"the computed member `{chain}[...]`"))
    return found


def _tables(name: str, code: str) -> list[tuple[int, str]]:
    """Every use of a table's name that is not one of its forms, with its position."""
    found: list[tuple[int, str]] = []
    for table in TABLES:
        form = (
            rf"(?m)^const {table} = \{{"
            rf"|(?:return|\?\?) {table}(?:\[this\._lang\]|\.en)\[key\](?!\s*=(?!=))"
        )
        allowed = {m.start() + m.group().find(table) for m in re.finditer(form, code)}
        declared = 0
        for m in re.finditer(rf"(?<![\w$]){table}(?![\w$])", code):
            declared += code[: m.start()].endswith("const ")
            if m.start() not in allowed or declared > 1:
                found.append((m.start(), f"this use of `{table}`"))
    return found


def _may_table(name: str, code: str) -> list[tuple[int, str]]:
    """Where `may[key]` is allowed, `may` is the one object literal declared as ``const may``, and
    the name is used in the wall card's three forms only: another could put another object there,
    or write an entry."""
    if ("may", "key") not in INDEXED[name]:
        return []
    found: list[tuple[int, str]] = []
    declared = 0
    form = r"const may = \{|may\[key\]\.push\(entity\);|this\._may = may;"
    # `this._may = may` holds the name twice: the last one is the variable.
    allowed = {m.start() + m.group().rfind("may") for m in re.finditer(form, code)}
    for m in re.finditer(r"(?<![.\w$])may(?![\w$])|(?<=\.\.\.)may(?![\w$])", code):
        declared += code.startswith("may = {", m.start()) and code[: m.start()].endswith("const ")
        if m.start() not in allowed or declared > 1:
            found.append((m.start(), "this use of `may`"))
    return found


def _body(code: str, after: int) -> str:
    """What is between the brace that ends before ``after`` and the one that closes it."""
    end, depth = after, 1
    while depth and end < len(code):
        depth += {"{": 1, "}": -1}.get(code[end], 0)
        end += 1
    return code[after:end]


def _uses(word: str) -> str:
    """The name itself, not a property of that name; `...word` spreads it and is a use."""
    return rf"(?:(?<![.\w$])|(?<=\.\.\.)){word}\b"


def _handed(name: str, source: Source) -> list[str]:
    """The TV card gets ``hass`` by ``show(h, c)``: there it may only be kept as ``this._h``,
    as a statement of its own; what is read is read from ``this._h``, whose forms are fixed."""
    shows = list(re.finditer(r"\bshow\(h, c\) \{", source.code))
    # A second one, of any form, would replace the one that is read here.
    named = len(re.findall(r"(?<![\w$])show(?![\w$])", source.code))
    named += sum(string.strip() == "show" for _, string in source.strings)
    if len(shows) != 1 or named != 1:
        return [f"{name}: `show(h, c)` must be there once, by that signature"]
    body = "{" + _body(source.code, shows[0].end())
    left = re.sub(r"(?<=[{;])(\s*)this\._h = h;", r"\1", body)
    if re.search(f"{_uses('h')}|{_uses('arguments')}", left):
        return [f"{name}: `show` may only keep `hass` as `this._h`"]
    return []


def _general(name: str, text: str, source: Source) -> list[str]:
    """The rules every card is held to."""
    found: list[str] = []

    def at(position: int) -> str:
        return f"{name}:{source.code.count(chr(10), 0, position) + 1}"

    for pattern in FORBIDDEN_CODE:
        found += [
            f"{at(m.start())}: `{m.group()}` is not allowed"
            for m in re.finditer(pattern, source.code)
        ]
    for line, string in source.strings:
        for pattern in FORBIDDEN_TEXT:
            if match := re.search(pattern, string, re.IGNORECASE):
                found.append(f"{name}:{line}: `{match.group().strip()}` in a string is not allowed")

    for position, what in [
        *_computed(name, source.code),
        *_tables(name, source.code),
        *_may_table(name, source.code),
    ]:
        found.append(f"{at(position)}: {what} is not allowed")
    if name == TV:
        forms = TV_ONLY_AS
    elif name == PARCELS_CARD:
        forms = PARCELS_ONLY_AS
    elif name in LOOKS:
        forms = ONLY_AS | _look_only_as(LOOKS[name])
    else:
        own = {"cave-wall-card.js": WALL_OWN_AS, "cave-plan-card.js": PLAN_OWN_AS}
        forms = ONLY_AS | own.get(name, {})
    for word, form in forms.items():
        # The form is read with its strings (the source as written has the same positions).
        allowed = [m.span() for m in re.finditer(form, text)]
        # The text table has a key `window`; a key of another name renames while unpacking.
        keys = {m.start(1) for m in re.finditer(r"[{,]\s*(window)\s*:", source.code)}
        for m in re.finditer(rf"(?<![\w$]){word}\b", source.code):
            if m.start() in keys:
                continue
            if not any(start <= m.start() and m.end() <= end for start, end in allowed):
                found.append(f"{at(m.start())}: this use of `{word}` is not allowed")
    for match in re.finditer(r"\bset hass\(h\) \{", source.code):
        setter = _body(source.code, match.end()).replace("this._h = h;", "")
        if re.search(_uses("h"), setter):
            found.append(f"{at(match.start())}: `hass` may only be kept as `this._h`")
    if name == TV:
        found += _handed(name, source)
    for match in re.finditer(r"\bset(Timeout|Interval)\(\s*[\"'`]", source.code):
        found.append(f"{at(match.start())}: a timer with code in a string is not allowed")
    for match in re.finditer(r"\bsetAttribute\b", source.code):
        written = re.match(r'setAttribute\(\s*"([^"\\]*)"\s*,', text[match.start() :])
        if written is None:
            found.append(f"{at(match.start())}: `setAttribute` needs a written-out name")
        elif written.group(1) not in ATTRIBUTES_SET:
            found.append(f"{at(match.start())}: setting `{written.group(1)}` is not allowed")

    return found


# What a look may not write at all, in its code with the strings blanked.
NOT_IN_LOOK = (
    (
        r"(?:^|[{};])\s*(?:(?:static|async|get|set)\s+|\*)?\[[^\]\n]*\]\s*\(",
        "a method with a computed name",
    ),
    (
        r"(?:^|[{};,])\s*(?:(?:static|async|get|set)\s+|\*)?[\"'][^\"'\n]*[\"']\s*\(",
        "a method with a quoted name",
    ),
    (r"(?<![.\w$])(?:get|set)\s+(?=[\w$\"'\[#])", "an accessor"),
    (
        r"\bthis\s*\.\s*[\w$]+"
        r"(?:\s*\??\.\s*[\w$]+|\[[^\]\n]*\])*\s*(?:(?:[-+*/%|&^?]|\*\*|<<|>>>?)?=(?!=)|\+\+|--)",
        "setting a property of the card",
    ),
)


def _look(name: str, text: str) -> list[str]:
    """A neon card: every card's rules, with the fonts' registration allowed once in the wall's,
    and nothing that is its base card's in the code or in a string."""
    if name == LOOK:
        text = text.replace(FONTS, "\n" * FONTS.count("\n"), 1)
    source = split(text)
    found = _general(name, text, source)
    for pattern, what in NOT_IN_LOOK:
        for match in re.finditer(pattern, source.code, re.MULTILINE):
            number = source.code.count("\n", 0, match.end()) + 1
            found.append(f"{name}:{number}: {what} is not allowed")
    # A backslash in a string could spell any of the names below.
    found += [
        f"{name}:{number}: a backslash in a string is not allowed"
        for number, string in source.strings
        if "\\" in string
    ]
    code = source.code.split("\n")
    for number, line in enumerate(code, 1):
        written = " ".join([line, *(string for at, string in source.strings if at == number)])
        for word in (*NOT_A_LOOKS, *LOOKS[name].of_the_base):
            if re.search(rf"(?<![\w$-]){re.escape(word)}(?![\w$-])", written):
                found.append(f"{name}:{number}: `{word}` is not the look's to use")
    return found


def _navigation_and_markup(name: str, text: str, source: Source) -> list[str]:
    """One way to another page, behind the check of the path, and the card's own markup."""
    found: list[str] = []
    lines = text.splitlines()

    def literal(position: int) -> str:
        return lines[source.code.count("\n", 0, position)]

    # Navigation: one `pushState`, in `_go`, behind the check of the path.
    pushes = [literal(m.start()) for m in re.finditer(r"\bhistory\s*\.", source.code)]
    if len(pushes) != 1 or "history.pushState(" not in pushes[0]:
        found.append(f"{name}: `history` may be used once, by `_go`'s `pushState`")
    if not re.search(r"_go\(path\) \{[^\n]*\n\s*if \(!PATH\.test\(path\)\) return;", source.code):
        found.append(f"{name}: `_go` must check the path first")
    # Markup: only the card's own two places set it (ONLY_AS), once each.
    markup = len(re.findall(r"\binnerHTML\b", source.code))
    if markup > 2:
        found.append(f"{name}: `innerHTML` occurs {markup} times; only `_build` and `_put` may")
    return found


def _written(text: str, source: Source, form: str) -> bool:
    """Whether ``form`` stands in the card once, and as code: not in a comment or a string."""
    at = text.find(form)
    return text.count(form) == 1 and source.code[at : at + len(form)] == split(form).code


def _month(name: str, text: str) -> list[str]:
    """The month card: every card's rules, and its one way to the three services."""
    source = split(text)
    found = _general(name, text, source)
    if len(re.findall(r"\bcallService\b", source.code)) != 1:
        found.append(f"{name}: `callService` occurs more than once, or not at all; only `_ask` may")
    if not _written(text, source, ASK) or len(re.findall(r"(?m)^\s*_ask\(", source.code)) != 1:
        found.append(f"{name}: `_ask` must be the one form that asks for the month")
    if re.search(r"(?<![\w$])_ask\s*=", source.code):
        found.append(f"{name}: `_ask` may not be replaced")
    uses = len(re.findall(r"\bPARTS\b", source.code))
    allowed = sum(text.count(form) for form in (ASKED, "PARTS.includes(domain)", "PARTS.filter("))
    if text.count(ASKED) != 1 or uses != allowed:
        found.append(f"{name}: PARTS is the three services, written once and only read")
    if re.search(r"\bcallWS\b", source.code):
        found.append(f"{name}: no websocket call")
    if r"const PATH = /^\/cave-heating(\/[a-z0-9_-]+)*$/" not in text:
        found.append(f"{name}: PATH must allow only the heating dashboard's own pages")
    return found + _navigation_and_markup(name, text, source)


PARCELS_NEVER = (
    (r"\bconsole\b", "no `console`"),
    (r"\bsetInterval\b", "no `setInterval`"),
    (r"\bsetTimeout\b", "no `setTimeout`"),
    (
        r"""\btitle\s*=(?!=)|Attribute\w*\([^)\n]*["'`]title["'`]|\[["'`]title["'`]\]""",
        "no `title`",
    ),
)


def _parcels(name: str, text: str) -> list[str]:
    """The parcels' card: every card's rules, its one way to each of its two actions, and its one
    way to take a tap."""
    source = split(text)
    found = _general(name, text, source)
    if len(re.findall(r"\bcallService\b", source.code)) != 2:
        found.append(f"{name}: `callService` must be there twice, in `_ask` and `_done` alone")
    for method, form, what in (
        ("_ask", ASK_DETAILS, "asks for the details"),
        ("_done", ASK_DONE, "takes a parcel off the list"),
        ("_listen", TAPS, "takes a tap"),
        ("_wait", TAPS, "lets a tap expire"),
        ("_disarm", TAPS, "forgets the first tap"),
        ("_tap", TAPS, "asks for a second tap"),
    ):
        if (
            not _written(text, source, form)
            or len(re.findall(rf"(?m)^\s*{method}\(", source.code)) != 1
        ):
            found.append(f"{name}: `{method}` must be the one form that {what}")
        if re.search(rf"(?<![\w$]){method}\s*=", source.code):
            found.append(f"{name}: `{method}` may not be replaced")
    for method, times in PARCELS_NAMES.items():
        if len(re.findall(rf"\b{method}\b", source.code)) != times:
            found.append(f"{name}: `{method}` must be there {times} times, no more and no less")
    if not _written(text, source, LISTEN_ONCE):
        found.append(f"{name}: `_listen` is called once in the card's life, in its written form")
    # What could stand in for one of these methods, or take a tap, without its name in the code.
    for number, string in source.strings:
        for word in (*PARCELS_NAMES, *PARCELS_MEMORY):
            if re.search(rf"(?<![\w$]){word}(?![\w$])", string):
                found.append(f"{name}:{number}: `{word}` in a string is not allowed")
    if re.search(r"__define\w+__|\bdispatchEvent\b(?!\(new CustomEvent\()", source.code):
        found.append(f"{name}: no `__define…__` and no event but the card's own")
    for pattern, what in NOT_IN_LOOK[:2]:
        if re.search(pattern, source.code, re.MULTILINE):
            found.append(f"{name}: {what} is not allowed")
    if re.search(r"(?<![.\w$])(?:get|set)\s+(?!hass\(h\)|_lang\(\))(?=[\w$\"'\[#])", source.code):
        found.append(f"{name}: no accessor but `hass` and `_lang`")
    # Outside how it takes a tap: the same lines, without it.
    rest = text.replace(TAPS, "\n" * TAPS.count("\n"), 1)
    outside = split(rest).code
    if not _written(text, source, FORGET) or any(
        len(re.findall(rf"\b{word}\b", outside)) != times for word, times in PARCELS_MEMORY.items()
    ):
        found.append(f"{name}: only a tap makes the next one the second")
    if re.search(r"\b(callWS|addEventListener|click)\b", outside):
        found.append(f"{name}: no websocket call, no other listener and no press")
    # What it was told goes to the page's own text alone: not to the console, which the app and
    # the browser keep, not to a ``title``, and not anywhere by a timer of its own.
    for pattern, what in PARCELS_NEVER:
        if re.search(pattern, rest):
            found.append(f"{name}: {what}")
    markup = len(re.findall(r"\binnerHTML\b", source.code))
    if markup > 2:
        found.append(f"{name}: `innerHTML` occurs {markup} times; only `setConfig` and `_put` may")
    return found


def problems(name: str, text: str) -> list[str]:
    """What is wrong with the card file ``name``, each problem with its line."""
    if name not in SERVICES:
        return [f"{name}: not one of the system's cards ({', '.join(sorted(SERVICES))})"]
    found: list[str] = []
    lines_at_most, bytes_at_most = LIMITS.get(name, (MAX_LINES, MAX_BYTES))
    if len(text.splitlines()) > lines_at_most or len(text.encode()) > bytes_at_most:
        found.append(f"{name}: larger than {lines_at_most} lines or {bytes_at_most} bytes")
    text = text.replace(ESC, "", 1)
    if name == "cave-wall-card.js":
        text = text.replace(MACHINE_CLASS, "machineClass", 1)  # a name: what follows it counts
    if name in LOOKS:
        return found + _look(name, text)
    if name == MONTH_CARD:
        return found + _month(name, text)
    if name == PARCELS_CARD:
        return found + _parcels(name, text)
    source = split(text)
    found += _general(name, text, source)

    def at(position: int) -> str:
        return f"{name}:{source.code.count(chr(10), 0, position) + 1}"

    lines = text.splitlines()

    def literal(position: int) -> str:
        """The source line of a position in the code, with its strings as written."""
        return lines[source.code.count("\n", 0, position)]

    # Services: one `callService`, inside `_call`, and `_call` with two literal names.
    services = list(re.finditer(r"\bcallService\b", source.code))
    if len(services) != 1:
        found.append(f"{name}: `callService` occurs {len(services)} times; only `_call` may")
    seen: set[str] = set()
    for match in re.finditer(r"\b_call\(", source.code):
        written = literal(match.start())
        if re.match(r"\s*_call\(domain, service, data\) \{", written):
            continue
        calls = len(re.findall(r"\b_call\(", written))
        literal_names = re.findall(r'\b_call\("([a-z_]+)", "([a-z_]+)",', written)
        if len(literal_names) != calls:
            found.append(f"{at(match.start())}: `_call` needs two literal names")
        seen |= {f"{domain}.{service}" for domain, service in literal_names}
    for service in sorted(seen - SERVICES[name]):
        found.append(f"{name}: the service {service} is not allowed")
    for service in sorted(SERVICES[name] - seen):
        found.append(f"{name}: the service {service} is listed and not used")
    # The services `_may` lets through are those, and no other.
    listed = set()
    assigned = [m.start() for m in re.finditer(r"this\._may = ", source.code)]
    setter, method = "setConfig", r"\bsetConfig\(c\) \{.*?\bgetCardSize\("
    if name == TV:
        setter, method = "show", r"\bshow\(h, c\) \{.*?\bthis\._put\("
    inside = re.search(method, source.code, re.DOTALL)
    if len(assigned) != 1 or inside is None or not inside.start() < assigned[0] < inside.end():
        found.append(f"{name}: `_may` is set once, by `{setter}`")
    guard = (
        r"_call\(domain, service, data\) \{\n\s*if \(!this\._may\[`\$\{domain\}\.\$\{service\}`\]"
        r"\?\.includes\(data\.entity_id\)\) return "
    )
    if not re.search(guard, text):
        found.append(f"{name}: `_call` must check `_may` first")
    for match in re.finditer(r"this\._may = |const may = \{", source.code):
        listed |= set(re.findall(r'"([a-z_]+\.[a-z_]+)":', literal(match.start())))
    if listed != set(SERVICES[name]):
        found.append(f"{name}: `_may` lists {sorted(listed)}, not {sorted(SERVICES[name])}")
    # The websocket.
    calls = [literal(m.start()) for m in re.finditer(r"\bcallWS\(", source.code)]
    found += [
        f"{at(match.start())}: `callWS` may only be called"
        for match in re.finditer(r"\bcallWS\b(?!\()", source.code)
    ]
    types = tuple(t for c in calls for t in re.findall(r'type: "([^"]+)"', c))
    if len(calls) != len(WEBSOCKET_CALLS[name]) or types != WEBSOCKET_CALLS[name]:
        found.append(f"{name}: the websocket calls are {types}, not {WEBSOCKET_CALLS[name]}")
    if name == TV:
        return found
    if (
        r"const ENTITY = /^[a-z_]+\.[a-z0-9_]+$/, "
        r"PATH = /^(\/cave-heating(\/[a-z0-9_-]+)*|\/cave-neon\/(neon|plan))$/" not in text
    ):
        found.append(
            f"{name}: PATH must allow only the heating dashboard's own pages and the neon two"
        )
    found += _navigation_and_markup(name, text, source)
    return found
