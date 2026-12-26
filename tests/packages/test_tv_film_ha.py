"""A lamp follows the film (concept section 23.2, rule F13), in a running Home Assistant with
simulated time: the helpers of ``packages/cave_tv.yaml`` and ``packages/cave_lamps.yaml``, the
automations the generator makes from a ``tv.yaml`` with ``film_lamp`` and from the lamps' file
(for "Good night", "Everything off" and the dusk rule), and stand-ins for the lamp and the TV.
``cast`` is set by hand: no real TV has shown yet what it says.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.trace.util import async_list_traces
from homeassistant.config import merge_packages_config
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict

from tests.cave_heating.fakes import async_fire_time_changed_exact
from tests.packages.helpers import _fail
from tests.packages.test_tv_ha import LAMPS, PACKAGE, settle
from tools import lamps as lamp_file
from tools import tv

TV = "media_player.tv"
CAST = "media_player.cast"
LAMP = "switch.lamp"
OCCUPIED = "binary_sensor.cave_home_occupied"
MODE = "select.cave_home_mode"
HOLIDAY = "sensor.cave_holiday"
FILM = "automation.cave_tv_film_lamp"
WELCOME = "automation.cave_tv_music_when_coming_home"
EVERYTHING_OFF, GOOD_NIGHT = lamp_file.EVERYTHING_OFF_BUTTON, lamp_file.GOOD_NIGHT_BUTTON
APP = "Netflix"
NOW = "2026-12-23 20:00:00+00:00"
FILE: dict[str, Any] = {
    "version": 1,
    "name": "Living room TV",
    "tv": TV,
    "cast": CAST,
    "film_lamp": {"lamp": "reading", "apps": [APP, "YouTube"]},
}
HEATING = lamp_file.Heating(rooms={}, presence=True, holiday=True)


def lamps(entity: str = LAMP, off_at: str | None = None) -> lamp_file.Lamps:
    lamp: dict[str, Any] = {"id": "reading", "name": "Reading lamp", "entity": entity}
    if off_at:
        lamp["dusk"] = {"off_at": off_at}
    return lamp_file.parse({"version": 1, "lamps": [lamp], "good_night": {}}, HEATING)


def automations(lit: lamp_file.Lamps, source: dict[str, Any] = FILE) -> list[dict[str, Any]]:
    parsed = tv.parse(
        source, household=tv.Household(presence=("device_tracker.phone",)), lamps=["reading"]
    )
    found = tv.automations(parsed, tv.Household(), lit=lit)
    loaded: list[dict[str, Any]] = yaml.safe_load(tv.render_automations(found))
    # The music's own automation is its test's; here only its last run counts.
    return [item for item in loaded if item["id"] != tv.WELCOME_ID]


class Home:
    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.calls: list[tuple[str, str]] = []
        self.pending: list[tuple[float, str, str]] = []
        self.reports: float = 0  # seconds until the lamp's plug reports; negative: never
        self.tv_follows: float = 2.0
        for domain in ("switch", "light"):
            for service in ("turn_on", "turn_off"):
                hass.services.async_register(domain, service, self._lamp)
        hass.services.async_register("media_player", "turn_off", self._tv_off)
        hass.services.async_register("media_player", "turn_on", self._never)

    async def _never(self, call: ServiceCall) -> None:
        raise AssertionError("the TV is never switched on")

    async def _lamp(self, call: ServiceCall) -> None:
        (entity,) = (
            [call.data["entity_id"]]
            if isinstance(call.data["entity_id"], str)
            else (call.data["entity_id"])
        )
        self.calls.append((call.service, entity))
        state = "on" if call.service == "turn_on" else "off"
        if self.reports == 0:
            self.hass.states.async_set(entity, state)
        elif self.reports > 0:
            self.pending.append((dt_util.utcnow().timestamp() + self.reports, entity, state))

    async def _tv_off(self, call: ServiceCall) -> None:
        self.pending.append((dt_util.utcnow().timestamp() + self.tv_follows, TV, "off"))

    async def put(self, entity: str, state: str, **attributes: Any) -> None:
        self.hass.states.async_set(entity, state, attributes)
        await settle()

    async def cast(self, state: str, app: str | None = APP) -> None:
        await self.put(CAST, state, **({"app_name": app} if app else {}))

    async def passes(self, seconds: float = 0, step: float = 0.5, **delta: float) -> None:
        left = seconds + timedelta(**delta).total_seconds()
        step = max(step, left / 500)
        while left > 0.001:
            tick = min(step, left)
            self.freezer.tick(timedelta(seconds=tick))
            left -= tick
            now = dt_util.utcnow().timestamp()
            due = [p for p in self.pending if p[0] <= now + 0.001]
            self.pending = [p for p in self.pending if p not in due]
            for _, entity, state in due:
                self.hass.states.async_set(entity, state)
            async_fire_time_changed_exact(self.hass)
            await settle()

    async def press(self, button: str) -> None:
        await self.passes(0.1)
        await self.hass.services.async_call(
            "input_button", "press", {"entity_id": button}, blocking=True
        )
        await settle()

    async def film(self) -> None:
        """A film starts: the app opens, buffers and plays."""
        await self.cast("idle")
        await self.cast("buffering")
        await self.cast("playing")

    async def pause(self, seconds: float = 4) -> None:
        await self.cast("paused")
        await self.passes(seconds)

    def lamp(self, entity: str = LAMP) -> str:
        state = self.hass.states.get(entity)
        assert state is not None
        return state.state

    def services(self) -> list[str]:
        return [service for service, _ in self.calls]


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return False


@pytest.fixture
def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    freezer.move_to(NOW)
    return Home(hass, freezer)


async def set_up(
    house: Home,
    *,
    lit: lamp_file.Lamps | None = None,
    source: dict[str, Any] = FILE,
    others: bool = False,
    entity: str = LAMP,
    lamp: str = "on",
) -> None:
    """``others``: the lamps' own automations (B3, B9, B10) and F1's off."""
    hass = house.hass
    await hass.config.async_set_time_zone("UTC")
    hass.config.latitude, hass.config.longitude = 52.0, 13.0
    lit = lit or lamps(entity)
    for name, state in (
        (entity, lamp),
        (TV, "on"),
        (OCCUPIED, "on"),
        (MODE, "auto"),
        (HOLIDAY, "off"),
    ):
        hass.states.async_set(name, state)
    hass.states.async_set(CAST, "off")
    packages = {
        "cave_tv": load_yaml_dict(str(PACKAGE)),
        "cave_lamps": load_yaml_dict(str(LAMPS)),
    }
    assert await async_setup_component(hass, "persistent_notification", {})
    merged = await merge_packages_config(hass, {}, packages, _fail)
    made = automations(lit, source)
    if others:
        made += yaml.safe_load(lamp_file.render_automations(lamp_file.automations(lit)))
    else:
        made = [item for item in made if item["id"] == tv.FILM_ID]
    merged["automation tv"] = made
    for domain in ("input_boolean", "input_button", "input_text", "automation"):
        assert await async_setup_component(hass, domain, merged), domain
    await settle()


async def darkened(house: Home) -> None:
    await house.film()
    await house.passes(2)
    assert house.lamp() == "off"
    house.calls.clear()


# ---- the film starts ---------------------------------------------------------------------------


@pytest.mark.parametrize("before", ["paused", "idle", "off"])
async def test_the_lamp_goes_off_when_a_film_starts(house: Home, before: str) -> None:
    await set_up(house)
    await house.cast(before)

    await house.cast("playing")

    assert house.calls == [("turn_off", LAMP)]
    assert house.lamp() == "off"


async def test_a_film_that_buffers_first_is_waited_for(house: Home) -> None:
    await set_up(house)
    await house.cast("idle")
    await house.cast("buffering")
    await house.passes(20)
    assert house.calls == []

    await house.cast("playing")

    assert house.services() == ["turn_off"]


async def test_a_film_that_never_plays_leaves_the_lamp(house: Home) -> None:
    await set_up(house)
    await house.cast("idle")
    await house.cast("buffering")
    await house.passes(90)
    await house.cast("paused")
    await house.passes(10)

    assert house.calls == []


@pytest.mark.parametrize("app", ["Spotify", None])
async def test_an_app_that_is_not_named_does_nothing(house: Home, app: str | None) -> None:
    await set_up(house)
    await house.cast("idle", app)

    await house.cast("playing", app)
    await house.pause()

    assert house.calls == []


@pytest.mark.parametrize(("entity", "state"), [(LAMP, "off"), (TV, "off"), (LAMP, "unavailable")])
async def test_a_lamp_that_was_off_or_a_tv_that_is_off_does_nothing(
    house: Home, entity: str, state: str
) -> None:
    await set_up(house)
    await house.put(entity, state)

    await house.film()
    await house.pause()
    await house.cast("playing")
    await house.pause()

    assert house.calls == []


async def test_a_lamp_switched_off_while_the_film_buffers_stays_off(house: Home) -> None:
    await set_up(house)
    await house.cast("idle")
    await house.cast("buffering")
    await house.put(LAMP, "off")

    await house.cast("playing")
    await house.pause()

    assert house.calls == []


@pytest.mark.parametrize("before", ["unavailable", "unknown"])
async def test_a_cast_that_comes_back_playing_is_no_start(house: Home, before: str) -> None:
    await set_up(house)
    await house.cast(before)

    await house.cast("playing")

    assert house.calls == []


async def test_a_plug_that_does_not_report_ends_the_run(house: Home) -> None:
    house.reports = -1
    await set_up(house)
    await house.film()
    await house.passes(10)

    # Somebody switches it off by hand later: that lamp is not the film's to switch on.
    await house.put(LAMP, "off")

    await house.pause()

    assert house.services() == ["turn_off"]


async def test_a_slow_plug_is_waited_for(house: Home) -> None:
    house.reports = 2
    await set_up(house)
    await house.film()
    await house.passes(5)

    await house.pause()

    assert house.services() == ["turn_off", "turn_on"]


async def test_a_light_is_switched_by_its_own_services(house: Home) -> None:
    await set_up(house, entity="light.lamp")

    await house.film()
    await house.passes(2)
    await house.pause()

    assert house.calls == [("turn_off", "light.lamp"), ("turn_on", "light.lamp")]


# ---- row 1: on again ---------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["paused", "idle", "off"])
async def test_it_goes_on_again_after_three_seconds_stopped(house: Home, state: str) -> None:
    await set_up(house)
    await darkened(house)

    await house.cast(state)
    await house.passes(2.5)
    assert house.calls == []
    await house.passes(1)

    assert house.calls == [("turn_on", LAMP)]


async def test_it_goes_on_again_when_the_tv_goes_off(house: Home) -> None:
    await set_up(house)
    await darkened(house)

    await house.put(TV, "off")

    assert house.calls == [("turn_on", LAMP)]


async def test_a_stop_during_the_switching_off_counts(house: Home) -> None:
    """``cast`` pauses before the plug has reported: the run has not begun to wait yet."""
    house.reports = 2
    await set_up(house)
    await house.film()
    await house.cast("paused")
    await house.passes(10)

    assert house.services() == ["turn_off", "turn_on"]


async def test_a_short_pause_before_the_plug_reports_does_nothing(house: Home) -> None:
    house.reports = 2
    await set_up(house)
    await house.film()
    await house.passes(1.5)
    await house.pause(1)
    assert house.lamp() == "off"  # the plug has reported during the pause

    await house.cast("playing")
    await house.passes(30)

    assert house.services() == ["turn_off"]


async def test_a_pause_of_one_second_and_buffering_do_nothing(house: Home) -> None:
    await set_up(house)
    await darkened(house)

    await house.pause(1)
    await house.cast("playing")
    await house.cast("buffering")
    await house.passes(30)
    await house.cast("playing")

    assert house.calls == []


async def test_play_and_pause_ten_times_in_a_minute(house: Home) -> None:
    await set_up(house)
    await darkened(house)

    for _ in range(10):
        await house.pause(1)
        await house.cast("playing")
        await house.passes(5)

    assert house.calls == []


async def test_a_pause_and_play_darkens_and_lights_again(house: Home) -> None:
    await set_up(house)
    await darkened(house)

    await house.pause()
    await house.cast("playing")
    await house.pause()

    assert house.services() == ["turn_on", "turn_off", "turn_on"]


@pytest.mark.parametrize("between", ["buffering", "idle"])
async def test_the_next_video_of_a_list_leaves_it_dark(house: Home, between: str) -> None:
    await set_up(house)
    await darkened(house)

    await house.cast(between)
    await house.passes(1)
    await house.cast("playing")
    await house.passes(30)

    assert house.calls == []


@pytest.mark.parametrize(
    ("entity", "state"), [(OCCUPIED, "off"), (OCCUPIED, "unavailable"), (OCCUPIED, "unknown")]
)
async def test_nothing_goes_on_without_somebody_seen_at_home(
    house: Home, entity: str, state: str
) -> None:
    await set_up(house)
    await darkened(house)
    if state == "off":  # the change to away ends the run; unavailable and unknown do not
        await house.put(entity, "unavailable")
    await house.put(entity, state)

    await house.pause()

    assert house.calls == []


# ---- row 2: left alone -------------------------------------------------------------------------


async def test_a_lamp_somebody_switched_is_left_alone(house: Home) -> None:
    await set_up(house)
    await darkened(house)
    await house.put(LAMP, "on")
    await house.put(LAMP, "off")

    await house.pause()

    assert house.calls == []


async def test_a_buffering_after_a_hand_switched_it_on_leaves_it_on(house: Home) -> None:
    await set_up(house)
    await darkened(house)
    await house.put(LAMP, "on")

    await house.cast("buffering")
    await house.cast("playing")
    await house.passes(10)

    assert house.calls == []
    assert house.lamp() == "on"


async def test_a_lamp_that_goes_unavailable_is_left_alone(house: Home) -> None:
    await set_up(house)
    await darkened(house)
    await house.put(LAMP, "unavailable")
    await house.put(LAMP, "off")

    await house.pause()

    assert house.calls == []


@pytest.mark.parametrize("button", [GOOD_NIGHT, EVERYTHING_OFF])
async def test_a_button_that_changes_nothing_ends_the_run(house: Home, button: str) -> None:
    await set_up(house)
    await darkened(house)

    await house.press(button)
    await house.pause()
    await house.put(TV, "off")

    assert house.calls == []


@pytest.mark.parametrize("button", [GOOD_NIGHT, EVERYTHING_OFF])
@pytest.mark.parametrize("tv_follows", [0.5, 2.0, 8.0])
@pytest.mark.parametrize("reports", [0, 2])
async def test_good_night_during_a_film_leaves_tv_and_lamp_off(
    house: Home, button: str, tv_follows: float, reports: float
) -> None:
    house.tv_follows, house.reports = tv_follows, reports
    await set_up(house, others=True)
    await house.film()
    await house.passes(5)
    assert house.lamp() == "off"

    await house.press(button)
    await house.cast("paused")
    await house.passes(60)

    assert house.lamp() == "off"
    assert house.hass.states.get(TV).state == "off"
    assert "turn_on" not in house.services()


@pytest.mark.parametrize("after", [0.5, 1.5])
async def test_good_night_while_the_plug_has_not_reported_yet(house: Home, after: float) -> None:
    house.reports = 2
    await set_up(house, others=True)
    await house.film()
    await house.passes(after)

    await house.press(GOOD_NIGHT)
    await house.passes(60)

    assert house.lamp() == "off"
    assert "turn_on" not in house.services()


async def test_good_night_while_the_film_still_buffers(house: Home) -> None:
    house.reports = 2
    await set_up(house)
    await house.cast("idle")
    await house.cast("buffering")

    await house.press(GOOD_NIGHT)
    await house.cast("playing")
    await house.passes(10)

    assert house.calls == []


@pytest.mark.parametrize(
    ("entity", "state"), [(OCCUPIED, "off"), (MODE, "away"), (HOLIDAY, "holiday")]
)
async def test_a_home_that_becomes_away_ends_the_run(house: Home, entity: str, state: str) -> None:
    await set_up(house)
    await darkened(house)
    before = house.hass.states.get(entity).state

    await house.put(entity, state)
    await house.put(entity, before)  # back again: the run has ended all the same
    await house.pause()

    assert house.calls == []


async def test_a_home_already_away_gets_no_lamp(house: Home) -> None:
    await set_up(house)
    await house.put(MODE, "away")
    await house.film()
    await house.passes(2)

    await house.pause()

    assert house.services() == ["turn_off"]


@pytest.mark.parametrize(
    ("off_at", "start", "again"),
    [
        ("20:30", NOW, []),  # passes during the film
        ("23:00", NOW, ["turn_on"]),  # does not
        ("19:00", NOW, ["turn_on"]),  # had passed before the film began
        ("00:30", "2026-12-23 23:45:00+00:00", []),  # after midnight
        ("23:50", "2026-12-23 23:45:00+00:00", []),  # before midnight, stopped after it
    ],
)
async def test_the_off_time_of_dusk(house: Home, off_at: str, start: str, again: list[str]) -> None:
    house.freezer.move_to(start)
    await set_up(house, lit=lamps(off_at=off_at))
    await darkened(house)

    await house.passes(hours=1)
    await house.pause()

    assert house.services() == again


async def test_an_off_time_that_passes_before_the_plug_has_reported(house: Home) -> None:
    house.reports = 3
    house.freezer.move_to("2026-12-23 20:29:58+00:00")
    await set_up(house, lit=lamps(off_at="20:30"))
    await house.film()
    await house.passes(10)

    await house.pause()

    assert house.services() == ["turn_off"]


# ---- row 3: stays off --------------------------------------------------------------------------


@pytest.mark.parametrize("entity", [CAST, TV])
@pytest.mark.parametrize("state", ["unavailable", "unknown"])
async def test_a_tv_or_cast_that_is_gone_leaves_it_off(
    house: Home, entity: str, state: str
) -> None:
    await set_up(house)
    await darkened(house)

    await house.put(entity, state)
    await house.passes(5)
    await house.cast("paused")
    await house.passes(5)

    assert house.calls == []


@pytest.mark.parametrize("entity", [CAST, TV])
async def test_a_tv_or_cast_lost_before_the_plug_reports_leaves_it_off(
    house: Home, entity: str
) -> None:
    house.reports = 2
    await set_up(house)
    await house.film()
    await house.put(entity, "unavailable")
    await house.passes(10)

    await house.cast("paused")
    await house.passes(5)

    assert house.services() == ["turn_off"]


async def test_a_tv_switched_off_before_the_plug_reports_brings_it_back(house: Home) -> None:
    """``cast`` goes with the TV: that the TV is ``off`` counts, not that ``cast`` is lost."""
    house.reports = 2
    await set_up(house)
    await house.film()
    await house.cast("unavailable")
    await house.put(TV, "off")
    await house.passes(10)

    assert house.services() == ["turn_off", "turn_on"]


async def test_a_cast_gone_for_a_second_counts_for_nothing(house: Home) -> None:
    await set_up(house)
    await darkened(house)

    await house.cast("unavailable")
    await house.passes(1)
    await house.pause()

    assert house.services() == ["turn_on"]


async def test_after_five_hours_it_stays_off(house: Home) -> None:
    await set_up(house)
    await darkened(house)

    await house.passes(hours=5, seconds=10)
    await house.pause()

    assert house.calls == []


async def test_a_start_with_a_film_paused_and_the_lamp_off_does_nothing(house: Home) -> None:
    await set_up(house, lamp="off")
    await house.cast("paused")
    await house.passes(10)

    assert house.calls == []


# ---- the music of coming home -------------------------------------------------------------------


@pytest.mark.parametrize(("ago", "calls"), [(30, []), (119, []), (130, ["turn_off"])])
async def test_the_music_is_no_film(house: Home, ago: float, calls: list[str]) -> None:
    source = {**FILE, "welcome": {"video": "example-id_", "from": "14:00", "until": "21:00",
                                  "volume": 30}}  # fmt: skip
    await set_up(house, source=source)
    await house.put(WELCOME, "on", last_triggered=dt_util.utcnow() - timedelta(seconds=ago))

    await house.cast("off", "YouTube")
    await house.cast("playing", "YouTube")

    assert house.services() == calls


# ---- what it leaves behind ----------------------------------------------------------------------


async def test_no_trace_is_kept_and_no_error_logged(
    house: Home, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING)
    await set_up(house)
    await darkened(house)
    await house.cast("playing", "A title")
    await house.pause()

    assert await async_list_traces(house.hass, "automation", f"automation.{tv.FILM_ID}") == []
    (item,) = [a for a in automations(lamps()) if a["id"] == tv.FILM_ID]
    assert item["trace"] == {"stored_traces": 0}
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


@pytest.mark.parametrize(
    "lit", [lamps(), lamps("light.lamp", "22:00")], ids=["a switch", "a light with dusk"]
)
def test_the_automation_switches_its_lamp_and_nothing_else(lit: lamp_file.Lamps) -> None:
    (item,) = [a for a in automations(lit) if a["id"] == tv.FILM_ID]
    lamp = lit.lamps[0]
    found: list[tuple[str, str]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "action" in node:
                found.append((node["action"], node["target"]["entity_id"]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(item)

    assert found == [
        (f"{lamp.domain}.turn_off", lamp.entity),
        (f"{lamp.domain}.turn_on", lamp.entity),
    ]
