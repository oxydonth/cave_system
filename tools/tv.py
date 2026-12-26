"""The TV's file ``cave/tv.yaml`` (concept section 23.3): its validator, and the automations of
rules F1, F2, F8 to F17 that the dashboard generator makes from its applied copy.

Usage as the validator, inside the Home Assistant container (where PyYAML is installed), as
``./cave apply``, the update's check of a new release and ``cave restore`` run it::

    python /cave/tools/tv.py /config/cave/tv.yaml --heating /config/cave/heating.yaml \\
        [--lamps /config/cave/lamps.yaml]

The file, version 1::

    version: 1
    name: Living room TV                  # shown on the dashboards
    room: living_room                     # optional: the room of heating.yaml the TV stands in
    tv: media_player.living_room_tv       # Home Assistant's androidtv_remote
    cast: media_player.living_room_cast   # optional: Home Assistant's cast
    notify: notify.living_room_tv         # optional: Home Assistant's nfandroidtv
    receiver: false                       # optional: the sound goes through another device
    off_when_leaving: false               # optional: off when everybody leaves (F17)
    welcome:                              # optional: music when somebody comes home
      video: "example-id_"                # the 11 characters that name a YouTube video
      # instead of video, a public or unlisted playlist and the songs it may start with:
      # playlist: "example-playlist_"
      # starts: ["example-id_", "example-2__"]
      from: "17:00"                       # from 12:00 to 22:00
      until: "21:00"
      volume: 25                          # percent; required without, refused with receiver
      minutes: 120                        # optional, 15 to 360; not with playlist
    film_lamp:                            # optional: a lamp that follows a film (F13)
      lamp: reading_lamp                  # the id of a lamp of lamps.yaml
      apps: ["YouTube"]                   # the apps in which a film plays, as cast names them

Exit status 0 means the file is valid; one line on standard output says so. Exit status 1 means it
is not valid or cannot be read: standard error gets one line saying so, followed by every problem
found, one complete sentence per line, each naming the field. Exit status 2 means the command was
called wrongly.

Nothing here is Home Assistant's: the automations call ``media_player.turn_off``,
``nfandroidtv.send_message`` and ``input_text.set_value`` on the parcels' helper, and with
``welcome`` the one automation of F8 to F11 calls ``media_player.turn_on``, ``volume_set`` and
``play_media`` and presses the off button (the plan's acceptance holds them to that). With
``film_lamp`` the automation of F13 calls ``turn_off`` and ``turn_on`` of its lamp's domain on that
lamp and nothing else. With ``room``,
or a place in ``plan.yaml``, the automation of F16 calls ``media_player.turn_on`` on a person's
press. With ``off_when_leaving`` the automation of F17 presses the off button when the home
becomes away, and does nothing else.

The ids of the video, the playlist and its songs are in the file and in the automation made from
it, and in no message of this module (F12).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

# Like render_dashboard.py: from the repository's root it is tools.tv; run as /cave/tools/tv.py,
# also with `python -I`, the files beside this one.
if __package__:
    from tools import cameras as camera_file
    from tools import lamps as lamp_file
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import cameras as camera_file  # type: ignore[import-not-found, no-redef]
    import lamps as lamp_file  # type: ignore[import-not-found, no-redef]

CURRENT_VERSION: Final = 1
TOP_KEYS: Final = frozenset(
    {
        "version",
        "name",
        "tv",
        "room",
        "cast",
        "notify",
        "receiver",
        "welcome",
        "film_lamp",
        "off_when_leaving",
    }
)
FILM_KEYS: Final = frozenset({"lamp", "apps"})
MOST_APPS: Final = 20
WELCOME_KEYS: Final = frozenset(
    {"video", "playlist", "starts", "from", "until", "volume", "minutes"}
)
VIDEO: Final = re.compile(r"[A-Za-z0-9_-]{11}")
PLAYLIST: Final = re.compile(r"[A-Za-z0-9_-]{13,64}")
"""Letters, digits, ``-`` and ``_`` only, so nothing of it can add a parameter to the link."""
MOST_STARTS: Final = 50
CLOCK: Final = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
HOURS: Final = ("12:00", "22:00")
"""The earliest ``from`` and the latest ``until`` of the music (F9)."""
MINUTES: Final = (15, 360)
DEFAULT_MINUTES: Final = 120
ENTITY_FIELDS: Final = (("tv", "media_player"), ("cast", "media_player"), ("notify", "notify"))
REQUIRED: Final = frozenset({"tv"})

EXIT_VALID: Final = 0
EXIT_INVALID: Final = 1
EXIT_USAGE: Final = 2

OFF_BUTTON: Final = "input_button.cave_tv_off"
"""The helper of packages/cave_tv.yaml; "Everything off" and "Good night" switch off too."""
BUTTONS: Final = (OFF_BUTTON, lamp_file.EVERYTHING_OFF_BUTTON, lamp_file.GOOD_NIGHT_BUTTON)
ON_BUTTON: Final = "input_button.cave_tv_on"
"""The helper of packages/cave_tv.yaml, "Switch on": only a person's press on the TV in its room
or on the plan (F16). Nothing of the system presses it."""
PARCELS_SHOWN: Final = "input_text.cave_tv_parcels"
"""The helper of packages/cave_tv.yaml with the parcels shown today (F15)."""
PARCELS: Final = "sensor.cave_parcels"
MESSAGE_LANGUAGE: Final = "input_select.cave_message_language"
EVENT: Final = "cave_notify_copy"
"""The event of script.cave_notify; with ``tv: true`` it is also for the TV (F14)."""

WELCOME_SWITCH: Final = "input_boolean.cave_tv_welcome"
"""The helper of packages/cave_tv.yaml, "Music when coming home"."""
WELCOME_ALIAS: Final = "Cave: TV music when coming home"
"""Fixed: the recorder leaves the automation out by the entity ID it gets from it (F12)."""
YOUTUBE_APP: Final = "com.google.android.youtube.tv"
PLAYING: Final = "['playing', 'paused', 'buffering']"

OFF_ID: Final = "cave_tv_off"
WELCOME_ID: Final = "cave_tv_welcome"
MESSAGE_ID: Final = "cave_tv_message"
PARCELS_ID: Final = "cave_tv_parcels"
OFF_ALIAS: Final = "Cave: TV off"
FILM_ID: Final = "cave_tv_film_lamp"
FILM_ALIAS: Final = "Cave: TV film lamp"
"""Fixed: the recorder leaves the automation out by the entity ID it gets from it (F5)."""
LEAVING_ID: Final = "cave_tv_leaving"
LEAVING_ALIAS: Final = "Cave: TV off when the home becomes away"
ON_ID: Final = "cave_tv_on"
ON_ALIAS: Final = "Cave: TV on"
"""The entity IDs of the three automations follow from their aliases; each asks after the other."""
OFF_AUTOMATION: Final = "automation.cave_tv_off"
ON_AUTOMATION: Final = "automation.cave_tv_on"
WELCOME_AUTOMATION: Final = "automation.cave_tv_music_when_coming_home"
OFF_WAIT_SECONDS: Final = 40
"""Longer than a run of F1 can last: how long "Switch on" waits for one to end."""

CHECK_SECONDS: Final = 5
"""How long the TV must have reported ``on`` anew before the second key, and how long the run
rests after it (rule F1)."""
# More than the 16 seconds after which androidtvremote2 closes a connection gone silent.
PROOF_SECONDS: Final = 20
"""How long the run waits for that report: the state follows about 2 seconds after a key, and a
second key sent too early would switch the TV on again."""
SHOWN_SECONDS: Final = 20
TITLE_LIMIT: Final = 40
TEXT_LIMIT: Final = 160
ON_SECONDS: Final = 30
"""The TV has been on this long before the parcels are shown (F15)."""
EMPTY_SECONDS: Final = 3600
"""The home was empty this long before an arrival counts for the music (F8)."""
LAMP_SECONDS: Final = 900
"""A lamp that has been on longer than this says that somebody was there (F8)."""
ENDED_SECONDS: Final = 5
"""A holiday that ended this short a time ago may have been ended by the arrival itself (F8)."""
QUIET_SECONDS: Final = 60
"""No press of an off button within this time before the music starts (F9)."""
ON_WAIT_SECONDS: Final = 20
"""How long the run waits for ``on``: longer than the 16 after which the integration's library
closes a silent connection, so no key arrives later (F10)."""
HAND_SECONDS: Final = 5
"""The TV stays ``on`` without a break this long before the link (F10)."""
APP_AFTER_SECONDS: Final = 2
"""How long after ``on`` the app in front is read, against which a later one is a hand (F10)."""
LEVEL_WAIT_SECONDS: Final = 10
LEVEL_TOLERANCE: Final = 2
"""Percent the TV's level may be above ``volume`` (F10)."""
TITLE_AFTER_SECONDS: Final = 60
"""When after the link the title of the music has to stand again (F11)."""
NAMED_SECONDS: Final = 15
"""How long after the link another title than the one before may show as the music's (F11)."""
PLAYLIST_WATCH_SECONDS: Final = 24 * 60 * 60
"""How long the run of a playlist, which no time ends, waits for the home to become away."""
QUIET_END: Final = 7
QUIET_START: Final = 22
MOST_PARCELS: Final = 10
FILM_PLAY_SECONDS: Final = 60
"""How long a film that starts to buffer is waited for until ``cast`` says ``playing`` (F13)."""
FILM_STOPPED_SECONDS: Final = 3
"""``paused``, ``idle`` or ``off`` this long ends the film's darkness, ``unavailable`` this long
ends the run (F13)."""
FILM_MOST_SECONDS: Final = 5 * 60 * 60
MUSIC_SECONDS: Final = 120
"""The music of F8 to F11 is no film for this long after its run was triggered (F13)."""
CARRIERS: Final = {
    "dhl": "DHL",
    "hermes": "Hermes",
    "dpd": "DPD",
    "ups": "UPS",
    "amazon": "Amazon",
}

MADE: Final = "Made from cave/tv.yaml."
AUTOMATIONS_FILE: Final = "tv.yaml"
"""The file in the directory of generated automations that holds the TV's automations."""
AUTOMATIONS_HEADER: Final = (
    "# Generated by tools/render_dashboard.py from the applied tv.yaml (section 23)\n"
    "# by `./cave apply` and `cave update`. Do not edit: the next regeneration overwrites it.\n"
)

# Every word the parcels' message holds, in both languages (concept section 4.5).
TEXTS: Final[dict[str, dict[str, str]]] = {
    "title": {"en": "Parcels", "de": "Pakete"},
    "one": {"en": "%(count)s parcel today: %(list)s", "de": "%(count)s Paket heute: %(list)s"},
    "many": {"en": "%(count)s parcels today: %(list)s", "de": "%(count)s Pakete heute: %(list)s"},
    "by": {"en": "by %(time)s", "de": "bis %(time)s"},
    "from": {"en": "from %(time)s", "de": "ab %(time)s"},
}


class TvError(Exception):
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
class Welcome:
    """The music when somebody comes home (F8 to F11): one ``video``, or a ``playlist`` with the
    videos of it that a run may start with."""

    video: str | None
    start: str
    until: str
    volume: int | None = None
    minutes: int = DEFAULT_MINUTES
    playlist: str | None = None
    starts: tuple[str, ...] = ()


@dataclass(frozen=True)
class FilmLamp:
    """The lamp that follows a film (F13): the id of a lamp of ``lamps.yaml`` and the apps, as
    ``cast`` names them, in which a film plays."""

    lamp: str
    apps: tuple[str, ...]


@dataclass(frozen=True)
class Household:
    """What the TV's file reads of ``heating.yaml``: nothing else of it."""

    presence: tuple[str, ...] = ()
    holiday: bool = False
    guest_switches: tuple[str, ...] = ()
    """The rooms' ``schedule`` helpers that are an ``input_boolean``, and the helper of
    ``guest_mode`` (concept section 5.19): the guest modes, each once."""
    rooms: tuple[str, ...] = ()
    """The ids of ``rooms``, where ``room`` may put the TV."""
    watched_rooms: tuple[str, ...] = ()


def household_of(data: object) -> Household:
    """The parts of a parsed ``heating.yaml`` that the TV's file reads. ``cave_heating``'s own
    validator judges that file."""
    if not isinstance(data, Mapping):
        return Household()
    presence = data.get("presence")
    listed = [presence] if isinstance(presence, str) else presence
    rooms = data.get("rooms")
    block = data.get("guest_mode")
    guest = block.get("entity") if isinstance(block, Mapping) else None
    known = lamp_file.heating_of(data)
    return Household(
        rooms=tuple(known.rooms),
        watched_rooms=tuple(sorted(known.watched_rooms)),
        presence=tuple(e for e in listed if isinstance(e, str)) if isinstance(listed, list) else (),
        holiday=data.get("holiday") is not None,
        guest_switches=tuple(
            dict.fromkeys(
                [
                    room["schedule"]
                    for room in (rooms if isinstance(rooms, list) else [])
                    if isinstance(room, Mapping)
                    and isinstance(room.get("schedule"), str)
                    and room["schedule"].startswith("input_boolean.")
                ]
                + ([guest] if isinstance(guest, str) else [])
            )
        ),
    )


@dataclass(frozen=True)
class Tv:
    """The whole file."""

    name: str
    tv: str
    cast: str | None = None
    notify: str | None = None
    receiver: bool = False
    welcome: Welcome | None = None
    film_lamp: FilmLamp | None = None
    off_when_leaving: bool = False
    version: int = CURRENT_VERSION
    room: str | None = None
    placed: bool = False
    """Whether the applied ``plan.yaml`` puts the TV on a floor; the generator says so."""

    @property
    def switchable(self) -> bool:
        """The TV stands in a room or on the plan, so "Switch on" is there (F16)."""
        return self.room is not None or self.placed

    @property
    def entities(self) -> tuple[str, ...]:
        return tuple(e for e in (self.tv, self.cast, self.notify) if e is not None)


# ---------------------------------------------------------------------------------------------
# Reading and validating
# ---------------------------------------------------------------------------------------------


def read_file(path: Path) -> object:
    """Parse the file as YAML, as the lamps' file is read."""
    try:
        return lamp_file.read_file(path)
    except lamp_file.LampsError as err:
        raise TvError(err.errors) from None


def _key_name(prefix: str, key: object) -> str:
    """How an unknown key is named: one that is not a short word could be a mistyped line with
    the video in it, which no message quotes (F12)."""
    if isinstance(key, str) and re.fullmatch(r"[a-z_]{1,20}", key):
        return f'field "{prefix}{key}": is not a known field'
    return f"{prefix or 'the file'} has a key that is not a known field"


def _whole(value: object, lowest: int, highest: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and lowest <= value <= highest


def _music(raw: Mapping[Any, Any], errors: list[str]) -> None:
    """Either ``video``, or ``playlist`` with ``starts``. No message quotes a value (F12)."""
    video_said = (
        "the 11 characters (A-Z, a-z, 0-9, - and _) that name a YouTube video, in quotes, "
        "not an address"
    )
    if "playlist" not in raw:
        if "starts" in raw:
            errors.append('field "welcome.starts": needs "welcome.playlist"')
        video = raw.get("video")
        if not isinstance(video, str) or not VIDEO.fullmatch(video):
            errors.append(f'field "welcome.video": must be {video_said}')
        return
    if "video" in raw:
        errors.append('field "welcome.playlist": is not allowed beside "welcome.video"')
    playlist = raw.get("playlist")
    if not isinstance(playlist, str) or not PLAYLIST.fullmatch(playlist):
        errors.append(
            'field "welcome.playlist": must be the id of a playlist, 13 to 64 characters '
            "(A-Z, a-z, 0-9, - and _), in quotes, not an address"
        )
    if "minutes" in raw:
        errors.append(
            'field "welcome.minutes": is not allowed with "welcome.playlist": no time ends a '
            "playlist"
        )
    starts = raw.get("starts")
    if not isinstance(starts, list) or not 1 <= len(starts) <= MOST_STARTS:
        errors.append(
            f'field "welcome.starts": must be a list of 1 to {MOST_STARTS} videos of the playlist'
        )
        return
    seen: set[str] = set()
    for number, video in enumerate(starts, start=1):
        where = f'field "welcome.starts", entry {number}'
        if not isinstance(video, str) or not VIDEO.fullmatch(video):
            errors.append(f"{where}: must be {video_said}")
        elif video in seen:
            errors.append(f"{where}: is already in the list")
        else:
            seen.add(video)


def _welcome(
    data: Mapping[Any, Any], receiver: bool, household: Household | None, errors: list[str]
) -> Welcome | None:
    """The mapping ``welcome``. No message quotes a value (F12)."""
    raw = data.get("welcome")
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        errors.append(
            'field "welcome": must be a mapping of video (or playlist and starts), from and until'
        )
        return None
    before = len(errors)
    if data.get("cast") is None:
        errors.append('field "welcome": needs "cast", the TV\'s media_player of Google Cast')
    if household is None or not household.presence:
        errors.append('field "welcome": needs "presence" in the heating.yaml it is applied with')
    for key in raw:
        if key not in WELCOME_KEYS:
            errors.append(
                f"{_key_name('welcome.', key)}; the known fields are: "
                f"{', '.join(sorted(WELCOME_KEYS))}"
            )
    _music(raw, errors)
    times: dict[str, str] = {}
    for key in ("from", "until"):
        value = raw.get(key)
        if isinstance(value, str) and CLOCK.fullmatch(value) and HOURS[0] <= value <= HOURS[1]:
            times[key] = value
        else:
            errors.append(
                f'field "welcome.{key}": must be a time "HH:MM" from "{HOURS[0]}" to '
                f'"{HOURS[1]}", in quotes'
            )
    if len(times) == 2 and times["until"] <= times["from"]:
        errors.append('field "welcome.until": must be later than "welcome.from"')
    volume = raw.get("volume")
    if receiver and "volume" in raw:
        errors.append(
            'field "welcome.volume": is not allowed with "receiver: true": the TV cannot set how '
            "loud the other device is"
        )
    elif not receiver and not _whole(volume, 1, 100):
        errors.append('field "welcome.volume": must be a whole number from 1 to 100 (percent)')
    minutes = DEFAULT_MINUTES if "playlist" in raw else raw.get("minutes", DEFAULT_MINUTES)
    if not _whole(minutes, *MINUTES):
        errors.append(
            f'field "welcome.minutes": must be a whole number from {MINUTES[0]} to {MINUTES[1]}'
        )
    if len(errors) > before:
        return None
    return Welcome(
        video=raw.get("video"),
        playlist=raw.get("playlist"),
        starts=tuple(raw.get("starts", ())),
        start=times["from"],
        until=times["until"],
        volume=None if receiver else int(cast(int, volume)),
        minutes=int(cast(int, minutes)),
    )


def _film_lamp(
    data: Mapping[Any, Any], lamps: Collection[str] | None, errors: list[str]
) -> FilmLamp | None:
    """The mapping ``film_lamp``; ``lamps`` are the ids of ``lamps.yaml``, ``None`` without it."""
    raw = data.get("film_lamp")
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        errors.append('field "film_lamp": must be a mapping of lamp and apps')
        return None
    before = len(errors)
    if data.get("cast") is None:
        errors.append('field "film_lamp": needs "cast", the TV\'s media_player of Google Cast')
    for key in raw:
        if key not in FILM_KEYS:
            errors.append(
                f"{_key_name('film_lamp.', key)}; the known fields are: "
                f"{', '.join(sorted(FILM_KEYS))}"
            )
    lamp = raw.get("lamp")
    if lamps is None:
        errors.append('field "film_lamp": needs a cave/lamps.yaml with the lamp')
    elif not isinstance(lamp, str) or lamp not in lamps:
        known = ", ".join(f'"{item}"' for item in lamps) or "none"
        errors.append(
            f'field "film_lamp.lamp": must be the id of a lamp of lamps.yaml, but is '
            f"{_describe(lamp)}; its lamps are: {known}"
        )
    apps = raw.get("apps")
    if not isinstance(apps, list) or not 1 <= len(apps) <= MOST_APPS:
        errors.append(
            f'field "film_lamp.apps": must be a list of 1 to {MOST_APPS} app names, as "cast" '
            "shows them"
        )
    else:
        for number, app in enumerate(apps, start=1):
            where = f'field "film_lamp.apps", entry {number}'
            if not isinstance(app, str) or not app.strip() or not app.isprintable():
                errors.append(f"{where}: must be the name of an app, one line of text")
            elif app in apps[: number - 1]:
                errors.append(f"{where}: is already in the list")
    if len(errors) > before:
        return None
    return FilmLamp(lamp=str(lamp), apps=tuple(cast(list[str], apps)))


def _room(data: Mapping[Any, Any], household: Household, errors: list[str]) -> str | None:
    """``room``, as a lamp names its own: a room of ``rooms``, which has a page."""
    room = data.get("room")
    if room is None:
        return None
    if not isinstance(room, str):
        errors.append(f'field "room": must be the id of a room, but is {_describe(room)}')
    elif room in household.watched_rooms:
        errors.append(
            f'field "room": "{room}" is a room of watched_rooms in heating.yaml, which has no '
            "page: leave room out; the plan can still show the TV there"
        )
    elif room not in household.rooms:
        known = ", ".join(f'"{item}"' for item in household.rooms) or "none"
        errors.append(
            f'field "room": "{room}" is not a room of heating.yaml; its rooms are: {known}'
        )
    else:
        return room
    return None


def parse(
    data: object,
    used: Mapping[str, str] | None = None,
    household: Household | None = None,
    noted: Collection[str] = (),
    lamps: Collection[str] | None = None,
) -> Tv:
    """Validate a parsed ``tv.yaml`` against the texts of ``heating.yaml``
    (``cameras.used_entities``) and, for ``welcome``, its ``presence``. ``noted`` is what
    ``heating.yaml`` names only in ``leaving_note.also``, where the TV itself (``tv``) may stand.
    ``lamps`` are the ids of the lamps of ``lamps.yaml``, for ``film_lamp``. Raises ``TvError``
    with every problem found."""
    if data is None:
        raise TvError(['the file is empty; it needs at least "version: 1", "name" and "tv"'])
    if not isinstance(data, Mapping):
        raise TvError([f"the file must be a mapping of keys to values, but is {data!r}"])
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, int):
        raise TvError([f'field "version": must be a whole number, but is {version!r}'])
    if version != CURRENT_VERSION:
        raise TvError(
            [
                f'field "version": version {version} is not supported; this release reads '
                f"version {CURRENT_VERSION}"
            ]
        )
    errors: list[str] = []
    for key in data:
        if key not in TOP_KEYS:
            errors.append(
                f"{_key_name('', key)}; the known fields are: {', '.join(sorted(TOP_KEYS))}"
            )
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append(f'field "name": must be a non-empty text, but is {_describe(name)}')
    seen: dict[str, str] = {}
    for field, domain in ENTITY_FIELDS:
        value = data.get(field)
        if value is None and field not in REQUIRED:
            continue
        where = f'field "{field}"'
        if not isinstance(value, str) or not lamp_file.ENTITY_ID.fullmatch(value):
            errors.append(
                f"{where}: must be an entity ID of the domain {domain}, but is {_describe(value)}"
            )
            continue
        if value.split(".", 1)[0] != domain:
            errors.append(f'{where}: must be an entity of the domain {domain}, but is "{value}"')
        elif value.split(".", 1)[1].startswith("cave_"):
            errors.append(f'{where}: "{value}" is an entity of the system itself, not the TV\'s')
        elif used and value in used and not (field == "tv" and value in noted):
            errors.append(f'{where}: "{value}" is named in {used[value]}: the TV decides nothing')
        elif value in seen:
            errors.append(f'{where}: "{value}" is already named in "{seen[value]}"')
        seen.setdefault(value, field)
    receiver = data.get("receiver", False)
    if not isinstance(receiver, bool):
        errors.append('field "receiver": must be true or false')
        receiver = False
    leaving = data.get("off_when_leaving", False)
    if not isinstance(leaving, bool):
        errors.append('field "off_when_leaving": must be true or false')
    welcome = _welcome(data, receiver, household, errors)
    film_lamp = _film_lamp(data, lamps, errors)
    room = _room(data, household or Household(), errors)
    if errors:
        raise TvError(errors)
    return Tv(
        name=str(name).strip(),
        tv=str(data["tv"]),
        cast=data.get("cast"),
        notify=data.get("notify"),
        receiver=receiver,
        welcome=welcome,
        film_lamp=film_lamp,
        off_when_leaving=bool(leaving),
        version=version,
        room=room,
    )


def _without_also(heating: object) -> object:
    """``heating`` without the entries of ``leaving_note.also`` (concept section 5.18)."""
    note = heating.get("leaving_note") if isinstance(heating, Mapping) else None
    if not isinstance(heating, Mapping) or not isinstance(note, Mapping):
        return heating
    return {**heating, "leaving_note": {key: note[key] for key in note if key != "also"}}


def _lamp_ids(path: Path) -> tuple[str, ...]:
    """The ids of the lamps of ``lamps.yaml``, which its own validator judges."""
    data = read_file(path)
    listed = data.get("lamps") if isinstance(data, Mapping) else None
    return tuple(
        lamp["id"]
        for lamp in (listed if isinstance(listed, list) else [])
        if isinstance(lamp, Mapping) and isinstance(lamp.get("id"), str)
    )


def load(path: Path, heating_file: Path, lamps_file: Path | None = None) -> Tv:
    """Read and validate a ``tv.yaml`` against the ``heating.yaml`` it is applied with and, for
    ``film_lamp``, the ``lamps.yaml`` (``None``: the home has none)."""
    heating = read_file(heating_file)
    used = camera_file.used_entities({"heating.yaml": heating})
    elsewhere = camera_file.used_entities({"heating.yaml": _without_also(heating)})
    data = read_file(path)
    lamps = None if lamps_file is None else _lamp_ids(lamps_file)
    try:
        return parse(data, used, household_of(heating), used.keys() - elsewhere.keys(), lamps)
    except TvError as err:
        raise TvError([f"{path}: {error}" for error in err.errors]) from None


# ---------------------------------------------------------------------------------------------
# Rules F1, F2, F14 and F15: the automations
# ---------------------------------------------------------------------------------------------


def _is_on(entity: str) -> dict[str, Any]:
    """Whether ``entity`` is ``on``; as a template, which logs nothing for a missing entity."""
    return {"condition": "template", "value_template": f"{{{{ is_state('{entity}', 'on') }}}}"}


def off_automation(tv: Tv) -> dict[str, Any]:
    """F1 and F2: a press of one of the three buttons switches a TV that is ``on`` off. Off and on
    are one key of the TV, so the second key needs proof that ``on`` is current: the run waits up
    to ``PROOF_SECONDS`` for the TV to report ``on`` anew and stay so for ``CHECK_SECONDS``, then
    calls once more only if the state is ``on``; never a third time, and ``CHECK_SECONDS`` of rest
    follow. A silent connection is closed by the integration's library after 16 seconds, so an
    ``on`` that lasts longer is a live one. A press during the run does nothing.
    ``button.pressed`` never fires for a restored state."""
    off = {
        "action": "media_player.turn_off",
        "target": {"entity_id": tv.tv},
        "continue_on_error": True,
    }
    anew = {
        "wait_for_trigger": [
            {
                "trigger": "state",
                "entity_id": tv.tv,
                "to": "on",
                "for": {"seconds": CHECK_SECONDS},
            }
        ],
        "timeout": {"seconds": PROOF_SECONDS},
        "continue_on_timeout": True,
    }
    rest = {"delay": {"seconds": CHECK_SECONDS}}
    return {
        "id": OFF_ID,
        "alias": OFF_ALIAS,
        "description": (
            f'F1: "Switch off", "Everything off" and "Good night" switch the TV off. {MADE}'
        ),
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [{"trigger": "button.pressed", "target": {"entity_id": list(BUTTONS)}}],
        "actions": [_is_on(tv.tv), off, anew, _is_on(tv.tv), off, rest],
    }


def leaving_automation(household: Household) -> dict[str, Any]:
    """F17: when the home becomes away, a press of the off button, so that F1 stays the one way
    to switch off: it alone sends the key, only to a TV that is ``on``, and guards the second.
    The moments are those of the lamps (B3), made by their own function: a change from
    ``unavailable`` or ``unknown`` and a first state at a start are none of them."""
    heating = lamp_file.Heating(
        rooms={}, presence=bool(household.presence), holiday=household.holiday
    )
    return {
        "id": LEAVING_ID,
        "alias": LEAVING_ALIAS,
        "description": f"F17: the TV goes off when the home becomes away. {MADE}",
        # A second change to away while the first is still pressing adds nothing.
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": lamp_file.becomes_away_triggers(heating),
        "actions": [{"action": "input_button.press", "target": {"entity_id": OFF_BUTTON}}],
    }


def on_automation(tv: Tv) -> dict[str, Any]:
    """F16: a person's press of "Switch on" switches a TV that is exactly ``off`` on. On and off
    are one key of the TV, so it is sent once, and for ``ON_WAIT_SECONDS`` after it the run goes
    on, during which a press does nothing: longer than the 16 seconds after which the
    integration's library closes a silent connection. It stands back while the music's run may
    still send its key, and waits for a run of F1 to end, whose second key would undo it; a press
    of an off button meanwhile wins. ``unavailable`` and ``unknown`` get nothing."""
    off = f"is_state('{tv.tv}', 'off')"
    mine = f"state_attr('{ON_AUTOMATION}', 'last_triggered')"
    again = f"as_timestamp(now()) - as_timestamp({mine}, 0) > {ON_WAIT_SECONDS}"
    conditions = [_template("The TV is off", off), _template("Not just pressed", again)]
    if tv.welcome is not None:
        last = f"state_attr('{WELCOME_AUTOMATION}', 'last_triggered')"
        conditions.append(
            _template(
                "The music has not just sent the key",
                f"as_timestamp(now()) - as_timestamp({last}, 0) > {ON_WAIT_SECONDS}",
            )
        )
    idle = f"state_attr('{OFF_AUTOMATION}', 'current') | int(0) == 0"
    return {
        "id": ON_ID,
        "alias": ON_ALIAS,
        "trace": {"stored_traces": 0},
        "description": f'F16: "Switch on" in the TV\'s room and on the floor plan. {MADE}',
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [{"trigger": "button.pressed", "target": {"entity_id": [ON_BUTTON]}}],
        "conditions": conditions,
        "actions": [
            {"variables": {"began": "{{ as_timestamp(now()) }}"}},
            _wait(idle, OFF_WAIT_SECONDS, go_on=False),
            _template("Still off, and no off since", f"{off} and not ({_pressed_since_began()})"),
            {
                "action": "media_player.turn_on",
                "target": {"entity_id": tv.tv},
                "continue_on_error": True,
            },
            {"delay": {"seconds": ON_WAIT_SECONDS}},
        ],
    }


def _cleaned(value: str, limit: int) -> str:
    """A template that gives ``value`` with its white space folded, without ``<``, ``>`` and
    ``&`` (the TV's app reads HTML), and cut at ``limit`` characters, after a whole word and with
    "…" (F14)."""
    return (
        f"{{%- set t = ({value} | string).replace('<', '').replace('>', '')"
        ".replace('&', '').split() | join(' ') -%}\n"
        f"{{%- if t | length > {limit} -%}}\n"
        f"{{%- set head = t[:{limit}] -%}}\n"
        "{%- if ' ' in head %}{% set head = head.rsplit(' ', 1)[0] %}\n"
        f"{{%- else %}}{{% set head = head[:{limit - 1}] %}}{{% endif -%}}\n"
        "{{ head }}…\n"
        "{%- else %}{{ t }}{% endif -%}"
    )


def _send(tv: Tv, title: str, message: str) -> dict[str, Any]:
    """One call of ``nfandroidtv.send_message`` as rule F14 has it: top right, 20 seconds, teal,
    not interactive. A failure ends here: nothing is tried again."""
    return {
        "action": "nfandroidtv.send_message",
        "target": {"entity_id": tv.notify},
        "data": {
            "title": title,
            "message": message,
            "position": "top-right",
            "duration": {"seconds": SHOWN_SECONDS},
            "background_color": "teal",
        },
        "continue_on_error": True,
    }


def _shows(tv: Tv) -> str:
    """The TV is ``on`` and its ``notify`` entity there and not ``unavailable``."""
    return (
        f"is_state('{tv.tv}', 'on') and states['{tv.notify}'] is not none "
        f"and not is_state('{tv.notify}', 'unavailable')"
    )


def message_automation(tv: Tv) -> dict[str, Any]:
    """F14: a message of ``script.cave_notify`` with ``tv: true`` is shown while the TV is on,
    checked just before it is sent; otherwise it is dropped. Its own automation, so that nothing
    of the TV reaches the script, its caller or the phones."""
    return {
        "id": MESSAGE_ID,
        "alias": "Cave: TV shows a message",
        "description": f"F14: a message of the system is shown on the TV while it is on. {MADE}",
        "mode": "queued",
        "max_exceeded": "silent",
        "triggers": [{"trigger": "event", "event_type": EVENT, "event_data": {"tv": True}}],
        "actions": [
            {
                "alias": "Only while the TV is on",
                "condition": "template",
                "value_template": f"{{{{ {_shows(tv)} }}}}",
            },
            _send(
                tv,
                _cleaned("trigger.event.data.title", TITLE_LIMIT),
                _cleaned("trigger.event.data.message", TEXT_LIMIT),
            ),
        ],
    }


def _literal(text: str) -> str:
    """``text`` as a Jinja string literal."""
    return json.dumps(text, ensure_ascii=False)


def _said(key: str, **values: str) -> str:
    """The sentence of ``key`` as a Jinja expression in the language ``de``; each value is an
    expression."""

    def sentence(language: str) -> str:
        pieces: list[str] = []
        rest = TEXTS[key][language]
        while "%(" in rest:
            before, _, after = rest.partition("%(")
            name, _, rest = after.partition(")s")
            pieces += [_literal(before)] if before else []
            pieces.append(values[name])
        pieces += [_literal(rest)] if rest else []
        return " ~ ".join(pieces)

    return f"({sentence('de')} if de else {sentence('en')})"


def _current_template() -> str:
    """Today's parcels as the helper holds them: per parcel the carrier and its window."""
    carriers = ", ".join(f"'{carrier}'" for carrier in CARRIERS)
    return (
        "{%- set ns = namespace(found=[]) -%}\n"
        f"{{%- for p in state_attr('{PARCELS}', 'parcels') or [] -%}}\n"
        f"{{%- if p.carrier in [{carriers}] and not p.overdue\n"
        "       and p.status in ['announced', 'out_for_delivery']\n"
        "       and (p.day_latest or p.day) == today -%}\n"
        "{%- set start = p['from'] | string if p['from'] else '' -%}\n"
        "{%- set end = p.until | string if p.until else '' -%}\n"
        "{%- set start = start if start | regex_match('[0-2][0-9]:[0-5][0-9]$') else '' -%}\n"
        "{%- set end = end if end | regex_match('[0-2][0-9]:[0-5][0-9]$') else '' -%}\n"
        "{%- set window = ' ' ~ start ~ '-' ~ end if start or end else '' -%}\n"
        "{%- set ns.found = ns.found + [p.carrier ~ window] -%}\n"
        "{%- endif -%}\n"
        "{%- endfor -%}\n"
        f"{{{{ ns.found[:{MOST_PARCELS}] }}}}"
    )


_SHOWN_TEMPLATE: Final = (
    f"{{%- set parts = states('{PARCELS_SHOWN}').split('|') -%}}\n"
    "{{ parts[1:] if parts[0] == today else [] }}"
)
# Whether today's list has an entry that the helper lacks, counting equal ones.
_NEW_TEMPLATE: Final = (
    "{%- set ns = namespace(new=false) -%}\n"
    "{%- for e in current if current.count(e) > shown.count(e) -%}\n"
    "{%- set ns.new = true -%}\n"
    "{%- endfor -%}\n"
    "{{ ns.new }}"
)
# The helper's entries that are still there.
_KEPT_TEMPLATE: Final = (
    "{%- set ns = namespace(kept=[]) -%}\n"
    "{%- for e in shown if ns.kept.count(e) < current.count(e) -%}\n"
    "{%- set ns.kept = ns.kept + [e] -%}\n"
    "{%- endfor -%}\n"
    "{{ ns.kept }}"
)


def _parcels_message() -> str:
    """ "2 parcels today: DHL · Hermes 14:00-16:00" in the message language."""
    names = ", ".join(f"'{key}': '{name}'" for key, name in CARRIERS.items())
    return (
        f"{{%- set de = is_state('{MESSAGE_LANGUAGE}', 'Deutsch') -%}}\n"
        f"{{%- set names = {{{names}}} -%}}\n"
        "{%- set ns = namespace(said=[]) -%}\n"
        "{%- for e in current -%}\n"
        "{%- set carrier, _, window = e.partition(' ') -%}\n"
        "{%- set start, _, end = window.partition('-') -%}\n"
        "{%- set text = names[carrier] -%}\n"
        "{%- if start and end %}{% set text = text ~ ' ' ~ start ~ '\u2013' ~ end %}\n"
        f"{{%- elif end %}}{{% set text = text ~ ' ' ~ {_said('by', time='end')} %}}\n"
        f"{{%- elif start %}}{{% set text = text ~ ' ' ~ {_said('from', time='start')} %}}\n"
        "{%- endif -%}\n"
        "{%- set ns.said = ns.said + [text] -%}\n"
        "{%- endfor -%}\n"
        "{%- set count = current | count -%}\n"
        "{%- set listed = ns.said | join(' · ') -%}\n"
        f"{{{{ {_said('one', count='count', list='listed')} if count == 1\n"
        f"   else {_said('many', count='count', list='listed')} }}}}"
    )


def _keep(value: str) -> dict[str, Any]:
    return {
        "action": "input_text.set_value",
        "target": {"entity_id": PARCELS_SHOWN},
        "data": {"value": value},
    }


def parcels_automation(tv: Tv) -> dict[str, Any]:
    """F15: today's parcels, once. The helper holds the date and, per parcel shown, carrier and
    window, never the text; it is written before the message is sent, so a failed call is not
    repeated. Without ``sensor.cave_parcels`` (no ``parcels.yaml``) nothing happens."""
    stored = "{{{{ ([today] + {}) | join('|') }}}}"
    title = f"{{{{ {_literal(TEXTS['title']['de'])} if is_state('{MESSAGE_LANGUAGE}', 'Deutsch') "
    title += f"else {_literal(TEXTS['title']['en'])} }}}}"
    send = (
        "{{ new and " + _shows(tv) + "\n"
        f"  and (now() - states['{tv.tv}'].last_changed).total_seconds() > {ON_SECONDS - 1}\n"
        f"  and {QUIET_END} <= now().hour < {QUIET_START} }}}}"
    )
    return {
        "id": PARCELS_ID,
        # Fixed, without the TV's name: the recorder leaves this entity out by its ID, since every
        # start of the TV runs it. No trace is kept either.
        "alias": "Cave: TV shows today's parcels",
        "trace": {"stored_traces": 0},
        "description": f"F15: the parcels expected today are shown once on the TV. {MADE}",
        "mode": "queued",
        "max_exceeded": "silent",
        "triggers": [
            {
                "trigger": "state",
                "id": "tv_on",
                "entity_id": tv.tv,
                "to": "on",
                "for": {"seconds": ON_SECONDS},
            },
            {"trigger": "state", "id": "parcels", "entity_id": PARCELS},
            {"trigger": "time", "id": "morning", "at": f"{QUIET_END:02d}:00:00"},
            {
                "trigger": "state",
                "id": "notify_back",
                "entity_id": tv.notify,
                "from": "unavailable",
            },
        ],
        "actions": [
            {
                "alias": "The parcels are known: the mailbox is read",
                "condition": "template",
                "value_template": f"{{{{ is_state_attr('{PARCELS}', 'mailbox', 'ok') }}}}",
            },
            {"variables": {"today": "{{ now().date().isoformat() }}"}},
            {"variables": {"current": _current_template(), "shown": _SHOWN_TEMPLATE}},
            {"variables": {"new": _NEW_TEMPLATE, "kept": _KEPT_TEMPLATE}},
            {
                "if": [{"condition": "template", "value_template": send}],
                "then": [_keep(stored.format("current")), _send(tv, title, _parcels_message())],
                "else": [
                    {
                        "alias": "What is gone is taken out, without a message",
                        "if": [{"condition": "template", "value_template": "{{ kept != shown }}"}],
                        "then": [_keep(stored.format("kept"))],
                    }
                ],
            },
        ],
    }


# ---------------------------------------------------------------------------------------------
# Rules F8 to F11: the music when somebody comes home
# ---------------------------------------------------------------------------------------------


def _template(alias: str, expression: str) -> dict[str, Any]:
    return {
        "alias": alias,
        "condition": "template",
        "value_template": f"{{{{ {expression} }}}}",
    }


def _says_home(entity: str) -> str:
    """One entity of ``presence`` says home, read as the heating reads it (section 5.4)."""
    domain = entity.split(".", 1)[0]
    if domain == "zone":
        return f"states('{entity}') | float(0) > 0"
    state = "home" if domain in ("person", "device_tracker") else "on"
    return f"is_state('{entity}', '{state}')"


def _lamp_condition(lamp: str, looked: bool) -> dict[str, Any]:
    """A lamp that has been on for long says somebody was there. In a holiday's warm-up, a lamp
    with ``lived_in`` says nothing: the look (B17) may have left it on. The arrival itself ends
    that holiday (H5), and the sensor may say so before this is read, so a holiday that changed
    within ``ENDED_SECONDS`` counts like the warm-up."""
    long = (
        f"is_state('{lamp}', 'on') and as_timestamp(now()) - "
        f"as_timestamp(states['{lamp}'].last_changed) > {LAMP_SECONDS}"
    )
    warmup = ""
    if looked:
        holiday = lamp_file.HOLIDAY
        warmup = (
            f"is_state('{holiday}', 'warmup') or (states['{holiday}'] is not none and "
            f"as_timestamp(now()) - as_timestamp(states['{holiday}'].last_changed) "
            f"< {ENDED_SECONDS}) or "
        )
    return _template("No lamp has been on for long", f"{warmup}not ({long})")


def _welcome_conditions(
    tv: Tv,
    welcome: Welcome,
    household: Household,
    lamps: Sequence[str],
    looked: Sequence[str],
) -> list[dict[str, Any]]:
    """F8 and F9, as the automation's own conditions: an arrival that starts nothing leaves no
    event and is not the day's one. An entity that is unavailable, unknown or missing starts
    nothing, but a button never pressed is ``unknown``, and a lamp counts only while ``on``."""
    heating = lamp_file.Heating(rooms={}, presence=True, holiday=household.holiday)
    pressed = "states['{0}'] is not none and (states('{0}') == 'unknown' or {1})"
    since = "as_timestamp(states('{0}'), none) is not none and as_timestamp(states('{0}'), 0) "
    quiet = [
        pressed.format(b, since.format(b) + f"<= as_timestamp(now()) - {QUIET_SECONDS}")
        for b in BUTTONS
    ]
    readable = "states('{0}') not in ['unknown', 'unavailable']"
    listed = household.presence
    found = [
        _template("Music when coming home is on", f"is_state('{WELCOME_SWITCH}', 'on')"),
        {
            "alias": f"Between {welcome.start} and {welcome.until}",
            "condition": "time",
            "after": f"{welcome.start}:00",
            "before": f"{welcome.until}:00",
        },
        _template("The TV is off", f"is_state('{tv.tv}', 'off')"),
        *lamp_file.someone_home_conditions(heating),
        _template(
            "Somebody is seen",
            " and ".join(readable.format(e) for e in listed)
            + " and ("
            + " or ".join(_says_home(e) for e in listed)
            + ")",
        ),
        _template(
            "The home was empty for an hour",
            "(trigger.to_state.last_changed - trigger.from_state.last_changed).total_seconds() "
            f">= {EMPTY_SECONDS}",
        ),
        *(_lamp_condition(lamp, household.holiday and lamp in looked) for lamp in lamps),
        *(
            _template("No guest mode", f"is_state('{switch}', 'off')")
            for switch in household.guest_switches
        ),
        _template(
            '"Good night" was not pressed since noon',
            pressed.format(
                lamp_file.GOOD_NIGHT_BUTTON,
                since.format(lamp_file.GOOD_NIGHT_BUTTON) + "< as_timestamp(today_at('12:00'))",
            ),
        ),
        _template("No off button in the last minute", " and ".join(f"({q})" for q in quiet)),
        _template(
            "Not run today",
            "this is none or this.attributes.get('last_triggered') is none or "
            "as_local(this.attributes.last_triggered).date() < now().date()",
        ),
    ]
    return found


def _pressed_since_began() -> str:
    """One of F1's buttons was pressed since the run began."""
    return " or ".join(f"as_timestamp(states('{b}'), 0) >= began" for b in BUTTONS)


def _press_off_and_stop(why: str) -> list[dict[str, Any]]:
    return [{"action": "input_button.press", "target": {"entity_id": OFF_BUTTON}}, {"stop": why}]


def _wait(template: str, seconds: int, *, go_on: bool) -> dict[str, Any]:
    return {
        "wait_template": f"{{{{ {template} }}}}",
        "timeout": {"seconds": seconds},
        "continue_on_timeout": go_on,
    }


def _gone(tv: Tv) -> list[dict[str, Any]]:
    """The TV is switched off, or away for a minute: whatever plays later is somebody's."""
    return [
        {"trigger": "state", "id": "gone", "entity_id": tv.tv, "to": "off"},
        {
            "trigger": "state",
            "id": "gone",
            "entity_id": tv.tv,
            "to": "unavailable",
            "for": {"seconds": TITLE_AFTER_SECONDS},
        },
    ]


def _link(welcome: Welcome) -> str:
    """The link of the music. With a playlist, each run draws one of ``starts`` at random; the
    run before is not known without a new store. The ids hold only ``A-Za-z0-9_-`` (the
    validator), so none of them can end its string or add a parameter."""
    if welcome.playlist is None:
        return f"vnd.youtube://{welcome.video}"
    choice = ", ".join(f"'{video}'" for video in welcome.starts)
    return (
        "vnd.youtube://www.youtube.com/watch?v="
        f"{{{{ [{choice}] | random }}}}&list={welcome.playlist}"
    )


def _left_youtube(tv: Tv) -> dict[str, Any]:
    """Another app comes in front. A template trigger fires on the change to true only, so the
    app the TV woke in does not count before YouTube has been there."""
    app = f"state_attr('{tv.tv}', 'app_id')"
    return {
        "trigger": "template",
        "id": "left",
        "value_template": f"{{{{ {app} is not none and {app} != '{YOUTUBE_APP}' }}}}",
    }


def welcome_automation(
    tv: Tv,
    welcome: Welcome,
    household: Household,
    lamps: Sequence[str],
    looked: Sequence[str] = (),
) -> dict[str, Any]:
    """F8 to F11. ``lamps`` are the lamps that B3 switches off, ``looked`` those with
    ``lived_in``.

    F10: the key that switches on is sent once and never again. The volume, with ``volume``, is
    set as soon as the TV is ``on`` and ``cast`` answers, since the TV goes on by itself with
    what it played last. The link follows once the TV has been ``on`` for ``HAND_SECONDS``
    without a break; anything else is somebody's hand. So is another app in front than the one
    that stood ``APP_AFTER_SECONDS`` after ``on``: the library names the app in a message of its
    own, after ``on``, so an empty or missing app before counts for nothing.

    F11: after the link the run waits for the home to become away or for ``minutes``. The
    music's title is the first one after the link that differs from the one before it, or the
    one that stands ``NAMED_SECONDS`` after the link; it has to stand again
    ``TITLE_AFTER_SECONDS`` after the link, or the run ends. The off button is pressed only
    while that title plays. A playlist changes its title with every song, so no time ends it,
    and the home becoming away does only if YouTube has stayed in front since the link.

    No action reads ``trigger``, so that "Run actions" works; no action holds the video but the
    link; no trace is kept."""
    cast_entity = str(tv.cast)
    on = f"is_state('{tv.tv}', 'on')"
    app = f"state_attr('{tv.tv}', 'app_id')"
    broken = f"not ({on} and as_timestamp(states['{tv.tv}'].last_changed) == on_since)"
    # Before the baseline is read, ``app`` is empty.
    hand = f"{broken} or (app != '' and {app} != app)"
    pressed = _pressed_since_began()
    plays = f"{on} and {app} == '{YOUTUBE_APP}' and states('{cast_entity}') in {PLAYING}"
    title = f"('T:' ~ (state_attr('{cast_entity}', 'media_title') or '') | string | trim)"
    answers = f"states('{cast_entity}') not in ['unavailable', 'unknown']"
    since_on = "as_timestamp(now()) - on_since"
    to_baseline = f"{{{{ [{APP_AFTER_SECONDS} - ({since_on}), 0] | max }}}}"
    baseline: list[dict[str, Any]] = [
        {
            "wait_template": f"{{{{ {broken} or ({pressed}) }}}}",
            "timeout": {"seconds": to_baseline},
            "continue_on_timeout": True,
        },
        {"variables": {"app": f"{{{{ {app} or '' }}}}"}},
    ]
    actions: list[dict[str, Any]] = [
        {"variables": {"began": "{{ as_timestamp(now()) }}"}},
        {"action": "media_player.turn_on", "target": {"entity_id": tv.tv}},
        _wait(on, ON_WAIT_SECONDS, go_on=False),
        {
            "alias": "Off wins: pressed before the TV was on",
            "if": [_template("Pressed", pressed)],
            "then": _press_off_and_stop("Off was pressed"),
        },
        {
            "variables": {
                "on_since": f"{{{{ as_timestamp(states['{tv.tv}'].last_changed) }}}}",
                "app": "",
            }
        },
    ]
    level = ""
    if welcome.volume is None:
        actions += baseline
    else:
        level = (
            f"{answers} and state_attr('{tv.tv}', 'volume_level') is not none and "
            f"(state_attr('{tv.tv}', 'volume_level') * 100) | round(3) "
            f"<= {welcome.volume + LEVEL_TOLERANCE}"
        )
        ours = f"{answers} and not (({pressed}) or {hand})"
        set_volume = {
            "action": "media_player.volume_set",
            "target": {"entity_id": cast_entity},
            "data": {"volume_level": welcome.volume / 100},
            "continue_on_error": True,
        }
        # At once if ``cast`` answers, so that what goes on by itself is quiet; else after the
        # baseline, when ``cast`` has had longer.
        actions += [
            {
                "wait_template": f"{{{{ {answers} or ({pressed}) or {broken} }}}}",
                "timeout": {"seconds": to_baseline},
                "continue_on_timeout": True,
            },
            {"variables": {"early": f"{{{{ {ours} }}}}"}},
            {"if": [_template("Ours", "early")], "then": [set_volume]},
            *baseline,
            {
                "if": [_template("Not set yet", "not early")],
                "then": [
                    _wait(f"{answers} or ({pressed}) or {hand}", LEVEL_WAIT_SECONDS, go_on=True),
                    {"if": [_template("Ours", ours)], "then": [set_volume]},
                ],
            },
            {
                "if": [_template("Ours", ours)],
                "then": [
                    _wait(f"({level}) or ({pressed}) or {hand}", LEVEL_WAIT_SECONDS, go_on=True)
                ],
            },
        ]
    actions += [
        {
            "alias": "Somebody's hand shows within this time",
            "wait_for_trigger": [
                {"trigger": "template", "value_template": f"{{{{ {hand} or ({pressed}) }}}}"}
            ],
            "timeout": {"seconds": f"{{{{ [{HAND_SECONDS} - ({since_on}), 0] | max }}}}"},
            "continue_on_timeout": True,
        },
        _template("No hand on the TV", f"not ({hand})"),
    ]
    if welcome.volume is not None:
        actions.append(
            {
                "alias": "Without the level nothing plays",
                "if": [_template("Not taken", f"not ({level})")],
                "then": _press_off_and_stop("The volume was not set"),
            }
        )
    listed = welcome.playlist is not None
    actions.append(
        _template(
            "Still wanted",
            f"{on} and is_state('{WELCOME_SWITCH}', 'on') and not ({pressed})",
        )
    )
    if not listed:
        actions.append({"variables": {"before": f"{{{{ {title} }}}}"}})
    actions.append(
        {
            "action": "media_player.play_media",
            "target": {"entity_id": tv.tv},
            "data": {
                "media_content_id": _link(welcome),
                "media_content_type": "url",
            },
        }
    )
    heating = lamp_file.Heating(rooms={}, presence=True, holiday=household.holiday)
    away = [
        f"is_state('{lamp_file.OCCUPIED}', 'off')",
        f"is_state('{lamp_file.HOME_MODE}', 'away')",
    ]
    if household.holiday:
        away.append(f"is_state('{lamp_file.HOLIDAY}', 'holiday')")
    is_away = " or ".join(away)
    watched = [*_gone(tv), *([_left_youtube(tv)] if listed else [])]
    # For a playlist no time ends the music: after a day the run only stops waiting.
    rest = PLAYLIST_WATCH_SECONDS if listed else welcome.minutes * 60 - TITLE_AFTER_SECONDS
    if listed:
        actions += [
            {
                "wait_for_trigger": watched,
                "timeout": {"seconds": TITLE_AFTER_SECONDS},
                "continue_on_timeout": True,
            },
            _template("The TV stayed", "wait.trigger is none"),
            _template("YouTube is in front", plays),
        ]
    else:
        # Without a title from before the link, the first one may be the old video's.
        another = f"before | length > 2 and {title} != before"
        named = {
            "trigger": "template",
            "id": "named",
            "value_template": f"{{{{ {plays} and {title} | length > 2 and {another} }}}}",
        }
        since_link = "as_timestamp(now()) - linked"
        actions += [
            {"variables": {"linked": "{{ as_timestamp(now()) }}"}},
            {
                "alias": "Another title than before the link shows",
                "wait_for_trigger": [named, *watched],
                "timeout": {"seconds": NAMED_SECONDS},
                "continue_on_timeout": True,
            },
            _template("The TV stayed", "wait.trigger is none or wait.trigger.id == 'named'"),
            {"variables": {"title": f"{{{{ {title} if {plays} else '' }}}}"}},
            _template("The title of the music is known", "title | length > 2"),
            {
                "wait_for_trigger": watched,
                "timeout": {
                    "seconds": f"{{{{ [{TITLE_AFTER_SECONDS} - ({since_link}), 0] | max }}}}"
                },
                "continue_on_timeout": True,
            },
            _template("The TV stayed", "wait.trigger is none"),
            _template("Nobody has chosen something else", f"{plays} and {title} == title"),
        ]
    until = "" if listed else f", or {welcome.minutes} minutes are over"
    actions += [
        {
            "alias": f"Until the home is away{until}",
            "wait_for_trigger": [*lamp_file.becomes_away_triggers(heating), *watched],
            "timeout": {"seconds": f"{{{{ 0 if {is_away} else {rest} }}}}"},
            "continue_on_timeout": True,
        },
        _template(
            "The TV stayed, in YouTube",
            "wait.trigger is none or wait.trigger.id not in ['gone', 'left']",
        ),
    ]
    if listed:
        actions += [
            _template("Everybody has left", is_away),
            _template("Music still plays", plays),
        ]
    else:
        actions.append(_template("The music is still what plays", f"{plays} and {title} == title"))
    actions.append({"action": "input_button.press", "target": {"entity_id": OFF_BUTTON}})
    return {
        "id": WELCOME_ID,
        "alias": WELCOME_ALIAS,
        "trace": {"stored_traces": 0},
        "description": f"F8 to F11: music on the TV when somebody comes home. {MADE}",
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [
            {"trigger": "state", "entity_id": lamp_file.OCCUPIED, "from": "off", "to": "on"}
        ],
        "conditions": [
            *_welcome_conditions(tv, welcome, household, lamps, looked),
            *(
                [
                    _template(
                        '"Switch on" is not at work',
                        f"state_attr('{ON_AUTOMATION}', 'current') | int(0) == 0",
                    )
                ]
                if tv.switchable
                else []
            ),
        ],
        "actions": actions,
    }


def _cast_in(cast_entity: str, *states: str) -> str:
    listed = ", ".join(f"'{state}'" for state in states)
    return f"states('{cast_entity}') in [{listed}]"


def film_automation(
    tv: Tv, film: FilmLamp, lamp: lamp_file.Lamp, heating: lamp_file.Heating
) -> dict[str, Any]:
    """F13: a lamp goes off when a film starts, and on again at a pause or the end.

    A film starts when ``cast`` leaves a stopped state for ``playing``, also over ``buffering``;
    ``buffering`` between two ``playing`` is no new start, so a lamp that was switched by hand
    stays. The run waits for ``playing``, switches the lamp off, confirms that the plug reports
    it, and waits for the first of the table's events. Only ``stopped`` and ``tv_off`` (and a
    film that had stopped before the wait began) may switch the lamp on again, and only after
    the lamp is still ``off``, neither off button was pressed, the ``off_at`` of ``dusk`` has not
    passed and somebody is home (B9). The lamp's one actions are ``turn_off`` and ``turn_on``;
    nothing of the TV is switched. No trace is kept: it would hold what is watched (F5)."""
    cast_entity = str(tv.cast)
    entity = lamp.entity
    stopped_states = ("paused", "idle", "off")
    lost_states = ("unavailable", "unknown")
    tv_on = f"is_state('{tv.tv}', 'on')"
    tv_off = f"is_state('{tv.tv}', 'off')"
    stopped = f"({tv_off} or {_cast_in(cast_entity, *stopped_states)})"
    lost = (
        f"({_cast_in(cast_entity, *lost_states)} or "
        f"states('{tv.tv}') in ['unavailable', 'unknown'])"
    )
    playing = f"is_state('{cast_entity}', 'playing')"
    apps = ", ".join(_literal(app) for app in film.apps)
    buttons = (lamp_file.EVERYTHING_OFF_BUTTON, lamp_file.GOOD_NIGHT_BUTTON)
    pressed = " or ".join(f"as_timestamp(states('{b}'), 0) >= began" for b in buttons)
    lamp_on = f"is_state('{entity}', 'on')"
    off_call = {"action": f"{lamp.domain}.turn_off", "target": {"entity_id": entity}}
    film_conditions = [
        _template("A film plays", f"{playing} and {tv_on}"),
        _template("In one of the apps", f"state_attr('{cast_entity}', 'app_name') in [{apps}]"),
        _template("The lamp is on", lamp_on),
        _template("Not switched off meanwhile", f"not ({pressed})"),
    ]
    if tv.welcome is not None:
        last = f"state_attr('{WELCOME_AUTOMATION}', 'last_triggered')"
        film_conditions.append(
            _template(
                "Not the music of coming home",
                f"as_timestamp(now()) - as_timestamp({last}, 0) > {MUSIC_SECONDS}",
            )
        )
    ends: list[dict[str, Any]] = [
        {
            "trigger": "state",
            "id": "stopped",
            "entity_id": cast_entity,
            "to": list(stopped_states),
            "for": {"seconds": FILM_STOPPED_SECONDS},
        },
        {"trigger": "state", "id": "tv_off", "entity_id": tv.tv, "to": "off"},
        {
            "trigger": "state",
            "id": "lost",
            "entity_id": cast_entity,
            "to": list(lost_states),
            "for": {"seconds": FILM_STOPPED_SECONDS},
        },
        {
            "trigger": "state",
            "id": "lost",
            "entity_id": tv.tv,
            "to": list(lost_states),
            "for": {"seconds": FILM_STOPPED_SECONDS},
        },
        {"trigger": "state", "id": "lamp", "entity_id": entity, "from": "off", "to": None},
        {"trigger": "button.pressed", "id": "button", "target": {"entity_id": list(buttons)}},
        *lamp_file.becomes_away_triggers(heating),
    ]
    back = [
        _template("The lamp was left off", f"is_state('{entity}', 'off')"),
        _template("Neither off button was pressed", f"not ({pressed})"),
    ]
    if lamp.dusk is not None:
        ends.append({"trigger": "time", "id": "off_at", "at": f"{lamp.dusk.off_at}:00"})
        back.append(
            _template(
                "The off time has not passed",
                f"(as_timestamp(today_at('{lamp.dusk.off_at}')) - "
                f"(86400 if as_timestamp(today_at('{lamp.dusk.off_at}')) > as_timestamp(now()) "
                "else 0)) < began",
            )
        )
    return {
        "id": FILM_ID,
        "alias": FILM_ALIAS,
        "trace": {"stored_traces": 0},
        "description": f"F13: a lamp follows a film on the TV. {MADE}",
        "mode": "single",
        "max_exceeded": "silent",
        "triggers": [
            {
                "trigger": "state",
                "entity_id": cast_entity,
                "from": list(stopped_states),
                "to": ["playing", "buffering"],
            }
        ],
        "conditions": [_template("The TV and the lamp are on", f"{tv_on} and {lamp_on}")],
        "actions": [
            {"variables": {"began": "{{ as_timestamp(now()) }}"}},
            _wait(playing, FILM_PLAY_SECONDS, go_on=False),
            *film_conditions,
            {**off_call, "continue_on_error": True},
            _wait(f"is_state('{entity}', 'off')", lamp_file.REPORT_SECONDS, go_on=False),
            {
                "alias": "Stopped already",
                "if": [_template("Stopped or lost", f"{stopped} or {lost}")],
                "then": [
                    _wait(f"not ({stopped} or {lost})", FILM_STOPPED_SECONDS, go_on=True),
                ],
            },
            {"variables": {"ended": f"{{{{ {stopped} }}}}"}},
            _template("Neither cast nor TV is lost", f"{tv_off} or not {lost}"),
            {
                "alias": "Until the film stops, or the lamp is somebody else's",
                "wait_for_trigger": ends,
                "timeout": {"seconds": f"{{{{ 0 if ended else {FILM_MOST_SECONDS} }}}}"},
                "continue_on_timeout": True,
            },
            _template(
                "The film stopped",
                "ended or (wait.trigger is not none and wait.trigger.id in ['stopped', 'tv_off'])",
            ),
            *back,
            *lamp_file.someone_home_conditions(heating),
            {"action": f"{lamp.domain}.turn_on", "target": {"entity_id": entity}},
        ],
    }


def automations(
    tv: Tv,
    household: Household | None = None,
    lamps: Sequence[str] = (),
    looked: Sequence[str] = (),
    lit: lamp_file.Lamps | None = None,
) -> list[dict[str, Any]]:
    """The off's automation, for a TV in a room or on the plan "Switch on"'s, with ``notify``
    the messages' and the parcels', and with ``welcome`` the music's, which needs the ``household``,
    the ``lamps`` that B3 switches off and of the lamps those with ``lived_in`` (``looked``), and
    with ``film_lamp`` its lamp's, of ``lit``, the applied ``lamps.yaml``, and with
    ``off_when_leaving``, which needs the ``household``, the one of F17; with stable ids."""
    found = [off_automation(tv)]
    if tv.switchable:
        found.append(on_automation(tv))
    if tv.notify is not None:
        found += [message_automation(tv), parcels_automation(tv)]
    if tv.welcome is not None:
        if household is None:
            raise TvError(['field "welcome": needs the heating.yaml it is applied with'])
        found.append(welcome_automation(tv, tv.welcome, household, lamps, looked))
    if tv.film_lamp is not None:
        known = {lamp.id: lamp for lamp in lit.lamps} if lit is not None else {}
        if lit is None or tv.film_lamp.lamp not in known:
            raise TvError(['field "film_lamp": needs the lamps.yaml with its lamp'])
        found.append(film_automation(tv, tv.film_lamp, known[tv.film_lamp.lamp], lit.heating))
    if tv.off_when_leaving:
        if household is None:
            raise TvError(['field "off_when_leaving": needs the heating.yaml it is applied with'])
        found.append(leaving_automation(household))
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
        prog="tv.py", description="Validate a tv.yaml against the heating.yaml it is applied with."
    )
    parser.add_argument("file", type=Path, help="the tv.yaml to validate")
    parser.add_argument(
        "--heating", type=Path, required=True, help="the heating.yaml it is applied with"
    )
    parser.add_argument("--lamps", type=Path, help="the lamps.yaml it is applied with, if any")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return EXIT_USAGE if stop.code else EXIT_VALID
    path: Path = args.file
    try:
        tv = load(path, args.heating, args.lamps)
    except TvError as err:
        count = len(err.errors)
        sys.stderr.write(f"{path} is not valid ({count} problem{'s' if count != 1 else ''}):\n")
        for error in err.errors:
            sys.stderr.write(f"{error.removeprefix(f'{path}: ')}\n")
        return EXIT_INVALID
    messages = "with" if tv.notify else "without"
    music = ", music when coming home" if tv.welcome else ""
    film = ", a lamp follows a film" if tv.film_lamp else ""
    leaving = ", off when everybody leaves" if tv.off_when_leaving else ""
    sys.stdout.write(
        f"{path} is valid: version {tv.version}, {messages} messages on the TV"
        f"{music}{film}{leaving}.\n"
    )
    return EXIT_VALID


if __name__ == "__main__":
    sys.exit(main())
