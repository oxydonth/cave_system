"""What the diagnostics download leaves out (``diagnostics.py``), on the controller's state as
``HeatingRuntime.diagnostics`` gives it: each left-out value reads the same whatever it holds,
``None`` and an empty value included, and the rest is kept as it is.

The whole download in each home mode is tested with Home Assistant in ``test_holiday_ha.py``,
the pre-heat's warm-ups in ``tests/fritz_home/test_preheat.py``."""

from __future__ import annotations

import copy
import json
from functools import partial
from typing import Any, cast

import pytest

from custom_components.cave_heating import diagnostics
from custom_components.cave_heating.builtin_features import (
    HolidayFeature,
    MouldFeature,
    ReminderFeature,
)
from custom_components.cave_heating.days_off import DaysOffConfig
from custom_components.cave_heating.features import Feature
from custom_components.cave_heating.home_features import OutdoorFeature, SummerFeature
from custom_components.cave_heating.preheat import Result
from custom_components.cave_heating.room_features import PreheatFeature
from custom_components.cave_heating.schema import HeatingConfig

REDACTED = "**REDACTED**"
LIVING = "living_room"
TRV = "climate.living_trv"
NO_HEAT_DAYS = dict.fromkeys(("last_shown", "late_shown", "probe_due", "probed_on"), "2030-01-07")


def redacted(data: dict[str, Any]) -> dict[str, Any]:
    """``data`` as the download shows it: some features say themselves what is seen of them."""
    config = HeatingConfig(days_off=DaysOffConfig() if "days_off" in data else None)
    features: list[Feature[Any]] = [
        kind(cast(Any, None))
        for kind in (
            ReminderFeature,
            PreheatFeature,
            MouldFeature,
            HolidayFeature,
        )
    ]
    own = {
        str(feature.key): partial(feature.download, str(feature.key), config=config)
        for feature in features
        if feature.key in data
    }
    return diagnostics.redacted(data, own)


def warmup(**fields: Any) -> dict[str, Any]:
    """A warm-up as the pre-heat stores it."""
    return {
        "start": "2030-01-08T06:59:00+00:00",
        "comfort_start": "2030-01-08T07:00:00+00:00",
        "t0": 19.0,
        "comfort": 21.0,
        "came_home": False,
        "confirmed": "2030-01-08T06:59:10+00:00",
        "first_rise": "2030-01-08T07:10:00+00:00",
        "outdoor": [7200.0, 3600.0],
        "flags": [],
        "ended": "2030-01-08T08:00:00+00:00",
        "reached": "2030-01-08T08:00:00+00:00",
        "result": "sample",
        **fields,
    }


def state() -> dict[str, Any]:
    """The controller's state with every part the download changes, and parts it keeps."""
    return {
        "loaded": True,
        "version": "abc123",
        "home": {
            "mode": "auto",
            "away_temperature": 16.0,
            "nobody_home_since": None,
            "presence": {"person.max": "home"},
            "set_by": "hand",
            "held": False,
            "held_season": None,
        },
        "occupied": True,
        "summer": {"season": "heating"},
        "preheat": {
            "switch": True,
            "rooms": {
                LIVING: {
                    "warmups": [warmup()],
                    "samples": [warmup(came_home=True, comfort_start=None)],
                    "running": warmup(),
                    "run": {
                        "comfort_start": "2030-01-08T07:00:00+00:00",
                        "started": "2030-01-08T06:00:00+00:00",
                        "probe": False,
                    },
                    "own": {"start": 1380, "end": 300, **NO_HEAT_DAYS},
                    "other": {"start": 720, "end": 780, **NO_HEAT_DAYS},
                    "day": "2030-01-08",
                    "day_hist": {"20": 5466.7},
                    "window_at": None,
                    "comfort_since": None,
                    "sample_starts": [],
                    "shortfalls": [2.0],
                }
            },
            "proofs": [],
            "home_next": None,
            "home_next_basis": None,
            "home_probed_on": None,
        },
        "mould": {
            "switch": True,
            "temperature": 16.0,
            "rooms": {
                LIVING: {
                    "level": "high",
                    "known_at": "2030-01-08T07:00:00+00:00",
                    "high_since": None,
                    "alerted": True,
                    "text": "Air the room.",
                    "title": None,
                    "needs_protection": False,
                }
            },
        },
        "window_reminder": {
            "switch": True,
            "away_noted": None,
            "contacts": {},
            "openings": {},
            "detected": {},
        },
        "holiday": {
            "temperature": 8.0,
            "warmup": True,
            "warmup_lead": 7200.0,
            "unread_since": "2030-01-06T07:00:00+00:00",
            "armed": False,
            "start": None,
            "end": None,
            "calendar": None,
            "title": None,
            "spans": [],
            "done": [],
            "told": [],
            "entered": [],
            "begun": [],
        },
        "rooms": {
            LIVING: {
                "decision": {
                    "target": 21.0,
                    "preset": "comfort",
                    "reason": "comfort",
                    "heating": True,
                },
                "state": {
                    "mode": "heat",
                    "comfort_temperature": 21.0,
                    "hand": {
                        "kind": "override",
                        "target": 22.0,
                        "preset": "none",
                        "since": None,
                        "until": "2030-01-08T09:00:00+00:00",
                        "waiting_for_home": False,
                    },
                },
                "sensor_correction": {
                    "last_target": 21.0,
                    "state": "active",
                    "holding": None,
                    "offset": 1.0,
                    "before_setback": 2.0,
                    "turn": {"until": "2030-01-08T06:00:00+00:00", "first": [16.0, 1.0]},
                    "full_warmup": {
                        "held": 2.5,
                        "lowered": True,
                        "full_report": "2030-01-08T06:00:00+00:00",
                        "paused_until": None,
                    },
                },
                "thermostats": {
                    TRV: {
                        "status": "ok",
                        "want": {"heat": True, "target": 21.0},
                        "queue": [21.0],
                        "last_confirmed": 19.0,
                    }
                },
                "problems": [],
            }
        },
    }


# Every value the download leaves out, by its path in the state.
LEFT_OUT: list[tuple[str | int, ...]] = [
    ("home", "mode"),
    ("home", "nobody_home_since"),
    ("home", "presence"),
    ("home", "set_by"),
    ("home", "held"),
    ("home", "held_season"),
    ("occupied",),
    *[("window_reminder", key) for key in ("away_noted", "openings", "detected")],
    *[
        ("holiday", key)
        for key in (
            *("armed", "start", "end", "spans", "done", "told", "entered", "begun"),
            *("calendar", "title"),
        )
    ],
    ("rooms", LIVING, "decision", "target"),
    ("rooms", LIVING, "decision", "preset"),
    ("rooms", LIVING, "decision", "reason"),
    ("rooms", LIVING, "sensor_correction", "holding"),
    ("rooms", LIVING, "sensor_correction", "before_setback"),
    ("rooms", LIVING, "sensor_correction", "last_target"),
    ("rooms", LIVING, "sensor_correction", "turn"),
    *[
        ("rooms", LIVING, "sensor_correction", "full_warmup", key)
        for key in ("lowered", "full_report", "paused_until")
    ],
    ("rooms", LIVING, "thermostats", TRV, "want", "target"),
    ("rooms", LIVING, "thermostats", TRV, "queue"),
    ("rooms", LIVING, "thermostats", TRV, "last_confirmed"),
    *[("rooms", LIVING, "state", "hand", key) for key in ("since", "until", "waiting_for_home")],
    *[
        ("preheat", "rooms", LIVING, key)
        for key in ("day_hist", "window_at", "comfort_since", "sample_starts")
    ],
    ("preheat", "rooms", LIVING, "run", "started"),
    *[
        ("preheat", "rooms", LIVING, which, key)
        for which in ("own", "other")
        for key in NO_HEAT_DAYS
    ],
    *[("preheat", key) for key in ("proofs", "home_next", "home_next_basis", "home_probed_on")],
    *[
        ("preheat", "rooms", LIVING, *where, key)
        for where in (("warmups", 0), ("samples", 0), ("running",))
        for key in (
            *("came_home", "comfort_start", "start", "ended", "confirmed", "first_rise"),
            "outdoor",
        )
    ],
]
# What each of them may hold: nothing, an empty value, false, a moment, a mode, a reading.
VALUES: list[Any] = [
    None,
    "",
    False,
    True,
    0,
    [],
    {},
    "2030-01-08T12:00:00+00:00",
    "away",
    "holiday",
    "warmup",
    ["2030-01-09T12:00:00+00:00", "2030-01-11T15:00:00+00:00"],
    {"person.max": "not_home"},
]


def put(data: dict[str, Any], path: tuple[str | int, ...], value: Any) -> dict[str, Any]:
    changed = copy.deepcopy(data)
    place: Any = changed
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = value
    return changed


def get(data: Any, path: tuple[str | int, ...]) -> Any:
    for key in path:
        data = data[key]
    return data


@pytest.mark.parametrize("path", LEFT_OUT, ids=lambda path: ".".join(map(str, path)))
def test_a_left_out_value_reads_the_same_whatever_it_holds(path: tuple[str | int, ...]) -> None:
    shown = {json.dumps(redacted(put(state(), path, value)), sort_keys=True) for value in VALUES}
    assert len(shown) == 1, "the download tells the values apart"
    assert get(redacted(state()), path) == REDACTED


def test_the_rest_is_kept_as_it_is_and_the_state_is_not_changed() -> None:
    original = state()
    shown = redacted(original)
    assert original == state(), "the controller's own state stays as it is"
    expected = original
    for path in LEFT_OUT:
        expected = put(expected, path, REDACTED)
    for path in WARMUPS:  # of the moment only whether there is one
        expected = put(expected, (*path, "reached"), True)
    assert shown == expected
    # Among what is kept: the room's own mode, the override's preset, the pre-heat's comfort
    # start, the override's target, what each thermostat is asked to do and the settings.
    living = shown["rooms"][LIVING]
    assert living["state"]["mode"] == "heat"
    assert living["state"]["hand"]["preset"] == "none"
    assert living["decision"]["heating"] is True
    assert living["state"]["hand"]["target"] == 22.0
    assert living["state"]["comfort_temperature"] == 21.0
    assert living["sensor_correction"]["offset"] == 1.0
    assert living["sensor_correction"]["full_warmup"]["held"] == 2.5
    assert living["thermostats"][TRV]["want"]["heat"] is True
    assert living["thermostats"][TRV]["status"] == "ok"
    assert shown["preheat"]["rooms"][LIVING]["run"]["comfort_start"] == "2030-01-08T07:00:00+00:00"
    assert shown["holiday"]["temperature"] == 8.0
    assert shown["home"]["away_temperature"] == 16.0


def test_parts_that_are_not_configured_stay_none() -> None:
    """Without a holiday, a window reminder, a pre-heat or a correction the parts are ``None``,
    a setting that the download keeps; a room without a decision yet keeps ``None`` as well."""
    data = state() | {"holiday": None, "window_reminder": None, "preheat": None}
    data["rooms"][LIVING] |= {"decision": None, "sensor_correction": None}
    data["rooms"][LIVING]["state"]["hand"] = None
    shown = redacted(data)
    assert shown["holiday"] is shown["window_reminder"] is shown["preheat"] is None
    assert shown["rooms"][LIVING]["decision"] is None
    assert shown["rooms"][LIVING]["sensor_correction"] is None
    json.dumps(shown)


WARMUPS: list[tuple[str | int, ...]] = [
    ("preheat", "rooms", LIVING, *where) for where in (("warmups", 0), ("samples", 0), ("running",))
]


# Every result preheat.py gives a warm-up (Result), and those the download shows.
SHOWN_RESULTS = {"sample", "outlier", "not_reached"}
DISCARDED = [result.value for result in Result if result.value not in SHOWN_RESULTS]


@pytest.mark.parametrize("path", WARMUPS, ids=lambda path: ".".join(map(str, path)))
def test_a_warm_up_reads_the_same_whether_it_came_from_a_schedule_or_from_coming_home(
    path: tuple[str | int, ...],
) -> None:
    """A came-home warm-up whose flags hold the causes only the home mode and coming home set
    reads as a warm-up of the schedule: those flags are left out of the list."""
    came_home = warmup(
        came_home=True, comfort_start=None, flags=["home_mode", "no_heat_time"], result="sample"
    )
    schedule = warmup()
    shown = get(redacted(put(state(), path, came_home)), path)
    assert shown == get(redacted(put(state(), path, schedule)), path)
    assert shown["flags"] == []
    assert (shown["came_home"], shown["comfort_start"]) == (REDACTED, REDACTED)
    causes = [result.value for result in Result]
    shown = get(redacted(put(state(), path, warmup(flags=causes))), path)
    assert shown["flags"] == ["thermostat", "temperature", "stopped", "heat_hours"]


@pytest.mark.parametrize("path", WARMUPS, ids=lambda path: ".".join(map(str, path)))
def test_of_a_warm_up_that_reached_its_level_only_that_is_shown(
    path: tuple[str | int, ...],
) -> None:
    assert get(redacted(state()), path)["reached"] is True
    assert get(redacted(put(state(), path, warmup(reached=None))), path)["reached"] is False


@pytest.mark.parametrize("path", WARMUPS, ids=lambda path: ".".join(map(str, path)))
def test_a_discarded_warm_ups_cause_is_left_out(path: tuple[str | int, ...]) -> None:
    """Every result but a sample, an outlier and not reached reads the same; those three stay,
    and so does none for a warm-up that still runs."""
    assert DISCARDED, "preheat.py gives causes"
    assert {"home_mode", "no_heat_time", "window", "stopped"} <= set(DISCARDED)
    shown = {
        json.dumps(redacted(put(state(), (*path, "result"), result)), sort_keys=True)
        for result in DISCARDED
    }
    assert len(shown) == 1, "the download tells the causes apart"
    assert get(redacted(put(state(), (*path, "result"), "window")), (*path, "result")) == REDACTED
    for result in (*sorted(SHOWN_RESULTS), None):
        assert get(redacted(put(state(), (*path, "result"), result)), (*path, "result")) == result


@pytest.mark.parametrize(
    "path",
    [
        ("holiday",),
        ("mould",),
        ("mould", "rooms", LIVING),
        ("preheat",),
        ("preheat", "rooms", LIVING),
        *[("preheat", "rooms", LIVING, key) for key in ("run", "own", "other")],
        *WARMUPS,
    ],
    ids=lambda path: ".".join(map(str, path)),
)
def test_what_nobody_has_named_is_left_out_of_the_parts_of_the_rooms(
    path: tuple[str | int, ...],
) -> None:
    """A new key inside a shown part is not seen until its feature names it, and what is no such
    part is not seen at all."""
    shown = redacted(put(state(), (*path, "new"), "2030-01-08"))
    assert get(shown, (*path, "new")) == REDACTED
    assert get(redacted(put(state(), path, "2030-01-08")), path) == REDACTED


@pytest.mark.parametrize(
    "path",
    [
        ("mould", "rooms"),
        ("preheat", "rooms"),
        *[("preheat", "rooms", LIVING, key) for key in ("warmups", "samples")],
    ],
    ids=lambda path: ".".join(map(str, path)),
)
def test_a_part_with_the_rooms_or_the_warm_ups_that_is_none_is_left_out(
    path: tuple[str | int, ...],
) -> None:
    assert get(redacted(put(state(), path, "2030-01-08")), path) == REDACTED
    assert get(redacted(put(state(), path, None)), path) is None


def test_the_outdoor_temperature_and_the_summer_mode_show_what_they_have_named() -> None:
    """The present value is a number and is shown as it is; of the two parts, and of each day the
    summer mode judged, a new key is not seen until it is named."""
    outdoor = object.__new__(OutdoorFeature)
    shown = partial(outdoor.download, config=HeatingConfig())
    assert (shown("outdoor_temperature", 4.5), shown("outdoor_temperature", None)) == (4.5, None)
    day = {"day_start": "2030-01-08T00:00:00+01:00", "weighted": 9.5, "covered": 7200.0}
    at = {"at": "2030-01-08T02:00:00+01:00"}
    assert shown("summer_day", {**day, **at, "new": 1}) == {**day, **at, "new": REDACTED}

    summer = object.__new__(SummerFeature)
    shown = partial(summer.download, "summer", config=HeatingConfig())
    judged = {"start": "2030-01-07T00:00:00+01:00", "label": "2030-01-07", "hours": 24.0}
    judged |= {"length_hours": 24.0, "mean": 3.5}
    kept: dict[str, Any] = dict.fromkeys(("since", "last_known", "warm", "cold", "missing"))
    kept |= {"season": "heating", "weather_missing": False}
    assert shown({**kept, "days": [judged, judged], "new": 1}) == {
        **kept,
        "days": [judged, judged],
        "new": REDACTED,
    }
    assert shown({"days": [{**judged, "new": 1}, "new"]}) == {
        "days": [{**judged, "new": REDACTED}, REDACTED]
    }
    assert shown({"days": "new"}) == {"days": REDACTED}, "it is a list"
    assert shown({"days": []}) == {"days": []}
    assert (shown({}), shown(None)) == ({}, None)


@pytest.mark.parametrize("key", [path[1] for path in LEFT_OUT if path[0] == "holiday"])
def test_a_date_or_a_name_of_the_holiday_is_left_out_inside_a_shown_part_too(key: str) -> None:
    """At any depth, so that a part that is shown one day does not bring one with it."""
    inside = {"kept": 1, "days": [{key: "2030-01-08", "kept": 2}]}
    shown = redacted(put(state(), ("holiday", "temperature"), inside))["holiday"]["temperature"]
    assert shown == {"kept": 1, "days": [{key: REDACTED, "kept": 2}]}


def test_a_left_out_key_is_replaced_inside_lists_as_well() -> None:
    """At any depth: in a mapping inside a list, too."""
    data = state() | {"listed": [{"occupied": None, "kept": 1}, [{"presence": {"a": "home"}}]]}
    assert redacted(data)["listed"] == [{"occupied": REDACTED, "kept": 1}, [{"presence": REDACTED}]]


# What a home with ``days_off`` leaves out as well (concept section 5.20, DO8).
DAYS_OFF_LEFT_OUT: list[tuple[str | int, ...]] = [
    ("preheat", "rooms", LIVING, "held_for"),
    ("preheat", "rooms", LIVING, "run", "comfort_start"),
]


@pytest.mark.parametrize("path", DAYS_OFF_LEFT_OUT, ids=lambda path: ".".join(map(str, path)))
def test_a_home_with_days_off_leaves_out_when_its_comfort_began(
    path: tuple[str | int, ...],
) -> None:
    configured = state() | {"days_off": {"weeks": ["schedule.living_room"]}}
    shown = {json.dumps(redacted(put(configured, path, value)), sort_keys=True) for value in VALUES}
    assert len(shown) == 1, "the download tells the values apart"
    assert redacted(configured)["days_off"] == {"weeks": ["schedule.living_room"]}
    unmade = state() | {"days_off": None}
    assert get(redacted(put(unmade, path, "kept")), path) == REDACTED, "also when not set up"
    # Without the block the download is as it was.
    assert get(redacted(put(state(), path, "kept")), path) == "kept"
