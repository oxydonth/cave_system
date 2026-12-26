"""The music when somebody comes home (concept section 23.2, rules F8 to F12), in a running Home
Assistant with simulated time: the helpers of ``packages/cave_tv.yaml`` and
``packages/cave_lamps.yaml``, the automations the generator makes from a ``tv.yaml`` with
``welcome``, and a stand-in TV that behaves as measured. It wakes in YouTube and goes on with the
last video by itself, ``POWER`` toggles it, and its state follows a key after 1.7 to 3.5 seconds.

Most tests set the home's entities by hand, so that each condition can be broken alone. The tests
of what an arrival is run against the real ``cave_heating``.

``androidtvremote2`` reports ``on`` and the app in front in separate messages, and after a start
of Home Assistant the app is empty at first. So the stand-in says ``on`` first, and the app a
moment later.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.trace.util import async_list_traces
from homeassistant.config import merge_packages_config
from homeassistant.core import Event, HomeAssistant, ServiceCall, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import mock_restore_cache

from tests.cave_heating.fakes import FakeHome, async_fire_time_changed_exact, config, room
from tests.packages.helpers import _fail
from tests.packages.test_tv_ha import LAMPS, PACKAGE, settle
from tools import tv

TV = "media_player.tv"
CAST = "media_player.cast"
LAMP = "switch.lamp"
PHONE_A = "device_tracker.phone_a"
PHONE_B = "device_tracker.phone_b"
GUEST = "input_boolean.guest"
OCCUPIED = "binary_sensor.cave_home_occupied"
MODE = "select.cave_home_mode"
HOLIDAY = "sensor.cave_holiday"
SWITCH = "input_boolean.cave_tv_welcome"
WELCOME = "automation.cave_tv_music_when_coming_home"
OFF, EVERYTHING_OFF, GOOD_NIGHT = tv.BUTTONS
YOUTUBE = "com.google.android.youtube.tv"
VIDEO = "example-id_"
NOW = "2026-12-23 15:00:00+00:00"
"""A Wednesday afternoon, inside the hours of the file."""

WELCOME_KEYS: dict[str, Any] = {"video": VIDEO, "from": "14:00", "until": "21:00", "volume": 30}
FILE: dict[str, Any] = {
    "version": 1,
    "name": "Living room TV",
    "tv": TV,
    "cast": CAST,
    "welcome": WELCOME_KEYS,
}
HOUSEHOLD = tv.Household(presence=(PHONE_A, PHONE_B), holiday=True, guest_switches=(GUEST,))


def file(receiver: bool = False, **welcome: Any) -> dict[str, Any]:
    keys = {**WELCOME_KEYS, **welcome}
    if receiver:
        del keys["volume"]
        return {**FILE, "receiver": True, "welcome": keys}
    return {**FILE, "welcome": keys}


def automations(
    source: dict[str, Any] | None = None,
    household: tv.Household = HOUSEHOLD,
    lamps: tuple[str, ...] = (LAMP,),
    looked: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    parsed = tv.parse(source or FILE, household=household)
    found = tv.automations(parsed, household, lamps, looked)
    loaded: list[dict[str, Any]] = yaml.safe_load(tv.render_automations(found))
    return loaded


class Home:
    """The stand-in TV and the clock."""

    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
        self.hass = hass
        self.freezer = freezer
        self.pending: list[tuple[float, int, Any]] = []
        self.count = 0
        self.calls: list[tuple[float, str, dict[str, Any]]] = []
        self.power: list[float] = []
        self.screen_on = False
        self.follows: float | None = 2.0  # seconds until ``on``; None: it never comes
        self.app = YOUTUBE  # the app in front after a wake
        self.app_after = 0.3  # seconds from ``on`` to the message that names it
        self.app_before: str | None = ""  # what stands until then
        self.app_known = True
        self.last_title = "The last video"
        self.title = "Music for a calm evening"
        self.level = 0.95
        self.takes_volume = True
        self.cast_away = False
        self.no_level = False
        self.gone_after: float | None = None  # with "Screenless Service" the TV stays `off`
        self.turn_on_fails = False
        self.play_fails = False
        self.title_read = True  # whether cast ever names what it plays
        for service, handler in (
            ("turn_on", self._turn_on),
            ("turn_off", self._turn_off),
            ("volume_set", self._volume_set),
            ("play_media", self._play_media),
        ):
            hass.services.async_register("media_player", service, handler)
        hass.states.async_set(TV, "off")
        hass.states.async_set(CAST, "off", {"volume_level": 0.95})
        self.watched: list[tuple[float, str, str]] = []

    # -- the stand-in ----------------------------------------------------------------------

    def now(self) -> float:
        return dt_util.utcnow().timestamp()

    def later(self, seconds: float, what: Any) -> None:
        self.count += 1
        self.pending.append((self.now() + seconds, self.count, what))

    def set_tv(self, state: str) -> None:
        attributes: dict[str, Any] = {}
        if state == "on":
            app = self.app if self.app_known else self.app_before
            attributes = {"volume_level": self.level}
            if app is not None:
                attributes["app_id"] = app
            if self.no_level:
                del attributes["volume_level"]
        self.hass.states.async_set(TV, state, attributes)

    def set_cast(self, state: str, title: str | None = None) -> None:
        attributes: dict[str, Any] = {"volume_level": self.level}
        if title is not None and self.title_read:
            attributes["media_title"] = title
        if self.cast_away:  # an unavailable entity has no attributes
            state, attributes = "unavailable", {}
        self.hass.states.async_set(CAST, state, attributes)

    def _record(self, call: ServiceCall) -> None:
        self.calls.append((self.now(), call.service, dict(call.data)))

    def _key(self) -> None:
        """``POWER`` toggles the screen; the state follows."""
        self.power.append(self.now())
        self.screen_on = not self.screen_on
        if self.screen_on:
            if self.follows is not None:
                self.later(self.follows, self._woke)
        else:
            self.later(2.0, lambda: self.set_tv("off"))
            self.later(2.0, lambda: self.set_cast("off"))
            if self.gone_after is not None:
                self.later(self.gone_after, lambda: self.set_tv("unavailable"))

    def _woke(self) -> None:
        if not self.screen_on:
            return
        self.app_known = False
        self.set_tv("on")
        self.later(self.app_after, self._names_the_app)
        self.set_cast("off")
        if self.app == YOUTUBE:
            # The last video goes on by itself, one to two seconds after `on`.
            self.later(1.5, lambda: self.set_cast("playing", self.last_title))

    def _names_the_app(self) -> None:
        self.app_known = True
        state = self.hass.states.get(TV)
        if state is not None and state.state == "on":
            self.set_tv("on")

    async def _turn_on(self, call: ServiceCall) -> None:
        self._record(call)
        assert call.data["entity_id"] in (TV, [TV])
        if self.turn_on_fails:
            raise HomeAssistantError("connection closed")
        state = self.hass.states.get(TV)
        if state is not None and state.state == "off":
            self._key()

    async def _turn_off(self, call: ServiceCall) -> None:
        self._record(call)
        state = self.hass.states.get(TV)
        if state is not None and state.state == "on":
            self._key()

    async def _volume_set(self, call: ServiceCall) -> None:
        self._record(call)
        assert call.data["entity_id"] in (CAST, [CAST])
        if not self.takes_volume:
            return
        level = call.data["volume_level"]

        def take() -> None:
            self.level = level
            state = self.hass.states.get(TV)
            if state is not None and state.state == "on":
                self.set_tv("on")

        self.later(0.5, take)

    async def _play_media(self, call: ServiceCall) -> None:
        self._record(call)
        assert call.data["entity_id"] in (TV, [TV])
        assert call.data["media_content_type"] == "url"
        if self.play_fails:
            raise HomeAssistantError("connection closed")

        def youtube() -> None:
            self.app = YOUTUBE
            self.set_tv("on")

        self.later(0.6, youtube)
        self.later(5.2, lambda: self.set_cast("playing", self.title))

    # -- time ------------------------------------------------------------------------------

    async def passes(self, seconds: float = 0, step: float = 0.5, **delta: float) -> None:
        end = self.now() + seconds + timedelta(**delta).total_seconds()
        while (left := end - self.now()) > 0:
            tick = min(step, left)
            for due, _, _ in sorted(self.pending)[:1]:
                tick = min(tick, max(due - self.now(), 0.001))
            self.freezer.tick(timedelta(seconds=tick))
            due_now = sorted(p for p in self.pending if p[0] <= self.now() + 0.0001)
            self.pending = [p for p in self.pending if p not in due_now]
            for _, _, what in due_now:
                what()
            async_fire_time_changed_exact(self.hass)
            await settle()

    async def press(self, button: str) -> None:
        await self.hass.services.async_call(
            "input_button", "press", {"entity_id": button}, blocking=True
        )
        await settle()

    async def switch(self, on: bool) -> None:
        await self.hass.services.async_call(
            "input_boolean", "turn_on" if on else "turn_off", {"entity_id": SWITCH}, blocking=True
        )
        await settle()

    async def put(self, entity: str, state: str | None, **attributes: Any) -> None:
        if state is None:
            self.hass.states.async_remove(entity)
        else:
            self.hass.states.async_set(entity, state, attributes)
        await settle()

    async def arrive(self) -> None:
        """Somebody comes home: a phone says so, and the occupancy sensor follows."""
        self.hass.states.async_set(PHONE_A, "home")
        self.hass.states.async_set(OCCUPIED, "on")
        await settle()

    async def leave(self) -> None:
        self.hass.states.async_set(PHONE_A, "not_home")
        self.hass.states.async_set(OCCUPIED, "off")
        await settle()

    # -- what was called -------------------------------------------------------------------

    def done(self, service: str) -> list[tuple[float, dict[str, Any]]]:
        return [(at, data) for at, name, data in self.calls if name == service]

    def services(self) -> list[str]:
        return [name for _, name, _ in self.calls]

    def state(self) -> str:
        state = self.hass.states.get(TV)
        assert state is not None
        return state.state


@pytest.fixture
def expected_lingering_tasks() -> bool:
    return False


@pytest.fixture
def house(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Home:
    freezer.move_to(NOW)
    return Home(hass, freezer)


async def set_up(
    house: Home,
    source: dict[str, Any] | None = None,
    *,
    household: tv.Household = HOUSEHOLD,
    empty: bool = True,
    hours: float = 2,
    home: bool = True,
    switched_on: bool = True,
    looked: tuple[str, ...] = (),
) -> None:
    """The packages and the automations. ``home``: the home's entities are set by hand; ``empty``:
    nobody has been home for ``hours``."""
    hass = house.hass
    await hass.config.async_set_time_zone("UTC")
    if home:
        start = dt_util.utcnow()
        house.freezer.move_to(start - timedelta(hours=hours))
        hass.states.async_set(PHONE_A, "not_home" if empty else "home")
        hass.states.async_set(PHONE_B, "not_home")
        hass.states.async_set(OCCUPIED, "off" if empty else "on")
        hass.states.async_set(MODE, "auto")
        hass.states.async_set(HOLIDAY, "off")
        hass.states.async_set(GUEST, "off")
        hass.states.async_set(LAMP, "off")
        house.freezer.move_to(start)
    assert await async_setup_component(hass, "persistent_notification", {})
    packages = {
        "cave_tv": load_yaml_dict(str(PACKAGE)),
        "cave_lamps": load_yaml_dict(str(LAMPS)),
    }
    merged = await merge_packages_config(hass, {}, packages, _fail)
    merged["automation tv"] = automations(source, household, looked=looked)
    for domain in ("input_boolean", "input_button", "input_text", "automation"):
        assert await async_setup_component(hass, domain, merged), domain
    await settle()
    if switched_on:
        await house.switch(True)


def links(house: Home) -> list[str]:
    return [data["media_content_id"] for _, data in house.done("play_media")]


# ---- F10: on, proof, volume, link ---------------------------------------------------------------


async def test_an_arrival_wakes_the_tv_sets_the_level_and_sends_the_link(house: Home) -> None:
    await set_up(house)

    await house.arrive()
    await house.passes(30)

    assert house.services() == ["turn_on", "volume_set", "play_media"]
    assert links(house) == [f"vnd.youtube://{VIDEO}"]
    ((on, _),) = house.done("turn_on")
    ((level, data),) = house.done("volume_set")
    ((link, _),) = house.done("play_media")
    woke = on + 2.0
    # The level is set as soon as the TV is on, and the link follows 5 seconds after `on`.
    assert level - woke < 1
    assert data["volume_level"] == pytest.approx(0.3)
    assert link - woke >= 5
    assert link - woke < 6.5
    assert house.state() == "on"
    assert len(house.power) == 1


async def test_a_tv_at_a_high_level_gets_no_link_before_the_level_is_down(house: Home) -> None:
    await set_up(house)
    taken: list[float] = []
    original = house._volume_set

    async def slow(call: ServiceCall) -> None:
        def late() -> None:
            house.level = call.data["volume_level"]
            house.set_tv("on")
            taken.append(house.now())

        await original(call)
        house.pending = house.pending[:-1]
        house.later(8, late)

    house.hass.services.async_register("media_player", "volume_set", slow)

    await house.arrive()
    await house.passes(30)

    ((link, _),) = house.done("play_media")
    assert link >= taken[0]


async def test_behind_a_receiver_nothing_is_set(house: Home) -> None:
    await set_up(house, file(receiver=True))

    await house.arrive()
    await house.passes(30)

    assert house.services() == ["turn_on", "play_media"]


async def test_a_slow_wake_still_gets_the_link(house: Home) -> None:
    house.follows = 3.5
    await set_up(house)

    await house.arrive()
    await house.passes(30)

    assert len(links(house)) == 1


@pytest.mark.parametrize(
    ("follows", "powers"),
    [(None, 1), (25.0, 1)],
    ids=["never", "after 25 seconds"],
)
async def test_a_tv_that_does_not_come_on_in_time_gets_no_link_and_no_second_key(
    house: Home, follows: float | None, powers: int
) -> None:
    house.follows = follows
    await set_up(house)

    await house.arrive()
    await house.passes(60)

    assert links(house) == []
    assert len(house.power) == powers
    assert house.services() == ["turn_on"]


@pytest.mark.parametrize("state", ["off", "unavailable"])
async def test_a_tv_that_goes_away_during_the_proof_gets_no_link(house: Home, state: str) -> None:
    await set_up(house)

    await house.arrive()
    await house.passes(4)
    await house.put(TV, state)
    await house.passes(1)
    house.set_tv("on")
    await house.passes(30)

    assert links(house) == []
    assert house.services().count("turn_on") == 1
    assert "turn_off" not in house.services()


async def test_another_app_in_front_is_somebodys_hand(house: Home) -> None:
    await set_up(house)

    await house.arrive()
    await house.passes(5)
    house.app = "com.netflix.ninja"
    house.set_tv("on")
    await house.passes(30)

    assert links(house) == []
    assert "turn_off" not in house.services()
    assert house.state() == "on"


async def test_the_app_in_front_at_the_wake_may_be_any(house: Home) -> None:
    house.app = "com.example.launcher"
    await set_up(house)

    await house.arrive()
    await house.passes(30)

    assert len(links(house)) == 1


@pytest.mark.parametrize("before", [None, "", "com.example.launcher"])
@pytest.mark.parametrize("after", [0.05, 0.5, 1.5])
async def test_the_app_named_just_after_on_is_no_hand(
    house: Home, before: str | None, after: float
) -> None:
    house.app_before = before
    house.app_after = after
    await set_up(house)

    await house.arrive()
    await house.passes(60)

    assert len(links(house)) == 1
    assert house.state() == "on"


@pytest.mark.parametrize("before", [None, ""])
async def test_an_app_named_late_after_an_empty_one_is_no_hand(
    house: Home, before: str | None
) -> None:
    """After a start of Home Assistant the app may be empty for longer than the 2 seconds."""
    house.app_before = before
    house.app_after = 3.5
    await set_up(house)

    await house.arrive()
    await house.passes(60)

    assert len(links(house)) == 1


async def test_the_tv_switched_off_in_its_first_seconds_gets_no_link(house: Home) -> None:
    await set_up(house)

    await house.arrive()
    await house.passes(3)
    await house.put(TV, "off")
    await house.passes(0.5)
    house.set_tv("on")
    await house.passes(30)

    assert links(house) == []
    assert "turn_off" not in house.services()


async def test_a_tv_switched_on_by_hand_just_before_is_left_as_it_is(house: Home) -> None:
    house.screen_on = True  # Home Assistant still says off
    await set_up(house)

    await house.arrive()
    await house.passes(60)

    assert links(house) == []
    assert len(house.power) == 1
    assert "turn_off" not in house.services()


@pytest.mark.parametrize("trouble", ["no level", "not taken", "cast away"])
async def test_without_the_level_nothing_plays_and_the_tv_is_off_again(
    house: Home, trouble: str
) -> None:
    house.no_level = trouble == "no level"
    house.takes_volume = trouble != "not taken"
    house.cast_away = trouble == "cast away"
    await set_up(house)

    await house.arrive()
    await house.passes(60)

    assert links(house) == []
    assert house.services().count("turn_on") == 1
    assert house.services().count("turn_off") == 1
    assert len(house.power) == 2
    assert house.state() == "off"


async def test_a_cast_that_answers_late_still_gets_the_level_before_the_link(house: Home) -> None:
    house.cast_away = True
    await set_up(house)

    await house.arrive()
    await house.passes(6)
    assert house.services() == ["turn_on"]
    house.cast_away = False
    await house.put(CAST, "playing", media_title=house.last_title)
    await house.passes(30)

    assert house.services() == ["turn_on", "volume_set", "play_media"]


async def test_the_switch_turned_off_meanwhile_sends_no_link(house: Home) -> None:
    await set_up(house)

    await house.arrive()
    await house.passes(3)
    await house.switch(False)
    await house.passes(30)

    assert links(house) == []
    assert "turn_off" not in house.services()


async def test_a_turn_on_that_fails_ends_the_run(house: Home, expected_errors: list[str]) -> None:
    expected_errors.append(r".*connection closed.*")
    house.turn_on_fails = True
    await set_up(house)

    await house.arrive()
    await house.passes(60)

    assert house.services() == ["turn_on"]


# ---- off wins -----------------------------------------------------------------------------------


@pytest.mark.parametrize("button", tv.BUTTONS)
@pytest.mark.parametrize("half_seconds", range(0, 37))
async def test_each_off_button_wins_at_any_moment(
    house: Home, button: str, half_seconds: int
) -> None:
    """From the arrival to 10 seconds after the link (about 7 seconds after the arrival)."""
    await set_up(house)

    await house.arrive()
    await house.passes(half_seconds / 2)
    pressed = house.now()
    await house.press(button)
    await house.passes(60)

    assert house.state() == "off"
    assert not house.screen_on
    assert [at for at, _ in house.done("play_media") if at > pressed] == []
    assert house.services().count("turn_on") == 1


# ---- F11: what ends the music -------------------------------------------------------------------


async def music(house: Home, source: dict[str, Any] | None = None) -> None:
    await set_up(house, source)
    await house.arrive()
    await house.passes(100)
    assert len(links(house)) == 1
    assert house.state() == "on"


@pytest.mark.parametrize("edge", ["home empty", "leaving now", "holiday"])
async def test_the_home_becoming_away_ends_the_music(house: Home, edge: str) -> None:
    await music(house)

    await house.passes(minutes=30, step=30)
    if edge == "home empty":
        await house.leave()
    elif edge == "leaving now":
        await house.put(MODE, "away")
    else:
        await house.put(HOLIDAY, "holiday")
    await house.passes(30)

    assert house.state() == "off"
    assert len(house.power) == 2  # one on, one off, which is F1's
    assert house.services().count("turn_off") == 1


@pytest.mark.parametrize("edge", ["home empty", "leaving now", "holiday"])
@pytest.mark.parametrize("after", [30, 30 * 60])
async def test_the_music_and_off_on_leaving_together_send_one_off(
    house: Home, edge: str, after: int
) -> None:
    source = {**FILE, "off_when_leaving": True}
    await set_up(house, source)
    await house.arrive()
    await house.passes(after, step=10)

    if edge == "home empty":
        await house.leave()
    elif edge == "leaving now":
        await house.put(MODE, "away")
    else:
        await house.put(HOLIDAY, "holiday")
    await house.passes(150)

    assert house.state() == "off"
    assert not house.screen_on
    assert len(house.power) == 2  # one on, one off
    assert house.services().count("turn_on") == 1


async def test_leaving_within_the_first_minute_ends_the_music(house: Home) -> None:
    await set_up(house)

    await house.arrive()
    await house.passes(30)
    await house.put(MODE, "away")
    await house.passes(90)

    assert house.state() == "off"


async def test_the_minutes_end_the_music(house: Home) -> None:
    await music(house, file(minutes=15))
    ((link, _),) = house.done("play_media")

    await house.passes(link + 15 * 60 - house.now() - 5, step=30)
    assert house.state() == "on"
    await house.passes(30)

    assert house.state() == "off"
    assert len(house.power) == 2


async def test_the_resumed_video_is_not_taken_for_the_music(house: Home) -> None:
    """The title is read a minute after the link, so it is the music's, not the video that the
    TV went on with by itself at the wake."""
    await music(house)

    await house.put(CAST, "playing", media_title=house.last_title)
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"
    assert len(house.power) == 1


@pytest.mark.parametrize("seconds", [14, 20, 30, 55])
async def test_another_video_chosen_in_the_first_minute_stays_on(house: Home, seconds: int) -> None:
    """The link goes out about 7 seconds after the arrival, and its title shows 5 seconds
    later. What is chosen after that is somebody's, at the minute and at the end."""
    await set_up(house, file(minutes=15))
    await house.arrive()
    await house.passes(seconds)

    assert len(links(house)) == 1
    await house.put(CAST, "playing", media_title="A film somebody chose")
    await house.passes(minutes=20, step=10)
    await house.leave()
    await house.passes(30)

    assert house.state() == "on"
    assert len(house.power) == 1
    assert "turn_off" not in house.services()


async def test_yesterdays_music_going_on_at_the_wake_still_ends(house: Home) -> None:
    """The title before the link is then the music's own: the one that stands 15 seconds after
    the link is taken."""
    house.last_title = house.title
    await music(house, file(minutes=15))

    await house.passes(minutes=20, step=10)

    assert house.state() == "off"


async def test_a_choice_over_yesterdays_music_stays_on(house: Home) -> None:
    house.last_title = house.title
    await set_up(house, file(minutes=15))
    await house.arrive()
    await house.passes(30)

    await house.put(CAST, "playing", media_title="A film somebody chose")
    await house.passes(minutes=20, step=10)

    assert house.state() == "on"
    assert len(house.power) == 1


@pytest.mark.parametrize("back", [7.5, 8.0, 9.0, 10.0])
async def test_a_cast_that_answers_only_after_the_link_still_ends_the_music(
    house: Home, back: float
) -> None:
    """Without a title from before the link, the old video's, which still stands when ``cast``
    is back, is not the first that differs: the one 15 seconds after the link is read."""
    house.cast_away = True
    await set_up(house, file(receiver=True, minutes=15))
    await house.arrive()
    await house.passes(back)
    assert len(links(house)) == 1

    house.cast_away = False
    await house.put(CAST, "playing", media_title=house.last_title)
    await house.passes(minutes=20, step=10)

    assert house.state() == "off"


async def test_a_film_at_the_minute_stays_on_though_the_music_comes_back(house: Home) -> None:
    await set_up(house, file(minutes=15))
    await house.arrive()
    await house.passes(30)
    assert len(links(house)) == 1
    await house.put(CAST, "playing", media_title="A film somebody chose")
    await house.passes(60)

    await house.put(CAST, "playing", media_title=house.title)
    await house.passes(minutes=20, step=10)

    assert house.state() == "on"
    assert len(house.power) == 1


async def test_a_music_that_shows_late_ends_nothing(house: Home) -> None:
    """The old title still stands 15 seconds after the link, so the music's cannot be told."""

    def late() -> None:
        house.later(25, lambda: house.set_cast("playing", house.title))

    await set_up(house, file(minutes=15))
    original = house._play_media

    async def slow(call: ServiceCall) -> None:
        await original(call)
        house.pending = house.pending[:-1]
        late()

    house.hass.services.async_register("media_player", "play_media", slow)

    await house.arrive()
    await house.passes(minutes=20, step=10)

    assert house.state() == "on"
    assert len(house.power) == 1


@pytest.mark.parametrize(
    "choice",
    ["another app", "another video", "no title", "cast away", "idle"],
)
async def test_anything_else_is_somebodys_choice(house: Home, choice: str) -> None:
    await music(house)

    if choice == "another app":
        house.app = "com.netflix.ninja"
        house.set_tv("on")
    elif choice == "another video":
        await house.put(CAST, "playing", media_title="Something else")
    elif choice == "no title":
        await house.put(CAST, "playing")
    elif choice == "cast away":
        await house.put(CAST, "unavailable")
    else:
        await house.put(CAST, "idle", media_title=house.title)
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"
    assert len(house.power) == 1


async def test_a_title_that_could_not_be_read_ends_nothing(house: Home) -> None:
    house.title_read = False
    await music(house)

    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"


@pytest.mark.parametrize("gone", [None, 10.0], ids=["stays off", "leaves the network"])
async def test_off_and_on_by_hand_is_left_alone(house: Home, gone: float | None) -> None:
    """A TV switched off while YouTube played wakes in YouTube with the same video."""
    house.gone_after = gone
    await music(house)

    await house.put(TV, "off")
    await house.passes(20)
    house.set_tv("on")
    await house.put(CAST, "playing", media_title=house.title)
    await house.passes(20)
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"
    assert "turn_off" not in house.services()


async def test_a_pause_counts_as_the_music(house: Home) -> None:
    await music(house)

    await house.put(CAST, "paused", media_title=house.title)
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "off"


async def test_the_switch_turned_off_ends_no_music(house: Home) -> None:
    await music(house)

    await house.switch(False)
    await house.passes(minutes=5, step=10)

    assert house.state() == "on"
    await house.put(MODE, "away")
    await house.passes(30)
    assert house.state() == "off"


# ---- F8 and F9: what starts nothing ------------------------------------------------------------


Break = Any


def _put(entity: str, state: str | None, **attributes: Any) -> Break:
    async def broken(house: Home) -> None:
        await house.put(entity, state, **attributes)

    return broken


def _at(clock: str) -> Break:
    async def broken(house: Home) -> None:
        house.freezer.move_to(f"2026-12-23 {clock}+00:00")

    return broken


def _pressed(button: str, clock: str) -> Break:
    async def broken(house: Home) -> None:
        await house.put(button, f"2026-12-23T{clock}+00:00")

    return broken


async def _switch_off(house: Home) -> None:
    await house.switch(False)


async def _lamp_on(house: Home) -> None:
    await house.put(LAMP, "on")
    await house.passes(minutes=16, step=60)


async def _nobody_seen(house: Home) -> None:
    await house.put(PHONE_B, "not_home")


BROKEN: list[tuple[str, Break]] = [
    ("switch off", _switch_off),
    ("a minute before from", _at("13:59:00")),
    ("a minute after until", _at("21:01:00")),
    ("TV on", _put(TV, "on", app_id=YOUTUBE)),
    ("home mode away", _put(MODE, "away")),
    ("holiday", _put(HOLIDAY, "holiday")),
    ("lamp on for 16 minutes", _lamp_on),
    ("guest mode", _put(GUEST, "on")),
    ("good night at noon", _pressed(GOOD_NIGHT, "12:00:00")),
    *(
        (f"{entity} {state or 'missing'}", _put(entity, state))
        for entity in (SWITCH, TV, MODE, HOLIDAY, PHONE_B, GUEST)
        for state in ("unavailable", "unknown", None)
    ),
    *(
        (f"{button} {state or 'missing'}", _put(button, state))
        for button in tv.BUTTONS
        for state in ("unavailable", None)
    ),
    *((f"{button} 30 s ago", _pressed(button, "14:59:30")) for button in tv.BUTTONS),
]


@pytest.mark.parametrize(("case", "broken"), BROKEN, ids=[case for case, _ in BROKEN])
async def test_each_condition_broken_alone_starts_nothing(
    house: Home, case: str, broken: Break
) -> None:
    await set_up(house)
    await broken(house)

    await house.arrive()
    await house.passes(40)

    assert house.calls == [], case
    assert house.hass.states.get(WELCOME).attributes["last_triggered"] is None  # type: ignore[union-attr]


@pytest.mark.parametrize("state", ["unavailable", "unknown", None, "not_home"])
async def test_no_presence_entity_says_home(house: Home, state: str | None) -> None:
    await set_up(house)

    if state is None:
        house.hass.states.async_remove(PHONE_A)
    else:
        house.hass.states.async_set(PHONE_A, state)
    house.hass.states.async_set(OCCUPIED, "on")
    await house.passes(40)

    assert house.calls == []


FINE: list[tuple[str, Break]] = [
    ("nothing", _put(LAMP, "off")),
    ("at from", _at("14:00:00")),
    ("lamp unavailable", _put(LAMP, "unavailable")),
    ("lamp missing", _put(LAMP, None)),
    ("home mode off", _put(MODE, "off")),
    ("warm-up", _put(HOLIDAY, "warmup")),
    ("holiday planned", _put(HOLIDAY, "planned")),
    ("good night at 11", _pressed(GOOD_NIGHT, "11:59:00")),
    ("good night never", _put(GOOD_NIGHT, "unknown")),
    ("off button never", _put(OFF, "unknown")),
    ("everything off never", _put(EVERYTHING_OFF, "unknown")),
    *((f"{b} 61 s ago", _pressed(b, "14:58:59")) for b in (OFF, EVERYTHING_OFF)),
]


@pytest.mark.parametrize(("case", "change"), FINE, ids=[case for case, _ in FINE])
async def test_what_does_not_stand_in_the_way(house: Home, case: str, change: Break) -> None:
    await set_up(house)
    await change(house)

    await house.arrive()
    await house.passes(30)

    assert len(links(house)) == 1, case


@pytest.mark.parametrize(("minutes", "starts"), [(59, 0), (61, 1)])
async def test_the_home_has_to_be_empty_for_an_hour(house: Home, minutes: int, starts: int) -> None:
    await set_up(house, hours=minutes / 60)

    await house.arrive()
    await house.passes(30)

    assert len(links(house)) == starts


@pytest.mark.parametrize("before", ["unknown", "unavailable", "on"])
async def test_only_a_change_from_empty_is_an_arrival(house: Home, before: str) -> None:
    await set_up(house)
    await house.put(OCCUPIED, before)
    await house.passes(minutes=90, step=60)

    await house.arrive()
    await house.passes(30)

    assert house.calls == []


async def test_a_second_person_coming_home_is_no_arrival(house: Home) -> None:
    await set_up(house, empty=False)

    await house.put(PHONE_B, "home")
    await house.passes(30)

    assert house.calls == []


# ---- once a day ---------------------------------------------------------------------------------


async def again(house: Home) -> None:
    """Off, gone for two hours, and home again."""
    await house.press(OFF)
    await house.passes(30)
    await house.leave()
    await house.passes(hours=2, step=60)
    await house.arrive()
    await house.passes(30)


async def test_a_second_arrival_on_the_same_day_starts_nothing(house: Home) -> None:
    await set_up(house)
    await house.arrive()
    await house.passes(30)

    await again(house)

    assert len(links(house)) == 1
    assert house.services().count("turn_on") == 1


async def test_an_apply_that_changes_the_automation_keeps_the_day(house: Home) -> None:
    await set_up(house)
    await house.arrive()
    await house.passes(30)

    with patch(
        "homeassistant.config.load_yaml_config_file",
        return_value={"automation": automations(file(minutes=15))},
    ):
        await house.hass.services.async_call("automation", "reload", blocking=True)
    await again(house)

    assert house.services().count("turn_on") == 1


@pytest.mark.parametrize(("last", "starts"), [("2026-12-23T09:00:00+00:00", 0),
                                              ("2026-12-22T19:00:00+00:00", 1)])  # fmt: skip
async def test_a_restart_keeps_the_day(house: Home, last: str, starts: int) -> None:
    mock_restore_cache(house.hass, [State(WELCOME, "on", {"last_triggered": last})])
    await set_up(house)

    await house.arrive()
    await house.passes(30)

    assert len(links(house)) == starts


async def test_outside_the_hours_and_then_within_and_the_next_day(house: Home) -> None:
    house.freezer.move_to("2026-12-23 13:00:00+00:00")
    await set_up(house)
    await house.arrive()
    await house.passes(30)
    assert house.calls == []

    await house.leave()
    await house.passes(hours=2, step=60)
    await house.arrive()
    await house.passes(30)
    assert len(links(house)) == 1

    await house.press(OFF)
    await house.passes(30)
    await house.leave()
    await house.passes(hours=24, step=60)
    await house.arrive()
    await house.passes(30)
    assert len(links(house)) == 2


async def test_the_switch_is_off_the_first_time_and_then_as_left(house: Home) -> None:
    await set_up(house, switched_on=False)

    assert house.hass.states.get(SWITCH).state == "off"  # type: ignore[union-attr]


async def test_a_start_with_a_restored_switch_starts_nothing(house: Home) -> None:
    mock_restore_cache(house.hass, [State(SWITCH, "on")])
    await set_up(house, switched_on=False, empty=False)
    await house.passes(minutes=10, step=10)

    assert house.hass.states.get(SWITCH).state == "on"  # type: ignore[union-attr]
    assert house.calls == []


# ---- F12: who learns of it ----------------------------------------------------------------------


@pytest.mark.parametrize("fails", ["no", "play"])
async def test_no_log_and_no_trace_holds_the_video(
    house: Home,
    fails: str,
    caplog: pytest.LogCaptureFixture,
    expected_errors: list[str],
) -> None:
    if fails == "play":
        expected_errors.append(r".*connection closed.*")
        house.play_fails = True
    caplog.set_level(logging.INFO)
    events: list[Event] = []
    house.hass.bus.async_listen("automation_triggered", events.append)
    await set_up(house)

    await house.arrive()
    await house.passes(100)

    assert house.done("play_media")
    assert [r.getMessage() for r in caplog.records if VIDEO in r.getMessage()
            and r.levelno >= logging.INFO] == []  # fmt: skip
    traces = await async_list_traces(house.hass, "automation", "automation.cave_tv_welcome")
    assert traces == []
    assert await async_list_traces(house.hass, "automation", "cave_tv_welcome") == []


async def test_no_log_holds_the_ids_of_a_playlist(
    house: Home, caplog: pytest.LogCaptureFixture, expected_errors: list[str]
) -> None:
    expected_errors.append(r".*connection closed.*")
    house.play_fails = True
    caplog.set_level(logging.INFO)
    await set_up(house, listed())

    await house.arrive()
    await house.passes(100)

    assert house.done("play_media")
    said = [r.getMessage() for r in caplog.records if r.levelno >= logging.INFO]
    assert [line for line in said if "example-" in line] == []


def test_only_the_link_holds_the_video() -> None:
    (welcome,) = [a for a in automations() if a["id"] == tv.WELCOME_ID]

    assert yaml.safe_dump(welcome).count(VIDEO) == 1
    assert welcome["trace"] == {"stored_traces": 0}
    assert welcome["alias"] == "Cave: TV music when coming home"
    actions = yaml.safe_dump(welcome["actions"], width=10_000)
    assert "trigger." not in actions.replace("wait.trigger", ""), '"Run actions" has no trigger'


def _calls(node: Any) -> list[tuple[str, str]]:
    if isinstance(node, dict):
        found = []
        if "action" in node:
            target = node.get("target", {}).get("entity_id")
            found.append((node["action"], target))
        return found + [c for value in node.values() for c in _calls(value)]
    if isinstance(node, list):
        return [c for value in node for c in _calls(value)]
    return []


@pytest.mark.parametrize("receiver", [False, True])
def test_the_automation_calls_nothing_else(receiver: bool) -> None:
    by_id = {a["id"]: set(_calls(a["actions"])) for a in automations(file(receiver=receiver))}

    wanted = {
        ("media_player.turn_on", TV),
        ("media_player.play_media", TV),
        ("input_button.press", OFF),
    }
    if not receiver:
        wanted.add(("media_player.volume_set", CAST))
    assert by_id[tv.WELCOME_ID] == wanted
    assert by_id[tv.OFF_ID] == {("media_player.turn_off", TV)}
    turned_on = [a for a, calls in by_id.items() if {c for c, _ in calls} &
                 {"media_player.turn_on", "media_player.play_media"}]  # fmt: skip
    assert turned_on == [tv.WELCOME_ID]


def test_without_welcome_there_is_no_such_automation_and_the_others_are_the_same() -> None:
    plain = {key: value for key, value in FILE.items() if key != "welcome"}

    assert automations(plain) == [a for a in automations() if a["id"] != tv.WELCOME_ID]


# ---- what an arrival is, against the real cave_heating ------------------------------------------


HEATING = config(
    room("living_room", "climate.trv", schedule=GUEST),
    presence=[PHONE_A, PHONE_B],
    away_delay="00:30:00",
    timing={"presence_unavailable_grace": "00:30:00"},
    outdoor_temperature="sensor.outdoor",
)


class Real(Home):
    """With the real ``cave_heating``: the phones alone say who is home."""

    async def start(
        self, somebody: bool, *, holiday: bool = False, looked: tuple[str, ...] = ()
    ) -> FakeHome:
        hass = self.hass
        await hass.config.async_set_time_zone("UTC")
        fake = FakeHome(hass)
        await fake.async_setup()
        await fake.thermostat("climate.trv", target=21.0)
        hass.states.async_set("sensor.outdoor", "5", {"device_class": "temperature"})
        hass.states.async_set(PHONE_A, "home" if somebody else "not_home")
        hass.states.async_set(PHONE_B, "not_home")
        hass.states.async_set(GUEST, "off")
        hass.states.async_set(LAMP, "off")
        heating = {**HEATING, "holiday": {}} if holiday else HEATING
        await fake.start(heating)
        household = tv.household_of(heating)
        await set_up(self, household=household, home=False, looked=looked)
        return fake

    async def phone(self, state: str, entity: str = PHONE_A) -> None:
        await self.put(entity, state)

    async def wait(self, minutes: float) -> None:
        await self.passes(minutes=minutes, step=30)


@pytest.fixture
def real(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> Real:
    freezer.move_to("2026-12-23 14:05:00+00:00")
    return Real(hass, freezer)


@pytest.fixture
def expected_lingering_timers() -> bool:
    return True


async def test_home_empty_for_two_hours_then_an_arrival(real: Real) -> None:
    await real.start(somebody=False)
    await real.wait(150)
    assert real.hass.states.get(OCCUPIED).state == "off"  # type: ignore[union-attr]

    await real.phone("home")
    await real.passes(30)

    assert len(links(real)) == 1


@pytest.mark.parametrize("away", [10, 45, 80])
async def test_a_phone_gone_for_a_while_starts_nothing(real: Real, away: int) -> None:
    await real.start(somebody=True)
    await real.wait(70)

    await real.phone("not_home")
    await real.wait(away)
    await real.phone("home")
    await real.passes(30)

    assert real.calls == []


async def test_a_router_that_restarts_starts_nothing(real: Real) -> None:
    await real.start(somebody=True)
    await real.wait(70)

    for phone in (PHONE_A, PHONE_B):
        await real.phone("unavailable", phone)
    await real.wait(5)
    await real.phone("home")
    await real.phone("not_home", PHONE_B)
    await real.passes(30)

    assert real.calls == []


async def test_a_tracker_unavailable_for_two_hours_starts_nothing(real: Real) -> None:
    await real.start(somebody=True)
    await real.wait(70)

    await real.phone("unavailable")
    await real.wait(120)
    await real.phone("home")
    await real.passes(30)

    assert real.calls == []


@pytest.mark.parametrize(("lamp", "starts"), [(True, 0), (False, 1)])
async def test_a_phone_gone_for_three_hours_is_the_known_limit(
    real: Real, lamp: bool, starts: int
) -> None:
    """F8's known limit: a listed phone off for three hours while its owner sits at home looks
    like an arrival. Only a lamp that has been on tells the two apart."""
    await real.start(somebody=True)
    await real.phone("not_home")
    if lamp:
        await real.put(LAMP, "on")
    await real.wait(180)

    await real.phone("home")
    await real.passes(30)

    assert len(links(real)) == starts


@pytest.mark.parametrize("looked", [True, False], ids=["lived_in", "another lamp"])
async def test_back_in_the_warmup_a_lamp_of_the_lived_in_look_is_not_somebody(
    real: Real, looked: bool
) -> None:
    """F9: an arrival in the warm-up counts, though the look (B17) has had a lamp on for long."""
    await real.start(somebody=False, holiday=True, looked=(LAMP,) if looked else ())
    await real.wait(40)  # past the away delay: armed with somebody home, it would end at once
    now = dt_util.now()
    for entity, at in (
        ("datetime.cave_holiday_start", now),
        ("datetime.cave_holiday_end", now + timedelta(hours=5)),
    ):
        await real.hass.services.async_call(
            "datetime", "set_value", {"entity_id": entity, "datetime": at}, blocking=True
        )
    await real.hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cave_holiday"}, blocking=True
    )
    await real.put(LAMP, "on")
    await real.wait(90)
    assert real.hass.states.get(HOLIDAY).state == "warmup"  # type: ignore[union-attr]

    await real.phone("home")
    # The arrival ends the holiday, and both sensors say so at the same moment.
    ended, arrived = (real.hass.states.get(e) for e in (HOLIDAY, OCCUPIED))
    assert ended is not None
    assert arrived is not None
    assert ended.state == "off"
    assert abs(ended.last_changed - arrived.last_changed) < timedelta(seconds=1)
    await real.passes(30)

    assert len(links(real)) == (1 if looked else 0)


async def test_a_holiday_entered_just_before_leaves_the_lamps_of_the_look_counting(
    real: Real,
) -> None:
    """F8: somebody at home, the phone off, enters a later holiday; then the phone is back."""
    await real.start(somebody=False, holiday=True, looked=(LAMP,))
    await real.put(LAMP, "on")
    await real.wait(90)
    now = dt_util.now()
    for entity, at in (
        ("datetime.cave_holiday_start", now + timedelta(days=7)),
        ("datetime.cave_holiday_end", now + timedelta(days=9)),
    ):
        await real.hass.services.async_call(
            "datetime", "set_value", {"entity_id": entity, "datetime": at}, blocking=True
        )
    await real.hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cave_holiday"}, blocking=True
    )
    await real.passes(20)
    assert real.hass.states.get(HOLIDAY).state == "planned"  # type: ignore[union-attr]

    await real.phone("home")
    await real.passes(30)

    assert real.calls == []


async def test_outside_the_warmup_a_lamp_of_the_look_counts(house: Home) -> None:
    await set_up(house, looked=(LAMP,))
    await _lamp_on(house)

    await house.arrive()
    await house.passes(40)

    assert house.calls == []


@pytest.mark.parametrize("somebody", [True, False])
async def test_a_start_and_a_reload_start_nothing(real: Real, somebody: bool) -> None:
    fake = await real.start(somebody=somebody)
    await real.wait(5)

    await fake.reload(HEATING)
    await real.wait(40)
    await real.phone("home")
    await real.passes(30)

    assert real.calls == []


async def test_home_assistant_accepts_every_call_as_the_automation_makes_it(
    hass: HomeAssistant,
) -> None:
    """The stand-in takes any data; this is the schema of the installed ``media_player``. A call
    it refused would log its data, the video with it."""
    assert await async_setup_component(hass, "media_player", {})
    (welcome,) = [a for a in automations() if a["id"] == tv.WELCOME_ID]

    def calls(node: Any) -> list[dict[str, Any]]:
        if isinstance(node, dict):
            own = [node] if str(node.get("action", "")).startswith("media_player.") else []
            return own + [c for value in node.values() for c in calls(value)]
        return [c for value in node for c in calls(value)] if isinstance(node, list) else []

    found = calls(welcome["actions"])
    assert len(found) == 4  # ``volume_set`` stands twice: at once, or once ``cast`` answers
    for call in found:
        domain, service = call["action"].split(".")
        await hass.services.async_call(
            domain, service, {**call.get("data", {}), **call["target"]}, blocking=True
        )


# ---- a playlist --------------------------------------------------------------------------------

PLAYLIST = "example-playlist_"
STARTS = (VIDEO, "example-2__", "example-3__")


def listed(*starts: str) -> dict[str, Any]:
    keys = {key: value for key, value in WELCOME_KEYS.items() if key != "video"}
    return {**FILE, "welcome": {**keys, "playlist": PLAYLIST, "starts": list(starts or STARTS)}}


def link_to(video: str) -> str:
    return f"vnd.youtube://www.youtube.com/watch?v={video}&list={PLAYLIST}"


@pytest.mark.parametrize("pick", range(3))
async def test_a_playlist_starts_with_one_of_its_songs_drawn_at_random(
    house: Home, pick: int
) -> None:
    await set_up(house, listed())

    with patch("random.choice", lambda values: list(values)[pick]):
        await house.arrive()
        await house.passes(30)

    assert links(house) == [link_to(STARTS[pick])]


async def playing_list(house: Home) -> None:
    await music(house, listed(VIDEO))
    assert links(house) == [link_to(VIDEO)]


async def test_a_playlist_plays_on_whatever_the_time_and_the_title(house: Home) -> None:
    await playing_list(house)

    for number in range(8):
        await house.put(CAST, "playing", media_title=f"Song {number}")
        await house.passes(hours=1, step=60)

    assert house.state() == "on"
    assert len(house.power) == 1


@pytest.mark.parametrize("edge", ["home empty", "leaving now", "holiday"])
async def test_a_playlist_ends_when_everybody_leaves(house: Home, edge: str) -> None:
    await playing_list(house)
    await house.put(CAST, "playing", media_title="The next song")
    await house.passes(hours=3, step=60)

    if edge == "home empty":
        await house.leave()
    elif edge == "leaving now":
        await house.put(MODE, "away")
    else:
        await house.put(HOLIDAY, "holiday")
    await house.passes(30)

    assert house.state() == "off"
    assert len(house.power) == 2


@pytest.mark.parametrize("when", [20, 600], ids=["in the first minute", "later"])
async def test_a_playlist_ends_nothing_once_youtube_was_left(house: Home, when: int) -> None:
    await set_up(house, listed())
    await house.arrive()
    await house.passes(when)

    house.app = "com.netflix.ninja"
    house.set_tv("on")
    await house.passes(5)
    house.app = YOUTUBE
    house.set_tv("on")
    await house.put(CAST, "playing", media_title="Something chosen")
    await house.passes(100)
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"
    assert "turn_off" not in house.services()


@pytest.mark.parametrize("app", ["com.netflix.ninja", YOUTUBE])
async def test_a_playlist_link_after_any_app_is_no_leaving(house: Home, app: str) -> None:
    """The app the TV woke in, before YouTube is in front, does not count."""
    house.app = app
    await playing_list(house)

    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "off"


async def test_leaving_in_the_first_minute_ends_a_playlist(house: Home) -> None:
    await set_up(house, listed())
    await house.arrive()
    await house.passes(30)

    await house.put(MODE, "away")
    await house.passes(90)

    assert house.state() == "off"


@pytest.mark.parametrize("choice", ["idle", "cast away", "off and on"])
async def test_a_playlist_that_no_longer_plays_is_left_alone(house: Home, choice: str) -> None:
    await playing_list(house)

    if choice == "idle":
        await house.put(CAST, "idle")
    elif choice == "cast away":
        await house.put(CAST, "unavailable")
    else:
        await house.put(TV, "off")
        await house.passes(10)
        house.set_tv("on")
        await house.put(CAST, "playing", media_title="The last video")
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"
    assert "turn_off" not in house.services()


async def test_a_run_of_a_playlist_stops_waiting_after_a_day(house: Home) -> None:
    await playing_list(house)

    await house.passes(hours=25, step=600)
    assert house.hass.states.get(WELCOME).attributes["current"] == 0  # type: ignore[union-attr]
    await house.put(MODE, "away")
    await house.passes(30)

    assert house.state() == "on"


def test_the_playlists_automation_calls_nothing_else_and_names_the_ids_only_in_the_link() -> None:
    (welcome,) = [a for a in automations(listed()) if a["id"] == tv.WELCOME_ID]

    (single,) = [a for a in automations() if a["id"] == tv.WELCOME_ID]
    assert set(_calls(welcome["actions"])) == set(_calls(single["actions"]))
    text = yaml.safe_dump(welcome, width=10_000)
    for name in (PLAYLIST, *STARTS):
        assert text.count(name) == 1, name
