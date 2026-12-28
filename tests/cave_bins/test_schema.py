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


@pytest.mark.parametrize("value", ['"12:00"', '"21:00"', "12:00", "17:00"])
def test_the_hours_of_the_message_are_from_12_to_21(value: str) -> None:
    assert f"{schema.load_text(bins(f'time: {value}')).time:%H:%M}" == value.strip('"')


@pytest.mark.parametrize("value", ['"11:59"', '"21:01"', '"24:00"', '"17"', "1700"])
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


FORM = """form:
  kind: athos
  url: https://calendar.example/WasteManagementExample/WasteManagementServlet
  street: Zaunkoenigstieg
  house_number: 12
"""


def test_the_form_is_optional_and_read() -> None:
    assert schema.load_text(bins()).form is None
    form = schema.load_text(bins(FORM + "  addition: 1b")).form
    assert form is not None
    assert (form.kind, form.street, form.house_number, form.addition) == (
        "athos",
        "Zaunkoenigstieg",
        "12",
        "1b",
    )
    assert "Zaunkoenig" not in repr(form)
    assert "calendar.example" not in repr(form)


@pytest.mark.parametrize(
    ("old", "new", "field"),
    [
        ("kind: athos", "kind: other", "form.kind"),
        ("  kind: athos\n", "", "form.kind"),
        ("https:", "http:", "form.url"),
        ("https://", "https://user@", "form.url"),
        ("https://", "https://user:secret@", "form.url"),
        ("Servlet\n", "Servlet?a=1\n", "form.url"),
        ("Servlet\n", "Servlet?\n", "form.url"),
        ("Servlet\n", "Servlet#top\n", "form.url"),
        ("Servlet\n", "Serv let\n", "form.url"),
        ("calendar.example", "calendar.example:99999", "form.url"),
        ("calendar.example", "", "form.url"),
        ("calendar.example", "kalender.müll.example", "form.url"),
        ("calendar.example", "a\\\\@calendar.example", "form.url"),
        ("street: Zaunkoenigstieg", "street: ''", "form.street"),
        ("street: Zaunkoenigstieg", "street: 12", "form.street"),
        ("street: Zaunkoenigstieg", 'street: "a\\nb"', "form.street"),
        ("street: Zaunkoenigstieg", "street: " + "a" * 101, "form.street"),
        ("house_number: 12", "house_number: true", "form.house_number"),
        ("house_number: 12", "house_number: '12345678901'", "form.house_number"),
        ("  house_number: 12\n", "", "form.house_number"),
        ("house_number: 12", "house_number: 12\n  addition: [a]", "form.addition"),
    ],
)
def test_each_error_in_the_form_names_its_field_and_no_value(
    old: str, new: str, field: str
) -> None:
    assert old in FORM
    with pytest.raises(schema.ConfigError) as found:
        schema.load_text(bins(FORM.replace(old, new)))
    said = "\n".join(found.value.errors)
    assert f'field "{field}"' in said
    for value in ("Zaunkoenig", "calendar.example", "secret", "Servlet"):
        assert value not in said


def test_an_unknown_field_of_the_form_is_not_named() -> None:
    with pytest.raises(schema.ConfigError) as found:
        schema.load_text(bins(FORM + "  zaunkoenigstieg: 1"))
    said = "\n".join(found.value.errors)
    assert "has a field that is not known" in said
    assert "zaunkoenigstieg" not in said
