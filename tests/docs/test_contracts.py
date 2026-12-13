"""The table of contracts (tests/docs/contracts.py) on a made-up concept and made-up code.

The script itself is not run here on the real concept: it is a way to look, not a check (work
package 52). What is tested is that it reads both sides and that a name missing on either side
gets its row: each test below takes one name away and looks for exactly that row.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.docs import contracts

CONCEPT = """\
# A made-up concept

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

| Command | Does |
|---|---|
| `up`, `down` | Start and stop. |
| `device-check` | Looks at the devices. |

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

- A room may set `window_delay`, and a thermostat may be `slow: true`.
- The `timing:` block holds `settle_time`.
- A thermostat is a `climate` entity, and its mode is `heat` or `off`.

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
    "custom_components/cave_heating/entity.py": """\
def room(room: str) -> str:
    return f"climate.cave_{room}"


def reason(room: str) -> str:
    return f"sensor.cave_{room}_reason"
""",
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


def differing(root: Path) -> set[tuple[str, str, str]]:
    """The rows of the made-up repository that are on one side only."""
    concept = contracts.concept_names((root / contracts.CONCEPT).read_text(encoding="utf-8"))
    rows = contracts.compare(concept, contracts.repository_names(root))
    return {(row.kind, row.name, row.status) for row in contracts.differences(rows)}


def without(text: str, part: str) -> str:
    assert part in text, part
    return text.replace(part, "")


def test_names_on_both_sides_make_no_difference(tmp_path: Path) -> None:
    root = tree(tmp_path)
    concept = contracts.concept_names((root / contracts.CONCEPT).read_text(encoding="utf-8"))
    rows = contracts.compare(concept, contracts.repository_names(root))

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
            HEATING + "const.py",
            'SNOOZE = f"{PREFIX}SNOOZE"\n',
            "",
            {("name in capitals", "CAVE_HEATING_SNOOZE")},
        ),
        (
            HEATING + "const.py",
            'GUARD = "switch.cave_guard"\n',
            "",
            {("entity", "switch.cave_guard")},
        ),
        (
            HEATING + "entity.py",
            'f"sensor.cave_{room}_reason"',
            "room",
            {("entity", "sensor.cave_<room>_reason")},
        ),
        (GARAGE + "const.py", None, None, {("entity", "cover.cave_garage_door")}),
        (HEATING + "services.yaml", None, None, {("action", "cave_heating.reload")}),
        (
            "homeassistant/packages/cave_notifications.yaml",
            None,
            None,
            {("entity", "script.cave_notify")},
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
        ("| `device-check` | Looks at the devices. |\n", {("command", "device-check")}),
        ("`up`, ", {("command", "up")}),
        ("defaults:\n  comfort_temperature: 21\n", None),
        ("`window_delay`", {("key of heating.yaml", "window_delay")}),
        ("`slow: true`", {("key of heating.yaml", "slow")}),
        ("`timing:`", {("key of heating.yaml", "timing")}),
        ("`settle_time`", {("key of heating.yaml", "settle_time")}),
        ("| `relay` | The relay, a `switch`. |\n", {("key of garage.yaml", "relay")}),
        ("`entity`", {("key of garage.yaml", "entity")}),
        ("| `switch.cave_guard` | The guard. |\n", {("entity", "switch.cave_guard")}),
        (
            "| `sensor.cave_<room>_reason` | Why the room heats. |\n",
            {("entity", "sensor.cave_<>_reason")},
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


def test_a_word_that_may_be_a_value_is_matched_but_never_missed(tmp_path: Path) -> None:
    # `heat`, `off` and `climate` in 5.1 are no keys, and the code has none of that name: no row.
    assert differing(tree(tmp_path)) == set()

    # The same word is a key as soon as the code has one of that name.
    schema = "custom_components/cave_heating/schema.py"
    with_key = CODE[schema].replace('"version"', '"version", "off"')
    root = tree(tmp_path, code={schema: with_key})
    concept = contracts.concept_names(CONCEPT)
    rows = contracts.compare(concept, contracts.repository_names(root))
    assert [row.status for row in rows if row.name == "off"] == ["both"]

    # And a key without an underscore that the code lost is not noticed: the price of the rule.
    without_slow = CODE[schema].replace(', "slow"', "")
    assert differing(tree(tmp_path, code={schema: without_slow})) == set()

    # A value with an underscore cannot be told from a key: it is reported, as documented.
    value = CONCEPT.replace("is `heat` or `off`", "is `heat` or `frost_protection`")
    assert differing(tree(tmp_path, concept=value)) == {
        ("key of heating.yaml", "frost_protection", "concept only")
    }


def test_a_placeholder_stands_for_an_id() -> None:
    assert contracts.same("sensor.cave_<room>_reason", "sensor.cave_attic_reason")
    assert contracts.same("sensor.cave_<room>_reason", "sensor.cave_<>_reason")
    assert contracts.same(
        "sensor.cave_costs_<room>_cost_<day period>", "sensor.cave_costs_a_cost_b"
    )
    assert not contracts.same("sensor.cave_<room>_reason", "sensor.cave_attic_reasons")
    assert not contracts.same("sensor.cave_<room>_reason", "binary_sensor.cave_attic_reason")
    assert not contracts.same("sensor.cave_<room>_reason", "sensor.cave__reason")
    assert not contracts.same("switch.cave_guard", "switch.cave_guards")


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
