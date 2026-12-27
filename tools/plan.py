"""The floor plan's file ``cave/plan.yaml`` (concept sections 4.4, 4.5 and 6): its validator.

Usage as the validator, inside the Home Assistant container (where PyYAML is installed), as
``./cave apply``, the update's check of a new release and ``cave restore`` run it::

    python /cave/tools/plan.py /config/cave/plan.yaml --heating /config/cave/heating.yaml \
        [--lamps /config/cave/lamps.yaml] [--laundry /config/cave/laundry.yaml] \\
        [--tv /config/cave/tv.yaml] [--cameras /config/cave/cameras.yaml] [--edited]

The file is optional. With it, the dashboard generator puts the floor plan card into the Plan tab
(work package 70): the owner's geometry, drawn by the card, with the values of the rooms, the
lamps and the machines. The rooms it may name are those of ``rooms`` and ``watched_rooms`` of the
``heating.yaml``, the lamps those of the ``lamps.yaml``, the machines those of the
``laundry.yaml`` and the cameras those of the ``cameras.yaml`` it is applied with; the TV only
where there is a ``tv.yaml``. Nothing it names is an entity: the generator derives every entity
from those ids. Exit status 0 means the file is valid; one line on standard output says so. Exit
status 1 means it is not valid or cannot be read: standard error gets one line saying so, followed
by every problem found, one complete sentence per line, each naming the floor, room, lamp, machine
or camera and the field. Exit status 2 means the command was called wrongly.

Version 1 (the picture with positions in percent, work package 68) is not drawn any more. With
``--edited``, which ``cave apply`` passes, it is refused with a hint; without, which is how an
update's check and ``restore``'s check call this validator for an *applied* copy, it passes with a
line that says so, so that a home with an old applied copy can still update (the generator shows
the hint in the Plan tab).

The file, version 2 (``homeassistant/plan.example.yaml`` is an example)::

    version: 2
    floors:
      - id: ground                  # a-z, 0-9, _ and -, each once
        name: Ground floor
        view_box: [0, 0, 1000, 800] # x, y, width, height of the drawing
        rooms:
          - id: living_room         # a room of heating.yaml, once in the file; or
            shape: {rect: [20, 20, 400, 300]}        # or {polygon: [[x, y], ...]}
            label_box: [20, 20, 400, 160]            # optional
            guest_switch_at: [200, 250]              # optional, only for a guest room
          - name: Kitchen           # a room without a thermostat or sensor: a shape and a name
            shape: {rect: [420, 20, 200, 300]}
        outside:                    # shapes that are not the household's, hatched
          - {shape: {rect: [620, 20, 100, 300]}, label: Neighbour}
        lamps:    [{id: reading_lamp, at: [210, 260]}]
        machines: [{id: dryer, at: [500, 600]}]
        tv:       {at: [300, 80]}       # optional, on one floor; needs a tv.yaml
        cameras:  [{id: hall, at: [600, 60]}]    # optional; ids of cameras.yaml
        labels:   [{at: [60, 340], text: Entrance}]
        arrows:   [{points: [[60, 300], [60, 340]]}]
        walls_open: [[[420, 20], [420, 120]]]
        curtains:   [[[420, 200], [420, 300]]]

Nothing here imports Home Assistant.
"""

import argparse
import math
import re
import sys
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

# The lamps' validator reads YAML with the same strict loader, and knows the heating's rooms.
# Imported from the repository's root it is tools.lamps; run as /cave/tools/plan.py, also with
# `python -I`, it is the file beside this one.
if __package__:
    from tools import lamps as lamp_file
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lamps as lamp_file  # type: ignore[import-not-found, no-redef]

CURRENT_VERSION: Final = 2
EXIT_VALID: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2

MAX_FLOORS: Final = 6
MAX_ROOMS: Final = 40
MAX_POINTS: Final = 40
MAX_MARKS: Final = 40
"""Labels, arrows, open walls, curtains and outside shapes per floor."""
MAX_TEXT: Final = 40
MARGIN: Final = 0.05
"""How far a coordinate may lie outside its floor's ``view_box``: this part of the longer side."""

FLOOR_ID: Final = re.compile(r"^[a-z0-9_-]{1,40}$")
TOP_KEYS: Final = ("version", "floors")
FLOOR_KEYS: Final = (
    "id",
    "name",
    "view_box",
    "rooms",
    "outside",
    "lamps",
    "machines",
    "tv",
    "cameras",
    "labels",
    "arrows",
    "walls_open",
    "curtains",
)
ROOM_KEYS: Final = ("id", "name", "shape", "label_box", "guest_switch_at")

OUTDATED_HINT: Final = (
    "version 1 (the picture with positions in percent) is not drawn any more; rewrite "
    'cave/plan.yaml as version 2 (docs/dashboard-and-notifications.md, "The plan view"), or '
    "move the file away, then run ./cave apply"
)


class PlanError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = [lamp_file._sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


Point = tuple[float, float]
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Shape:
    """A room's outline: a rectangle or a polygon."""

    rect: Box | None = None
    polygon: tuple[Point, ...] = ()


@dataclass(frozen=True)
class Room:
    """A room of the plan: of ``heating.yaml`` by ``id``, or a ``name`` with no values."""

    shape: Shape
    id: str | None = None
    name: str | None = None
    label_box: Box | None = None
    guest_switch_at: Point | None = None


@dataclass(frozen=True)
class Outside:
    shape: Shape
    label: str | None = None


@dataclass(frozen=True)
class Placed:
    """A lamp's toggle, a machine's symbol or a camera's button."""

    id: str
    at: Point


@dataclass(frozen=True)
class Label:
    at: Point
    text: str


@dataclass(frozen=True)
class Floor:
    id: str
    name: str
    view_box: Box
    rooms: tuple[Room, ...] = ()
    outside: tuple[Outside, ...] = ()
    lamps: tuple[Placed, ...] = ()
    machines: tuple[Placed, ...] = ()
    labels: tuple[Label, ...] = ()
    arrows: tuple[tuple[Point, ...], ...] = ()
    walls_open: tuple[tuple[Point, Point], ...] = ()
    curtains: tuple[tuple[Point, Point], ...] = ()
    tv: Point | None = None
    cameras: tuple[Placed, ...] = ()


@dataclass(frozen=True)
class Plan:
    """The whole file, in the order of the file; ``outdated`` for an old, undrawn version."""

    version: int
    floors: tuple[Floor, ...] = ()
    outdated: bool = False


@dataclass
class _Known:
    """What the file may name: the ids of the files it is applied with."""

    rooms: Sequence[str]
    lamps: Sequence[str] | None
    machines: Sequence[str] | None
    seen_rooms: dict[str, str] = field(default_factory=dict)
    seen_lamps: dict[str, str] = field(default_factory=dict)
    seen_machines: dict[str, str] = field(default_factory=dict)
    tv: bool = False
    seen_tv: str = ""
    cameras: Sequence[str] | None = None
    seen_cameras: dict[str, str] = field(default_factory=dict)


def ids_of(data: object, key: str) -> tuple[str, ...]:
    """The ids of the entries of the list ``key`` of a parsed file; that file's own validator
    judges the rest, which ``cave apply`` runs on it before this one."""
    if not isinstance(data, Mapping) or not isinstance(data.get(key), list):
        return ()
    return tuple(
        item["id"]
        for item in data[key]
        if isinstance(item, Mapping) and isinstance(item.get("id"), str)
    )


def _read(path: Path) -> object:
    try:
        return lamp_file.read_file(path)
    except lamp_file.LampsError as err:
        raise PlanError(err.errors) from None


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


class _Floor:
    """Checks of one floor's fields; every problem names the floor and the field."""

    def __init__(self, errors: list[str], where: str) -> None:
        self.errors = errors
        self.where = where
        self.view: Box | None = None

    def fail(self, field_name: str, message: str) -> None:
        self.errors.append(f'{self.where}, field "{field_name}": {message}')

    def keys(self, name: str, entry: Mapping[Any, Any], known: Sequence[str]) -> None:
        for key in entry:
            if key not in known:
                self.fail(
                    f"{name}.{key}" if name else str(key),
                    f"is not a known field; the known fields are: {', '.join(known)}",
                )

    def items(self, name: str, raw: object, limit: int) -> list[Any]:
        if raw is None:
            return []
        if not isinstance(raw, list):
            self.fail(name, f"must be a list, but is {lamp_file._describe(raw)}")
            return []
        if len(raw) > limit:
            self.fail(name, f"has {len(raw)} entries; at most {limit} are allowed")
            return []
        return raw

    def text(self, name: str, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            self.fail(name, f"must be a text, but is {lamp_file._describe(value)}")
            return ""
        if len(value) > MAX_TEXT:
            self.fail(name, f"is {len(value)} characters long; at most {MAX_TEXT} are allowed")
        if any(unicodedata.category(char) in ("Cc", "Zl", "Zp", "Cs") for char in value):
            self.fail(name, "has a control character")
        return value

    def _inside(self, x: float, y: float) -> bool:
        if self.view is None:
            return True  # the view_box itself is already a problem
        left, top, width, height = self.view
        margin = MARGIN * max(width, height)
        return (
            left - margin <= x <= left + width + margin
            and top - margin <= y <= top + height + margin
        )

    def point(self, name: str, value: object) -> Point:
        if (
            not isinstance(value, list)
            or len(value) != 2
            or not all(_number(item) for item in value)
        ):
            self.fail(name, f"must be a point [x, y], but is {lamp_file._describe(value)}")
            return (0.0, 0.0)
        x, y = float(value[0]), float(value[1])
        if self.view is not None and not self._inside(x, y):
            self.fail(name, f"[{x:g}, {y:g}] lies outside the floor's view_box")
        return (x, y)

    def box(self, name: str, value: object, *, within: bool = True) -> Box | None:
        if (
            not isinstance(value, list)
            or len(value) != 4
            or not all(_number(item) for item in value)
        ):
            self.fail(name, f"must be [x, y, width, height], but is {lamp_file._describe(value)}")
            return None
        x, y, width, height = (float(item) for item in value)
        if width <= 0 or height <= 0:
            self.fail(name, "needs a width and a height above 0")
            return None
        if within and not (self._inside(x, y) and self._inside(x + width, y + height)):
            self.fail(name, "lies outside the floor's view_box")
        return (x, y, width, height)

    def shape(self, name: str, value: object) -> Shape:
        if not isinstance(value, Mapping) or len(value) != 1 or set(value) - {"rect", "polygon"}:
            self.fail(
                name,
                "must be {rect: [x, y, width, height]} or {polygon: [[x, y], ...]}, but is "
                f"{lamp_file._describe(value)}",
            )
            return Shape()
        if "rect" in value:
            return Shape(rect=self.box(f"{name}.rect", value["rect"]))
        raw = self.items(f"{name}.polygon", value["polygon"], MAX_POINTS)
        if isinstance(value["polygon"], list) and len(value["polygon"]) < 3:
            self.fail(f"{name}.polygon", "needs at least three points")
            return Shape()
        count = len(self.errors)
        points = tuple(self.point(f"{name}.polygon", item) for item in raw)
        if len(self.errors) == count and len(points) >= 3 and not _simple(points):
            self.fail(f"{name}.polygon", "has edges that cross or touch each other, or no area")
        return Shape(polygon=points)


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on(a: Point, b: Point, p: Point) -> bool:
    """Whether ``p``, on the line through ``a`` and ``b``, lies on the segment between them."""
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _meet(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Whether the segments ``ab`` and ``cd`` have a point in common."""
    one, two, three, four = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    if one * two < 0 and three * four < 0:
        return True
    return (
        (one == 0 and _on(a, b, c))
        or (two == 0 and _on(a, b, d))
        or (three == 0 and _on(c, d, a))
        or (four == 0 and _on(c, d, b))
    )


def _simple(points: Sequence[Point]) -> bool:
    """Whether the polygon has an area and no two edges that are not neighbours meet."""
    count = len(points)
    area = sum(
        points[i][0] * points[(i + 1) % count][1] - points[(i + 1) % count][0] * points[i][1]
        for i in range(count)
    )
    if area == 0:
        return False
    for i in range(count):
        a, b = points[i], points[(i + 1) % count]
        if a == b:
            return False
        for j in range(i + 1, count):
            if (j + 1) % count == i or (i + 1) % count == j:
                continue
            if _meet(a, b, points[j], points[(j + 1) % count]):
                return False
    return True


def _placed(
    check: _Floor,
    name: str,
    raw: object,
    known: Sequence[str] | None,
    seen: dict[str, str],
    missing: str,
    source: str,
) -> tuple[Placed, ...]:
    """The entries of ``lamps``, ``machines`` or ``cameras``: each an id of ``known``, once, with
    ``at``."""
    found: list[Placed] = []
    entries = check.items(name, raw, MAX_ROOMS)
    if entries and known is None:
        check.fail(name, f"the home has no {source}, so there is nothing to place; leave it out")
        return ()
    for index, entry in enumerate(entries):
        where = f"{name}[{index}]"
        if not isinstance(entry, Mapping):
            check.fail(
                where, f"must be a mapping with id and at, but is {lamp_file._describe(entry)}"
            )
            continue
        check.keys(where, entry, ("id", "at"))
        entry_id = entry.get("id")
        if not isinstance(entry_id, str):
            check.fail(f"{where}.id", f"must be an id, but is {lamp_file._describe(entry_id)}")
        elif entry_id not in (known or ()):
            names = ", ".join(f'"{item}"' for item in known or ()) or "none"
            check.fail(f"{where}.id", f'"{entry_id}" is not {missing}: {names}')
        elif entry_id in seen:
            check.fail(f"{where}.id", f'"{entry_id}" is already placed by {seen[entry_id]}')
        else:
            seen[entry_id] = f"{check.where}, {where}"
        at = check.point(f"{where}.at", entry.get("at"))
        found.append(Placed(str(entry_id), at))
    return tuple(found)


def _rooms(check: _Floor, raw: object, known: _Known) -> tuple[Room, ...]:
    rooms: list[Room] = []
    for index, entry in enumerate(check.items("rooms", raw, MAX_ROOMS)):
        where = f"rooms[{index}]"
        if not isinstance(entry, Mapping):
            check.fail(
                where, f"must be a mapping with a shape, but is {lamp_file._describe(entry)}"
            )
            continue
        check.keys(where, entry, ROOM_KEYS)
        room_id, name = entry.get("id"), entry.get("name")
        if (room_id is None) == (name is None):
            check.fail(where, 'needs "id" (a room of heating.yaml) or "name", and not both')
        if room_id is not None:
            if not isinstance(room_id, str) or room_id not in known.rooms:
                names = ", ".join(f'"{item}"' for item in known.rooms) or "none"
                check.fail(
                    f"{where}.id",
                    f'"{room_id}" is not a room of heating.yaml; its rooms are: {names}',
                )
            elif room_id in known.seen_rooms:
                check.fail(
                    f"{where}.id", f'"{room_id}" is already placed by {known.seen_rooms[room_id]}'
                )
            else:
                known.seen_rooms[room_id] = f"{check.where}, {where}"
        if name is not None:
            name = check.text(f"{where}.name", name)
        shape = check.shape(f"{where}.shape", entry.get("shape"))
        box = None
        if entry.get("label_box") is not None:
            box = check.box(f"{where}.label_box", entry["label_box"])
        switch_at = None
        if entry.get("guest_switch_at") is not None:
            switch_at = check.point(f"{where}.guest_switch_at", entry["guest_switch_at"])
        rooms.append(
            Room(
                shape,
                room_id if isinstance(room_id, str) else None,
                name,
                box,
                switch_at,
            )
        )
    return tuple(rooms)


def _tv(check: _Floor, raw: object, known: _Known) -> Point | None:
    """The floor's ``tv``: ``{at: [x, y]}``, once in the file, only in a home with a tv.yaml."""
    if raw is None:
        return None
    if not known.tv:
        check.fail("tv", "the home has no tv.yaml, so there is nothing to place; leave it out")
    elif not isinstance(raw, Mapping):
        check.fail("tv", f"must be a mapping with at, but is {lamp_file._describe(raw)}")
    elif known.seen_tv:
        check.fail("tv", f"the TV is already placed by {known.seen_tv}")
    else:
        check.keys("tv", raw, ("at",))
        known.seen_tv = check.where
        return check.point("tv.at", raw.get("at"))
    return None


def _floor(errors: list[str], index: int, raw: object, known: _Known, ids: set[str]) -> Floor:
    nothing = Floor("", "", (0, 0, 1, 1))
    if not isinstance(raw, Mapping):
        errors.append(f"floors[{index}]: must be a mapping, but is {lamp_file._describe(raw)}")
        return nothing
    floor_id = raw.get("id")
    where = f'floor "{floor_id}"' if isinstance(floor_id, str) else f"floors[{index}]"
    check = _Floor(errors, where)
    check.keys("", raw, FLOOR_KEYS)
    if not isinstance(floor_id, str) or not FLOOR_ID.fullmatch(floor_id):
        check.fail("id", "must be 1 to 40 of a-z, 0-9, _ and -")
    elif floor_id in ids:
        check.fail("id", f'"{floor_id}" is used twice')
    else:
        ids.add(floor_id)
    name = check.text("name", raw.get("name"))
    check.view = check.box("view_box", raw.get("view_box"), within=False)
    outside: list[Outside] = []
    for number, entry in enumerate(check.items("outside", raw.get("outside"), MAX_MARKS)):
        at = f"outside[{number}]"
        if not isinstance(entry, Mapping):
            check.fail(at, f"must be a mapping with a shape, but is {lamp_file._describe(entry)}")
            continue
        check.keys(at, entry, ("shape", "label"))
        label = None
        if entry.get("label") is not None:
            label = check.text(f"{at}.label", entry["label"])
        outside.append(Outside(check.shape(f"{at}.shape", entry.get("shape")), label))
    labels: list[Label] = []
    for number, entry in enumerate(check.items("labels", raw.get("labels"), MAX_MARKS)):
        at = f"labels[{number}]"
        if not isinstance(entry, Mapping):
            check.fail(
                at, f"must be a mapping with at and text, but is {lamp_file._describe(entry)}"
            )
            continue
        check.keys(at, entry, ("at", "text"))
        labels.append(
            Label(
                check.point(f"{at}.at", entry.get("at")),
                check.text(f"{at}.text", entry.get("text")),
            )
        )
    arrows: list[tuple[Point, ...]] = []
    for number, entry in enumerate(check.items("arrows", raw.get("arrows"), MAX_MARKS)):
        at = f"arrows[{number}]"
        points = entry.get("points") if isinstance(entry, Mapping) else None
        if not isinstance(entry, Mapping) or not isinstance(points, list) or len(points) < 2:
            check.fail(at, "must be a mapping with points, a list of at least two [x, y]")
            continue
        check.keys(at, entry, ("points",))
        arrows.append(
            tuple(
                check.point(f"{at}.points", item)
                for item in check.items(f"{at}.points", points, MAX_POINTS)
            )
        )
    segments: dict[str, tuple[tuple[Point, Point], ...]] = {}
    for key in ("walls_open", "curtains"):
        found: list[tuple[Point, Point]] = []
        for number, entry in enumerate(check.items(key, raw.get(key), MAX_MARKS)):
            at = f"{key}[{number}]"
            if not isinstance(entry, list) or len(entry) != 2:
                check.fail(at, "must be a segment [[x1, y1], [x2, y2]]")
                continue
            found.append((check.point(at, entry[0]), check.point(at, entry[1])))
        segments[key] = tuple(found)
    return Floor(
        str(floor_id),
        name,
        check.view or (0, 0, 1, 1),
        _rooms(check, raw.get("rooms"), known),
        tuple(outside),
        _placed(
            check,
            "lamps",
            raw.get("lamps"),
            known.lamps,
            known.seen_lamps,
            "a lamp of lamps.yaml; its lamps are",
            "lamps.yaml",
        ),
        _placed(
            check,
            "machines",
            raw.get("machines"),
            known.machines,
            known.seen_machines,
            "a machine of laundry.yaml; its machines are",
            "laundry.yaml",
        ),
        tuple(labels),
        tuple(arrows),
        segments["walls_open"],
        segments["curtains"],
        _tv(check, raw.get("tv"), known),
        _placed(
            check,
            "cameras",
            raw.get("cameras"),
            known.cameras,
            known.seen_cameras,
            "a camera of cameras.yaml; its cameras are",
            "cameras.yaml",
        ),
    )


def parse(
    data: object,
    heating: lamp_file.Heating,
    lamps: Sequence[str] | None,
    machines: Sequence[str] | None = None,
    *,
    edited: bool = False,
    has_tv: bool = False,
    cameras: Sequence[str] | None = None,
) -> Plan:
    """Validate a parsed ``plan.yaml`` against the heating's rooms and the ids of the lamps,
    machines and cameras it is applied with (``None``: there is no ``lamps.yaml``,
    ``laundry.yaml`` or ``cameras.yaml``); ``has_tv`` says that there is a ``tv.yaml``.
    An old version passes as ``outdated`` unless it is the file as edited (``edited``). Raises
    ``PlanError`` with every problem found."""
    if data is None:
        raise PlanError(['the file is empty; it needs at least "version: 2" and "floors"'])
    if not isinstance(data, Mapping):
        raise PlanError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise PlanError([f'field "version": must be a whole number, but is {version!r}'])
    if version == 1:
        if edited:
            raise PlanError([OUTDATED_HINT])
        return Plan(version, outdated=True)
    if version != CURRENT_VERSION:
        raise PlanError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"version {CURRENT_VERSION}"
            ]
        )
    errors: list[str] = [
        f'field "{key}": is not a known field; the known fields are: {", ".join(TOP_KEYS)}'
        for key in data
        if key not in TOP_KEYS
    ]
    raw = data.get("floors")
    if not isinstance(raw, list) or not raw:
        errors.append('field "floors": is required: a list of at least one floor')
        raw = []
    if len(raw) > MAX_FLOORS:
        errors.append(f'field "floors": has {len(raw)} floors; at most {MAX_FLOORS} are allowed')
        raw = []
    known = _Known([*heating.rooms, *sorted(heating.watched_rooms)], lamps, machines)
    known.tv = has_tv
    known.cameras = cameras
    ids: set[str] = set()
    floors = tuple(_floor(errors, index, item, known, ids) for index, item in enumerate(raw))
    if errors:
        raise PlanError(errors)
    return Plan(version, floors)


def load(
    path: Path,
    heating: lamp_file.Heating,
    lamps: Sequence[str] | None,
    machines: Sequence[str] | None = None,
    *,
    has_tv: bool = False,
    cameras: Sequence[str] | None = None,
) -> Plan:
    """Read and validate a ``plan.yaml``."""
    data = _read(path)
    try:
        return parse(data, heating, lamps, machines, has_tv=has_tv, cameras=cameras)
    except PlanError as err:
        raise PlanError([f"{path}: {error}" for error in err.errors]) from None


def load_lamp_ids(path: Path) -> tuple[str, ...]:
    """The ids of the lamps of the ``lamps.yaml`` at ``path``."""
    return ids_of(_read(path), "lamps")


def load_machine_ids(path: Path) -> tuple[str, ...]:
    """The ids of the machines of the ``laundry.yaml`` at ``path``."""
    return ids_of(_read(path), "machines")


def load_camera_ids(path: Path) -> tuple[str, ...]:
    """The ids of the cameras of the ``cameras.yaml`` at ``path``."""
    return ids_of(_read(path), "cameras")


def load_heating(path: Path) -> lamp_file.Heating:
    """The rooms of the ``heating.yaml`` at ``path``."""
    return lamp_file.heating_of(_read(path))


def _count(number: int, word: str) -> str:
    return f"{number} {word}{'s' if number != 1 else ''}"


def main(argv: Sequence[str] | None = None) -> int:
    """Validate the file named in ``argv`` against ``--heating``; return the exit status."""
    parser = argparse.ArgumentParser(
        prog="plan.py",
        description="Validate a plan.yaml against the heating.yaml, lamps.yaml, laundry.yaml, "
        "tv.yaml and cameras.yaml it is applied with.",
    )
    parser.add_argument("file", type=Path, help="the plan.yaml to validate")
    parser.add_argument(
        "--heating", type=Path, required=True, help="the heating.yaml it is applied with"
    )
    parser.add_argument(
        "--lamps", type=Path, help="the lamps.yaml it is applied with, in a home with lamps"
    )
    parser.add_argument(
        "--laundry", type=Path, help="the laundry.yaml it is applied with, in a home with one"
    )
    parser.add_argument(
        "--tv", type=Path, help="the tv.yaml it is applied with, in a home with one"
    )
    parser.add_argument(
        "--cameras", type=Path, help="the cameras.yaml it is applied with, in a home with one"
    )
    parser.add_argument(
        "--edited",
        action="store_true",
        help="the file as a person edits it, as `cave apply` passes it: version 1 is refused",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_USAGE if stop.code else EXIT_VALID
    path: Path = args.file
    try:
        lamps = load_lamp_ids(args.lamps) if args.lamps is not None else None
        machines = load_machine_ids(args.laundry) if args.laundry is not None else None
        cameras = load_camera_ids(args.cameras) if args.cameras is not None else None
        plan = parse(
            _read(path),
            load_heating(args.heating),
            lamps,
            machines,
            edited=args.edited,
            has_tv=args.tv is not None,
            cameras=cameras,
        )
    except PlanError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({_count(count, 'problem')}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    if plan.outdated:
        sys.stdout.write(f"{path} is valid: version 1, which is not drawn any more.\n")
        return EXIT_VALID
    rooms = sum(len(floor.rooms) for floor in plan.floors)
    lit = sum(len(floor.lamps) for floor in plan.floors)
    washed = sum(len(floor.machines) for floor in plan.floors)
    sys.stdout.write(
        f"{path} is valid: version {plan.version}, {_count(len(plan.floors), 'floor')}, "
        f"{_count(rooms, 'room')}, {_count(lit, 'lamp')} and {_count(washed, 'machine')}.\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main())
