"""The documentation matches the repository (work package 9).

Four checks over every Markdown file of the repository:

* every relative link resolves to a file or directory, and a link to a heading of a Markdown file
  names a heading that exists (with GitHub's way of turning a heading into an anchor);
* every `cave` command written in code (`./cave apply`, `cave device-check`, a line of a code
  block) is a command of the `cave` tool, as `cave help` lists them;
* every `--option` written after such a command is one of that command's options;
* every path of the repository written in code (`scripts/provision-host.sh`, `sim/demo/`) exists.

`make check` runs this with the other tests, so a renamed file, a removed command or a typing
error in a guide fails before the push. The checkers are tested at the end of this file on
documents that are wrong.
"""

from __future__ import annotations

import argparse
import io
import re
import shlex
from collections.abc import Iterator
from pathlib import Path

import pytest

from cave_ops.cli import build_parser, discover

ROOT = Path(__file__).resolve().parents[2]
SKIPPED_DIRECTORIES = {".git", ".venv", ".claude", "data", "node_modules", "__pycache__"}

# Directories and files at the root of the repository: a path in code that starts with one of
# them is checked. (A path such as `cave/heating.yaml` is state on the server, not in the
# repository, and is left alone.)
REPOSITORY_ROOTS = (
    "ops",
    "sim",
    "scripts",
    "docs",
    "tools",
    "tests",
    "custom_components",
    "homeassistant",
    "zigbee2mqtt",
    "mosquitto",
    "shelly",
    "security",
    "wmbusmeters",
    ".github",
)
REPOSITORY_FILES = {
    "compose.yaml",
    "compose.sim.yaml",
    "compose.bluetooth.yaml",
    "Makefile",
    "CLAUDE.md",
    "README.md",
    ".env.example",
    "pyproject.toml",
    "uv.lock",
    "SECURITY.md",
    "LICENSE",
}

# Named in the documents as something that must not exist, or as an MQTT topic.
NOT_IN_THE_REPOSITORY = {"custom_components/__init__.py"}

FENCE = re.compile(r"^\s*(```|~~~)\s*(\w*)")
# Code in which a `cave` command is checked: inline code and shell blocks. A block of another
# kind (a directory tree, YAML, Python) has words that merely follow the word "cave".
SHELL = {"inline", "sh", "bash", "shell", "console", "zsh"}
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
LINK_DEFINITION = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+.*)?$")
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
SCHEME = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//)")
SEPARATORS = {"|", "||", "&&", ";", ">", ">>", "<", "&"}


def markdown_files() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("*.md")
        if not SKIPPED_DIRECTORIES & set(path.relative_to(ROOT).parts)
    )


def split_document(text: str) -> tuple[list[tuple[int, str]], list[tuple[int, str, str]]]:
    """The prose lines and the code of a document, each with its line number.

    Code is the content of fenced blocks and of inline code spans, with the language of the block
    (`inline` for a span); the spans are cut out of the prose lines, so that a link or a heading
    in an example is not taken for one.
    """
    prose: list[tuple[int, str]] = []
    code: list[tuple[int, str, str]] = []
    fence: str | None = None
    language = ""
    for number, line in enumerate(text.splitlines(), start=1):
        marker = FENCE.match(line)
        if marker:
            if fence is None:
                fence, language = marker[1], marker[2]
            elif fence == marker[1]:
                fence = None
            continue
        if fence:
            code.append((number, line, language))
            continue
        code.extend((number, match[2], "inline") for match in INLINE_CODE.finditer(line))
        prose.append((number, INLINE_CODE.sub("", line)))
    return prose, code


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces as hyphens."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # a link keeps its text
    text = re.sub(r"[`*]|</?[a-z]+>", "", text).lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.strip().replace(" ", "-")


def anchors(text: str) -> set[str]:
    """The anchors of a Markdown document, with GitHub's -1, -2 for repeated headings."""
    found: set[str] = set()
    seen: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        match = None if in_fence else HEADING.match(line)
        if match:
            base = slug(match[2])
            count = seen.get(base, 0)
            seen[base] = count + 1
            found.add(base if count == 0 else f"{base}-{count}")
    return found


def broken_links(path: Path, text: str, root: Path = ROOT) -> list[str]:
    """What is wrong with the relative links of one document, one message per problem."""
    problems: list[str] = []
    prose, _ = split_document(text)
    own_anchors = anchors(text)
    for number, line in prose:
        targets = [match[1] for match in LINK.finditer(line)]
        definition = LINK_DEFINITION.match(line)
        if definition:
            targets.append(definition[1])
        for target in targets:
            if SCHEME.match(target):
                continue
            where = f"{path.relative_to(root)}:{number}: ({target})"
            file_part, _, fragment = target.partition("#")
            if not file_part:
                if fragment and fragment not in own_anchors:
                    problems.append(f"{where} there is no heading with that anchor in this file")
                continue
            destination = (path.parent / file_part.split("?")[0]).resolve()
            if not destination.exists():
                problems.append(f"{where} {destination.relative_to(root.resolve())} does not exist")
            elif (
                fragment
                and destination.suffix == ".md"
                and fragment not in anchors(destination.read_text(encoding="utf-8"))
            ):
                problems.append(f"{where} {destination.name} has no heading with that anchor")
    return problems


def cave_invocations(code: str) -> Iterator[tuple[str, list[str]]]:
    """The ``cave`` commands written in one line of code, each with the words that follow it.

    A word counts as the tool when it is ``./cave``, ``/opt/cave/cave``, or ``cave`` at the start
    or after ``sudo`` or a shell separator (not the user name in ``-u cave``, not the directory in
    ``git -C /opt/cave``, not the word in a sentence). The command is the
    word after it, when that is a plain lower-case word; the words that follow, up to the end of
    the line or the next ``|``, ``&&`` or ``;``, are its arguments.
    """
    try:
        words = shlex.split(code, comments=True, posix=True)
    except ValueError:
        words = code.split()
    for index, word in enumerate(words):
        before = words[index - 1] if index else ""
        if word == "cave":
            # The tool as a bare word follows nothing, `sudo` or a shell separator; after anything
            # else it is a user name (`-u cave`), or the word "cave" in a sentence.
            if before and before not in {"sudo", "$", *SEPARATORS}:
                continue
        elif word != "./cave" and not word.endswith("/cave/cave"):
            continue
        following = words[index + 1 :]
        if not following or not re.fullmatch(r"[a-z][a-z-]*", following[0]):
            continue
        arguments: list[str] = []
        for argument in following[1:]:
            if argument in SEPARATORS:
                break
            arguments.append(argument)
        yield following[0], arguments


def command_options() -> dict[str, set[str]]:
    """Every command of the tool with the options its parser knows."""
    found = discover()
    parser = build_parser(found)
    options: dict[str, set[str]] = {}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                options[name] = {flag for a in sub._actions for flag in a.option_strings}
    return options


def wrong_commands(
    path: Path, text: str, options: dict[str, set[str]], root: Path = ROOT
) -> list[str]:
    """The commands and options of the tool that a document names but the tool does not have."""
    problems: list[str] = []
    _, code = split_document(text)
    for number, line, language in code:
        if language not in SHELL:
            continue
        for command, arguments in cave_invocations(line):
            where = f"{path.relative_to(root)}:{number}: `cave {command}`"
            if command not in options:
                problems.append(f"{where} is not a command; `cave help` lists {sorted(options)}")
                continue
            for argument in arguments:
                if argument.startswith("--"):
                    flag = argument.split("=")[0]
                    if flag not in options[command]:
                        problems.append(
                            f"{where} has no option {flag}; it has {sorted(options[command])}"
                        )
    return problems


def repository_paths(code: str) -> Iterator[str]:
    """The paths of the repository written in one piece of code."""
    for word in re.split(r"[\s'\"=(),;]+", code):
        word = word.removeprefix("./").rstrip(".:,")
        if not word or re.search(r"[<>*{}$|\\]", word):
            continue
        word = re.sub(r"(#.*|:\d+(-\d+)?)$", "", word)
        if ":" in word.rsplit("/", 1)[-1]:  # a container image with its tag, not a path
            continue
        first = word.split("/")[0]
        is_file = word.endswith("/") or "." in word.rsplit("/", 1)[-1]
        if (
            ("/" in word and first in REPOSITORY_ROOTS and is_file) or word in REPOSITORY_FILES
        ) and (word not in NOT_IN_THE_REPOSITORY):
            yield word


def missing_paths(path: Path, text: str, root: Path = ROOT) -> list[str]:
    problems: list[str] = []
    _, code = split_document(text)
    for number, line, _language in code:
        for candidate in repository_paths(line):
            if not (root / candidate).exists():
                problems.append(f"{path.relative_to(root)}:{number}: `{candidate}` does not exist")
    return problems


FILES = markdown_files()
IDS = [str(path.relative_to(ROOT)) for path in FILES]


def test_there_are_documents_to_check() -> None:
    assert {"README.md", "docs/install.md", "docs/concept.md"} <= set(IDS)


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_relative_links_resolve(path: Path) -> None:
    problems = broken_links(path, path.read_text(encoding="utf-8"))
    assert not problems, "\n" + "\n".join(problems)


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_cave_commands_and_options_exist(path: Path) -> None:
    problems = wrong_commands(path, path.read_text(encoding="utf-8"), command_options())
    assert not problems, "\n" + "\n".join(problems)


@pytest.mark.parametrize("path", FILES, ids=IDS)
def test_paths_of_the_repository_exist(path: Path) -> None:
    problems = missing_paths(path, path.read_text(encoding="utf-8"))
    assert not problems, "\n" + "\n".join(problems)


# --- examples that tests run against

FRITZ_HOME_EXAMPLES = (
    ROOT / "tests" / "fritz_home" / "heating.yaml",
    ROOT / "tests" / "fritz_home" / "heating_with_sensors.yaml",
)


def yaml_blocks(text: str) -> list[str]:
    """The contents of the ```yaml blocks of a Markdown text, each ending with a newline."""
    return [match.group(1) for match in re.finditer(r"^```yaml\n(.*?)^```$", text, re.M | re.S)]


@pytest.mark.parametrize("path", FRITZ_HOME_EXAMPLES, ids=lambda path: path.name)
def test_the_pairing_guides_fritz_home_is_the_one_the_tests_run(path: Path) -> None:
    """docs/pairing.md shows the heating.yaml of a home with FRITZ! thermostats only, and of the
    same home with a FRITZ!Smart Control 440 and 350s (work package 19); the tests of
    tests/fritz_home run against these two files. This is the one test that keeps each example
    and its file the same (tests outside tests/docs read no Markdown, see CLAUDE.md)."""
    guide = (ROOT / "docs" / "pairing.md").read_text(encoding="utf-8")
    example = path.read_text(encoding="utf-8")

    assert example in yaml_blocks(guide), (
        f"docs/pairing.md has no yaml block equal to tests/fritz_home/{path.name}"
    )


def test_the_documents_quote_provisionings_bluetooth_line_as_it_is() -> None:
    """Without --bluetooth, provisioning's Bluetooth step prints `adapter <adapters>: left alone`,
    with the adapters as cave-bluetooth names them; for the owner's card that is `hci0 (USB
    8087:0a2a)`, as tests/ops/test_bluetooth.py shows. Every document quotes that line."""
    script = (ROOT / "scripts" / "provision-host.sh").read_text(encoding="utf-8")
    assert 'say "  adapter $adapters: left alone"' in script
    quotes = [
        quote
        for path in sorted((ROOT / "docs").glob("*.md"))
        for quote in re.findall(r"`(adapter [^`]*: left alone)`", path.read_text(encoding="utf-8"))
    ]
    assert len(quotes) >= 3, quotes
    assert set(quotes) == {"adapter hci0 (USB 8087:0a2a): left alone"}


def test_the_bluetooth_guides_way_back_removes_what_provisioning_looks_for() -> None:
    """While its drop-in of bluetooth.service is there, every run of provisioning enables and
    starts the service again, with --bluetooth or without (scripts/provision-host.sh,
    bluetooth_step). So the guide's way to switch Bluetooth off (part 7, way 3) removes exactly
    that file and reloads systemd, or the next provisioning would switch it on again."""
    script = (ROOT / "scripts" / "provision-host.sh").read_text(encoding="utf-8")
    units = re.search(r"^SYSTEM_UNITS=(\S+)$", script, re.M)
    drop_in = re.search(r"^BLUETOOTH_DROP_IN=(\S+)$", script, re.M)
    assert units
    assert drop_in
    assert '[ ! -e "$SYSTEM_UNITS/$BLUETOOTH_DROP_IN" ]' in script
    guide = (ROOT / "docs" / "bluetooth-sensors.md").read_text(encoding="utf-8")
    way = guide.split("3. **Switch the laptop's Bluetooth off**", 1)[1].split("\n4. ", 1)[0]
    commands = [line.strip() for line in way.splitlines()]

    remove = f"sudo rm {units[1]}/{drop_in[1]}"
    assert remove in commands
    assert "sudo systemctl daemon-reload" in commands[commands.index(remove) + 1 :]


def test_the_install_guide_quotes_the_bootstraps_last_lines_as_they_are() -> None:
    """docs/install.md, "The FRITZ!Box user", quotes the last lines of `./cave bootstrap` and the
    reasons that fill them in. Each quoted reason is one the tool or `cave` writes (the
    FRITZ!SmartHome reasons that carry Home Assistant's words are quoted up to them), and each
    quoted last line is the one the command prints, with <reason> for the reason."""
    from cave_ops.commands import bootstrap as command
    from tools import bootstrap as tool

    guide = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
    section = guide.split("### The FRITZ!Box user", 1)[1].split("\n## ", 1)[0]
    reasons = [r for r in re.findall(r"^\| `([^`]+)`", section, re.M) if r != "<reason>"]
    written = [
        *command.PRESENCE_MISSING.values(),
        *tool.SMARTHOME_CAUSES.values(),
        "its entry exists, but",  # followed by Home Assistant's state of the entry
        tool.IGNORED_PROBLEM,
    ]
    assert len(reasons) == len(command.PRESENCE_MISSING) + len(tool.SMARTHOME_CAUSES) + 2
    for reason in reasons:
        assert any(text.startswith(reason) for text in written), reason
    assert set(command.PRESENCE_MISSING.values()) <= set(reasons)
    assert set(tool.SMARTHOME_CAUSES.values()) <= set(reasons)

    last_lines = re.findall(r"^``(.+)``$", section, re.M)
    assert len(last_lines) == 2
    presence, smarthome = last_lines
    # As the command renders them; `cave`'s errors carry the prefix of ops/cave_ops/cli.py.
    assert presence == command.presence_missing("<reason>", "./cave bootstrap")
    cli = (ROOT / "ops" / "cave_ops" / "cli.py").read_text(encoding="utf-8")
    assert 'ctx.warn(f"cave: {error}")' in cli
    assert smarthome == "cave: " + command.smarthome_missing("./cave bootstrap")
    # The line above it, as the tool's closing line renders it.
    stream = io.StringIO()
    out = tool.Output([], stream)
    out.smarthome_problem = "<reason>"
    assert tool.finish(out) == tool.EXIT_SMARTHOME
    closing = stream.getvalue().replace("(no change)", "(...)")
    quoted = re.search(r"which starts\n`([^`]+)`", section)
    assert quoted is not None
    assert closing.startswith(quoted.group(1))


def test_the_guide_says_how_long_bootstrap_can_hold_the_lock() -> None:
    """docs/operations.md, "Which user": the longest run of `cave bootstrap` at its default
    timeout, in whole minutes: the waits for the stack before and after and the tool's limit."""
    from cave_ops.commands import bootstrap as command

    parser = argparse.ArgumentParser()
    command.add_arguments(parser)
    timeout = parser.parse_args([]).timeout
    longest = timeout + (2 * timeout + command.RUN_MARGIN) + timeout
    guide = (ROOT / "docs" / "operations.md").read_text(encoding="utf-8")
    said = re.search(
        r"at most about\s+(\d+)\s+minutes with the default `--timeout` of (\d+) s", guide
    )

    assert said is not None
    assert (int(said.group(1)), float(said.group(2))) == (round(longest / 60), timeout)


# --- the garage door's guide against cave_garage (work package 23)

GARAGE = ROOT / "custom_components" / "cave_garage"
# Where the documents quote what cave_garage says, and the part of each that is about the door.
GARAGE_DOCUMENTS: dict[str, tuple[str, str] | None] = {
    "docs/garage-door.md": None,
    "docs/hardware-acceptance.md": ("## 7. The garage door", "\n## "),
    "docs/dashboard-and-notifications.md": (
        "**The garage door**",
        "**A home with FRITZ! thermostats only**",
    ),
}
# A quote is one of the system's messages when it starts so; the guide also quotes Hörmann and
# Shelly, in German and English, and those quotes are sourced, not checked here.
MESSAGE_STARTS = (
    "The garage door",
    "The Shelly",
    "An arrival",
    "An impulse",
    "The contact",
    "The command",
    "No phone",
    "After a start",
    "Until a person",
    "Home Assistant is still",
    "Closing is not",
)
GARAGE_ENTITY = re.compile(r"\b(?:cover|switch|binary_sensor|button)\.cave_garage_\w+")


def garage_part(path: str) -> str:
    """The part of a document that is about the garage door: from its start to its end, or the
    whole document."""
    text = (ROOT / path).read_text(encoding="utf-8")
    bounds = GARAGE_DOCUMENTS[path]
    if bounds is None:
        return text
    start, end = bounds
    _, found, rest = text.partition(start)
    assert found, f"{path} has no {start!r}"
    assert end in rest, f"{path} has no {end!r} after {start!r}"
    return found + rest.split(end, 1)[0]


def quoted_messages(text: str) -> list[str]:
    """The system's messages quoted in prose ("…"), across line breaks, outside code."""
    prose, _ = split_document(text)
    joined = " ".join(line.strip() for _, line in prose)
    return [q for q in re.findall(r'"([^"]+)"', joined) if q.startswith(MESSAGE_STARTS)]


def message_pieces(quote: str) -> list[str]:
    """The literal pieces of a quoted message: an ellipsis stands for a time, a number or the
    details the code fills in."""
    pieces = [piece.strip() for piece in re.split(r"\(…\)|…", quote)]
    return [piece for piece in pieces if len(piece) >= 8]


def string_constants(path: Path) -> list[str]:
    """Every string literal of a Python file, the literal parts of f-strings included, with
    adjacent literals joined as Python joins them."""
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def garage_texts() -> list[str]:
    import json

    texts = [
        text
        for module in ("logic.py", "runtime.py", "texts.py")
        for text in string_constants(GARAGE / module)
    ]

    def strings(value: object) -> None:
        if isinstance(value, str):
            texts.extend(re.split(r"\{[a-z_]+\}", value))
        elif isinstance(value, dict):
            for item in value.values():
                strings(item)

    strings(json.loads((GARAGE / "translations" / "en.json").read_text(encoding="utf-8")))
    return texts


def missing_pieces(quotes: list[str], texts: list[str]) -> list[str]:
    return [
        f"{piece!r} (from {quote!r})"
        for quote in quotes
        for piece in message_pieces(quote)
        if not any(piece in text for text in texts)
    ]


def test_the_garage_documents_quote_cave_garages_messages_as_they_are() -> None:
    """Every message of the garage door that the guide, the checklist and the notifications page
    quote is one that cave_garage writes, piece by piece around the parts it fills in."""
    texts = garage_texts()
    found = 0
    problems: list[str] = []
    for path in GARAGE_DOCUMENTS:
        quotes = quoted_messages(garage_part(path))
        found += len(quotes)
        problems += [f"{path}: {problem}" for problem in missing_pieces(quotes, texts)]
    assert not problems, "\n" + "\n".join(problems)
    assert found >= 15, found


def test_the_garage_documents_name_cave_garages_entities() -> None:
    """Every entity of the garage door a document names is one of concept section 13.5."""
    const = (GARAGE / "const.py").read_text(encoding="utf-8")
    entities = set(re.findall(r'_ENTITY: Final = "([^"]+)"', const))
    assert len(entities) == 4, entities
    named: set[str] = set()
    for path in GARAGE_DOCUMENTS:
        named |= set(GARAGE_ENTITY.findall(garage_part(path)))
    assert named, "no entity of cave_garage is named"
    assert named <= entities, sorted(named - entities)


def test_the_garage_guides_files_are_valid() -> None:
    """Each garage.yaml of the guide passes the validator that `./cave apply` runs, and is one
    for a door without a light barrier, which is how a real door starts (rule G9)."""
    import yaml

    from custom_components.cave_garage import schema

    blocks = yaml_blocks((ROOT / "docs" / "garage-door.md").read_text(encoding="utf-8"))
    assert len(blocks) == 2
    for block in blocks:
        config = schema.parse(yaml.safe_load(block))
        assert config.light_barrier is False
        assert config.phones
    assert schema.parse(yaml.safe_load(blocks[1])).arrival is not None


def test_the_garage_checks_find_what_is_wrong() -> None:
    texts = ["The garage door was opened because a phone arrived home (", "). This system "]
    good = ["The garage door was opened because a phone arrived home (…). This system"]
    assert missing_pieces(good, texts) == []
    bad = ["The garage door was opened because the phone came home (…)."]
    assert len(missing_pieces(bad, texts)) == 1
    text = 'Say "The Shelly is\ngone", not `"The Shelly x"`, and "Das Tor".\n'
    assert quoted_messages(text) == ["The Shelly is gone"]


def test_yaml_blocks_are_found_whole() -> None:
    text = "x\n```yaml\na: 1\nb: 2\n```\n\n```sh\nls\n```\n```yaml\nc: 3\n```\n"
    assert yaml_blocks(text) == ["a: 1\nb: 2\n", "c: 3\n"]


# --- the cooling guide against cave_cooling and Home Assistant's Midea integration (WP26)

COOLING = ROOT / "custom_components" / "cave_cooling"
# Where the documents quote what cave_cooling says, and the part of each that is about cooling.
COOLING_DOCUMENTS: dict[str, tuple[str, str] | None] = {
    "docs/cooling.md": None,
    "docs/hardware-acceptance.md": ("## 9. Cooling", "\n## "),
    "docs/dashboard-and-notifications.md": ("**Cooling** (only with", "**The summer mode**"),
    "docs/operations.md": ("## Cooling during updates", "\n## "),
}
# A quote is one of cooling's messages when it starts so: each begins with the room's name, which
# the documents write as "…". The guide also quotes Midea, the FRITZ!Box and the Midea
# integration; those quotes are sourced (or checked below against the flow), not checked here.
COOLING_MESSAGE_STARTS = (
    "…: the air conditioner",
    "…: the room sensor",
    "… should cool",
    "… does not cool",
    "… can be reached",
)
COOLING_ENTITY = re.compile(r"\b(?:climate|sensor|binary_sensor|button)\.cave_cooling_[a-z0-9_<>]+")
COOLING_GUIDE = ROOT / "docs" / "cooling.md"
SETUP_PART = ("## 3. Add the unit in Home Assistant", "\n## 4.")
# What the setup names that is Home Assistant's frontend, not the Midea integration's flow.
FRONTEND_NAMES = {
    "Settings",
    "Devices & services",
    "Add integration",
    "Submit",
    "Reconfigure",
}


def document_part(path: str, bounds: tuple[str, str] | None) -> str:
    """The part of a document from ``bounds[0]`` up to ``bounds[1]``, or the whole document."""
    text = (ROOT / path).read_text(encoding="utf-8")
    if bounds is None:
        return text
    start, end = bounds
    _, found, rest = text.partition(start)
    assert found, f"{path} has no {start!r}"
    assert end in rest, f"{path} has no {end!r} after {start!r}"
    return found + rest.split(end, 1)[0]


def cooling_quotes(text: str) -> list[str]:
    prose, _ = split_document(text)
    joined = " ".join(line.strip() for _, line in prose)
    return [q for q in re.findall(r'"([^"]+)"', joined) if q.startswith(COOLING_MESSAGE_STARTS)]


def cooling_pieces(quote: str) -> list[str]:
    """The literal pieces of a quoted message, without the punctuation that joins them to the
    parts the code fills in (the room's name, an entity, a time)."""
    pieces = [piece.strip(" .:;") for piece in re.split(r"\(…\)|…", quote)]
    return [piece for piece in pieces if len(piece) >= 8]


def missing_cooling_pieces(quotes: list[str], texts: list[str]) -> list[str]:
    return [
        f"{piece!r} (from {quote!r})"
        for quote in quotes
        for piece in cooling_pieces(quote)
        if not any(piece in text for text in texts)
    ]


def cooling_guide_rooms() -> list[dict[str, object]]:
    """The rooms of each cooling.yaml in the guide."""
    import yaml

    blocks = [yaml.safe_load(block) for block in yaml_blocks(COOLING_GUIDE.read_text("utf-8"))]
    files = [block for block in blocks if isinstance(block, dict) and "rooms" in block]
    return [room for block in files for room in block["rooms"]]


def test_the_cooling_documents_quote_cave_coolings_messages_as_they_are() -> None:
    """Every message of cooling that the guide, the checklist, the notifications page and the
    operations page quote is one that cave_cooling writes, piece by piece around the parts it
    fills in."""
    texts = [
        text
        for module in ("logic.py", "runtime.py", "texts.py")
        for text in string_constants(COOLING / module)
    ]
    found = 0
    problems: list[str] = []
    for path, bounds in COOLING_DOCUMENTS.items():
        quotes = cooling_quotes(document_part(path, bounds))
        found += len(quotes)
        problems += [f"{path}: {problem}" for problem in missing_cooling_pieces(quotes, texts)]
    assert not problems, "\n" + "\n".join(problems)
    assert found >= 12, found


def test_the_cooling_documents_name_cave_coolings_entities() -> None:
    """Every entity of cave_cooling a document names is one of concept section 14.5, for `<room>`
    or a room of the guide's file."""
    from custom_components.cave_cooling import const

    rooms = ["<room>"] + [str(room["id"]) for room in cooling_guide_rooms()]
    known = {
        make(room)
        for room in rooms
        for make in (
            const.climate_entity,
            const.reason_entity,
            const.problem_entity,
            const.resume_entity,
        )
    }
    named: set[str] = set()
    for path, bounds in COOLING_DOCUMENTS.items():
        named |= set(COOLING_ENTITY.findall(document_part(path, bounds)))
    assert len(named) >= 4, named
    assert named <= known, sorted(named - known)


def test_the_cooling_guides_file_is_valid() -> None:
    """The guide's cooling.yaml passes the validator that `./cave apply` runs, against the FRITZ!
    home's heating.yaml that docs/pairing.md shows, and is the one the guide says to start with:
    a heating room, both schedules, and no silent switch until the checklist has tried it."""
    import yaml

    from custom_components.cave_cooling import schema

    heating = schema.load_heating_rooms(FRITZ_HOME_EXAMPLES[0])
    blocks = [yaml.safe_load(block) for block in yaml_blocks(COOLING_GUIDE.read_text("utf-8"))]
    files = [block for block in blocks if isinstance(block, dict) and "rooms" in block]
    assert len(files) == 1
    config = schema.parse(files[0], heating)
    (room,) = config.rooms
    assert room.unit.startswith("climate.")
    assert room.heating_room is not None
    assert config.heating_room(room.heating_room) is not None
    assert room.schedule
    assert room.quiet_schedule
    assert room.silent_switch is None


def midea_flow_names() -> set[str]:
    """Every name Home Assistant's Midea config flow shows at the pinned version: its step titles,
    menu options, fields, choices and messages, the cloud servers of `midea-local`, and the device
    type the manual form offers."""
    import json
    from importlib.util import find_spec

    from homeassistant.components.midea.device_catalog import MIDEA_DEVICE_NAMES
    from midealocal.cloud import SUPPORTED_CLOUDS

    spec = find_spec("homeassistant")
    assert spec is not None
    assert spec.submodule_search_locations
    package = Path(next(iter(spec.submodule_search_locations)))
    common = json.loads((package / "strings.json").read_text(encoding="utf-8"))
    midea = json.loads(
        (package / "components" / "midea" / "strings.json").read_text(encoding="utf-8")
    )

    def resolve(value: str) -> str:
        reference = re.fullmatch(r"\[%key:([a-z_:]+)%\]", value)
        if reference is None:
            return value
        # "common::config_flow::…" is Home Assistant's own; "component::midea::config::…" the
        # integration's.
        keys = reference.group(1).split("::")
        node: object = common if keys[0] == "common" else midea
        for key in keys if keys[0] == "common" else keys[2:]:
            assert isinstance(node, dict)
            node = node[key]
        assert isinstance(node, str)
        return resolve(node)

    names: set[str] = set()

    def collect(value: object, under: str = "") -> None:
        if isinstance(value, str) and under != "data_description":
            names.add(resolve(value))
        elif isinstance(value, dict):
            for key, item in value.items():
                collect(item, key if key == "data_description" else under)

    collect(midea["config"])
    collect(midea["selector"]["login_mode"])
    names.add("Midea")  # the integration's name in Add integration, from its manifest
    return names | set(SUPPORTED_CLOUDS) | set(MIDEA_DEVICE_NAMES.values())


def test_the_cooling_guides_setup_names_what_the_config_flow_shows() -> None:
    """Each field, step, menu option and choice the setup names in bold exists in Home Assistant's
    Midea config flow at the pinned version (or is the frontend's own); a bold phrase that ends
    in "." or ":" leads a paragraph, and "not confirmed" marks what no source settles."""
    names = midea_flow_names()
    part = document_part("docs/cooling.md", SETUP_PART)
    prose, _ = split_document(part)
    joined = " ".join(line.strip() for _, line in prose)
    bold = re.findall(r"\*\*(.+?)\*\*", joined)
    ui = [b for b in bold if not b.endswith((".", ":")) and b != "not confirmed"]
    assert len(ui) >= 25, ui
    unknown = sorted({b for b in ui if b not in names | FRONTEND_NAMES})
    assert not unknown, unknown
    # The flow's own messages quoted in the setup, word for word, without the error code the flow
    # appends to some.
    messages = {name.removesuffix(" (err {error_code})") for name in names}
    quoted = [q for q in re.findall(r'"([^"]+)"', joined) if q[0].isupper() and len(q) > 20]
    assert len(quoted) >= 6, quoted
    assert [q for q in quoted if q not in messages] == []


def test_the_cooling_guides_setup_is_the_pinned_versions() -> None:
    """The setup states the Home Assistant and midea-local versions it was read at, and links
    their sources at those versions: a version change in uv.lock fails here, so that the setup is
    read again against the new flow."""
    import tomllib

    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    versions = {package["name"]: package["version"] for package in lock["package"]}
    ha, midea_local = versions["homeassistant"], versions["midea-local"]
    guide = COOLING_GUIDE.read_text(encoding="utf-8")
    part = document_part("docs/cooling.md", SETUP_PART)
    assert f"Home Assistant {ha} with `midea-local` {midea_local}" in part
    assert set(re.findall(r"home-assistant/core/blob/([^/]+)/", guide)) == {ha}
    assert set(re.findall(r"midea-local/blob/v([^/]+)/", guide)) == {midea_local}


def test_the_cooling_guides_cloud_choices_are_the_flows() -> None:
    """What the guide says the login offers: the preset account by default, on NetHome Plus, the
    server field's default NetHome Plus, and SmartHome among the servers."""
    import inspect

    from homeassistant.components.midea import config_flow
    from midealocal.cloud import SUPPORTED_CLOUDS, get_default_cloud, get_preset_account_cloud

    assert get_default_cloud() == "NetHome Plus"
    assert get_preset_account_cloud()["cloud_name"] == "NetHome Plus"
    assert "SmartHome" in SUPPORTED_CLOUDS
    auth = inspect.getsource(config_flow.MideaConfigFlow.async_step_auth_method)
    assert "default=LOGIN_MODE_PRESET" in auth
    manual = inspect.getsource(config_flow.MideaConfigFlow.async_step_manually)
    assert "self._check_cloud_login()" in manual  # an empty token: the preset account only
    guide = " ".join(COOLING_GUIDE.read_text(encoding="utf-8").split())
    for sentence in (
        "The form's default is **NetHome Plus**",
        "the default: an account built into `midea-local` on the cloud **NetHome Plus**",
        "For MSmartHome that is **SmartHome**",
        "asks only the preset account, never yours",
    ):
        assert sentence in guide, sentence


def test_the_cooling_checks_find_what_is_wrong() -> None:
    texts = ["Bad: the air conditioner (", ") cannot be reached since ", ". Nothing is sent"]
    good = ["…: the air conditioner (…) cannot be reached since …. Nothing is sent"]
    assert missing_cooling_pieces(good, texts) == []
    bad = ["…: the air conditioner (…) is gone since …."]
    assert len(missing_cooling_pieces(bad, texts)) == 1
    text = 'Say "…: the air conditioner\nstopped", not `"…: the x"`, and "Air Conditioner".\n'
    assert cooling_quotes(text) == ["…: the air conditioner stopped"]


# --- the checkers, on documents that are wrong

DOCUMENT = """\
# Guide

See [the demo](demo.md), [a heading](#a-heading--with-punctuation), [there](other.md#second-part),
[gone](gone.md), [bad anchor](#nope), [outside](https://example.com/x), [mail](mailto:a@b.c)
and `[not a link](nowhere.md)`.

## A heading — with punctuation

```sh
sudo -u cave ./cave frobnicate --now
./cave demo down --timeout 5 --bogus
cave init | tee log
cat scripts/provision-host.sh docs/gone.md
```

Run `cave bootstrap`, then `/opt/cave/cave status`, but `cave` alone is the tool,
`sudo -u cave editor /opt/cave/.env` has a user name, `git -C /opt/cave fsck` a directory,
and `a state that cave does not know` a sentence.
"""


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    (tmp_path / "docs").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "provision-host.sh").write_text("#!/bin/sh\n")
    (tmp_path / "docs" / "demo.md").write_text("# Demo\n")
    (tmp_path / "docs" / "other.md").write_text("# Other\n\n## Second part\n\n## Second part\n")
    (tmp_path / "docs" / "guide.md").write_text(DOCUMENT)
    return tmp_path


def test_checker_finds_broken_links(tree: Path) -> None:
    path = tree / "docs" / "guide.md"
    problems = broken_links(path, path.read_text(), tree)
    assert len(problems) == 2, problems
    assert any("gone.md" in problem and "does not exist" in problem for problem in problems)
    assert any("(#nope)" in problem for problem in problems)


def test_checker_finds_commands_and_options_that_do_not_exist(tree: Path) -> None:
    path = tree / "docs" / "guide.md"
    options = {"demo": {"--timeout", "--data"}, "init": set(), "bootstrap": set(), "status": set()}
    problems = wrong_commands(path, path.read_text(), options, tree)
    assert len(problems) == 2, problems
    assert any("`cave frobnicate` is not a command" in problem for problem in problems)
    assert any("`cave demo` has no option --bogus" in problem for problem in problems)


def test_checker_finds_paths_that_do_not_exist(tree: Path) -> None:
    path = tree / "docs" / "guide.md"
    problems = missing_paths(path, path.read_text(), tree)
    assert problems == [f"docs/guide.md:{13}: `docs/gone.md` does not exist"]


def test_the_real_tool_has_the_commands_the_guides_use() -> None:
    options = command_options()
    assert {"init", "up", "apply", "bootstrap", "demo", "help"} <= set(options)
    assert "--timeout" in options["demo"]


def test_anchors_follow_githubs_rules() -> None:
    text = "# A — b\n\n## Same\n\n## Same\n\n```\n# not a heading\n```\n\n### `code` and *more*\n"
    assert anchors(text) == {"a--b", "same", "same-1", "code-and-more"}


# --- the window reminder's texts and examples against cave_heating (work package 39)

# Where the documents quote what the window reminder says. tests/cave_heating/
# test_window_reminder.py asserts that the module sends exactly these texts, built here from its
# constants, so a text changed in the module or in a document fails one of the two.
WINDOW_REMINDER_DOCUMENTS = (
    "custom_components/cave_heating/README.md",
    "docs/dashboard-and-notifications.md",
)


def window_reminder_texts() -> list[str]:
    from custom_components.cave_heating.window_reminder import (
        ASK,
        CLOSE,
        LAST,
        SNOOZE_TITLE,
        STOP_TITLE,
        TITLE,
    )

    outside = ", and it is 3 °C outside"
    return [
        TITLE,
        "cave_heating_window_<room id>",
        "cave_heating_windows_away",
        f"Bad: a window has been open for 20 minutes, since 07:12{outside}. {CLOSE}",
        LAST,
        f"Bad: a window has been open since at least 07:12, when Home Assistant started{outside}. "
        f"{CLOSE}",
        f"Bad: the thermostat noticed an open window at 07:12, 20 minutes ago{outside}. {ASK}",
        "A window is still open: Badezimmer since 07:12, Bad since 09:40.",
        SNOOZE_TITLE,  # the buttons (work package 41)
        STOP_TITLE,
    ]


@pytest.mark.parametrize("path", WINDOW_REMINDER_DOCUMENTS)
def test_the_documents_quote_the_window_reminders_texts_as_it_sends_them(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    missing = [quote for quote in window_reminder_texts() if quote not in text]
    assert not missing, f"{path} does not quote: {missing}"


def window_guess_texts() -> list[str]:
    """What the guess from the room sensor says (work package 56), built from the module's
    constants; tests/cave_heating/test_window_guess.py asserts that it sends exactly this text."""
    from custom_components.cave_heating.window_guess import ASK, TITLE

    return [
        TITLE,
        "Bad: the air in the room has become drier, its dew point 1.2 K lower than 52 minutes "
        f"ago, as when a window is open, and it is 3 °C outside. {ASK}",
    ]


@pytest.mark.parametrize("path", WINDOW_REMINDER_DOCUMENTS)
def test_the_documents_quote_the_window_guess_as_it_is_sent(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
    missing = [quote for quote in window_guess_texts() if quote not in text]
    assert not missing, f"{path} does not quote: {missing}"


def test_the_pairing_guides_window_reminder_examples_are_valid() -> None:
    """The guide's two blocks for the window reminder, put into the FRITZ! home it shows, pass the
    validator that `./cave apply` runs, and cover the bathroom and a room without a thermostat."""
    import yaml

    from custom_components.cave_heating.schema import parse

    blocks = [
        yaml.safe_load(block)
        for block in yaml_blocks((ROOT / "docs" / "pairing.md").read_text(encoding="utf-8"))
    ]
    examples = [block for block in blocks if isinstance(block, dict) and "window_reminder" in block]
    assert len(examples) == 2
    home = yaml.safe_load(FRITZ_HOME_EXAMPLES[0].read_text(encoding="utf-8"))
    reminder: dict[str, object] = {}
    for example in examples:
        reminder.update(example["window_reminder"] or {})
        for room in example.get("rooms", []):
            home["rooms"] = [room if old["id"] == room["id"] else old for old in home["rooms"]]
    config = parse({**home, "window_reminder": reminder})
    assert config.window_reminder is not None
    assert [other.id for other in config.window_reminder.other_rooms] == ["main_bathroom"]
    assert [room.windows for room in config.rooms if room.id == "bathroom"] == [
        ("binary_sensor.bad_fenster_window",)
    ]


# --- the mould guard's texts and example against cave_heating (work package 43)

MOULD_DOCUMENTS = (
    "docs/concept.md",
    "custom_components/cave_heating/README.md",
    "docs/dashboard-and-notifications.md",
)


def mould_texts() -> list[str]:
    """What the guard says for the documents' example: a bedroom at 17.5 °C and 64 % with 2 °C
    outside for two hours, then 55 %; the protection's ending, and the assumed outdoor part."""
    from datetime import UTC, datetime, timedelta

    from custom_components.cave_heating.mould import (
        TITLE,
        MouldConfig,
        MouldGuard,
        assess,
    )

    start = datetime(2026, 1, 15, 6, tzinfo=UTC)
    guard = MouldGuard(MouldConfig(), {"bedroom": "Schlafzimmer"}, timedelta(hours=3))

    def feed(humidity: float, outdoor: float | None, at: datetime) -> list[str]:
        guard.observe("bedroom", assess(17.5, humidity, outdoor, month=1, factor=0.70), at)
        return [message.message for message in guard.step(at) if message.message]

    feed(64, 2.0, start)
    (high,) = feed(64, 2.0, start + timedelta(hours=2))
    (over,) = feed(55, 2.0, start + timedelta(hours=3))
    guard.switch_on = True
    feed(64, None, start + timedelta(hours=4))
    (protected,) = feed(64, None, start + timedelta(hours=6))
    ending = "the mould protection heats it to at least 16 °C until the risk is low."
    assumed = "an assumed -4.1 °C outside"
    assert protected.endswith(ending)
    assert assumed in protected
    return [TITLE, "cave_heating_mould_<room id>", high, over, ending, assumed]


@pytest.mark.parametrize("path", MOULD_DOCUMENTS)
def test_the_documents_quote_the_mould_guards_texts_as_it_sends_them(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split()).replace("> ", "")
    missing = [quote for quote in mould_texts() if quote not in text]
    assert not missing, f"{path} does not quote: {missing}"


def test_the_concepts_mould_example_is_valid() -> None:
    """The example of concept section 5.12 passes the validator that `./cave apply` runs: the
    bedroom takes part, the kitchen says no."""
    import yaml

    from custom_components.cave_heating.schema import parse

    blocks = [
        yaml.safe_load(block)
        for block in yaml_blocks((ROOT / "docs" / "concept.md").read_text(encoding="utf-8"))
    ]
    (example,) = [block for block in blocks if isinstance(block, dict) and block.get("mould")]
    config = parse({"version": 1, **example})
    assert config.mould is not None
    assert config.mould.surface_factor == 0.70
    assert [room.id for room in config.rooms if room.mould_guarded] == ["bedroom"]


# --- rooms without a thermostat (work package 51)


def watched_ending() -> str:
    """How the guard's notification for a room of ``watched_rooms`` ends, with the switch on."""
    from datetime import UTC, datetime, timedelta

    from custom_components.cave_heating.mould import MouldConfig, MouldGuard, assess

    start = datetime(2026, 1, 15, 6, tzinfo=UTC)
    guard = MouldGuard(MouldConfig(), {"hallway": "Flur"}, timedelta(hours=3), {"hallway"})
    guard.switch_on = True
    texts: list[str] = []
    for at in (start, start + timedelta(hours=2)):
        guard.observe("hallway", assess(17.5, 64, 2.0, month=1, factor=0.70), at)
        texts += [message.message for message in guard.step(at) if message.message]
    (text,) = texts
    ending = "and warm it to at least 16 °C by other means: the heating has no thermostat in it."
    assert text.endswith(ending)
    return ending


@pytest.mark.parametrize("path", MOULD_DOCUMENTS)
def test_the_documents_quote_a_watched_rooms_mould_text_as_it_is_sent(path: str) -> None:
    text = " ".join((ROOT / path).read_text(encoding="utf-8").split()).replace("> ", "")
    assert watched_ending() in text


def test_the_concepts_watched_rooms_examples_are_valid() -> None:
    """Both examples of concept sections 5.1 and 5.12 with ``watched_rooms`` pass the validator
    that `./cave apply` runs, and the hallway is watched by the guard where it is configured."""
    import yaml

    from custom_components.cave_heating.schema import parse

    blocks = [
        yaml.safe_load(block)
        for block in yaml_blocks((ROOT / "docs" / "concept.md").read_text(encoding="utf-8"))
    ]
    examples = [block for block in blocks if isinstance(block, dict) and "watched_rooms" in block]
    assert len(examples) == 2
    for example in examples:
        config = parse({"version": 1, **example})
        assert [room.id for room in config.watched_rooms] == ["hallway"]
        assert config.watched_rooms[0].mould_guarded
        assert "hallway" not in [room.id for room in config.rooms]


# --- The laundry (work package 55) -------------------------------------------------------------

LAUNDRY_DOCUMENTS = (
    ROOT / "docs" / "laundry.md",
    ROOT / "custom_components" / "cave_laundry" / "README.md",
)
LAUNDRY_ENTITY = re.compile(r"\b(?:sensor|button|binary_sensor)\.cave_laundry_[a-z0-9_<>]+")


def test_the_laundry_guides_files_are_valid() -> None:
    """Each laundry.yaml the guide and the README show passes the validator `./cave apply`
    runs."""
    import yaml

    from custom_components.cave_laundry import schema

    for path in LAUNDRY_DOCUMENTS:
        blocks = yaml_blocks(path.read_text(encoding="utf-8"))
        assert blocks, path
        for block in blocks:
            config = schema.parse(yaml.safe_load(block))
            assert config.machines


def test_the_laundry_documents_name_its_entities_and_quote_its_texts() -> None:
    """The entities the documents name are those of concept section 17.4, and the texts of the
    README's table are what the rules write, piece by piece around the parts they fill in."""
    entities = {
        "sensor.cave_laundry_<id>",
        "button.cave_laundry_<id>_emptied",
        "binary_sensor.cave_laundry_<id>_problem",
        "binary_sensor.cave_laundry_<id>_care_<entry>",
        "button.cave_laundry_<id>_care_<entry>_done",
    }
    concept = (ROOT / "docs" / "concept.md").read_text(encoding="utf-8")
    assert entities <= set(LAUNDRY_ENTITY.findall(concept))
    for path in LAUNDRY_DOCUMENTS:
        named = set(LAUNDRY_ENTITY.findall(path.read_text(encoding="utf-8")))
        assert named <= entities, (path, sorted(named - entities))
    texts = [
        text
        for module in ("logic.py", "texts.py")
        for text in string_constants(ROOT / "custom_components" / "cave_laundry" / module)
    ]
    readme = (ROOT / "custom_components" / "cave_laundry" / "README.md").read_text("utf-8")
    table = readme[readme.index("## Notifications") : readme.index("The id is")]
    quotes = re.findall(r"\| `([^`]+)`", table)
    assert len(quotes) >= 5, quotes
    pieces = [
        piece
        for quote in quotes
        for piece in re.split(
            r"Waschmaschine|Trockner|\d[\d.:]* ?(?:h|min|kWh|W)?\b|energy not known|\(|\)", quote
        )
        if len(piece.strip(" ,.")) > 3
    ]
    missing = [p for p in pieces if not any(p.strip(" ,.") in text for text in texts)]
    assert missing == [], missing


# --- the simpler dashboard's guide (work package 68)

DASHBOARD_GUIDE = ROOT / "docs" / "dashboard-and-notifications.md"


def test_the_guide_says_how_to_hide_home_assistants_own_dashboards() -> None:
    """The step is the guide's, not code: it names the settings a person changes, and that
    nothing is deleted."""
    text = DASHBOARD_GUIDE.read_text(encoding="utf-8")
    start = text.index("### Hiding Home Assistant's own dashboards\n")
    section = " ".join(text[start : text.index("\n## ", start)].split())
    for setting in (
        "**Show in sidebar**",
        "**Dashboard**",
        "**Change the order and hide items from the sidebar**",
        "**Overview**",
        "**Map**",
        "Nothing is deleted",
    ):
        assert setting in section, setting


def test_the_plans_example_and_the_guides_block_are_valid() -> None:
    """``homeassistant/plan.example.yaml`` and the guide's block pass the validator that
    ``./cave apply`` runs, in a home with the rooms and the lamp they name."""
    import yaml

    from tools import lamps, plan

    text = DASHBOARD_GUIDE.read_text(encoding="utf-8")
    blocks = [yaml.safe_load(block) for block in yaml_blocks(text)]
    examples = [block for block in blocks if isinstance(block, dict) and "floors" in block]
    examples.append(yaml.safe_load((ROOT / "homeassistant" / "plan.example.yaml").read_text()))
    assert len(examples) == 2
    for example in examples:
        named = {
            room["id"]: True
            for floor in example["floors"]
            for room in floor["rooms"]
            if "id" in room
        }
        found = plan.parse(
            example,
            lamps.Heating(rooms=named),
            ("reading_lamp",),
            ("dryer",),
            edited=True,
            has_tv=True,
            cameras=("hall",),
        )
        assert [place.id for floor in found.floors for place in floor.lamps] == ["reading_lamp"]
        assert [place.id for floor in found.floors for place in floor.machines] == ["dryer"]
        assert [place.id for floor in found.floors for place in floor.cameras] == ["hall"]


# --- The expected parcels (work package 72) -----------------------------------------------------


def test_the_parcels_guides_file_is_valid() -> None:
    """The parcels.yaml the guide shows passes the validator `./cave apply` runs, and the senders
    the guide lists are the ones read."""
    import yaml

    from custom_components.cave_parcels import parser, schema

    guide = (ROOT / "docs" / "parcels.md").read_text(encoding="utf-8")
    (block,) = yaml_blocks(guide)
    assert schema.parse(yaml.safe_load(block)).mailbox == "sensor.parcel_mailbox"
    assert set(re.findall(r"`([a-z.-]+@[a-z.]+)`", guide)) == set(parser.SENDERS)


# --- The bin days (work package 81) -------------------------------------------------------------


def test_the_bins_guides_file_is_valid() -> None:
    """The bins.yaml the guide shows passes the validator `./cave apply` runs."""
    from custom_components.cave_bins import schema

    guide = (ROOT / "docs" / "bins.md").read_text(encoding="utf-8")
    block, form = yaml_blocks(guide)
    found = schema.load_text(block)
    assert [item.id for item in found.bins] == ["paper", "organic", "garden"]
    assert found.bins[-1].seasonal
    assert found.form is None
    with_form = schema.load_text(block + form).form
    assert with_form is not None
    assert with_form.addition == "b"


# --- The official weather warnings (work package 83) --------------------------------------------


def test_the_weather_warnings_guides_file_is_valid() -> None:
    """The dwd.yaml the guide shows passes the validator `./cave apply` runs."""
    from custom_components.cave_dwd import schema

    guide = (ROOT / "docs" / "weather-warnings.md").read_text(encoding="utf-8")
    block, with_pollen = yaml_blocks(guide)
    found = schema.load_text(with_pollen).pollen
    assert found == schema.PollenConfig(11, ("hazel", "alder"))
    assert schema.load_text(block).recipients == (
        "notify.mobile_app_pixel_8",
        "notify.mobile_app_sm_a556b",
    )


def test_the_batteries_example_of_the_guide_is_valid() -> None:
    """The batteries.yaml the guide shows passes the validator `./cave apply` runs."""
    from custom_components.cave_batteries import schema

    guide = (ROOT / "docs" / "dashboard-and-notifications.md").read_text(encoding="utf-8")
    section = guide.split("### When a battery will be low")[1].split("\n### ")[0]
    (block,) = yaml_blocks(section)

    assert len(schema.load_text(block).types) == 2
