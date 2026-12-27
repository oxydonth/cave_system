"""The language of the messages (WP73): the copies of ``language.py``, the setting, what a
sentence does with values that are missing or strange, its stored form, and that every table has
every sentence in both languages."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant

from custom_components.cave_batteries import texts as batteries
from custom_components.cave_bins import texts as bins
from custom_components.cave_cooling import texts as cooling
from custom_components.cave_costs import texts as costs
from custom_components.cave_dwd import texts as dwd
from custom_components.cave_garage import texts as garage
from custom_components.cave_heating import texts as heating
from custom_components.cave_heating.language import (
    Date,
    Joined,
    Num,
    Said,
    Stamp,
    Table,
    both,
    current,
    render,
    restored,
    to_data,
    written,
)
from custom_components.cave_laundry import texts as laundry
from custom_components.cave_push import texts as push

COMPONENTS = Path(__file__).parents[2] / "custom_components"
INTEGRATIONS = (
    "cave_heating",
    "cave_costs",
    "cave_cooling",
    "cave_garage",
    "cave_laundry",
    "cave_bins",
    "cave_dwd",
    "cave_batteries",
    "cave_push",
)
TABLES: dict[str, Table] = {
    "heating": heating.TEXTS,
    "costs": costs.TEXTS,
    "cooling": cooling.TEXTS,
    "garage": garage.TEXTS,
    "laundry": laundry.TEXTS,
    "bins": bins.TEXTS,
    "dwd": dwd.TEXTS,
    "batteries": batteries.TEXTS,
    "push": push.TEXTS,
}
# Words that no German sentence of this system has and most English ones do.
ENGLISH_WORDS = re.compile(
    r"\b(the|is|are|not|and|has|have|been|cannot|with|for|of|to|than|since|until|check|please|"
    r"its|does)\b",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(r"\{(\w+)\}")

TABLE = {
    "hello": both("{name}: {degrees} °C.", "{name}: {degrees} °C!"),
    "only_english": {"en": "Only English."},
}


def test_the_copies_of_language_py_are_the_same() -> None:
    copies = {path.parent.name: path.read_bytes() for path in COMPONENTS.glob("*/language.py")}
    assert set(INTEGRATIONS) <= set(copies), "a copy the other tests count on is gone"
    assert len(set(copies.values())) == 1, sorted(copies)


@pytest.mark.parametrize("name", INTEGRATIONS)
def test_every_integration_waits_for_the_setting(name: str) -> None:
    manifest = json.loads((COMPONENTS / name / "manifest.json").read_text(encoding="utf-8"))
    assert "input_select" in manifest["after_dependencies"]


@pytest.mark.parametrize(
    ("state", "language"),
    [
        (None, "en"),
        ("unknown", "en"),
        ("unavailable", "en"),
        ("English", "en"),
        ("Français", "en"),
        ("Deutsch", "de"),
    ],
)
async def test_the_setting_means_english_unless_it_says_deutsch(
    hass: HomeAssistant, state: str | None, language: str
) -> None:
    if state is not None:
        hass.states.async_set("input_select.cave_message_language", state)
    assert current(hass) == language


@pytest.mark.parametrize("name", TABLES)
def test_every_sentence_is_in_both_languages_with_the_same_values(name: str) -> None:
    wrong = [
        key
        for key, entry in TABLES[name].items()
        # German writes a duration without the word ("1 Std. 20 Min."), and a day given as the
        # clock's label is the label in English and the day and time in German.
        if (name, key) not in (("heating", "and"), ("heating", "day_time"))
        and (
            set(entry) != {"en", "de"}
            or bool(entry["en"].strip()) != bool(entry["de"].strip())
            or sorted(PLACEHOLDER.findall(entry["en"])) != sorted(PLACEHOLDER.findall(entry["de"]))
        )
    ]
    assert not wrong


@pytest.mark.parametrize("name", TABLES)
def test_no_german_sentence_has_english_words_left(name: str) -> None:
    left = {
        key: entry["de"]
        for key, entry in TABLES[name].items()
        if ENGLISH_WORDS.search(PLACEHOLDER.sub("", entry["de"]))
    }
    assert not left


def test_a_missing_key_language_or_value_never_raises() -> None:
    assert render(TABLE, "no_such_key", "de", {}) == "no_such_key"
    assert render(TABLE, "only_english", "de", {}) == "Only English."
    assert render(TABLE, "hello", "fr", {"name": "A", "degrees": 1}) == "A: 1 °C."
    assert render(TABLE, "hello", "de", {}) == ":  °C!"


@pytest.mark.parametrize("name", ["{degrees}", "100 % {", 'Max\' "Zimmer"', "Büro Süd", "%(name)s"])
def test_a_name_appears_as_the_file_has_it(name: str) -> None:
    said = Said(TABLE, "hello", {"name": name, "degrees": 2})
    assert said.in_("de") == f"{name}: 2 °C!"
    assert str(said) == f"{name}: 2 °C."


def test_numbers_days_and_rows_are_written_as_the_language_does() -> None:
    assert Num(20.5).write("de") == "20,5"
    assert Num(20.5).write("en") == "20.5"
    assert Num(3, ".1f").write("de") == "3,0"
    assert Date(date(2030, 1, 7)).write("de") == "07.01.2030"
    assert Date(date(2030, 1, 7)).write("en") == "2030-01-07"
    assert Stamp(datetime(2030, 1, 7, 13, 5)).write("de") == "07.01.2030 13:05"
    assert Joined(["a", "b", "c"], ", ", " und ").write("de") == "a, b und c"


def test_a_stored_sentence_comes_back_in_either_language() -> None:
    inner = Said(TABLE, "only_english", {})
    said = Said(
        TABLE,
        "hello",
        {"name": Joined([inner, Date(date(2030, 1, 7))]), "degrees": Num(1.5)},
    )
    data = json.loads(json.dumps(to_data(said)))
    back = restored(TABLE, str(said), data)
    assert isinstance(back, Said)
    assert back.in_("de") == said.in_("de") == "Only English., 07.01.2030: 1,5 °C!"


@pytest.mark.parametrize(
    "data",
    [
        None,
        3,
        "text",
        {},
        {"key": "gone", "values": {}},
        {"date": "nonsense"},
        {"key": "hello"},
        {"key": "only_english", "values": {}},  # a sentence, but another one
    ],
)
def test_a_stored_text_stands_when_its_data_does_not_say_the_same(data: object) -> None:
    assert restored(TABLE, "As an older release wrote it.", data) == (
        "As an older release wrote it."
    )
    assert type(restored(TABLE, "As an older release wrote it.", data)) is str


@pytest.mark.parametrize(
    ("template", "value"),
    [
        ("seit {t}.", "2 Std."),
        ("vor {t}.", "20 Min."),
        ("am {t}.", "Fr., 11. Jan."),
        ("steht {t}.", "31.12."),
    ],
)
def test_a_german_sentence_ends_with_one_full_stop(template: str, value: str) -> None:
    table = {"key": both(template, template)}
    assert render(table, "key", "de", {"t": value}) == template.replace("{t}.", value)
    assert render(table, "key", "en", {"t": value}) == template.replace("{t}", value)


def test_a_days_label_stays_as_it_is_in_english() -> None:
    label = "2026-05-04T00:00:00+02:00"
    said = heating.day_label(label)
    assert str(said) == label
    assert written(said, "de") == "04.05.2026 00:00"
