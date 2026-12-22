"""The recorder of what Home Assistant's FRITZ!SmartHome integration reports for a thermostat
(``cave_sim.fritz.record``), driven by invented states: no home, no box and no Home Assistant is
asked, and nothing here is a real reading."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from homeassistant.core import HomeAssistant

from cave_sim.fritz import record
from cave_sim.fritz.record import PrivacyError, Recorder, check_clean, entity_ids, main
from cave_sim.testing import DEMO_HOME

# Everything private in these tests is made up, as a real home would show it.
SLUG = "musterstrasse_heizung"
NAME = "Musterstrasse Heizung"
HOST = "192.168.178.2"
TOKEN = "invented-long-lived-token"
AIN = "13979 0123456"
MAC = "44:4E:6D:12:34:56"
INVENTED_ROOM_TEMPERATURE = 21.3
INVENTED_SETPOINT = 23.0
INVENTED_NEXT_CHANGE = "2026-12-24T06:30:00+00:00"
CLIMATE_CONSTANTS = {
    "hvac_modes": ["heat", "off"],
    "min_temp": 8,
    "max_temp": 28,
    "target_temp_step": 0.5,
    "preset_modes": ["eco", "comfort", "boost"],
    "supported_features": 401,
}


class Clock:
    """A clock that moves only when the recorder sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Source:
    """What ``GET /api/states`` would return, one entry of ``script`` per sample."""

    def __init__(self, script: list[dict[str, dict[str, Any]]]) -> None:
        self.script = script
        self.calls = 0

    def states(self) -> list[dict[str, Any]]:
        step = self.script[min(self.calls, len(self.script) - 1)]
        self.calls += 1
        return [{"entity_id": eid, **entry} for eid, entry in step.items()]

    def version(self) -> str:
        return "2026.12.2"


def entities(
    *,
    setpoint: float | None = INVENTED_SETPOINT,
    room: float = INVENTED_ROOM_TEMPERATURE,
    window: str = "off",
    mode: str = "heat",
    next_change: str = "unknown",
) -> dict[str, dict[str, Any]]:
    """The thermostat's entities as Home Assistant shows them (invented values)."""
    ids = entity_ids(SLUG)
    common = {"last_changed": "2026-12-23T10:11:12+00:00", "context": {"id": "x"}}
    return {
        ids["climate"]: {
            "state": mode,
            "attributes": {
                "friendly_name": NAME,
                "current_temperature": room,
                "temperature": setpoint,
                "preset_mode": None,
                **CLIMATE_CONSTANTS,
            },
            **common,
        },
        ids["temperature"]: {
            "state": str(room),
            "attributes": {
                "friendly_name": f"{NAME} Temperature",
                "unit_of_measurement": "°C",
                "device_class": "temperature",
                "state_class": "measurement",
            },
            **common,
        },
        ids["battery"]: {
            "state": "80",
            "attributes": {"friendly_name": f"{NAME} Battery", "unit_of_measurement": "%"},
            **common,
        },
        ids["nextchange_time"]: {
            "state": next_change,
            "attributes": {"friendly_name": f"{NAME} Next change", "device_class": "timestamp"},
            **common,
        },
        ids["window_open"]: {
            "state": window,
            "attributes": {"friendly_name": f"{NAME} Open window detected"},
            **common,
        },
        # Another device's entity with the same prefix shape; it must not be read.
        "sensor.someone_else_temperature": {"state": "30.1", "attributes": {}},
    }


def make_recorder(script: list[dict[str, dict[str, Any]]]) -> tuple[Recorder, Clock, Source]:
    clock = Clock()
    source = Source(script)
    recorder = Recorder(
        source, SLUG, model="FRITZ-302", scenario="setpoint", clock=clock, sleep=clock.sleep
    )
    recorder.version = source.version()
    return recorder, clock, source


def test_a_recording_keeps_nothing_of_the_home() -> None:
    script = [
        entities(),
        entities(setpoint=INVENTED_SETPOINT + 1.5, next_change=INVENTED_NEXT_CHANGE),
        entities(setpoint=INVENTED_SETPOINT + 1.5, room=INVENTED_ROOM_TEMPERATURE + 0.4),
    ]
    recorder, _clock, _source = make_recorder(script)
    recorder.run(seconds=10, interval=5)
    recorder.mark("command")
    text = json.dumps(recorder.recording())

    for private in (
        SLUG,
        NAME,
        "Musterstrasse",
        "musterstrasse",
        "someone_else",
        "30.1",
        "21.3",
        "23.0",
        "21.7",
        "24.5",
        "2026-12-2",
        "06:30",
        "10:11:12",
        "last_changed",
        "friendly_name",
        "context",
        "entity_id",
        "climate.",
        "sensor.",
    ):
        assert private not in text, private
    assert not re.search(r"\d{5} ?\d{7}", text)


def test_temperatures_are_kelvin_differences_to_the_first_reading() -> None:
    script = [
        entities(),
        entities(setpoint=INVENTED_SETPOINT + 1.5, room=INVENTED_ROOM_TEMPERATURE + 0.4),
    ]
    recorder, _clock, _source = make_recorder(script)
    recorder.run(seconds=5, interval=5)
    climate = [event for event in recorder.timeline if event["entity"] == "climate"]
    # The first reading is the zero; the setpoint is 1.7 K above it, then 3.2 K.
    assert climate[0]["attributes"]["current_temperature"] == 0.0
    assert climate[0]["attributes"]["temperature"] == 1.7
    assert climate[1]["attributes"]["current_temperature"] == 0.4
    assert climate[1]["attributes"]["temperature"] == 3.2
    sensor = [event for event in recorder.timeline if event["entity"] == "temperature"]
    assert [event["state"] for event in sensor] == [0.0, 0.4]


def test_the_protocol_shape_survives() -> None:
    recorder, _clock, _source = make_recorder([entities()])
    recorder.run(seconds=0, interval=5)
    first = {event["entity"]: event for event in recorder.timeline}
    climate = first["climate"]
    assert climate["state"] == "heat"
    for key, value in CLIMATE_CONSTANTS.items():
        assert climate["attributes"][key] == value, key
    assert first["temperature"]["attributes"]["unit_of_measurement"] == "°C"
    assert first["battery"]["state"] == "ok"
    assert first["window_open"]["state"] == "off"
    assert first["nextchange_time"]["state"] == "unknown"  # the neutral timetable's shape
    assert recorder.missing == {role for role in entity_ids(SLUG) if role not in first}
    assert "comfort_temperature" in recorder.missing


def test_the_next_change_is_only_said_to_be_set() -> None:
    recorder, _clock, _source = make_recorder([entities(next_change=INVENTED_NEXT_CHANGE)])
    recorder.run(seconds=0, interval=5)
    event = next(item for item in recorder.timeline if item["entity"] == "nextchange_time")
    assert event["state"] == "set"


def test_a_low_battery_and_an_unexpected_word_are_bucketed() -> None:
    script = entities(mode="a room name")
    script[entity_ids(SLUG)["battery"]]["state"] = "9"
    recorder, _clock, _source = make_recorder([script])
    recorder.run(seconds=0, interval=5)
    states = {event["entity"]: event["state"] for event in recorder.timeline}
    assert states["battery"] == "low"
    assert states["climate"] == record.OTHER
    assert "a room name" not in json.dumps(recorder.recording())


def test_only_changes_are_kept_with_their_relative_time() -> None:
    script = [
        entities(),
        entities(),
        entities(window="on"),
        entities(window="on"),
        entities(window="off"),
    ]
    recorder, _clock, _source = make_recorder(script)
    recorder.run(seconds=20, interval=5)
    window = [(e["t"], e["state"]) for e in recorder.timeline if e["entity"] == "window_open"]
    assert window == [(0, "off"), (10, "on"), (20, "off")]
    assert {e["t"] for e in recorder.timeline if e["entity"] == "climate"} == {0}


def test_marks_are_words_from_a_fixed_list_with_a_relative_time() -> None:
    recorder, clock, _source = make_recorder([entities()])
    recorder.run(seconds=0, interval=5)
    clock.sleep(42)
    assert recorder.mark("command") is True
    assert recorder.mark("Max turned the dial in the bathroom") is False
    assert recorder.recording()["marks"] == [{"t": 42, "mark": "command"}]


def test_the_check_refuses_a_name_or_an_address_that_got_in() -> None:
    recorder, _clock, _source = make_recorder([entities()])
    recorder.run(seconds=0, interval=5)
    good = recorder.recording()
    for leak in (NAME, SLUG.upper(), f"at {HOST}", AIN, MAC, "on 2026-12-23", "at 07:45"):
        with pytest.raises(PrivacyError):
            check_clean({**good, "marks": [{"t": 1, "mark": leak}]}, {SLUG, NAME})


def test_a_name_in_an_allowed_field_is_replaced(tmp_path: Path) -> None:
    script = entities()
    # An allowed attribute that carries the home's name: the unit.
    script[entity_ids(SLUG)["temperature"]]["attributes"]["unit_of_measurement"] = SLUG
    code = main(
        ["--device-slug", SLUG, "--scenario", "idle", "--seconds", "0",
         "--output-dir", str(tmp_path)],
        source=Source([script]),
    )  # fmt: skip
    assert code == 0
    written = (tmp_path / "FRITZ-302-idle.json").read_text(encoding="utf-8")
    assert SLUG not in written
    assert record.OTHER in written


def test_a_leak_past_the_neutralizer_stops_the_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second line of defence: whatever the first one lets through is searched for."""
    monkeypatch.setattr(record.Neutralizer, "attribute", lambda *_: NAME)
    code = main(
        ["--device-slug", SLUG, "--scenario", "idle", "--seconds", "0",
         "--output-dir", str(tmp_path)],
        source=Source([entities()]),
    )  # fmt: skip
    assert code == 1
    assert list(tmp_path.iterdir()) == []


def test_main_writes_a_recording_named_by_model_and_scenario(tmp_path: Path) -> None:
    code = main(
        [
            "--device-slug",
            SLUG,
            "--scenario",
            "setpoint",
            "--seconds",
            "0",
            "--output-dir",
            str(tmp_path),
        ],
        source=Source([entities()]),
    )
    assert code == 0
    written = json.loads((tmp_path / "FRITZ-302-setpoint.json").read_text(encoding="utf-8"))
    assert written["format"] == 1
    assert written["model"] == "FRITZ-302"
    assert written["scenario"] == "setpoint"
    assert written["source"] == "recorded: Home Assistant 2026.12.2, FRITZ!SmartHome integration"
    assert {event["entity"] for event in written["timeline"]} >= {"climate", "temperature"}
    assert SLUG not in json.dumps(written)


def test_a_wrong_slug_finds_nothing_and_writes_nothing(tmp_path: Path) -> None:
    code = main(
        ["--device-slug", "nothing_here", "--scenario", "idle", "--seconds", "0",
         "--output-dir", str(tmp_path)],
        source=Source([entities()]),
    )  # fmt: skip
    assert code == 1
    assert list(tmp_path.iterdir()) == []


def test_an_entity_can_be_named_for_a_home_in_another_language(tmp_path: Path) -> None:
    script = entities()
    ids = entity_ids(SLUG)
    script["binary_sensor.fenster_offen_erkannt"] = script.pop(ids["window_open"])
    code = main(
        ["--device-slug", SLUG, "--scenario", "window-detection", "--seconds", "0",
         "--entity", "window_open=binary_sensor.fenster_offen_erkannt",
         "--output-dir", str(tmp_path)],
        source=Source([script]),
    )  # fmt: skip
    assert code == 0
    written = json.loads((tmp_path / "FRITZ-302-window-detection.json").read_text("utf-8"))
    assert "window_open" in {event["entity"] for event in written["timeline"]}
    assert "fenster" not in json.dumps(written)


def test_the_recorder_only_reads() -> None:
    source = Path(record.__file__).read_text(encoding="utf-8")
    assert "POST" not in source
    assert 'method="GET"' in source
    with pytest.raises(ValueError, match="http"):
        record.HomeAssistantApi("file:///etc/passwd", TOKEN)


async def test_the_roles_match_the_entities_home_assistant_creates(
    hass: HomeAssistant, simulated_home: Any
) -> None:
    """The entity ID suffixes are those of the real integration against the simulated box."""
    await simulated_home(DEMO_HOME)
    ids = entity_ids("bad_heizung")
    found = {role for role, entity_id in ids.items() if hass.states.get(entity_id) is not None}
    assert {"climate", "temperature", "battery", "window_open", "lock", "device_lock"} <= found

    states = [state.as_dict() for state in hass.states.async_all()]

    class Live:
        def states(self) -> list[dict[str, Any]]:
            return states

        def version(self) -> str:
            return "2026.12.2"

    recorder = Recorder(Live(), "bad_heizung", model="FRITZ-302", scenario="idle")
    assert recorder.sample() == len(found)
    text = json.dumps(recorder.recording())
    assert "heizung" not in text.lower()
    assert recorder.timeline[0]["t"] == 0
