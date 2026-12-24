"""Every sentence of cave_batteries, in English and German (concept section 4.5)."""

from __future__ import annotations

from typing import Final

from .language import Said, both

TEXTS: Final = {
    "title": both("Batteries soon", "Bald neue Batterien"),
    "soon": both("To change soon: {items}.", "Bald zu wechseln: {items}."),
    "item_week": both("{name} in about 1 week", "{name} in etwa 1 Woche"),
    "item_weeks": both("{name} in about {weeks} weeks", "{name} in etwa {weeks} Wochen"),
    "item_low": both("{name} is low now", "{name} ist jetzt schwach"),
    "item_soon": both("{name} soon", "{name} bald"),
    "item_typed": both("{item} ({count} x {type})", "{item} ({count} x {type})"),
    "buy": both(" To buy: {list}.", " Zu kaufen: {list}."),
    "piece": both("{count} x {type}", "{count} x {type}"),
    "message": both("{soon}{buy}", "{soon}{buy}"),
}


def say(key: str, /, **values: object) -> Said:
    """The sentence of ``key`` with ``values``."""
    return Said(TEXTS, key, values)
