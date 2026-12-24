"""The block ``leaving_note`` of heating.yaml (work package 90, concept section 5.1), each error
named by its field."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from custom_components.cave_heating.leaving import Also, LeavingConfig
from custom_components.cave_heating.schema import ConfigError, parse

PHONE = "device_tracker.phone"


def _config(block: Any = None, **fields: Any) -> dict[str, Any]:
    made = {
        "version": 1,
        "presence": [PHONE],
        "rooms": [{"id": "room_a", "name": "Room A", "trvs": [{"entity": "climate.room_a"}]}],
        "leaving_note": {} if block is None else block,
    }
    return made | fields


def _block(block: Any = None, **fields: Any) -> LeavingConfig:
    parsed = parse(_config(block, **fields)).leaving_note
    assert parsed is not None
    return parsed


def _errors(block: Any = None, **fields: Any) -> list[str]:
    with pytest.raises(ConfigError) as caught:
        parse(_config(block, **fields))
    return caught.value.errors


def test_a_file_without_the_block_has_none() -> None:
    config = _config()
    del config["leaving_note"]
    assert parse(config).leaving_note is None


def test_an_empty_block_takes_every_default() -> None:
    assert _block() == LeavingConfig(
        after=timedelta(minutes=10),
        only_when_cold=False,
        machines=True,
        also=(),
        recipients=(),
    )


def test_after_is_the_away_delay_where_that_is_shorter() -> None:
    assert _block(away_delay="00:04:00").after == timedelta(minutes=4)


def test_every_key() -> None:
    assert _block(
        {
            "after": 10,
            "only_when_cold": True,
            "machines": False,
            "also": [{"entity": "media_player.tv", "name": "TV"}],
            "recipients": ["notify.mobile_app_a"],
        }
    ) == LeavingConfig(
        after=timedelta(seconds=10),
        only_when_cold=True,
        machines=False,
        also=(Also("media_player.tv", "TV"),),
        recipients=("notify.mobile_app_a",),
    )


def test_after_as_long_as_the_away_delay() -> None:
    assert _block({"after": "00:30:00"}).after == timedelta(minutes=30)


def _also(entity: str = "switch.iron", name: str = "Iron") -> dict[str, str]:
    return {"entity": entity, "name": name}


@pytest.mark.parametrize(
    ("block", "field"),
    [
        (7, "leaving_note"),
        ({"later": 1}, "leaving_note.later"),
        ({"after": 9}, "leaving_note.after"),
        ({"after": "00:31:00"}, "leaving_note.after"),
        ({"only_when_cold": "yes"}, "leaving_note.only_when_cold"),
        ({"machines": 1}, "leaving_note.machines"),
        ({"also": _also()}, "leaving_note.also"),
        ({"also": [_also(f"switch.s{n}") for n in range(11)]}, "leaving_note.also"),
        ({"also": [_also("light.lamp")]}, "leaving_note.also[0].entity"),
        ({"also": [_also("switch.cave_window_reminder")]}, "leaving_note.also[0].entity"),
        ({"also": [_also(), _also()]}, "leaving_note.also[1].entity"),
        ({"also": [_also(name="x" * 41)]}, "leaving_note.also[0].name"),
        ({"also": [{"entity": "switch.iron"}]}, "leaving_note.also[0].name"),
        ({"also": [_also() | {"state": "on"}]}, "leaving_note.also[0].state"),
        ({"recipients": "notify.a"}, "leaving_note.recipients"),
    ],
)
def test_what_is_refused_names_its_field(block: Any, field: str) -> None:
    assert [error for error in _errors(block) if field in error], _errors(block)


def test_the_block_needs_presence() -> None:
    config = _config()
    del config["presence"]
    with pytest.raises(ConfigError) as caught:
        parse(config)
    assert any("leaving_note" in error and "presence" in error for error in caught.value.errors)
