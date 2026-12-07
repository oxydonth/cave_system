"""The keys of concept section 5.8 in heating.yaml: ``insights``, the room key
``window_detection`` and the timing value ``insights_day``, validated with each error named by its
field."""

from __future__ import annotations

from datetime import time, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.insights import InsightsConfig
from custom_components.cave_heating.schema import ConfigError, HeatingConfig, parse
from custom_components.cave_heating.validate import main

DETECTION = "binary_sensor.bad_heizung_open_window_detected"


def _room(**fields: Any) -> dict[str, Any]:
    return {"id": "bathroom", "name": "Bad", "trvs": [{"entity": "climate.bad"}], **fields}


def _config(*, room: dict[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [room or _room()], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def test_a_file_without_the_new_keys_is_as_before() -> None:
    config = parse(_config())
    assert config.insights is None
    assert config.rooms[0].window_detection == ()
    assert config.timing.insights_day == timedelta(hours=24)
    assert config == HeatingConfig(rooms=config.rooms)


def test_an_empty_block_takes_every_default() -> None:
    assert parse(_config(insights={})).insights == InsightsConfig(True, time(8, 0))
    assert InsightsConfig() == InsightsConfig(summary=True, summary_time=time(8, 0))


def test_a_null_block_is_no_block() -> None:
    assert parse(_config(insights=None)).insights is None


def test_every_key_is_read() -> None:
    config = parse(
        _config(
            room=_room(window_detection=DETECTION, windows=["binary_sensor.bad_fenster"]),
            insights={"summary": False, "summary_time": "18:30"},
            timing={"insights_day": 60},
        )
    )
    assert config.insights == InsightsConfig(summary=False, summary_time=time(18, 30))
    assert config.rooms[0].window_detection == (DETECTION,)
    assert config.rooms[0].windows == ("binary_sensor.bad_fenster",)
    assert config.timing.insights_day == timedelta(seconds=60)
    assert ("binary_sensor.bad_heizung_open_window_detected", "window_detection[0]") in list(
        config.rooms[0].entities()
    ), "a missing detection entity is reported as any configured entity is (section 5.4)"


def test_window_detection_takes_a_list_and_input_booleans() -> None:
    config = parse(
        _config(room=_room(window_detection=[DETECTION, "input_boolean.bad_lueften"]), insights={})
    )
    assert config.rooms[0].window_detection == (DETECTION, "input_boolean.bad_lueften")


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"insights": []},
            'Field "insights": must be a mapping of keys to values, but is [].',
        ),
        (
            {"insights": {"weekly": True}},
            'Field "insights.weekly": is not a known field; the known fields are: summary, '
            "summary_time.",
        ),
        (
            {"insights": {"summary": "yes"}},
            'Field "insights.summary": must be true or false, but is "yes".',
        ),
        *(
            (
                {"insights": {"summary_time": value}},
                'Field "insights.summary_time": must be a time of day such as "08:00" '
                f"(hours:minutes, from 00:00 to 23:59), but is {shown}.",
            )
            for value, shown in (
                ("8:00", '"8:00"'),
                ("24:00", '"24:00"'),
                ("08:60", '"08:60"'),
                ("08:00:00", '"08:00:00"'),
                (480, "480"),
            )
        ),
        (
            {"insights": {}, "timing": {"insights_day": 29}},
            'Field "timing.insights_day": must be at least 30 seconds, but is 29.',
        ),
        (
            {"insights": {}, "timing": {"insights_day": "soon"}},
            'Field "timing.insights_day": must be a duration such as "00:05:00" '
            '(hours:minutes:seconds) or a number of seconds, but is "soon".',
        ),
    ],
)
def test_wrong_insights_keys_name_the_field(fields: dict[str, Any], message: str) -> None:
    assert _errors(**fields) == [message]


@pytest.mark.parametrize(
    ("room", "message"),
    [
        (
            _room(window_detection="sensor.bad_window"),
            'Room "bathroom" (rooms[0]), field "window_detection[0]": must be an entity of the '
            'domain binary_sensor or input_boolean, but is "sensor.bad_window".',
        ),
        (
            _room(window_detection=[DETECTION, DETECTION]),
            f'Room "bathroom" (rooms[0]), field "window_detection[1]": "{DETECTION}" is listed '
            "twice.",
        ),
        (
            _room(window_detection=[DETECTION], windows=[DETECTION]),
            f'Room "bathroom" (rooms[0]), field "window_detection[0]": "{DETECTION}" is listed '
            "under windows already: an entity under windows pauses the heating, one under "
            "window_detection only counts for the insights, so name it in one of the two.",
        ),
    ],
)
def test_wrong_window_detection_names_the_room_and_field(
    room: dict[str, Any], message: str
) -> None:
    assert _errors(room=room, insights={}) == [message]


def test_window_detection_needs_insights_or_preheat() -> None:
    """Read by the insights and, since work package 38, by the pre-heat (concept section 5.9)."""
    assert _errors(room=_room(window_detection=DETECTION)) == [
        'Room "bathroom" (rooms[0]), field "window_detection": is read by the heating insights '
        'and the pre-heat only, neither of which is configured: add "insights: {}" or '
        '"preheat: {}", or remove window_detection.'
        'and the window reminder only, neither of which is configured: add "insights: {}" or '
        '"window_reminder: {}", or remove window_detection.'
    ]


def test_the_validator_accepts_the_keys_and_reports_a_wrong_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = tmp_path / "good.yaml"
    good.write_text(
        yaml.safe_dump(_config(room=_room(window_detection=DETECTION), insights={})),
        encoding="utf-8",
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(_config(insights={"summary_time": "25:00"})), encoding="utf-8")
    assert main([str(good)]) == 0
    assert main([str(bad)]) == 1
    assert "insights.summary_time" in capsys.readouterr().err
