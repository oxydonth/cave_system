"""The record of the heating's entities and of its diagnostics download (work package 118): two
files with one line for each, so that a pull request shows what it does to them.

    entities.txt   every entity of a home with every block of ``heating.yaml``: its id, its unique
                   id, its translation key, its category, the attributes the recorder leaves out,
                   and the block that brings it
    download.txt   every key of the controller's state, and what the download has of it: ``shown``,
                   ``left out`` (with ``**REDACTED**``, and all that is in it too), ``absent``,
                   ``otherwise`` (another value), or ``only there`` (not in the state). ``<room>``,
                   ``<entity>``, ``<day>`` and ``<number>`` stand for the keys of that kind, ``[]``
                   for the items of a list

An entity id or a unique id that changes loses what a person has set for it, and a key that is
shown is public with the next download somebody shares. After a change that is meant, write them
anew and read the diff::

    UPDATE_GOLDEN=1 uv run pytest tests/cave_heating/test_record.py

A new feature adds lines. What the features do is not in here: each has tests of its own.
"""

from __future__ import annotations

import difflib
import os
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Final

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.diagnostics import REDACTED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms

from custom_components.cave_heating import schema
from custom_components.cave_heating.const import DOMAIN
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.record_home import (
    BLOCKS,
    DEN_WINDOW,
    NEEDS,
    PHONE_A,
    PHONE_B,
    ROOMS,
    PlayedHome,
    at,
    full,
    only,
    without_blocks,
)

FILES: Final = Path(__file__).parent / "record"
_KINDS: Final = (
    (re.compile("|".join(ROOMS)), "<room>"),
    (re.compile(r"[a-z_]+\.[a-z0-9_]+"), "<entity>"),
    (re.compile(r"\d{4}-\d\d-\d\d"), "<day>"),
    (re.compile(r"-?\d+"), "<number>"),
)


@pytest.fixture
def expected_lingering_timers() -> bool:
    """Schedule helpers and calendars keep a timer for their next change."""
    return True


@pytest.fixture
async def played(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> PlayedHome:
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(at(1, 6, "23:00"))
    play = PlayedHome(hass, home, freezer, hass_storage)
    await play.furnish()
    return play


def compared(name: str, lines: list[str]) -> None:
    """The file of the record against what is so now, or written anew (``UPDATE_GOLDEN``)."""
    path = FILES / f"{name}.txt"
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    kept = path.read_text(encoding="utf-8").splitlines()
    if diff := list(difflib.unified_diff(kept, lines, path.name, "now", lineterm="", n=0)):
        said = "Not as recorded (written anew with UPDATE_GOLDEN=1):"
        pytest.fail("\n".join([said, *diff]), pytrace=False)


def of_heating(hass: HomeAssistant) -> dict[str, er.RegistryEntry]:
    entries = er.async_get(hass).entities.values()
    return {entry.entity_id: entry for entry in entries if entry.platform == DOMAIN}


async def test_the_entities(played: PlayedHome) -> None:
    await played.home.start(without_blocks())
    bare = set(of_heating(played.hass))
    brought: dict[str, set[str]] = {}
    for block in BLOCKS:
        await played.home.reload(only(block))
        brought[block] = set(of_heating(played.hass)) - bare
    await played.home.reload(full())
    # What the recorder was told when the class was made, but for what it leaves out of every entity
    # of the kind. ``_unrecorded_attributes`` set on the object would read the same and do nothing.
    left_out = {
        entity.entity_id: entity._state_info["unrecorded_attributes"]
        - entity._entity_component_unrecorded_attributes
        for platform in async_get_platforms(played.hass, DOMAIN)
        for entity in platform.entities.values()
    }
    lines = []
    for entity_id, entry in sorted(of_heating(played.hass).items()):
        says = [entry.unique_id, str(entry.translation_key)]
        if entry.entity_category is not None:
            says.append(entry.entity_category)
        if attributes := left_out[entity_id]:
            says.append(f"not recorded: {', '.join(sorted(attributes))}")
        blocks = [
            block
            for block, entities in brought.items()
            if entity_id in entities
            and not any(entity_id in brought[needed] for needed in NEEDS.get(block, ()))
        ]
        if entity_id not in bare:
            says.append(f"with {' or '.join(blocks) or 'more than one block'}")
        lines.append(f"{entity_id}: {'; '.join(says)}")
    compared("entities", lines)


_MISSING: Final = object()


def kind(key: object) -> str:
    return next((name for form, name in _KINDS if form.fullmatch(str(key))), str(key))


def seen(state: object, given: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Every key of ``state`` with what ``given``, the download, has of it."""
    if given is _MISSING:
        yield path, "absent"
    elif given == REDACTED:
        yield path, "left out"
    elif isinstance(state, Mapping) and isinstance(given, Mapping) and (state or given):
        for key, value in state.items():
            yield from seen(value, given.get(key, _MISSING), f"{path}.{kind(key)}".strip("."))
        for key in given.keys() - state.keys():
            yield f"{path}.{kind(key)}".strip("."), "only there"
    elif (
        isinstance(state, list)
        and isinstance(given, list)
        and len(state) == len(given)
        and any(isinstance(item, Mapping) for item in state)
    ):
        for item, shown in zip(state, given, strict=True):
            yield from seen(item, shown, f"{path}[]")
    else:
        yield path, "shown" if state == given else "otherwise"


async def test_the_download(played: PlayedHome) -> None:
    """On a Sunday night, on Monday while the pre-heat runs, then with an override, and after
    everybody has gone and left a window open: a key that is empty in one of them may have more in
    another."""
    found: dict[str, set[str]] = {}

    async def look() -> None:
        (entry,) = played.hass.config_entries.async_entries(DOMAIN)
        given = await async_get_config_entry_diagnostics(played.hass, entry)
        for path, what in seen(entry.runtime_data.diagnostics(), given):
            found.setdefault(path, set()).add(what)

    await played.start(full())
    await look()
    await played.until(at(1, 7, "05:30"))
    await look()
    await played.hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": "climate.cave_study", "temperature": 19.0},
        blocking=True,
    )
    await look()
    await played.set(DEN_WINDOW, to="on")
    await played.set(PHONE_A, PHONE_B, to="not_home")
    await played.until(at(1, 7, "06:30"))
    await look()
    lines = [
        f"{path}: {' or '.join(sorted(what))}"
        for path, what in sorted(found.items())
        # Empty at one moment and with more in it at another: the lines of what is in it say it.
        if what != {"shown"} or not any(o.startswith((f"{path}.", f"{path}[")) for o in found)
    ]
    compared("download", lines)


def test_the_home_has_every_block() -> None:
    """A block that is new in ``heating.yaml`` belongs into the home of the record."""
    assert BLOCKS.keys() == schema._TOP_KEYS - {"version", "defaults", "rooms", "timing"}
