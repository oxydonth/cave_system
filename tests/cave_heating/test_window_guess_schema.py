"""The guess's keys of concept section 5.10 in heating.yaml (W13 to W15): ``guess``,
``guess_fall``, ``guess_within`` and ``guess_recover`` in the ``window_reminder:`` block, and
``window_reminder`` in a watched room's entry, validated as ``./cave apply`` does, with each error
named by its field."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

from custom_components.cave_heating.schema import ConfigError, parse
from custom_components.cave_heating.validate import main
from custom_components.cave_heating.window_reminder import WindowReminderConfig

ROOM = {
    "id": "bathroom",
    "name": "Bad",
    "trvs": [{"entity": "climate.bad"}],
    "temperature_sensor": "sensor.bad_temperature",
    "humidity_sensor": "sensor.bad_humidity",
}
HALLWAY = {
    "id": "hallway",
    "name": "Flur",
    "temperature_sensor": "sensor.flur_temperature",
    "humidity_sensor": "sensor.flur_humidity",
}


def _config(**fields: Any) -> dict[str, Any]:
    return {"version": 1, "rooms": [ROOM], **fields}


def _errors(**fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(**fields))
    return caught.value.errors


def _guess(**fields: Any) -> list[str]:
    return _errors(window_reminder=fields)


def test_the_guess_is_off_by_default_and_on_with_its_defaults() -> None:
    off = parse(_config(window_reminder={})).window_reminder
    assert off is not None
    assert off.guess is False
    on = parse(_config(window_reminder={"guess": True})).window_reminder
    assert on == WindowReminderConfig(
        guess=True, guess_fall=1.1, guess_within=timedelta(minutes=90), guess_recover=0.3
    )
    assert parse(_config(window_reminder={"guess": False})).window_reminder == off


def test_every_key_of_the_guess_is_read_at_its_bounds() -> None:
    low = parse(
        _config(
            window_reminder={
                "guess": True,
                "guess_fall": 0.3,
                "guess_within": "00:10:00",
                "guess_recover": 0.1,
            }
        )
    ).window_reminder
    assert low is not None
    assert (low.guess_fall, low.guess_within, low.guess_recover) == (
        0.3,
        timedelta(minutes=10),
        0.1,
    )
    high = parse(
        _config(
            window_reminder={
                "guess": True,
                "guess_fall": 5,
                "guess_within": 14400,
                "guess_recover": 3,
            }
        )
    ).window_reminder
    assert high is not None
    assert (high.guess_fall, high.guess_within, high.guess_recover) == (
        5.0,
        timedelta(hours=4),
        3.0,
    )


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        (
            {"guess": "yes"},
            'Field "window_reminder.guess": must be true or false, but is "yes".',
        ),
        *(
            (
                {"guess": True, "guess_fall": raw},
                'Field "window_reminder.guess_fall": must be a change of the dew point in K from '
                f"0.3 to 5, but is {shown}.",
            )
            for raw, shown in ((0.29, "0.29"), (5.1, "5.1"), ("1", '"1"'), (True, "True"))
        ),
        *(
            (
                {"guess": True, "guess_recover": raw},
                'Field "window_reminder.guess_recover": must be a change of the dew point in K '
                f"from 0.1 to 3, but is {shown}.",
            )
            for raw, shown in ((0.09, "0.09"), (3.01, "3.01"), (None, "None"))
        ),
        *(
            (
                {"guess": True, "guess_within": raw},
                'Field "window_reminder.guess_within": must be from 10 minutes to 4 hours '
                f'("00:10:00" to "04:00:00"), but is {shown}.',
            )
            for raw, shown in (("00:09:59", '"00:09:59"'), ("04:00:01", '"04:00:01"'), (599, "599"))
        ),
        (
            {"guess": True, "guess_within": "soon"},
            'Field "window_reminder.guess_within": must be a duration such as "00:05:00" '
            '(hours:minutes:seconds) or a number of seconds, but is "soon".',
        ),
    ],
)
def test_a_wrong_value_names_its_field(fields: dict[str, Any], message: str) -> None:
    assert _guess(**fields) == [message]


@pytest.mark.parametrize("key", ["guess_fall", "guess_within", "guess_recover"])
@pytest.mark.parametrize("guess", [None, False])
def test_a_key_of_the_guess_without_guess_true_is_refused(key: str, guess: bool | None) -> None:
    block: dict[str, Any] = {key: {"guess_within": "01:00:00"}.get(key, 1.0)}
    if guess is not None:
        block["guess"] = guess
    assert _guess(**block) == [
        f'Field "window_reminder.{key}": is a setting of the guess from the room sensor, which is '
        f'off: add "guess: true" or remove {key}.'
    ]


def test_a_watched_rooms_window_reminder_is_read_with_the_block() -> None:
    config = parse(
        _config(
            window_reminder={"guess": True},
            watched_rooms=[
                {**HALLWAY, "window_reminder": False},
                {**HALLWAY, "id": "x", "humidity_sensor": "sensor.x"},
            ],
        )
    )
    assert [room.window_reminder for room in config.watched_rooms] == [False, True]
    # With the block but without the guess it is allowed too: it governs only the guess.
    config = parse(
        _config(window_reminder={}, watched_rooms=[{**HALLWAY, "window_reminder": False}])
    )
    assert config.watched_rooms[0].window_reminder is False


def test_a_watched_rooms_window_reminder_without_the_block_or_not_a_boolean_is_refused() -> None:
    at = 'Watched room "hallway" (watched_rooms[0]), field "window_reminder": '
    assert _errors(watched_rooms=[{**HALLWAY, "window_reminder": False}]) == [
        f"{at}is a setting of the window reminder, which is not configured: add "
        '"window_reminder: {}" or remove the room\'s window_reminder.'
    ]
    assert _errors(window_reminder={}, watched_rooms=[{**HALLWAY, "window_reminder": "no"}]) == [
        f'{at}must be true or false, but is "no".'
    ]


def test_the_owners_home_is_valid_through_cave_apply(tmp_path: Path, capsys: Any) -> None:
    """Decision 1 of 16 December 2026: the guess on, the hallway left out. ``./cave apply`` runs
    this validator."""
    path = tmp_path / "heating.yaml"
    path.write_text(
        yaml.safe_dump(
            _config(
                window_reminder={"guess": True},
                watched_rooms=[{**HALLWAY, "window_reminder": False}],
            )
        ),
        encoding="utf-8",
    )
    assert main([str(path)]) == 0
    path.write_text(yaml.safe_dump(_config(window_reminder={"guess_fall": 9})), encoding="utf-8")
    assert main([str(path)]) == 1
    assert 'Field "window_reminder.guess_fall"' in capsys.readouterr().err


def test_the_keys_of_the_door_rule_have_defaults_bounds_and_errors() -> None:
    on = parse(_config(window_reminder={"guess": True})).window_reminder
    assert on is not None
    assert (on.guess_baseline, on.guess_below, on.guess_deep) == (timedelta(hours=2), 0.3, 2.5)
    low = parse(
        _config(
            window_reminder={
                "guess": True,
                "guess_baseline": "00:10:00",
                "guess_below": 0.1,
                "guess_deep": 1,
            }
        )
    ).window_reminder
    assert low is not None
    assert (low.guess_baseline, low.guess_below, low.guess_deep) == (
        timedelta(minutes=10),
        0.1,
        1.0,
    )
    assert _guess(guess=True, guess_baseline="04:00:01") == [
        'Field "window_reminder.guess_baseline": must be from 10 minutes to 4 hours '
        '("00:10:00" to "04:00:00"), but is "04:00:01".'
    ]
    assert len(_guess(guess=True, guess_below=0.05)) == 1
    assert len(_guess(guess=True, guess_deep=10.5)) == 1
    assert len(_guess(guess_deep=2.5)) == 1  # only with guess: true
