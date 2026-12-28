"""Every place that a new optional file of the home needs beside its row in ``integrations.ROWS``.

The commands read the table (work package 58), but other parts name each file by hand: Compose,
Home Assistant's configuration, the dashboard generator, the tests' lists and the documents. This
test looks at all of them at once and names each one that a row is missing from, so that whoever
adds a row sees the whole list in the first run. Most of these places have a test of their own
that says more; here it is only whether the file is there at all.

It is in ``tests/docs`` because it reads Markdown, which no other test may.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from cave_ops import integrations
from cave_ops.integrations import Integration
from cave_ops.texts import TEXTS
from tests.cave_heating import test_language
from tests.docs import contracts, test_messages
from tests.ops import test_optional_file, test_validators
from tests.pipeline import floors
from tests.server import options
from tests.tools import dashboard_inputs
from tools import features, render_dashboard

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Place:
    """One place outside the table, and whether it has a row's file."""

    where: str
    """The file, and what to add there."""
    has: Callable[[Integration], bool]


def _text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _applies_in_the_concept(name: str) -> bool:
    """Whether the item ``apply`` of section 4.4 says that it validates the file."""
    [item] = [
        line
        for line in contracts.sections(_text("docs/concept.md"))["4.4"]
        if "**`apply`.**" in line
    ]
    # "`cave/a.yaml` against `cave/b.yaml`": b is only read, so the text after "against" does not
    # count up to the next "where that file exists".
    validated = [part.split(" against ")[0] for part in item.split("where that file exists")]
    return any(f"`cave/{name}`" in part for part in validated)


def _in_effect_in_the_rehearsal(row: Integration) -> bool:
    known = {*options.MARKS} if row.component else {*options.AUTOMATIONS, "plan"}
    return row.key in known


def _says_nothing(row: Integration) -> bool:
    """Whether the row's integration is there and has no table of messages."""
    folder = ROOT / f"custom_components/{row.component}"
    return folder.is_dir() and not (folder / "texts.py").is_file()


EVERY_FILE = (
    Place(
        "ops/cave_ops/texts.py: `what.<key> validator`",
        lambda row: f"what.{row.validator}" in TEXTS,
    ),
    Place(
        "tools/render_dashboard.py: the option and `_OPTIONAL_FILES`",
        lambda row: (
            row.key in render_dashboard._OPTIONAL_FILES
            and f'"{row.generator_flag}"' in _text("tools/render_dashboard.py")
        ),
    ),
    Place(
        "tools/features.py: the file's row of the page Extras",
        lambda row: any(part.file == row.key and not part.key for part in features.ROWS),
    ),
    Place(
        "sim/demo/: the demo's file, or LEFT_OUT in tests/docs/contracts.py with a reason",
        lambda row: (ROOT / row.demo_source).is_file() or row.name in contracts.LEFT_OUT,
    ),
    Place(
        "tests/ops/test_validators.py: HOMES, and ALONE for a row with `needs`",
        lambda row: (
            row.key in test_validators.HOMES and (not row.needs or row.key in test_validators.ALONE)
        ),
    ),
    Place(
        "tests/ops/test_optional_file.py: COMMANDS",
        lambda row: row.key in test_optional_file.COMMANDS,
    ),
    Place("tests/tools/dashboard_inputs.py: FILES", lambda row: row.key in dashboard_inputs.FILES),
    Place(
        "tests/server/options/: the rehearsal's file",
        lambda row: (options.OPTIONS / row.name).is_file(),
    ),
    Place(
        "tests/server/options.py: MARKS for an integration, else AUTOMATIONS",
        _in_effect_in_the_rehearsal,
    ),
    Place(
        "tests/docs/contracts.py: FILES, or NOT_A_CONTRACT",
        lambda row: row.name in {*contracts.FILES.values(), *contracts.NOT_A_CONTRACT},
    ),
    Place(
        "docs/concept.md, 4.4: what `apply` validates",
        lambda row: _applies_in_the_concept(row.name),
    ),
    Place(
        "docs/concept.md, 4.5: the table of the optional files",
        lambda row: any(
            line.startswith(f"| `{row.name}` |")
            for line in contracts.sections(_text("docs/concept.md"))["4.5"]
        ),
    ),
    Place(
        "docs/operations.md: the table's row `it does not accept the applied <file>`",
        lambda row: (
            f"| `Not updating to v…: it does not accept the applied {row.name}` |"
            in _text("docs/operations.md")
        ),
    ),
    Place(
        "docs/security.md: the table of where the values come from",
        lambda row: any(
            line.startswith("|") and f"`{row.name}`" in line
            for line in _text("docs/security.md").splitlines()
        ),
    ),
)
INTEGRATION = (
    Place(
        "custom_components/<component>/validate.py",
        lambda row: (ROOT / f"custom_components/{row.component}/validate.py").is_file(),
    ),
    Place(
        "compose.yaml: the mount of the integration's code",
        lambda row: (
            f"./custom_components/{row.component}:/config/custom_components/{row.component}:ro"
            in yaml.safe_load(_text("compose.yaml"))["services"]["homeassistant"]["volumes"]
        ),
    ),
    Place(
        "homeassistant/configuration.yaml: the integration's empty entry",
        lambda row: f"\n{row.component}:\n" in _text("homeassistant/configuration.yaml"),
    ),
    Place(
        "security/service-access.yaml: who may call its services",
        lambda row: (
            row.component in yaml.safe_load(_text("security/service-access.yaml"))["services"]
        ),
    ),
    Place(
        "tests/docs/contracts.py: INTEGRATIONS",
        lambda row: contracts.INTEGRATIONS.get(str(row.component)) == row.name,
    ),
    Place(
        "tests/docs/test_messages.py: SECTIONS, for an integration with a texts.py",
        lambda row: (
            _says_nothing(row)
            or f"custom_components/{row.component}" in dict(test_messages.SECTIONS)
        ),
    ),
    Place(
        "tests/cave_heating/test_language.py: INTEGRATIONS, for an integration with a texts.py",
        lambda row: _says_nothing(row) or row.component in test_language.INTEGRATIONS,
    ),
    Place(
        "tests/cave_heating/test_language.py: TABLES, for an integration with a texts.py",
        lambda row: (
            _says_nothing(row) or str(row.component).removeprefix("cave_") in test_language.TABLES
        ),
    ),
    Place(
        "tests/pipeline/floors.py: FLOORS",
        lambda row: f"custom_components/{row.component}" in floors.FLOORS,
    ),
)
NO_INTEGRATION = (
    Place("tools/<key>.py: the validator", lambda row: (ROOT / f"tools/{row.key}.py").is_file()),
)


def places(row: Integration) -> tuple[Place, ...]:
    return EVERY_FILE + (INTEGRATION if row.component else NO_INTEGRATION)


def missing(rows: Iterable[Integration]) -> list[str]:
    """Every place where a row is missing, one line each."""
    return [
        f"{row.name} is missing in {place.where}"
        for row in rows
        for place in places(row)
        if not place.has(row)
    ]


def test_every_optional_file_is_in_every_place_that_names_them() -> None:
    found = missing(integrations.ROWS)
    assert not found, "\n".join(["Optional files are missing in some places:", *found])


@pytest.mark.parametrize(
    "model", [integrations.LAUNDRY, integrations.TV], ids=["integration", "none"]
)
def test_a_new_optional_file_is_told_every_place(model: Integration) -> None:
    """A row that nothing knows yet is missing everywhere: no place takes any name for present."""
    pump = dataclasses.replace(
        model,
        key="pump",
        component="cave_pump" if model.component else None,
        generator_flag="--pump",
    )

    assert missing([pump]) == [f"pump.yaml is missing in {place.where}" for place in places(pump)]
