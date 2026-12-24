"""The language of the messages (concept section 4.5): English or German.

Kept identical in cave_heating, cave_laundry, cave_costs, cave_cooling, cave_garage,
cave_bins, cave_dwd, cave_batteries and cave_push, held so by a test
(``tests/cave_heating/test_language.py``). Each of them has its own ``texts.py``, the table of
its sentences: per key one text per language, with named placeholders.

The setting is ``input_select.cave_message_language`` of the notification package, read when a
message is made, so a change needs no restart. Missing, unknown or unavailable means English.

A sentence from a table is a :class:`Said`: a text that reads as its English sentence and keeps
its key and its values, so that it can be written in the chosen language where it is shown or
sent. Nothing here raises for a key, a language or a value that is missing.

This module imports nothing from Home Assistant at run time.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

SETTING: Final = "input_select.cave_message_language"
ENGLISH: Final = "en"
GERMAN: Final = "de"
# The setting's options, as the notification package offers them.
OPTIONS: Final = {"English": ENGLISH, "Deutsch": GERMAN}

type Table = Mapping[str, Mapping[str, str]]

_PLACEHOLDER: Final = re.compile(r"\{(\w+)\}")
# A German abbreviation or date that ends a sentence has its full stop already.
_DOUBLE_STOP: Final = re.compile(
    r"((?:\b(?:Std|Min|Sek|Mo|Di|Mi|Do|Fr|Sa|So|Jan|Feb|Apr|Aug|Sept|Okt|Nov|Dez)|\d\d\.\d\d)\.)"
    r"\.(?!\.)"
)


def current(hass: HomeAssistant) -> str:
    """The language the setting names now."""
    state = hass.states.get(SETTING)
    return ENGLISH if state is None else OPTIONS.get(state.state, ENGLISH)


def both(english: str, german: str) -> dict[str, str]:
    """One entry of a table."""
    return {ENGLISH: english, GERMAN: german}


class Value:
    """A value that each language writes in its own way."""

    def write(self, language: str) -> str:
        """The value in ``language``."""
        raise NotImplementedError


class Num(Value):
    """A number, formatted as ``spec`` says; German writes a decimal comma."""

    def __init__(self, value: object, spec: str = "") -> None:
        """Keep the number and its format."""
        self.value = value
        self.spec = spec

    def write(self, language: str) -> str:
        """``20.5``, or ``20,5``."""
        try:
            text = format(self.value, self.spec) if self.spec else str(self.value)
        except TypeError, ValueError:
            text = str(self.value)
        return text.replace(".", ",") if language == GERMAN else text


class Date(Value):
    """A day: ``2030-01-07``, or ``07.01.2030``."""

    def __init__(self, value: date) -> None:
        """Keep the day."""
        self.value = value

    def write(self, language: str) -> str:
        """The day in ``language``."""
        return f"{self.value:%d.%m.%Y}" if language == GERMAN else f"{self.value:%Y-%m-%d}"


class Stamp(Value):
    """A day and a time: ``2030-01-07 13:00``, or ``07.01.2030 13:00``."""

    def __init__(self, value: datetime) -> None:
        """Keep the moment, in the zone it is to be written in."""
        self.value = value

    def write(self, language: str) -> str:
        """The moment in ``language``."""
        return f"{Date(self.value.date()).write(language)} {self.value:%H:%M}"


class Joined(Value):
    """Pieces in a row, ``between`` each two and ``last`` before the last; both may be pieces of
    a table themselves (" and ")."""

    def __init__(
        self, items: Sequence[object], between: object = ", ", last: object | None = None
    ) -> None:
        """Keep the pieces."""
        self.items = tuple(items)
        self.between = between
        self.last = last

    def write(self, language: str) -> str:
        """The row in ``language``."""
        parts = [written(item, language) for item in self.items]
        between = written(self.between, language)
        if self.last is None or len(parts) < 2:
            return between.join(parts)
        return f"{between.join(parts[:-1])}{written(self.last, language)}{parts[-1]}"


def written(value: object, language: str) -> str:
    """Any value as a text in ``language``; a text that no table made stays as it is."""
    if isinstance(value, Said):
        return value.in_(language)
    if isinstance(value, Value):
        return value.write(language)
    if value is None:
        return ""
    return str(value)


def render(table: Table, key: str, language: str, values: Mapping[str, object]) -> str:
    """The sentence of ``key``: in ``language``, else in English, else the key itself. A
    placeholder without a value is left out. Never raises. A value is put in as it is: a name
    with braces or percent signs stays as the file has it."""
    entry = table.get(key) or {}
    template = entry.get(language) or entry.get(ENGLISH) or key

    def fill(match: re.Match[str]) -> str:
        try:
            return written(values.get(match[1]), language)
        except Exception:  # a message is never lost to one of its values
            return ""

    sentence = _PLACEHOLDER.sub(fill, template)
    return _DOUBLE_STOP.sub(r"\1", sentence) if language == GERMAN else sentence


class Said(str):
    """A sentence of a table: as a text it is the English one."""

    __slots__ = ("key", "table", "values")

    table: Table
    key: str
    values: dict[str, object]

    def __new__(cls, table: Table, key: str, values: Mapping[str, object]) -> Said:
        """The sentence of ``key`` with ``values``."""
        said = super().__new__(cls, render(table, key, ENGLISH, values))
        said.table = table
        said.key = key
        said.values = dict(values)
        return said

    def in_(self, language: str) -> str:
        """The sentence in ``language``, as a plain text."""
        return render(self.table, self.key, language, self.values)

    def __copy__(self) -> Said:
        """A sentence does not change."""
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> Said:
        """A sentence does not change."""
        return self

    def __reduce__(self) -> tuple[type[str], tuple[str]]:
        """Pickled, it is its English text."""
        return str, (str(self),)


# --- A sentence as stored data ----------------------------------------------------------------


def to_data(value: object) -> object:
    """A sentence, or a value of one, as plain JSON values."""
    if isinstance(value, Said):
        return {
            "key": value.key,
            "values": {name: to_data(item) for name, item in value.values.items()},
        }
    if isinstance(value, Num):
        number = value.value
        plain = number if isinstance(number, int | float | str) else str(number)
        return {"num": plain, "spec": value.spec}
    if isinstance(value, Date):
        return {"date": value.value.isoformat()}
    if isinstance(value, Stamp):
        return {"stamp": value.value.isoformat()}
    if isinstance(value, Joined):
        return {
            "joined": [to_data(item) for item in value.items],
            "between": to_data(value.between),
            "last": to_data(value.last),
        }
    if isinstance(value, Value):
        return written(value, ENGLISH)
    if value is None or isinstance(value, bool | int | float):
        return value
    return str(value)


def from_data(table: Table, data: object) -> object:
    """What ``to_data`` wrote, read back; anything else as it is."""
    if isinstance(data, Mapping):
        if "num" in data:
            return Num(data["num"], str(data.get("spec", "")))
        if "date" in data:
            return Date(date.fromisoformat(str(data["date"])))
        if "stamp" in data:
            return Stamp(datetime.fromisoformat(str(data["stamp"])))
        if "joined" in data:
            items = data["joined"]
            return Joined(
                [from_data(table, item) for item in items] if isinstance(items, list) else [],
                from_data(table, data.get("between", ", ")),
                from_data(table, data.get("last")),
            )
        key, values = data.get("key"), data.get("values")
        if isinstance(key, str) and key in table and isinstance(values, Mapping):
            return Said(
                table, key, {str(name): from_data(table, item) for name, item in values.items()}
            )
    return data


def restored(table: Table, text: str, data: object) -> str:
    """A stored sentence: ``data`` when it says the same as the English ``text`` beside it, else
    the text as it is (stored by an older release, or unreadable)."""
    try:
        said = from_data(table, data)
    except Exception:  # the text stands all the same
        return text
    return said if isinstance(said, Said) and str(said) == text else text
