"""docs/when-a-secret-leaks.md has a row for every secret of ``.env``, so that a new one is not
forgotten, and its cases point at rows that exist."""

from __future__ import annotations

import re
from pathlib import Path

from cave_ops.envfile import VARIABLES

ROOT = Path(__file__).resolve().parents[2]
GUIDE = (ROOT / "docs" / "when-a-secret-leaks.md").read_text(encoding="utf-8")
HEADING = "## Every secret, and how to change it"
# An address counts too: a topic or a token is part of it.
SECRET = re.compile(r"_(?:PASSWORD|TOKEN|SECRET|KEY|URL)$")


def rows() -> list[list[str]]:
    """The cells of each row of the table, without its head."""
    section = GUIDE.split(f"\n{HEADING}\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]


def test_every_secret_of_env_has_a_row() -> None:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = set(re.findall(r"^([A-Z0-9_]+)=", example, re.M))
    secrets = {name for name in names if SECRET.search(name)}
    secrets |= {variable.name for variable in VARIABLES if variable.generated}
    first_cells = " ".join(row[0] for row in rows())
    told = set(re.findall(r"`(CAVE_[A-Z0-9_]+)`", first_cells))

    assert {"CAVE_FRITZ_PASSWORD", "CAVE_ALERT_URL", "CAVE_Z2M_FRONTEND_TOKEN"} <= secrets
    assert told == secrets


def test_every_row_answers_every_question() -> None:
    assert [row[0] for row in rows() if len(row) != 6 or not all(row)] == []


def test_the_rows_the_cases_name_exist() -> None:
    named = re.findall(r'"([^"]+)"\]\(#every-secret-and-how-to-change-it\)', GUIDE)
    names = {match[1] for row in rows() if (match := re.match(r"\*\*(.+?)\*\*", row[0]))}

    assert named
    assert set(named) <= names
