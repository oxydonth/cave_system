"""The format of parcels.yaml and its validator (concept section 19.4). No Home Assistant."""

from pathlib import Path

import pytest
import yaml

from custom_components.cave_parcels import validate
from custom_components.cave_parcels.schema import ConfigError, ParcelsConfig, load_file, parse

ADDRESS = "sensor.imap_parcels_at_example_org_messages"
GOOD = f"version: 1\nmailbox: {ADDRESS}\n"


def test_the_defaults_and_the_bounds() -> None:
    assert parse(yaml.safe_load(GOOD)) == ParcelsConfig(ADDRESS, 3)
    for days in (1, 14):
        assert parse({"version": 1, "mailbox": ADDRESS, "forget_after": days}).forget_after == days


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({"mailbox": ADDRESS}, "version"),
        ({"version": 2, "mailbox": ADDRESS}, "version"),
        ({"version": True, "mailbox": ADDRESS}, "version"),
        ({"version": 1}, "mailbox"),
        ({"version": 1, "mailbox": "binary_sensor.secret_at_example_org"}, "mailbox"),
        ({"version": 1, "mailbox": "secret@example.org"}, "mailbox"),
        ({"version": 1, "mailbox": ADDRESS, "forget_after": 0}, "forget_after"),
        ({"version": 1, "mailbox": ADDRESS, "forget_after": 15}, "forget_after"),
        ({"version": 1, "mailbox": ADDRESS, "forget_after": True}, "forget_after"),
        ({"version": 1, "mailbox": ADDRESS, "password": "secret"}, "password"),
        *(
            ({"version": 1, "mailbox": ADDRESS, "details_for": people}, "details_for")
            for people in (
                None,
                [],
                "person.secret",
                ["sensor.secret"],
                ["person.secret", "person.secret"],
                ["person._secret"],
                [f"person.secret_{n}" for n in range(11)],
                [7],
            )
        ),
    ],
)
def test_every_error_names_its_field_and_quotes_no_value(data: object, field: str) -> None:
    with pytest.raises(ConfigError) as caught:
        parse(data)
    (error,) = caught.value.errors
    assert f'field "{field}"' in error
    assert "secret" not in error
    assert "example_org" not in error


@pytest.mark.parametrize(
    "text",
    [
        "version: 1\nmailbox: *secret_at_example\n",
        "version: 1\nmailbox: !secret_at_example x\n",
        f"version: 1\nmailbox: {ADDRESS}\nmailbox: sensor.secret\n",
        "version: [1\nmailbox: secret\n",
        "",
    ],
)
def test_a_broken_file_is_refused_without_quoting_it(text: str, tmp_path: Path) -> None:
    path = tmp_path / "parcels.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_file(path)
    assert "secret" not in str(caught.value)


def test_the_named_people_of_details_for() -> None:
    for count in (1, 10):
        people = [f"person.p{n}" for n in range(count)]
        found = parse({"version": 1, "mailbox": ADDRESS, "details_for": people})
        assert found.details_for == tuple(people)
    assert parse({"version": 1, "mailbox": ADDRESS}).details_for == ()


def test_the_validator(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "parcels.yaml"
    path.write_text(GOOD, encoding="utf-8")
    assert validate.main([str(path)]) == validate.EXIT_VALID
    path.write_text("version: 1\n", encoding="utf-8")
    assert validate.main([str(path)]) == validate.EXIT_INVALID
    assert validate.main([]) == validate.EXIT_USAGE
    output = capsys.readouterr()
    assert "parcels_at" not in output.out + output.err
    assert 'field "mailbox"' in output.err
