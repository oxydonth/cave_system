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
# Variables that need no row of their own as a secret, or stand in a row's first cell without
# being one. Each with its reason.
NOT_SECRET = {
    "CAVE_BACKUP_COPY_TO": "a directory; its row is about the login of the place behind it",
}


def rows() -> list[list[str]]:
    """The cells of each row of the table, without its head."""
    section = GUIDE.split(f"\n{HEADING}\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]


def variables() -> set[str]:
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    names = set(re.findall(r"^([A-Z0-9_]+)=", example, re.M))
    return names | {variable.name for variable in VARIABLES}


def secrets() -> set[str]:
    generated = {variable.name for variable in VARIABLES if variable.generated}
    return {name for name in variables() if SECRET.search(name)} | generated


def named_in_the_table() -> set[str]:
    return set(re.findall(r"`(CAVE_[A-Z0-9_]+)`", " ".join(row[0] for row in rows())))


def stale(exceptions: dict[str, str]) -> list[str]:
    """The exceptions that excuse nothing: without a reason, or of a variable that is gone, or
    of one that is neither taken for a secret nor named in the table."""
    concerned = (secrets() | named_in_the_table()) & variables()
    return sorted(name for name, why in exceptions.items() if not why or name not in concerned)


def test_every_secret_of_env_has_a_row() -> None:
    needed = secrets() - NOT_SECRET.keys()

    assert {"CAVE_FRITZ_PASSWORD", "CAVE_ALERT_URL", "CAVE_Z2M_FRONTEND_TOKEN"} <= needed
    assert named_in_the_table() - NOT_SECRET.keys() == needed


def test_no_exception_is_stale() -> None:
    assert stale(NOT_SECRET) == []


def test_a_stale_exception_is_found() -> None:
    made_up = {"CAVE_GONE_TOKEN": "was removed", "CAVE_DATA": "neither", "CAVE_ALERT_URL": ""}

    assert stale(made_up) == sorted(made_up)


def test_every_row_answers_every_question() -> None:
    assert [row[0] for row in rows() if len(row) != 6 or not all(row)] == []


def test_the_rows_the_cases_name_exist() -> None:
    named = re.findall(r'"([^"]+)"\]\(#every-secret-and-how-to-change-it\)', GUIDE)
    names = {match[1] for row in rows() if (match := re.match(r"\*\*(.+?)\*\*", row[0]))}

    assert named
    assert set(named) <= names
