"""The indoor camera's file ``cave/cameras.yaml`` (concept section 20.4): its validator, and the
automations of rules C1 to C11 that the dashboard generator makes from its applied copy.

Usage as the validator, inside the Home Assistant container (where PyYAML is installed), as
``./cave apply``, the update's check of a new release and ``cave restore`` run it::

    python /cave/tools/cameras.py /config/cave/cameras.yaml --heating /config/cave/heating.yaml \
        [--garage /config/cave/garage.yaml] [--lamps /config/cave/lamps.yaml] \
        [--laundry /config/cave/laundry.yaml]

The file needs ``presence`` in the ``heating.yaml`` it is applied with, and a camera's room must be
one of its rooms. No entity of a camera may be named anywhere in ``heating.yaml``, ``garage.yaml``,
``lamps.yaml`` or ``laundry.yaml``: a movement decides nothing (rule C7), and the detection switch
is switched on whenever nobody is home, so a garage door's relay or a lamp's plug named there would
be switched on with it. Exit status 0 means the file is valid; one line on standard output says so.
Exit status 1 means it is not valid or cannot be read: standard error gets one line saying so,
followed by every problem found, one complete sentence per line, each naming the camera and the
field. Exit status 2 means the command was called wrongly.

The file, version 1::

    version: 1
    wait_for_arrival: 2            # optional, minutes, 0 to 10 (rule C4)
    quiet_for: 10                  # optional, minutes, 1 to 120 (rule C4)
    recipients:                    # optional: notify actions; without it, the helper's phone
      - notify.mobile_app_pixel_8
    cameras:
      - id: hall_camera            # an ASCII slug, unique in the file
        name: Hall camera          # shown on the dashboard and in the messages
        motion: event.hall_camera_motion
        motion_type: motion        # optional, default motion
        detection: switch.hall_camera_motion_detection
        live: camera.hall_camera_live_view   # optional
        network: device_tracker.hall_camera  # optional: told when off the network (rule C10)
        room: hall                 # optional: a room of `rooms` in heating.yaml

The rules of concept section 20.3 become three automations for each camera and a fourth for one
with ``network``: ``detection_automation`` (C1 to C3) sets the detection switch and checks that it
took, ``motion_automation`` (C4, C5) tells a movement, ``silent_automation`` (C11) tells that no
movement can arrive and ``offline_automation`` (C10) that the camera is off the network. None calls
anything of the camera but its detection switch (C6): beside it, ``script.cave_notify`` and, for
C10 and C11, ``script.cave_notify_clear`` and a text helper of its own for each.
Nothing here imports Home Assistant or ``cave_heating``, which never reads this file.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

# Imported from the repository's root (the tests, the type check) it is tools.lamps; run as
# /cave/tools/cameras.py, also with `python -I`, which puts no directory on the path, it is the file
# beside this one.
if __package__:
    from tools import lamps as lamp_file
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lamps as lamp_file  # type: ignore[import-not-found, no-redef]

CURRENT_VERSION: Final = 1
EXIT_VALID: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2

CAMERA_ID: Final = re.compile(r"^[a-z0-9][a-z0-9_]*$")
NOTIFY_ACTION: Final = re.compile(r"^notify\.[a-z0-9_]+$")
EVENT_TYPE: Final = re.compile(r"^[a-z0-9_]+$")
TOP_KEYS: Final = frozenset({"version", "wait_for_arrival", "quiet_for", "recipients", "cameras"})
CAMERA_KEYS: Final = frozenset(
    {"id", "name", "motion", "motion_type", "detection", "live", "room", "network"}
)
ENTITY_FIELDS: Final = (
    ("motion", "event"),
    ("detection", "switch"),
    ("live", "camera"),
    ("network", "device_tracker"),
)
"""Each entity key of a camera and the domain it must have."""
DEFAULT_WAIT: Final = 2
WAIT_RANGE: Final = (0, 10)
DEFAULT_QUIET: Final = 10
QUIET_RANGE: Final = (1, 120)
DEFAULT_MOTION_TYPE: Final = "motion"

# The home's entities the rules read (concept sections 5.2 and 20.4).
OCCUPIED: Final = "binary_sensor.cave_home_occupied"
PAUSE: Final = "input_boolean.cave_camera_pause"
"""The helper "Camera paused" of packages/cave_cameras.yaml."""
TOLD: Final = "input_text.cave_camera_told"
"""The helper of packages/cave_cameras.yaml that holds the ids of the cameras whose absence from the
network was told (rule C10): ``<id>`` for this absence of the household, ``<id>~`` once somebody was
home again and the message may still be on the phones."""
NOT_AN_ID: Final = ("unknown", "unavailable")
"""Ids a camera with ``network`` cannot have: the helper's state would be taken for them, or them
for its state."""
SILENT_TOLD: Final = "input_text.cave_camera_silent_told"
"""The helper of the same package for the cameras told as unable to report movements (rule C11),
with entries as ``TOLD``'s but of ``silent_key``, not of the id."""
TOLD_LENGTH: Final = 255
"""The most a text helper holds."""
OFFLINE_MINUTES: Final = 15
"""How long a camera has to be off the network without a break before it is told (rule C10)."""
SILENT_MINUTES: Final = 15
"""How long its motion entity has to be ``unavailable`` without a break before that is told (rule
C11)."""
MESSAGE_LANGUAGE: Final = "input_select.cave_message_language"

CHECK_SECONDS: Final = 90
"""How long after a call the switch is read (rule C3): Ring has been asked again by then, as
Home Assistant's integration asks once a minute."""
TRIES: Final = 4
"""The first call and at most three repeats (rule C3)."""

DETECTION_ID_PREFIX: Final = "cave_camera_detection_"
MOTION_ID_PREFIX: Final = "cave_camera_motion_"
OFFLINE_ID_PREFIX: Final = "cave_camera_offline_"
SILENT_ID_PREFIX: Final = "cave_camera_silent_"
MADE: Final = "Made from cave/cameras.yaml."
AUTOMATIONS_FILE: Final = "cameras.yaml"
"""The file in the directory of generated automations that holds the cameras' automations."""
AUTOMATIONS_HEADER: Final = (
    "# Generated by tools/render_dashboard.py from the applied cameras.yaml (section 20.4)\n"
    "# by `./cave apply` and `cave update`. Do not edit: the next regeneration overwrites it.\n"
)
MORE_URL: Final = "/cave-heating/more"
"""Where the message's button leads: the page with each camera's tile, shown whether or not
somebody is home by then (rule C5)."""

LAMP_SECONDS: Final = 60
"""A lamp with ``lived_in`` that changed this long before a movement may be what the camera saw
(rule B21)."""
LAMP_TAG: Final = "-lamp"
"""What such a message's tag ends with: a camera's id has no ``-``, so no camera's tag is another's
with this end."""

# Every word the automations send, in both languages (concept section 4.5); %(name)s marks a value.
TEXTS: Final[dict[str, dict[str, str]]] = {
    "lamp": {
        "en": "A lamp was switched shortly before.",
        "de": "Kurz davor wurde eine Lampe geschaltet.",
    },
    "title": {"en": "Camera", "de": "Kamera"},
    "movement": {
        "en": "%(name)s saw a movement at %(time)s.",
        "de": "%(name)s: Bewegung um %(time)s Uhr.",
    },
    "not_set": {
        "en": ("%(name)s: its motion detection could not be set. Look in the camera maker's app."),
        "de": (
            "%(name)s: Die Bewegungserkennung ließ sich nicht einstellen. Sieh in der App des "
            "Kameraherstellers nach."
        ),
    },
    "open_live": {"en": "Open live picture", "de": "Live-Bild öffnen"},
    "offline": {
        "en": "%(name)s is not reachable. Check its power and Wi-Fi.",
        "de": "%(name)s ist nicht erreichbar. Prüfe Strom und WLAN.",
    },
    "silent": {
        "en": (
            "%(name)s cannot report movements at the moment. In Home Assistant, reload the "
            "camera's integration (Settings, Devices & services)."
        ),
        "de": (
            "%(name)s kann gerade keine Bewegungen melden. Lade in Home Assistant die Integration "
            "der Kamera neu (Einstellungen, Geräte & Dienste)."
        ),
    },
}


class CamerasError(Exception):
    """The file cannot be used. ``errors`` lists every problem found, one sentence each."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = [_sentence(error) for error in errors]
        super().__init__(" ".join(self.errors))


def _sentence(text: str) -> str:
    """One complete sentence on one line: capitalised, ending with a full stop."""
    text = " ".join(line.strip() for line in text.splitlines() if line.strip())
    text = text[:1].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _describe(value: object) -> str:
    return f'"{value}"' if isinstance(value, str) and value.isprintable() else repr(value)


@dataclass(frozen=True)
class Camera:
    """One camera: the entities of an integration such as Home Assistant's ``ring``."""

    id: str
    name: str
    motion: str
    detection: str
    motion_type: str = DEFAULT_MOTION_TYPE
    live: str | None = None
    room: str | None = None
    network: str | None = None

    @property
    def entities(self) -> tuple[str, ...]:
        named = (self.motion, self.detection, self.live, self.network)
        return tuple(e for e in named if e is not None)


@dataclass(frozen=True)
class Cameras:
    """The whole file."""

    cameras: tuple[Camera, ...]
    wait_for_arrival: int = DEFAULT_WAIT
    quiet_for: int = DEFAULT_QUIET
    recipients: tuple[str, ...] = ()
    version: int = CURRENT_VERSION

    def in_room(self, room_id: str) -> tuple[Camera, ...]:
        """The cameras that name ``room_id``, in the order of the file."""
        return tuple(camera for camera in self.cameras if camera.room == room_id)


# ---------------------------------------------------------------------------------------------
# Reading and validating
# ---------------------------------------------------------------------------------------------


def read_file(path: Path) -> object:
    """Parse the file as YAML, as the lamps' file is read."""
    try:
        return lamp_file.read_file(path)
    except lamp_file.LampsError as err:
        raise CamerasError(err.errors) from None


def _strings(data: object, depth: int = 0) -> Iterator[str]:
    """Every text of a parsed file, keys included."""
    if isinstance(data, str):
        yield data
    elif depth < 40 and isinstance(data, Mapping):
        for key, value in data.items():
            yield from _strings(key, depth + 1)
            yield from _strings(value, depth + 1)
    elif depth < 40 and isinstance(data, list):
        for value in data:
            yield from _strings(value, depth + 1)


def used_entities(files: Mapping[str, object]) -> Mapping[str, str]:
    """Each text the other files hold, by the first file that holds it."""
    found: dict[str, str] = {}
    for name, data in files.items():
        for text in _strings(data):
            found.setdefault(text, name)
    return found


def _whole(
    errors: list[str], data: Mapping[Any, Any], key: str, default: int, bounds: tuple[int, int]
) -> int:
    value = data.get(key, default)
    low, high = bounds
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        errors.append(
            f'field "{key}": must be a whole number of minutes from {low} to {high}, but is '
            f"{_describe(value)}"
        )
        return default
    return value


def _recipients(errors: list[str], raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append(
            'field "recipients": must be a list of notify actions such as '
            f"notify.mobile_app_pixel_8, but is {_describe(raw)}"
        )
        return ()
    found: list[str] = []
    for index, item in enumerate(raw):
        if not isinstance(item, str) or not NOTIFY_ACTION.fullmatch(item):
            errors.append(
                f'field "recipients[{index}]": must be a notify action such as '
                f"notify.mobile_app_pixel_8, but is {_describe(item)}"
            )
        elif item in found:
            errors.append(f'field "recipients[{index}]": "{item}" is listed twice')
        else:
            found.append(item)
    return tuple(found)


def _camera(
    errors: list[str],
    index: int,
    raw: object,
    heating: lamp_file.Heating,
    used: Mapping[str, str],
) -> Camera | None:
    if not isinstance(raw, Mapping):
        errors.append(
            f"cameras[{index}]: must be a mapping with id, name, motion and detection, but is "
            f"{_describe(raw)}"
        )
        return None
    camera_id = raw.get("id")
    where = (
        f'camera "{camera_id}" (cameras[{index}])'
        if isinstance(camera_id, str) and CAMERA_ID.fullmatch(camera_id)
        else f"cameras[{index}]"
    )
    count = len(errors)

    def add(field: str, message: str) -> None:
        errors.append(f'{where}, field "{field}": {message}')

    for key in raw:
        if key not in CAMERA_KEYS:
            add(
                str(key),
                f"is not a known field; the known fields are: {', '.join(sorted(CAMERA_KEYS))}",
            )
    if not isinstance(camera_id, str) or not CAMERA_ID.fullmatch(camera_id):
        add(
            "id",
            "must be a lower-case ASCII slug (letters a-z, digits and _, not starting with _), "
            f"such as hall_camera, but is {_describe(camera_id)}",
        )
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        add("name", f"must be a non-empty text, but is {_describe(name)}")
    if raw.get("network") is not None and camera_id in NOT_AN_ID:
        add("id", f'"{camera_id}" cannot be the id of a camera with "network"')
    motion_type = raw.get("motion_type", DEFAULT_MOTION_TYPE)
    if not isinstance(motion_type, str) or not EVENT_TYPE.fullmatch(motion_type):
        add("motion_type", f"must be an event type such as motion, but is {_describe(motion_type)}")
    for field, domain in ENTITY_FIELDS:
        value = raw.get(field)
        if value is None and field in ("live", "network"):
            continue
        if not isinstance(value, str) or not lamp_file.ENTITY_ID.fullmatch(value):
            add(field, f"must be an entity ID of the domain {domain}, but is {_describe(value)}")
        elif value.split(".", 1)[0] != domain:
            add(field, f'must be an entity of the domain {domain}, but is "{value}"')
        elif value.split(".", 1)[1].startswith("cave_"):
            add(field, f'"{value}" is an entity of the system itself, not the camera\'s')
        elif value in used:
            add(
                field,
                f'"{value}" is named in {used[value]}: a camera\'s entities serve the camera only '
                "(rules C6 and C7)",
            )
    room = raw.get("room")
    if room is not None:
        if not isinstance(room, str):
            add("room", f"must be the id of a room, but is {_describe(room)}")
        elif room not in heating.rooms:
            known = ", ".join(f'"{room_id}"' for room_id in heating.rooms) or "none"
            add("room", f'"{room}" is not a room of heating.yaml; its rooms are: {known}')
    if len(errors) > count:
        return None
    return Camera(
        id=str(camera_id),
        name=str(name).strip(),
        motion=str(raw["motion"]),
        detection=str(raw["detection"]),
        motion_type=str(motion_type),
        live=raw.get("live"),
        room=room,
        network=raw.get("network"),
    )


def parse(
    data: object, heating: lamp_file.Heating, used: Mapping[str, str] | None = None
) -> Cameras:
    """Validate a parsed ``cameras.yaml`` against the heating and the texts of the other files
    (``used_entities``). Raises ``CamerasError`` with every problem found."""
    if data is None:
        raise CamerasError(['the file is empty; it needs at least "version: 1" and "cameras"'])
    if not isinstance(data, Mapping):
        raise CamerasError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise CamerasError([f'field "version": must be a whole number, but is {version!r}'])
    if version != CURRENT_VERSION:
        raise CamerasError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"version {CURRENT_VERSION}"
            ]
        )
    errors: list[str] = []
    if not heating.presence:
        errors.append(
            "heating.yaml has no presence: without it the home always counts as occupied, so the "
            'camera would never watch; name an entity under "presence" there'
        )
    for key in data:
        if key not in TOP_KEYS:
            errors.append(
                f'field "{key}": is not a known field; the known fields are: '
                f"{', '.join(sorted(TOP_KEYS))}"
            )
    wait = _whole(errors, data, "wait_for_arrival", DEFAULT_WAIT, WAIT_RANGE)
    quiet = _whole(errors, data, "quiet_for", DEFAULT_QUIET, QUIET_RANGE)
    recipients = _recipients(errors, data.get("recipients"))
    raw_cameras = data.get("cameras")
    cameras: list[tuple[int, Camera]] = []
    if not isinstance(raw_cameras, list):
        errors.append(
            'field "cameras": is required and must be a list of cameras (it may be empty), but is '
            f"{_describe(raw_cameras)}"
        )
    else:
        for index, raw in enumerate(raw_cameras):
            camera = _camera(errors, index, raw, heating, used or {})
            if camera is not None:
                cameras.append((index, camera))
    ids: dict[str, int] = {}
    entities: dict[str, str] = {}
    for index, camera in cameras:
        where = f'camera "{camera.id}" (cameras[{index}])'
        if camera.id in ids:
            errors.append(f'{where}, field "id": is already used by cameras[{ids[camera.id]}]')
        ids.setdefault(camera.id, index)
        for entity in camera.entities:
            if entity in entities:
                errors.append(
                    f'{where}: "{entity}" is already camera "{entities[entity]}"\'s entity'
                )
            entities.setdefault(entity, camera.id)
    # Each id may stand in the helper with its "~", after a comma.
    told = sum(len(camera.id) + 2 for _, camera in cameras if camera.network) - 1
    if told > TOLD_LENGTH:
        errors.append(
            f'field "cameras": the ids of the cameras with "network" are together {told} '
            f"characters with their separators, more than the {TOLD_LENGTH} the helper that "
            "remembers what was told can hold; use shorter ids"
        )
    if errors:
        raise CamerasError(errors)
    return Cameras(
        cameras=tuple(camera for _, camera in cameras),
        wait_for_arrival=wait,
        quiet_for=quiet,
        recipients=recipients,
        version=version,
    )


def load(
    path: Path,
    heating_file: Path,
    garage: Path | None = None,
    lamps: Path | None = None,
    laundry: Path | None = None,
) -> Cameras:
    """Read and validate a ``cameras.yaml`` against the ``heating.yaml`` it is applied with and,
    where the home has them, the garage door's, the lamps' and the laundry's files."""
    files = {
        name: read_file(path_)
        for name, path_ in (
            ("heating.yaml", heating_file),
            ("garage.yaml", garage),
            ("lamps.yaml", lamps),
            ("laundry.yaml", laundry),
        )
        if path_ is not None
    }
    data = read_file(path)
    try:
        return parse(data, lamp_file.heating_of(files["heating.yaml"]), used_entities(files))
    except CamerasError as err:
        raise CamerasError([f"{path}: {error}" for error in err.errors]) from None


# ---------------------------------------------------------------------------------------------
# Rules C1 to C5, C10 and C11: the automations
# ---------------------------------------------------------------------------------------------


def _literal(text: str) -> str:
    """``text`` as a Jinja string literal."""
    return json.dumps(text, ensure_ascii=False)


def message_template(key: str, camera: Camera) -> str:
    """The sentence of ``key`` as a template that renders it in the message language."""
    values = {"name": _literal(camera.name), "time": "seen"}

    def sentence(language: str) -> str:
        parts = re.split(r"%\((\w+)\)s", TEXTS[key][language])
        return " ~ ".join(
            values[part] if index % 2 else _literal(part)
            for index, part in enumerate(parts)
            if index % 2 or part
        )

    return (
        f"{{{{ {sentence('de')} if is_state('{MESSAGE_LANGUAGE}', 'Deutsch') "
        f"else {sentence('en')} }}}}"
    )


def _notify(cameras: Cameras, data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """A call of ``script.cave_notify`` for each recipient, or one for the helper's phone."""
    return [
        {
            "action": "script.cave_notify",
            "data": {**data, **({"notify_service": service} if service else {})},
        }
        for service in cameras.recipients or (None,)
    ]


def _clear(cameras: Cameras, data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """A call of ``script.cave_notify_clear`` for each recipient, or one for the helper's phone."""
    return [
        {
            "action": "script.cave_notify_clear",
            "data": {**data, **({"notify_service": service} if service else {})},
        }
        for service in cameras.recipients or (None,)
    ]


def wanted_template() -> str:
    """Rule C1: ``off``, ``on`` or ``none`` (nothing is wanted)."""
    return (
        f"{{% if is_state('{PAUSE}', 'on') or is_state('{OCCUPIED}', 'on') %}}off"
        f"{{% elif is_state('{PAUSE}', 'off') and is_state('{OCCUPIED}', 'off') %}}on"
        "{% else %}none{% endif %}"
    )


def detection_automation(camera: Camera, cameras: Cameras) -> dict[str, Any]:
    """Rules C1 to C3 for one camera.

    Triggered by each moment of C1, and by a reload of the automations (so that ``./cave apply``
    acts at once), it calls the detection switch with the state wanted then, reads the switch
    ``CHECK_SECONDS`` later, and repeats the call while it is not as wanted, ``TRIES`` calls in all;
    then one message says that it could not be set. The mode ``restart`` lets a later moment take
    over from a check in progress. A change by hand after the check triggers nothing (C2). The check
    ends without a message when the wanted state has changed meanwhile, as when the occupancy
    becomes unknown.
    """
    switch = camera.detection
    wanted = f"'{switch}', wanted"
    # What is wanted at the time of the reading, not at the start of the run.
    now = f"{{% set now %}}{wanted_template()}{{% endset %}}"
    tag = f"cave_camera_detection_{camera.id}"
    return {
        "id": f"{DETECTION_ID_PREFIX}{camera.id}",
        "alias": f"Cave: {camera.name} motion detection, off while somebody is home",
        "description": (
            "C1 to C3: the detection is set at each moment that decides it and checked "
            f"{CHECK_SECONDS} seconds later. {MADE}"
        ),
        "mode": "restart",
        "max_exceeded": "silent",
        "triggers": [
            {"trigger": "state", "id": "occupancy", "entity_id": OCCUPIED, "to": ["on", "off"]},
            {"trigger": "state", "id": "pause", "entity_id": PAUSE, "to": ["on", "off"]},
            {"trigger": "homeassistant", "id": "start", "event": "start"},
            {
                "trigger": "state",
                "id": "switch_back",
                "entity_id": switch,
                "not_from": ["on", "off"],
                "to": ["on", "off"],
            },
            {"trigger": "event", "id": "reload", "event_type": "automation_reloaded"},
        ],
        "variables": {"wanted": wanted_template()},
        "conditions": [
            {
                "alias": "Something is wanted",
                "condition": "template",
                "value_template": "{{ wanted != 'none' }}",
            }
        ],
        "actions": [
            {
                "repeat": {
                    "sequence": [
                        {
                            "if": [
                                {"condition": "template", "value_template": "{{ wanted == 'on' }}"}
                            ],
                            "then": [
                                {
                                    "action": "switch.turn_on",
                                    "target": {"entity_id": switch},
                                    "continue_on_error": True,
                                }
                            ],
                            "else": [
                                {
                                    "action": "switch.turn_off",
                                    "target": {"entity_id": switch},
                                    "continue_on_error": True,
                                }
                            ],
                        },
                        {"delay": {"seconds": CHECK_SECONDS}},
                    ],
                    "until": [
                        {
                            "condition": "template",
                            "value_template": (
                                f"{now}{{{{ is_state({wanted}) or repeat.index >= {TRIES} "
                                "or now != wanted }}"
                            ),
                        }
                    ],
                }
            },
            {
                "alias": "It could not be set",
                "if": [
                    {
                        "condition": "template",
                        "value_template": (
                            f"{now}{{{{ not is_state({wanted}) and now == wanted }}}}"
                        ),
                    }
                ],
                "then": _notify(
                    cameras,
                    {
                        "title": message_template("title", camera),
                        "message": message_template("not_set", camera),
                        "notification_id": tag,
                        "tag": tag,
                    },
                ),
            },
        ],
    }


def lamp_template(lamps: Sequence[str]) -> str:
    """Rule B21: whether one of the ``lamps`` changed in the ``LAMP_SECONDS`` before the
    movement, by the event's time and the lamps' ``last_changed``."""
    changed = "\n  or ".join(
        f"(states['{entity}'] is not none\n"
        f"    and 0 <= at - as_timestamp(states['{entity}'].last_changed) <= {LAMP_SECONDS})"
        for entity in lamps
    )
    return f"{{% set at = as_timestamp(trigger.to_state.state) %}}\n{{{{ {changed} }}}}\n"


def motion_automation(
    camera: Camera, cameras: Cameras, lamps: Sequence[str] = ()
) -> dict[str, Any]:
    """Rules C4 and C5 for one camera.

    The trigger ``event.received`` never fires for a state restored at a start or a change from
    ``unavailable``. While a movement waits or the quiet time runs, the mode ``single`` drops the
    next ones. The wait ends early at an arrival or a pause, and the message is sent only if the
    home is still empty at its end.

    With ``lamps``, those with ``lived_in``, a movement right after one of them changed is told
    with a sentence more, under a tag of its own, and does not begin the quiet time (B21).
    """
    empty = [
        {"condition": "state", "entity_id": OCCUPIED, "state": "off"},
        {"condition": "state", "entity_id": PAUSE, "state": "off"},
    ]
    tag = f"cave_camera_motion_{camera.id}"
    message: dict[str, Any] = {
        "title": message_template("title", camera),
        "message": message_template("movement", camera),
        "notification_id": tag,
        "tag": tag,
    }
    if camera.live is not None:
        message["actions"] = [
            {"action": "URI", "title": message_template("open_live", camera), "uri": MORE_URL}
        ]
    seen = {"seen": "{{ as_timestamp(trigger.to_state.state) | timestamp_custom('%H:%M') }}"}
    quiet: dict[str, Any] = {
        "alias": "No second message for a while",
        "delay": {"minutes": cameras.quiet_for},
    }
    if lamps:
        # Looked at when the movement comes, not after the wait.
        seen["lamp"] = lamp_template(lamps)
        message["message"] += f"{{% if lamp %}} {message_template('lamp', camera)}{{% endif %}}"
        message["notification_id"] = message["tag"] = f"{tag}{{% if lamp %}}{LAMP_TAG}{{% endif %}}"
        quiet = {
            "alias": "No second message for a while, unless a lamp may be what was seen",
            "if": [{"condition": "template", "value_template": "{{ not lamp }}"}],
            "then": [{"delay": {"minutes": cameras.quiet_for}}],
        }
    return {
        "id": f"{MOTION_ID_PREFIX}{camera.id}",
        "alias": f"Cave: {camera.name} tells a movement while nobody is home",
        "description": f"C4 and C5: a movement is told once the home is still empty. {MADE}",
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [
            {
                "trigger": "event.received",
                "target": {"entity_id": camera.motion},
                "options": {"event_type": [camera.motion_type]},
            }
        ],
        "conditions": list(empty),
        "actions": [
            {"variables": seen},
            {
                "alias": "Until somebody comes home or the camera is paused",
                "wait_for_trigger": [
                    {"trigger": "state", "entity_id": OCCUPIED, "to": "on"},
                    {"trigger": "state", "entity_id": PAUSE, "to": "on"},
                ],
                "timeout": {"minutes": cameras.wait_for_arrival},
                "continue_on_timeout": True,
            },
            {
                "alias": "Nobody was recognised meanwhile",
                "condition": "template",
                "value_template": "{{ wait.trigger is none }}",
            },
            *empty,
            *_notify(cameras, message),
            quiet,
        ],
    }


def _told_once(
    cameras: Cameras,
    *,
    helper: str,
    entries: Sequence[str],
    entry: str,
    back: str,
    gone: str,
    seen: str,
    minutes: int,
    text: str,
    camera: Camera,
    tag: str,
    alias: str,
    description: str,
) -> dict[str, Any]:
    """What rules C10 and C11 share: told once when the home is empty and ``gone`` has held for
    ``minutes`` since ``seen`` last changed, remembered in ``helper`` as ``entry``, and taken off
    the phones once ``back`` holds.

    A look once a minute, not a ``for`` of a trigger: that would be lost with a restart or a reload,
    and would not fire for a camera that was gone before the home became empty. The waiting time is
    read from ``last_changed``, so any other state in between starts it again. What was told is kept
    in a helper, which outlives a restart. ``entries`` are all the helper may hold.
    """
    mine, earlier = entry, f"{entry}~"
    told = f"states('{helper}').split(',')"
    step = (
        f"{{% set told = {told} %}}\n"
        f"{{% if {back} and ('{mine}' in told or '{earlier}' in told) %}}"
        "back\n"
        f"{{% elif is_state('{OCCUPIED}', 'on') and '{mine}' in told %}}arrived\n"
        f"{{% elif is_state('{OCCUPIED}', 'off') and is_state('{PAUSE}', 'off')\n"
        # Without its memory, a message would come again every minute.
        f"  and states['{helper}'] is not none and not is_state('{helper}', 'unavailable')\n"
        f"  and '{mine}' not in told and {gone}\n"
        f"  and as_timestamp(now()) - as_timestamp({seen}.last_changed) "
        f">= {minutes * 60} %}}tell\n"
        "{% else %}none{% endif %}"
    )

    def remember(found: str | None) -> dict[str, Any]:
        others = f"reject('in', ['{mine}', '{earlier}'])"
        keep = f"{told} | select('in', {list(entries)!r}) | {others} | list"
        added = f" + ['{found}']" if found else ""
        return {
            "action": "input_text.set_value",
            "target": {"entity_id": helper},
            "data": {"value": f"{{{{ ({keep}{added}) | join(',') }}}}"},
        }

    def when(name: str) -> dict[str, Any]:
        return {"condition": "template", "value_template": f"{{{{ step == '{name}' }}}}"}

    return {
        "id": tag,
        "alias": alias,
        "description": f"{description} {MADE}",
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [{"trigger": "time_pattern", "minutes": "/1"}],
        "variables": {"step": step},
        "conditions": [{"condition": "template", "value_template": "{{ step != 'none' }}"}],
        "actions": [
            {
                "choose": [
                    {
                        "alias": "It is back: the message goes, silently",
                        "conditions": [when("back")],
                        "sequence": [
                            remember(None),
                            *_clear(cameras, {"notification_id": tag, "tag": tag}),
                        ],
                    },
                    {
                        "alias": "Somebody is home: tell again after the next leaving",
                        "conditions": [when("arrived")],
                        "sequence": [remember(earlier)],
                    },
                ],
                "default": [
                    remember(mine),
                    *_notify(
                        cameras,
                        {
                            "title": message_template("title", camera),
                            "message": message_template(text, camera),
                            "notification_id": tag,
                            "tag": tag,
                        },
                    ),
                ],
            }
        ],
    }


def offline_automation(camera: Camera, cameras: Cameras) -> dict[str, Any]:
    """Rule C10 for one camera with ``network`` (``_told_once``)."""
    network = str(camera.network)
    # Only entries of cameras that are still there are kept, so that the helper never overflows.
    entries = [
        entry
        for other in cameras.cameras
        if other.network is not None
        for entry in (other.id, f"{other.id}~")
    ]
    return _told_once(
        cameras,
        helper=TOLD,
        entries=entries,
        entry=camera.id,
        back=f"is_state('{network}', 'home')",
        gone=f"is_state('{network}', 'not_home')",
        seen=f"states['{network}']",
        minutes=OFFLINE_MINUTES,
        text="offline",
        camera=camera,
        tag=f"{OFFLINE_ID_PREFIX}{camera.id}",
        alias=f"Cave: {camera.name} tells that it is not reachable",
        description=(
            f"C10: told once when the home is empty and the camera has been off the network for "
            f"{OFFLINE_MINUTES} minutes."
        ),
    )


def silent_key(camera: Camera) -> str:
    """What ``SILENT_TOLD`` calls a camera: not its id, which every camera may choose freely, so
    that no id reads as a state of the helper and many long ids still fit. The letter keeps a
    value of digits from being taken for a number."""
    return f"c{hashlib.sha256(camera.id.encode()).hexdigest()[:6]}"


def silent_automation(camera: Camera, cameras: Cameras) -> dict[str, Any]:
    """Rule C11 for one camera (``_told_once``). ``unknown`` is a working entity without a
    movement yet; a missing one says nothing either way. While the network tracker is ``not_home``,
    rule C10 tells."""
    motion = camera.motion
    gone = f"is_state('{motion}', 'unavailable')"
    if camera.network is not None:
        gone += f" and not is_state('{camera.network}', 'not_home')"
    return _told_once(
        cameras,
        helper=SILENT_TOLD,
        entries=[
            entry
            for other in cameras.cameras
            for entry in (silent_key(other), f"{silent_key(other)}~")
        ],
        entry=silent_key(camera),
        back=f"states['{motion}'] is not none and not is_state('{motion}', 'unavailable')",
        gone=gone,
        seen=f"states['{motion}']",
        minutes=SILENT_MINUTES,
        text="silent",
        camera=camera,
        tag=f"{SILENT_ID_PREFIX}{camera.id}",
        alias=f"Cave: {camera.name} tells that it cannot report movements",
        description=(
            f"C11: told once when the home is empty and the motion entity has been unavailable for "
            f"{SILENT_MINUTES} minutes."
        ),
    )


def automations(cameras: Cameras, lamps: Sequence[str] = ()) -> list[dict[str, Any]]:
    """Three automations per camera, a fourth for one with ``network``, in the order of the file,
    with stable ids. ``lamps`` are the entities of the applied lamps with ``lived_in`` (rule B21).
    """
    found: list[dict[str, Any]] = []
    for camera in cameras.cameras:
        found.append(detection_automation(camera, cameras))
        found.append(motion_automation(camera, cameras, lamps))
        if camera.network is not None:
            found.append(offline_automation(camera, cameras))
        found.append(silent_automation(camera, cameras))
    return found


def render_automations(items: Sequence[Mapping[str, Any]]) -> str:
    """The automations as the text of their file."""
    return lamp_file.render_automations(items, AUTOMATIONS_HEADER)


# ---------------------------------------------------------------------------------------------
# The validator
# ---------------------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """Validate the file named in ``argv`` against ``--heating``; return the exit status."""
    parser = argparse.ArgumentParser(
        prog="cameras.py",
        description="Validate a cameras.yaml against the heating.yaml it is applied with.",
    )
    parser.add_argument("file", type=Path, help="the cameras.yaml to validate")
    parser.add_argument(
        "--heating", type=Path, required=True, help="the heating.yaml it is applied with"
    )
    for name in ("garage", "lamps", "laundry"):
        parser.add_argument(
            f"--{name}",
            type=Path,
            help=f"the {name}.yaml it is applied with: none of its entities is a camera's",
        )
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_USAGE if stop.code else EXIT_VALID
    path: Path = args.file
    try:
        cameras = load(path, args.heating, args.garage, args.lamps, args.laundry)
    except CamerasError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error.removeprefix(f'{path}: ')}\n")
        return EXIT_INVALID
    count = len(cameras.cameras)
    names = ", ".join(camera.id for camera in cameras.cameras) or "none"
    sys.stdout.write(
        f"{path} is valid: version {cameras.version}, {count} camera{'s' if count != 1 else ''} "
        f"({names}).\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main())
