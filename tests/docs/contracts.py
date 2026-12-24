"""The contracts of the concept against the code, as a table (work package 52, area 2).

The concept calls these sections contracts, which are read here: 4.1, 4.2, 4.4, 4.5, 5.1, 5.2,
6.1, 13.5, 14.5, 15.9, 19.4, 20.4, 21.3, 22.5 and 23.3. This script reads the names those
sections give
and the names the code has, and prints which are on both sides and which on one only. Run it
from the repository root:

    uv run python tests/docs/contracts.py            the counts, and the names on one side only
    uv run python tests/docs/contracts.py --all      every name
    uv run python tests/docs/contracts.py --no-run   without starting the integrations

Nothing calls it: it is a way to look, not a check of the pipeline (docs/reviews/architecture.md,
area 2, says what it would take to make it one). Its test, tests/docs/test_contracts.py, runs the
readers and the comparison on a made-up concept and a made-up module.

**The names of the concept** are read from its code spans, its ``yaml`` blocks and the first
column of its tables:

* a Compose service: the first column of the table in 4.1;
* a command of ``cave``: the first column of the table in 4.4;
* a name in capitals: ``CAVE_...``, ``TZ`` or ``COMPOSE_PROFILES`` in any contract section, which
  is a variable of ``.env`` or the identifier of a notification's action;
* a key of ``heating.yaml`` (5.1), ``garage.yaml`` (13.5), ``cooling.yaml`` (14.5) or
  ``costs.yaml`` (15.9) or ``parcels.yaml`` (19.4) or
  ``bins.yaml`` (21.3), ``dwd.yaml`` (22.5) or ``tv.yaml`` (23.3), read up to the paragraph
  "**The entities**" of its section: a key of a ``yaml`` block, the first column of a table headed
  "Key", and a code span that is one lower-case word (``open_check``, ``timing:``). A word without
  an underscore (``delay``, ``off``), the name
  of a Home Assistant domain and the name of an integration cannot be told from a value, so
  they count only where the code has a key of that name and are never reported as missing in
  the code. A word with an underscore that is a value (``total_increasing``) is reported as a
  key the code does not have: the review reads those rows by hand;
* an entity: ``<domain>.cave_...`` in any contract section, ``<room>`` and the like standing for
  an id;
* an action (a Home Assistant service): ``cave_<integration>.<name>`` in any contract section.

A key is compared by its name, not by its place in the file: ``enabled`` is one name, whichever
blocks have it.

**The names of the code:**

* the services of ``compose.yaml`` and ``compose.sim.yaml``;
* the modules of ``ops/cave_ops/commands`` whose name does not start with an underscore;
* the names in capitals of ``.env.example``, the Compose files, ``scripts/``, ``wmbusmeters/``
  and ``homeassistant/``, and of the strings (not the documentation strings) of the Python code
  in ``ops/``, ``tools/``, ``cave`` and ``custom_components/``;
* the keys the schema modules accept: every module-level name that ends in ``KEYS``, and
  the fields of a data class that a module turns into a set of keys with ``fields(...)``;
* the entity IDs written in the Python code named above (the dashboard generator's among them,
  which uses entities and makes none: the last column says where a name was read), the helpers
  and scripts of the packages in ``homeassistant/packages``, and, unless ``--no-run`` is given,
  the entities the integrations register when they run in Home Assistant's test harness on
  the demo home with every optional block of ``heating.yaml`` added: ``cave_heating`` composes
  its IDs at run time, so reading its code does not give them;
* the keys of each integration's ``services.yaml``.

Not read: the ports of 4.1, the paths of 4.2 and 4.5, and the keys of the JSON records of 4.5.
The review compared the ports and the records by hand.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONCEPT = Path("docs", "concept.md")

CONTRACT_SECTIONS = (
    "4.1",
    "4.2",
    "4.4",
    "4.5",
    "5.1",
    "5.2",
    "6.1",
    "13.5",
    "14.5",
    "15.9",
    "19.4",
    "20.4",
    "21.3",
    "22.5",
    "23.3",
)
# The configuration file a section describes, and the integration whose schema reads it.
FILES = {
    "5.1": "heating.yaml",
    "6.1": "batteries.yaml",
    "13.5": "garage.yaml",
    "14.5": "cooling.yaml",
    "15.9": "costs.yaml",
    "19.4": "parcels.yaml",
    "21.3": "bins.yaml",
    "22.5": "dwd.yaml",
    "23.3": "tv.yaml",
}
INTEGRATIONS = {
    "cave_heating": "heating.yaml",
    "cave_garage": "garage.yaml",
    "cave_cooling": "cooling.yaml",
    "cave_costs": "costs.yaml",
    "cave_parcels": "parcels.yaml",
    "cave_bins": "bins.yaml",
    "cave_dwd": "dwd.yaml",
    "cave_batteries": "batteries.yaml",
    "cave_update": None,
}
SERVICES_SECTION = "4.1"
COMMANDS_SECTION = "4.4"
# Where a section stops describing its file and starts describing entities.
ENTITIES_START = "**The entities**"

# Home Assistant's domains: the first part of an entity ID, and words that are never a key.
DOMAINS = (
    "binary_sensor",
    "button",
    "calendar",
    "climate",
    "cover",
    "date",
    "datetime",
    "device_tracker",
    "input_boolean",
    "input_number",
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
HOLE = "<>"
VARIABLE = re.compile(r"^(?:CAVE_[A-Z0-9_]+|TZ|COMPOSE_PROFILES)$")
VARIABLE_IN_TEXT = re.compile(r"(?<![A-Za-z0-9_])(CAVE_[A-Z0-9_]*[A-Z0-9]|TZ|COMPOSE_PROFILES)\b")
ENTITY = re.compile(rf"^(?:{'|'.join(DOMAINS)})\.cave_[a-z0-9_]*(?:<[^<>]*>[a-z0-9_]*)*$")
ACTION = re.compile(r"^cave_[a-z]+\.(?!(?:yaml|json|py|sh|md)$)[a-z][a-z_]*$")
WORD = re.compile(r"^[a-z][a-z0-9_]*$")
CAPITALS = "name in capitals"
# The domains of a package whose entries are entities named by their key.
NAMED_BY_KEY = ("counter", "input_boolean", "input_number", "input_text", "script", "timer")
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
    # False for a word that may be a key or a value: it is matched, never reported as missing.
    firm: bool = True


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


def concept_names(text: str, numbers: Iterable[str] = CONTRACT_SECTIONS) -> list[Name]:
    """The names the given sections of a concept give, as the module's documentation says."""
    names: list[Name] = []
    by_number = sections(text)
    for number in numbers:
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
            for span in _spans(first):
                for part in re.split(r"[\s,]+", span):
                    if number == SERVICES_SECTION and WORD.match(part):
                        names.append(Name("Compose service", part, number))
                    if number == COMMANDS_SECTION and COMMAND.match(part):
                        names.append(Name("command", part, number))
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
                    may_be_a_value = "_" not in word or word in DOMAINS or word in INTEGRATIONS
                    firm = in_key_column or not may_be_a_value
                    names.append(Name(f"key of {file}", word, number, firm=firm))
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


def _skeleton(node: ast.JoinedStr) -> str:
    """An f-string with ``<>`` in place of each value it fills in."""
    return "".join(
        str(part.value) if isinstance(part, ast.Constant) else HOLE for part in node.values
    )


def _documentation(tree: ast.AST) -> set[int]:
    """The documentation strings of a module, its classes and its functions (as ``id``s)."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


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
                names.append(Name("entity", node.value, where))
        elif isinstance(node, ast.JoinedStr) and _is_entity(_skeleton(node)):
            names.append(Name("entity", _skeleton(node), where))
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
            continue
        known[target.id] = strings
        if target.id.endswith("KEYS"):
            keys |= strings
        if isinstance(statement.value, ast.JoinedStr):
            # A name put together from the module's own constants: f"{PREFIX}SNOOZE".
            for text in strings:
                names.extend(
                    Name(CAPITALS, name, where) for name in set(VARIABLE_IN_TEXT.findall(text))
                )
                if _is_entity(text):
                    names.append(Name("entity", text, where))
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
    """The helpers and scripts of a Home Assistant package: the entities named by their key."""
    package = yaml.load(text, Loader=_TagLoader) or {}  # noqa: S506  (a safe loader)
    return [
        Name("entity", f"{domain}.{key}", where)
        for domain in NAMED_BY_KEY
        for key in package.get(domain) or {}
    ]


def compose_services(text: str, where: str) -> list[Name]:
    services = (yaml.load(text, Loader=_TagLoader) or {}).get("services") or {}  # noqa: S506
    return [Name("Compose service", str(name), where) for name in services]


def actions(text: str, integration: str, where: str) -> list[Name]:
    """The keys of an integration's ``services.yaml``."""
    return [Name("action", f"{integration}.{name}", where) for name in (yaml.safe_load(text) or {})]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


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
        if path.is_file():
            names.extend(text_capitals(_read(path), _relative(path, root)))
    for path in sorted((root / "homeassistant" / "packages").glob("*.yaml")):
        names.extend(package_entities(_read(path), _relative(path, root)))
    modules = [root / "cave", *sorted((root / "ops").rglob("*.py"))]
    modules.extend(sorted((root / "tools").rglob("*.py")))
    for path in modules:
        if path.is_file():
            names.extend(module_names(_read(path), _relative(path, root)))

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


# Added to the demo home's heating.yaml for the run: the optional blocks it leaves out.
EVERY_OPTIONAL_BLOCK = {
    "window_reminder": {},
    "outdoor_humidity": "sensor.balkon_humidity",
    "airing_reminder": {},
    "dry_air": {},
    "radiator_check": {},
    "holiday": {},
    "mould": {},
    "watched_rooms": [
        {
            "id": "hallway",
            "name": "Hallway",
            "temperature_sensor": "sensor.hallway_temperature",
            "humidity_sensor": "sensor.hallway_humidity",
        }
    ],
}


# One entity that exists only with the block: the run is refused when it is missing, so that a
# block the schema no longer reads cannot shrink the table without a word.
RUN_PROOF = {
    "window_reminder": "switch.cave_window_reminder",
    "airing_reminder": "switch.cave_airing_reminder",
    "dry_air": "switch.cave_dry_air",
    "radiator_check": "sensor.cave_living_room_radiator",
    "holiday": "switch.cave_holiday",
    "mould": "switch.cave_mould_protection",
    "watched_rooms": "sensor.cave_watched_rooms",
}


def registered_entities(root: Path = ROOT) -> list[Name]:
    """The entities the integrations register for the demo home with every optional block,
    run in Home Assistant's test harness. Needs the development environment (``make setup``)."""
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
    from homeassistant import loader

    demo = root / "sim" / "demo"
    heating = yaml.safe_load(_read(demo / "heating.yaml"))
    heating.update(
        {key: value for key, value in EVERY_OPTIONAL_BLOCK.items() if key not in heating}
    )
    applied = {"heating.yaml": yaml.safe_dump(heating, sort_keys=False)}
    for name in ("costs.yaml", "garage.yaml", "cooling.yaml"):
        applied[name] = _read(demo / name)

    async def run(config: str) -> list[Name]:
        async with async_test_home_assistant(config_dir=config) as hass:
            frame.async_setup(hass)
            hass.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)
            for integration in INTEGRATIONS:
                await async_setup_component(hass, integration, {integration: None})
            await hass.async_block_till_done()
            for integration in INTEGRATIONS:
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
    for file in EVERY_OPTIONAL_BLOCK:
        entity = RUN_PROOF.get(file)
        if entity and not any(name.name == entity for name in found):
            raise SystemExit(f"the run did not register {entity}: is the block {file!r} read?")
    return found


# --- the comparison


def _pattern(name: str) -> re.Pattern[str]:
    """``name`` as a pattern: ``<room>`` and the like stand for an id."""
    parts = re.split(r"<[^<>]*>", name)
    return re.compile("[a-z0-9_]+".join(re.escape(part) for part in parts))


def same(one: str, other: str) -> bool:
    """Whether two spellings name the same thing: equal, or one fits the other's placeholders."""
    if one == other:
        return True
    plain_one, plain_other = (re.sub(r"<[^<>]*>", "x", name) for name in (one, other))
    return bool(_pattern(one).fullmatch(plain_other) or _pattern(other).fullmatch(plain_one))


def _places(names: Iterable[Name]) -> tuple[str, ...]:
    counted: dict[str, int] = {}
    for name in names:
        counted[name.where] = counted.get(name.where, 0) + 1
    return tuple(sorted(counted))


def compare(concept: Iterable[Name], code: Iterable[Name]) -> list[Row]:
    """One row per name of the concept, with where the code has it, and one per name that only
    the code has. A word of the concept that is not ``firm`` gets a row only when the code has
    it."""
    rows: list[Row] = []
    concept, code = list(concept), list(code)
    for kind in sorted({name.kind for name in (*concept, *code)}):
        in_concept = [name for name in concept if name.kind == kind]
        in_code = [name for name in code if name.kind == kind]
        matched: set[str] = set()
        for written in sorted({name.name for name in in_concept}):
            here = [name for name in in_concept if name.name == written]
            there = [name for name in in_code if same(written, name.name)]
            matched |= {name.name for name in there}
            if there or any(name.firm for name in here):
                rows.append(Row(kind, written, _places(here), _places(there)))
        for written in sorted({name.name for name in in_code} - matched):
            there = [name for name in in_code if name.name == written]
            rows.append(Row(kind, written, (), _places(there)))
    return rows


def differences(rows: Iterable[Row]) -> list[Row]:
    return [row for row in rows if row.status != "both"]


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


def main(arguments: list[str] | None = None, *, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--all", action="store_true", help="every name, not only the differences")
    parser.add_argument(
        "--no-run", action="store_true", help="do not start the integrations to list entities"
    )
    options = parser.parse_args(arguments)
    code = repository_names(root)
    if not options.no_run:
        code += registered_entities(root)
    rows = compare(concept_names(_read(root / CONCEPT)), code)
    sys.stdout.write(render(rows, everything=options.all))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
