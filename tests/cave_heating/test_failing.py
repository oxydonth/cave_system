"""What keeps failing is told once, and a presence that cannot be read counts as somebody at home
(work package 113, concept sections 5.4 and 11)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any, Final
from unittest.mock import Mock

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from custom_components.cave_heating import home_features, runtime
from custom_components.cave_heating.builtin_features import DryAirFeature, MouldFeature
from custom_components.cave_heating.const import DOMAIN, ISSUE_FEATURE_FAILING
from custom_components.cave_heating.failing import FAILING_TOLD, RANGES, words
from custom_components.cave_heating.features import Feature
from custom_components.cave_heating.guest_mode import GuestMode
from custom_components.cave_heating.holiday import Holiday
from custom_components.cave_heating.language import ENGLISH, GERMAN, SETTING
from custom_components.cave_heating.mould import MouldGuard
from custom_components.cave_heating.room_features import CorrectionFeature
from tests.cave_heating.fakes import FakeHome
from tests.cave_heating.test_stored_state_ha import BED, LIVING, every_feature, thermostats

PERSON: Final = "person.a"
HELPER: Final = "input_boolean.guests"


class Switchable:
    """Lets a method raise while ``broken``, and counts how often it was asked meanwhile."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, owner: Any, method: str) -> None:
        self.broken = False
        self.asked = 0
        original: Callable[..., Any] = getattr(owner, method)

        def call(*args: Any, **kwargs: Any) -> Any:
            if self.broken:
                self.asked += 1
                raise RuntimeError("a feature nothing foresaw")
            return original(*args, **kwargs)

        monkeypatch.setattr(owner, method, call)


def notice(hass: HomeAssistant) -> str | None:
    """What the repair notice names, None while there is none."""
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_FEATURE_FAILING)
    if issue is None:
        return None
    assert issue.translation_placeholders is not None
    return issue.translation_placeholders["parts"]


def with_presence() -> dict[str, Any]:
    """A home with every feature, a person and guest mode; the bedroom follows the residents."""
    found = every_feature()
    found["presence"] = [PERSON]
    found["guest_mode"] = {"entity": HELPER}
    found["rooms"][1]["guest_mode"] = False
    return found


# --- the notice --------------------------------------------------------------------------------


async def test_a_feature_that_keeps_failing_is_told_once_and_until_it_works_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing happens in the home: the notice comes by the heating's own timer. It stays one
    notice however often the hook is asked, and goes with the evaluation in which it works."""
    guard = Switchable(monkeypatch, MouldGuard, "step")
    raised: list[str] = []
    created = ir.async_create_issue

    def create(hass: HomeAssistant, domain: str, issue_id: str, **kwargs: Any) -> None:
        raised.append(issue_id)
        created(hass, domain, issue_id, **kwargs)

    monkeypatch.setattr(ir, "async_create_issue", create)
    await thermostats(home)
    await home.start(every_feature())
    await home.advance(freezer, FAILING_TOLD * 2)
    assert notice(hass) is None

    guard.broken = True
    home.runtime().evaluate()
    await home.advance(freezer, FAILING_TOLD - timedelta(minutes=1))
    assert notice(hass) is None, "one bad reading is not told"
    await home.advance(freezer, timedelta(minutes=2))
    assert notice(hass) == "- Mould protection"
    asked = guard.asked
    for _ in range(5):
        home.runtime().evaluate()
        await home.advance(freezer, timedelta(minutes=30))
    assert guard.asked > asked + 4
    assert raised.count(ISSUE_FEATURE_FAILING) == 1

    guard.broken = False
    home.runtime().evaluate()
    assert notice(hass) is None


async def test_a_feature_that_fails_and_works_in_turns_is_not_told(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    guard = Switchable(monkeypatch, MouldGuard, "step")
    await thermostats(home)
    await home.start(every_feature())
    for _ in range(6):
        guard.broken = not guard.broken
        home.runtime().evaluate()
        await home.advance(freezer, FAILING_TOLD - timedelta(minutes=2))
        assert notice(hass) is None


async def test_two_failing_parts_stand_in_one_notice_in_the_language_chosen(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The holiday's target was logged at every evaluation and named nowhere; the display of an
    entity is named by the entity. The choice of another language rewrites the notice."""
    target = Switchable(monkeypatch, Holiday, "target")
    shown = Switchable(monkeypatch, Holiday, "shown")
    await thermostats(home)
    entry = await home.start(every_feature())
    target.broken = shown.broken = True
    home.runtime().evaluate()
    await home.advance(freezer, FAILING_TOLD + timedelta(minutes=1))
    assert home.state("climate.cave_living_room").attributes["reason"] == "comfort"
    assert notice(hass) == "- Holiday\n- What sensor.cave_holiday shows"
    hass.states.async_set(SETTING, "Deutsch")
    await home.settle()
    assert notice(hass) == "- Anzeige von sensor.cave_holiday\n- Urlaub"
    shown.broken = False
    home.runtime().evaluate()
    home.runtime().evaluate()
    assert notice(hass) == "- Urlaub"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert notice(hass) is None, "nothing is left of a heating that does not run"


async def test_what_fails_once_when_something_happens_is_not_told(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A turn at a thermostat that a feature could not take: nobody turns again, so nothing says
    that it still fails. It is logged and in the diagnostics, and told once the next turns failed
    too, until one works."""
    settled = Switchable(monkeypatch, CorrectionFeature, "room_hand_settled")
    living = await home.thermostat(LIVING, target=21.0)
    await home.thermostat(BED, target=21.0)
    await home.start(every_feature())
    await home.advance(freezer, timedelta(minutes=30))
    settled.broken = True

    async def turn(target: float) -> None:
        living.turn_dial(target)
        await home.advance(freezer, timedelta(minutes=2))

    await turn(19.0)
    assert settled.asked == 1
    await home.advance(freezer, timedelta(hours=8))
    assert notice(hass) is None
    name = "the sensor correction: the change at a thermostat of room living_room"
    assert home.runtime().diagnostics()["failing"] == {name: "RuntimeError"}
    assert caplog.text.count(f"{name} failed") == 1
    await turn(20.0)
    assert notice(hass) == "- Room sensor correction"
    settled.broken = False
    await turn(19.0)
    assert notice(hass) is None


async def test_a_feature_that_was_not_set_up_is_told_although_nothing_asks_it_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It stays away until the file is applied again, a room's part of it too."""
    whole = Switchable(monkeypatch, DryAirFeature, "configure")
    part = Switchable(monkeypatch, CorrectionFeature, "room_configured")
    whole.broken = part.broken = True
    await thermostats(home)
    await home.start(every_feature())
    asked = whole.asked, part.asked
    await home.advance(freezer, FAILING_TOLD - timedelta(minutes=1))
    assert notice(hass) is None
    await home.advance(freezer, timedelta(minutes=2))
    assert notice(hass) == "- Dry air\n- Room sensor correction"
    assert (whole.asked, part.asked) == asked
    whole.broken = part.broken = False
    await home.reload(every_feature())
    assert notice(hass) is None


@pytest.mark.parametrize(
    ("owner", "method", "said"),
    [
        (home_features.PresenceFeature, "hears", "- Presence"),
        (MouldFeature, "sensors", "- Mould protection"),
    ],
)
async def test_a_feature_that_is_told_nothing_is_named_until_it_listens_again(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    owner: type,
    method: str,
    said: str,
) -> None:
    """What it listens to is asked at the start and on a reload only: it stays deaf between."""
    deaf = Switchable(monkeypatch, owner, method)
    deaf.broken = True
    await thermostats(home)
    home.set(PERSON, "home")
    home.set(HELPER, "off")
    await home.start(with_presence())
    asked = deaf.asked
    await home.advance(freezer, FAILING_TOLD - timedelta(minutes=1))
    assert notice(hass) is None
    await home.advance(freezer, timedelta(minutes=2))
    assert notice(hass) == said
    await home.advance(freezer, timedelta(hours=3))
    assert notice(hass) == said
    assert deaf.asked == asked
    deaf.broken = False
    await home.reload(with_presence())
    assert notice(hass) is None


async def test_a_room_and_the_ranges_that_fail_are_logged_once_and_told(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The room's problem sensor says it at once, and the other room is driven."""
    evaluate = runtime.HeatingRuntime._evaluate_room
    broken = {"bedroom"}

    def failing(self: Any, room: Any, *args: Any) -> None:
        if room.config.id in broken:
            raise RuntimeError("a room nothing foresaw")
        evaluate(self, room, *args)

    await thermostats(home)
    await home.start(every_feature())
    await home.advance(freezer, timedelta(minutes=5))
    ranges = Switchable(monkeypatch, runtime.HeatingRuntime, "_update_limits")
    ranges.broken = True
    monkeypatch.setattr(runtime.HeatingRuntime, "_evaluate_room", failing)
    for _ in range(12):
        home.runtime().evaluate()
        await home.advance(freezer, timedelta(minutes=1))
    assert ranges.asked >= 12
    assert caplog.text.count("Evaluating room bedroom failed") == 1
    assert caplog.text.count("Working out what the thermostats accept failed") == 1
    rooms = home.runtime().rooms
    assert rooms["bedroom"].error == "a room nothing foresaw"
    assert rooms["living_room"].error is None
    assert home.state("binary_sensor.cave_bedroom_problem").state == "on"
    said = f"- Room {rooms['bedroom'].config.name}\n- The thermostats' ranges"
    assert notice(hass) == said
    broken.clear()
    ranges.broken = False
    home.runtime().evaluate()
    assert rooms["bedroom"].error is None
    assert home.state("binary_sensor.cave_bedroom_problem").state == "off"
    assert notice(hass) is None
    broken.add("bedroom")
    home.runtime().evaluate()
    assert caplog.text.count("Evaluating room bedroom failed") == 2, "a new streak"


async def test_a_reload_forgets_what_nothing_asks_any_more(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Told entities, rooms and features the file no longer has cannot work again; one it still
    has stays told."""
    hears = Switchable(monkeypatch, GuestMode, "hear")
    floor = Switchable(monkeypatch, MouldGuard, "floor")
    hears.broken = floor.broken = True
    await thermostats(home)
    home.set(PERSON, "home")
    home.set(HELPER, "off")
    await home.start(with_presence())
    await home.advance(freezer, FAILING_TOLD + timedelta(minutes=1))
    assert notice(hass) == "- Guest mode\n- Mould protection"
    kinds = home.runtime().diagnostics()["failing"]
    assert "the mould guard: the protection of room bedroom" in kinds

    less = with_presence()
    del less["guest_mode"], less["rooms"][1]
    await home.reload(less)
    assert home.runtime().diagnostics()["failing"] == {
        "the mould guard: the protection of room living_room": "RuntimeError"
    }
    assert notice(hass) == "- Mould protection"


# --- the presence fails warm ---------------------------------------------------------------------


@pytest.mark.parametrize("broken", ["someone_home", "presence_of"])
async def test_a_presence_that_cannot_be_read_counts_as_somebody_at_home(
    hass: HomeAssistant,
    home: FakeHome,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
    broken: str,
) -> None:
    """Nobody is home and the rooms are set back; then the reading fails, all of it or what one
    entity says. The rooms are heated by their schedules, and set back once it works again."""
    presence = Switchable(monkeypatch, home_features, broken)
    await thermostats(home)
    home.set("schedule.living", "on")
    home.set(PERSON, "home")
    home.set(HELPER, "off")
    await home.start(with_presence())
    home.set(PERSON, "not_home")
    await home.advance(freezer, timedelta(hours=1))
    for room in ("living_room", "bedroom"):
        assert home.state(f"climate.cave_{room}").attributes["reason"] == "away"

    presence.broken = True
    home.set(PERSON, "elsewhere")
    await home.settle()
    assert home.state("binary_sensor.cave_home_occupied").state == "on"
    await home.advance(freezer, FAILING_TOLD + timedelta(minutes=1))
    for room in ("living_room", "bedroom"):
        assert home.state(f"climate.cave_{room}").attributes["reason"] == "comfort", room
    assert "- Presence" in (notice(hass) or "").splitlines()

    presence.broken = False
    home.set(PERSON, "not_home")
    await home.advance(freezer, timedelta(hours=1))
    for room in ("living_room", "bedroom"):
        assert home.state(f"climate.cave_{room}").attributes["reason"] == "away"
    assert notice(hass) is None


# --- each feature --------------------------------------------------------------------------------

#: What an entity or the download asks of a feature, and what is asked when a hook has failed.
NOT_HOOKS: Final = {"is_on", "attributes", "turn", "reports", "download", "step_failed"}


async def test_each_feature_can_fail_in_every_hook_and_the_heating_goes_on(
    hass: HomeAssistant, home: FakeHome
) -> None:
    """The real ones, one after the other: a room that is set to another temperature gets it,
    nothing but the feature fails, and once its hooks work again nothing does."""
    hooks = [
        name
        for name, item in vars(Feature).items()
        if callable(item) and not name.startswith("_") and name not in NOT_HOOKS
    ]
    assert len(hooks) > 20
    await home.thermostat(LIVING, target=21.0)
    trv = await home.thermostat(BED, target=21.0)
    home.set(PERSON, "home")
    home.set(HELPER, "off")
    applied = with_presence()
    await home.start(applied)
    controller = home.runtime()
    assert len(controller._features) == 20
    for number, feature in enumerate(controller._features):
        for hook in hooks:
            setattr(feature, hook, Mock(side_effect=LookupError(hook)))
        await home.reload(applied)
        wanted = 22.0 if number % 2 else 20.0
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"entity_id": "climate.cave_bedroom", "temperature": wanted},
            blocking=True,
        )
        await home.settle()
        assert trv.target_temperature == wanted, feature.name
        failing = controller.diagnostics()["failing"]
        assert f"{feature.name}: its evaluation" in failing
        assert [name for name in failing if not name.startswith(f"{feature.name}: ")] == []
        for hook in hooks:
            delattr(feature, hook)
        await home.reload(applied)
        assert controller.diagnostics()["failing"] == {}, feature.name


# --- the words -----------------------------------------------------------------------------------


async def test_every_feature_has_its_words_in_both_languages(
    hass: HomeAssistant, home: FakeHome
) -> None:
    await thermostats(home)
    await home.start(every_feature())
    controller = home.runtime()
    own = {feature.name: feature.words for feature in controller._features if feature.words}
    names = {feature.name for feature in controller._features}
    assert names == set(own), "without words it is told by its name in the code"
    names.add(RANGES)  # no feature's
    for name in names:
        said = [words(f"{name}: its start", language, str, own) for language in (ENGLISH, GERMAN)]
        assert all(said)
        assert not any(name in line for line in said)
    assert words("room a: the next moment", "de", {"a": "Bad"}.__getitem__, {}) == "Raum Bad"
    assert "the repair notices" in words("the repair notices", "de", str, {})


def test_the_note_at_leaving_is_not_named() -> None:
    """The notice would else say why it matters (concept section 5.18, J12)."""
    assert runtime.LeavingFeature.name == "an optional message"
    own = {runtime.LeavingFeature.name: str(runtime.LeavingFeature.words)}
    assert (
        words("an optional message: its evaluation", "de", str, own) == "Eine optionale Nachricht"
    )
