"""How the integrations read the YAML of their files (``strict_yaml.py``, finding B7): the copies
are the same, a time needs no quotes, and nothing else is read differently from PyYAML."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from custom_components.cave_batteries import schema as batteries
from custom_components.cave_bins import schema as bins
from custom_components.cave_bins import strict_yaml
from custom_components.cave_dwd import schema as dwd
from custom_components.cave_parcels import schema as parcels

COMPONENTS = Path(__file__).parents[1] / "custom_components"
INTEGRATIONS = ("cave_batteries", "cave_bins", "cave_dwd", "cave_parcels")


def test_the_copies_of_strict_yaml_py_are_the_same() -> None:
    copies = {path.parent.name: path.read_bytes() for path in COMPONENTS.glob("*/strict_yaml.py")}
    assert set(INTEGRATIONS) <= set(copies), "a copy the other tests count on is gone"
    assert len(set(copies.values())) == 1, sorted(copies)


def test_it_imports_without_home_assistant() -> None:
    """Loaded from its file: the package around a copy imports Home Assistant."""
    code = (
        "import importlib.util, sys\n"
        "spec = importlib.util.spec_from_file_location('strict_yaml', sys.argv[1])\n"
        "spec.loader.exec_module(importlib.util.module_from_spec(spec))\n"
        "sys.exit('homeassistant' in sys.modules)\n"
    )
    file = COMPONENTS / "cave_bins" / "strict_yaml.py"
    subprocess.run([sys.executable, "-I", "-c", code, str(file)], check=True)


@pytest.mark.parametrize(
    "value", ["10:00", "08:00", "1:30", "10:00:00", "-1:00", "+1:00", "1:30.5", "0:02.0"]
)
def test_a_value_with_a_colon_stays_text(value: str) -> None:
    assert strict_yaml.load(f"a: {value}") == {"a": value}
    assert strict_yaml.load(f"[{value}]") == [value]


@pytest.mark.parametrize(
    "value",
    [
        *("0", "600", "-5", "+3", "010", "0x1F", "0b11", "1_000"),
        *("1.5", "-.inf", ".5", "1.0e+3", "._"),
        *("on", "off", "yes", "no", "true", "null", "~", "2026-01-01", "2026-01-01 10:00:00"),
        *('"10:00"', "!!int 10:00", "!!str 5", "{b: 1}", "&x [*x]", "'on'"),
    ],
)
def test_every_other_value_is_read_as_pyyaml_reads_it(value: str) -> None:
    def outcome(load: Callable[[str], object]) -> str:
        try:
            return repr(load(f"a: {value}"))
        except (yaml.YAMLError, ValueError) as err:
            return type(err).__name__

    assert outcome(strict_yaml.load) == outcome(yaml.safe_load)


@pytest.mark.parametrize(
    "text",
    [
        "a: 1\na: 2\n",
        "b:\n  - {a: 1, a: 2}\n",
        "b: &x {a: 1}\nc:\n  <<: *x\n",
        "b: &x {c: *x}\n",
        "a: !!python/object/apply:os.getcwd []\n",
        "a: !secret x\n",
        "a: !!bool word\n",
        "a: !!timestamp word\n",
        "a: !!int ''\n",
    ],
    ids=[
        *("twice", "twice deeper", "merge key", "a mapping in itself"),
        *("a Python object", "an unknown tag", "not a bool", "not a time", "not a number"),
    ],
)
def test_what_is_refused(text: str) -> None:
    with pytest.raises(yaml.YAMLError):
        strict_yaml.load(text)


@pytest.mark.parametrize(
    ("load_text", "rest"),
    [
        (batteries.load_text, ""),
        (bins.load_text, "bins: [{id: paper, name: Paper, match: Paper}]\n"),
        (dwd.load_text, ""),
        (None, "mailbox: sensor.parcel_mailbox\n"),
    ],
    ids=["batteries", "bins", "dwd", "parcels"],
)
def test_each_schema_refuses_a_field_written_twice(
    load_text: Callable[[str], object] | None, rest: str, tmp_path: Path
) -> None:
    def load(text: str) -> object:
        if load_text is not None:
            return load_text(text)
        path = tmp_path / "parcels.yaml"
        path.write_text(text, encoding="utf-8")
        return parcels.load_file(path)

    load(f"version: 1\n{rest}")
    with pytest.raises(
        (batteries.ConfigError, bins.ConfigError, dwd.ConfigError, parcels.ConfigError),
        match=r"not valid YAML \(line",
    ):
        load(f"version: 1\nversion: 1\n{rest}")
