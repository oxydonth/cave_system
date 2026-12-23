"""``docs/messages.md``: every message in both languages (WP73), written from the tables.

The page is what the owner reads; this test keeps it the tables'. After a change of a table,
write it anew with ``CAVE_WRITE_MESSAGES=1 uv run pytest tests/docs/test_messages.py``.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import yaml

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
