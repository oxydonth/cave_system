"""Met.no in ``tools/bootstrap.py``: the entry made from ``CAVE_WEATHER_LOCATION`` (concept 5.7).

Home Assistant's own Met.no config flow, options flow and integration run here, at the pinned
version, with the real ``PyMetno``. Only Met.no itself is replaced: the test library's mocked HTTP
client (``aioclient_mock``) answers the integration's requests in-process, in the format of
Met.no's locationforecast 2.0 "complete" answer, with invented values. The fixture ``met_no``
checks that the session the integration uses is that mocked one, so no request leaves the machine.

The location goes the whole way it goes in a home: the text of ``CAVE_WEATHER_LOCATION`` through
``cave bootstrap``'s parsing (``ops/cave_ops/commands/bootstrap.py``) and the tool's settings, into
the config flow and the request.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from cave_ops.commands import bootstrap as cave_bootstrap
from tools import bootstrap as tool
from tools.bootstrap import (
    EXIT_SETTINGS,
    MET_TITLE,
    WEATHER_ENTITY,
    BootstrapError,
    Settings,
    Weather,
    main,
)

Home = Any  # tests/bootstrap/conftest.py: Home
# Home Assistant's dedicated endpoint (met/coordinator.py, URL).
MET_URL = "https://aa015h6buqvih86i1.api.met.no/weatherapi/locationforecast/2.0/complete"
BASE = {
    "owner_name": "Max",
    "owner_user": "max",
    "owner_password": "x",
    "time_zone": "Europe/Berlin",
    "mqtt_host": "127.0.0.1",
    "mqtt_user": "cave",
    "mqtt_password": "y",
}
# Invented places: a precise one as an owner would type it, and its rounded values.
PRECISE = "52.5249,13.40501,44.9"
ROUNDED = {"lat": "52.52", "lon": "13.41", "altitude": "40"}
ELSEWHERE = "48.1374,11.5755,519"


def weather(text: str) -> Weather:
    """``CAVE_WEATHER_LOCATION`` as ``cave bootstrap`` hands it to the tool and the tool reads it:
    through the command's parsing, JSON on standard input, and ``Settings.from_json``."""
    handed = json.loads(json.dumps({**BASE, "weather": cave_bootstrap.weather_location(text)}))
    settings = Settings.from_json(handed)
    assert settings.weather is not None
    return settings.weather


def forecast(temperature: float) -> dict[str, Any]:
    """Met.no's answer (locationforecast 2.0, "complete"), invented: three hours from now on,
    with the fields ``PyMetno`` reads (metno/__init__.py, get_data)."""
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    series = [
        {
            "time": (hour + timedelta(hours=step)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "data": {
                "instant": {
                    "details": {
                        "air_pressure_at_sea_level": 1013.2,
                        "air_temperature": temperature + step,
                        "cloud_area_fraction": 80.5,
                        "dew_point_temperature": 3.1,
                        "relative_humidity": 74.2,
                        "wind_from_direction": 231.4,
                        "wind_speed": 3.2,
                    }
                },
                "next_1_hours": {
                    "summary": {"symbol_code": "cloudy"},
                    "details": {"precipitation_amount": 0.0},
                },
            },
        }
        for step in range(3)
    ]
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [13.41, 52.52, 40]},
        "properties": {
            "meta": {"updated_at": hour.isoformat(), "units": {"air_temperature": "celsius"}},
            "timeseries": series,
        },
    }


@dataclass
class MetNo:
    """Met.no as the integration sees it: what it answers, and every request it received."""

    mock: AiohttpClientMocker
    temperature: float = 7.4
    status: int = 200
    error: Exception | None = None
    seen: list[dict[str, str]] = field(default_factory=list)

    async def answer(self, method: str, url: Any, data: Any) -> AiohttpClientMockResponse:
        self.seen.append(dict(url.query))
        if self.error is not None:
            raise self.error
        body = forecast(self.temperature) if self.status == 200 else None
        return AiohttpClientMockResponse(method, url, status=self.status, json=body)


@pytest.fixture(autouse=True)
def _http_mocked_before_home_assistant_starts(aioclient_mock: AiohttpClientMocker) -> None:
    """Home Assistant creates its shared client session once, when something first asks for it
    (analytics, as the ``home`` fixture sets it up): the mock is in place before that, or the
    session would be a real one."""


@pytest.fixture
def met_no(aioclient_mock: AiohttpClientMocker, home: Home) -> Iterator[MetNo]:
    met = MetNo(aioclient_mock)
    aioclient_mock.get(MET_URL, side_effect=met.answer)
    # The integration's requests go through Home Assistant's shared client session
    # (met/coordinator.py, async_get_clientsession): it is the mocked one, nothing leaves.
    session = async_get_clientsession(home.hass)
    assert session._request == aioclient_mock.match_request
    yield met
    # Every request made through it went to Met.no's address, answered here.
    assert {url.host for _, url, *_ in aioclient_mock.mock_calls} <= {
        "aa015h6buqvih86i1.api.met.no"
    }


# ------------------------------------------------------------------------------------ helpers
def met_entries(home: Home) -> list[ConfigEntry]:
    return list(home.hass.config_entries.async_entries("met"))


def own_entry(home: Home) -> ConfigEntry:
    (entry,) = [e for e in met_entries(home) if e.title == MET_TITLE]
    return entry


def met_entities(home: Home) -> list[er.RegistryEntry]:
    registry = er.async_get(home.hass)
    return sorted(
        (e for e in registry.entities.values() if e.platform == "met"), key=lambda e: e.entity_id
    )


def stored(entry: ConfigEntry) -> tuple[float, float, float]:
    location = entry.data["location"]
    return (location["latitude"], location["longitude"], entry.data["elevation"])


def no_flow_left(home: Home) -> bool:
    flows = home.hass.config_entries
    return flows.flow.async_progress() == [] and flows.options.async_progress() == []


async def add_by_hand(home: Home, latitude: float, longitude: float, elevation: float) -> Any:
    """A Met.no entry added in the UI: the same config flow, answered by a person."""
    flow = await home.hass.config_entries.flow.async_init("met", context={"source": "user"})
    location = {"latitude": latitude, "longitude": longitude}
    return await home.hass.config_entries.flow.async_configure(
        flow["flow_id"], {"location": location, "elevation": elevation}
    )


# ------------------------------------------------------------------ a location is set up rounded
async def test_a_precise_location_is_stored_rounded_and_only_the_rounded_one_is_sent(
    home: Home, met_no: MetNo
) -> None:
    run = await home.run(weather=weather(PRECISE))

    assert run.ok, run.output
    (entry,) = met_entries(home)
    assert entry.title == MET_TITLE
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data == {"location": {"latitude": 52.52, "longitude": 13.41}, "elevation": 40.0}
    # The request that set the entry up carried exactly the rounded values.
    assert met_no.seen == [ROUNDED]
    (entity,) = met_entities(home)
    assert entity.entity_id == WEATHER_ENTITY
    assert entity.config_entry_id == entry.entry_id
    state = home.hass.states.get(WEATHER_ENTITY)
    assert state is not None
    assert state.attributes["temperature"] == 7.4
    assert "set up Met.no as 'cave_system Met.no' for the rounded location 52.52, 13.41, 40 m" in (
        run.output
    )
    assert f"named Met.no's entity {WEATHER_ENTITY} (it was weather.met_no_52_52_13_41)" in (
        run.output
    )
    # Nothing more precise than the rounded values is printed.
    for precise in ("52.5249", "13.405", "44.9"):
        assert precise not in run.output
    assert no_flow_left(home)


async def test_an_unchanged_location_changes_nothing(home: Home, met_no: MetNo) -> None:
    await home.run(weather=weather(PRECISE))
    entry_id = own_entry(home).entry_id

    again = await home.run(weather=weather("52.52,13.41,40"))

    assert again.ok, again.output
    assert again.last_line == "bootstrap: done, nothing to change"
    assert (
        "ok:      Met.no is set up as 'cave_system Met.no' for 52.52, 13.41, 40 m" in again.output
    )
    assert f"ok:      Met.no's entity is {WEATHER_ENTITY}" in again.output
    assert [e.entry_id for e in met_entries(home)] == [entry_id]
    assert [e.entity_id for e in met_entities(home)] == [WEATHER_ENTITY]
    assert met_no.seen == [ROUNDED]  # the entry was not set up again
    assert no_flow_left(home)  # reading its location left no options form open


@pytest.mark.parametrize(
    ("changed", "request_values"),
    [
        ("48.13741,11.57549,519", {"lat": "48.14", "lon": "11.58", "altitude": "520"}),
        ("52.52,13.41,61", {"lat": "52.52", "lon": "13.41", "altitude": "60"}),  # elevation only
    ],
    ids=["moved", "higher"],
)
async def test_a_changed_location_replaces_the_entry_and_leaves_no_orphan(
    home: Home, met_no: MetNo, changed: str, request_values: dict[str, str]
) -> None:
    await home.run(weather=weather(PRECISE))
    old = own_entry(home)

    run = await home.run(weather=weather(changed))

    assert run.ok, run.output
    (entry,) = met_entries(home)
    assert entry.entry_id != old.entry_id
    assert entry.title == MET_TITLE
    wanted = weather(changed)
    assert stored(entry) == (wanted.latitude, wanted.longitude, wanted.elevation)
    assert met_no.seen[-1] == request_values
    # Exactly one entity: the new location's, under the name; nothing of the old one is left.
    (entity,) = met_entities(home)
    assert entity.entity_id == WEATHER_ENTITY
    assert entity.config_entry_id == entry.entry_id
    assert entity.unique_id == wanted.unique_id
    assert "removed the Met.no entry 'cave_system Met.no' for 52.52, 13.41, 40 m" in run.output
    assert f"for the rounded location {wanted}" in run.output
    assert home.hass.states.get(WEATHER_ENTITY).attributes["temperature"] == 7.4


async def test_a_location_moved_by_hand_on_the_map_is_left_and_reported(
    home: Home, met_no: MetNo
) -> None:
    await home.run(weather=weather(PRECISE))
    entry = own_entry(home)
    # Someone moves the entry in its options, as the map in the UI does.
    hass = home.hass
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    moved = {"location": {"latitude": 52.5213, "longitude": 13.4087}, "elevation": 37.0}
    await hass.config_entries.options.async_configure(flow["flow_id"], moved)
    await hass.async_block_till_done()
    assert entry.data == moved
    assert entry.title == MET_TITLE  # the integration keeps a title it did not generate
    assert met_no.seen[-1] == {"lat": "52.5213", "lon": "13.4087", "altitude": "37"}
    # The move registered a second entity and left the named one without its entity.
    entities = {e.entity_id: e.unique_id for e in met_entities(home)}
    assert entities == {
        WEATHER_ENTITY: "52.52-13.41",
        "weather.cave_system_met_no": "52.5213-13.4087",
    }
    registry_before = entities

    run = await home.run(weather=weather(PRECISE))

    assert run.ok, run.output
    assert "warning: the Met.no entry 'cave_system Met.no' was moved by hand" in run.output
    assert "sends that location to Met.no, not rounded" in run.output
    assert f"left {WEATHER_ENTITY} without its entity" in run.output
    assert "remove the entry under Settings, Devices & services, Met.no" in run.output
    assert [e.entry_id for e in met_entries(home)] == [entry.entry_id]
    assert entry.data == moved
    assert {e.entity_id: e.unique_id for e in met_entities(home)} == registry_before
    for precise in ("52.5213", "13.4087"):
        assert precise not in run.output
    assert run.last_line == "bootstrap: done, nothing to change"


# ------------------------------------------------------------------------------- left empty
async def test_an_empty_variable_creates_none_and_removes_the_bootstraps_own(
    home: Home, met_no: MetNo
) -> None:
    empty = await home.run()
    assert empty.ok, empty.output
    assert met_entries(home) == []
    assert met_no.seen == []
    assert "ok:      no weather location in .env (CAVE_WEATHER_LOCATION)" in empty.output

    await home.run(weather=weather(PRECISE))
    assert len(met_entries(home)) == 1

    emptied = await home.run()

    assert emptied.ok, emptied.output
    assert met_entries(home) == []
    assert met_entities(home) == []
    assert home.hass.states.get(WEATHER_ENTITY) is None
    assert "changed: removed the Met.no entry 'cave_system Met.no'" in emptied.output
    sent = len(met_no.seen)
    async_fire_time_changed(home.hass, dt_util.utcnow() + timedelta(hours=2))
    await home.hass.async_block_till_done()
    assert len(met_no.seen) == sent  # nothing is asked any more


# --------------------------------------------------------------------------- added by hand
@pytest.mark.parametrize("variable", [PRECISE, ""], ids=["set", "empty"])
async def test_an_entry_added_by_hand_is_not_touched_and_is_reported(
    home: Home, met_no: MetNo, variable: str
) -> None:
    await add_by_hand(home, 48.1374, 11.5755, 519)
    (by_hand,) = met_entries(home)
    before = (by_hand.title, dict(by_hand.data), by_hand.state)

    run = await home.run(weather=weather(variable) if variable else None)

    assert run.ok, run.output
    assert (by_hand.title, dict(by_hand.data), by_hand.state) == before
    assert by_hand in met_entries(home)
    assert len(met_entries(home)) == (2 if variable else 1)
    assert (
        "warning: 1 Met.no entry in Home Assistant was not made by ./cave bootstrap" in run.output
    )
    assert "not rounded by the bootstrap" in run.output
    assert "48.1374" not in run.output  # its title has its location: never printed


async def test_a_hand_entry_at_the_same_rounded_location_makes_home_assistant_refuse_it(
    home: Home, met_no: MetNo
) -> None:
    await add_by_hand(home, 52.52, 13.41, 35)
    (by_hand,) = met_entries(home)

    run = await home.run(weather=weather(PRECISE))

    assert run.ok, run.output
    assert met_entries(home) == [by_hand]
    assert "refused it as already_configured" in run.output
    assert "Met.no is not set up for CAVE_WEATHER_LOCATION (52.52, 13.41, 40 m)" in run.output
    assert no_flow_left(home)


async def test_two_entries_with_the_bootstraps_title_are_both_left(
    home: Home, met_no: MetNo
) -> None:
    for latitude in (48.13, 48.14):
        result = await add_by_hand(home, latitude, 11.58, 520)
        home.hass.config_entries.async_update_entry(result["result"], title=MET_TITLE)
    before = {e.entry_id for e in met_entries(home)}

    run = await home.run(weather=weather(PRECISE))

    assert run.ok, run.output
    assert "2 Met.no entries are titled 'cave_system Met.no'" in run.output
    assert {e.entry_id for e in met_entries(home)} == before


# ------------------------------------------------------------------------------- the entity
async def test_an_id_taken_by_another_entity_is_reported_and_left(
    home: Home, met_no: MetNo
) -> None:
    registry = er.async_get(home.hass)
    other = registry.async_get_or_create(
        "weather", "template", "balcony", suggested_object_id="cave_outdoor"
    )
    assert other.entity_id == WEATHER_ENTITY

    run = await home.run(weather=weather(PRECISE))

    assert run.ok, run.output
    assert f"{WEATHER_ENTITY} belongs to another entity" in run.output
    assert "keeps the ID weather.met_no_52_52_13_41" in run.output
    assert [e.entity_id for e in met_entities(home)] == ["weather.met_no_52_52_13_41"]
    assert registry.async_get(WEATHER_ENTITY).platform == "template"


@pytest.mark.parametrize("failure", ["status 500", "timeout"])
async def test_while_met_no_cannot_be_reached_the_next_run_names_the_entity(
    home: Home, met_no: MetNo, failure: str
) -> None:
    if failure == "timeout":
        met_no.error = TimeoutError()  # PyMetno itself would wait 30 s for it
    else:
        met_no.status = 500

    run = await home.run(weather=weather(PRECISE), entry_timeout=1)

    assert run.ok, run.output  # the heating does not need the weather
    entry = own_entry(home)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert met_no.seen == [ROUNDED]
    assert met_entities(home) == []
    assert "warning: the Met.no entry 'cave_system Met.no' is setup_retry, not loaded" in (
        run.output
    )
    assert f"Met.no's entity does not exist yet, so it is not named {WEATHER_ENTITY}" in run.output

    # Met.no answers again, and Home Assistant's own retry sets the entry up. Its entity is named
    # after the title the entry has by then.
    met_no.error, met_no.status = None, 200
    async_fire_time_changed(home.hass, dt_util.utcnow() + timedelta(minutes=5))
    await home.hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert [e.entity_id for e in met_entities(home)] == ["weather.cave_system_met_no"]

    again = await home.run(weather=weather(PRECISE))

    assert again.ok, again.output
    assert f"named Met.no's entity {WEATHER_ENTITY} (it was weather.cave_system_met_no)" in (
        again.output
    )
    assert [e.entity_id for e in met_entities(home)] == [WEATHER_ENTITY]
    assert home.hass.states.get(WEATHER_ENTITY).attributes["temperature"] == 7.4
    third = await home.run(weather=weather(PRECISE))
    assert third.last_line == "bootstrap: done, nothing to change"


# ------------------------------------------------------------------------------ onboarding
async def test_onboarding_creates_no_met_entry(home: Home, met_no: MetNo) -> None:
    """The bootstrap completes onboarding before any home location exists, so Met.no's own
    onboarding flow declines and never creates the entry that follows the home."""
    # A fresh Home Assistant has no home location (core_config.py: latitude and longitude 0);
    # the test library's Home Assistant has one.
    home.hass.config.latitude = 0.0
    home.hass.config.longitude = 0.0
    home.real_onboarding.add("met")

    run = await home.run()
    await home.hass.async_block_till_done()

    assert run.ok, run.output
    assert "completed the onboarding step core_config" in run.output
    result = home.onboarding_results["met"]
    assert (result["type"], result["reason"]) == ("abort", "no_home")
    assert met_entries(home) == []
    assert met_no.seen == []


# ------------------------------------------------------------------------------- settings
@pytest.mark.parametrize(
    "setting",
    [
        {"latitude": 52.52, "longitude": 13.41},
        {"latitude": 52.52, "longitude": 13.41, "elevation": 40, "name": "x"},
        {"latitude": "52.52", "longitude": 13.41, "elevation": 40},
        {"latitude": 52.52, "longitude": 13.41, "elevation": True},
        {"latitude": 90.5, "longitude": 13.41, "elevation": 40},
        {"latitude": 52.52, "longitude": -180.5, "elevation": 40},
        {"latitude": 52.52, "longitude": 13.41, "elevation": 9001},
        [52.52, 13.41, 40],
        "52.52,13.41,40",
    ],
)
def test_a_weather_setting_that_does_not_parse_is_refused_before_anything_runs(
    setting: Any,
) -> None:
    with pytest.raises(BootstrapError, match="setting 'weather' must be an object"):
        Settings.from_json({**BASE, "weather": setting})
    out = io.StringIO()
    code = main(io.StringIO(json.dumps({**BASE, "weather": setting})), out)
    assert code == EXIT_SETTINGS
    assert "cannot read the settings: setting 'weather'" in out.getvalue()
    assert "52.52" not in out.getvalue()


def test_the_tool_rounds_a_precise_setting_itself_and_a_rounded_one_stays() -> None:
    """A caller other than cave bootstrap cannot store more than the rounded values."""
    precise = {"latitude": 52.525, "longitude": -13.405, "elevation": 45}
    settings = Settings.from_json({**BASE, "weather": precise})
    assert settings.weather == Weather(52.53, -13.41, 50.0)
    again = Settings.from_json(
        {**BASE, "weather": {"latitude": 52.53, "longitude": -13.41, "elevation": 50}}
    )
    assert again.weather == settings.weather
    assert Settings.from_json(BASE).weather is None
    assert Settings.from_json({**BASE, "weather": None}).weather is None


@pytest.mark.parametrize(
    "text",
    [
        "52.525,13.405,45",
        "-52.525,-13.405,-45",
        "52.52499,13.40500,44.999",
        "0.005,-0.005,5",
        "90,-180,9000",
    ],
)
def test_the_command_and_the_tool_round_alike(text: str) -> None:
    """cave bootstrap rounds the text, the tool rounds again: the second changes nothing."""
    handed = cave_bootstrap.weather_location(text)
    assert handed is not None
    assert weather(text) == Weather(handed["latitude"], handed["longitude"], handed["elevation"])
    assert weather(text).is_rounded


def test_the_command_and_the_tool_accept_the_same_elevations() -> None:
    assert (cave_bootstrap.ELEVATION_MIN, cave_bootstrap.ELEVATION_MAX) == (
        tool.ELEVATION_MIN,
        tool.ELEVATION_MAX,
    )
    assert cave_bootstrap.WEATHER_GUIDE == tool.WEATHER_GUIDE
