"""The page "Extras" (work package 102): what it shows of the applied files, what it never shows
and that nothing on it switches anything; its table against the validators' keys, the packages'
helpers and ``.env``'s variables; and the lines it gives against the real validators. What its
templates say in a Home Assistant is ``templates/test_extras_templates.py``. Invented homes.
"""

from __future__ import annotations

import copy
import dataclasses
import importlib
import inspect
import itertools
import json
import os
import re
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml

from cave_ops import envfile, integrations
from custom_components.cave_batteries import const as cave_batteries
from custom_components.cave_bins import const as cave_bins
from custom_components.cave_cooling import const as cave_cooling
from custom_components.cave_costs.entity import plan as plan_costs
from custom_components.cave_costs.schema import parse as parse_costs
from custom_components.cave_dwd import const as cave_dwd
from custom_components.cave_garage import const as cave_garage
from custom_components.cave_heating.schema import ConfigError, parse
from custom_components.cave_laundry import const as cave_laundry
from custom_components.cave_parcels import const as cave_parcels
from tests.tools.dashboard_inputs import Home, inputs, render_home
from tools import dashboard_texts, features, render_dashboard
from tools.render_dashboard import load_lamps, main, render_extras_file

REPO = Path(__file__).parents[2]
TOOLS = Path(__file__).parent
INPUTS = inputs()


def page(home: Home, folder: Path, language: str = "en") -> str:
    return render_home(home, folder, language)[5]


def cards(text: str) -> list[dict[str, Any]]:
    (view,) = yaml.safe_load(text)["views"]
    return [card for section in view["sections"] for card in section["cards"]]


def content(text: str) -> str:
    return "\n\n".join(card["content"] for card in cards(text))


def paragraph(text: str, name: str) -> str:
    """The paragraph of the option called ``name``."""
    found = [part for part in content(text).split("\n\n") if part.startswith(f"**{name}**")]
    assert len(found) == 1, (name, found)
    return found[0]


def _heating(**more: Any) -> dict[str, Any]:
    room = {"id": "attic", "name": "Attic", "trvs": [{"entity": "climate.attic_trv"}]}
    return {"version": 1, "rooms": [room], **more}


# --- Nothing on it switches anything -------------------------------------------------------------


def _walk(node: Any) -> Iterator[tuple[str, Any]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key), value
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def switching(text: str) -> list[str]:
    """What on a page could switch or change something: an action other than "none" and
    "navigate", a card that is not markdown, a feature, or a link in the text."""
    problems = []
    for key, value in _walk(yaml.safe_load(text)):
        if key.endswith("_action") and value.get("action") not in ("none", "navigate"):
            problems.append(f"{key}: {value}")
        if key in ("features", "entity", "entities", "badges", "perform_action"):
            problems.append(key)
    problems += [card["type"] for card in cards(text) if card["type"] != "markdown"]
    problems += ["a link"] if "](" in content(text) or "<a " in content(text) else []
    return problems


@pytest.mark.parametrize("name", sorted(INPUTS))
def test_nothing_on_the_page_switches_anything(name: str, tmp_path: Path) -> None:
    text = page(INPUTS[name], tmp_path)

    assert switching(text) == []
    taps = [card["tap_action"] for card in cards(text) if "tap_action" in card]
    assert taps == [{"action": "navigate", "navigation_path": "/cave-heating/more"}]


@pytest.mark.parametrize(
    "card",
    [
        {"type": "tile", "entity": "switch.cave_preheat"},
        {"type": "markdown", "content": "x", "tap_action": {"action": "toggle"}},
        {"type": "markdown", "content": "[x](/config)"},
    ],
)
def test_the_check_for_what_switches_finds_it(card: dict[str, Any]) -> None:
    text = yaml.safe_dump({"views": [{"sections": [{"cards": [{"content": "", **card}]}]}]})

    assert switching(text) != []


# --- The table is closed -------------------------------------------------------------------------


def _validators() -> dict[str, Any]:
    names = [
        path.parent.name for path in sorted((REPO / "custom_components").glob("cave_*/schema.py"))
    ]
    found = {name: importlib.import_module(f"custom_components.{name}.schema") for name in names}
    for path in sorted((REPO / "tools").glob("*.py")):
        if path.stem not in ("render_dashboard", "dashboard_texts", "features", "bootstrap"):
            found[path.stem] = importlib.import_module(f"tools.{path.stem}")
    return found


def key_sets() -> dict[str, list[str]]:
    """Every key set of every validator, and the fields of every class it reads a file into."""
    found: dict[str, list[str]] = {}
    for module_name, module in _validators().items():
        for name, value in vars(module).items():
            if name.endswith("KEYS") and isinstance(value, set | frozenset | tuple | list | dict):
                found[f"{module_name}.{name}"] = sorted(value)
            elif (
                inspect.isclass(value)
                and dataclasses.is_dataclass(value)
                and value.__module__ == module.__name__
            ):
                found[f"{module_name}.{name}"] = [item.name for item in dataclasses.fields(value)]
    return found


def helpers() -> list[str]:
    found = []
    for path in sorted((REPO / "homeassistant" / "packages").glob("*.yaml")):
        package = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)  # noqa: S506
        for domain, entries in package.items():
            if domain.startswith("input_"):
                found += [f"{domain}.{name}" for name in entries]
    return found


def unclassified(
    sets: Mapping[str, Iterable[str]], helpers: Iterable[str], variables: Iterable[str]
) -> list[str]:
    """What is in no row and in no list of what is no option, and what a list names that is not
    there."""
    problems = []
    for source, keys in sets.items():
        entry = features.KEY_SETS.get(source)
        if entry is None:
            problems.append(source)
        elif not isinstance(entry, str):
            problems += [f"{source}.{key}" for key in keys if key not in entry]
            problems += [f"{source}.{key} is gone" for key in entry if key not in keys]
    problems += [f"{source} is gone" for source in features.KEY_SETS if source not in sets]
    for found, table in ((helpers, features.HELPERS), (variables, features.VARIABLES)):
        found = list(found)
        problems += [name for name in found if name not in table]
        problems += [f"{name} is gone" for name in table if name not in found]
    return problems


def _named() -> list[str]:
    entries = [value for value in features.KEY_SETS.values() if not isinstance(value, str)]
    values = [value for entry in entries for value in entry.values()]
    values += [*features.HELPERS.values(), *features.VARIABLES.values()]
    return [value for value in values if not value.startswith("no option: ")]


def test_every_key_helper_and_variable_is_a_row_or_no_option() -> None:
    assert unclassified(key_sets(), helpers(), envfile.NAMES) == []
    assert sorted(set(_named()) - set(features.BY_ID)) == []


def test_every_row_of_the_heating_and_the_other_files_is_named_by_a_key() -> None:
    """A row that no key leads to would be a row nobody can set up. The files' own rows, the
    rows about persons and the plug and the Bluetooth, which have no key, stand apart."""
    files = {row.key for row in integrations.ROWS}
    apart = files | {"recipients", "plug", "bluetooth"}

    assert sorted(set(features.BY_ID) - set(_named()) - apart) == []


@pytest.mark.parametrize("made_up", ["a key", "a set", "a helper", "a variable"])
def test_a_made_up_key_helper_or_variable_fails_it(made_up: str) -> None:
    sets, found, variables = key_sets(), helpers(), list(envfile.NAMES)
    if made_up == "a key":
        sets["cave_heating._HINTS_KEYS"] = [*sets["cave_heating._HINTS_KEYS"], "new_key"]
    elif made_up == "a set":
        sets["cave_heating.NewConfig"] = ["anything"]
    elif made_up == "a helper":
        found.append("input_text.cave_new")
    else:
        variables.append("CAVE_NEW")

    assert unclassified(sets, found, variables) != []


def test_every_optional_file_is_a_row_and_is_read() -> None:
    files = {row.key for row in integrations.ROWS}

    assert files == set(render_dashboard._OPTIONAL_FILES)
    assert {row.id for row in features.ROWS if row.group == "files" and not row.key} == files


def test_every_row_has_its_texts_and_a_guide_that_is_there() -> None:
    for row in features.ROWS:
        for part in ("name", "what"):
            entry = dashboard_texts.TEXTS[f"extras_{row.id}_{part}"]
            assert all(len(text) <= 120 for text in entry.values()), (row.id, part)
        assert (REPO / row.guide).is_file(), row.guide
        assert set(row.needs) <= set(features.NEEDS), row.id
    assert len(features.BY_ID) == len(features.ROWS)


@pytest.mark.parametrize(
    ("row", "switch"),
    [
        ("preheat", "preheat"),
        ("holiday", "holiday"),
        ("mould", "mould_protection"),
        ("window_reminder", "window_reminder"),
        ("summer_hints", "summer_hints"),
        ("dry_air", "dry_air"),
        ("airing_reminder", "airing_reminder"),
        ("leaving_note", "leaving_note"),
    ],
)
def test_a_name_is_the_interfaces_own(row: str, switch: str) -> None:
    for language in dashboard_texts.LANGUAGES:
        path = REPO / f"custom_components/cave_heating/translations/{language}.json"
        name = json.loads(path.read_text(encoding="utf-8"))["entity"]["switch"][switch]["name"]
        assert dashboard_texts.TEXTS[f"extras_{row}_name"][language] == name


# --- What it says of the files -------------------------------------------------------------------


def test_a_block_is_set_up_or_not_and_the_line_is_given(tmp_path: Path) -> None:
    text = page({"heating": _heating()}, tmp_path)

    assert paragraph(text, "Insights").startswith("**Insights** · Not set up\n")
    assert "To set it up: `insights: {}` in `cave/heating.yaml`." in paragraph(text, "Insights")
    assert "To set it up" not in paragraph(text, "Summer mode")
    assert "Needs first: `outdoor_temperature`" in paragraph(text, "Summer mode")


def test_a_key_without_a_value_is_named(tmp_path: Path) -> None:
    text = page({"heating": _heating(mould=None)}, tmp_path)

    assert "`mould:` is in the file already, without a value. Write `mould: {}` there." in (
        paragraph(text, "Mould protection").replace("{#\n#}", "")
    )


def test_the_rooms_of_the_mould_guard_and_the_pre_heat_say_why_not(tmp_path: Path) -> None:
    sensors = {"temperature_sensor": "sensor.a_t", "humidity_sensor": "sensor.a_h"}
    rooms = [
        {"id": "a", "name": "Attic", "trvs": [], "schedule": "schedule.a", **sensors},
        {"id": "b", "name": "Box room", "trvs": [], "temperature_sensor": "sensor.b_t"},
        {"id": "c", "name": "Cellar", "trvs": [], "mould": False, "preheat": False, **sensors},
        {"id": "d", "name": "Den", "trvs": []},
        {"id": "e", "name": "Eaves", "trvs": [], "schedule": "input_boolean.e"},
    ]
    text = page({"heating": {"version": 1, "rooms": rooms, "mould": {}, "preheat": {}}}, tmp_path)

    mould = paragraph(text, "Mould protection").replace("{#\n#}", "")
    assert "Takes part: Attic." in mould
    assert (
        "Not: Box room (no humidity sensor), Cellar (left out in the file), "
        "Den (no temperature sensor), Eaves (no temperature sensor)." in mould
    )
    preheat = paragraph(text, "Pre-heat").replace("{#\n#}", "")
    assert "Takes part: Attic." in preheat
    assert (
        "Not: Box room (no schedule), Cellar (left out in the file), Den (no schedule), "
        "Eaves (its schedule is not a schedule helper)." in preheat
    )


def test_a_mould_guard_without_a_room_that_can_says_so(tmp_path: Path) -> None:
    text = page({"heating": _heating(mould={})}, tmp_path)

    assert "No room can take part yet." in paragraph(text, "Mould protection")
    assert "Takes part" not in paragraph(text, "Mould protection")


def test_an_option_that_is_on_by_itself_is_off_only_when_said(tmp_path: Path) -> None:
    on = page({"heating": _heating(window_reminder={})}, tmp_path / "on")
    off = page({"heating": _heating(window_reminder={"on_leaving": False})}, tmp_path / "off")

    assert "· Set up" in paragraph(on, "Window message on leaving")
    assert "· Not set up" in paragraph(off, "Window message on leaving")


def test_the_leaving_note_replaces_the_windows_message_on_leaving(tmp_path: Path) -> None:
    reminder = {"window_reminder": {}}
    alone = page({"heating": _heating(**reminder)}, tmp_path / "alone")
    noted = page({"heating": _heating(**reminder, leaving_note={})}, tmp_path / "noted")

    sentence = "Replaced by the note “open or on”."
    assert sentence not in paragraph(alone, "Window message on leaving")
    assert sentence in paragraph(noted, "Window message on leaving")


def test_machines_in_the_note_need_machines(tmp_path: Path) -> None:
    washer = {"id": "washer", "name": "Washer", "power": "sensor.washer_power"}
    laundry = {"version": 1, "machines": [washer]}
    on = _heating(leaving_note={})
    off = _heating(leaving_note={"machines": False})

    with_machines = page({"heating": on, "laundry": laundry}, tmp_path / "with")
    said_no = page({"heating": off, "laundry": laundry}, tmp_path / "no")
    without = page({"heating": on}, tmp_path / "without")

    name = "Machines in that note"
    assert "· Set up" in paragraph(with_machines, name)
    assert "· Not set up" in paragraph(said_no, name)
    assert "· Not set up" in paragraph(without, name)
    assert "`cave/laundry.yaml`" in paragraph(without, name)


def test_the_entities_of_the_other_integrations_are_the_ones_they_make() -> None:
    costs = parse_costs(
        yaml.safe_load((TOOLS / "golden" / "costs" / "costs.yaml").read_text("utf-8")),
        {
            room["id"]: room["name"]
            for room in yaml.safe_load(
                (TOOLS / "golden" / "costs" / "heating.yaml").read_text("utf-8")
            )["rooms"]
        },
    )
    packaged = yaml.safe_load(
        (REPO / "homeassistant" / "packages" / "cave_tv.yaml").read_text("utf-8").replace("!", "")
    )
    made = {
        "costs": {planned.entity_id for planned in plan_costs(costs)},
        "garage": {cave_garage.COVER_ENTITY},
        "cooling": {cave_cooling.climate_entity("{rooms}")},
        "laundry": {cave_laundry.SENSOR_ENTITY.format("{machines}")},
        "parcels": {cave_parcels.SENSOR_ENTITY},
        "bins": {cave_bins.SENSOR_ENTITY},
        "dwd": {cave_dwd.SENSOR_ENTITY},
        "batteries": {cave_batteries.SENSOR_ENTITY},
        "tv_welcome": {f"input_boolean.{name}" for name in packaged["input_boolean"]},
    }
    # The heating's own are compared with a running Home Assistant (tests/cave_heating).
    asked = {
        row.id: entity
        for row in features.ROWS
        if row.file not in (None, "heating") and (entity := row.switch or row.runs)
    }
    assert set(asked) == set(made)
    for row_id, entity in asked.items():
        assert entity in made[row_id], row_id


def test_a_rooms_option_names_its_rooms(tmp_path: Path) -> None:
    rooms = [
        {"id": "a", "name": "Attic", "trvs": [], "follows_away": False},
        {"id": "b", "name": "Box room", "trvs": [], "follows_away": True},
    ]
    text = page({"heating": {"version": 1, "rooms": rooms}}, tmp_path)

    part = paragraph(text, "Rooms that keep their schedule on leaving")
    assert "· Set up\n" in part
    assert "In: Attic." in part
    assert "Box room" not in part


def test_a_room_a_guest_does_not_use_is_named(tmp_path: Path) -> None:
    rooms = [
        {"id": "a", "name": "Attic", "trvs": [], "guest_mode": False},
        {"id": "b", "name": "Box room", "trvs": [], "guest_mode": True},
    ]
    guest = {"entity": "input_boolean.guest"}
    text = page({"heating": {"version": 1, "guest_mode": guest, "rooms": rooms}}, tmp_path)

    part = paragraph(text, "Rooms a guest does not use")
    assert "· Set up\n" in part
    assert "In: Attic." in part
    assert "Box room" not in part


def test_the_options_of_a_file_that_is_not_there_are_not_listed(tmp_path: Path) -> None:
    text = content(page({"heating": _heating()}, tmp_path))

    assert "**Lamps** · Not set up" in text
    assert "**Good night**" not in text
    assert "**Lamps at dusk**" not in text
    assert "**Pollen forecast**" not in text
    assert "**Who gets a message**" in text


# --- Persons, and nothing private ----------------------------------------------------------------


def _with_persons(recipients: bool) -> Home:
    extra = {"recipients": ["notify.mobile_app_zz_phone"]} if recipients else {}
    home: Home = {
        "heating": _heating(
            summer_hints=dict(extra),
            dry_air=dict(extra),
            outdoor_temperature="sensor.outdoor",
        ),
        "dwd": {"version": 1, **extra},
        "parcels": copy.deepcopy(INPUTS["golden_parcels"]["parcels"]),
        "laundry": copy.deepcopy(INPUTS["everything"]["laundry"]),
    }
    home["parcels"].pop("details_for", None)
    home["laundry"].pop("recipients", None)
    if recipients:
        home["dwd"]["pollen"] = {"region": 11, "kinds": ["hazel"], "message": True}
        home["parcels"]["details_for"] = ["person.zz_somebody"]
        home["laundry"].update(extra)
    return home


def test_homes_that_differ_only_in_what_is_about_persons_give_the_same_bytes(
    tmp_path: Path,
) -> None:
    plain = page(_with_persons(False), tmp_path / "plain")
    named = page(_with_persons(True), tmp_path / "named")

    assert named == plain
    for name in ("Who gets a message", "Pollen forecast", "What is in a parcel"):
        assert "Set up" not in paragraph(named, name)


def _marked_words(value: Any, numbers: Iterator[int], key: str = "") -> Any:
    """``value`` with every entity and every text of the owner's replaced by a marked word of
    its own; the rooms' names stay."""
    if isinstance(value, dict):
        return {name: _marked_words(item, numbers, str(name)) for name, item in value.items()}
    if isinstance(value, list):
        return [_marked_words(item, numbers, key) for item in value]
    if isinstance(value, str) and key in ("label", "text", "task", "street"):
        return f"zzmarked {value}"
    if isinstance(value, str) and re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", value):
        return f"{value.partition('.')[0]}.zzmarked{next(numbers)}"
    return value


def test_no_value_of_the_files_is_on_the_page(tmp_path: Path) -> None:
    home = _marked_words(INPUTS["everything"], itertools.count())

    text = page(home, tmp_path)

    assert "zzmarked" in yaml.safe_dump(home)
    assert "zzmarked" not in text
    # A room's name is the only word of the home on it.
    for lamp in home["lamps"]["lamps"]:
        assert lamp["name"] not in text
    for machine in home["laundry"]["machines"]:
        assert machine["name"] not in text


# --- The lines against the real validators -------------------------------------------------------

_NEEDED: dict[str, dict[str, Any]] = {
    "outdoor_temperature": {"outdoor_temperature": "sensor.outdoor"},
    "outdoor_humidity": {"outdoor_humidity": "sensor.outdoor_humidity"},
    "mould": {"mould": {}},
    "preheat": {"preheat": {}},
    "insights": {"insights": {}},
    "presence": {"presence": ["person.guest"]},
}
_BLOCKS = [row for row in features.ROWS if row.block and row.file == "heating"]


def _with(needs: Iterable[str], line: str | None) -> dict[str, Any]:
    data = _heating()
    for need in needs:
        data.update(copy.deepcopy(_NEEDED[need]))
    if line is not None:
        data[line] = {}
    return data


@pytest.mark.parametrize("row", _BLOCKS, ids=lambda row: row.id)
def test_the_line_is_accepted_with_what_it_needs_and_refused_without(row: features.Row) -> None:
    parse(_with(row.needs, row.key))  # no error

    for missing in row.needs:
        rest = [need for need in row.needs if need != missing]
        if missing == "outdoor_temperature" and "outdoor_humidity" in rest:
            rest.remove("outdoor_humidity")  # which itself needs the temperature
        with pytest.raises(ConfigError):
            parse(_with(rest, row.key))


def test_an_empty_line_of_good_night_is_accepted_in_a_home_with_a_lamp(tmp_path: Path) -> None:
    home = INPUTS["lamps"]
    heating, lamps = tmp_path / "heating.yaml", tmp_path / "lamps.yaml"
    heating.write_text(yaml.safe_dump(home["heating"]))
    lamps.write_text(yaml.safe_dump({**home["lamps"], "good_night": {}}))

    assert load_lamps(lamps, heating).lamps  # no error


# --- The page that cannot be made ----------------------------------------------------------------


def _generate(folder: Path, language: str = "en") -> int:
    source = TOOLS / "golden" / "demo_home" / "heating.yaml"
    return main([str(source), str(folder / "heating.yaml"), "--language", language])


@pytest.mark.parametrize("language", dashboard_texts.LANGUAGES)
def test_an_error_in_the_page_holds_back_no_other_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    language: str,
) -> None:
    assert _generate(tmp_path / "good", language) == 0

    def broken(*args: Any, **kwargs: Any) -> Any:
        raise KeyError("sensor.zzmarked")

    monkeypatch.setattr(render_dashboard, "extras_dashboard", broken)

    assert _generate(tmp_path / "bad", language) == 0

    (card,) = yaml.safe_load((tmp_path / "bad" / "extras.yaml").read_text())["views"][0]["cards"]
    assert card["content"] == dashboard_texts.TEXTS["extras_failed"][language]
    good = sorted(path.name for path in (tmp_path / "good").iterdir())
    assert sorted(path.name for path in (tmp_path / "bad").iterdir()) == good
    for name in good:
        if name != "extras.yaml":
            assert (tmp_path / "bad" / name).read_bytes() == (tmp_path / "good" / name).read_bytes()
    said = capsys.readouterr().err
    assert said == "render_dashboard: the page Extras could not be made: KeyError\n"


def test_a_page_that_cannot_be_written_holds_back_no_other_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "extras.yaml").mkdir()

    assert _generate(tmp_path) == 0

    assert (tmp_path / "heating.yaml").is_file()
    assert "cannot write extras.yaml" in capsys.readouterr().err


def test_a_second_run_writes_nothing(tmp_path: Path) -> None:
    assert _generate(tmp_path) == 0
    before = (tmp_path / "extras.yaml").stat()
    os.utime(tmp_path / "extras.yaml", ns=(1, 1))

    assert _generate(tmp_path) == 0

    after = (tmp_path / "extras.yaml").stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, 1)
    assert after.st_mode & 0o777 == 0o644


# --- Golden files, and where the page is ---------------------------------------------------------

_GOLDEN = [("every_feature", "en"), ("every_feature", "de"), ("demo_home", "en")]


@pytest.mark.parametrize(("home", "language"), _GOLDEN)
def test_the_page_matches_the_golden_file(home: str, language: str) -> None:
    folder = TOOLS / "golden" / home
    others = {
        name: folder / f"{name}.yaml"
        for name in render_dashboard._OPTIONAL_FILES
        if (folder / f"{name}.yaml").is_file()
    }
    actual = render_extras_file(folder / "heating.yaml", others, language)
    golden = folder / ("extras.yaml" if language == "en" else f"extras_{language}.yaml")
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(actual, encoding="utf-8")

    assert actual == golden.read_text(encoding="utf-8")


def test_only_administrators_get_the_page_and_no_other_page_names_it(tmp_path: Path) -> None:
    text = (REPO / "homeassistant" / "configuration.yaml").read_text(encoding="utf-8")
    loader = type("Loader", (yaml.SafeLoader,), {})
    loader.add_multi_constructor("!", lambda *args: None)
    dashboards = yaml.load(text, Loader=loader)["lovelace"]["dashboards"]  # noqa: S506

    assert dashboards["cave-extras"]["require_admin"] is True
    assert dashboards["cave-extras"]["filename"] == "dashboards/extras.yaml"
    for other in render_home(INPUTS["everything"], tmp_path, "en")[:5]:
        assert "cave-extras" not in other


@pytest.mark.parametrize(
    ("tv_file", "floor", "said"),
    [
        ({}, {}, "· Not set up"),
        ({"room": "office"}, {}, "· Set up"),
        ({}, {"tv": {"at": [1, 1]}}, "· Set up"),
    ],
)
def test_the_tv_in_its_room_is_set_up_by_either_file(
    tv_file: dict[str, str], floor: dict[str, object], said: str
) -> None:
    files = {"tv": tv_file, "plan": {"floors": [{"id": "ground", **floor}]}}

    assert features.configured(features.BY_ID["tv_room"], files) is (said == "· Set up")


def test_appointments_on_the_wall_with_none_is_not_set_up(tmp_path: Path) -> None:
    def said(mode: str, folder: str) -> str:
        household = {"version": 1, "calendars": ["calendar.home"], "appointments_on_wall": mode}
        home = {"heating": _heating(), "household": household}
        return paragraph(page(home, tmp_path / folder), "Appointments on the wall")

    assert "· Not set up" in said("none", "none")
    assert "· Set up" in said("time", "time")
