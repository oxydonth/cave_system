"""The allow-list of the system's own cards (work package 70, concept section 10), as a static
check of ``homeassistant/www``: what a card's JavaScript may not contain, and the few things of
Home Assistant it may use. The code runs in the owner's browser with his session, so a change that
widens this list is a change of the contract.

It reads the source in three parts: the code with comments, strings and regular expressions
blanked (the text of a template literal too, not the code inside ``${...}``), the strings, and the
source as a whole. It is a guard against mistakes and plain additions, not against code written to
hide from it: the review reads the cards.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAX_LINES = 450
MAX_BYTES = 45_000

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
    r"\bglobalThis\b",
    r"\bdocument\b",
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
    r"\bauth\b",
)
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
    r"\son[a-z]+\s*=",
)
# Each card's services, all through its one `_call`.
SERVICES = {
    "cave-wall-card.js": frozenset(
        {
            "climate.set_temperature",
            "climate.set_preset_mode",
            "button.press",
            "homeassistant.toggle",
            "select.select_option",
        }
    ),
    "cave-plan-card.js": frozenset({"homeassistant.toggle"}),
}
WEBSOCKET_CALLS = {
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


def problems(name: str, text: str) -> list[str]:
    """What is wrong with the card file ``name``, each problem with its line."""
    found: list[str] = []
    if name not in SERVICES:
        return [f"{name}: not one of the system's cards ({', '.join(sorted(SERVICES))})"]
    if len(text.splitlines()) > MAX_LINES or len(text.encode()) > MAX_BYTES:
        found.append(f"{name}: larger than {MAX_LINES} lines or {MAX_BYTES} bytes")
    source = split(text)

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
    for match in re.finditer(r"this\._may = |const may = \{", source.code):
        listed |= set(re.findall(r'"([a-z_]+\.[a-z_]+)":', literal(match.start())))
    if listed != set(SERVICES[name]):
        found.append(f"{name}: `_may` lists {sorted(listed)}, not {sorted(SERVICES[name])}")
    # The websocket.
    calls = [literal(m.start()) for m in re.finditer(r"\bcallWS\(", source.code)]
    types = tuple(t for c in calls for t in re.findall(r'type: "([^"]+)"', c))
    if len(calls) != len(WEBSOCKET_CALLS[name]) or types != WEBSOCKET_CALLS[name]:
        found.append(f"{name}: the websocket calls are {types}, not {WEBSOCKET_CALLS[name]}")
    for match in re.finditer(r"\bcall(Service|WS)\s*\[|\[\s*[\"'`]call", source.code):
        found.append(f"{at(match.start())}: a computed call is not allowed")
    # Navigation: one `pushState`, in `_go`, behind the check of the path.
    pushes = [literal(m.start()) for m in re.finditer(r"\bhistory\s*\.", source.code)]
    if len(pushes) != 1 or "history.pushState(" not in pushes[0]:
        found.append(f"{name}: `history` may be used once, by `_go`'s `pushState`")
    if not re.search(r"_go\(path\) \{[^\n]*\n\s*if \(!PATH\.test\(path\)\) return;", source.code):
        found.append(f"{name}: `_go` must check the path first")
    if (
        r"const ENTITY = /^[a-z_]+\.[a-z0-9_]+$/, PATH = /^\/cave-heating(\/[a-z0-9_-]+)*$/"
        not in text
    ):
        found.append(f"{name}: PATH must allow only the heating dashboard's own pages")
    # Markup: only the card's own two places set it.
    markup = len(re.findall(r"\binnerHTML\b", source.code))
    if markup > 2:
        found.append(f"{name}: `innerHTML` occurs {markup} times; only `_build` and `_put` may")
    for match in re.finditer(r"\bsetAttribute\(", source.code):
        for attribute in re.findall(r'setAttribute\("([^"]*)"', literal(match.start())):
            if attribute not in ATTRIBUTES_SET:
                found.append(f"{at(match.start())}: setting `{attribute}` is not allowed")
    return found
