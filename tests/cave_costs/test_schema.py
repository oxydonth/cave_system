"""The cost configuration and its validator (concept section 15.9).

Each rule of the validation has a test that names the field in the message, as the work package
asks: a radiator in an unknown room, two allocators on one day, an exchange outside the
allocators' dates, rating ranges that overlap or leave a gap or begin elsewhere than at a
device's start, overlapping bills, a price range with a gap, a reference date that is not a day
of the year. And a scale, factor or price left unknown is valid.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_costs.schema import ConfigError, load_file, parse
from custom_components.cave_costs.validate import main
from tests.cave_costs.synthetic import BILL_2025, HEATING_ROOMS, config_data, load, with_factors


def errors(data: dict[str, Any]) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(data, HEATING_ROOMS)
    return caught.value.errors


def test_a_configuration_without_scale_factor_or_price_is_valid() -> None:
    config = load(config_data())
    assert [radiator.id for radiator in config.radiators] == [
        "living_window",
        "bedroom_wall",
        "bathroom_towel",
    ]
    rating = config.radiators[0].rating_on(config.radiators[0].start)
    assert (rating.scale, rating.factor, rating.known) == (None, None, False)
    assert rating.rated(Fraction(10)) is None
    assert config.bills == ()
    assert config.prices == ()
    assert config.advance is None
    assert config.reminder.day == 1


def test_rooms_come_from_the_heating_and_rooms_of_their_own_need_a_name() -> None:
    data = config_data(
        rooms=[{"id": "hall", "name": "Flur", "area": 6}, {"id": "bedroom", "area": 14}]
    )
    data["radiators"][0]["room"] = "hall"
    config = load(data)
    hall = config.room("hall")
    bedroom = config.room("bedroom")
    assert hall is not None
    assert hall.own
    assert hall.area == 6
    assert bedroom is not None
    assert not bedroom.own
    assert bedroom.name == "Schlafzimmer"
    assert config.areas_known is False  # bathroom has no area

    nameless = config_data(rooms=[{"id": "hall"}])
    assert errors(nameless) == [
        'Room "hall" (rooms[0]), field "name": is required: "hall" is not a room of the applied '
        "heating.yaml, so it is a room of its own here and needs a name."
    ]


def test_a_radiator_in_a_room_that_is_neither_the_heatings_nor_its_own_is_refused() -> None:
    data = config_data()
    data["radiators"][1]["room"] = "kitchen"
    assert errors(data) == [
        'Radiator "bedroom_wall", field "room": "kitchen" is neither a room of the applied '
        "heating.yaml nor declared under rooms as a room of its own."
    ]


def test_two_allocators_on_one_radiator_on_the_same_day_are_refused() -> None:
    data = config_data()
    data["radiators"][0]["exchanges"] = [
        {"date": "2025-03-10", "final_value": 600, "serial": "90000009"},
        {"date": "2025-03-10", "final_value": 0, "serial": "90000010"},
    ]
    assert errors(data) == [
        'Radiator "living_window" (radiators[0]), field "exchanges[1].date": puts two allocators '
        "on the radiator on the same day, 2025-03-10: exchanges[0] (2025-03-10) and this exchange."
    ]
    same_as_start = config_data()
    same_as_start["radiators"][0]["exchanges"] = [
        {"date": "2020-10-01", "final_value": 0, "serial": "90000009"}
    ]
    assert "same day, 2020-10-01" in errors(same_as_start)[0]


def test_an_exchange_outside_the_allocators_dates_is_refused() -> None:
    data = config_data()
    data["radiators"][2]["exchanges"] = [
        {"date": "2019-05-01", "final_value": 10, "serial": "90000009"}
    ]
    assert errors(data) == [
        'Radiator "bathroom_towel" (radiators[2]), field "exchanges[0].date": 2019-05-01 lies '
        "outside the allocators' date ranges: before the first allocator starts on 2020-10-01."
    ]


def _ratings(*ranges: dict[str, Any]) -> dict[str, Any]:
    data = config_data()
    data["radiators"][0]["exchanges"] = [
        {"date": "2025-03-10", "final_value": 600, "serial": "90000009"}
    ]
    data["radiators"][0]["ratings"] = list(ranges)
    return data


def test_rating_ranges_that_follow_each_other_at_an_exchange_are_valid() -> None:
    config = load(
        _ratings(
            {"from": "2020-10-01", "to": "2025-03-09", "scale": "unit", "factor": "1.2"},
            {"from": "2025-03-10", "scale": "unit", "factor": "0.9"},
        )
    )
    radiator = config.radiators[0]
    assert radiator.rating_on(radiator.devices[0].start).factor == Fraction("1.2")
    assert radiator.rating_on(radiator.devices[1].start).factor == Fraction("0.9")


def test_rating_ranges_that_overlap_are_refused() -> None:
    assert errors(
        _ratings(
            {"from": "2020-10-01", "to": "2025-03-10", "scale": "unit", "factor": "1.2"},
            {"from": "2025-03-10", "scale": "unit"},
        )
    ) == [
        'Radiator "living_window" (radiators[0]), field "ratings[1].from": overlaps ratings[0], '
        "which runs to 2025-03-10."
    ]


def test_rating_ranges_that_leave_a_gap_are_refused() -> None:
    between = errors(
        _ratings(
            {"from": "2020-10-01", "to": "2025-03-08", "scale": "unit"},
            {"from": "2025-03-10", "scale": "unit"},
        )
    )
    assert between == [
        'Radiator "living_window" (radiators[0]), field "ratings[1].from": leaves a gap after '
        "ratings[0], which ends on 2025-03-08."
    ]
    at_the_end = errors(_ratings({"from": "2020-10-01", "to": "2025-03-09", "scale": "product"}))
    assert at_the_end == [
        'Radiator "living_window" (radiators[0]), field "ratings[0].to": leaves a gap after it; '
        "the last range has no end (leave out `to`), so that every day of the allocator in service "
        "has its scale and factor, known or not."
    ]


def test_a_rating_range_must_begin_at_a_devices_start_not_when_it_became_known() -> None:
    found = errors(
        _ratings(
            {"from": "2020-10-01", "to": "2023-12-31"},
            {"from": "2024-01-01", "scale": "unit", "factor": "1.1"},
        )
    )
    assert found == [
        'Radiator "living_window" (radiators[0]), field "ratings[1].from": 2024-01-01 is neither '
        "the start of the radiator's first allocator (2020-10-01) nor the date of one of its "
        "exchanges; a scale or factor is valid from the device's start, not from the day it "
        "became known."
    ]
    late_start = errors(_ratings({"from": "2025-03-10", "scale": "unit"}))
    assert any("leaves a gap: the first range must begin" in error for error in late_start)


def test_bills_whose_periods_overlap_are_refused() -> None:
    second = dict(BILL_2025, **{"from": "2025-06-01", "to": "2026-12-31", "allocators": []})
    found = errors(config_data(bills=[BILL_2025, second]))
    assert found == [
        'Bill 2 (bills[1]), field "from": its period 2025-06-01 to 2026-12-31 overlaps the period '
        "of bills[0] (2025-01-01 to 2025-12-31)."
    ]


def test_a_bill_ends_on_the_reference_date_and_names_known_allocators() -> None:
    found = errors(
        config_data(
            bills=[
                dict(
                    BILL_2025,
                    to="2025-11-30",
                    allocators=[{"serial": "12345678", "rated_units": 10}],
                )
            ]
        )
    )
    assert found == [
        'Bill 1 (bills[0]), field "to": 2025-11-30 is not a reference date: a billing period ends '
        "on the reference date (12-31).",
        'Bill 1 (bills[0]), field "allocators[0].serial": "12345678" is not an allocator of any '
        "radiator.",
    ]


def test_a_price_range_with_a_gap_is_refused() -> None:
    prices = [
        {"from": "2026-01-01", "to": "2026-06-30", "price_per_unit": "0.09", "source": "landlord"},
        {"from": "2026-08-01", "price_per_unit": "0.1", "source": "metering_company"},
    ]
    assert errors(config_data(prices=prices)) == [
        'Price 2 (prices[1]), field "from": leaves a gap after prices[0], which ends on '
        "2026-06-30: no price would apply from 2026-07-01 to 2026-07-31."
    ]
    prices[1]["from"] = "2026-06-30"
    assert "overlaps prices[0]" in errors(config_data(prices=prices))[0]
    prices[1]["from"] = "2026-07-01"
    assert len(load(config_data(prices=prices)).prices) == 2


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("02-30", '"02-30" is not a day of the year'),
        ("13-01", '"13-01" is not a day of the year'),
        ("02-29", '"02-29" is not a day of every year; use "02-28" or "03-01"'),
        ("31.12.", 'must be a day of the year as "MM-DD", such as "12-31", but is "31.12."'),
    ],
)
def test_a_reference_date_that_is_not_a_day_of_the_year_is_refused(
    value: str, message: str
) -> None:
    assert errors(config_data(reference_date=value)) == [f'Field "reference_date": {message}.']


def test_serial_numbers_are_text_and_unique() -> None:
    data = config_data()
    data["radiators"][0]["allocator"]["serial"] = 1234
    data["radiators"][1]["allocator"]["serial"] = "90000003"
    found = errors(data)
    assert found[0].startswith(
        'Radiator "living_window" (radiators[0]), field "allocator.serial": must be the serial '
        'number in quotes, as on the display (for example "1234")'
    )
    assert any('"90000003" is already the serial number of another allocator' in e for e in found)


def test_numbers_are_kept_exactly_as_written(tmp_path: Path) -> None:
    path = tmp_path / "costs.yaml"
    path.write_text(
        "version: 1\nreference_date: '12-31'\nradiators:\n"
        "  - id: r1\n    room: bedroom\n    allocator: {serial: '1', from: 2025-01-01}\n"
        "    ratings: [{from: 2025-01-01, scale: unit, factor: 0.1}]\n"
        "prices: [{from: 2025-01-01, price_per_unit: 0.0873, source: landlord}]\n",
        encoding="utf-8",
    )
    config = load_file(path, HEATING_ROOMS)
    assert config.radiators[0].ratings[0].factor == Fraction(1, 10)
    assert config.prices[0].price_per_unit == Fraction(873, 10000)


def test_unknown_fields_and_a_wrong_scale_are_named(tmp_path: Path) -> None:
    data = with_factors(config_data(colour="blue"))
    data["radiators"][2]["ratings"][0]["scale"] = "percent"
    found = errors(data)
    assert found[0].startswith('Field "colour": is not a known field; the known fields are:')
    assert found[1] == (
        'Radiator "bathroom_towel" (radiators[2]), field "ratings[0].scale": must be "unit", '
        '"product" or left out while unknown, but is "percent".'
    )


def _write(tmp_path: Path, costs: str) -> tuple[Path, Path]:
    heating = tmp_path / "heating.yaml"
    heating.write_text(
        "version: 1\nrooms:\n  - id: bedroom\n    name: Schlafzimmer\n"
        "    trvs: [{entity: climate.schlafzimmer_heizung}]\n",
        encoding="utf-8",
    )
    path = tmp_path / "costs.yaml"
    path.write_text(costs, encoding="utf-8")
    return path, heating


VALID = (
    "version: 1\nreference_date: '12-31'\nradiators:\n"
    "  - id: r1\n    room: bedroom\n    allocator: {serial: '1', from: 2025-01-01}\n"
)


def test_the_validator_says_valid_and_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, heating = _write(tmp_path, VALID)
    assert main([str(path), "--heating", str(heating)]) == 0
    assert capsys.readouterr().out == (
        f"{path} is valid: version 1, 1 radiators, 1 allocators, 0 bills.\n"
    )


def test_the_validator_checks_rooms_against_the_heating_file_it_is_given(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, heating = _write(tmp_path, VALID.replace("room: bedroom", "room: kitchen"))
    assert main([str(path), "--heating", str(heating)]) == 1
    err = capsys.readouterr().err.splitlines()
    assert err[0] == f"{path} is not valid (1 problem):"
    assert err[1].startswith('Radiator "r1", field "room": "kitchen" is neither a room')


def test_the_validator_without_a_heating_file_names_that(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    path, _heating = _write(tmp_path, VALID)
    monkeypatch.chdir(tmp_path)
    assert main([str(path)]) == 1
    assert capsys.readouterr().err.splitlines()[1] == (
        "The file cave/.applied/heating.yaml does not exist."
    )


COSTED = VALID + (
    "cooling:\n  rooms:\n    - room: bedroom\n"
    "      energy: sensor.air_conditioner_total_energy_consumption\n      rated_input: 1.5\n"
)


def _cooling(tmp_path: Path, *rooms: str, name: str = "cooling.yaml") -> Path:
    cooling = tmp_path / name
    listed = "".join(
        f"  - id: {room}\n    name: {room.title()}\n    unit: climate.{room}_ac\n" for room in rooms
    )
    cooling.write_text(f"version: 1\nrooms:\n{listed}" if rooms else "version: 1\nrooms: []\n")
    return cooling


def test_the_validator_accepts_a_costed_room_that_the_cooling_cools(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, heating = _write(tmp_path, COSTED)
    cooling = _cooling(tmp_path, "bedroom")
    assert main([str(path), "--heating", str(heating), "--cooling", str(cooling)]) == 0
    assert capsys.readouterr().out.startswith(f"{path} is valid")


def test_the_validator_refuses_a_costed_room_that_the_cooling_does_not_cool(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, heating = _write(
        tmp_path, COSTED + "    - room: office\n      energy: sensor.plug\n      rated_input: 1\n"
    )
    cooling = _cooling(tmp_path, "bedroom", "living")
    assert main([str(path), "--heating", str(heating), "--cooling", str(cooling)]) == 1
    assert capsys.readouterr().err.splitlines() == [
        f"{path} is not valid (1 problem):",
        'Cooled room 2 (cooling.rooms[1]), field "room": "office" is not a cooled room of '
        'cooling.yaml, whose rooms are "bedroom", "living".',
    ]


def test_the_validator_without_cooling_refuses_every_costed_room(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, heating = _write(tmp_path, COSTED)
    assert main([str(path), "--heating", str(heating), "--no-cooling"]) == 1
    expected = [
        f"{path} is not valid (1 problem):",
        'Cooled room 1 (cooling.rooms[0]), field "room": "bedroom" is not a cooled room: no '
        "cooling.yaml is applied with the costs, or it has no room, so the unit's electricity "
        "would not be counted.",
    ]
    assert capsys.readouterr().err.splitlines() == expected
    # A cooling without rooms cools none either.
    cooling = _cooling(tmp_path)
    assert main([str(path), "--heating", str(heating), "--cooling", str(cooling)]) == 1
    assert capsys.readouterr().err.splitlines() == expected


def test_the_validator_by_default_checks_against_the_applied_cooling(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """As ``./cave update`` calls it for a new release: the applied copies, which are cave/.applied
    under the working directory."""
    path, heating = _write(tmp_path, COSTED)
    monkeypatch.chdir(tmp_path)
    assert main([str(path), "--heating", str(heating)]) == 1  # no applied cooling.yaml
    assert '"bedroom" is not a cooled room: no cooling.yaml' in capsys.readouterr().err
    (tmp_path / "cave" / ".applied").mkdir(parents=True)
    _cooling(tmp_path, "bedroom", name="cave/.applied/cooling.yaml")
    assert main([str(path), "--heating", str(heating)]) == 0


def test_the_validator_reads_the_cooling_only_for_costs_that_count_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, heating = _write(tmp_path, VALID)
    missing = tmp_path / "missing.yaml"
    assert main([str(path), "--heating", str(heating), "--cooling", str(missing)]) == 0
    path, heating = _write(tmp_path, COSTED)
    assert main([str(path), "--heating", str(heating), "--cooling", str(missing)]) == 1
    assert capsys.readouterr().err.splitlines()[1] == (
        f"The cooled rooms cannot be checked against {missing}: the file {missing} does not exist."
    )


def test_the_validator_called_wrongly_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert main(["a", "b"]) == 2
    assert main(["a", "--cooling"]) == 2
    assert main(["a", "--cooling", "c", "--no-cooling"]) == 2
    assert main(["a", "--heating", "h", "--heating", "h"]) == 2
    assert capsys.readouterr().err.startswith(
        "Usage: python -m custom_components.cave_costs.validate"
    )


def test_the_ids_home_and_base_are_reserved_for_the_flat() -> None:
    assert errors(config_data(rooms=[{"id": "base", "name": "Keller"}])) == [
        'Room "base" (rooms[0]), field "id": "base" is reserved for the whole flat; choose '
        "another id."
    ]
    data = config_data()
    data["radiators"][0]["room"] = "base"
    found = parse_with({**HEATING_ROOMS, "base": "Keller"}, data)
    assert found == [
        'Radiator "living_window", field "room": "base" is reserved for the whole flat; give the '
        "room another id in heating.yaml."
    ]


def parse_with(rooms: dict[str, str], data: dict[str, Any]) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(data, rooms)
    return caught.value.errors


def test_an_outdoor_temperature_entity_is_an_entity_id_of_a_number() -> None:
    """Work package 28: ``outdoor_temperatures.entity`` names the entity whose state the heating
    weight uses instead of the table while it has a number (concept section 15.7)."""
    config = load(config_data(outdoor_temperatures={"entity": "sensor.outdoor_temperature"}))
    assert config.outdoor.entity == "sensor.outdoor_temperature"
    assert load(config_data()).outdoor.entity is None
    for wrong in ("weather.home", "outdoor", 5, "sensor.Outdoor"):
        assert errors(config_data(outdoor_temperatures={"entity": wrong})) == [
            'Field "outdoor_temperatures.entity": must be the entity ID of a sensor, number or '
            "input_number entity, such as sensor.outdoor_temperature, but is "
            + (f'"{wrong}"' if isinstance(wrong, str) else str(wrong))
            + "."
        ]


def test_the_applied_copy_takes_each_room_s_follows_away_from_the_applied_heating_yaml(
    tmp_path: Path,
) -> None:
    """The days-away calculator (concept section 15.7) reads ``follows_away`` (section 5.1) of
    the applied heating.yaml: ``false`` is kept, anything else is the default ``true``, as the
    heating's own validator allows nothing else."""
    from custom_components.cave_costs.const import APPLIED_FILE_PARTS, HEATING_APPLIED_PARTS
    from custom_components.cave_costs.runtime import read_applied

    heating = {
        "version": 1,
        "rooms": [
            {"id": "living_room", "name": "Wohnzimmer"},
            {"id": "bedroom", "name": "Schlafzimmer", "follows_away": False},
            {"id": "bathroom", "name": "Bad", "follows_away": True},
        ],
    }
    for parts, data in ((HEATING_APPLIED_PARTS, heating), (APPLIED_FILE_PARTS, config_data())):
        path = tmp_path.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data), encoding="utf-8")
    result = read_applied(tmp_path)
    assert result.errors == ()
    assert result.config is not None
    assert {room.id: room.follows_away for room in result.config.rooms} == {
        "living_room": True,
        "bedroom": False,
        "bathroom": True,
    }


def _radiator(**fields: Any) -> dict[str, Any]:
    data = config_data()
    data["radiators"][0].update(fields)
    return data


def _keyed(key: str) -> dict[str, Any]:
    data = config_data(radio={"driver": "qcaloric"})
    data["radiators"][0]["allocator"]["key"] = key
    return data


def _cooled(**fields: Any) -> dict[str, Any]:
    room = {"room": "bedroom", "energy": "sensor.unit_energy", "rated_input": "1.5"}
    return config_data(cooling={"rooms": [{**room, **fields}]})


def _priced(entity: str) -> dict[str, Any]:
    data = _cooled()
    data["cooling"]["price_entity"] = entity
    return data


@pytest.mark.parametrize(
    ("build", "value"),
    [
        (lambda v: _radiator(id=v), "living_window"),
        (lambda v: _radiator(room=v), "living_room"),
        (lambda v: config_data(rooms=[{"id": v, "name": "Flur", "area": 5}]), "hall"),
        (lambda v: config_data(outdoor_temperatures={"entity": v}), "sensor.outdoor"),
        (lambda v: config_data(outdoor_temperatures={"months": {v: {"mean": 3.5}}}), "2025-01"),
        (_keyed, "00112233445566778899AABBCCDDEEFF"),
        (lambda v: _cooled(room=v), "bedroom"),
        (lambda v: _cooled(energy=v), "sensor.unit_energy"),
        (lambda v: _cooled(outdoor_temperature=v), "sensor.unit_outdoor"),
        (_priced, "sensor.price"),
    ],
    ids=[
        "radiator_id",
        "radiator_room",
        "room_id",
        "outdoor_entity",
        "month",
        "radio_key",
        "cooled_room",
        "energy",
        "unit_outdoor",
        "price_entity",
    ],
)
def test_an_id_with_a_trailing_newline_is_refused(build: Any, value: str) -> None:
    """IDs, keys and months are matched as a whole: a value with a trailing newline is
    refused."""
    parse(build(value), HEATING_ROOMS)
    assert errors(build(f"{value}\n"))


def test_the_monthly_service_refuses_a_month_with_a_trailing_newline() -> None:
    import voluptuous as vol

    from custom_components.cave_costs.services import MONTHLY_SCHEMA

    assert MONTHLY_SCHEMA({"month": "2025-12", "units": 410})["month"] == "2025-12"
    with pytest.raises(vol.Invalid):
        MONTHLY_SCHEMA({"month": "2025-12\n", "units": 410})


# --- The owner's changes (work package 89, concept section 15.9) -------------------------------


def _changes(*entries: Any) -> dict[str, Any]:
    return config_data(changes=list(entries))


def _change(**fields: Any) -> dict[str, Any]:
    return {"date": "2026-11-02", "what": "A second thermostat", **fields}


def test_a_file_without_changes_has_none() -> None:
    assert load(config_data()).changes == ()
    assert load(config_data(changes=[])).changes == ()


def test_changes_are_kept_earliest_first_with_their_rooms_or_the_whole_flat() -> None:
    config = load(
        _changes(
            _change(date="2026-12-01", what="New schedule"),
            _change(date="2026-11-02", rooms=["bedroom", "living_room"]),
        )
    )
    assert [(c.day.isoformat(), c.what, c.rooms) for c in config.changes] == [
        ("2026-11-02", "A second thermostat", ("bedroom", "living_room")),
        ("2026-12-01", "New schedule", ()),
    ]


@pytest.mark.parametrize(
    ("entry", "field", "said"),
    [
        ({"what": "x"}, "date", "is required"),
        (_change(date="soon"), "date", "must be a date"),
        (_change(date=datetime(2026, 11, 2, 10, 0)), "date", "must be a day without a time"),
        ({"date": "2026-11-02"}, "what", "is required"),
        (_change(what="  "), "what", "one line that says what was changed"),
        (_change(what=12), "what", "one line that says what was changed"),
        (_change(what="one\ntwo"), "what", "must be one line"),
        (_change(what="a\ttab"), "what", "must be one line"),
        (_change(what="x" * 81), "what", "at most 80 characters, but has 81"),
        (_change(rooms=["kitchen"]), "rooms[0]", '"kitchen" is not a room of this file'),
        (_change(rooms=["living_room", 3]), "rooms[1]", "is not a room of this file"),
        (_change(rooms=[]), "rooms", "left out for the whole flat"),
        (_change(rooms="bedroom"), "rooms", "must be a list of rooms"),
        (_change(rooms=["bedroom", "bedroom"]), "rooms", '"bedroom": named twice'),
        (_change(room="bedroom"), "room", "is not a known field"),
    ],
)
def test_a_change_that_cannot_be_used_is_refused_by_its_field(
    entry: dict[str, Any], field: str, said: str
) -> None:
    found = errors(_changes(entry))
    assert len(found) == 1, found
    assert found[0].startswith(f'Change 1 (changes[0]), field "{field}": ')
    assert said in found[0]


def test_a_what_of_80_characters_is_kept() -> None:
    assert load(_changes(_change(what="x" * 80))).changes[0].what == "x" * 80


def test_a_room_without_a_radiator_is_refused() -> None:
    data = config_data(rooms=[{"id": "hall", "name": "Flur"}], changes=[_change(rooms=["hall"])])
    assert 'field "rooms[0]": "hall" is not a room of this file with a radiator' in errors(data)[0]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (["bedroom"], ["bedroom"]),
        (["bedroom"], None),
        (None, ["bedroom"]),
    ],
)
def test_a_room_named_twice_for_one_day_in_two_changes_is_refused(
    first: list[str] | None, second: list[str] | None
) -> None:
    def entry(rooms: list[str] | None) -> dict[str, Any]:
        return _change() if rooms is None else _change(rooms=rooms)

    found = errors(_changes(entry(first), entry(second)))
    assert len(found) == 1, found
    assert found[0].startswith('Change 2 (changes[1]), field "rooms": ')
    assert '"bedroom"' in found[0]


def test_two_changes_of_one_day_in_different_rooms_are_two_changes() -> None:
    config = load(_changes(_change(rooms=["bedroom"]), _change(rooms=["living_room"])))
    assert len(config.changes) == 2


def test_at_most_fifty_changes_are_kept() -> None:
    days = [date(2026, 1, 1) + timedelta(days=n) for n in range(51)]
    fifty = [_change(date=day.isoformat()) for day in days[:50]]
    assert len(load(_changes(*fifty)).changes) == 50
    assert errors(_changes(*[_change(date=day.isoformat()) for day in days])) == [
        'Field "changes": lists 51 changes; at most 50 are kept.'
    ]
