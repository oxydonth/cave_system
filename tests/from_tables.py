"""Whatever a test causes an integration to say has to be a sentence of its table (WP73).

Each integration's ``conftest.py`` watches the places where a message is made, so every message
that any of its tests causes is checked, not only those of a test written for the language.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterator
from typing import Any

import pytest


def _from_the_component() -> bool:
    """Whether the code two frames up is an integration's, not a test's."""
    return "custom_components" in sys._getframe(2).f_code.co_filename


def watch(
    monkeypatch: pytest.MonkeyPatch,
    cls: type,
    fields: tuple[str, ...],
    found: list[str],
    said: type,
    pushed: Callable[[Any], bool] = lambda _: True,
    rendered: set[str] | None = None,
) -> None:
    """Note in ``found`` every ``cls`` an integration makes with a text in ``fields`` that is
    not a sentence of a table (``said``); ``pushed`` leaves out what is only shown again, and
    ``rendered`` holds texts already written from a sentence (``watch_rendering``)."""
    original = cls.__init__

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        if _from_the_component() and pushed(self):
            for name in fields:
                value = getattr(self, name)
                from_table = isinstance(value, said) or (rendered and value in rendered)
                if value is not None and not from_table:
                    found.append(f"{cls.__name__}.{name}: {value!r}")

    monkeypatch.setattr(cls, "__init__", init)


def watch_problems(
    monkeypatch: pytest.MonkeyPatch, binary_sensor: Any, found: list[str], said: type
) -> None:
    """The same for the ``messages`` a problem sensor shows."""
    original = binary_sensor.written

    def written(value: object, language: str) -> str:
        if not isinstance(value, said):
            found.append(f"problem: {value!r}")
        return str(original(value, language))

    monkeypatch.setattr(binary_sensor, "written", written)


def watch_rendering(
    monkeypatch: pytest.MonkeyPatch, module: Any, said: type, rendered: set[str]
) -> None:
    """Note in ``rendered`` what ``module`` writes from a sentence before it makes the message,
    as the reminders do, which keep the text they send."""
    original = module.written

    def written(value: object, language: str) -> str:
        text = str(original(value, language))
        if isinstance(value, said):
            rendered.add(text)
        return text

    monkeypatch.setattr(module, "written", written)


# What no German sentence has: a doubled full stop, or a date as a machine writes it.
FLAW = re.compile(r"(?<!\.)\.\.(?!\.)|\d{4}-\d{2}-\d{2}")


def watch_german(monkeypatch: pytest.MonkeyPatch, said: type) -> Iterator[list[str]]:
    """Every sentence an integration makes during a test, written in German at its end; yields
    the list that then holds those with a ``FLAW``."""
    made: list[Any] = []
    original = said.__new__

    def new(cls: type, *args: Any) -> Any:
        sentence = original(cls, *args)
        made.append(sentence)
        return sentence

    monkeypatch.setattr(said, "__new__", new)
    flawed: list[str] = []
    yield flawed
    flawed += sorted({german for item in made if FLAW.search(german := item.in_("de"))})
