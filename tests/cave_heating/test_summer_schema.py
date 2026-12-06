"""The keys of concept section 5.7 in heating.yaml: ``outdoor_temperature``, ``summer`` and the
timing values ``summer_day`` and ``outdoor_stale``, validated with each error named by its field."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.schema import ConfigError, HeatingConfig, Timing, parse
from custom_components.cave_heating.summer import SummerConfig
from custom_components.cave_heating.validate import main

ROOM = {"id": "living_room", "name": "Wohnzimmer", "trvs": [{"entity": "climate.a"}]}


def _config(**fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [ROOM], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def test_a_file_without_the_new_keys_is_as_before() -> None:
    config = parse(_config())
    assert (config.outdoor_temperature, config.summer) == (None, None)
    assert (config.timing.summer_day, config.timing.outdoor_stale) == (
        timedelta(hours=24),
        timedelta(hours=3),
    )
    # Every field of the configuration that existed before keeps its value.
    assert config == HeatingConfig(rooms=config.rooms)


def test_every_key_is_read() -> None:
    config = parse(
        _config(
            outdoor_temperature="weather.cave_outdoor",
            summer={
                "summer_from": 15.5,
                "summer_days": 4,
                "heating_below": 12,
                "heating_days": 1,
                "min_coverage": 0.5,
                "missing_days": 2,
                "forecast_days": 1,
            },
            timing={"summer_day": 30, "outdoor_stale": "01:30:00"},
        )
    )
    assert config.outdoor_temperature == "weather.cave_outdoor"
    assert config.summer == SummerConfig(
        summer_from=15.5,
        summer_days=4,
        heating_below=12.0,
        heating_days=1,
        min_coverage=0.5,
        missing_days=2,
        forecast_days=1,
    )
    assert config.timing.summer_day == timedelta(seconds=30)
    assert config.timing.outdoor_stale == timedelta(minutes=90)


def test_an_empty_summer_block_means_every_default_and_null_means_none() -> None:
    config = parse(_config(outdoor_temperature="sensor.balkon_temperature", summer={}))
    assert config.summer == SummerConfig()
    config = parse(_config(outdoor_temperature="sensor.balkon_temperature", summer=None))
    assert config.summer is None


def test_an_outdoor_temperature_alone_is_valid() -> None:
    config = parse(_config(outdoor_temperature="sensor.balkon_temperature"))
    assert (config.outdoor_temperature, config.summer) == ("sensor.balkon_temperature", None)


def test_summer_without_outdoor_temperature_is_refused() -> None:
    (error,) = _errors(summer={})
    assert error.startswith('Field "summer": needs outdoor_temperature')


@pytest.mark.parametrize(
    "value", ["climate.wohnzimmer", "input_number.outdoor", "number.x", "temperature", 5]
)
def test_an_outdoor_temperature_that_is_neither_weather_nor_sensor_is_refused(value: Any) -> None:
    (error,) = _errors(outdoor_temperature=value)
    assert error.startswith('Field "outdoor_temperature": must be')
    assert "weather or sensor" in error or "entity ID" in error


@pytest.mark.parametrize(
    ("summer", "field"),
    [
        ({"summer_from": 14.0}, "summer.heating_below"),  # equal to the default heating_below
        ({"heating_below": 16.0}, "summer.heating_below"),  # equal to the default summer_from
        ({"summer_from": 12.0, "heating_below": 13.0}, "summer.heating_below"),
    ],
)
def test_heating_below_not_lower_than_summer_from_is_refused(
    summer: dict[str, Any], field: str
) -> None:
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer=summer)
    assert error.startswith(f'Field "{field}": must be lower than summer.summer_from')


@pytest.mark.parametrize("key", ["summer_days", "heating_days", "missing_days"])
@pytest.mark.parametrize("value", [0, -1, 1.5, True, "3"])
def test_a_number_of_days_below_1_or_not_whole_is_refused(key: str, value: Any) -> None:
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer={key: value})
    span = "at least 1" if key == "missing_days" else "from 1 to 7"
    assert error.startswith(f'Field "summer.{key}": must be a whole number of days {span}')


@pytest.mark.parametrize("key", ["summer_days", "heating_days"])
def test_a_streak_longer_than_the_days_kept_is_refused(key: str) -> None:
    """The notification names the days of the streak, from the last seven days kept (S9)."""
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer={key: 8})
    assert error == f'Field "summer.{key}": must be a whole number of days from 1 to 7, but is 8.'
    config = parse(_config(outdoor_temperature="weather.cave_outdoor", summer={key: 7}))
    assert config.summer is not None
    assert getattr(config.summer, key) == 7


@pytest.mark.parametrize("value", [-1, 3, 1.5, True, "2", None])
def test_forecast_days_outside_none_to_two_is_refused(value: Any) -> None:
    """S10: Met.no's hourly forecast reaches the running day and the next, no third day."""
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer={"forecast_days": value})
    assert error.startswith(
        'Field "summer.forecast_days": must be a whole number of days from 0 to 2 (0 uses no '
        "forecast)"
    )


@pytest.mark.parametrize("value", [0, 1, 2])
def test_forecast_days_from_none_to_two_is_valid(value: int) -> None:
    config = parse(
        _config(outdoor_temperature="weather.cave_outdoor", summer={"forecast_days": value})
    )
    assert config.summer == SummerConfig(forecast_days=value)


def test_the_forecast_is_used_for_two_days_by_default() -> None:
    config = parse(_config(outdoor_temperature="weather.cave_outdoor", summer={}))
    assert config.summer is not None
    assert config.summer.forecast_days == 2


def test_missing_days_may_be_more_than_seven() -> None:
    config = parse(_config(outdoor_temperature="weather.cave_outdoor", summer={"missing_days": 30}))
    assert config.summer is not None
    assert config.summer.missing_days == 30


@pytest.mark.parametrize("value", [29, "00:00:29", 0.5])
def test_a_summer_day_shorter_than_thirty_seconds_is_refused(value: Any) -> None:
    (error,) = _errors(timing={"summer_day": value})
    assert error.startswith('Field "timing.summer_day": must be at least 30 seconds, but is')
    config = parse(_config(timing={"summer_day": 30}))
    assert config.timing.summer_day == timedelta(seconds=30)


@pytest.mark.parametrize("value", [0.49, 1.01, 0, "0.75", None, float("nan")])
def test_min_coverage_outside_half_to_one_is_refused(value: Any) -> None:
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer={"min_coverage": value})
    assert error.startswith('Field "summer.min_coverage": must be a share of the day from 0.5 to 1')


@pytest.mark.parametrize("value", [0.5, 1, 0.75])
def test_min_coverage_from_half_to_one_is_valid(value: float) -> None:
    config = parse(
        _config(outdoor_temperature="weather.cave_outdoor", summer={"min_coverage": value})
    )
    assert config.summer is not None
    assert config.summer.min_coverage == value


@pytest.mark.parametrize("value", [41, -31, "16", float("inf"), True])
def test_a_threshold_that_is_no_plausible_daily_mean_is_refused(value: Any) -> None:
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer={"summer_from": value})
    assert error.startswith('Field "summer.summer_from": must be a daily mean outdoor temperature')


def test_an_unknown_key_in_summer_is_refused() -> None:
    (error,) = _errors(outdoor_temperature="weather.cave_outdoor", summer={"summer_form": 16})
    assert error.startswith('Field "summer.summer_form": is not a known field')


def test_summer_must_be_a_mapping() -> None:
    errors = _errors(outdoor_temperature="weather.cave_outdoor", summer=True)
    assert errors == ['Field "summer": must be a mapping of keys to values, but is True.']


@pytest.mark.parametrize("key", ["summer_day", "outdoor_stale"])
@pytest.mark.parametrize("value", [0, "00:00:00", -5, "a day"])
def test_the_timing_values_must_be_positive_durations(key: str, value: Any) -> None:
    (error,) = _errors(timing={key: value})
    assert error.startswith(f'Field "timing.{key}": must be')
    assert Timing().summer_day == timedelta(hours=24)


def test_every_problem_is_reported_at_once() -> None:
    errors = _errors(
        outdoor_temperature="climate.x",
        summer={"summer_days": 0, "min_coverage": 2},
        timing={"outdoor_stale": 0},
    )
    fields = sorted(error.split('"')[1] for error in errors)
    assert fields == [
        "outdoor_temperature",
        "summer.min_coverage",
        "summer.summer_days",
        "timing.outdoor_stale",
    ]


def test_the_validator_accepts_a_file_with_the_summer_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "heating.yaml"
    path.write_text(
        yaml.safe_dump(_config(outdoor_temperature="weather.cave_outdoor", summer={})),
        encoding="utf-8",
    )
    assert main([str(path)]) == 0
    path.write_text(yaml.safe_dump(_config(summer={"summer_days": 0})), encoding="utf-8")
    assert main([str(path)]) == 1
    err = capsys.readouterr().err
    assert 'Field "summer": needs outdoor_temperature' in err
    assert 'Field "summer.summer_days"' in err
