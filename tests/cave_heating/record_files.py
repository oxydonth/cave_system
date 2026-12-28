"""What ``test_record.py`` keeps of a played home, and how it is written so that a person can read
it and a change shows where it belongs.

A table has a block for each entity (or part of the state file, or of the download) and a line for
each thing it says, with all its values over the days in that line::

    preset_mode: 01 eco | 02 comfort | 07 away

The number is the moment of ``days.txt`` at which the value was first seen; a value without one was
there from the block's first moment and never changed, and ``-`` means it was gone. ``[0]`` is the
first item of a list. In the download a mark says what the person gets of it: ``note_download``.

What repeats is written once: what came at one moment and stayed (``05 a: 1; b: 2``), or was there
between two (``05 to 08 a: 1``), shares a row, and rooms with the same values at the same moments
share a name, ``rooms.(den|study).dry``. A moment has no year and no seconds that are 0
(``01-07T09:00Z``).

Nothing is written that differs from one run to the next: moments are rounded to the second (the
simulated clock moves in microseconds past each timer), figures to three decimals (the rest of the
last place depends on the processor), and no id that Home Assistant makes up is kept.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any, Final

import pytest
from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import storage as ha_storage
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.util import dt as dt_util

import custom_components.cave_heating as cave_heating
from custom_components.cave_heating.const import DOMAIN, STORAGE_KEY
from custom_components.cave_heating.diagnostics import async_get_config_entry_diagnostics
from custom_components.cave_heating.features import Feature
from custom_components.cave_heating.runtime import HeatingRuntime

WIDTH: Final = 118
SHORT: Final = 6  # a piece that never begins a line of its own
GONE: Final = "-"
#: In the download: as the state file has it at the same moment.
KEPT: Final = "="
#: In the download: not in the controller's state.
ADDED: Final = "+"
NOTICES: Final = "the repair notices"
#: Lists that get longer, the book of days' warm-ups of a room.
GROWING: Final = {"lines"}
#: Mappings that come and go as one, the warm-up that runs and what the pre-heat planned of it.
WHOLE: Final = {"running", "run"}
#: The integrations whose services the heating only reads from.
_READ: Final = {"calendar", "schedule", "weather", "homeassistant", DOMAIN}
#: The year that is played.
YEAR: Final = 2030
#: Every room of the played home.
ROOMS: Final = ("den", "kitchen", "study", "hall", "cellar", "bath")
_ROOM: Final = re.compile(rf"(?<=[._])({'|'.join(ROOMS)})(?=[._]|$)")
_MOMENT: Final = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?([+-]\d\d:\d\d|Z)?")
_WORDS: Final = {
    language: json.loads(
        (Path(cave_heating.__file__).parent / "translations" / f"{language}.json").read_text(
            encoding="utf-8"
        )
    )["exceptions"]
    for language in ("en", "de")
}


def whole(moment: datetime) -> datetime:
    """The nearest second."""
    return (moment + timedelta(milliseconds=500)).replace(microsecond=0)


def _short(moment: datetime) -> str:
    """``01-07T09:00Z``: the year unless it is the played one, the seconds unless they are 0, and
    ``Z`` for ``+00:00``."""
    text = whole(moment).isoformat().removeprefix(f"{YEAR}-")
    clock, sign, zone = text.partition("+")
    return clock.removesuffix(":00") + ("Z" if zone == "00:00" else sign + zone)


def for_rooms(names: Iterable[str]) -> list[str]:
    """The names in their order, those that differ in the room alone as one:
    ``rooms.(den|study).dry``."""
    found: dict[str, list[str]] = {}
    for name in names:
        match = _ROOM.search(name)
        rest = name if match is None else f"{name[: match.start()]}*{name[match.end() :]}"
        found.setdefault(rest, []).append("" if match is None else match[0])
    return [
        rest.replace("*", rooms[0] if len(rooms) == 1 else f"({'|'.join(rooms)})")
        for rest, rooms in found.items()
    ]


def plain(value: Any) -> Any:
    """``value`` without what differs from run to run (see the module's docstring)."""
    if isinstance(value, bool) or value is None or isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, datetime):
        return _short(value)
    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, set | frozenset):
        return sorted(plain(item) for item in value)
    if isinstance(value, list | tuple):
        return [plain(item) for item in value]
    text = str(value)
    if _MOMENT.fullmatch(text):
        return _short(datetime.fromisoformat(text))
    return text


def shown(value: Any) -> str:
    """A value on one line; a text without quotes unless it could be taken for something else."""
    value = plain(value)
    if isinstance(value, str) and value and value == value.strip() and "|" not in value:
        try:
            json.loads(value)
        except ValueError:
            if value != GONE:
                return value
    return json.dumps(value, ensure_ascii=False)


def leaves(
    data: Mapping[str, Any], path: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Every value of nested mappings with its path. A list is one value, unless it is a list of
    mappings or one that grows: then each of its items is one."""
    for key, value in data.items():
        here = (*path, str(key))
        if isinstance(value, Mapping) and value and key not in WHOLE:
            yield from leaves(value, here)
        elif (
            isinstance(value, list) and value and (key in GROWING or isinstance(value[0], Mapping))
        ):
            for index, item in enumerate(value):
                yield (*here, f"[{index}]"), item
        else:
            yield here, value


def _place(path: tuple[str, ...]) -> tuple[str, str]:
    """The block and the line of a value: a block for each part and for each room, and one for the
    parts that are a single value."""
    if len(path) == 1:
        return "(single values)", path[0]
    depth = 2 if path[0] == "rooms" and len(path) > 2 else 1
    return ".".join(path[:depth]), ".".join(path[depth:])


class Table:
    """Blocks of lines, each with its values over the moments."""

    def __init__(self) -> None:
        self.blocks: dict[str, dict[str, list[tuple[int, str]]]] = {}
        self.here: dict[str, list[tuple[int, str]]] = {}

    def note(self, moment: int, says: Mapping[str, Mapping[str, str]]) -> None:
        """What every block says at ``moment``. One that is not among them is gone, and keeps its
        lines for when it is back; so is a line that its block no longer has."""
        for block in {**self.blocks, **says}:
            self._add(self.here.setdefault(block, []), moment, "there" if block in says else GONE)
        for block, values in says.items():
            lines = self.blocks.setdefault(block, {})
            for key in {**lines, **values}:
                # What was empty and is not any more has lines of its own for what is in it.
                if key in values or not any(name.startswith(f"{key}.") for name in values):
                    self._add(lines.setdefault(key, []), moment, values.get(key, GONE))

    @staticmethod
    def _add(line: list[tuple[int, str]], moment: int, value: str) -> None:
        if (line[-1][1] if line else GONE) != value:
            line.append((moment, value))

    def text(self) -> list[str]:
        """The blocks by name: in one row what was there from a moment on and never changed, in
        another what was there between two, and a line for each value that changed; the rooms
        that had the same values at the same moments share it."""
        written: list[str] = []
        for block, lines in sorted(self.blocks.items()):
            here = self.here[block]
            since = here[0][0]
            written += ["", block]
            rows: dict[tuple[int, ...], dict[str, list[str]]] = {(since,): {}}
            changed: dict[tuple[tuple[int, str], ...], list[str]] = {}
            for key, line in lines.items():
                if len(line) == 1 or (len(line) == 2 and line[1][1] == GONE):
                    row = rows.setdefault(tuple(moment for moment, _ in line), {})
                    row.setdefault(line[0][1], []).append(key)
                else:
                    changed.setdefault(tuple(line), []).append(key)
            for moments, row in sorted(rows.items()):
                same = [
                    f"{name}: {value}"
                    for value, keys in row.items()
                    if not value.startswith(KEPT)
                    for name in for_rooms(keys)
                ]
                start = f"{' to '.join(f'{moment:02}' for moment in moments)} "
                if moments == (since,):
                    start = ""
                    if len(here) > 1 or since > 1:
                        same.insert(0, " | ".join(_over_time(here)))
                if same:
                    written += wrapped(f"  {start}", same, ";")
                for value, keys in row.items():
                    if value.startswith(KEPT):
                        written += wrapped(f"  {start}{value}: ", for_rooms(keys), ",")
            for values, keys in changed.items():
                for name in for_rooms(keys):
                    written += wrapped(f"  {name}: ", _over_time(values), " |")
        return written


def _over_time(values: Iterable[tuple[int, str]]) -> list[str]:
    return [f"{moment:02} {value}" for moment, value in values]


def wrapped(start: str, pieces: list[str], between: str, width: int = WIDTH) -> list[str]:
    lines, line, empty = [], start, True
    for index, piece in enumerate(pieces):
        piece = f"{piece}{between}" if index + 1 < len(pieces) else piece
        if not empty and len(line) + len(piece) > width and len(piece) > SHORT:
            lines.append(line.rstrip())
            line, empty = "      ", True
        line += f"{piece} "
        empty = False
    return [*lines, line.rstrip()]


def _clock(times: list[datetime]) -> list[str]:
    """The times of a day by the hour, ``06:15 30-45``: at a quarter past six and every minute from
    half past. A state file is written five seconds after what changed it: those are left out, and
    a time with other seconds has them."""
    written: list[str] = []
    hours: dict[int, list[int]] = {}

    def tell() -> None:
        for hour, minutes in hours.items():
            runs: list[list[int]] = []
            for minute in minutes:
                if runs and minute == runs[-1][-1] + 1:
                    runs[-1].append(minute)
                else:
                    runs.append([minute])
            told = [
                f"{run[0]:02}-{run[-1]:02}" if len(run) > 2 else " ".join(f"{m:02}" for m in run)
                for run in runs
            ]
            written.append(f"{hour:02}:{' '.join(told)}")
        hours.clear()

    for time in times:
        if time.second == 5:
            hours.setdefault(time.hour, []).append(time.minute)
        else:
            tell()
            written.append(f"{time:%H:%M:%S}")
    tell()
    return written


def refusal(err: HomeAssistantError) -> list[str]:
    """Which refusal it is, and what the person reads in English and in German."""
    key, values = err.translation_key, err.translation_placeholders or {}
    if err.translation_domain != DOMAIN or key is None:
        return [f"refused: {type(err).__name__}: {err}"]
    words = [_WORDS[language][key]["message"].format(**values) for language in ("en", "de")]
    return [f"refused ({type(err).__name__} {key})", *words]


def _all(hooks: list[str], of: str) -> str:
    return f"  {', then '.join(hooks)}{of}: every feature in its order"


EVALUATION: Final = "  an evaluation, as the first one"

#: What a feature will be asked by an entity or the download, in no order that counts, and
#: ``turn``, which is not guarded, since a refusal has to reach the person. Work package 118 adds
#: these five; what they give is in the other files.
ASKED: Final = frozenset({"is_on", "attributes", "turn", "reports", "download"})


class Hooks:
    """Which feature's hook the controller calls, in the order it does."""

    #: Every hook of the interface, a new one included.
    NAMES: Final = tuple(
        name
        for name, item in vars(Feature).items()
        if callable(item) and not name.startswith("_") and name not in ASKED
    )

    def __init__(self, runtime: HeatingRuntime) -> None:
        self.features = [feature.name for feature in runtime._features]
        #: The hook, the feature and the room asked about.
        self.calls: list[tuple[str, str, str | None]] = []
        self._inside: set[str] = set()
        self._evaluation: list[str] = []
        for feature in runtime._features:
            for hook in self.NAMES:
                self._watch(feature, hook)

    def _watch(self, feature: Feature[Any], hook: str) -> None:
        call = getattr(feature, hook)

        def watched(*args: Any, **kwargs: Any) -> Any:
            if feature.name in self._inside:  # what a hook does with its own feature
                return call(*args, **kwargs)
            room = args[0].config.id if hook.startswith("room_") else None
            self.calls.append((hook, feature.name, room))
            self._inside.add(feature.name)
            try:
                return call(*args, **kwargs)
            finally:
                self._inside.discard(feature.name)

        setattr(feature, hook, watched)

    def told(self) -> list[str]:
        """The calls since the last time, a line for each hook asked of one feature after the
        other."""
        calls, self.calls = self.calls, []
        lines: list[str] = []
        before: list[str] = []  # the hooks of one room that every feature had one after the other
        for hook, group in groupby(calls, key=lambda item: item[0]):
            asked = [(name, room) for _, name, room in group]
            rooms = list(dict.fromkeys(room for _, room in asked if room is not None))
            of = f" of {', '.join(rooms)}" if rooms else ""
            if asked == [(name, room) for room in rooms or [None] for name in self.features]:
                if len(rooms) == 1 and lines and lines[-1] == _all(before, of):
                    lines.pop()
                    before.append(hook)
                else:
                    before = [hook]
                lines.append(_all(before, of))
            elif asked == [(name, room) for name in self.features for room in rooms]:
                lines += wrapped(f"  {hook}: ", [f"every feature in its order, each{of}"], "")
            else:
                names = [name if room is None else f"{name} ({room})" for name, room in asked]
                lines += wrapped(f"  {hook}: ", names, ",")
        return self._shorter(lines)

    def _shorter(self, lines: list[str]) -> list[str]:
        """An evaluation that asks what the first one asked, and in its order, in one line."""
        kept: list[str] = []
        while lines:
            begins = lines[0].startswith("  read_home")
            ends = [index for index, line in enumerate(lines) if line.startswith("  room_moments")]
            if begins and ends:
                evaluation, lines = lines[: ends[0] + 1], lines[ends[0] + 1 :]
                known = evaluation == self._evaluation
                self._evaluation = self._evaluation or evaluation
                kept += [EVALUATION] if known else evaluation
            else:
                kept.append(lines.pop(0))
        counted = [(line, len(list(same))) for line, same in groupby(kept)]
        return [f"{line} x{n}" if n > 1 else line for line, n in counted]


class Record:
    """Everything a played home did, in the order of the days and by entity."""

    def __init__(self, hass: HomeAssistant, storage: dict[str, Any]) -> None:
        self.hass, self.storage = hass, storage
        self.moments = 0
        self.days: list[str] = []
        self.entities, self.states = Table(), Table()
        self.stored, self.download = Table(), Table()
        #: What the state file held at the last moment that notes it, by path.
        self._kept: dict[tuple[str, ...], str] = {}
        self._written: dict[str, Any] = {}
        self._writes: dict[str, list[tuple[datetime, list[str]]]] = {}
        self._buttons: list[tuple[str, str]] = []
        self._refused: list[list[str]] = []
        self._day: str | None = None
        hass.bus.async_listen(EVENT_CALL_SERVICE, self._on_call)

    def watch_the_state_files(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Each writing of a state file is an event, with the parts that changed."""
        original = ha_storage._FileStoreIO.async_write
        record = self

        async def write(self: Any, *args: Any) -> None:
            await original(self, *args)
            if self._key.startswith(DOMAIN):
                record._on_write(self._key)

        monkeypatch.setattr(ha_storage._FileStoreIO, "async_write", write)

    # --- The days -------------------------------------------------------------------------------

    def event(self, text: str, *more: str) -> None:
        """Something happened now."""
        self._tell_writes()
        now = whole(dt_util.now())
        if (day := f"{now:%a %d %b}") != self._day:
            self._day = day
            self.days += ["", f"=== {day} ==="]
        self.days.append(f"{now:%H:%M:%S} {text}")
        self.days += [f"         {line}" for text in more for line in text.splitlines()]

    @contextmanager
    def refusals(self) -> Iterator[list[str]]:
        """What the person reads when what they do is refused; the same words are written once. The
        list has the refusal's key afterwards."""
        refused: list[str] = []
        try:
            yield refused
        except HomeAssistantError as err:
            refused.append(str(err.translation_key))
            what, *words = refusal(err)
            self.event(what, *([] if words in self._refused else words))
            self._refused.append(words)

    def button(self, title: str) -> str:
        """What the button ``title`` of the newest message with one sends."""
        return next(action for name, action in reversed(self._buttons) if name == title)

    @callback
    def _on_call(self, event: Event) -> None:
        domain, service = event.data["domain"], event.data["service"]
        data = dict(event.data["service_data"])
        entities = data.pop("entity_id", None)
        if domain in ("script", "persistent_notification"):
            self._on_message(f"{domain}.{service}", data)
            return
        for entity in [entities] if isinstance(entities, str) else entities or ():
            if domain not in _READ and not entity.partition(".")[2].startswith("cave_"):
                values = "".join(f" {key}={shown(value)}" for key, value in data.items())
                self.event(f"command: {entity} {service}{values}")

    def _on_message(self, service: str, data: dict[str, Any]) -> None:
        """A message with all its fields, in the order the script is given them."""
        lines = []
        rest = []
        for key, value in data.items():
            if key == "actions":
                for action in value:
                    self._buttons.append((action["title"], action["action"]))
                    lines.append("button: " + " ".join(f"{k}={v}" for k, v in action.items()))
                rest.append("actions")
            elif key in ("title", "message", "ui_message"):
                lines.append(f"{key}: {value}")
            else:
                rest.append(f"{key}={value}")
        self.event(service, *lines, " ".join(rest))

    def _on_write(self, key: str) -> None:
        data = self.storage[key]["data"]
        before = self._written.get(key, {})
        self._written[key] = data
        parts = []
        for name in sorted({*before, *data}):
            old, new = before.get(name), data.get(name)
            if old == new:
                continue
            if name in ("home", "rooms") and isinstance(old, dict) and isinstance(new, dict):
                parts += [
                    f"{name}.{key}" for key in sorted({*old, *new}) if old.get(key) != new.get(key)
                ]
            else:
                parts.append(name)
        self._writes.setdefault(key, []).append((whole(dt_util.now()), parts))

    def _tell_writes(self) -> None:
        """The writes since the last event, a line for each file: when, and what was new."""
        writes, self._writes = self._writes, {}
        for key, times in sorted(writes.items()):
            new = Counter(part for _, parts in times for part in parts)
            often = [part if n == 1 else f"{part} x{n}" for part, n in sorted(new.items())]
            *earlier, last = _clock([when for when, _ in times])
            parts = [*earlier, f"{last}: {often[0] if often else 'nothing new'}", *often[1:]]
            self.days += wrapped(f"  wrote {key} at ", parts, ",")

    # --- The moments ----------------------------------------------------------------------------

    def moment(self, name: str, *, kept: bool = False) -> None:
        """Everything the home shows now, and with ``kept`` what the state files hold."""
        self.moments += 1
        self.event(f"--- {self.moments:02} {name} ---")
        self._note_entities()
        if kept:
            self._note_storage()

    def _note_entities(self) -> None:
        registry, devices = er.async_get(self.hass), dr.async_get(self.hass)
        objects = {
            entity.entity_id: entity
            for platform in async_get_platforms(self.hass, DOMAIN)
            for entity in platform.entities.values()
        }
        here: dict[str, dict[str, str]] = {}
        for entry in registry.entities.values():
            if entry.platform != DOMAIN:
                continue
            device = devices.async_get(entry.device_id) if entry.device_id else None
            says = {
                "unique id": entry.unique_id,
                "translation key": str(entry.translation_key),
                "name": str(entry.original_name),
                "device": "none" if device is None else str(device.name),
            }
            if entry.entity_category is not None:
                says["category"] = str(entry.entity_category)
            if entry.name is not None:
                says["the person's own name"] = entry.name
            entity = objects.get(entry.entity_id)
            if entity is not None and (left_out := _not_recorded(entity)):
                says["not recorded"] = ", ".join(sorted(left_out))
            here[entry.entity_id] = says
        self.entities.note(self.moments, here)

        states: dict[str, dict[str, str]] = {NOTICES: self._notices()}
        for state in self.hass.states.async_all():
            if state.entity_id not in here:
                continue
            says = {"state": shown(state.state)}
            attributes = {k: v for k, v in state.attributes.items() if k != "friendly_name"}
            says |= {".".join(path): shown(value) for path, value in leaves(attributes)}
            states[state.entity_id] = says
        self.states.note(self.moments, states)

    def _notices(self) -> dict[str, str]:
        notices = {}
        for (domain, issue_id), issue in ir.async_get(self.hass).issues.items():
            if domain == DOMAIN and issue.active:
                values = shown(issue.translation_placeholders or {})
                notices[issue_id] = f"{issue.translation_key} {values}"
        return notices

    def _note_storage(self) -> None:
        says: dict[str, dict[str, str]] = {}
        # The hidden entities are kept by the registry's id, which it makes up.
        names = {entry.id: entry.entity_id for entry in er.async_get(self.hass).entities.values()}
        self._kept = {}
        for key in sorted(self.storage):
            if key.startswith(DOMAIN):
                if key == STORAGE_KEY:
                    kept = leaves(self.storage[key]["data"])
                    self._kept = {path: shown(value) for path, value in kept}
                for path, value in leaves(self.storage[key]["data"]):
                    block, name = _place(tuple(names.get(part, part) for part in path))
                    says.setdefault(f"{key}: {block}", {})[name] = shown(value)
        # A set of rooms may have been written in any order.
        self.stored.note(
            self.moments, {key: dict(sorted(part.items())) for key, part in says.items()}
        )

    async def note_download(self) -> None:
        """The controller's state, and what the person who downloads it gets of it: ``x`` marks a
        value left out, ``x^`` one that is left out with what it is part of, ``x-`` one that is
        missing without a word, ``->`` one that reads otherwise, and ``+`` one that only the
        download has. What the state file has as well is not written twice: ``= x`` stands for
        the value of ``stored.txt`` at the same moment, left out."""
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        given = await async_get_config_entry_diagnostics(self.hass, entry)
        says: dict[str, dict[str, str]] = {}
        state = entry.runtime_data.diagnostics()
        for path, value in leaves(state):
            block, name = _place(path)
            kept = shown(value) == self._kept.get(tuple(p for p in path if p != "state"))
            says.setdefault(block, {})[name] = _marked(value, *_followed(given, path), kept=kept)
        for path, value in leaves(given):
            if _followed(state, path)[0] is _MISSING:
                block, name = _place(path)
                says.setdefault(block, {})[name] = f"{shown(value)} {ADDED}"
        self.download.note(self.moments, says)


def _not_recorded(entity: Entity) -> frozenset[str]:
    """What the recorder is told to leave out, but for what Home Assistant leaves out of every
    entity of the kind. ``_unrecorded_attributes`` is read once, when the class is made: set on
    the object, it says the same and the recorder keeps the attribute."""
    told = entity._state_info["unrecorded_attributes"]
    return told - entity._entity_component_unrecorded_attributes


_MISSING: Final = object()


def _followed(given: Any, path: tuple[str, ...]) -> tuple[Any, str]:
    """What the download has at ``path``, and how a value reads that is not there."""
    for key in path:
        if given == REDACTED:
            return _MISSING, "x^"
        if key.startswith("[") and isinstance(given, list) and int(key[1:-1]) < len(given):
            given = given[int(key[1:-1])]
        elif isinstance(given, Mapping) and key in given:
            given = given[key]
        else:
            return _MISSING, "x-"
    return given, ""


def _marked(value: Any, given: Any, missing: str = "x-", *, kept: bool = False) -> str:
    """``value`` on one line, with what the download does to it or to a part of it. Of one that is
    ``kept`` so in the state file only the marks: its value is in ``stored.txt``."""
    text = KEPT if kept else shown(value)
    if given is _MISSING:
        return f"{text} {missing}"
    if given == value:
        return text
    if given == REDACTED:
        return f"{text} x"
    if isinstance(value, Mapping) and isinstance(given, Mapping):
        parts = {
            key: _marked(item, given.get(key, _MISSING), kept=kept) for key, item in value.items()
        }
        parts |= {key: f"{shown(item)} {ADDED}" for key, item in given.items() if key not in value}
        if not kept:
            return f"{{{', '.join(f'"{key}": {part}' for key, part in parts.items())}}}"
        marks = (f"{key}{part.removeprefix(KEPT)}" for key, part in parts.items() if part != KEPT)
        return f"{KEPT} but {', '.join(marks)}"
    return f"{text} -> {shown(given)}"
