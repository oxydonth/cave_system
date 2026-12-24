"""``docs/messages.md``: every message in both languages (WP73), written from the tables.

The page is what the owner reads; this test keeps it the tables'. After a change of a table,
write it anew with ``CAVE_WRITE_MESSAGES=1 uv run pytest tests/docs/test_messages.py``.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest
import yaml

from tests.empty_home import says_empty_home
from tools.cameras import TEXTS as CAMERA_TEXTS
from tools.dashboard_texts import TEXTS as DASHBOARD_TEXTS
from tools.tv import TEXTS as TV_TEXTS

ROOT = Path(__file__).parents[2]
PAGE = ROOT / "docs" / "messages.md"
PACKAGE = ROOT / "homeassistant" / "packages" / "cave_notifications.yaml"
SECTIONS = (
    ("custom_components/cave_heating", "Heating"),
    ("custom_components/cave_cooling", "Cooling"),
    ("custom_components/cave_laundry", "Laundry"),
    ("custom_components/cave_garage", "Garage door"),
    ("custom_components/cave_bins", "Bins"),
    ("custom_components/cave_dwd", "Weather warnings"),
    ("custom_components/cave_batteries", "Batteries"),
    ("custom_components/cave_costs", "Costs"),
    ("ops/cave_ops", "The `cave` command"),
)
HEAD = """# Every message, in English and German

Which one is used is set by the helper **Language of messages and dashboard**
(`input_select.cave_message_language`): `English` or `Deutsch`. A name in braces, or `%(name)s`, is
replaced by a value when the message is made. Some entries are pieces of other sentences.

The last part lists the words of the dashboards (the heating's, the wall's, the neon look's and
the floor plan's); the same setting decides them.

This page is written from the tables the system reads (`texts.py` of each integration and of the
`cave` command, the notification package, `tools/cameras.py`, `tools/tv.py` and
`tools/dashboard_texts.py`) and checked against them by `tests/docs/test_messages.py`: change a
table, then this page.
"""


def tables_of(folder: Path) -> Mapping[str, Mapping[str, str]]:
    """The table of the ``texts.py`` in ``folder``, read without Home Assistant."""
    package = ModuleType(f"_texts_{folder.name}")
    package.__path__ = [str(folder)]
    sys.modules[package.__name__] = package
    spec = importlib.util.spec_from_file_location(f"{package.__name__}.texts", folder / "texts.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TEXTS


class Loader(yaml.SafeLoader):
    """The package's YAML, with Home Assistant's own tags left empty."""


Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def package_table() -> Mapping[str, Mapping[str, str]]:
    package = yaml.load(PACKAGE.read_text(encoding="utf-8"), Loader)  # noqa: S506
    return package["template"][0]["variables"]["texts"]


def cell(text: str) -> str:
    # "](" escaped, or a text with a link in it would be a link of the page.
    return " ".join(text.split()).replace("|", "\\|").replace("](", "]\\(")


def section(title: str, table: Mapping[str, Mapping[str, str]]) -> str:
    rows = [f"| {cell(entry['en'])} | {cell(entry['de'])} |" for entry in table.values()]
    return "\n".join([f"\n## {title}\n", "| English | Deutsch |", "|---|---|", *rows]) + "\n"


def page() -> str:
    parts = [HEAD, section("Notification package", package_table())]
    parts += [section(title, tables_of(ROOT / folder)) for folder, title in SECTIONS]
    parts.append(section("Indoor camera", CAMERA_TEXTS))
    parts.append(section("The TV (on its screen)", TV_TEXTS))
    parts.append(section("Dashboards", DASHBOARD_TEXTS))
    return "".join(parts)


def test_the_page_of_messages_is_what_the_tables_say() -> None:
    if os.environ.get("CAVE_WRITE_MESSAGES"):
        PAGE.write_text(page(), encoding="utf-8")
    assert PAGE.read_text(encoding="utf-8") == page()


DASHBOARD = "tools/dashboard_texts.py"
# (table, key): why the text may stay as it is.
CONFIRM = "asked of the person who is pressing the button to set the mode, on the dashboard"
SETTING = "names a temperature or a number of days to calculate with, not who is at home"
# H7, the holiday's warm-up: the owner's wording of 11 December 2026 (WP90, question 8). It is
# sent to the phone, so its wording is pinned below.
H7 = {
    "holiday_title": ("Holiday", "Urlaub"),
    "latest": (
        "until someone is home, at the latest until {when}",
        "bis jemand zu Hause ist, spätestens bis {when}",
    ),
    "holiday_home": (
        "Someone is home as the warm-up for the return begins, so the holiday ends now and "
        "every room follows its schedule again.",
        "Das Aufheizen beginnt, und es ist schon jemand zu Hause. Der Urlaub endet deshalb "
        "jetzt, und alle Räume folgen wieder ihrem Zeitplan.",
    ),
    "holiday_warmup": (
        "The holiday lasts {lasts}. The warm-up for the return has begun: every room that is "
        "switched on heats to {temperature} °C {latest}{kept}. Then the rooms follow their "
        "schedule again.",
        "Der Urlaub läuft {lasts}. Das Aufheizen für die Rückkehr hat begonnen: Alle "
        "eingeschalteten Räume heizen auf {temperature} °C, {latest}{kept}. Danach gilt wieder "
        "der Zeitplan.",
    ),
}
EXCEPTIONS = {
    **{("custom_components/cave_heating", key): "H7, pinned in H7" for key in H7},
    ("custom_components/cave_garage", "refusal_no_phone_home"): (
        "the error and the cover's attribute for a person's own command (rule G9), never sent"
    ),
    ("custom_components/cave_costs", "calc_follows_away"): (
        "a caveat of a calculation the person asked for, about a room's setting"
    ),
    (DASHBOARD, "leaving_confirmation"): CONFIRM,
    (DASHBOARD, "leaving_all_keep_one"): CONFIRM,
    (DASHBOARD, "leaving_all_keep_many"): CONFIRM,
    (DASHBOARD, "leaving_some_keep_one"): CONFIRM,
    (DASHBOARD, "leaving_some_keep_many"): CONFIRM,
    (DASHBOARD, "season_away"): "explains the mode on the dashboard, after login",
    (DASHBOARD, "holiday_warming_presence"): (
        "the holiday's card on the dashboard, after login, not a message"
    ),
    (DASHBOARD, "plan_outdated"): ("'move it away' is about a file, not about a person"),
    (DASHBOARD, "change_away_temperature"): SETTING,
    (DASHBOARD, "change_away_days"): SETTING,
}


def message_tables() -> dict[str, Mapping[str, Mapping[str, str]]]:
    """Every table there is, found rather than listed, so that a new one cannot be missed."""
    tables: dict[str, Mapping[str, Mapping[str, str]]] = {}
    for root in ("custom_components", "ops"):
        for path in sorted((ROOT / root).rglob("texts.py")):
            tables[path.parent.relative_to(ROOT).as_posix()] = tables_of(path.parent)
    for path in sorted((ROOT / "tools").glob("*.py")):
        if re.search(r"^TEXTS\b", path.read_text(encoding="utf-8"), re.MULTILINE):
            tables[f"tools/{path.name}"] = importlib.import_module(f"tools.{path.stem}").TEXTS
    for path in sorted((ROOT / "homeassistant" / "packages").glob("*.yaml")):
        for number, texts in enumerate(texts_of(yaml.load(path.read_text("utf-8"), Loader))):  # noqa: S506
            tables[f"{path.name}#{number}"] = texts
    return tables


def texts_of(node: object) -> list[Mapping[str, Mapping[str, str]]]:
    """The ``texts`` variables written anywhere in a package; an alias's repeat is there too."""
    found: list[Mapping[str, Mapping[str, str]]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            found += [value] if key == "texts" and isinstance(value, dict) else texts_of(value)
    elif isinstance(node, list):
        for value in node:
            found += texts_of(value)
    return found


def test_no_text_of_any_table_says_that_the_home_is_empty() -> None:
    tables = message_tables()
    # What the page of messages shows has to be among what was found.
    listed = {folder for folder, _ in SECTIONS}
    listed |= {"tools/cameras.py", "tools/tv.py", "tools/dashboard_texts.py"}
    assert listed <= set(tables)
    assert package_table() in tables.values()
    found = {
        (name, key)
        for name, table in tables.items()
        for key, entry in table.items()
        for language in ("en", "de")
        # The dashboard's words are only read by render_dashboard.py, never sent.
        if says_empty_home(entry[language], holiday=name != DASHBOARD)
    }
    assert found - set(EXCEPTIONS) == set()
    assert set(EXCEPTIONS) - found == set(), "an exception that no text needs any more"


@pytest.mark.parametrize(
    "text",
    [
        "Nobody is home, and a window is open: {rooms}.",
        "Niemand ist zu Hause und ein Fenster ist offen: {rooms}.",
        "No one is there.",
        "Everybody has left.",
        "You are out, and the dryer runs.",
        "The flat is empty.",
        "While you were away.",
        "Keiner ist daheim.",
        "Du bist unterwegs, der Trockner läuft.",
        "Alle sind weg.",
        "Während deiner Abwesenheit.",
        "Zu Hause ist niemand.",
        "Kein Handy ist zu Hause.",
        "Solange ihr weg seid.",
        "Während du unterwegs bist.",
        "Alle haben das Haus verlassen.",
        "Ihr seid nicht da.",
        "Die Wohnung ist gerade leer.",
        "You have left.",
        "All phones have left.",
        "The apartment is empty.",
        "The holiday lasts until Friday.",
        "Der Urlaub endet.",
        "Alle sind gegangen.",
        "Alle Handys sind weg.",
        "Es ist niemand mehr im Haus.",
        "Ihr seid verreist.",
        "Nobody is in.",
        "The last phone has left.",
    ],
)
def test_such_a_text_is_seen(text: str) -> None:
    assert says_empty_home(text)


def test_the_wording_of_the_excepted_holiday_message_is_the_owners() -> None:
    table = message_tables()["custom_components/cave_heating"]
    assert {key: (table[key]["en"], table[key]["de"]) for key in H7} == H7
