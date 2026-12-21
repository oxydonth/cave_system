"""What a card of the generated dashboard is, for the inventory of work package 68.

``card_key`` names a card by what it shows: its type with its entity and name, its heading, the
entities of a list or a graph, or the text of a markdown card.
``tests/tools/golden/before_wp68.yaml`` holds the keys of every card of the dashboards of three
golden homes as the generator made them before the package (``python -m tests.tools.inventory``,
run once with that generator), so that ``test_start_view.py`` can find each of them in today's
dashboard.
"""

import hashlib
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml


def card_key(card: dict[str, Any]) -> str:
    kind = card["type"]
    if kind == "heading":
        return f"heading: {card['heading']}"
    if "entity" in card:
        name = card.get("name")
        return f"{kind}: {card['entity']}" + (f" ({name})" if isinstance(name, str) else "")
    if kind in ("entities", "history-graph", "statistics-graph"):
        rows = [row if isinstance(row, str) else row.get("entity") for row in card["entities"]]
        if any(row is None for row in rows):
            rows = [str(row) for row in card["entities"]]
        return f"{kind}: {', '.join(str(row) for row in rows)}"
    if kind == "markdown":
        digest = hashlib.sha256(card["content"].encode()).hexdigest()[:16]
        return f"markdown: {digest}"
    return f"{kind}: {sorted(card)}"


def cards_by_view(dashboard: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every top-level card of every view, with the view's path."""
    for view in dashboard["views"]:
        for section in view["sections"]:
            for card in section["cards"]:
                yield view["path"], card


def keys(dashboard: dict[str, Any]) -> list[str]:
    return [f"{path} | {card_key(card)}" for path, card in cards_by_view(dashboard)]


if __name__ == "__main__":
    found = {
        Path(name).stem.removesuffix("_before"): keys(yaml.safe_load(Path(name).read_text()))
        for name in sys.argv[1:]
    }
    sys.stdout.write(yaml.safe_dump(found, allow_unicode=True, sort_keys=True, width=1000))
