"""The contracts of the concept against the code (work package 52, area 2; work package 61, D7
to D13).

The concept lists its contract sections at its head ("**Contract sections.**"), and this script
reads that list. It reads the names those sections give and the names the code has, and prints
which are on both sides and which on one only. Run it from the repository root:

    uv run python tests/docs/contracts.py            the counts, and the names on one side only
    uv run python tests/docs/contracts.py --all      every name
    uv run python tests/docs/contracts.py --check    ends with 1 at a difference
    uv run python tests/docs/contracts.py --no-run   without starting the integrations

``tests/docs/test_contracts.py`` runs ``--check`` in the pipeline, and runs the readers and the
comparison on a made-up concept and a made-up module.

**The names of the concept** are read from its code spans, its ``yaml`` blocks and the first
column of its tables, and from the bold labels of a list:

* a Compose service: the first column of the table in 4.1;
* a command of ``cave``: the labels of the list in 4.4 (``- **`up`, `down`.** ...``);
* a name in capitals: ``CAVE_...``, ``TZ`` or ``COMPOSE_PROFILES`` in any contract section, which
  is a variable of ``.env`` or the identifier of a notification's action;
* a key of a home file (``FILES``), read up to the paragraph "**The entities**" of its section: a
  key of a ``yaml`` block and the first column of a table headed "Key" are surely keys. A code
  span that is one lower-case word in a sentence (``open_check``, ``timing:``) is matched when
  the code has a key of that name and is never reported as missing: it may be a value;
* an entity: ``<domain>.cave_...`` in any contract section. A name without a placeholder stands
  for itself. ``<room>`` and the like are filled only with the ids of the run (``<period>`` and
  the like with the periods the costs have), so ``binary_sensor.cave_<room>_problem`` is not the
  garage's;
* an action (a Home Assistant service): ``cave_<integration>.<name>`` in any contract section.

A key is compared by its name, not by its place in the file: ``enabled`` is one name, whichever
blocks have it.

**The names of the code:**

* the services of ``compose.yaml`` and ``compose.sim.yaml``;
* the modules of ``ops/cave_ops/commands`` whose name does not start with an underscore;
* the names in capitals of ``.env.example``, the Compose files, ``scripts/``, ``wmbusmeters/``
  and ``homeassistant/``, and of the strings (not the documentation strings) of the Python code
  in ``ops/``, ``tools/``, ``cave`` and ``custom_components/``; a file that is not text is
  skipped;
* the keys the schema modules and the validators in ``tools/`` (``TOOL_FILES``) accept: every
  module-level name that ends in ``KEYS``, and the fields of a data class that a module turns
  into a set of keys with ``fields(...)``;
* the entities the code **makes**: the helpers, scripts, template sensors and automations of the
  packages in ``homeassistant/packages``, the automations whose alias a module holds in a name
  that ends in ``_ALIAS``, the weather entity ``cave bootstrap`` names (``DEFINING``), and, unless
  ``--no-run`` is given, the entities the integrations register when they run in Home Assistant's
  test harness on the demo home with every optional block of ``heating.yaml`` and every optional
  file (``cave_heating`` composes its IDs at run time, so reading its code does not give them);
* an entity ID written out in the Python code is a **use**: the concept has to name it, but it
  does not count as the code having it. An f-string is not read at all;
* the keys of each integration's ``services.yaml``.

``EXCEPTIONS`` are the names that stand on one side only for a reason. One that is no longer
needed fails ``--check``. The script stops when ``custom_components/cave_*`` or the optional files
of ``ops/cave_ops/integrations.py`` differ from its own tables, or a module of ``tools/`` with a
``TOP_KEYS`` is not in ``TOOL_FILES``, and when a set of keys is written in a way it cannot read.

**Not noticed:**

* the ports of 4.1, the paths of 4.2 and 4.5, the keys of the JSON records of 4.5, and the keys
  of ``plan.yaml`` (no contract section has them);
* a key the code lost that the concept has only in a sentence, or in a comment of a yaml block:
  much of ``costs.yaml``, ``cooling.yaml`` and ``heating.yaml`` is written so (a renamed key is
  noticed, being one the concept does not name);
* the attributes of entities, which the dashboard's generator, the notification package and the
  cards read by name;
* an entity that exists only with a setting the run does not have, unless the concept names it
  (then it is reported as missing in the code);
* a ``CAVE_`` name or a home file read in some other place than the ones above;
* an entity with a placeholder that the code stops making for some ids only (one room of
  several), since the name is still made for the others;
* ``<id>`` stands for a machine's, a measured device's or a care entry's id alike, so a name
  made with the id of the wrong one of these passes.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONCEPT = Path("docs", "concept.md")

CAPITALS = "name in capitals"
# The list at the head of the concept: the sections read here.
LIST_START = "**Contract sections"
LIST_ITEM = re.compile(r"^- (\d+(?:\.\d+)*) ")
# The home file a section describes.
FILES = {
    "5.1": "heating.yaml",
    "6.1": "batteries.yaml",
    "13.5": "garage.yaml",
    "14.5": "cooling.yaml",
    "15.9": "costs.yaml",
    "17.4": "laundry.yaml",
    "18.4": "lamps.yaml",
    "19.4": "parcels.yaml",
    "20.4": "cameras.yaml",
    "21.3": "bins.yaml",
    "22.5": "dwd.yaml",
    "23.3": "tv.yaml",
    "24.3": "household.yaml",
}
# The one home file with keys that no contract section has.
NOT_A_CONTRACT = ("plan.yaml",)
# Constants that name an entity the module's own command creates: (module, constant).
DEFINING = frozenset({("tools/bootstrap.py", "WEATHER_ENTITY")})
# The integrations, and the home file whose keys each one's schema.py reads.
INTEGRATIONS = {
    "cave_heating": "heating.yaml",
    "cave_garage": "garage.yaml",
    "cave_cooling": "cooling.yaml",
    "cave_costs": "costs.yaml",
    "cave_laundry": "laundry.yaml",
    "cave_parcels": "parcels.yaml",
    "cave_bins": "bins.yaml",
    "cave_dwd": "dwd.yaml",
    "cave_batteries": "batteries.yaml",
    "cave_push": None,
    "cave_update": None,
}
# Set up from YAML alone and with no config entry, and registers no entity: not run.
NOT_RUN = ("cave_push",)
# The validators in tools/ that read a home file.
TOOL_FILES = {
    "tools/cameras.py": "cameras.yaml",
    "tools/lamps.py": "lamps.yaml",
    "tools/tv.py": "tv.yaml",
    "tools/household.py": "household.yaml",
}
# Sets of keys of another file than the module's own: tools/lamps.py reads the garage's relay
# and contact from garage.yaml.
OTHER_FILES_KEYS = frozenset({"GARAGE_KEYS"})
# Names that stand on one side only, each with why. One that is no longer needed fails.
_FOR_TESTS = "only the tests of the host scripts set it"
_INTERNAL = "internal to its package; no other part reads it"
EXCEPTIONS: dict[tuple[str, str], str] = {
    ("command", "help"): "the list of the other commands, which 4.4 gives itself",
    ("action", "cave_push.ready"): "a state the notification package reads, not an action",
    (CAPITALS, "CAVE_BLUETOOTH_SYS_DIR"): _FOR_TESTS,
    (CAPITALS, "CAVE_DIR"): _FOR_TESTS,
    (CAPITALS, "CAVE_POWER_SUPPLY_DIR"): _FOR_TESTS,
    (CAPITALS, "CAVE_RESOLV_CONF"): _FOR_TESTS,
    (CAPITALS, "CAVE_UPTIME_FILE"): _FOR_TESTS,
    (CAPITALS, "CAVE_SIM_MQTT_HOST"): "only the simulator of compose.sim.yaml reads it",
    ("entity", "automation.cave_send_a_notification_copy"): _INTERNAL,
    ("entity", "automation.cave_show_reported_notifications_again_after_a_restart"): _INTERNAL,
    ("entity", "automation.cave_thin_the_history"): _INTERNAL,
}
SERVICES_SECTION = "4.1"
COMMANDS_SECTION = "4.4"
# Where a section stops describing its file and starts describing entities.
ENTITIES_START = "**The entities**"

# Home Assistant's domains: the first part of an entity ID.
DOMAINS = (
    "automation",
    "binary_sensor",
    "button",
    "calendar",
    "climate",
    "cover",
    "date",
    "datetime",
    "device_tracker",
    "input_boolean",
    "input_button",
    "input_number",
    "input_select",
    "input_text",
    "number",
    "person",
    "schedule",
    "script",
    "select",
    "sensor",
    "switch",
    "update",
    "weather",
    "zone",
)
VARIABLE = re.compile(r"^(?:CAVE_[A-Z0-9_]+|TZ|COMPOSE_PROFILES)$")
VARIABLE_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_])(CAVE_[A-Z0-9_]*[A-Z0-9]|TZ|COMPOSE_PROFILES)\b")
# An item of a list that stands for a row (D15): its label.
ITEM_LABEL = re.compile(r"^- \*\*(.+?)\.\*\*")
ENTITY = re.compile(rf"^(?:{'|'.join(DOMAINS)})\.cave_[a-z0-9_]*(?:<[^<>]*>[a-z0-9_]*)*$")
ACTION = re.compile(r"^cave_[a-z]+\.(?!(?:yaml|json|py|sh|md)$)[a-z][a-z_]*$")
WORD = re.compile(r"^[a-z][a-z0-9_]*$")
# The domains of a package whose entries are entities named by their key.
NAMED_BY_KEY = (
    "counter",
    "input_boolean",
    "input_button",
    "input_number",
    "input_select",
    "input_text",
    "script",
    "timer",
)
COMMAND = re.compile(r"^[a-z][a-z-]*$")
HEADING = re.compile(r"^#{2,6}\s+(\d+(?:\.\d+)*)\.?\s")
FENCE = re.compile(r"^\s*(```|~~~)\s*(\w*)")
SPAN = re.compile(r"(`+)(.+?)\1")
KEY_SPAN = re.compile(r"^[a-z][a-z0-9_]*:(?:\s.*)?$")
YAML_KEY = re.compile(r"^\s*(?:-\s+)?([a-z][a-z0-9_]*):(?:\s|$)")


@dataclass(frozen=True, slots=True)
class Name:
    """One name of one side: what it is, how it is written, and where it was read."""

    kind: str
    name: str
    where: str
    # False for a name that is matched and never reported as missing on the other side: a word of
    # the concept that may be a value.
    firm: bool = True
    # False for an entity the code only uses: it does not count as the code having it.
    defines: bool = True


@dataclass(frozen=True, slots=True)
class Row:
    """One line of the table: a name with where each side has it."""

    kind: str
    name: str
    concept: tuple[str, ...]
    code: tuple[str, ...]

    @property
    def status(self) -> str:
        if self.concept and self.code:
            return "both"
        return "concept only" if self.concept else "code only"


# --- the concept


def sections(text: str) -> dict[str, list[str]]:
    """The lines of each numbered section of a Markdown text, without those of its subsections."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
        heading = None if in_fence else HEADING.match(line)
        if heading:
            current = found.setdefault(heading[1], [])
            continue
        if current is not None:
            current.append(line)
    return found


def _cells(line: str) -> list[str]:
    """The cells of a table row; a ``|`` inside a code span does not end a cell."""
    hidden = SPAN.sub(lambda match: match[0].replace("|", "\0"), line.strip())
    return [cell.strip().replace("\0", "|") for cell in hidden.strip("|").split("|")]


def _spans(text: str) -> list[str]:
    return [match[2].strip() for match in SPAN.finditer(text)]


def contract_sections(text: str) -> tuple[str, ...]:
    """The section numbers of the concept's own list of its contract sections."""
    found: list[str] = []
    started = False
    for line in text.splitlines():
        if line.startswith(LIST_START):
            started = True
        elif started:
            item = LIST_ITEM.match(line)
            if item:
                found.append(item[1])
            elif found and line.strip():
                break
    if not found:
        raise ValueError(f"the concept has no list beginning with {LIST_START!r}")
    missing = sorted(set(found) - set(sections(text)))
    if missing:
        raise ValueError(f"the concept lists sections it does not have: {', '.join(missing)}")
    return tuple(found)


def concept_names(text: str, numbers: Iterable[str] | None = None) -> list[Name]:
    """The names the given sections of a concept give, as the module's documentation says."""
    names: list[Name] = []
    by_number = sections(text)
    for number in contract_sections(text) if numbers is None else numbers:
        file = FILES.get(number)
        fence: str | None = None
        language = ""
        key_table = False
        describes_file = file is not None
        for line in by_number.get(number, []):
            marker = FENCE.match(line)
            if marker:
                if fence is None:
                    fence, language = marker[1], marker[2]
                elif fence == marker[1]:
                    fence = None
                continue
            if fence:
                key = YAML_KEY.match(line) if language == "yaml" and describes_file else None
                if key:
                    names.append(Name(f"key of {file}", key[1], number))
                continue
            if line.lstrip().startswith(ENTITIES_START):
                describes_file = False
            is_row = line.lstrip().startswith("|")
            first = _cells(line)[0] if is_row else ""
            if is_row and not SPAN.search(first):
                # A table's heading (or its rule): a table of keys is headed "Key".
                key_table = first == "Key" or (key_table and set(first) <= set("-: "))
            elif not is_row:
                key_table = False
            label = ITEM_LABEL.match(line) if number == COMMANDS_SECTION else None
            for span in _spans(label[1] if label else ""):
                for part in re.split(r"[\s,]+", span):
                    if COMMAND.match(part):
                        names.append(Name("command", part, number))
            for span in _spans(first):
                for part in re.split(r"[\s,]+", span):
                    if number == SERVICES_SECTION and WORD.match(part):
                        names.append(Name("Compose service", part, number))
            for span in _spans(line):
                for part in re.split(r"[\s=,;:()]+", span):
                    if VARIABLE.match(part):
                        names.append(Name(CAPITALS, part, number))
                # `timing:` and `slow: true` name the key before the colon.
                word = span.partition(":")[0] if KEY_SPAN.match(span) else span
                if ENTITY.match(span):
                    names.append(Name("entity", span, number))
                elif ACTION.match(span):
                    names.append(Name("action", span, number))
                elif describes_file and WORD.match(word):
                    in_key_column = key_table and span in _spans(first)
                    names.append(Name(f"key of {file}", word, number, firm=in_key_column))
    return names


# --- the code


def data_classes(sources: Iterable[str]) -> dict[str, list[str]]:
    """The fields of every data class of some modules, by the class's name."""
    found: dict[str, list[str]] = {}
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ClassDef) and any(
                "dataclass" in ast.unparse(decorator) for decorator in node.decorator_list
            ):
                found[node.name] = [
                    item.target.id
                    for item in node.body
                    if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
                ]
    return found


def _fields_of(node: ast.AST) -> str | None:
    """The class ``X`` when ``node`` is the call ``fields(X)``."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "fields"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Name)
    ):
        return node.args[0].id
    return None


def _strings(
    node: ast.AST, known: Mapping[str, set[str]], classes: Mapping[str, list[str]]
) -> set[str] | None:
    """The strings a simple expression stands for, or ``None`` when it is not one of the forms
    the schema modules write their sets of keys in."""
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        text = ""
        for part in node.values:
            value = part.value if isinstance(part, ast.FormattedValue) else part
            filled = _strings(value, known, classes)
            if filled is None or len(filled) != 1:
                return None
            text += next(iter(filled))
        return {text}
    if isinstance(node, ast.Name):
        return known.get(node.id)
    if isinstance(node, ast.Starred):
        return _strings(node.value, known, classes)
    if isinstance(node, ast.Dict):
        parts = [_strings(key, known, classes) for key in node.keys if key is not None]
    elif isinstance(node, ast.Set | ast.List | ast.Tuple):
        parts = [_strings(item, known, classes) for item in node.elts]
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        parts = [_strings(node.left, known, classes), _strings(node.right, known, classes)]
    elif isinstance(node, ast.SetComp | ast.GeneratorExp | ast.ListComp):
        owner = _fields_of(node.generators[0].iter) if len(node.generators) == 1 else None
        return set(classes[owner]) if owner in classes else None
    elif (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"set", "frozenset", "tuple", "sorted"}
        and len(node.args) == 1
    ):
        return _strings(node.args[0], known, classes)
    else:
        return None
    if any(part is None for part in parts):
        return None
    return set().union(*(part for part in parts if part is not None))


def _documentation(tree: ast.AST) -> set[int]:
    """The documentation strings of a module, its classes and its functions (as ``id``s)."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def _slug(text: str) -> str:
    """The object part of the entity ID Home Assistant makes of a name."""
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _is_entity(text: str) -> bool:
    """An entity ID, and not the start of one (``"sensor.cave_"``) that the code tests for."""
    return bool(ENTITY.match(text)) and not text.endswith("_")


def module_names(
    source: str,
    where: str,
    *,
    file: str | None = None,
    classes: Mapping[str, list[str]] | None = None,
) -> list[Name]:
    """The names one Python module has: the names in capitals and the entity IDs among its
    strings, and, when ``file`` says which configuration file it reads, that file's keys."""
    tree = ast.parse(source)
    known_classes = {**(classes or {}), **data_classes([source])}
    documentation = _documentation(tree)
    names: list[Name] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in documentation:
                continue
            for name in sorted(set(VARIABLE_IN_TEXT.findall(node.value))):
                names.append(Name(CAPITALS, name, where))
            if _is_entity(node.value):
                names.append(Name("entity", node.value, where, defines=False))
    known: dict[str, set[str]] = {}
    keys: set[str] = set()
    for statement in tree.body:
        target = None
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
        elif isinstance(statement, ast.AnnAssign) and statement.value is not None:
            target = statement.target
        if not isinstance(target, ast.Name) or statement.value is None:
            continue
        strings = _strings(statement.value, known, known_classes)
        if strings is None:
            if file is not None and target.id.endswith("KEYS"):
                raise SystemExit(f"{where}: the set of keys {target.id} cannot be read")
            continue
        known[target.id] = strings
        if target.id.endswith("_ALIAS"):
            # An automation the code writes: its entity ID comes from its alias.
            names.extend(Name("entity", f"automation.{_slug(text)}", where) for text in strings)
        if target.id.endswith("KEYS") and target.id not in OTHER_FILES_KEYS:
            keys |= strings
        if (where, target.id) in DEFINING:
            names.extend(Name("entity", text, where) for text in strings)
        if isinstance(statement.value, ast.JoinedStr):
            # A name put together from the module's own constants: f"{PREFIX}SNOOZE".
            for text in strings:
                names.extend(
                    Name(CAPITALS, name, where) for name in set(VARIABLE_IN_TEXT.findall(text))
                )
                if _is_entity(text):
                    names.append(Name("entity", text, where, defines=False))
    if file is None:
        return names
    for node in ast.walk(tree):
        owner = _fields_of(node)
        if owner in known_classes:
            keys |= set(known_classes[owner])
    names.extend(Name(f"key of {file}", key, where) for key in sorted(keys))
    return names


class _TagLoader(yaml.SafeLoader):
    """Reads a file with tags of its own (Compose's ``!reset``, Home Assistant's ``!include``):
    what they stand for is of no interest here."""


_TagLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def text_capitals(text: str, where: str) -> list[Name]:
    """The names in capitals of a file that is not Python: a Compose file, a shell script."""
    return [Name(CAPITALS, name, where) for name in sorted(set(VARIABLE_IN_TEXT.findall(text)))]


def package_entities(text: str, where: str) -> list[Name]:
    """The helpers and scripts of a Home Assistant package (the entities named by their key) and
    its template entities (named by their name)."""
    package = yaml.load(text, Loader=_TagLoader) or {}  # noqa: S506  (a safe loader)
    names = [
        Name("entity", f"{domain}.{key}", where)
        for domain in NAMED_BY_KEY
        for key in package.get(domain) or {}
    ]
    for block in package.get("template") or []:
        for domain in ("binary_sensor", "sensor"):
            for entity in block.get(domain) or []:
                names.append(Name("entity", f"{domain}.{_slug(str(entity['name']))}", where))
    for key, block in package.items():
        if str(key).split()[0] == "automation":
            # Its entity ID comes from its alias.
            names.extend(
                Name("entity", f"automation.{_slug(str(item['alias']))}", where)
                for item in block or []
                if "alias" in item
            )
    return names


def compose_services(text: str, where: str) -> list[Name]:
    services = (yaml.load(text, Loader=_TagLoader) or {}).get("services") or {}  # noqa: S506
    return [Name("Compose service", str(name), where) for name in services]


def actions(text: str, integration: str, where: str) -> list[Name]:
    """The keys of an integration's ``services.yaml``."""
    return [Name("action", f"{integration}.{name}", where) for name in (yaml.safe_load(text) or {})]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _is_text(path: Path) -> bool:
    try:
        _read(path)
    except UnicodeDecodeError:
        return False
    return True


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def repository_names(root: Path = ROOT) -> list[Name]:
    """The names of the code that can be read without running it."""
    names: list[Name] = []
    for path in (root / "compose.yaml", root / "compose.sim.yaml"):
        if path.is_file():
            names.extend(compose_services(_read(path), path.name))
    for path in sorted((root / "ops" / "cave_ops" / "commands").glob("*.py")):
        if not path.name.startswith("_"):
            names.append(Name("command", path.stem.replace("_", "-"), _relative(path, root)))

    texts = [root / ".env.example", *sorted(root.glob("compose*.yaml"))]
    for directory in ("scripts", "wmbusmeters", "homeassistant"):
        texts.extend(sorted(path for path in (root / directory).rglob("*") if path.is_file()))
    for path in texts:
        if path.is_file() and _is_text(path):
            names.extend(text_capitals(_read(path), _relative(path, root)))
    for path in sorted((root / "homeassistant" / "packages").glob("*.yaml")):
        names.extend(package_entities(_read(path), _relative(path, root)))
    modules = [root / "cave", *sorted((root / "ops").rglob("*.py"))]
    modules.extend(sorted((root / "tools").rglob("*.py")))
    for path in modules:
        if path.is_file():
            where = _relative(path, root)
            names.extend(module_names(_read(path), where, file=TOOL_FILES.get(where)))

    for integration, file in INTEGRATIONS.items():
        directory = root / "custom_components" / integration
        sources = {path: _read(path) for path in sorted(directory.glob("*.py"))}
        classes = data_classes(sources.values())
        for path, source in sources.items():
            reads = file if path.name == "schema.py" else None
            found = module_names(source, _relative(path, root), file=reads, classes=classes)
            names.extend(found)
        described = directory / "services.yaml"
        if described.is_file():
            names.extend(actions(_read(described), integration, _relative(described, root)))
    return names


# What the demo (sim/demo, ``cave demo``) leaves out of heating.yaml's blocks and of the optional
# files: by the block's key or the file's name, why, and what the run below has in its place.
# This is the one list of exceptions: tests/demo/test_demo_optional.py fails for a block or a
# file that is in neither the demo nor this list.
LEFT_OUT: dict[str, tuple[str, object]] = {
    "heat_while_away": (
        "in its hours the demo's empty home would not be set back, and whoever tries it in the "
        "evening would take that for a fault",
        "17:00-22:00",
    ),
    "parcels.yaml": (
        "it reads a mailbox through Home Assistant's IMAP integration, which needs a mail server "
        "outside",
        {"version": 1, "mailbox": "sensor.demo_mailbox"},
    ),
    "dwd.yaml": (
        "it shows the warnings and pollen of the Deutscher Wetterdienst, which the demo would "
        "have to ask",
        {"version": 1, "pollen": {"region": 50, "kinds": ["hazel"]}},
    ),
}


# One entity that exists only with the block or the file: the run is refused when it is missing,
# so that one the schema no longer reads cannot shrink the table without a word.
RUN_PROOF = {
    "window_reminder": "switch.cave_window_reminder",
    "outdoor_humidity": "binary_sensor.cave_winter_garden_airing_damp",
    "airing_reminder": "switch.cave_airing_reminder",
    "dry_air": "switch.cave_dry_air",
    "radiator_check": "sensor.cave_living_room_radiator",
    "holiday": "switch.cave_holiday",
    "mould": "switch.cave_mould_protection",
    "leaving_note": "switch.cave_leaving_note",
    "days_off": "switch.cave_day_off_tomorrow",
    "summer_hints": "switch.cave_summer_hints",
    "watched_rooms": "sensor.cave_watched_rooms",
    "bins.yaml": "sensor.cave_bins",
    "parcels.yaml": "sensor.cave_parcels",
    "dwd.yaml": "sensor.cave_pollen",
    "batteries.yaml": "sensor.cave_batteries",
}


def run_ids(applied: Mapping[str, Any]) -> dict[str, set[str]]:
    """What may stand for each placeholder of an entity's name: the ids of the files the run had,
    and the periods the costs have."""
    from custom_components.cave_costs.cooling import COOLING_PERIODS
    from custom_components.cave_costs.report import ESTIMATE_PERIODS, PERIODS

    heating = applied["heating.yaml"]
    costs = applied["costs.yaml"]
    machines = applied["laundry.yaml"]["machines"]
    cooled = applied["cooling.yaml"]["rooms"]
    rooms = [*heating["rooms"], *heating.get("watched_rooms", []), *cooled]
    with_care = [*machines, *cooled]
    care = {entry["id"] for owner in with_care for entry in owner.get("care", [])}
    devices = costs.get("electricity", {}).get("devices", [])
    return {
        "room": {room["id"] for room in rooms} | {item["room"] for item in costs["radiators"]},
        "radiator": {item["id"] for item in costs["radiators"]},
        "id": {item["id"] for item in [*machines, *devices]} | care,
        "entry": care,
        "period": set(PERIODS),
        "electricity period": set(COOLING_PERIODS),
        "cooling period": set(COOLING_PERIODS),
        "day period": set(ESTIMATE_PERIODS),
    }


def registered_entities(root: Path = ROOT) -> tuple[list[Name], dict[str, set[str]]]:
    """The entities the integrations register for the demo home with every optional block and
    file, and what may stand for a placeholder. Run in Home Assistant's test harness; needs the
    development environment (``make setup``)."""
    import asyncio
    import logging
    import tempfile

    sys.path[:0] = [str(root)]
    from homeassistant.config_entries import ConfigEntryState
    from homeassistant.helpers import entity_registry, frame
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant.common import async_test_home_assistant

    # Imported before Home Assistant's loader looks for it, as the tests' conftest.py does.
    import custom_components.cave_heating  # noqa: F401
    from custom_components.cave_heating import schema
    from homeassistant import loader

    demo = root / "sim" / "demo"
    heating = yaml.safe_load(_read(demo / "heating.yaml"))
    missing = schema._TOP_KEYS - heating.keys() - LEFT_OUT.keys()
    if missing:
        raise SystemExit(f"neither the demo's heating.yaml nor LEFT_OUT has: {sorted(missing)}")
    heating.update(
        {
            key: stand_in
            for key, (_, stand_in) in LEFT_OUT.items()
            if not key.endswith(".yaml") and key not in heating
        }
    )
    applied = {"heating.yaml": yaml.safe_dump(heating, sort_keys=False)}
    files = ("costs", "garage", "cooling", "laundry", "bins", "batteries")
    for name in (f"{file}.yaml" for file in files):
        applied[name] = _read(demo / name)
    applied.update(
        {
            name: yaml.safe_dump(stand_in)
            for name, (_, stand_in) in LEFT_OUT.items()
            if name.endswith(".yaml")
        }
    )

    running = [name for name in INTEGRATIONS if name not in NOT_RUN]

    async def run(config: str) -> list[Name]:
        async with async_test_home_assistant(config_dir=config) as hass:
            frame.async_setup(hass)
            hass.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)
            for integration in running:
                await async_setup_component(hass, integration, {integration: None})
            await hass.async_block_till_done()
            for integration in running:
                entries = hass.config_entries.async_entries(integration)
                if not entries or entries[0].state is not ConfigEntryState.LOADED:
                    raise SystemExit(f"{integration} did not load in the test harness")
            registry = entity_registry.async_get(hass)
            found = [
                Name("entity", entry.entity_id, f"registered by {entry.platform}")
                for entry in registry.entities.values()
                if entry.platform in INTEGRATIONS
            ]
            await hass.async_stop(force=True)
        return found

    logging.disable(logging.CRITICAL)
    try:
        with tempfile.TemporaryDirectory() as config:
            directory = Path(config, "cave", ".applied")
            directory.mkdir(parents=True)
            for name, text in applied.items():
                (directory / name).write_text(text, encoding="utf-8")
            found = asyncio.run(run(config))
    finally:
        logging.disable(logging.NOTSET)
    registered = {name.name for name in found}
    for block, entity in RUN_PROOF.items():
        if entity not in registered:
            raise SystemExit(f"the run did not register {entity}: is {block!r} read?")
    return found, run_ids({name: yaml.safe_load(text) for name, text in applied.items()})


# --- the comparison


def matches(written: str, name: str, ids: Mapping[str, set[str]]) -> bool:
    """Whether the code's ``name`` is the concept's ``written``: equal, or ``written`` with each
    placeholder filled with one of the run's ids."""
    if "<" not in written:
        return written == name
    pattern = ""
    for index, part in enumerate(re.split(r"<([^<>]*)>", written)):
        if index % 2 == 0:
            pattern += re.escape(part)
            continue
        if part == "period" and "_electricity_" in written:
            part = "electricity period"
        # No id for it: nothing matches.
        pattern += "(?:" + ("|".join(map(re.escape, sorted(ids.get(part, ())))) or "(?!)") + ")"
    return bool(re.fullmatch(pattern, name))


def _places(names: Iterable[Name]) -> tuple[str, ...]:
    counted: dict[str, int] = {}
    for name in names:
        counted[name.where] = counted.get(name.where, 0) + 1
    return tuple(sorted(counted))


def compare(
    concept: Iterable[Name], code: Iterable[Name], ids: Mapping[str, set[str]] | None = None
) -> list[Row]:
    """One row per name of the concept, with where the code makes it, and one per name that only
    the code has. A name that is not ``firm`` gets a row only when the other side has it."""
    rows: list[Row] = []
    concept, code = list(concept), list(code)
    for kind in sorted({name.kind for name in (*concept, *code)}):
        in_concept = [name for name in concept if name.kind == kind]
        in_code = [name for name in code if name.kind == kind]
        matched: set[str] = set()
        for written in sorted({name.name for name in in_concept}):
            here = [name for name in in_concept if name.name == written]
            there = [name for name in in_code if matches(written, name.name, ids or {})]
            matched |= {name.name for name in there}
            made = [name for name in there if name.defines]
            if made or any(name.firm for name in here):
                rows.append(Row(kind, written, _places(here), _places(made)))
        for written in sorted({name.name for name in in_code} - matched):
            there = [name for name in in_code if name.name == written]
            if any(name.firm for name in there):
                rows.append(Row(kind, written, (), _places(there)))
    return rows


def differences(rows: Iterable[Row]) -> list[Row]:
    return [row for row in rows if row.status != "both"]


def faults(rows: Iterable[Row], exceptions: Mapping[tuple[str, str], str]) -> list[str]:
    """What ``--check`` fails on: a difference that no exception covers, and an exception that
    no difference needs."""
    found: list[str] = []
    used: set[tuple[str, str]] = set()
    for row in differences(rows):
        if (row.kind, row.name) in exceptions:
            used.add((row.kind, row.name))
        else:
            places = ", ".join(row.concept or row.code)
            found.append(f"{row.status}: {row.kind} `{row.name}` ({places})")
    found += [
        f"exception no longer needed: {kind} `{name}`"
        for kind, name in exceptions
        if (kind, name) not in used
    ]
    return found


def render(rows: list[Row], *, everything: bool) -> str:
    """The counts per kind, then the table as Markdown."""
    lines = ["| Kind | Both | Concept only | Code only |", "|---|---|---|---|"]
    for kind in sorted({row.kind for row in rows}):
        of_kind = [row.status for row in rows if row.kind == kind]
        counts = (of_kind.count(status) for status in ("both", "concept only", "code only"))
        lines.append(f"| {kind} | " + " | ".join(str(count) for count in counts) + " |")
    lines += ["", "| Kind | Name | In the concept | In the code |", "|---|---|---|---|"]
    for row in rows if everything else differences(rows):
        places = (", ".join(side) or "—" for side in (row.concept, row.code))
        lines.append(f"| {row.kind} | `{row.name}` | " + " | ".join(places) + " |")
    return "\n".join(lines) + "\n"


def not_read(root: Path = ROOT) -> list[str]:
    """What the code has that the script's own tables do not name, so that it would pass by."""
    sys.path[:0] = [str(root / "ops")]
    from cave_ops.integrations import ROWS

    found: list[str] = []
    # Only with a module in it: git leaves the `__pycache__` of another branch's integration.
    directories = {path.parent.name for path in (root / "custom_components").glob("cave_*/*.py")}
    if directories != set(INTEGRATIONS):
        different = sorted(directories ^ set(INTEGRATIONS))
        found.append(f"custom_components and INTEGRATIONS differ: {', '.join(different)}")
    files = {row.name for row in ROWS} - set(NOT_A_CONTRACT) | {"heating.yaml"}
    if files != set(FILES.values()):
        different = sorted(files ^ set(FILES.values()))
        found.append(f"the optional files and FILES differ: {', '.join(different)}")
    for path in sorted((root / "tools").glob("*.py")):
        where = _relative(path, root)
        reads_a_file = re.search(r"^TOP_KEYS\b", _read(path), re.MULTILINE)
        if reads_a_file and path.name != "plan.py" and where not in TOOL_FILES:
            found.append(f"{where} reads a home file and is not in TOOL_FILES")
    return found


def main(
    arguments: list[str] | None = None,
    *,
    root: Path = ROOT,
    exceptions: Mapping[tuple[str, str], str] = EXCEPTIONS,
    run: Callable[[Path], tuple[list[Name], dict[str, set[str]]]] = registered_entities,
) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--all", action="store_true", help="every name, not only the differences")
    parser.add_argument(
        "--no-run", action="store_true", help="do not start the integrations to list entities"
    )
    parser.add_argument("--check", action="store_true", help="end with 1 at a difference")
    options = parser.parse_args(arguments)
    if options.check and options.no_run:
        parser.error("--check needs the run")
    if root == ROOT and (unread := not_read(root)):
        raise SystemExit("\n".join(unread))
    code = repository_names(root)
    ids: dict[str, set[str]] = {}
    if not options.no_run:
        registered, ids = run(root)
        code += registered
    rows = compare(concept_names(_read(root / CONCEPT)), code, ids)
    if options.check:
        found = faults(rows, exceptions)
        sys.stdout.write("".join(f"{fault}\n" for fault in found))
        return 1 if found else 0
    sys.stdout.write(render(rows, everything=options.all))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
