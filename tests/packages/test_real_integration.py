"""The notifications package and the generated dashboard against the real ``cave_heating``.

The other tests use stand-in entities with the IDs of concept section 5.2. Here the entities are
the integration's own: a small ``heating.yaml`` is applied, ``cave_heating`` sets up its room, and
the package watches the real ``binary_sensor.cave_living_room_window_open`` and ``_problem``.
The thermostat and the contacts are the fake devices of ``tests/cave_heating/fakes.py``.
"""

import logging
import re
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component

from custom_components.cave_update.shown import cleaned, markdown_stranger
from tests.cave_heating.fakes import FakeHome, FakeThermostat, config, room
from tools.render_dashboard import render_file

from .helpers import Shown, load_package

MIN = timedelta(minutes=1)
WINDOW = "binary_sensor.cave_living_room_window_open"
PROBLEM = "binary_sensor.cave_living_room_problem"
HEATING = config(
    room(
        "living_room",
        "climate.trv",
        name="Wohnzimmer",
        windows=["binary_sensor.window"],
        humidity_sensor="sensor.living_humidity",
    )
)


async def start(
    home: FakeHome, freezer: FrozenDateTimeFactory | None = None
) -> tuple[FakeThermostat, Shown]:
    """One room with one thermostat and a window contact, then the notifications package."""
    trv = await home.thermostat("climate.trv", target=21.0)
    home.set("binary_sensor.window", "off")
    home.set("sensor.living_humidity", "50", device_class="humidity", unit_of_measurement="%")
    await home.start(HEATING)
    trv.report(current=20.0)
    shown = await load_package(home.hass)
    if freezer is not None:
        await home.advance(freezer, MIN)  # the sensors' first evaluation
    return trv, shown


def _entity_ids(node: Any) -> Iterator[str]:
    """Every string in a dashboard that looks like one of the integration's entity IDs."""
    if isinstance(node, str):
        if re.fullmatch(r"[a-z_]+\.cave_[a-z0-9_]+", node):
            yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _entity_ids(value)
    elif isinstance(node, list):
        for value in node:
            yield from _entity_ids(value)


async def test_an_open_window_is_reported_after_half_an_hour_with_the_rooms_area_name(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The real window pause, from a real contact, named by the real room device's area."""
    _, shown = await start(home, freezer)
    await home.advance(freezer, 2 * MIN)

    home.set("binary_sensor.window", "on")
    await home.advance(freezer, 2 * MIN)
    assert home.state(WINDOW).state == "on", "the integration paused the room"
    await home.advance(freezer, 27 * MIN)
    assert shown.current == {}, "not yet half an hour of pause"

    await home.advance(freezer, 4 * MIN)
    assert shown.titles == ["Window left open"]
    assert shown.messages == [
        "Wohnzimmer: the heating has been paused for more than 30 minutes because a window is open"
    ]

    home.set("binary_sensor.window", "off")
    await home.advance(freezer, 5 * MIN)
    assert home.state(WINDOW).state == "off"
    assert shown.current == {}


async def test_a_short_airing_is_not_reported(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """Ten minutes with the window open is a pause the integration makes and nobody reports."""
    _, shown = await start(home, freezer)
    home.set("binary_sensor.window", "on")
    await home.advance(freezer, 10 * MIN)
    assert home.state(WINDOW).state == "on"
    home.set("binary_sensor.window", "off")

    await home.advance(freezer, 40 * MIN)

    assert shown.current == {}


async def test_a_real_problem_is_reported_with_the_integrations_own_messages(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A thermostat that goes away turns the real problem sensor on; ten minutes on, it is said."""
    trv, shown = await start(home, freezer)
    await home.advance(freezer, 2 * MIN)
    assert home.state(PROBLEM).state == "off"

    trv.set_available(False)
    await home.advance(freezer, 8 * MIN)
    problem = home.state(PROBLEM)
    assert problem.state == "on"
    assert shown.current == {}, "not yet ten minutes"

    await home.advance(freezer, 4 * MIN)
    messages = home.state(PROBLEM).attributes["messages"]
    assert messages, "the integration says what is wrong"
    assert shown.titles == ["Heating problem"]
    assert shown.messages == [f"Wohnzimmer: {'; '.join(messages)}"]

    trv.set_available(True)
    await home.advance(freezer, 10 * MIN)
    assert home.state(PROBLEM).state == "off"
    assert shown.current == {}


async def test_pending_and_held_thermostats_do_not_notify(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """A held thermostat is a status, not a problem; nothing is reported however long it lasts."""
    _, shown = await start(home, freezer)
    await hass.services.async_call(
        "cave_heating",
        "hold",
        {"entity_id": "climate.trv", "duration": "01:00:00"},
        blocking=True,
    )
    await home.advance(freezer, 30 * MIN)

    assert home.state(PROBLEM).state == "off"
    assert home.state(PROBLEM).attributes["thermostats"] == {"climate.trv": "held"}
    assert shown.current == {}


async def test_every_cave_entity_in_the_generated_dashboard_exists_in_the_integration(
    hass: HomeAssistant, home: FakeHome, tmp_path: Path
) -> None:
    """The entity IDs the generator writes are the ones the integration creates."""
    await start(home)
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(HEATING, sort_keys=False))

    dashboard = yaml.safe_load(render_file(source))

    wanted = set(_entity_ids(dashboard))
    # The room's and the home's own entities (the room's link losses in the maintenance view, its
    # temperature at a glance), and the package's attention sensors and the automation that
    # evaluates them (the banner).
    assert len(wanted) == 15
    assert {
        "sensor.cave_living_room_link_losses",
        "sensor.cave_living_room_temperature",
        "sensor.cave_attention_battery",
        "sensor.cave_attention_unavailable",
        "automation.cave_notify_about_what_needs_attention",
    } <= wanted
    missing = sorted(entity for entity in wanted if hass.states.get(entity) is None)
    assert missing == []


def _named_by_their_own_name(node: Any) -> Iterator[str]:
    """The entity of every card and row of a dashboard that is named ``{type: entity}``."""
    if isinstance(node, dict):
        if node.get("name") == {"type": "entity"}:
            yield node["entity"]
        for value in node.values():
            yield from _named_by_their_own_name(value)
    elif isinstance(node, list):
        for value in node:
            yield from _named_by_their_own_name(value)


async def test_the_rows_named_by_the_entitys_own_name_have_one_without_the_room(
    hass: HomeAssistant, home: FakeHome, tmp_path: Path
) -> None:
    """The frontend shows the registry's name of the entity alone, so each must have one.

    For a `{type: entity}` name the frontend (20261125.7 of Home Assistant 2026.12.3, as 20261028.8,
    `computeEntityNameDisplay`) takes the entity's `name` from the registry, else its
    `original_name`; without either it shows the device's name instead, which is what the
    `{type: entity}` name is there to leave out.
    """
    await start(home)
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(HEATING, sort_keys=False))
    dashboard = yaml.safe_load(render_file(source))
    registry = er.async_get(hass)

    names = {}
    for entity_id in _named_by_their_own_name(dashboard):
        entry = registry.async_get(entity_id)
        assert entry is not None, entity_id
        names[entity_id] = entry.name or entry.original_name

    assert names == {
        "number.cave_away_temperature": "Away temperature",
        "binary_sensor.cave_home_occupied": "Occupied",
        "sensor.cave_living_room_reason": "Reason",
        "binary_sensor.cave_living_room_window_open": "Window pause",
        "number.cave_living_room_comfort_temperature": "Comfort temperature",
        "number.cave_living_room_eco_temperature": "Eco temperature",
        "button.cave_living_room_resume_schedule": "Resume schedule",
    }


async def test_the_dashboards_entities_have_the_domains_its_cards_need(
    hass: HomeAssistant, home: FakeHome, tmp_path: Path
) -> None:
    """Features need the right entity kinds: presets on a climate, options on a select."""
    await start(home)
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(HEATING, sort_keys=False))
    dashboard = yaml.safe_load(render_file(source))
    # The rooms view and the room's page.
    cards = [card for v in dashboard["views"] for s in v["sections"] for card in s["cards"]]

    thermostat = next(card for card in cards if card["type"] == "thermostat")
    state = home.state(thermostat["entity"])
    assert state.attributes["preset_modes"] == ["comfort", "eco", "away", "boost", "none"]
    assert set(state.attributes["hvac_modes"]) == {"heat", "off"}
    # The home mode is a tile under who is home (its dialog sets it); "Leaving now" and "Back
    # home" set the mode to an option it has.
    tiles = [card for card in cards if card.get("entity") == "select.cave_home_mode"]
    assert [card["name"] for card in tiles if "tap_action" not in card] == ["Home mode"]
    modes = [card for card in tiles if "tap_action" in card]
    options = home.state("select.cave_home_mode").attributes["options"]
    chosen = {card["tap_action"]["data"]["option"] for card in modes}
    assert chosen == {"away", "auto"}
    assert chosen <= set(options)
    boosts = [
        button["tap_action"]
        for card in cards
        if card["type"] == "entities"
        for row in card["entities"]
        if isinstance(row, dict) and row.get("type") == "buttons"
        for button in row["entities"]
    ]
    assert {action["target"]["entity_id"] for action in boosts} == {"climate.cave_living_room"}
    assert hass.services.has_service("cave_heating", "boost")
    assert home.state("select.cave_home_mode").attributes["options"] == ["auto", "away", "off"]
    away = home.state("number.cave_away_temperature").attributes
    assert (away["min"], away["max"], away["step"]) == (5.0, 30.0, 0.5)


async def test_the_maintenance_view_shows_a_real_rooms_problem(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, tmp_path: Path
) -> None:
    """The problem card reads the real `messages` and `thermostats` attributes."""
    trv, _ = await start(home, freezer)
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(HEATING, sort_keys=False))
    dashboard = yaml.safe_load(render_file(source))
    (maintenance,) = (v for v in dashboard["views"] if v["path"] == "maintenance")
    card = maintenance["sections"][2]["cards"][1]

    def shown_lines() -> list[str]:
        text = Template(card["content"], hass).async_render(parse_result=False)
        return [line for line in str(text).splitlines() if line.strip()]

    await home.advance(freezer, 2 * MIN)
    assert shown_lines() == ["All rooms are ok."]

    trv.set_available(False)
    await home.advance(freezer, 2 * MIN)
    attributes = home.state(PROBLEM).attributes

    lines = shown_lines()
    assert lines[0] == "**Wohnzimmer**: needs attention"
    # A problem's sentence is escaped as a whole: Markdown shows it as it was.
    assert "- climate\\.trv is unavailable" in lines
    for message in attributes["messages"]:
        assert f"- {markdown_stranger(cleaned(message))}" in lines
    for thermostat, status in attributes["thermostats"].items():
        assert f"- {thermostat}: {status}" in lines
    assert attributes["thermostats"] == {"climate.trv": "unavailable"}


async def test_the_rooms_views_banner_shows_a_real_rooms_problem(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory, tmp_path: Path
) -> None:
    """The banner reads the real problem sensor and the package's real attention sensors."""
    trv, _ = await start(home, freezer)
    source = tmp_path / "heating.yaml"
    source.write_text(yaml.safe_dump(HEATING, sort_keys=False))
    dashboard = yaml.safe_load(render_file(source))
    banner = dashboard["views"][0]["sections"][0]["cards"][0]

    def shown() -> str:
        return str(Template(banner["content"], hass).async_render(parse_result=False)).strip()

    await home.advance(freezer, 2 * MIN)
    assert shown() == ""
    for entity in banner["entity_id"]:
        assert hass.states.get(entity) is not None, entity

    trv.set_available(False)
    await home.advance(freezer, 2 * MIN)
    messages = home.state(PROBLEM).attributes["messages"]

    lines = [line for line in shown().splitlines() if line.strip()]
    assert lines[0] == '<ha-alert alert-type="warning" title="Needs attention">'
    # The thermostat by its name, where it has one.
    trv_state = hass.states.get("climate.trv")
    name = (trv_state.attributes.get("friendly_name") if trv_state else None) or "climate.trv"
    problems = [message.replace("climate.trv", name) for message in messages]
    # Escaped as a whole: Markdown shows the sentences as they were.
    assert lines[1] == "- **Wohnzimmer**: " + "; ".join(
        markdown_stranger(cleaned(problem)) for problem in problems
    )
    assert messages
    assert lines[-2:] == ["Tap here for the maintenance view.", "</ha-alert>"]


async def test_the_room_is_a_device_in_the_area_of_its_name(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The notifications name rooms by their area, so the integration must place the room there."""
    await start(home)

    name = Template(
        "{{ area_name('binary_sensor.cave_living_room_problem') }}", hass
    ).async_render()

    assert name == "Wohnzimmer"


async def test_what_the_real_reload_answers_over_rest_reaches_the_person_through_apply(
    hass: HomeAssistant, home: FakeHome, hass_client: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """An invalid applied copy: Home Assistant's real 400 answer, read by `cave_ops`' client."""
    from cave_ops.ha import HAClient, HAError

    # The test server's access log asks for the local UTC offset, which the frozen clock's
    # `localtime` does not have, and logs "Error in logging" for every request. aiohttp writes
    # no access log, and so asks for no offset, while its logger does not take lines of info.
    caplog.set_level(logging.WARNING, logger="aiohttp.access")

    assert await async_setup_component(hass, "api", {})
    await start(home)
    await hass.async_add_executor_job(
        home.write_applied, "version: 1\nrooms:\n  - id: Living Room\n    name: x\n"
    )
    client = await hass_client()

    response = await client.post("/api/services/cave_heating/reload", json={})
    status, body = response.status, await response.read()

    def transport(method: str, url: str, headers: Any, payload: Any, timeout: float) -> Any:
        return status, body

    with pytest.raises(HAError) as raised:
        HAClient("token", transport=transport).call_service("cave_heating", "reload")
    assert status == 400
    assert raised.value.status == 400
    text = str(raised.value)
    assert not text.startswith("Home Assistant answered 400: {")
    assert "Living Room" in text
    assert "previous configuration stays in effect" in text
    assert "must list at least one thermostat" in text
    # The running configuration stays in effect.
    assert home.state("climate.cave_living_room").state != "unavailable"


async def test_a_rooms_humidity_comes_from_its_thermostat_and_needs_no_area(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The room's configured humidity sensor is the thermostat's `current_humidity`.

    The sensor here has no area at all, as a Zigbee2MQTT device has none until the owner
    assigns one; an unavailable sensor makes the attribute disappear.
    """
    _, shown = await start(home, freezer)
    assert hass.states.get("sensor.living_humidity") is not None
    assert er.async_get(hass).async_get("sensor.living_humidity") is None  # not in any area
    assert home.state("climate.cave_living_room").attributes["current_humidity"] == 50

    home.set("sensor.living_humidity", "75", device_class="humidity", unit_of_measurement="%")
    await home.advance(freezer, 2 * MIN)
    assert home.state("climate.cave_living_room").attributes["current_humidity"] == 75
    assert shown.titles == ["High humidity"]
    assert shown.messages == ["Wohnzimmer: humidity is 75 %, time to air the room"]

    home.set("sensor.living_humidity", "unavailable")
    await home.advance(freezer, 2 * MIN)
    assert "current_humidity" not in home.state("climate.cave_living_room").attributes
    assert shown.titles == ["High humidity"], "kept while there is no reading"

    home.set("sensor.living_humidity", "55", device_class="humidity", unit_of_measurement="%")
    await home.advance(freezer, 2 * MIN)
    assert shown.current == {}


async def test_high_humidity_begins_and_ends_at_most_five_minutes_later(
    hass: HomeAssistant, home: FakeHome, freezer: FrozenDateTimeFactory
) -> None:
    """The package reads ``current_humidity`` of the room thermostat, which holds a change of
    less than 2 % for up to five minutes (work package 78, V1 and V2). Above 70 % it begins,
    below 65 % it ends."""
    _, shown = await start(home, freezer)

    async def humidity(value: str, minutes: int) -> None:
        home.set("sensor.living_humidity", value, unit_of_measurement="%")
        await home.settle()
        for _ in range(minutes):
            await home.advance(freezer, MIN)

    async def show(value: str) -> None:
        await humidity(value, 0)

    await show("69.5")  # a step: the last write
    await humidity("70.5", 3)
    assert "High humidity" not in shown.titles, "held: less than 2 %"
    await humidity("70.5", 3)
    assert "High humidity" in shown.titles, "five minutes later, and the check of the next minute"

    await show("68")  # steps: the last write is of 65.5
    await show("65.5")
    await humidity("64.5", 3)
    assert "High humidity" in shown.titles, "held: less than 2 %"
    await humidity("64.5", 3)
    assert "High humidity" not in shown.titles
