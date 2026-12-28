"""The guard of work package 79 (rule N7): finds a text of the generated dashboards that is not
from the table of ``tools/dashboard_texts.py``, and a state printed on a card without a word.

It is static. The dashboards are made in a language made up for the tests, in which every literal
piece of every text is marked. Each string of the files and each template is then read: whatever is
raw text of a template or a string in an output position has to be marked, and whatever else is
printed has to go through one of the generator's helpers. What may stand beside the texts is
listed here: what the owner's files say, entity IDs, unit symbols, HTML tags and a few names.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import Any

import yaml
from jinja2 import Environment, nodes

from tools import dashboard_texts, features
from tools.render_dashboard import _PUNCTUATION, GARAGE_PROBLEM, markdown_text

LANGUAGE = "xx"
# The signs the mark holds in its middle, where each place has to escape them.
HARD = "'\"\\{%ü"
_MARKED = re.compile(r"⟦[^⟦⟧]*⟧")
# The helpers that print what they are given; ``PRINTED`` those that print it without a word.
PRINTED = ("cave_name", "cave_sentence", "cave_stranger", "cave_escaped")
HELPERS = ("cave_word", "cave_number", "cave_date", *PRINTED)
DATE_STYLES = ("clock", "long", "day_month", "weekday", "duration", "as_is")

# What the sentence helper may print: an attribute that a test knows to be written from a table
# of sentences, in the setting's language. A path is the attribute and, after dots, the keys
# inside it. The costs' are held by ``tests/cave_costs/test_sentences.py``, the garage door's by
# ``tests/cave_garage/test_language_ha.py``. The costs' paths are accepted only from an entity of
# ``cave_costs``, ``messages`` only from the garage door's problem sensor; for ``last_refusal`` the
# name alone is checked.
COSTS_SENTENCES = frozenset(
    {
        "bills.allocators.note",
        "bills.note",
        "caveats",
        "changes.details",
        "changes.lines",
        "how",
        "missing",
        "not_priced",
        "note",
        "parts.source",
    }
)
GARAGE_MESSAGES = "the garage door's messages"
SENTENCES = COSTS_SENTENCES | {GARAGE_MESSAGES, "last_refusal"}
# The attributes that are or can hold a text from outside the owner's files (concept section 6): a
# device's name, and the sentences with one or with an error, the other problem sensors'
# ``messages`` and the attention sensors' ``entries`` (tables, held by the tests of work package
# 73). They go through ``cave_stranger`` and through no other helper, and it takes no other
# attribute. A path that begins with ``?`` is read from a state object (``_outside``).
OF_DEVICE = "a device's name"
ANY_KEY = "an attribute whose key is a variable"
OUTSIDE = frozenset(
    {
        ANY_KEY,
        OF_DEVICE,
        "batteries.name",
        "entries",
        "friendly_name",
        "messages",
        "source",
        "unit_of_measurement",
        "without_type",
    }
)
# The functions of Home Assistant that give such a name.
NAMING = ("area_name", "device_attr", "device_name")
# The attributes a costs' path begins with, and how the entities that hold them are named.
COSTS_ATTRIBUTES = frozenset(path.split(".")[0] for path in COSTS_SENTENCES)
COSTS_ENTITIES = "sensor.cave_costs_"
# The filters that hand on the sentences given to them and add none but their arguments'.
SENTENCE_FILTERS = ("string", "upper", "sort", "selectattr", "join", "replace", "default", "d")

# Names that are written the same in every language: the parcel carriers.
CARRIERS = ("DHL", "Hermes", "DPD", "UPS", "Amazon")
# Names that are written the same in every language: the apps a TV can name (concept section 23).
APPS = ("YouTube", "Netflix", "Prime Video", "Disney+", "Spotify", "Plex", "Kodi", "Twitch")
# The cards whose ``words`` are pairs of ``<language>.<key>`` and a word of the table.
WALL_CARDS = ("custom:cave-wall-card", "custom:cave-neon-card")
# Keys, files, guides and commands the page Extras shows as code (work package 102): the same
# in every language. Only in backticks.
CODE = tuple(sorted((f"`{word}`" for word in features.code_words()), key=len, reverse=True))
# Unit symbols, and the one piece of markup inside a string.
SYMBOLS = ("kWh", "°C", "<br>")
# An entity ID of a domain that a dashboard may name, or an external statistic's ID
# (``cave_costs:<radiator>_units``), also escaped for Markdown.
DOMAINS = (
    "automation",
    "binary_sensor",
    "button",
    "calendar",
    "camera",
    "climate",
    "cover",
    "date",
    "datetime",
    "device_tracker",
    "event",
    "input_boolean",
    "input_button",
    "input_datetime",
    "input_number",
    "input_select",
    "light",
    "media_player",
    "number",
    "person",
    "schedule",
    "script",
    "select",
    "sensor",
    "switch",
    "todo",
    "weather",
    "zone",
)
_ENTITY = re.compile(
    r"\b(?:(?:"
    + "|".join(domain.replace("_", r"\\?_") for domain in DOMAINS)
    + r")\.|cave\\?_costs:)[a-z0-9_\\]+"
)
_TAG = re.compile(
    r"</?(?:ha-alert|table|tr|th|td)"
    r'(?: (?:width|align|colspan|alert-type)="[a-z0-9%]*"| title=" *")*>'
)
_STRFTIME = re.compile(r"%[a-zA-Z]")

# The keys of a card whose value is a word of Home Assistant or of a card, not a text.
TECHNICAL = frozenset(
    {
        "type",
        "controls",
        "apps",
        "action",
        "perform_action",
        "condition",
        "state",
        "state_not",
        "style",
        "chart_type",
        "stat_types",
        "stat_type",
        "period",
        "columns",
        "attribute",
        "state_content",
        "theme_mode",
        "option",
        "kind",
        "initial_view",
        "show",
        "color",
        "id",
        "path",
        # Pairs of an entity and a state, of a camera on the floor plan.
        "when",
        "shown_while",
    }
)
# What the value of the key ``language`` may be: a language's code (the month card's).
LANGUAGE_CODES = frozenset({*dashboard_texts.LANGUAGES, LANGUAGE})


def mark_table(monkeypatch: Any) -> dict[str, str]:
    """Add the made-up language to every entry of the table; the number in each mark by key."""
    numbers: dict[str, str] = {}
    for number, (key, entry) in enumerate(dashboard_texts.TEXTS.items()):
        pieces = re.split(r"(\{[a-z_]+\})", entry["en"])
        marked = "".join(
            piece if index % 2 else f"⟦{number}:{HARD} {piece}⟧" if piece else ""
            for index, piece in enumerate(pieces)
        )
        monkeypatch.setitem(entry, LANGUAGE, marked)
        numbers[key] = f"⟦{number}:"
    return numbers


def _escaped_already(node: nodes.Node) -> bool:
    """Whether ``node`` is one of the uses of ``cave_escaped``: the TV's title or app with every
    punctuation mark escaped in place, the weather service's text (escaped by its reader, U9), and
    the electricity table's name, escaped for HTML."""
    if isinstance(node, nodes.Filter) and node.name == "regex_replace":
        # The template's string as Jinja reads it: one backslash for the two of the source.
        signs = nodes.Const(_PUNCTUATION.replace("\\\\", "\\"))
        return bool(node.args) and node.args[0] == signs
    if isinstance(node, nodes.Filter) and node.name == "e":
        return node.node is not None and _name_of(node.node) == "row[1]"
    return isinstance(node, nodes.Getattr) and _name_of(node) == "w.text"


def _name_of(node: nodes.Node) -> str:
    if isinstance(node, nodes.Name):
        return str(node.name)
    if isinstance(node, nodes.Getattr):
        return f"{_name_of(node.node)}.{node.attr}"
    if isinstance(node, nodes.Getitem) and isinstance(node.arg, nodes.Const):
        return f"{_name_of(node.node)}[{node.arg.value}]"
    return "?"


class Guard:
    """One home's files against the guard."""

    def __init__(self, owner: Iterable[str]) -> None:
        shown = {form for name in owner for form in (name, " ".join(name.split()))}
        shown |= {markdown_text(name) for name in shown}
        self.owner = sorted((name for name in shown if len(name) > 1), key=len, reverse=True)
        self.problems: list[str] = []

    def loose(self, text: str) -> str:
        """What is left of ``text`` without everything that may stand in it: empty of letters,
        or a text past the table."""
        rest = _MARKED.sub(" ", text)
        rest = _TAG.sub(" ", rest)
        for word in CODE:
            rest = rest.replace(word, " ")
        rest = _ENTITY.sub(" ", rest)
        for name in (*self.owner, *APPS, *CARRIERS):
            rest = re.sub(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", " ", rest)
        for symbol in SYMBOLS:
            rest = rest.replace(symbol, " ")
        return rest

    def _check(self, where: str, text: str) -> None:
        rest = self.loose(text)
        if any(char.isalpha() for char in rest):
            self.problems.append(f"{where}: not from the table: {' '.join(rest.split())!r}")

    # --- The files ------------------------------------------------------------------------------

    def file(self, text: str) -> None:
        """One generated dashboard."""
        self._value("", "", yaml.safe_load(text))

    def _value(self, where: str, key: str, value: Any) -> None:
        if isinstance(value, dict):
            for name, item in value.items():
                if name == "content" and value.get("type") == "markdown":
                    self.template(f"{where}.content", item)
                elif name == "words" and value.get("type") in WALL_CARDS:
                    self._words(f"{where}.words", item)
                else:
                    self._value(f"{where}.{name}", str(name), item)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                self._value(f"{where}[{index}]", key, item)
        elif isinstance(value, str):
            if key in TECHNICAL:
                return
            if value.startswith(("mdi:", "/", "custom:")):
                return
            if key == "language" and value in LANGUAGE_CODES:
                return
            self._check(where, value)

    def _words(self, where: str, pairs: list[list[str]]) -> None:
        for key, word in pairs:
            if not key.startswith(f"{LANGUAGE}."):
                self.problems.append(f"{where}: not in the file's language: {key!r}")
            self._check(where, word)

    # --- One template ---------------------------------------------------------------------------

    def template(self, where: str, source: str) -> None:
        # Parsed only, never rendered here, so escaping does not come into it.
        tree = Environment(autoescape=True).parse(source)
        _Template(self, where, tree).check()


class _Template:
    def __init__(self, guard: Guard, where: str, tree: nodes.Template) -> None:
        self.guard = guard
        self.where = where
        self.tree = tree
        self.macros = {macro.name for macro in tree.find_all(nodes.Macro)}
        # The calls whose result ``cave_stranger`` is given.
        self.cleaned = {
            id(argument)
            for call in tree.find_all(nodes.Call)
            if _name(call.node) == "cave_stranger"
            for argument in call.args
        }
        self.assigned: dict[str, list[nodes.Node | None]] = {}
        self._assignments()

    def check(self) -> None:
        helpers = [m for m in self.tree.find_all(nodes.Macro) if m.name in HELPERS]
        # The helpers print what they are given; only the words they hold are read.
        inside = {id(node) for macro in helpers for node in macro.find_all(nodes.Node)}
        own = [name for name in self.macros if name.startswith("cave_") and name not in HELPERS]
        if own:
            self._fail(f"a macro that passes for a helper: {own}")
        for output in self.tree.find_all(nodes.Output):
            if id(output) in inside:
                continue
            for run, node in _runs(output.nodes):
                if node is None:
                    self.guard._check(f"{self.where} raw text", run)
                elif not self._safe(node, set()):
                    self._fail(f"printed without a helper: {_name(node)}")
        for pair in self.tree.find_all(nodes.Pair):
            if not self._safe(pair.value, set()):
                self._fail(f"a word that is not from the table: {_name(pair.value)}")
        for call in self.tree.find_all(nodes.Call):
            self._helper_call(call)
        self._strings(self.tree, inside)

    def _fail(self, message: str) -> None:
        self.guard.problems.append(f"{self.where}: {message}")

    def _helper_call(self, call: nodes.Call) -> None:
        if not (isinstance(call.node, nodes.Name) and call.node.name in HELPERS):
            return
        arguments = list(call.args)
        if call.node.name == "cave_date" and len(arguments) > 1:
            style = arguments.pop()
            if not (isinstance(style, nodes.Const) and style.value in DATE_STYLES):
                self._fail(f"a style of date that is none: {_name(style)}")
        if call.node.name == "cave_escaped" and not (
            len(arguments) == 1 and not call.kwargs and _escaped_already(arguments[0])
        ):
            self._fail(f"cave_escaped of what nobody has escaped: {_name(call)}")
        if call.node.name == "cave_sentence":
            if call.kwargs or call.dyn_args or call.dyn_kwargs:
                self._fail("cave_sentence takes its sentence by position")
            for argument in arguments:
                found = self._attributes(argument, set())
                if not found or not found <= SENTENCES:
                    self._fail(f"a sentence of no table: {_name(argument)} from {sorted(found)}")
        if call.node.name == "cave_stranger":
            if call.kwargs or call.dyn_args or call.dyn_kwargs:
                self._fail("cave_stranger takes its text by position")
            for argument in arguments:
                found = self._attributes(argument, set())
                known = {path for path in found if _outside(path) or path.startswith("?")}
                if found != known:
                    self._fail(f"no text from outside: {_name(argument)} from {sorted(found)}")
        if call.node.name == "cave_name":
            given = [*arguments, *(keyword.value for keyword in call.kwargs)]
            if any(map(_outside, set().union(*(self._attributes(a, set()) for a in given)))):
                self._fail(f"a text from outside in cave_name: {_name(call)}")
        if call.node.name == "cave_word" and id(call) not in self.cleaned:
            # A state without a word is printed as it is; a binary sensor's always has one.
            words = {key.value for key in call.find_all(nodes.Const)}
            if not words >= {"on", "off"} and any(
                map(_outside, self._attributes(arguments[0], set()))
            ):
                self._fail(f"a state from outside in cave_word alone: {_name(call)}")
        for argument in arguments:
            for text in _fixed(argument):
                self.guard._check(f"{self.where} argument of {call.node.name}", text)
            if call.node.name in PRINTED and _reads_state(argument):
                self._fail(f"a state in {call.node.name}, which shows it without a word")

    def _strings(self, node: nodes.Node, skip: set[int]) -> None:
        """A string that reads like words (a space, a capital) is marked wherever it stands: a
        list may carry it into a helper, which would print it."""
        if id(node) in skip:
            return
        if isinstance(node, nodes.Concat | nodes.Add):
            for run, rest in _runs(_flat(node)):
                if rest is None:
                    self._prose(run)
                else:
                    self._strings(rest, skip)
            return
        if isinstance(node, nodes.Output):
            for _run, rest in _runs(node.nodes):
                if rest is not None:
                    self._strings(rest, skip)
            return
        if isinstance(node, nodes.Pair):  # a key of a mapping is the raw word it stands for
            self._strings(node.value, skip)
            return
        if isinstance(node, nodes.Const) and isinstance(node.value, str):
            self._prose(node.value)
        for child in node.iter_child_nodes():
            self._strings(child, skip)

    def _prose(self, text: str) -> None:
        rest = _STRFTIME.sub("", self.guard.loose(text))
        words = rest.strip()
        if words in {"", "T"}:  # the separator of an ISO 8601 time
            return
        if any(char.isalpha() for char in rest) and (
            any(char.isspace() for char in words) or any(char.isupper() for char in rest)
        ):
            self._fail(f"a string that is not from the table: {words!r}")

    def _attributes(self, node: nodes.Node, seen: set[str]) -> set[str]:
        """The attributes whose value ``node`` can give, as paths; ``?`` for what it can give
        that is no attribute. Empty strings and the table's texts add nothing."""
        if isinstance(node, nodes.Const):
            return set()
        if isinstance(node, nodes.Name | nodes.Getattr | nodes.NSRef):
            name = _name(node)
            if name in seen:
                return set()
            if name in self.assigned:
                return set().union(
                    *(
                        {"?"} if value is None else self._attributes(value, seen | {name})
                        for value in self.assigned[name]
                    )
                )
            if isinstance(node, nodes.Getattr):
                return {f"{path}.{node.attr}" for path in self._attributes(node.node, seen)}
            return {"?"}
        if isinstance(node, nodes.Call):
            if _name(node.node) == "state_attr" and not isinstance(node.args[1], nodes.Const):
                return {ANY_KEY}
            if _name(node.node) == "state_attr":
                attribute = str(node.args[1].value)
                if attribute in COSTS_ATTRIBUTES and not self._of_costs(node.args[0], set()):
                    return {f"another entity's {attribute}"}
                if attribute == "messages" and node.args[0] == nodes.Const(GARAGE_PROBLEM):
                    return {GARAGE_MESSAGES}
                return {attribute}
            if _name(node.node) in NAMING:
                return {OF_DEVICE}
            # A line kept in a list, checked where it is made.
            if _name(node.node) in ("cave_sentence", "cave_stranger"):
                return set().union(*(self._attributes(a, seen) for a in node.args))
            if isinstance(node.node, nodes.Getattr) and node.node.attr == "values":
                return self._attributes(node.node.node, seen)
            return {"?"}
        parts: list[nodes.Node]
        if isinstance(node, nodes.Filter):
            if node.node is not None and _as_strings(node):
                return self._attributes(node.node, seen)
            if node.node is None:
                return {"?"}
            given = self._attributes(node.node, seen)
            added = _added_by(node) if node.name in SENTENCE_FILTERS else None
            if added is None:
                # It hands on what it is given, or another key of it, and may add to it.
                key = next((k.value for k in node.kwargs if k.key == "attribute"), None)
                picked = f".{key.value}" if isinstance(key, nodes.Const) else ""
                return {"?", *given, *(path + picked for path in given)}
            parts = [node.node, *added]
        elif isinstance(node, nodes.Getitem):
            # A slice or a position; a name would pick another key.
            if not (
                isinstance(node.arg, nodes.Slice)
                or (isinstance(node.arg, nodes.Const) and isinstance(node.arg.value, int))
            ):
                return {"?"}
            parts = [node.node]
        elif isinstance(node, nodes.CondExpr):
            parts = [node.expr1, *([node.expr2] if node.expr2 is not None else [])]
        elif isinstance(node, nodes.Or | nodes.Concat | nodes.Add):
            parts = _flat(node) if not isinstance(node, nodes.Or) else [node.left, node.right]
        elif isinstance(node, nodes.List | nodes.Tuple):
            parts = list(node.items)
        else:
            return {"?"}
        return set().union(*(self._attributes(part, seen) for part in parts))

    def _of_costs(self, node: nodes.Node, seen: set[str]) -> bool:
        """Whether ``node`` can only name an entity of the costs, by how its text begins."""
        if isinstance(node, nodes.Const):
            return str(node.value).startswith(COSTS_ENTITIES)
        if isinstance(node, nodes.Concat | nodes.Add):
            return self._of_costs(_flat(node)[0], seen)
        name = _name(node) if isinstance(node, nodes.Name | nodes.Getattr) else ""
        values = self.assigned.get(name)
        if not values or name in seen:
            return False
        return all(value is not None and self._of_costs(value, seen | {name}) for value in values)

    # --- What a variable holds ------------------------------------------------------------------

    def _assignments(self) -> None:
        # Not the helpers' own variables: they are no card's.
        helpers = [m for m in self.tree.find_all(nodes.Macro) if m.name in HELPERS]
        inside = {id(node) for macro in helpers for node in macro.find_all(nodes.Node)}
        for assign in self.tree.find_all(nodes.Assign):
            if id(assign) in inside:
                continue
            target, value = assign.target, assign.node
            if isinstance(value, nodes.Call) and _name(value.node) == "namespace":
                for keyword in value.kwargs:
                    self._assign(f"{_name(target)}.{keyword.key}", keyword.value)
            elif isinstance(target, nodes.Tuple):
                for item in target.items:
                    self._assign(_name(item), None)
            else:
                self._assign(_name(target), value)
        for loop in self.tree.find_all(nodes.For):
            if isinstance(loop.target, nodes.Tuple):
                for item in loop.target.items:
                    self._assign(_name(item), None)
            else:
                self._assign(_name(loop.target), loop.iter)

    def _assign(self, name: str, value: nodes.Node | None) -> None:
        self.assigned.setdefault(name, []).append(value)

    def _safe(self, node: nodes.Node, seen: set[str]) -> bool:
        """Whether whatever ``node`` gives is a text of the table or comes from a helper."""
        if isinstance(node, nodes.Const):
            return not isinstance(node.value, str) or not any(
                char.isalpha() for char in self.guard.loose(node.value)
            )
        if isinstance(node, nodes.Concat | nodes.Add):
            return all(
                not any(char.isalpha() for char in self.guard.loose(run))
                if rest is None
                else self._safe(rest, seen)
                for run, rest in _runs(_flat(node))
            )
        if isinstance(node, nodes.CondExpr):
            return self._safe(node.expr1, seen) and (
                node.expr2 is None or self._safe(node.expr2, seen)
            )
        if isinstance(node, nodes.Call):
            return isinstance(node.node, nodes.Name) and node.node.name in {*HELPERS, *self.macros}
        if isinstance(node, nodes.Filter):
            if node.name == "join":
                return all(self._safe(part, seen) for part in [node.node, *node.args])
            # Trimming the white space takes text away, never adds any.
            trims = node.name == "trim" and not node.args and not node.kwargs
            return (trims or node.name in {"e", "escape"}) and self._safe(node.node, seen)
        if isinstance(node, nodes.List | nodes.Tuple):
            return all(self._safe(item, seen) for item in node.items)
        if isinstance(node, nodes.Name | nodes.Getattr):
            name = _name(node)
            if name in seen:
                return True
            values = self.assigned.get(name)
            return bool(values) and all(
                value is not None and self._safe(value, seen | {name}) for value in values or []
            )
        return False


def _outside(path: str) -> bool:
    """Whether ``path`` can be a text from outside: an attribute of ``OUTSIDE``, also of a state
    object, or a state object's name."""
    if path.startswith("?"):
        return path.endswith(".name") or path.rpartition(".attributes.")[2] in OUTSIDE
    return path in OUTSIDE


def _fixed(node: nodes.Node) -> Iterator[str]:
    """The fixed strings that ``node`` can give as its value: not those of a condition."""
    if isinstance(node, nodes.Const):
        if isinstance(node.value, str):
            yield node.value
        return
    parts: list[nodes.Node] = []
    if isinstance(node, nodes.And | nodes.Or | nodes.Add):
        parts = [node.left, node.right]
    elif isinstance(node, nodes.CondExpr):
        parts = [node.expr1, *([node.expr2] if node.expr2 is not None else [])]
    elif isinstance(node, nodes.Concat):
        parts = list(node.nodes)
    elif isinstance(node, nodes.Filter) and node.name != "format" and node.node is not None:
        parts = [node.node, *(node.args if node.name in {"default", "d"} else [])]
    for part in parts:
        yield from _fixed(part)


def _reads_state(node: nodes.Node) -> bool:
    """Whether ``node`` holds ``states(...)`` or ``.state``."""
    found = [node, *node.find_all((nodes.Call, nodes.Getattr))]
    return any(
        (isinstance(item, nodes.Call) and _name(item.node) == "states")
        or (isinstance(item, nodes.Getattr) and item.attr == "state")
        for item in found
    )


def _as_strings(node: nodes.Filter) -> bool:
    """``map('string')``, which hands on what it is given; another ``map`` could pick a key."""
    return node.name == "map" and node.args == [nodes.Const("string")] and not node.kwargs


def _added_by(node: nodes.Filter) -> list[nodes.Node] | None:
    """What a filter of ``SENTENCE_FILTERS`` can add to what it is given; ``None`` for what
    reads another key of it."""
    keywords = {keyword.key: keyword.value for keyword in node.kwargs}
    if node.dyn_args or node.dyn_kwargs:
        return None
    if node.name == "join":
        if len(node.args) > 1 or "attribute" in keywords:
            return None
        return [*node.args, *keywords.values()]
    if node.name in ("default", "d"):
        return [
            *node.args[:1],
            *([keywords["default_value"]] if "default_value" in keywords else []),
        ]
    if node.name == "replace":
        return [] if _names_entities(node.args) else [*node.args, *keywords.values()]
    return []


def _names_entities(arguments: list[nodes.Expr]) -> bool:
    """The attention card's one replacement, to the letter: an entity ID in a message by the
    entity's friendly name, ``replace(id, state_attr(id, 'friendly_name') or id)``."""
    if len(arguments) != 2:
        return False
    old, new = arguments
    if not (isinstance(old, nodes.Name) and isinstance(new, nodes.Or)):
        return False
    read = new.left
    return (
        isinstance(new.right, nodes.Name)
        and new.right.name == old.name
        and isinstance(read, nodes.Call)
        and _name(read.node) == "state_attr"
        and len(read.args) == 2
        and isinstance(read.args[0], nodes.Name)
        and read.args[0].name == old.name
        and isinstance(read.args[1], nodes.Const)
        and read.args[1].value == "friendly_name"
    )


def _name(node: nodes.Node) -> str:
    if isinstance(node, nodes.Name):
        return node.name
    if isinstance(node, nodes.NSRef):
        return f"{node.name}.{node.attr}"
    if isinstance(node, nodes.Getattr):
        return f"{_name(node.node)}.{node.attr}"
    if isinstance(node, nodes.Filter):
        return f"{_name(node.node)} | {node.name}"
    if isinstance(node, nodes.Call):
        return f"{_name(node.node)}(...)"
    if isinstance(node, nodes.Const):
        return repr(node.value)
    return type(node).__name__


def _flat(node: nodes.Node) -> list[nodes.Expr]:
    """The parts of a chain of ``~`` or ``+``."""
    if isinstance(node, nodes.Concat):
        return [part for item in node.nodes for part in _flat(item)]
    if isinstance(node, nodes.Add):
        return [*_flat(node.left), *_flat(node.right)]
    assert isinstance(node, nodes.Expr)
    return [node]


def _runs(parts: Iterable[nodes.Node]) -> Iterator[tuple[str, nodes.Node | None]]:
    """Neighbouring constant strings and raw text joined, as they are printed: a long text is
    written in pieces. ``(text, None)`` for such a run, ``("", node)`` for anything else."""
    run = ""
    for part in parts:
        constants = _flat(part) if isinstance(part, nodes.Concat) else [part]
        for item in constants:
            if isinstance(item, nodes.TemplateData):
                run += item.data
            elif isinstance(item, nodes.Const) and isinstance(item.value, str):
                run += item.value
            else:
                if run:
                    yield run, None
                    run = ""
                yield "", item
    if run:
        yield run, None
