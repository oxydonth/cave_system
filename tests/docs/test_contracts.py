"""The contracts of the concept against the code (tests/docs/contracts.py).

``--check`` runs here on the real concept and the real code, in a process of its own (work package
61, D13). The other tests read a made-up concept and made-up code, and show that a name missing on
either side gets its row: each takes one name away and looks for exactly that row. The table of
the ``timing:`` keys in concept section 5.1 is compared with the code and with the sentences of
section 5 (D10).
"""

from __future__ import annotations

import importlib
import inspect
import re
import subprocess
import sys
from dataclasses import fields
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from cave_ops import integrations
from custom_components.cave_heating import schema
from tests.docs import contracts

CONCEPT = """\
# A made-up concept

**Contract sections.** The script reads this list.

- 4.1 Runtime services
- 4.2 Code and state are separate
- 4.4 The `cave` command
- 5.1 Configuration
- 5.2 Entities
- 13.5 Garage door: configuration and entities

## 4. Architecture

Not a contract: `CAVE_ABOVE_THE_CONTRACTS` and `sensor.cave_above_the_contracts`.

### 4.1 Runtime services

| Service | Role |
|---|---|
| `homeassistant` | The brain. |
| `broker` | Carries the messages. |

### 4.2 Code and state are separate

The state is in `CAVE_DATA`, and the broker listens where `CAVE_BROKER_PORT=1883` says.

### 4.3 Repository layout

`CAVE_ONLY_IN_THE_LAYOUT` and `switch.cave_only_in_the_layout` are no contract either.

### 4.4 The `cave` command

- **`up`, `down`.** Start and stop.
- **`device-check`.** Looks at the devices, not at `every` other thing.

## 5. Heating

### 5.1 Configuration

```yaml
version: 1
rooms:
  - id: attic
    thermostats:
      - entity: climate.attic
defaults:
  comfort_temperature: 21
```

- `sensor.cave_attention_battery` is read by the dashboard.
- A thermostat is a `climate` entity, its mode is `heat` or `off`, and `frost_protection` is a
  value of it.

| Key | Meaning |
|---|---|
| `window_delay` | How long a window is open. |
| `slow` | A slow thermostat, as `slow: true` says. |
| `timing:`, `settle_time` | The timing block. |

### 5.2 Entities

| Entity | Purpose |
|---|---|
| `climate.cave_<room>` | The room. |
| `sensor.cave_<room>_reason` | Why the room heats. |
| `switch.cave_guard` | The guard. |

`cave_heating.reload` reads the file again. A notification's button sends
`CAVE_HEATING_SNOOZE:<room>`; the texts are in `cave_notifications.yaml`.

## 13. Garage door

### 13.5 Configuration and entities

| Key | Meaning |
|---|---|
| `relay` | The relay, a `switch`. |
| `travel_time` | Seconds. Per phone its `entity`. |

**The entities** belong to one device:

| Entity | Purpose |
|---|---|
| `cover.cave_garage_door` | The door, with the attribute `last_impulse`. |

Its notifications go through `script.cave_notify`.
"""

CODE = {
    "compose.yaml": """\
services:
  homeassistant:
    volumes:
      - ${CAVE_DATA}/homeassistant:/config
  broker:
    ports:
      - "${CAVE_BROKER_PORT}:1883"
""",
    "compose.sim.yaml": """\
services:
  broker:
    profiles: !reset []
""",
    ".env.example": "CAVE_DATA=/var/lib/cave\n",
    "ops/cave_ops/commands/up.py": '"""Start."""\n',
    "ops/cave_ops/commands/down.py": '"""Stop."""\n',
    "ops/cave_ops/commands/device_check.py": '"""Look at the devices."""\n',
    "ops/cave_ops/commands/_shared.py": '"""No command: shared by two."""\n',
    "custom_components/cave_heating/schema.py": '''\
"""Reads heating.yaml. CAVE_ONLY_IN_A_DOCUMENTATION_STRING is not a name of the code."""

from dataclasses import dataclass, fields
from typing import Final


@dataclass(frozen=True)
class Timing:
    settle_time: int = 60


_TOP_KEYS = {"version", "rooms", "defaults", "timing"}
_DEFAULT_KEYS = {"comfort_temperature"}
_ROOM_KEYS: Final = _DEFAULT_KEYS | {"id", "thermostats", "window_delay"}
_THERMOSTAT_KEYS = frozenset({"entity", "slow"})
_TIMING_KEYS = {item.name for item in fields(Timing)}
''',
    "custom_components/cave_heating/const.py": """\
PREFIX = "CAVE_HEATING_"
SNOOZE = f"{PREFIX}SNOOZE"
GUARD = "switch.cave_guard"
OWN_ENTITIES = "sensor.cave_"
""",
    # What the made-up run registers (see ``registered``).
    "registered.txt": (
        "climate.cave_attic\nsensor.cave_attic_reason\nswitch.cave_guard\ncover.cave_garage_door\n"
    ),
    "custom_components/cave_heating/services.yaml": "reload:\n  name: Reload\n",
    "custom_components/cave_garage/schema.py": """\
_KEYS = {"relay", "travel_time"}
_PHONE_KEYS = {"entity"}
""",
    "custom_components/cave_garage/const.py": 'DOOR = "cover.cave_garage_door"\n',
    "homeassistant/packages/cave_notifications.yaml": """\
script:
  cave_notify:
    sequence: []
template:
  - sensor:
      - name: Cave attention battery
""",
}


def tree(root: Path, concept: str = CONCEPT, code: dict[str, str | None] | None = None) -> Path:
    """The made-up repository; ``code`` replaces a file, or with ``None`` leaves it out."""
    files = {**CODE, contracts.CONCEPT.as_posix(): concept, **(code or {})}
    for name, text in files.items():
        if text is not None:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    return root


IDS = {"room": {"attic"}}


def registered(root: Path) -> tuple[list[contracts.Name], dict[str, set[str]]]:
    """The made-up run."""
    file = root / "registered.txt"
    lines = file.read_text(encoding="utf-8").split() if file.is_file() else []
    return [contracts.Name("entity", line, "run") for line in lines], IDS


def rows_of(root: Path) -> list[contracts.Row]:
    concept = contracts.concept_names((root / contracts.CONCEPT).read_text(encoding="utf-8"))
    names, ids = registered(root)
    return contracts.compare(concept, contracts.repository_names(root) + names, ids)


def differing(root: Path) -> set[tuple[str, str, str]]:
    """The rows of the made-up repository that are on one side only."""
    rows = rows_of(root)
    return {(row.kind, row.name, row.status) for row in contracts.differences(rows)}


def without(text: str, part: str) -> str:
    assert part in text, part
    return text.replace(part, "")


def test_names_on_both_sides_make_no_difference(tmp_path: Path) -> None:
    rows = rows_of(tree(tmp_path))

    assert contracts.differences(rows) == []
    assert {(row.kind, row.name) for row in rows} == {
        ("Compose service", "homeassistant"),
        ("Compose service", "broker"),
        ("command", "up"),
        ("command", "down"),
        ("command", "device-check"),
        ("name in capitals", "CAVE_DATA"),
        ("name in capitals", "CAVE_BROKER_PORT"),
        ("name in capitals", "CAVE_HEATING_SNOOZE"),
        ("key of heating.yaml", "version"),
        ("key of heating.yaml", "rooms"),
        ("key of heating.yaml", "id"),
        ("key of heating.yaml", "thermostats"),
        ("key of heating.yaml", "entity"),
        ("key of heating.yaml", "defaults"),
        ("key of heating.yaml", "comfort_temperature"),
        ("key of heating.yaml", "window_delay"),
        ("key of heating.yaml", "slow"),
        ("key of heating.yaml", "timing"),
        ("key of heating.yaml", "settle_time"),
        ("key of garage.yaml", "relay"),
        ("key of garage.yaml", "travel_time"),
        ("key of garage.yaml", "entity"),
        ("entity", "climate.cave_<room>"),
        ("entity", "sensor.cave_<room>_reason"),
        ("entity", "switch.cave_guard"),
        ("entity", "cover.cave_garage_door"),
        ("entity", "script.cave_notify"),
        ("entity", "sensor.cave_attention_battery"),
        ("action", "cave_heating.reload"),
    }


HEATING = "custom_components/cave_heating/"
GARAGE = "custom_components/cave_garage/"


@pytest.mark.parametrize(
    ("file", "old", "new", "missing"),
    [
        ("compose.yaml", "${CAVE_BROKER_PORT}", "1883", {("name in capitals", "CAVE_BROKER_PORT")}),
        ("ops/cave_ops/commands/device_check.py", None, None, {("command", "device-check")}),
        (
            HEATING + "schema.py",
            ', "window_delay"',
            "",
            {("key of heating.yaml", "window_delay")},
        ),
        (
            HEATING + "schema.py",
            "settle_time: int = 60",
            "pass",
            {("key of heating.yaml", "settle_time")},
        ),
        (
            HEATING + "schema.py",
            "_TIMING_KEYS = {item.name for item in fields(Timing)}\n",
            "",
            {("key of heating.yaml", "settle_time")},
        ),
        (GARAGE + "schema.py", '"relay", ', "", {("key of garage.yaml", "relay")}),
        (
            HEATING + "schema.py",
            '_DEFAULT_KEYS = {"comfort_temperature"}',
            "_DEFAULT_KEYS = {*()}",
            {("key of heating.yaml", "comfort_temperature")},
        ),
        (
            HEATING + "const.py",
            'SNOOZE = f"{PREFIX}SNOOZE"\n',
            "",
            {("name in capitals", "CAVE_HEATING_SNOOZE")},
        ),
        (
            "registered.txt",
            "sensor.cave_attic_reason\n",
            "",
            {("entity", "sensor.cave_<room>_reason")},
        ),
        ("registered.txt", "switch.cave_guard\n", "", {("entity", "switch.cave_guard")}),
        (
            "registered.txt",
            "cover.cave_garage_door\n",
            "",
            {("entity", "cover.cave_garage_door")},
        ),
        (HEATING + "services.yaml", None, None, {("action", "cave_heating.reload")}),
        (
            "homeassistant/packages/cave_notifications.yaml",
            None,
            None,
            {("entity", "script.cave_notify"), ("entity", "sensor.cave_attention_battery")},
        ),
    ],
)
def test_a_name_missing_in_the_code_has_its_row(
    tmp_path: Path, file: str, old: str | None, new: str | None, missing: set[tuple[str, str]]
) -> None:
    """``old`` becomes ``new`` in one file of the code, or the file is left out."""
    changed = None
    if old is not None and new is not None:
        assert old in CODE[file]
        changed = CODE[file].replace(old, new)

    root = tree(tmp_path, code={file: changed})

    assert differing(root) == {(*row, "concept only") for row in missing}


def test_a_service_missing_in_the_compose_files_has_its_row(tmp_path: Path) -> None:
    compose = without(
        CODE["compose.yaml"], '  broker:\n    ports:\n      - "${CAVE_BROKER_PORT}:1883"\n'
    )

    # In one of the two files it is still a service of the code.
    assert differing(tree(tmp_path / "one", code={"compose.yaml": compose})) == {
        ("name in capitals", "CAVE_BROKER_PORT", "concept only")
    }
    root = tree(tmp_path / "both", code={"compose.yaml": compose, "compose.sim.yaml": None})
    assert differing(root) == {
        ("Compose service", "broker", "concept only"),
        ("name in capitals", "CAVE_BROKER_PORT", "concept only"),
    }


@pytest.mark.parametrize(
    ("part", "extra"),
    [
        ("| `broker` | Carries the messages. |\n", {("Compose service", "broker")}),
        ("`CAVE_BROKER_PORT=1883`", {("name in capitals", "CAVE_BROKER_PORT")}),
        (
            "- **`device-check`.** Looks at the devices, not at `every` other thing.\n",
            {("command", "device-check")},
        ),
        ("`up`, ", {("command", "up")}),
        ("defaults:\n  comfort_temperature: 21\n", None),
        (
            "| `window_delay` | How long a window is open. |\n",
            {("key of heating.yaml", "window_delay")},
        ),
        (
            "| `slow` | A slow thermostat, as `slow: true` says. |\n",
            {("key of heating.yaml", "slow")},
        ),
        ("`timing:`, ", {("key of heating.yaml", "timing")}),
        (", `settle_time`", {("key of heating.yaml", "settle_time")}),
        ("`sensor.cave_attention_battery`", {("entity", "sensor.cave_attention_battery")}),
        ("| `relay` | The relay, a `switch`. |\n", {("key of garage.yaml", "relay")}),
        ("`entity`", {("key of garage.yaml", "entity")}),
        ("| `switch.cave_guard` | The guard. |\n", {("entity", "switch.cave_guard")}),
        (
            "| `sensor.cave_<room>_reason` | Why the room heats. |\n",
            {("entity", "sensor.cave_attic_reason")},
        ),
        ("`script.cave_notify`", {("entity", "script.cave_notify")}),
        ("`cave_heating.reload`", {("action", "cave_heating.reload")}),
        ("`CAVE_HEATING_SNOOZE:<room>`", {("name in capitals", "CAVE_HEATING_SNOOZE")}),
    ],
)
def test_a_name_missing_in_the_concept_has_its_row(
    tmp_path: Path, part: str, extra: set[tuple[str, str]] | None
) -> None:
    if extra is None:
        extra = {
            ("key of heating.yaml", "defaults"),
            ("key of heating.yaml", "comfort_temperature"),
        }

    root = tree(tmp_path, concept=without(CONCEPT, part))

    assert differing(root) == {(*row, "code only") for row in extra}


def test_a_name_outside_the_contract_sections_is_not_read() -> None:
    names = {name.name for name in contracts.concept_names(CONCEPT)}

    assert "CAVE_DATA" in names
    assert not {"CAVE_ABOVE_THE_CONTRACTS", "CAVE_ONLY_IN_THE_LAYOUT"} & names
    assert not {"sensor.cave_above_the_contracts", "switch.cave_only_in_the_layout"} & names
    # After "**The entities**" a section describes entities, not its file any more.
    assert "last_impulse" not in names
    # A file's name is not an action.
    assert "cave_notifications.yaml" not in names


def test_a_word_in_a_sentence_is_matched_but_never_missed(tmp_path: Path) -> None:
    # `heat`, `off`, `climate` and `frost_protection` in 5.1 are no keys, and the code has none of
    # that name: no row, whether or not the word has an underscore.
    assert differing(tree(tmp_path)) == set()

    # The same word is matched as soon as the code has a key of that name.
    schema_file = "custom_components/cave_heating/schema.py"
    with_key = CODE[schema_file].replace('"version"', '"version", "off"')
    root = tree(tmp_path, code={schema_file: with_key})
    concept = contracts.concept_names(CONCEPT)
    rows = contracts.compare(concept, contracts.repository_names(root))
    assert [row.status for row in rows if row.name == "off"] == ["both"]


def test_only_the_labels_of_the_list_in_4_4_are_commands() -> None:
    invented = CONCEPT.replace("- **`up`, `down`.**", "- **`vanish`.** Gone.\n- **`up`, `down`.**")
    elsewhere = CONCEPT.replace("The state is in", "- **`vanish`.** Gone.\n\nThe state is in")

    def commands(concept: str) -> set[str]:
        return {name.name for name in contracts.concept_names(concept) if name.kind == "command"}

    assert commands(CONCEPT) == {"up", "down", "device-check"}
    assert commands(invented) == {"up", "down", "device-check", "vanish"}
    assert commands(elsewhere) == commands(CONCEPT)


def test_the_sections_come_from_the_concepts_list() -> None:
    assert contracts.contract_sections(CONCEPT) == ("4.1", "4.2", "4.4", "5.1", "5.2", "13.5")

    # A section taken off the list is not read; one that is listed and missing is refused.
    shorter = without(CONCEPT, "- 13.5 Garage door: configuration and entities\n")
    assert "relay" not in {name.name for name in contracts.concept_names(shorter)}
    with pytest.raises(ValueError, match=r"9\.9"):
        contracts.contract_sections(CONCEPT.replace("- 4.2 Code", "- 9.9 Code"))
    with pytest.raises(ValueError, match="no list"):
        contracts.contract_sections(without(CONCEPT, "**Contract sections."))


def test_sets_of_keys_of_another_file_are_not_the_modules_own() -> None:
    source = 'GARAGE_KEYS = ("relay",)\nTOP_KEYS = {"lamps"}\n'

    found = contracts.module_names(source, "tools/lamps.py", file="lamps.yaml")

    assert [name.name for name in found] == ["lamps"]


def test_a_file_that_is_not_text_is_skipped(tmp_path: Path) -> None:
    root = tree(tmp_path)
    font = root / "homeassistant" / "www" / "a.woff2"
    font.parent.mkdir(parents=True)
    font.write_bytes(b"wOF2\xff\xfe")

    assert differing(root) == set()


def test_a_placeholder_is_filled_only_with_an_id_of_the_run() -> None:
    ids = {"room": {"attic", "living_room"}, "period": {"last_month"}}
    ids["electricity period"] = {"today"}
    problem = "binary_sensor.cave_<room>_problem"

    assert contracts.matches(problem, "binary_sensor.cave_living_room_problem", ids)
    assert not contracts.matches(problem, "binary_sensor.cave_garage_problem", ids)
    assert not contracts.matches(problem, "sensor.cave_attic_problem", ids)
    assert not contracts.matches("sensor.cave_<thing>_x", "sensor.cave_attic_x", ids)
    assert not contracts.matches("sensor.cave_<room>", "sensor.cave_<room>_x", ids)
    assert not contracts.matches("switch.cave_guard", "switch.cave_guards", ids)
    # A name without a placeholder stands for itself.
    assert not contracts.matches("switch.cave_guard", "switch.cave_<room>", ids)
    # The costs' periods are other ones for electricity.
    assert contracts.matches(
        "sensor.cave_home_cost_<period>", "sensor.cave_home_cost_last_month", ids
    )
    assert contracts.matches(
        "sensor.cave_home_electricity_<period>", "sensor.cave_home_electricity_today", ids
    )
    assert not contracts.matches(
        "sensor.cave_home_cost_<period>", "sensor.cave_home_cost_today", ids
    )


def test_a_use_is_not_the_code_having_an_entity(tmp_path: Path) -> None:
    """A dashboard that names an entity, written out or as an f-string, does not make it."""
    uses = 'DOOR = "sensor.cave_attention_battery"\n\n\ndef f(k):\n    return f"sensor.cave_{k}"\n'
    package = "homeassistant/packages/cave_notifications.yaml"
    without_sensor = CODE[package].replace("      - name: Cave attention battery\n", "      []\n")

    root = tree(tmp_path, code={"tools/render_dashboard.py": uses, package: without_sensor})

    assert differing(root) == {("entity", "sensor.cave_attention_battery", "concept only")}


def test_a_used_entity_that_the_concept_does_not_name_is_reported(tmp_path: Path) -> None:
    root = tree(tmp_path, code={"tools/render_dashboard.py": 'X = "sensor.cave_unnamed"\n'})

    assert differing(root) == {("entity", "sensor.cave_unnamed", "code only")}


def test_an_entity_of_one_part_does_not_stand_for_a_rooms(tmp_path: Path) -> None:
    concept = CONCEPT.replace("`climate.cave_<room>`", "`climate.cave_never_built`")
    assert ("entity", "climate.cave_never_built", "concept only") in differing(
        tree(tmp_path / "invented", concept=concept)
    )
    new = CODE["registered.txt"] + "sensor.cave_dryer_reason\n"
    assert differing(tree(tmp_path / "new", code={"registered.txt": new})) == {
        ("entity", "sensor.cave_dryer_reason", "code only")
    }


def test_an_automation_of_a_package_has_to_be_in_the_concept_or_an_exception() -> None:
    package = 'automation:\n  - alias: "Cave: tidy"\n'

    names = contracts.package_entities(package, "package.yaml")

    rows = contracts.compare([], names)
    assert contracts.faults(rows, {}) == ["code only: entity `automation.cave_tidy` (package.yaml)"]
    assert contracts.faults(rows, {("entity", "automation.cave_tidy"): "internal"}) == []


def test_the_weather_entity_of_bootstrap_counts_as_made() -> None:
    source = 'WEATHER_ENTITY = "weather.cave_outdoor"\n'

    made = contracts.module_names(source, "tools/bootstrap.py")

    assert [name.defines for name in made if name.defines] == [True]
    assert not any(name.defines for name in contracts.module_names(source, "tools/other.py"))


def test_a_set_of_keys_that_cannot_be_read_stops_the_script() -> None:
    source = 'NEW_KEYS = {"brand_new", "relay"} - {"relay"}\n'

    with pytest.raises(SystemExit, match="NEW_KEYS"):
        contracts.module_names(source, "schema.py", file="garage.yaml")


def test_an_integration_or_a_file_the_script_does_not_know_stops_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert contracts.not_read() == []
    for name in contracts.INTEGRATIONS:
        (tmp_path / "custom_components" / name).mkdir(parents=True)
        (tmp_path / "custom_components" / name / "__init__.py").touch()
    # What git leaves behind of another branch's integration is none.
    (tmp_path / "custom_components" / "cave_gone" / "__pycache__").mkdir(parents=True)
    (tmp_path / "custom_components" / "cave_foo").mkdir()
    (tmp_path / "custom_components" / "cave_foo" / "schema.py").touch()
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "new.py").write_text('TOP_KEYS = ("version",)\n', encoding="utf-8")

    assert contracts.not_read(tmp_path) == [
        "custom_components and INTEGRATIONS differ: cave_foo",
        "tools/new.py reads a home file and is not in TOOL_FILES",
    ]

    monkeypatch.delitem(contracts.FILES, "19.4")
    with pytest.raises(SystemExit, match=r"parcels\.yaml"):
        contracts.main(["--check"])


@pytest.mark.parametrize(
    ("file", "key"), [("laundry.yaml", "every_runs"), ("cooling.yaml", "every_hours")]
)
def test_the_keys_of_the_care_entries_are_read(file: str, key: str) -> None:
    component = f"cave_{file.removesuffix('.yaml')}"
    path = contracts.ROOT / "custom_components" / component / "schema.py"
    found = contracts.module_names(path.read_text(encoding="utf-8"), path.name, file=file)

    assert {"id", "task", key} <= {name.name for name in found if name.kind == f"key of {file}"}


def test_what_the_code_does_not_name() -> None:
    schema = CODE["custom_components/cave_heating/schema.py"]
    const = CODE["custom_components/cave_heating/const.py"]

    names = {name.name for name in contracts.module_names(schema, "schema.py")}
    names |= {name.name for name in contracts.module_names(const, "const.py")}

    # A documentation string describes; the start of an entity ID is not an entity.
    assert "CAVE_ONLY_IN_A_DOCUMENTATION_STRING" not in names
    assert "sensor.cave_" not in names
    assert {"CAVE_HEATING_SNOOZE", "switch.cave_guard"} <= names


def test_the_printed_table(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    schema = "custom_components/cave_heating/schema.py"
    root = tree(tmp_path, code={schema: without(CODE[schema], ', "window_delay"')})

    assert contracts.main(["--no-run"], root=root) == 0
    differences = capsys.readouterr().out
    assert contracts.main(["--no-run", "--all"], root=root) == 0
    everything = capsys.readouterr().out

    row = "| key of heating.yaml | `window_delay` | 5.1 | — |"
    assert "| key of heating.yaml | 10 | 1 | 0 |" in differences
    assert row in differences
    assert "`comfort_temperature`" not in differences
    assert row in everything
    assert (
        "| key of heating.yaml | `comfort_temperature` | 5.1 "
        "| custom_components/cave_heating/schema.py |"
    ) in everything


def test_check_ends_with_one_at_a_difference_and_names_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tree(tmp_path)
    assert contracts.main(["--check"], root=root, exceptions={}, run=registered) == 0
    assert capsys.readouterr().out == ""

    (root / "ops/cave_ops/commands/help.py").write_text('"""Help."""\n', encoding="utf-8")

    assert contracts.main(["--check"], root=root, exceptions={}, run=registered) == 1
    assert "code only: command `help`" in capsys.readouterr().out
    excused = {("command", "help"): "lists the others"}
    assert contracts.main(["--check"], root=root, exceptions=excused, run=registered) == 0


def test_an_exception_that_is_no_longer_needed_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    excused = {("command", "help"): "lists the others"}

    assert contracts.main(["--check"], root=tree(tmp_path), exceptions=excused, run=registered) == 1
    assert "exception no longer needed: command `help`" in capsys.readouterr().out


def test_the_concept_and_the_code_agree() -> None:
    """D13: in a process of its own, because it starts Home Assistant."""
    result = subprocess.run(
        [sys.executable, str(contracts.ROOT / "tests/docs/contracts.py"), "--check"],
        cwd=contracts.ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


# --- the table of the timing: block (D10)

SENTENCE = re.compile(
    r"`([a-z_]+)`\s+\((\d+(?:\.\d+)?)(?:\s+(seconds?|minutes?|hours?|K))?(?![\w.])"
)


def timing_table(concept: str) -> dict[str, Any]:
    """The rows of the table after "**The `timing:` block.**" in section 5.1: each key with its
    default as the file writes it."""
    found: dict[str, Any] = {}
    after = False
    in_table = False
    for line in contracts.sections(concept)["5.1"]:
        after = after or line.startswith("**The `timing:` block.**")
        if after and line.startswith("| Key | Default |"):
            in_table = True
        elif in_table and line.startswith("|"):
            row = re.match(r"\| `([a-z_]+)` \| `([^`]+)` \|", line)
            if row:
                found[row[1]] = yaml.safe_load(row[2])
        elif in_table:
            break
    return found


def timing_sentences(concept: str, keys: set[str]) -> list[tuple[str, Any]]:
    """Every "`key` (30 minutes)" of section 5 and its subsections, as (key, value)."""
    found: list[tuple[str, Any]] = []
    for number, lines in contracts.sections(concept).items():
        if number != "5" and not number.startswith("5."):
            continue
        for match in SENTENCE.finditer("\n".join(lines)):
            key, amount, unit = match.groups()
            if key not in keys:
                continue
            value: Any = float(amount)
            if unit and unit != "K":
                value = timedelta(**{unit.removesuffix("s") + "s": float(amount)})
            found.append((key, value))
    return found


def timing_faults(concept: str) -> list[str]:
    defaults = schema.parse({"version": 1, "rooms": []}).timing
    keys = {item.name for item in fields(schema.Timing)}
    table = timing_table(concept)
    faults = [f"no row for {key}" for key in sorted(keys - table.keys())]
    faults += [f"a row for {key}, which is no key" for key in sorted(table.keys() - keys)]
    for key, value in table.items():
        if key not in keys:
            continue
        written = schema.parse({"version": 1, "rooms": [], "timing": {key: value}}).timing
        if getattr(written, key) != getattr(defaults, key):
            faults.append(f"the table's default of {key} is not the code's")
    sentences = timing_sentences(concept, keys)
    faults += [
        f"a sentence disagrees on {key}: {value}"
        for key, value in sentences
        if value != getattr(defaults, key)
    ]
    faults += [f"no sentence for {key}" for key in sorted(keys - {key for key, _ in sentences})]
    return faults


def concept_text() -> str:
    return (contracts.ROOT / contracts.CONCEPT).read_text(encoding="utf-8")


def test_the_table_of_timing_keys_is_the_codes() -> None:
    assert timing_faults(concept_text()) == []


@pytest.mark.parametrize(
    ("old", "new", "fault"),
    [
        ('| `debounce` | `"00:00:02"` | 5.5 |\n', "", "no row for debounce"),
        (
            '| `debounce` | `"00:00:02"` | 5.5 |\n',
            '| `debounce` | `"00:00:02"` | 5.5 |\n| `debounced` | `"00:00:02"` | 5.5 |\n',
            "a row for debounced, which is no key",
        ),
        (
            '| `debounce` | `"00:00:02"` |',
            '| `debounce` | `"00:00:03"` |',
            "the table's default of debounce is not the code's",
        ),
        (
            "`resend_attempts` | `3`",
            "`resend_attempts` | `4`",
            "the table's default of resend_attempts",
        ),
        ("`debounce` (2 seconds)", "`debounce` (3 seconds)", "a sentence disagrees on debounce"),
        (
            "`feed_threshold` (0.2 K)",
            "`feed_threshold` (0.3 K)",
            "a sentence disagrees on feed_threshold",
        ),
        (
            "`confirm_timeout_slow` (20 minutes)",
            "`confirm_timeout_slow`",
            "no sentence for confirm_timeout_slow",
        ),
    ],
)
def test_a_wrong_table_or_sentence_is_named(old: str, new: str, fault: str) -> None:
    text = concept_text()
    assert old in text

    assert any(found.startswith(fault) for found in timing_faults(text.replace(old, new, 1)))


def test_the_run_stops_at_a_key_of_heating_yaml_it_has_no_block_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from custom_components.cave_heating import schema

    monkeypatch.setattr(schema, "_TOP_KEYS", schema._TOP_KEYS | {"new_block"})

    with pytest.raises(SystemExit, match="new_block"):
        contracts.registered_entities()


def test_helpers_of_every_domain_and_automations_made_by_an_alias_are_entities() -> None:
    concept = (
        "**Contract sections.**\n\n- 6.2 Names\n\n### 6.2 Names\n\n"
        "`input_select.cave_language`, `input_button.cave_press` and "
        "`automation.cave_music_at_home`.\n"
    )
    source = 'MUSIC_ALIAS = "Cave: music at home"\n'
    package = "input_select:\n  cave_language: {}\ninput_button:\n  cave_press: {}\n"
    code = contracts.module_names(source, "tv.py")
    code += contracts.package_entities(package, "package.yaml")

    rows = contracts.compare(contracts.concept_names(concept), code)

    assert [(row.name, row.status) for row in rows] == [
        ("automation.cave_music_at_home", "both"),
        ("input_button.cave_press", "both"),
        ("input_select.cave_language", "both"),
    ]


def test_another_table_of_keys_in_5_1_is_no_timing_table() -> None:
    other = "| Key | Default |\n|---|---|\n| `below` | `35` |\n\n**The `timing:` block.**"

    text = concept_text().replace("**The `timing:` block.**", other, 1)

    assert timing_faults(text) == []


# --- the table of the optional files (D20)

TABLE = '| File | Read by | Judged against | "Healthy" asks | Demo has one | Section |'


def optional_files(concept: str) -> list[list[str]]:
    """The rows of the table of the optional files in section 4.5, each as its cells."""
    lines = contracts.sections(concept)["4.5"]
    start = next(number for number, line in enumerate(lines) if line.startswith(TABLE))
    rows = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip().replace("`", "") for cell in line.strip("| ").split("|")])
    return rows


def table_faults(concept: str) -> list[str]:
    """Where the table and ``ROWS`` of ``ops/cave_ops/integrations.py`` differ."""
    table = optional_files(concept)
    names = [row[0] for row in table]
    rows = {row.name: row for row in integrations.ROWS}
    faults = [f"no row for {name}" for name in sorted(rows.keys() - set(names))]
    faults += [f"a row for {name}, which ROWS has not" for name in sorted(set(names) - rows.keys())]
    if names != sorted(set(names)):
        faults.append("the rows are not sorted by name, each once")
    sections = contracts.sections(concept)
    for name, reader, judged, healthy, demo, section in table:
        if name not in rows:
            continue
        row = rows[name]
        if reader != (row.component or "the dashboard generator"):
            faults.append(f"{name}: read by {reader}")
        validator = importlib.import_module(f"cave_ops.{row.key}").validate
        needs = {integrations_by_key()[key].name for key in row.needs}
        if "heating" in inspect.signature(validator).parameters:
            needs.add("heating.yaml")
        if set(judged.split(", ")) - {"—"} != needs:
            faults.append(f"{name}: judged against {judged}")
        if healthy != ("yes" if row.component else "no"):
            faults.append(f"{name}: Healthy asks: {healthy}")
        if demo != ("yes" if (contracts.ROOT / row.demo_source).is_file() else "no"):
            faults.append(f"{name}: the demo has one: {demo}")
        if section not in sections:
            faults.append(f"{name}: there is no section {section}")
        elif name not in "\n".join(sections[section]):
            faults.append(f"{name}: section {section} does not name it")
    return faults


def integrations_by_key() -> dict[str, integrations.Integration]:
    return {row.key: row for row in integrations.ROWS}


def test_the_table_of_optional_files_is_the_codes() -> None:
    assert table_faults(concept_text()) == []


LAUNDRY_ROW = "| `laundry.yaml` | `cave_laundry` | — | yes | yes | 17.4 |\n"


@pytest.mark.parametrize(
    ("new", "fault"),
    [
        ("", "no row for laundry.yaml"),
        (
            LAUNDRY_ROW + LAUNDRY_ROW.replace("laundry.yaml", "oven.yaml"),
            "a row for oven.yaml, which ROWS has not",
        ),
        (LAUNDRY_ROW + LAUNDRY_ROW, "not sorted by name, each once"),
        (LAUNDRY_ROW.replace("`cave_laundry`", "`cave_oven`"), "read by cave_oven"),
        (LAUNDRY_ROW.replace("—", "`heating.yaml`"), "judged against heating.yaml"),
        (LAUNDRY_ROW.replace("| yes | yes |", "| no | yes |"), "Healthy asks: no"),
        (LAUNDRY_ROW.replace("| yes | yes |", "| yes | no |"), "the demo has one: no"),
        (LAUNDRY_ROW.replace("17.4", "17.9"), "no section 17.9"),
        (LAUNDRY_ROW.replace("17.4", "13.5"), "section 13.5 does not name it"),
    ],
)
def test_a_wrong_table_of_optional_files_is_named(new: str, fault: str) -> None:
    text = concept_text()
    assert text.count(LAUNDRY_ROW) == 1

    faults = table_faults(text.replace(LAUNDRY_ROW, new))

    assert any(fault in found for found in faults), faults
