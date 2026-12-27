"""Every connection that leaves the home, and every source outside, has its row (concept 10.1).

The concept's section 10.1 lists what leaves the home and what comes in, and the threat model
(``docs/security.md``) who can write to each source and what bounds it. Whoever adds an address, a
variable that names one, or an optional file adds the row; these tests ask for it.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from ops.cave_ops.integrations import ROWS

ROOT = Path(__file__).resolve().parents[2]
LEAVES, COMES_IN = "**What leaves the home.**", "**What comes in, and who checks it.**"
# Variables of ``.env`` that name an address or a place outside the home.
OUTSIDE = re.compile(r"^#? ?(CAVE_\w*(?:_URL|_LOCATION|OFFSITE_TO))=", re.MULTILINE)
HOST = re.compile(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)+)")
# Written in the code and never asked by it: a link that a person opens, and an example.
NOT_ASKED = {"github.com", "ntfy.sh"}


def between(text: str, start: str, end: str) -> str:
    """The part of ``text`` from ``start`` to the next ``end``."""
    _, found, rest = text.partition(start)
    assert found, f"no {start!r}"
    return rest.partition(end)[0]


def rows(text: str) -> list[list[str]]:
    """The cells of each row of the tables in ``text``, without the heads and their lines."""
    lines = [line for line in text.splitlines() if line.startswith("|")]
    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    return [row for row in cells if set("".join(row)) - set("-: ")][1:]


def concept() -> str:
    text = (ROOT / "docs/concept.md").read_text(encoding="utf-8")
    return between(text, "### 10.1 ", "\n## ")


def sources() -> str:
    text = (ROOT / "docs/security.md").read_text(encoding="utf-8")
    return between(text, "### Sources outside the system", "\n## ")


def hosts(source: str) -> set[str]:
    """The hosts of the ``https`` addresses in the strings of a module, documentation left out."""
    tree = ast.parse(source)
    documentation = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    return {
        host
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in documentation
        for host in HOST.findall(node.value)
    }


def test_every_variable_that_names_a_place_outside_has_its_row() -> None:
    variables = OUTSIDE.findall((ROOT / ".env.example").read_text(encoding="utf-8"))
    assert {"CAVE_ALERT_URL", "CAVE_SILENCE_URL", "CAVE_OFFSITE_TO"} <= set(variables)
    table = " ".join(" ".join(row) for row in rows(between(concept(), LEAVES, COMES_IN)))
    assert [name for name in variables if f"`{name}`" not in table] == []


def test_every_host_the_code_asks_has_its_row() -> None:
    asked = {
        host
        for top in ("custom_components", "ops", "tools")
        for path in (ROOT / top).rglob("*.py")
        for host in hosts(path.read_text(encoding="utf-8"))
    }
    assert asked >= NOT_ASKED, "an exception nobody needs"
    table = " ".join(" ".join(row) for row in rows(between(concept(), LEAVES, COMES_IN)))
    assert sorted(host for host in asked - NOT_ASKED if f"`{host}`" not in table) == []


@pytest.mark.parametrize("name", ["heating", *(row.key for row in ROWS)])
def test_every_file_of_the_home_has_its_row_in_the_threat_model(name: str) -> None:
    """With who can write to its source, what that can change at most, and what bounds it."""
    found = [row for row in rows(sources()) if f"`{name}.yaml`" in row[0]]
    assert found, f"no row names {name}.yaml"
    assert all(len(row) == 4 and all(row) for row in found)


def test_the_tables_have_no_empty_cell() -> None:
    for text in (between(concept(), LEAVES, COMES_IN), between(concept(), COMES_IN, "\x00")):
        table = rows(text)
        assert len(table) > 10
        assert [row for row in table if len(row) != len(table[0]) or not all(row)] == []


def test_an_address_in_a_string_is_found_and_one_in_a_documentation_string_is_not() -> None:
    source = '"""See https://docs.example.org/."""\nURL = "https://data.example.com/x.json"\n'
    assert hosts(source) == {"data.example.com"}
