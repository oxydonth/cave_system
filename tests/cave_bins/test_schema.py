"""bins.yaml (concept section 21.3): what is taken, and errors that name the field."""

from __future__ import annotations

from datetime import time

import pytest

from custom_components.cave_bins import schema, validate

from .calendars import CONFIG, STREET


def test_the_file_is_read() -> None:
    config = schema.load_text(CONFIG)
    assert [item.id for item in config.bins] == ["paper", "organic", "residual", "garden"]
    assert config.bins[3].match == ("garden waste", "seasonal bin")
    assert config.bins[3].seasonal
    assert not config.bins[0].seasonal
    assert config.ignore == ("new calendar",)
    assert config.time == time(17, 0)


def bins(*more: str, one: str = "{id: a, name: A, match: A}") -> str:
    return "\n".join(["version: 1", "bins:", f"  - {one}", *more]) + "\n"


@pytest.mark.parametrize("value", ['"12:00"', '"21:00"'])
def test_the_hours_of_the_message_are_from_12_to_21(value: str) -> None:
    assert f'"{schema.load_text(bins(f"time: {value}")).time:%H:%M}"' == value


@pytest.mark.parametrize("value", ['"11:59"', '"21:01"', '"24:00"', '"17"', "17:00", "1700"])
def test_another_time_is_refused(value: str) -> None:
    with pytest.raises(schema.ConfigError, match='field "time"'):
        schema.load_text(bins(f"time: {value}"))


@pytest.mark.parametrize(
    ("text", "field"),
    [
        ("version: 1\n", 'field "bins"'),
        ("version: 1\nbins: []\n", 'field "bins"'),
        ("version: 2\nbins: []\n", 'field "version"'),
        ("bins: []\n", 'field "version"'),
        ("- a\n", "must be a mapping"),
        (bins("form: {kind: athos}"), 'field "form": is not a known field'),
        (bins(one="{id: a, name: A, match: A, colour: red}"), 'field "bins[0].colour"'),
        (bins(one="{id: A b, name: A, match: A}"), 'field "bins[0].id"'),
        (bins("  - {id: a, name: B, match: B}"), 'field "bins[1].id"'),
        (bins(one="{id: a, match: A}"), 'field "bins[0].name"'),
        (bins(one='{id: a, name: "a\\nb", match: A}'), 'field "bins[0].name"'),
        (bins(one="{id: a, name: A}"), 'field "bins[0].match"'),
        (bins(one="{id: a, name: A, match: []}"), 'field "bins[0].match"'),
        (bins(one='{id: a, name: A, match: [B, " "]}'), 'field "bins[0].match"'),
        (bins(one="{id: a, name: A, match: [B, b]}"), 'field "bins[0].match": the same'),
        (bins("  - {id: b, name: B, match: a}"), 'field "bins[1].match": the same'),
        (bins("ignore: [x, X]"), 'field "ignore": the same'),
        (bins("ignore: x"), 'field "ignore"'),
        (bins(one="{id: a, name: A, match: A, seasonal: often}"), 'field "bins[0].seasonal"'),
        (bins(*[f"  - {{id: b{i}, name: B, match: B{i}}}" for i in range(10)]), 'field "bins"'),
    ],
)
def test_each_error_names_its_field(text: str, field: str) -> None:
    with pytest.raises(schema.ConfigError) as caught:
        schema.load_text(text)
    assert any(field in error for error in caught.value.errors), caught.value.errors


def test_a_word_in_ignore_and_match_is_allowed() -> None:
    assert schema.load_text(bins("ignore: [A]")).ignore == ("a",)


@pytest.mark.parametrize(
    "text",
    [
        f"version: 1\nbins: [{STREET}\n",
        f"version: 1\n{STREET} 47qz9: x\n",
        f"version: 1\nbins: {STREET}\ntime: {STREET}\nignore: {STREET}\n",
        bins(one=f"{{id: {STREET}, name: A, match: A, {STREET} 1: x}}"),
    ],
)
def test_no_error_quotes_a_value_or_an_unusual_field_name(
    text: str, tmp_path: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "bins.yaml"  # type: ignore[operator]
    path.write_text(text, encoding="utf-8")
    assert validate.main([str(path)]) == validate.EXIT_INVALID
    said = capsys.readouterr()
    assert STREET not in said.out + said.err
    assert STREET.casefold() not in said.err


def test_a_yaml_error_names_line_and_column() -> None:
    with pytest.raises(schema.ConfigError, match=r"line 2, column"):
        schema.load_text("version: 1\nbins: a: b\n")


def test_a_field_written_twice_is_refused_at_its_line() -> None:
    with pytest.raises(schema.ConfigError, match=r"line 3, column 1"):
        schema.load_text("version: 1\ntime: '17:00'\ntime: '18:00'\n")
