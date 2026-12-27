"""The homes that the guard of the dashboard's texts renders (work package 79): every golden
home, and the variants of which no golden file has a card. A package that adds a card adds its
input here. Invented names and entities.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

from tools.render_dashboard import (
    NEON,
    render_extras_file,
    render_file,
    render_month_file,
    render_plan_file,
    render_wall_file,
)

TOOLS = Path(__file__).parent
# Each file of a home, by the argument of the generator that takes it.
FILES = (
    "costs", "garage", "cooling", "lamps", "laundry", "plan", "parcels", "cameras", "bins", "dwd",
    "tv", "batteries", "household",
)  # fmt: skip
WALL_FILES = ("garage", "lamps", "laundry", "parcels", "cameras", "bins", "dwd", "tv", "household")
PLAN_FILES = ("garage", "lamps", "laundry", "plan", "cameras")

type Home = dict[str, Any]
"""The files of one home by name: ``heating`` and any of ``FILES``."""


def _files(folder: Path) -> Home:
    return {
        name: yaml.safe_load((folder / f"{name}.yaml").read_text(encoding="utf-8"))
        for name in ("heating", *FILES)
        if (folder / f"{name}.yaml").is_file()
    }


def _golden() -> dict[str, Home]:
    folders = [path for path in (TOOLS / "golden").iterdir() if (path / "heating.yaml").is_file()]
    more = (
        "golden_airing",
        "golden_appointments",
        "golden_batteries",
        "golden_bins",
        "golden_dry_air",
        "golden_hints",
        "golden_household",
        "golden_parcels",
        "golden_tv",
    )
    folders += [TOOLS / name for name in more]
    return {path.name: _files(path) for path in sorted(folders)}


def _room(room_id: str, name: str, **more: Any) -> dict[str, Any]:
    return {"id": room_id, "name": name, "trvs": [{"entity": f"climate.{room_id}_trv"}], **more}


def _everything(golden: dict[str, Home]) -> Home:
    """A home with every card at once."""
    home = copy.deepcopy(golden["every_feature"])
    heating = home["heating"]
    heating.update(
        insights={},
        preheat={},
        radiator_check={},
        mould={},
        summer={},
        window_reminder={},
        airing_reminder={},
        holiday={},
        days_off={"public_holidays": "calendar.public_holidays"},
        outdoor_humidity="sensor.outdoor_humidity",
        watched_rooms=[
            {
                "id": "cellar",
                "name": "Cellar",
                "temperature_sensor": "sensor.cellar_temperature",
                "humidity_sensor": "sensor.cellar_humidity",
            }
        ],
    )
    heating["rooms"][0].update(
        windows=["binary_sensor.kitchen_window", "binary_sensor.kitchen_door"],
        temperature_sensor="sensor.kitchen_temperature",
        humidity_sensor="sensor.kitchen_humidity",
    )
    heating["presence"] = ["device_tracker.phone", "person.guest"]
    presses = ("press", "double_press", "triple_press", "long_press")
    presses += ("long_double_press", "long_triple_press", "hold_press")
    home["lamps"]["remote"] = [
        {"event": "event.remote_button_1", "press": press, "lamp": "hall_lamp"} for press in presses
    ] + [{"event": "event.renamed_key", "press": "press", "lamp": "kitchen_lamp"}]
    home["tv"] = {
        "version": 1,
        "name": "Living room TV",
        "tv": "media_player.living_room_tv",
        "room": heating["rooms"][0]["id"],
        "cast": "media_player.living_room_cast",
        "notify": "notify.living_room_tv",
        "welcome": {"video": "example-id_", "from": "17:00", "until": "21:00", "volume": 20},
    }
    # The lived-in look (B17) before, at and after sunset, one minute and more.
    for number, minutes in enumerate((0, 1, -1, 30, -30)):
        home["lamps"]["lamps"].append(
            {
                "id": f"lived_{number}",
                "name": f"Evening lamp {number}",
                "entity": f"switch.evening_lamp_{number}",
                "lived_in": {
                    "off_at": "23:00",
                    **({"minutes_from_sunset": minutes} if minutes else {}),
                },
            }
        )
    home["costs"] = copy.deepcopy(golden["measured_costs"]["costs"])
    home["costs"]["radiators"][0]["exchanges"] = [
        {"date": "2025-11-03", "serial": "90000099", "from": "2025-11-03"}
    ]
    home["costs"]["changes"] = [{"date": "2025-11-03", "what": "A new schedule"}]
    home["cooling"] = copy.deepcopy(golden["measured_costs"]["cooling"])
    home["laundry"] = copy.deepcopy(golden["measured_costs"]["laundry"])
    for room in home["cooling"]["rooms"]:
        room["care"] = [{"id": "filter", "task": "Clean the filter", "every_hours": 100}]
    for machine in home["laundry"]["machines"]:
        machine["care"] = [{"id": "lint", "task": "Clean the lint screen", "every_runs": 30}]
    home["parcels"] = copy.deepcopy(golden["golden_parcels"]["parcels"])
    home["parcels"]["details_for"] = ["person.alex"]  # the card of what is in the parcels
    home["bins"] = copy.deepcopy(golden["golden_bins"]["bins"])
    home["batteries"] = copy.deepcopy(golden["golden_batteries"]["batteries"])
    home["dwd"] = {"version": 1, "pollen": {"region": 11, "kinds": ["hazel", "alder"]}}
    home["household"] = {
        "version": 1,
        "shopping": "todo.shopping_list",
        "calendars": ["calendar.home"],
        "appointments_on_wall": "time",
    }
    home["cameras"] = {
        "version": 1,
        "cameras": [
            {
                "id": "study_camera",
                "name": "Study camera",
                "motion": "event.study_camera_motion",
                "detection": "switch.study_camera_motion_detection",
                "live": "camera.study_camera_live_view",
                "network": "device_tracker.study_camera",
                "room": "study",
            }
        ],
    }
    return home


def inputs() -> dict[str, Home]:
    """Every input of the guard, by name."""
    golden = _golden()
    found = dict(golden)
    found["everything"] = _everything(golden)

    unpriced = copy.deepcopy(found["everything"])
    unpriced["laundry"].pop("price_entity", None)
    del unpriced["costs"]["radiators"][0]["exchanges"]
    unpriced["garage"] = {"version": 1, "light_barrier": False}
    found["everything_unpriced"] = unpriced

    one = golden["one_room"]["heating"]
    found["holiday_without_presence"] = {"heating": {**one, "presence": [], "holiday": {}}}
    kept = {"follows_away": False}
    for name, rooms in {
        "one_of_one_keeps": [_room("a", "Attic", **kept)],
        "all_keep": [_room("a", "Attic", **kept), _room("b", "Box room", **kept)],
        "one_keeps": [_room("a", "Attic", **kept), _room("b", "Box room")],
        "some_keep": [
            _room("a", "Attic", **kept),
            _room("b", "Box room", **kept),
            _room("c", "Corner"),
        ],
    }.items():
        found[name] = {"heating": {"version": 1, "presence": ["person.guest"], "rooms": rooms}}
    found["guest_mode"] = {
        "heating": {**one, "holiday": {}, "guest_mode": {"entity": "input_boolean.guest_mode"}}
    }
    found["plan_version_1"] = {"heating": one, "plan": {"version": 1}}
    found["only_watched_rooms"] = {
        "heating": {
            "version": 1,
            "insights": {},
            "watched_rooms": found["everything"]["heating"]["watched_rooms"],
        }
    }
    found["nothing_but_insights"] = {"heating": {"version": 1, "insights": {}}}
    # The page Extras: a key without a value, rooms that cannot take part, a note at leaving and
    # a lamps' file without a lamp.
    found["extras_edges"] = {
        "heating": {
            "version": 1,
            "presence": ["person.guest"],
            "preheat": None,
            "mould": {},
            "leaving_note": {},
            "window_reminder": {},
            "rooms": [
                _room("a", "Attic", temperature_sensor="sensor.a_temperature"),
                _room("b", "Box room", mould=False),
            ],
        },
        "lamps": {"version": 1, "lamps": []},
    }
    return found


def render_home(home: Home, folder: Path, language: str) -> tuple[str, str, str, str, str, str]:
    """The heating, the wall, the floor plan's, the neon, the month's and the Extras dashboard of
    ``home``, its files written into ``folder``."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in home.items():
        (folder / f"{name}.yaml").write_text(
            yaml.safe_dump(data, allow_unicode=True), encoding="utf-8"
        )
    paths = {name: folder / f"{name}.yaml" for name in FILES if name in home}
    source = folder / "heating.yaml"
    heating = render_file(source, language=language, **paths)
    wall_files = {name: path for name, path in paths.items() if name in WALL_FILES}
    wall = render_wall_file(source, language=language, **wall_files)
    neon = render_wall_file(
        source,
        language=language,
        look=NEON,
        **wall_files,
        **({"plan": paths["plan"]} if "plan" in paths else {}),
    )
    plan = render_plan_file(
        source,
        language=language,
        **{name: path for name, path in paths.items() if name in PLAN_FILES},
    )
    month = render_month_file(
        source, costs=paths.get("costs"), laundry=paths.get("laundry"), language=language
    )
    extras = render_extras_file(source, paths, language)
    return heating, wall, plan, neon, month, extras


def owner_strings(home: Home) -> set[str]:
    """What the owner wrote in the home's files and a card may show as it is."""
    found: set[str] = set()

    def walk(value: Any, key: str = "") -> None:
        if isinstance(value, dict):
            for name, item in value.items():
                walk(item, str(name))
        elif isinstance(value, list):
            for item in value:
                walk(item, key)
        elif key in {"name", "label", "text", "serial", "date", "id", "task"}:
            found.add(str(value))
            if key == "task":
                found.add(str(value).removesuffix("."))  # as every card shows it

    walk(home)
    return found
