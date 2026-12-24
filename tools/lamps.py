"""The lamps' file ``cave/lamps.yaml`` (concept section 18.4): its validator, and the automations
of rule B3 that the dashboard generator makes from its applied copy.

Usage as the validator, inside the Home Assistant container (where PyYAML is installed), as
``./cave apply``, the update's check of a new release and ``cave restore`` run it::

    python /cave/tools/lamps.py /config/cave/lamps.yaml --heating /config/cave/heating.yaml \
        [--garage /config/cave/garage.yaml] [--laundry /config/cave/laundry.yaml | --no-laundry]

The rooms a lamp may name are those of the ``heating.yaml`` given with ``--heating``, the one it is
applied with. In a home with a garage door, ``--garage`` names the ``garage.yaml`` applied with it:
its ``relay`` and ``contact`` (concept section 13.5) are refused as a lamp, because a lamp's tile
toggles its entity at a tap, and the relay is a push on the door opener's button past every rule
of section 13. In a home with a laundry, ``--laundry`` names the ``laundry.yaml`` applied with it:
a lamp that is a machine's ``switch`` is refused, because a machine's plug is never switched (rules
L1 and B10); ``--no-laundry`` says that there is none. Exit status 0 means the file is valid; one
line on standard output says so. Exit
status 1 means it is not valid or cannot be read: standard error gets one line saying so, followed
by every problem found, one complete sentence per line, each naming the lamp and the field. Exit
status 2 means the command was called wrongly.

The file, version 1::

    version: 1
    lamps:
      - id: living_room_lamp           # an ASCII slug, unique in the file
        name: Living room lamp         # shown on the dashboard
        entity: switch.living_room_lamp  # the plug's switch, or its light
        room: living_room              # optional: a room of `rooms` in heating.yaml
        off_when_away: true            # optional, default true (rule B3)
        dusk:                          # optional (rule B9): on at dusk while someone is home
          minutes_from_sunset: -30     # optional, default 0: -30 is 30 minutes before sunset
          off_at: "22:00"              # the time it goes off; before 12:00 is after midnight
    remote:                            # optional (rule B4): what the remote's buttons do
      - event: event.sbbt_104cus_53b4_button_1  # a button's event entity
        press: press                   # the kind of press
        lamp: living_room_lamp         # the id of the lamp it toggles
    good_night:                        # optional (rules B10 to B16): the button "Good night"
      stays_on: [living_room_lamp]     # optional: lamps that "Good night" leaves alone

Rule B3 (concept section 18.3) becomes two automations, ``away_automations()``: one switches off
every lamp that is on once each time the home becomes away (``binary_sensor.cave_home_occupied``
from ``on`` to ``off`` while ``presence`` is configured, ``select.cave_home_mode`` to ``away`` from
``auto`` or ``off``, and ``sensor.cave_holiday`` to ``holiday`` from one of its other states while
``holiday`` is configured); the other switches off a lamp whose plug comes back from
``unavailable`` and is on while the home is away. A lamp with ``off_when_away: false``, and one
whose room has ``follows_away: false``, is in neither. The entity IDs of the home are the
contracts of concept sections 5.2 and 5.11.

Rules B4 and B5 (work package 65) become one automation per mapping of ``remote``, after B3's:
triggered by Home Assistant's ``event.received`` for that button's event entity and kind of
press, it toggles the lamp, in the mode ``queued``, with a stable ``id`` made from the kind and
the button (``remote_automations()``). The validator refuses every other action.

Rule B9 (decided on 20 December 2026) becomes one automation per lamp with ``dusk``,
after the remote's (``dusk_automations()``): Home Assistant's own ``sun`` trigger switches the
lamp on at sunset plus ``minutes_from_sunset`` while someone is home, the occupancy sensor's change
from ``off`` to ``on`` does the same between that moment and ``off_at``, and the ``time`` trigger
switches it off at ``off_at``. Only these edges act, so a hand change in between holds.

Rules B17 to B20 and B22 (work package 80) become two automations per lamp with ``lived_in``,
after the dusk rule's (``lived_in_automations()``): while a holiday is in effect and nobody is
home, one draws every minute whether the lamp goes on or off, and the other switches it off at
``off_at`` and whenever the look ends. Nothing but the first switches it on.

Rules B10 to B16 (work package 76) become the automation "everything off" while the file has a
lamp, and "good night" while it also has ``good_night`` (``button_automations()``): a press of
``input_button.cave_everything_off`` or ``input_button.cave_good_night`` switches off the lamps
that are on, those of ``stays_on`` left out of "good night". Nothing
here imports Home Assistant or ``cave_heating``, which never reads this file.
"""

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

CURRENT_VERSION: Final = 1
EXIT_VALID: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2

LAMP_ID: Final = re.compile(r"^[a-z0-9][a-z0-9_]*$")
ENTITY_ID: Final = re.compile(r"^[a-z0-9_]+\.[a-z0-9_]+$")
LAMP_DOMAINS: Final = ("switch", "light")
TOP_KEYS: Final = frozenset({"version", "lamps", "remote", "good_night"})
GOOD_NIGHT_KEYS: Final = frozenset({"stays_on"})
LAMP_KEYS: Final = frozenset({"id", "name", "entity", "room", "off_when_away", "dusk", "lived_in"})
DUSK_KEYS: Final = frozenset({"minutes_from_sunset", "off_at"})
DUSK_MINUTES: Final = 180
"""The furthest the dusk moment may be from sunset, before or after it, in minutes (rule B9): three
hours, which keeps it in the evening wherever the sun sets in a German winter or summer."""
LIVED_IN_MINUTES: Final = (-60, 180)
"""The furthest the start of a ``lived_in`` evening may be from sunset, in minutes (rule B18)."""
LIVED_IN_OFF_AT: Final = ("18:00", "23:59")
"""The range of a ``lived_in``'s ``off_at``: the same evening, never in the night."""
LIVED_IN_UNTIL: Final = "06:00"
"""Until when a lamp past its ``off_at`` is switched off every minute (rule B19)."""
CLOCK_TIME: Final = re.compile(r"^([01][0-9]|2[0-3]):([0-5][0-9])$")
NOON: Final = 12 * 60
"""An ``off_at`` before 12:00 is after midnight, in the night after the dusk moment; one from
12:00 on is the same evening (rule B9)."""
MAPPING_KEYS: Final = frozenset({"event", "press", "lamp"})
PRESSES: Final = (
    "press",
    "double_press",
    "triple_press",
    "long_press",
    "long_double_press",
    "long_triple_press",
    "hold_press",
)
"""The kinds of press the remote sends (concept section 18.4), as Home Assistant's BTHome
integration names them in its event entities' ``event_type``."""
NOT_SENT: Final = {
    "hold_release": "BTHome lists it, but the Shelly BLU RC Button 4 does not send it",
}
"""Kinds of press that BTHome knows and the remote never sends: a mapping of one would never act."""
BUTTON_ENTITY: Final = re.compile(r"_button_(\d+)$")

# The home's entities that B3 reads (concept sections 5.2 and 5.11), and their states.
OCCUPIED: Final = "binary_sensor.cave_home_occupied"
HOME_MODE: Final = "select.cave_home_mode"
HOLIDAY: Final = "sensor.cave_holiday"
HOLIDAY_IN_EFFECT: Final = ("holiday", "warmup")
HOLIDAY_OVER: Final = ("off", "planned")
LIVED_IN_PAUSE: Final = "input_boolean.cave_lived_in_pause"
"""The helper "Holiday lamps paused" of packages/cave_lamps.yaml (rule B17)."""
HOLIDAY_BEFORE: Final = ("off", "planned", "warmup")
"""The states of ``sensor.cave_holiday`` other than ``holiday`` (section 5.11): a change from one
of them to ``holiday`` is the holiday taking effect. A change from ``unavailable`` or ``unknown``,
or the sensor's first state, is none of them."""

MADE: Final = "Made from cave/lamps.yaml."
"""How each automation says where it comes from (concept section 18.3, rule B3): read-only in
Home Assistant, it is changed in that file and ``./cave apply``."""
OFF_WHEN_AWAY_ID: Final = "cave_lamps_off_when_away"
BACK_WHILE_AWAY_ID: Final = "cave_lamps_off_when_back_while_away"
REMOTE_ID_PREFIX: Final = "cave_remote_"
"""A mapping's automation has the id ``cave_remote_<press>_<object id of the event entity>``: no
kind of press followed by ``_`` begins another, so two mappings never share an id."""
DUSK_ID_PREFIX: Final = "cave_lamp_dusk_"
"""A lamp's dusk automation has the id ``cave_lamp_dusk_<lamp id>``: lamp ids are unique."""
LIVED_IN_ID_PREFIX: Final = "cave_lamp_lived_in_"
LIVED_IN_END_ID_PREFIX: Final = "cave_lamp_lived_in_end_"
"""A lamp with ``lived_in`` has ``cave_lamp_lived_in_<lamp id>`` and
``cave_lamp_lived_in_end_<lamp id>``. The validator refuses a lamp ``x`` and a lamp ``end_x``
that both have the key, whose ids would be the same."""
START_WAIT_MINUTES: Final = 5
"""How long the check at a start of Home Assistant waits for the lamp's plug and the occupancy
sensor to report (rule B19)."""
HOME_MODES_HOME: Final = ("auto", "off")
"""The home modes in which the dusk rule takes the home as not sent away (rule B9)."""
EVERYTHING_OFF_BUTTON: Final = "input_button.cave_everything_off"
GOOD_NIGHT_BUTTON: Final = "input_button.cave_good_night"
"""The two helpers of packages/cave_lamps.yaml whose press the buttons of the dashboards send."""
EVERYTHING_OFF_ID: Final = "cave_lamps_everything_off"
GOOD_NIGHT_ID: Final = "cave_lamps_good_night"
REPORT_SECONDS: Final = 5
"""How long a toggle waits for the plug to report its new state, so that a press queued behind
it toggles from that state and not from the one before."""
CREATED_SECONDS: Final = 0.1
"""The first press of a button creates its event entity with that press as its first state, and
Home Assistant's BTHome integration (2026.12.2, ``__init__.py`` and ``event.py``) then writes the
same press to it once more, within the same call: a change of the entity's state a millisecond
after its first, which ``event.received`` takes for a new event. A change written less than this
long after the button's last one, of any kind, is that second write, not a press: no button
reports two presses so close together. The two writes are compared by when Home Assistant wrote
them (``last_changed``), as an absolute difference, and not by the entity's state: Home Assistant
makes an event entity's state rise by at least a millisecond with every event, also when the
server's clock is set back, while ``last_changed`` follows the clock."""
AUTOMATIONS_FILE: Final = "lamps.yaml"
"""The file in the directory of generated automations that holds the lamps' automations."""
AUTOMATIONS_HEADER: Final = (
    "# Generated by tools/render_dashboard.py from the applied lamps.yaml (concept section 18.4)\n"
    "# by `./cave apply` and `cave update`. Do not edit: the next regeneration overwrites it.\n"
)


class LampsError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = [_sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


def _sentence(text: str) -> str:
    """One complete sentence on one line: capitalised, ending with a full stop."""
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else f"{text}."


# ---------------------------------------------------------------------------------------------
# Reading the files
# ---------------------------------------------------------------------------------------------

_INT_TAG: Final = "tag:yaml.org,2002:int"
_FLOAT_TAG: Final = "tag:yaml.org,2002:float"


class _StrictLoader(yaml.SafeLoader):
    """YAML 1.1 as PyYAML reads it, with the traps that heating.yaml's reader removes: a key given
    twice is an error instead of the last one winning, and ``10:00`` stays a text instead of a
    base-60 number."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        self.flatten_mapping(node)
        seen: set[Any] = set()
        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if isinstance(key, str | int | float | bool) and key in seen:
                raise yaml.constructor.ConstructorError(
                    "while reading a mapping",
                    node.start_mark,
                    f"found the key {key!r} twice",
                    key_node.start_mark,
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


_StrictLoader.yaml_implicit_resolvers = {
    first: [(tag, regexp) for tag, regexp in resolvers if tag not in (_INT_TAG, _FLOAT_TAG)]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_StrictLoader.add_implicit_resolver(
    _INT_TAG,
    re.compile(r"^(?:[-+]?0b[0-1_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+)$"),
    list("-+0123456789"),
)
_StrictLoader.add_implicit_resolver(
    _FLOAT_TAG,
    re.compile(
        r"^(?:[-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+][0-9]+)?"
        r"|\.[0-9_]+(?:[eE][-+][0-9]+)?"
        r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"
    ),
    list("-+0123456789."),
)


def read_file(path: Path) -> object:
    """Parse the file as YAML. Raises ``LampsError`` for a missing, unreadable or broken file."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise LampsError([f"the file {path} does not exist"]) from None
    except (OSError, UnicodeDecodeError) as err:
        raise LampsError([f"the file {path} cannot be read: {err}"]) from None
    try:
        return yaml.load(text, Loader=_StrictLoader)  # noqa: S506  (a SafeLoader subclass)
    except RecursionError:
        raise LampsError([f"the file {path} is nested too deeply to be read"]) from None
    except ValueError as err:
        raise LampsError([f"the file {path} contains a value that cannot be read: {err}"]) from None
    except yaml.MarkedYAMLError as err:
        where = ""
        if err.problem_mark is not None:
            where = f" (line {err.problem_mark.line + 1}, column {err.problem_mark.column + 1})"
        problem = " ".join(part for part in (err.context, err.problem) if part)
        raise LampsError([f"the file {path} is not valid YAML: {problem}{where}"]) from None
    except yaml.YAMLError as err:
        raise LampsError([f"the file {path} is not valid YAML: {err}"]) from None


@dataclass(frozen=True)
class Heating:
    """What the lamps read of ``heating.yaml``: nothing else of it. ``cave_heating``'s own
    validator judges that file; what does not look like a room is skipped here."""

    rooms: Mapping[str, bool]
    """Each room of ``rooms`` by its id, with its ``follows_away`` (concept section 5.1)."""
    watched_rooms: frozenset[str] = frozenset()
    """The ids of ``watched_rooms``: rooms without a thermostat, with no page and no
    ``follows_away``."""
    presence: bool = False
    """Whether ``presence`` names an entity: without, the home always counts as occupied."""
    holiday: bool = False
    """Whether ``holiday`` is configured, so that ``sensor.cave_holiday`` exists."""
    guest: str | None = None
    """The helper of ``guest_mode`` (concept section 5.19): switching it on is no arrival."""


def heating_of(data: object) -> Heating:
    """The parts of a parsed ``heating.yaml`` that the lamps read."""
    if not isinstance(data, Mapping):
        return Heating(rooms={})
    rooms: dict[str, bool] = {}
    raw_rooms = data.get("rooms")
    for room in raw_rooms if isinstance(raw_rooms, list) else []:
        if isinstance(room, Mapping) and isinstance(room.get("id"), str):
            # Only an explicit false keeps a room out of the away setback, as cave_heating reads it.
            rooms.setdefault(room["id"], room.get("follows_away", True) is not False)
    watched: set[str] = set()
    raw_watched = data.get("watched_rooms")
    for room in raw_watched if isinstance(raw_watched, list) else []:
        if isinstance(room, Mapping) and isinstance(room.get("id"), str):
            watched.add(room["id"])
    presence = data.get("presence")
    block = data.get("guest_mode")
    entity = block.get("entity") if isinstance(block, Mapping) else None
    return Heating(
        rooms=rooms,
        watched_rooms=frozenset(watched),
        presence=bool(presence) if isinstance(presence, str | list) else False,
        holiday=data.get("holiday") is not None,
        guest=entity if isinstance(entity, str) else None,
    )


def load_heating(path: Path) -> Heating:
    """The parts the lamps read of the ``heating.yaml`` at ``path``."""
    return heating_of(read_file(path))


GARAGE_KEYS: Final = ("relay", "contact")
"""The keys of ``garage.yaml`` (concept section 13.5) whose entities may never be a lamp."""


def garage_of(data: object) -> Mapping[str, str]:
    """The garage door's entities that no lamp may name, from a parsed ``garage.yaml``: each
    entity ID by the key that names it. ``cave_garage``'s own validator judges that file; a key
    it names that is not a whole entity ID here is a problem, never left out. Raises
    ``LampsError``. A file that is not a mapping, or one without ``relay`` or ``contact``, gives
    no entity here: it relies on ``cave_garage``'s validator, which ``cave apply`` runs on that
    file before this one and which refuses it."""
    if not isinstance(data, Mapping):
        return {}
    errors = [
        f'Field "{key}" of garage.yaml: must be an entity ID (domain.object_id), but is '
        f"{_describe(data[key])}"
        for key in GARAGE_KEYS
        if key in data and not (isinstance(data[key], str) and ENTITY_ID.fullmatch(data[key]))
    ]
    if errors:
        raise LampsError(errors)
    return {data[key]: key for key in GARAGE_KEYS if key in data}


def load_garage(path: Path) -> Mapping[str, str]:
    """The entities of the ``garage.yaml`` at ``path`` that no lamp may name."""
    data = read_file(path)
    try:
        return garage_of(data)
    except LampsError as err:
        raise LampsError([f"{path}: {error}" for error in err.errors]) from None


def laundry_of(data: object) -> Mapping[str, str]:
    """The machines' plugs that no lamp may name, from a parsed ``laundry.yaml``: the id of each
    machine by its ``switch``. ``cave_laundry``'s own validator judges that file, which ``cave
    apply`` runs too. A machine without ``switch`` gives nothing here, so that a lamp that is its
    plug is not seen (docs/lamps.md says so)."""
    machines = data.get("machines") if isinstance(data, Mapping) else None
    return {
        machine["switch"]: str(machine.get("id", "?"))
        for machine in (machines if isinstance(machines, list) else [])
        if isinstance(machine, Mapping) and isinstance(machine.get("switch"), str)
    }


def load_laundry(path: Path) -> Mapping[str, str]:
    """The plugs of the ``laundry.yaml`` at ``path`` that no lamp may name."""
    return laundry_of(read_file(path))


# ---------------------------------------------------------------------------------------------
# Validating the lamps' file
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Dusk:
    """A lamp's key ``dusk`` (rule B9): on at sunset plus ``minutes`` while someone is home, off
    at ``off_at``."""

    minutes: int
    off_at: str
    """``HH:MM``, local time."""

    @property
    def after_midnight(self) -> bool:
        """Whether ``off_at`` is in the night after the dusk moment (before 12:00)."""
        hours, minutes = self.off_at.split(":")
        return int(hours) * 60 + int(minutes) < NOON

    @property
    def offset(self) -> str:
        """The offset from sunset as Home Assistant reads it: ``-00:15:00``."""
        sign = "-" if self.minutes < 0 else ""
        hours, minutes = divmod(abs(self.minutes), 60)
        return f"{sign}{hours:02d}:{minutes:02d}:00"

    @property
    def words(self) -> str:
        """The dusk moment in words: "30 minutes before sunset", "sunset"."""
        if self.minutes == 0:
            return "sunset"
        count = abs(self.minutes)
        unit = "minute" if count == 1 else "minutes"
        return f"{count} {unit} {'before' if self.minutes < 0 else 'after'} sunset"


@dataclass(frozen=True)
class Lamp:
    """One lamp: the plug that switches it."""

    id: str
    name: str
    entity: str
    room: str | None = None
    off_when_away: bool = True
    dusk: Dusk | None = None
    """Rule B9, only for a lamp with the key."""
    lived_in: Dusk | None = None
    """Rules B17 to B20, only for a lamp with the key: the evening from sunset plus ``minutes``
    to ``off_at``, which is never after midnight."""

    @property
    def domain(self) -> str:
        return self.entity.split(".", 1)[0]


def button_number(event: str) -> int | None:
    """The number of an event entity whose ID ends in ``_button_1``, or ``None`` for one the
    owner renamed."""
    match = BUTTON_ENTITY.search(event)
    return int(match.group(1)) if match else None


def button_label(event: str) -> str:
    """How the dashboard and the automation's name call a button: "Button 1" for an event entity
    whose ID ends in ``_button_1``, as Home Assistant's BTHome integration names them, and the
    entity ID itself for one the owner renamed."""
    number = button_number(event)
    return event if number is None else f"Button {number}"


def press_words(press: str) -> str:
    """A kind of press in words: ``long_double_press`` is "long double press"."""
    return press.replace("_", " ")


@dataclass(frozen=True)
class ButtonMapping:
    """One mapping of ``remote`` (rule B4): a kind of press of a button toggles a lamp."""

    event: str
    press: str
    lamp: Lamp

    @property
    def button(self) -> str:
        return button_label(self.event)

    @property
    def automation_id(self) -> str:
        return f"{REMOTE_ID_PREFIX}{self.press}_{self.event.split('.', 1)[1]}"

    @property
    def words(self) -> str:
        """The mapping as the dashboard says it (rule B7): "Button 1: Living room lamp" for a
        press, "Button 2, long press: Winter garden lamp" for another kind."""
        kind = "" if self.press == "press" else f", {press_words(self.press)}"
        return f"{self.button}{kind}: {self.lamp.name}"


@dataclass(frozen=True)
class Lamps:
    """The whole file, with the heating it was validated against."""

    version: int
    lamps: tuple[Lamp, ...]
    heating: Heating
    remote: tuple[ButtonMapping, ...] = ()
    """The mappings of ``remote`` in the order of the file; none without the key."""
    stays_on: frozenset[str] | None = None
    """The ids of the lamps that "Good night" leaves alone; ``None`` without ``good_night``."""

    @property
    def good_night(self) -> tuple[Lamp, ...]:
        """The lamps "Good night" switches (rule B10): none without ``good_night``, else all but
        ``stays_on``. "Everything off" switches all of ``lamps``."""
        if self.stays_on is None:
            return ()
        return tuple(lamp for lamp in self.lamps if lamp.id not in self.stays_on)

    def in_room(self, room_id: str) -> tuple[Lamp, ...]:
        """The lamps that name ``room_id``, in the order of the file."""
        return tuple(lamp for lamp in self.lamps if lamp.room == room_id)

    @property
    def at_dusk(self) -> tuple[Lamp, ...]:
        """The lamps with ``dusk`` (rule B9), in the order of the file."""
        return tuple(lamp for lamp in self.lamps if lamp.dusk is not None)

    @property
    def lived_in(self) -> tuple[Lamp, ...]:
        """The lamps with ``lived_in`` (rule B17), in the order of the file."""
        return tuple(lamp for lamp in self.lamps if lamp.lived_in is not None)

    @property
    def off_when_away(self) -> tuple[Lamp, ...]:
        """The lamps B3 switches off: not those with ``off_when_away: false``, nor those whose
        room has ``follows_away: false``."""
        return tuple(
            lamp
            for lamp in self.lamps
            if lamp.off_when_away and (lamp.room is None or self.heating.rooms.get(lamp.room, True))
        )


def _describe(value: object) -> str:
    """A value as a message shows it: a text in double quotes, and one with a line break or
    another character that does not print as Python writes it, so that ``\\n`` is seen."""
    return f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value)


class _Problems:
    """Collects problems, each naming the lamp and the field."""

    def __init__(self) -> None:
        self.errors: list[str] = []

    def add(self, where: str, field: str, message: str) -> None:
        place = f'{where}, field "{field}"' if where else f'field "{field}"'
        self.errors.append(f"{place}: {message}")


def _unknown_keys(
    problems: _Problems, where: str, data: Mapping[Any, Any], known: frozenset[str]
) -> None:
    for key in data:
        if key not in known:
            problems.add(
                where,
                str(key),
                f"is not a known field; the known fields are: {', '.join(sorted(known))}",
            )


def _lamp(
    problems: _Problems,
    index: int,
    raw: object,
    heating: Heating,
    garage: Mapping[str, str],
    laundry: Mapping[str, str],
) -> Lamp | None:
    if not isinstance(raw, Mapping):
        problems.errors.append(
            f"lamps[{index}]: must be a mapping with id, name and entity, but is {_describe(raw)}"
        )
        return None
    lamp_id = raw.get("id")
    where = (
        f'lamp "{lamp_id}" (lamps[{index}])'
        if isinstance(lamp_id, str) and LAMP_ID.fullmatch(lamp_id)
        else f"lamps[{index}]"
    )
    count = len(problems.errors)
    _unknown_keys(problems, where, raw, LAMP_KEYS)
    if not isinstance(lamp_id, str) or not LAMP_ID.fullmatch(lamp_id):
        problems.add(
            where,
            "id",
            "must be a lower-case ASCII slug (letters a-z, digits and _, not starting with _), "
            f"such as living_room_lamp, but is {_describe(lamp_id)}",
        )
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        problems.add(where, "name", f"must be a non-empty text, but is {_describe(name)}")
    entity = raw.get("entity")
    if isinstance(entity, str) and entity in garage:
        problems.add(
            where,
            "entity",
            f"\"{entity}\" is the garage door's {garage[entity]} in garage.yaml: a lamp's tile "
            "switches its entity at a tap, which for the relay is a push on the opener's button "
            "past every rule of the garage door (concept section 13)",
        )
    elif isinstance(entity, str) and entity in laundry:
        problems.add(
            where,
            "entity",
            f'"{entity}" is the switch of the machine "{laundry[entity]}" in laundry.yaml: a '
            "machine's plug is no lamp and is never switched (concept section 17, rule L1)",
        )
    elif not isinstance(entity, str) or not ENTITY_ID.fullmatch(entity):
        problems.add(
            where,
            "entity",
            f"must be an entity ID such as switch.living_room_lamp, but is {_describe(entity)}",
        )
    elif entity.split(".", 1)[0] not in LAMP_DOMAINS:
        problems.add(
            where,
            "entity",
            f'must be the plug\'s switch or its light (domain switch or light), but is "{entity}"',
        )
    elif entity.split(".", 1)[1].startswith("cave_"):
        problems.add(where, "entity", f'"{entity}" is an entity of the system itself, not a plug')
    room = raw.get("room")
    if room is not None:
        if not isinstance(room, str):
            problems.add(where, "room", f"must be the id of a room, but is {_describe(room)}")
        elif room in heating.watched_rooms:
            problems.add(
                where,
                "room",
                f'"{room}" is a room of watched_rooms in heating.yaml, which has no page and no '
                "follows_away: leave room out for a lamp there, and its tile is in the rooms view "
                "only",
            )
        elif room not in heating.rooms:
            known = ", ".join(f'"{room_id}"' for room_id in heating.rooms) or "none"
            problems.add(
                where,
                "room",
                f'"{room}" is not a room of heating.yaml; its rooms are: {known}',
            )
    off_when_away = raw.get("off_when_away", True)
    if not isinstance(off_when_away, bool):
        problems.add(
            where, "off_when_away", f"must be true or false, but is {_describe(off_when_away)}"
        )
    dusk = _dusk(problems, where, raw.get("dusk")) if "dusk" in raw else None
    lived_in = None
    if "lived_in" in raw:
        lived_in = _lived_in(problems, where, raw.get("lived_in"))
        _lived_in_fits(problems, where, heating, off_when_away, room, dusk, lived_in)
    if len(problems.errors) > count:
        return None
    # Every one of them was checked above to be a text.
    return Lamp(
        id=str(lamp_id),
        name=str(name).strip(),
        entity=str(entity),
        room=room if isinstance(room, str) else None,
        off_when_away=bool(off_when_away),
        dusk=dusk,
        lived_in=lived_in,
    )


def _lived_in(problems: _Problems, where: str, raw: object) -> Dusk | None:
    """A lamp's key ``lived_in`` (rule B18): ``minutes_from_sunset``, a whole number of minutes
    from -60 to 180, default 0, and ``off_at``, a time from 18:00 to 23:59, required. Each problem
    is named by its field, ``lived_in.<key>``."""
    if not isinstance(raw, Mapping):
        problems.add(
            where,
            "lived_in",
            "must be a mapping with off_at and, optionally, minutes_from_sunset, but is "
            f"{_describe(raw)}",
        )
        return None
    count = len(problems.errors)
    for key in raw:
        if key not in DUSK_KEYS:
            problems.add(
                where,
                f"lived_in.{key}",
                f"is not a known field; the known fields are: {', '.join(sorted(DUSK_KEYS))}",
            )
    low, high = LIVED_IN_MINUTES
    minutes = raw.get("minutes_from_sunset", 0)
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not low <= minutes <= high:
        problems.add(
            where,
            "lived_in.minutes_from_sunset",
            f"must be a whole number of minutes from {low} to {high}, negative before sunset "
            f"and positive after it, but is {_describe(minutes)}",
        )
    earliest, latest = LIVED_IN_OFF_AT
    off_at = raw.get("off_at")
    if (
        not isinstance(off_at, str)
        or not CLOCK_TIME.fullmatch(off_at)
        or not earliest <= off_at <= latest
    ):
        problems.add(
            where,
            "lived_in.off_at",
            f'is required: a time of day as HH:MM from "{earliest}" to "{latest}", such as '
            f'"22:30", by which the lamp is off, but is {_describe(off_at)}',
        )
    if len(problems.errors) > count:
        return None
    return Dusk(minutes=int(minutes), off_at=str(off_at))


def _lived_in_fits(
    problems: _Problems,
    where: str,
    heating: Heating,
    off_when_away: object,
    room: object,
    dusk: Dusk | None,
    lived_in: Dusk | None,
) -> None:
    """What ``lived_in`` needs of the rest: presence and holiday mode, a lamp that B3 switches
    off, and no ``dusk`` that would switch it off at a fixed minute before it."""
    if not heating.presence or not heating.holiday:
        problems.add(
            where,
            "lived_in",
            'needs "presence" and "holiday" in the heating.yaml it is applied with: the lamp is '
            "switched only during a holiday while nobody is home",
        )
    if off_when_away is False:
        problems.add(
            where,
            "lived_in",
            "cannot be used with off_when_away: false: the lamp must be one that is switched off "
            "when the home becomes away",
        )
    elif isinstance(room, str) and not heating.rooms.get(room, True):
        problems.add(
            where,
            "lived_in",
            f'cannot be used in the room "{room}", which has follows_away: false, so its lamp is '
            "not switched off when the home becomes away",
        )
    if (
        lived_in is not None
        and dusk is not None
        and not dusk.after_midnight
        and dusk.off_at < lived_in.off_at
    ):
        problems.add(
            where,
            "lived_in",
            f"its off_at {lived_in.off_at} is later than the off_at {dusk.off_at} of dusk, which "
            "would switch the lamp off at that same minute every evening",
        )


def _dusk(problems: _Problems, where: str, raw: object) -> Dusk | None:
    """A lamp's key ``dusk`` (rule B9): ``minutes_from_sunset``, a whole number of minutes from
    -180 to 180, default 0, and ``off_at``, a time ``HH:MM``, required. Each problem is named by
    its field, ``dusk.<key>``."""
    if not isinstance(raw, Mapping):
        problems.add(
            where,
            "dusk",
            "must be a mapping with off_at and, optionally, minutes_from_sunset, but is "
            f"{_describe(raw)}",
        )
        return None
    count = len(problems.errors)
    for key in raw:
        if key not in DUSK_KEYS:
            problems.add(
                where,
                f"dusk.{key}",
                f"is not a known field; the known fields are: {', '.join(sorted(DUSK_KEYS))}",
            )
    minutes = raw.get("minutes_from_sunset", 0)
    if isinstance(minutes, bool) or not isinstance(minutes, int):
        problems.add(
            where,
            "dusk.minutes_from_sunset",
            "must be a whole number of minutes from sunset, negative before it and positive "
            f"after it, such as -30, but is {_describe(minutes)}",
        )
    elif not -DUSK_MINUTES <= minutes <= DUSK_MINUTES:
        problems.add(
            where,
            "dusk.minutes_from_sunset",
            f"must be from -{DUSK_MINUTES} to {DUSK_MINUTES} (three hours before or after "
            f"sunset), but is {minutes}",
        )
    off_at = raw.get("off_at")
    if off_at is None:
        problems.add(
            where,
            "dusk.off_at",
            'is required: the time the lamp goes off, such as "22:00" (before 12:00 is after '
            "midnight)",
        )
    elif not isinstance(off_at, str) or not CLOCK_TIME.fullmatch(off_at):
        problems.add(
            where,
            "dusk.off_at",
            'must be a time of day as HH:MM, from "00:00" to "23:59", such as "22:00", but is '
            f"{_describe(off_at)}",
        )
    if len(problems.errors) > count:
        return None
    return Dusk(minutes=int(minutes), off_at=str(off_at))


def _mapping(
    problems: _Problems,
    index: int,
    raw: object,
    lamps: Mapping[str, Lamp],
    named: frozenset[str],
) -> ButtonMapping | None:
    """One mapping of ``remote``. ``lamps`` are the valid lamps by id; ``named`` every id the
    file's lamps give, so that a mapping of a lamp with problems of its own adds none."""
    where = f"remote[{index}]"
    if not isinstance(raw, Mapping):
        problems.errors.append(
            f"{where}: must be a mapping with event, press and lamp, but is {_describe(raw)}"
        )
        return None
    count = len(problems.errors)
    for key in raw:
        if key not in MAPPING_KEYS:
            problems.add(
                where,
                str(key),
                "is not a known field: a button only toggles a lamp of this file, named by "
                f'"lamp" (rule B4); the known fields are: {", ".join(sorted(MAPPING_KEYS))}',
            )
    event = raw.get("event")
    if not isinstance(event, str) or not ENTITY_ID.fullmatch(event):
        problems.add(
            where,
            "event",
            "must be a button's event entity such as event.sbbt_104cus_53b4_button_1, but is "
            f"{_describe(event)}",
        )
    elif not event.startswith("event."):
        problems.add(
            where,
            "event",
            f'must be a button\'s event entity (domain event), but is "{event}"',
        )
    press = raw.get("press")
    kinds = ", ".join(PRESSES)
    if isinstance(press, str) and press in NOT_SENT:
        problems.add(
            where, "press", f'"{press}" is never sent: {NOT_SENT[press]}; use one of: {kinds}'
        )
    elif not isinstance(press, str) or press not in PRESSES:
        problems.add(
            where,
            "press",
            f"must be a kind of press the remote sends, one of: {kinds}; but is {_describe(press)}",
        )
    lamp_id = raw.get("lamp")
    if not isinstance(lamp_id, str):
        problems.add(
            where,
            "lamp",
            "must be the id of a lamp of this file: a button only toggles a lamp (rule B4); but "
            f"is {_describe(lamp_id)}",
        )
    elif lamp_id not in named:
        known = ", ".join(f'"{name}"' for name in sorted(named)) or "none"
        problems.add(
            where, "lamp", f'"{lamp_id}" is not a lamp of this file; its lamps are: {known}'
        )
    if len(problems.errors) > count or not isinstance(lamp_id, str) or lamp_id not in lamps:
        return None
    return ButtonMapping(event=str(event), press=str(press), lamp=lamps[lamp_id])


def _remote(
    problems: _Problems, raw_remote: object, lamps: Sequence[Lamp], raw_lamps: object
) -> tuple[ButtonMapping, ...]:
    """The key ``remote``: a list of mappings, each button and kind at most once."""
    if raw_remote is None:
        return ()
    if not isinstance(raw_remote, list):
        problems.add(
            "",
            "remote",
            "must be a list of mappings with event, press and lamp, but is "
            f"{_describe(raw_remote)}",
        )
        return ()
    valid: dict[str, Lamp] = {}
    for lamp in lamps:
        valid.setdefault(lamp.id, lamp)
    named = frozenset(
        raw["id"]
        for raw in (raw_lamps if isinstance(raw_lamps, list) else [])
        if isinstance(raw, Mapping) and isinstance(raw.get("id"), str)
    )
    mappings: list[ButtonMapping] = []
    seen: dict[tuple[str, str], int] = {}
    for index, raw in enumerate(raw_remote):
        mapping = _mapping(problems, index, raw, valid, named)
        if mapping is None:
            continue
        key = (mapping.event, mapping.press)
        if key in seen:
            problems.add(
                f"remote[{index}]",
                "press",
                f'"{mapping.press}" of {mapping.event} is already mapped by remote[{seen[key]}]: '
                "a button and kind does one thing",
            )
            continue
        seen[key] = index
        mappings.append(mapping)
    return tuple(mappings)


def _good_night(problems: _Problems, raw: object, raw_lamps: object) -> frozenset[str]:
    """The key ``good_night`` (rules B10 to B16): a mapping, empty for every default, with
    ``stays_on``, a list of ids of lamps of this file."""
    if not isinstance(raw, Mapping):
        problems.add(
            "",
            "good_night",
            f'must be a mapping, "good_night: {{}}" for every default, but is {_describe(raw)}',
        )
        return frozenset()
    for key in raw:
        if key not in GOOD_NIGHT_KEYS:
            problems.add(
                "",
                f"good_night.{key}",
                f"is not a known field; the known fields are: {', '.join(GOOD_NIGHT_KEYS)}",
            )
    stays = raw.get("stays_on", [])
    if not isinstance(stays, list):
        problems.add(
            "", "good_night.stays_on", f"must be a list of lamp ids, but is {_describe(stays)}"
        )
        return frozenset()
    named = sorted(
        lamp["id"]
        for lamp in (raw_lamps if isinstance(raw_lamps, list) else [])
        if isinstance(lamp, Mapping) and isinstance(lamp.get("id"), str)
    )
    for index, lamp_id in enumerate(stays):
        if not isinstance(lamp_id, str) or lamp_id not in named:
            known = ", ".join(f'"{name}"' for name in named) or "none"
            problems.add(
                "",
                f"good_night.stays_on[{index}]",
                f"{_describe(lamp_id)} is not a lamp of this file; its lamps are: {known}",
            )
    return frozenset(lamp_id for lamp_id in stays if isinstance(lamp_id, str))


def parse(
    data: object,
    heating: Heating,
    garage: Mapping[str, str] | None = None,
    laundry: Mapping[str, str] | None = None,
) -> Lamps:
    """Validate a parsed ``lamps.yaml`` against the heating's rooms and, in a home with a garage
    door or a laundry, their entities (``garage_of``, ``laundry_of``). Raises ``LampsError`` with
    every problem found."""
    if data is None:
        raise LampsError(['the file is empty; it needs at least "version: 1" and "lamps"'])
    if not isinstance(data, Mapping):
        raise LampsError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise LampsError([f'field "version": must be a whole number, but is {version!r}'])
    if version != CURRENT_VERSION:
        raise LampsError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"version {CURRENT_VERSION}"
            ]
        )
    problems = _Problems()
    _unknown_keys(problems, "", data, TOP_KEYS)
    lamps: list[tuple[int, Lamp]] = []
    raw_lamps = data.get("lamps")
    if raw_lamps is None:
        problems.add("", "lamps", "is required: the list of lamps (it may be empty)")
    elif not isinstance(raw_lamps, list):
        problems.add("", "lamps", f"must be a list of lamps, but is {_describe(raw_lamps)}")
    else:
        for index, raw in enumerate(raw_lamps):
            lamp = _lamp(problems, index, raw, heating, garage or {}, laundry or {})
            if lamp is not None:
                lamps.append((index, lamp))
    ids: dict[str, int] = {}
    entities: dict[str, str] = {}
    for index, lamp in lamps:
        where = f'lamp "{lamp.id}" (lamps[{index}])'
        if lamp.id in ids:
            problems.add(where, "id", f"is already used by lamps[{ids[lamp.id]}]")
        ids.setdefault(lamp.id, index)
        if lamp.entity in entities:
            owner = entities[lamp.entity]
            problems.add(where, "entity", f'"{lamp.entity}" is already lamp "{owner}"\'s entity')
        entities.setdefault(lamp.entity, lamp.id)
    looked = {lamp.id for _, lamp in lamps if lamp.lived_in is not None}
    for index, lamp in lamps:
        if lamp.lived_in is not None and f"end_{lamp.id}" in looked:
            problems.add(
                f'lamp "{lamp.id}" (lamps[{index}])',
                "id",
                f'a lamp "end_{lamp.id}" has lived_in too, and the automations of the two would '
                "share an id: rename one of them",
            )
    remote = _remote(problems, data.get("remote"), [lamp for _, lamp in lamps], raw_lamps)
    stays_on = (
        _good_night(problems, data["good_night"], raw_lamps) if "good_night" in data else None
    )
    if problems.errors:
        raise LampsError(problems.errors)
    return Lamps(
        version=version,
        lamps=tuple(lamp for _, lamp in lamps),
        heating=heating,
        remote=remote,
        stays_on=stays_on,
    )


def load(
    path: Path,
    heating: Heating,
    garage: Mapping[str, str] | None = None,
    laundry: Mapping[str, str] | None = None,
) -> Lamps:
    """Read and validate a ``lamps.yaml`` against the heating's rooms, the garage door's entities
    and the machines' plugs."""
    data = read_file(path)
    try:
        return parse(data, heating, garage, laundry)
    except LampsError as err:
        raise LampsError([f"{path}: {error}" for error in err.errors]) from None


# ---------------------------------------------------------------------------------------------
# Rule B3: the automations
# ---------------------------------------------------------------------------------------------


def _state(entity: str, state: str) -> dict[str, Any]:
    return {"condition": "state", "entity_id": entity, "state": state}


def home_away_conditions(heating: Heating) -> list[dict[str, Any]]:
    """The home is away (concept section 18.3, B3): the occupancy sensor ``off`` (with
    ``presence``), the home mode ``away``, or the holiday in its phase ``holiday`` (with
    ``holiday``). An occupancy sensor that is ``unavailable`` or ``unknown`` is not ``off``, and
    the warm-up is not ``holiday``: both count as home."""
    conditions: list[dict[str, Any]] = []
    if heating.presence:
        conditions.append(_state(OCCUPIED, "off"))
    conditions.append(_state(HOME_MODE, "away"))
    if heating.holiday:
        conditions.append(_state(HOLIDAY, "holiday"))
    return conditions


def becomes_away_triggers(heating: Heating) -> list[dict[str, Any]]:
    """The changes that make the home away, and nothing else: each names the state it comes from,
    so that a change from ``unavailable`` or ``unknown``, and an entity's first state (at a start
    of Home Assistant, or after a reload of ``cave_heating``), are not one."""
    triggers: list[dict[str, Any]] = []
    if heating.presence:
        triggers.append(
            {"trigger": "state", "id": "presence", "entity_id": OCCUPIED, "from": "on", "to": "off"}
        )
    triggers.append(
        {
            "trigger": "state",
            "id": "home_mode",
            "entity_id": HOME_MODE,
            "from": ["auto", "off"],
            "to": "away",
        }
    )
    if heating.holiday:
        triggers.append(
            {
                "trigger": "state",
                "id": "holiday",
                "entity_id": HOLIDAY,
                "from": list(HOLIDAY_BEFORE),
                "to": "holiday",
            }
        )
    return triggers


def _off(lamp: Lamp) -> dict[str, Any]:
    return {
        "action": f"{lamp.domain}.turn_off",
        "target": {"entity_id": lamp.entity},
        # One plug that fails to answer does not keep the others on.
        "continue_on_error": True,
    }


def automations(lamps: Lamps) -> list[dict[str, Any]]:
    """B3's automations, then one per mapping of the remote (B4, B5), then one per lamp with
    ``dusk`` (B9), then two per lamp with ``lived_in`` (B17 to B19), then those of the buttons
    (B10 to B16), in a fixed order with stable ids; none for a file without a lamp."""
    return (
        away_automations(lamps)
        + remote_automations(lamps)
        + dusk_automations(lamps)
        + lived_in_automations(lamps)
        + button_automations(lamps)
    )


def button_automation(
    automation_id: str, button: str, alias: str, description: str, lamps: Sequence[Lamp]
) -> dict[str, Any]:
    """A press of ``button`` switches off each of ``lamps`` that is on (rules B10 to B12).

    Home Assistant's ``button.pressed`` trigger fires for a press, also the helper's first, and
    never for its restored state (a start, a reload) or a change from ``unavailable``. The mode
    ``queued`` carries out a second press after the first, which waits until the plugs report
    (at most ``REPORT_SECONDS``), so that the second finds them off and calls nothing. A lamp
    that is not ``on``, as one whose plug is unavailable, gets no call.
    """
    # One lamp to a line: the text of the file stays readable with any number of them.
    reported = "\n  and ".join(f"not is_state('{lamp.entity}', 'on')" for lamp in lamps)
    return {
        "id": automation_id,
        "alias": alias,
        "description": f"{description} {MADE}",
        "mode": "queued",
        "triggers": [{"trigger": "button.pressed", "target": {"entity_id": button}}],
        "actions": [
            *(
                {
                    "alias": f"{lamp.name}: off if it is on",
                    "if": [_state(lamp.entity, "on")],
                    "then": [_off(lamp)],
                }
                for lamp in lamps
            ),
            {
                "alias": "Until the plugs report it",
                "wait_template": f"{{{{ {reported} }}}}",
                "timeout": {"seconds": REPORT_SECONDS},
                "continue_on_timeout": True,
            },
        ],
    }


def button_automations(lamps: Lamps) -> list[dict[str, Any]]:
    """The automations of "Everything off" and "Good night" (rules B10 to B16); each only while
    it has a lamp to switch."""
    found: list[dict[str, Any]] = []
    if lamps.lamps:
        found.append(
            button_automation(
                EVERYTHING_OFF_ID,
                EVERYTHING_OFF_BUTTON,
                "Cave: everything off",
                "B10: a press switches every lamp that is on off.",
                lamps.lamps,
            )
        )
    if lamps.good_night:
        found.append(
            button_automation(
                GOOD_NIGHT_ID,
                GOOD_NIGHT_BUTTON,
                "Cave: good night",
                "B10: a press switches off the lamps that are on, but those meant to stay on.",
                lamps.good_night,
            )
        )
    return found


def away_automations(lamps: Lamps) -> list[dict[str, Any]]:
    """B3 as Home Assistant automations; none for a file without a lamp that B3 switches."""
    switched = lamps.off_when_away
    if not switched:
        return []
    heating = lamps.heating
    away = home_away_conditions(heating)
    off_when_away: dict[str, Any] = {
        "id": OFF_WHEN_AWAY_ID,
        "alias": "Cave: lamps off when the home becomes away",
        "description": f"B3: every lamp that is on goes off when the home becomes away. {MADE}",
        # A second change to away while the first is switching the lamps off adds nothing.
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": becomes_away_triggers(heating),
        "actions": [
            {
                "alias": f"{lamp.name}: off if it is on, not while its plug is unavailable",
                "if": [_state(lamp.entity, "on")],
                "then": [_off(lamp)],
            }
            for lamp in switched
        ],
    }
    back: dict[str, Any] = {
        "id": BACK_WHILE_AWAY_ID,
        "alias": "Cave: a lamp that comes back on while the home is away goes off",
        "description": f"B3: a lamp back from unavailable and on while away goes off. {MADE}",
        "mode": "queued",
        "triggers": [
            {
                "trigger": "state",
                "id": lamp.id,
                "entity_id": lamp.entity,
                "from": "unavailable",
                "to": "on",
            }
            for lamp in switched
        ],
        "conditions": [away[0]] if len(away) == 1 else [{"condition": "or", "conditions": away}],
        "actions": [
            {
                "choose": [
                    {
                        "alias": lamp.name,
                        "conditions": [{"condition": "trigger", "id": lamp.id}],
                        "sequence": [_off(lamp)],
                    }
                    for lamp in switched
                ]
            }
        ],
    }
    return [off_when_away, back]


def remote_automation(mapping: ButtonMapping) -> dict[str, Any]:
    """One mapping of the remote as an automation (rules B4 and B5).

    The trigger ``event.received`` fires when the button's event entity gets a new event of that
    kind. It never fires on the entity's first state (the state restored at a start), nor on a
    change from ``unavailable``, so a start, a reload or a replayed packet does not act; the
    second write of the press that creates the entity is told by its time (``CREATED_SECONDS``).
    A lamp whose plug is unavailable is not switched. The trace says which condition stopped a
    run. The mode ``queued`` carries out a second press after the first; the first waits until
    the plug reports its new state (at most ``REPORT_SECONDS``), so that the second toggles from
    it.
    """
    lamp = mapping.lamp
    entity = lamp.entity
    return {
        "id": mapping.automation_id,
        "alias": f"Cave: remote {mapping.button}, {press_words(mapping.press)}: toggle {lamp.name}",
        "description": f"B4: this button and kind of press toggles one lamp. {MADE}",
        "mode": "queued",
        "triggers": [
            {
                "trigger": "event.received",
                "target": {"entity_id": mapping.event},
                "options": {"event_type": [mapping.press]},
            }
        ],
        "conditions": [
            {
                "alias": "Not the press that created the button's entity",
                "condition": "template",
                "value_template": (
                    "{% set gap = as_timestamp(trigger.to_state.last_changed)"
                    " - as_timestamp(trigger.from_state.last_changed) %}\n"
                    f"{{{{ gap | abs >= {CREATED_SECONDS} }}}}\n"
                ),
            },
            {
                "alias": f"{lamp.name}: its plug is available",
                "condition": "state",
                "entity_id": entity,
                "state": ["on", "off"],
            },
        ],
        "actions": [
            {"variables": {"before": f"{{{{ states('{entity}') }}}}"}},
            {"action": f"{lamp.domain}.toggle", "target": {"entity_id": entity}},
            {
                "alias": "Until the plug reports its new state",
                "wait_template": f"{{{{ not is_state('{entity}', before) }}}}",
                "timeout": {"seconds": REPORT_SECONDS},
                "continue_on_timeout": True,
            },
        ],
    }


def remote_automations(lamps: Lamps) -> list[dict[str, Any]]:
    """An automation per mapping of the remote, in the order of the file."""
    return [remote_automation(mapping) for mapping in lamps.remote]


# ---------------------------------------------------------------------------------------------
# Rule B9: on at dusk while someone is home, off at a set time
# ---------------------------------------------------------------------------------------------


def someone_home_conditions(heating: Heating) -> list[dict[str, Any]]:
    """Someone is home, for switching a lamp on (rule B9): the occupancy sensor ``on`` (with
    ``presence``; a home without it always counts as occupied), the home mode ``auto`` or
    ``off``, and the holiday in none of its phase ``holiday`` (with ``holiday``). Stricter than the
    opposite of B3's away: an entity that is ``unavailable`` or ``unknown`` switches nothing on."""
    conditions: list[dict[str, Any]] = []
    if heating.presence:
        conditions.append({"alias": "Someone is home", **_state(OCCUPIED, "on")})
    conditions.append(
        {"alias": "The home is not sent away", **_state(HOME_MODE, "auto")}
        | {"state": list(HOME_MODES_HOME)}
    )
    if heating.holiday:
        conditions.append(
            {"alias": "No holiday in effect", **_state(HOLIDAY, "off")}
            | {"state": list(HOLIDAY_BEFORE)}
        )
    return conditions


def evening_condition(dusk: Dusk) -> dict[str, Any]:
    """The evening has begun and not ended: from sunset plus the offset to ``off_at``. Home
    Assistant's ``sun`` condition ``after: sunset`` holds from today's sunset plus the offset to
    midnight, its ``time`` condition ``before`` from midnight to that time. An ``off_at`` from 12:00
    on ends the same evening, so both must hold; one before 12:00 is after midnight, so either
    does. At ``00:00`` the part after midnight is empty: ``before: "00:00:00"`` would read as the
    whole day in Home Assistant, so it is left out."""
    after_dusk = {
        "condition": "sun",
        "after": "sunset",
        "after_offset": dusk.offset,
    }
    before_off = {"condition": "time", "before": f"{dusk.off_at}:00"}
    if not dusk.after_midnight:
        return {
            "alias": f"Between {dusk.words} and {dusk.off_at}",
            "condition": "and",
            "conditions": [after_dusk, before_off],
        }
    if dusk.off_at == "00:00":
        return {"alias": f"Between {dusk.words} and midnight", **after_dusk}
    return {
        "alias": f"Between {dusk.words} and {dusk.off_at} after midnight",
        "condition": "or",
        "conditions": [after_dusk, before_off],
    }


def _no_guest_arrival(heating: Heating) -> list[dict[str, Any]]:
    """G7 of concept section 5.19: an arrival that guest mode made lights nothing. A helper
    that is missing or unavailable is not ``on``: the residents' arrival still counts."""
    if not heating.presence or heating.guest is None:
        return []
    return [
        {
            "alias": "Not the arrival of guest mode",
            "condition": "or",
            "conditions": [
                {"condition": "trigger", "id": "dusk"},
                # A template: a state condition fails on a helper that does not exist, also
                # under ``not``, and the residents' arrival would light nothing.
                _template(f"{{{{ not is_state('{heating.guest}', 'on') }}}}"),
            ],
        }
    ]


def dusk_automation(lamp: Lamp, dusk: Dusk, heating: Heating) -> dict[str, Any]:
    """A lamp and its ``dusk`` as an automation (rule B9).

    Three edges, and nothing else, act: the ``sun`` trigger at sunset plus the offset, the
    occupancy sensor from ``off`` to ``on`` (only with ``presence``), and the ``time`` trigger at
    ``off_at``. None of them fires for a state restored at a start, a change from ``unavailable``
    or a reload of the automations: the sun and the time trigger fire only when their moment comes
    while Home Assistant runs, and the state trigger needs the state ``off`` before. So a lamp
    switched off by hand after dusk stays off, and one switched on after ``off_at`` stays on, until
    the next edge. At dusk or an arrival, the lamp goes on while someone is home, in the evening,
    and while it is ``off`` (an unavailable plug is not switched, B1); at ``off_at`` it goes off
    while it is ``on``. The conditions are in the actions, so that they are judged when a run
    starts: the mode ``queued`` carries out an edge that comes during another's run after it, and
    a switch on waits until the plug reports it (at most ``REPORT_SECONDS``), so that the second
    run sees the lamp on and does nothing.
    """
    entity = lamp.entity
    triggers: list[dict[str, Any]] = [
        {"trigger": "sun", "id": "dusk", "event": "sunset", "offset": dusk.offset}
    ]
    if heating.presence:
        triggers.append(
            {"trigger": "state", "id": "arrival", "entity_id": OCCUPIED, "from": "off", "to": "on"}
        )
    triggers.append({"trigger": "time", "id": "off_at", "at": f"{dusk.off_at}:00"})
    on_by = ["dusk", "arrival"] if heating.presence else ["dusk"]
    return {
        "id": f"{DUSK_ID_PREFIX}{lamp.id}",
        "alias": f"Cave: {lamp.name} on at dusk while someone is home, off at {dusk.off_at}",
        "description": (
            f"B9: on from {dusk.words} while someone is home, off at {dusk.off_at}. {MADE}"
        ),
        "mode": "queued",
        "triggers": triggers,
        "actions": [
            {
                "choose": [
                    {
                        "alias": f"At {dusk.off_at}: off if it is on",
                        "conditions": [{"condition": "trigger", "id": "off_at"}],
                        "sequence": [
                            {
                                "if": [_state(entity, "on")],
                                "then": [
                                    {
                                        "action": f"{lamp.domain}.turn_off",
                                        "target": {"entity_id": entity},
                                    }
                                ],
                            }
                        ],
                    },
                    {
                        "alias": "At dusk or an arrival: on if someone is home in the evening",
                        "conditions": [
                            {"condition": "trigger", "id": on_by},
                            *_no_guest_arrival(heating),
                            *someone_home_conditions(heating),
                            evening_condition(dusk),
                            {
                                "alias": f"{lamp.name}: off, and its plug available",
                                **_state(entity, "off"),
                            },
                        ],
                        "sequence": [
                            {"action": f"{lamp.domain}.turn_on", "target": {"entity_id": entity}},
                            {
                                "alias": "Until the plug reports it on",
                                "wait_template": f"{{{{ not is_state('{entity}', 'off') }}}}",
                                "timeout": {"seconds": REPORT_SECONDS},
                                "continue_on_timeout": True,
                            },
                        ],
                    },
                ]
            }
        ],
    }


def dusk_automations(lamps: Lamps) -> list[dict[str, Any]]:
    """An automation per lamp with ``dusk``, in the order of the file."""
    return [
        dusk_automation(lamp, lamp.dusk, lamps.heating)
        for lamp in lamps.lamps
        if lamp.dusk is not None
    ]


# ---------------------------------------------------------------------------------------------
# Rules B17 to B20: a lived-in look during a holiday
# ---------------------------------------------------------------------------------------------


def _template(text: str) -> dict[str, Any]:
    return {"condition": "template", "value_template": text}


def _holiday_in(states: Sequence[str]) -> str:
    return f"states('{HOLIDAY}') in {list(states)}"


def lived_in_allowed() -> str:
    """Rule B17: a holiday in effect, nobody home, not paused. Read with ``states()``, so that a
    missing entity is ``unknown``, switches nothing on and is no log line each minute."""
    return (
        f"{{{{ {_holiday_in(HOLIDAY_IN_EFFECT)}\n"
        f"   and states('{OCCUPIED}') == 'off'\n"
        f"   and states('{LIVED_IN_PAUSE}') == 'off' }}}}\n"
    )


def lived_in_draw(entity: str, off_at: str) -> str:
    """Rule B18's dice, thrown once a minute of the evening: a lamp that is ``on`` goes off with
    one chance in 90 until 40 minutes before ``off_at``, and from then on with one in the minutes
    left, so that it is certainly off at ``off_at``; a lamp that is off goes on with one chance in
    20, never in those last 40 minutes."""
    hours, minutes = off_at.split(":")
    end = f"{int(hours)} * 60 + {int(minutes)}"
    return (
        f"{{% set left = {end} - (now().hour * 60 + now().minute) %}}\n"
        f"{{% if is_state('{entity}', 'on') %}}"
        "{{ range(90 if left > 40 else left) | random == 0 }}\n"
        "{% else %}{{ left > 40 and range(20) | random == 0 }}{% endif %}\n"
    )


def lived_in_automation(lamp: Lamp, evening: Dusk) -> dict[str, Any]:
    """Rule B18: the dice of one lamp.

    The dice are thrown among the automation's own conditions, so that a minute in which they say
    no writes no state, event or logbook line. It is the only thing that switches the lamp on for
    the look, and only while ``lived_in_allowed`` and in the evening (B20).
    """
    entity = lamp.entity
    return {
        "id": f"{LIVED_IN_ID_PREFIX}{lamp.id}",
        "alias": f"Cave: {lamp.name} on and off during a holiday, until {evening.off_at}",
        "description": f"B18: on and off at random on holiday, off by {evening.off_at}. {MADE}",
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [{"trigger": "time_pattern", "id": "minute", "minutes": "/1"}],
        "conditions": [
            {
                "alias": "A holiday in effect, nobody home, not paused",
                **_template(lived_in_allowed()),
            },
            evening_condition(evening),
            {
                "alias": f"{lamp.name}: its plug is available",
                "condition": "state",
                "entity_id": entity,
                "state": ["on", "off"],
            },
            {"alias": "The dice", **_template(lived_in_draw(entity, evening.off_at))},
        ],
        "actions": [
            {
                "if": [_state(entity, "on")],
                "then": [_off(lamp)],
                "else": [{"action": f"{lamp.domain}.turn_on", "target": {"entity_id": entity}}],
            }
        ],
    }


def lived_in_end_automation(lamp: Lamp, evening: Dusk) -> dict[str, Any]:
    """Rule B19: the ends of the look. It only switches off.

    Each edge has its own branch of conditions. Holiday and presence are read with ``states()``:
    while one of them is missing, ``unavailable`` or ``unknown``, the off time, the pause and the
    start still switch off. At the off time the lamp also goes off when it has been on since
    before the holiday sensor's last change: the dice light a lamp only during a holiday, so one
    they lit is older than the holiday's end. One lit by hand after it stays on. At a start the
    check is in the actions, after a wait for the plug and the sensor, which may report late.
    The mode ``parallel`` keeps that wait from holding up another edge.
    """
    entity = lamp.entity
    home = f"states('{OCCUPIED}') != 'on'"
    not_over = f"states('{HOLIDAY}') not in {list(HOLIDAY_OVER)}"
    on = _state(entity, "on")

    def edge(trigger: str, alias: str, *conditions: dict[str, Any]) -> dict[str, Any]:
        return {
            "alias": alias,
            "condition": "and",
            "conditions": [{"condition": "trigger", "id": trigger}, on, *conditions],
        }

    return {
        "id": f"{LIVED_IN_END_ID_PREFIX}{lamp.id}",
        "alias": f"Cave: {lamp.name} off when the holiday look ends",
        "description": f"B19: off at {evening.off_at} and whenever the look ends. {MADE}",
        "mode": "parallel",
        "triggers": [
            {"trigger": "time", "id": "off_at", "at": f"{evening.off_at}:00"},
            {"trigger": "time_pattern", "id": "minute", "minutes": "/1"},
            {
                "trigger": "state",
                "id": "holiday_over",
                "entity_id": HOLIDAY,
                "from": list(HOLIDAY_IN_EFFECT),
                "to": list(HOLIDAY_OVER),
                # An arrival in the warm-up ends the holiday too (H5), and the sensors are
                # written one after the other.
                "for": {"seconds": 5},
            },
            {
                "trigger": "state",
                "id": "pause",
                "entity_id": LIVED_IN_PAUSE,
                "from": "off",
                "to": "on",
            },
            {"trigger": "homeassistant", "id": "start", "event": "start"},
        ],
        "conditions": [
            {
                "condition": "or",
                "conditions": [
                    edge(
                        "off_at",
                        f"At {evening.off_at}",
                        _template(
                            f"{{{{ {not_over}\n   or {home}\n"
                            f"   or states['{entity}'].last_changed\n"
                            f"      < states['{HOLIDAY}'].last_changed }}}}\n"
                        ),
                    ),
                    edge(
                        "minute",
                        f"Still on after {evening.off_at}",
                        {
                            "condition": "time",
                            "after": f"{evening.off_at}:00",
                            "before": f"{LIVED_IN_UNTIL}:00",
                        },
                        _template(f"{{{{ {_holiday_in(HOLIDAY_IN_EFFECT)}\n   and {home} }}}}\n"),
                    ),
                    edge(
                        "holiday_over",
                        "The holiday is over",
                        _template(f"{{{{ states('{OCCUPIED}') == 'off' }}}}"),
                    ),
                    edge("pause", "Paused", _template(f"{{{{ {not_over}\n   and {home} }}}}\n")),
                    {"alias": "A start", "condition": "trigger", "id": "start"},
                ],
            }
        ],
        "actions": [
            {
                "choose": [
                    {
                        "alias": "At a start, once the plug and the sensor report",
                        "conditions": [{"condition": "trigger", "id": "start"}],
                        "sequence": [
                            {
                                "wait_template": (
                                    f"{{{{ states('{entity}') in ['on', 'off']\n"
                                    f"   and states('{OCCUPIED}') in ['on', 'off'] }}}}\n"
                                ),
                                "timeout": {"minutes": START_WAIT_MINUTES},
                                "continue_on_timeout": True,
                            },
                            {
                                "alias": "On, nobody known to be home, outside its evening",
                                "if": [
                                    on,
                                    _template(f"{{{{ {home} }}}}"),
                                    {
                                        "condition": "not",
                                        "conditions": [evening_condition(evening)],
                                    },
                                ],
                                "then": [_off(lamp)],
                            },
                        ],
                    }
                ],
                "default": [_off(lamp)],
            }
        ],
    }


def lived_in_automations(lamps: Lamps) -> list[dict[str, Any]]:
    """Two automations per lamp with ``lived_in``, in the order of the file."""
    return [
        automation
        for lamp in lamps.lamps
        if lamp.lived_in is not None
        for automation in (
            lived_in_automation(lamp, lamp.lived_in),
            lived_in_end_automation(lamp, lamp.lived_in),
        )
    ]


class _Dumper(yaml.SafeDumper):
    """Block style, no aliases, a text of several lines as a literal block."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.ScalarNode:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _represent_str)


def render_automations(items: Sequence[Mapping[str, Any]], header: str = AUTOMATIONS_HEADER) -> str:
    """The automations as the text of their file: a list, which Home Assistant's
    ``!include_dir_merge_list`` merges with the other files of the directory."""
    body = yaml.dump(
        list(items),
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        indent=2,
        width=10_000,
    )
    return header + body


# ---------------------------------------------------------------------------------------------
# The validator
# ---------------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """Validate the file named in ``argv`` against ``--heating``; return the exit status."""
    parser = argparse.ArgumentParser(
        prog="lamps.py",
        description="Validate a lamps.yaml against the heating.yaml it is applied with.",
    )
    parser.add_argument("file", type=Path, help="the lamps.yaml to validate")
    parser.add_argument(
        "--heating", type=Path, required=True, help="the heating.yaml it is applied with"
    )
    parser.add_argument(
        "--garage",
        type=Path,
        help="the garage.yaml it is applied with, in a home with a garage door: its relay and "
        "contact are no lamp",
    )
    washing = parser.add_mutually_exclusive_group()
    washing.add_argument(
        "--laundry",
        type=Path,
        help="the laundry.yaml it is applied with, in a home with a laundry: a machine's switch "
        "is no lamp",
    )
    washing.add_argument("--no-laundry", action="store_true", help="there is no laundry.yaml")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_USAGE if stop.code else EXIT_VALID
    path: Path = args.file
    try:
        garage = load_garage(args.garage) if args.garage is not None else None
        laundry = load_laundry(args.laundry) if args.laundry is not None else None
        lamps = parse(read_file(path), load_heating(args.heating), garage, laundry)
    except LampsError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error}\n")
        return EXIT_INVALID
    count = len(lamps.lamps)
    names = ", ".join(lamp.id for lamp in lamps.lamps) or "none"
    switched = len(lamps.off_when_away)
    mapped = len(lamps.remote)
    remote = (
        f" The remote: {mapped} button{'s' if mapped != 1 else ''} and kind"
        f"{'s' if mapped != 1 else ''} of press mapped."
        if mapped
        else ""
    )
    lit = len(lamps.at_dusk)
    dusk = f" {lit} switched on at dusk while someone is home." if lit else ""
    looked = len(lamps.lived_in)
    lived = f" {looked} with a lived-in look during a holiday." if looked else ""
    night = (
        f" Good night leaves {count - len(lamps.good_night)} on."
        if lamps.stays_on is not None
        else ""
    )
    sys.stdout.write(
        f"{path} is valid: version {lamps.version}, {count} lamp{'s' if count != 1 else ''} "
        f"({names}), {switched} switched off when the home is away.{remote}{dusk}{lived}{night}\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main())
