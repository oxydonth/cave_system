"""``telling.py`` (work package 119): what is sent to the script, what is shown when it does not
work, what is taken back, that nothing raises and nothing but an error's type is logged, that its
fields are the scripts' and that its copies are the same.
"""

from __future__ import annotations

import ast
import asyncio
import logging
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util.yaml import load_yaml_dict

from custom_components.cave_bins import telling
from custom_components.cave_bins.telling import Note, Told
from custom_components.cave_bins.texts import say
from tests.packages.helpers import PACKAGE, START, load_package
from tools import cameras, lamps

ROOT = Path(__file__).resolve().parents[2]
COMPONENTS = ROOT / "custom_components"
# The integrations that send through telling.py: all but those that keep their own way (OWN_WAY).
HAVE_IT = {
    "cave_batteries",
    "cave_bins",
    "cave_cooling",
    "cave_dwd",
    "cave_heating",
    "cave_laundry",
}

ONE, TWO = "notify.mobile_app_one", "notify.mobile_app_two"
WORDS = "WORDS-OF-THE-ERROR"
NOTE = Note("Title", "Text", "cave_test")
SHOWN = {"title": "Title", "message": "Text", "notification_id": "cave_test"}


class Scripts:
    """Stand-ins for the two scripts and the UI. ``broken`` says which calls fail, by service
    and recipient."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.broken: set[tuple[str, str | None]] = set()
        for domain, service in (
            ("script", "cave_notify"),
            ("script", "cave_notify_clear"),
            ("persistent_notification", "create"),
            ("persistent_notification", "dismiss"),
        ):
            hass.services.async_register(domain, service, self._call)

    async def _call(self, call: ServiceCall) -> None:
        self.calls.append((call.service, dict(call.data)))
        if (call.service, call.data.get("notify_service")) in self.broken:
            raise HomeAssistantError(WORDS)

    def of(self, service: str) -> list[dict[str, Any]]:
        return [data for name, data in self.calls if name == service]


@pytest.fixture
def scripts(hass: HomeAssistant) -> Scripts:
    return Scripts(hass)


def lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    name = "custom_components.cave_bins"
    return [f"{r.levelname} {r.getMessage()}" for r in caplog.records if r.name == name]


# --- send ---------------------------------------------------------------------------------------


async def test_a_plain_note_has_the_three_fields_alone(
    hass: HomeAssistant, scripts: Scripts
) -> None:
    assert await telling.send(hass, NOTE) is Told.SENT
    assert scripts.calls == [("cave_notify", SHOWN)]


async def test_each_recipient_gets_a_call_and_the_tv_the_first(
    hass: HomeAssistant, scripts: Scripts
) -> None:
    note = Note(
        "Title", "Text", "cave_test", actions=[{"action": "A", "title": "Done"}], tag="cave_test",
        tv=True, later=True,
    )  # fmt: skip
    assert await telling.send(hass, note, (ONE, TWO)) is Told.SENT
    common = {
        **SHOWN,
        "actions": [{"action": "A", "title": "Done"}],
        "tag": "cave_test",
        "later": True,
    }
    assert scripts.calls == [
        ("cave_notify", {**common, "notify_service": ONE, "tv": True}),
        ("cave_notify", {**common, "notify_service": TWO}),
    ]


async def test_in_the_ui_only_asks_for_no_tv(hass: HomeAssistant, scripts: Scripts) -> None:
    await telling.send(hass, Note("Title", "Text", "cave_test", copy=False, tv=True))
    assert scripts.of("cave_notify") == [{**SHOWN, "copy": False}]


async def test_it_is_written_in_the_settings_language(
    hass: HomeAssistant, scripts: Scripts
) -> None:
    hass.states.async_set("input_select.cave_message_language", "Deutsch")
    words = say("title")
    note = Note(words, words, "cave_test", ui_message=words, actions=[{"title": words}])
    await telling.send(hass, note)
    german = words.in_("de")
    assert german != str(words)
    assert scripts.of("cave_notify") == [
        {
            "title": german,
            "message": german,
            "notification_id": "cave_test",
            "ui_message": german,
            "actions": [{"title": german}],
        }
    ]


@pytest.mark.parametrize("broken", [ONE, TWO])
async def test_a_recipient_that_fails_does_not_keep_it_from_the_other(
    hass: HomeAssistant, scripts: Scripts, broken: str, caplog: pytest.LogCaptureFixture
) -> None:
    scripts.broken = {("cave_notify", broken)}
    assert await telling.send(hass, NOTE, (ONE, TWO)) is Told.SENT
    assert [data["notify_service"] for data in scripts.of("cave_notify")] == [ONE, TWO]
    assert scripts.of("create") == []
    assert lines(caplog) == ["WARNING script.cave_notify failed (HomeAssistantError)"]


@pytest.mark.parametrize("missing", [False, True])
async def test_when_no_call_works_it_is_shown_in_the_ui_with_the_uis_message(
    hass: HomeAssistant, scripts: Scripts, missing: bool
) -> None:
    scripts.broken = {("cave_notify", ONE), ("cave_notify", TWO)}
    if missing:
        hass.services.async_remove("script", "cave_notify")
    note = Note("Title", "Text", "cave_test", ui_message="Escaped", tag="cave_test", later=True)
    assert await telling.send(hass, note, (ONE, TWO)) is Told.SHOWN
    assert scripts.of("create") == [{**SHOWN, "message": "Escaped"}]
    assert len(scripts.of("cave_notify")) == (0 if missing else 2)


async def test_a_missing_script_is_said_once_for_each_note_without_the_note(
    hass: HomeAssistant, scripts: Scripts, caplog: pytest.LogCaptureFixture
) -> None:
    hass.services.async_remove("script", "cave_notify")
    hass.services.async_remove("script", "cave_notify_clear")
    said = "WARNING script.cave_notify does not exist: the message is shown in Home Assistant only"

    await telling.send(hass, NOTE, (ONE, TWO))
    assert lines(caplog) == [said]
    await telling.send(hass, NOTE)
    assert lines(caplog) == [said, said]
    # Taking it back says nothing: there is nothing on a phone to be missed.
    await telling.clear(hass, "cave_test", (ONE, TWO))
    assert lines(caplog) == [said, said]
    assert "Title" not in caplog.text
    assert "cave_test" not in caplog.text


@pytest.mark.parametrize("gone", [False, True])
async def test_when_nothing_works_it_says_so_and_logs_the_type(
    hass: HomeAssistant, scripts: Scripts, gone: bool, caplog: pytest.LogCaptureFixture
) -> None:
    scripts.broken = {("cave_notify", None), ("create", None)}
    if gone:
        hass.services.async_remove("persistent_notification", "create")
    assert await telling.send(hass, NOTE) is Told.NEITHER
    error = "ServiceNotFound" if gone else "HomeAssistantError"
    assert lines(caplog) == [
        "WARNING script.cave_notify failed (HomeAssistantError)",
        f"ERROR The message could not be shown ({error})",
    ]
    assert WORDS not in caplog.text


async def test_a_call_that_hangs_is_given_up_and_the_next_recipient_has_its_turn(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    reached: list[str] = []

    async def hangs(call: ServiceCall) -> None:
        reached.append(call.data["notify_service"])
        if call.data["notify_service"] == ONE:
            await asyncio.Event().wait()

    hass.services.async_register("script", "cave_notify", hangs)
    async with asyncio.timeout(5):
        assert await telling.send(hass, NOTE, (ONE, TWO), limit=0.05) is Told.SENT
    assert reached == [ONE, TWO]
    assert lines(caplog) == ["WARNING script.cave_notify failed (TimeoutError)"]


async def test_a_cancelled_sender_stays_cancelled(hass: HomeAssistant, scripts: Scripts) -> None:
    reached = asyncio.Event()

    async def hangs(_call: ServiceCall) -> None:
        reached.set()
        await asyncio.Event().wait()

    hass.services.async_register("script", "cave_notify", hangs)
    sender = asyncio.create_task(telling.send(hass, NOTE, (ONE, TWO)))
    async with asyncio.timeout(5):
        await reached.wait()
        sender.cancel()
        with pytest.raises(asyncio.CancelledError):
            await sender
    assert scripts.of("create") == []


async def hanging_package(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> list[tuple[str, str]]:
    """The real package, its script waiting for ever for the first recipient. Answers with the
    list of the copies it hands on, filled as they come: recipient and title."""
    freezer.move_to(START)
    wait = {
        "if": "{{ notify_service == '" + ONE + "' }}",
        "then": [{"wait_for_trigger": [{"trigger": "event", "event_type": "never"}]}],
    }

    def change(package: dict[str, Any]) -> None:
        package["script"]["cave_notify"]["sequence"].insert(0, wait)

    await load_package(hass, settle=False, change=change)
    copies: list[tuple[str, str]] = []
    hass.bus.async_listen(
        "cave_notify_copy",
        callback(lambda event: copies.append((event.data["notify_service"], event.data["title"]))),
    )
    return copies


def running(hass: HomeAssistant) -> asyncio.Event:
    """Set as soon as a run of the script has begun."""
    begun = asyncio.Event()

    @callback
    def changed(event: Event[Any]) -> None:
        if event.data["new_state"] is not None and event.data["new_state"].state == "on":
            begun.set()

    async_track_state_change_event(hass, ["script.cave_notify"], changed)
    return begun


async def test_a_run_that_is_stopped_does_not_keep_it_from_the_next_recipient(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    copies = await hanging_package(hass, freezer)
    begun = running(hass)
    sender = hass.async_create_task(telling.send(hass, NOTE, (ONE, TWO)))
    async with asyncio.timeout(5):
        await begun.wait()
    await hass.services.async_call(
        "script", "turn_off", {"entity_id": "script.cave_notify"}, blocking=True
    )
    async with asyncio.timeout(5):
        assert await sender is Told.SENT
    await hass.async_block_till_done()
    assert copies == [(TWO, "Title")]
    assert lines(caplog) == ["WARNING script.cave_notify was stopped"]


async def test_a_script_removed_while_it_runs_leaves_the_note_in_the_ui(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    copies = await hanging_package(hass, freezer)
    created: list[dict[str, Any]] = []
    hass.bus.async_listen(
        "call_service",
        callback(
            lambda event: (
                created.append(dict(event.data["service_data"]))
                if event.data["domain"] == "persistent_notification"
                else None
            )
        ),
    )
    begun = running(hass)
    sender = hass.async_create_task(telling.send(hass, NOTE, (ONE, TWO)))
    async with asyncio.timeout(5):
        await begun.wait()
    er.async_get(hass).async_remove("script.cave_notify")
    async with asyncio.timeout(5):
        assert await sender is Told.SHOWN
    await hass.async_block_till_done()
    assert copies == []
    assert created == [SHOWN]
    assert lines(caplog) == ["WARNING script.cave_notify was stopped"]


# --- clear and dismiss --------------------------------------------------------------------------


@pytest.mark.parametrize("notice", [True, False])
async def test_it_is_taken_back_from_each_recipient(
    hass: HomeAssistant, scripts: Scripts, notice: bool
) -> None:
    await telling.clear(hass, "cave_test", (ONE, TWO), notice=notice)
    data = {"tag": "cave_test", **({"notification_id": "cave_test"} if notice else {})}
    assert scripts.calls == [
        ("cave_notify_clear", {**data, "notify_service": ONE}),
        ("cave_notify_clear", {**data, "notify_service": TWO}),
    ]


@pytest.mark.parametrize("missing", [False, True])
@pytest.mark.parametrize("notice", [True, False])
async def test_without_a_call_that_works_the_ui_alone_is_cleared(
    hass: HomeAssistant, scripts: Scripts, missing: bool, notice: bool
) -> None:
    scripts.broken = {("cave_notify_clear", None)}
    if missing:
        hass.services.async_remove("script", "cave_notify_clear")
    await telling.clear(hass, "cave_test", notice=notice)
    assert scripts.of("dismiss") == ([{"notification_id": "cave_test"}] if notice else [])


async def test_one_recipient_that_works_leaves_the_ui_to_the_script(
    hass: HomeAssistant, scripts: Scripts
) -> None:
    scripts.broken = {("cave_notify_clear", ONE)}
    await telling.clear(hass, "cave_test", (ONE, TWO))
    assert scripts.of("dismiss") == []


async def test_a_call_to_remove_that_hangs_is_given_up(
    hass: HomeAssistant, scripts: Scripts
) -> None:
    async def hangs(_call: ServiceCall) -> None:
        await asyncio.Event().wait()

    hass.services.async_register("script", "cave_notify_clear", hangs)
    async with asyncio.timeout(5):
        await telling.clear(hass, "cave_test", limit=0.05)
    assert scripts.of("dismiss") == [{"notification_id": "cave_test"}]


@pytest.mark.parametrize("gone", [False, True])
async def test_a_dismissal_that_fails_raises_nothing(
    hass: HomeAssistant, scripts: Scripts, gone: bool, caplog: pytest.LogCaptureFixture
) -> None:
    scripts.broken = {("dismiss", None)}
    if gone:
        hass.services.async_remove("persistent_notification", "dismiss")
    await telling.dismiss(hass, "cave_test")
    error = "ServiceNotFound" if gone else "HomeAssistantError"
    assert lines(caplog) == [f"WARNING A notification could not be removed ({error})"]
    assert caplog.records[-1].levelno == logging.WARNING


# --- the scripts' fields are the contract -------------------------------------------------------


def fields_of_the_script(name: str) -> set[str]:
    return set(load_yaml_dict(str(PACKAGE))["script"][name]["fields"])


async def test_what_the_module_can_send_is_what_the_scripts_take(
    hass: HomeAssistant, scripts: Scripts
) -> None:
    everything = Note(
        "Title", "Text", "cave_test", ui_message="Escaped", actions=[{"action": "A"}],
        tag="cave_test", tv=True, later=True,
    )  # fmt: skip
    await telling.send(hass, everything, (ONE,))
    await telling.send(hass, Note("Title", "Text", "cave_test", copy=False))
    await telling.clear(hass, "cave_test", (ONE,))
    sent = {name for data in scripts.of("cave_notify") for name in data}
    assert sent == fields_of_the_script("cave_notify")
    removed = {name for data in scripts.of("cave_notify_clear") for name in data}
    assert removed == fields_of_the_script("cave_notify_clear")
    # A new option of a note is one of the script's too, also while nothing above sets it.
    options = {option.name for option in fields(Note)}
    assert options | {"notify_service"} == fields_of_the_script("cave_notify")


# The senders that keep their own way, and the names they give the script in a call.
OWN_WAY = (
    "custom_components/cave_garage/runtime.py",
    "custom_components/cave_costs/runtime.py",
    "ops/cave_ops/notify.py",
)
SCRIPT_NAMES = {
    "NOTIFY_SCRIPT": "cave_notify",
    "SCRIPT_SERVICE": "cave_notify",
    "CLEAR_SCRIPT": "cave_notify_clear",
}


def keys_of(node: ast.expr, scope: ast.AST) -> set[str]:
    """The keys of the mapping ``node`` within the function ``scope``."""
    if isinstance(node, ast.Dict):
        found: set[str] = set()
        for key, value in zip(node.keys, node.values, strict=True):
            if key is None:
                found |= keys_of(value, scope)
            else:
                assert isinstance(key, ast.Constant), ast.dump(key)
                found.add(key.value)
        return found
    if isinstance(node, ast.IfExp):
        return keys_of(node.body, scope) | keys_of(node.orelse, scope)
    assert isinstance(node, ast.Name), ast.dump(node)
    found = set()
    for item in ast.walk(scope):
        if isinstance(item, ast.Assign | ast.AnnAssign) and item.value is not None:
            for target in item.targets if isinstance(item, ast.Assign) else [item.target]:
                if isinstance(target, ast.Name) and target.id == node.id:
                    found |= keys_of(item.value, scope)
                elif (
                    isinstance(target, ast.Subscript)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == node.id
                    and isinstance(target.slice, ast.Constant)
                ):
                    found.add(target.slice.value)
    assert found, f"nothing is known about {node.id}"
    return found


def script_calls(path: str) -> list[tuple[str, set[str]]]:
    """Each call of a script, with the keys of the data that follows the script's name."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    found = []
    for scope in ast.walk(tree):
        if not isinstance(scope, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for node in ast.walk(scope):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in ("async_call", "call_service"):  # not a line in the log
                continue
            for index, argument in enumerate(node.args[:-1]):
                if isinstance(argument, ast.Name) and argument.id in SCRIPT_NAMES:
                    data = node.args[index + 1]
                    found.append((SCRIPT_NAMES[argument.id], keys_of(data, scope)))
    return found


@pytest.mark.parametrize("path", OWN_WAY)
def test_a_sender_of_its_own_uses_no_other_field(path: str) -> None:
    calls = script_calls(path)
    assert any({"title", "message"} <= keys for name, keys in calls if name == "cave_notify")
    for name, keys in calls:
        assert keys <= fields_of_the_script(name), name


def test_the_cameras_automations_use_no_other_field() -> None:
    camera = {
        "id": "hall_camera",
        "name": "Hall camera",
        "motion": "event.hall_camera_motion",
        "detection": "switch.hall_camera_motion_detection",
        "live": "camera.hall_camera_live_view",
        "network": "device_tracker.hall_camera",
    }
    heating = lamps.heating_of(
        {
            "version": 1,
            "presence": ["device_tracker.phone"],
            "rooms": [{"id": "hall", "name": "Hall", "radiators": ["climate.hall"]}],
        }
    )
    source = {"version": 1, "cameras": [camera], "recipients": [ONE]}
    found: dict[str, set[str]] = {}

    def walk(data: object) -> None:
        if isinstance(data, dict):
            action = data.get("action")
            if action in ("script.cave_notify", "script.cave_notify_clear"):
                found.setdefault(action.removeprefix("script."), set()).update(data["data"])
            for value in data.values():
                walk(value)
        elif isinstance(data, list):
            for value in data:
                walk(value)

    walk(cameras.automations(cameras.parse(source, heating)))
    assert set(found) == {"cave_notify", "cave_notify_clear"}
    for name, keys in found.items():
        assert keys <= fields_of_the_script(name), name


# --- the copies ---------------------------------------------------------------------------------


def test_the_copies_of_telling_py_are_the_same_and_where_they_should_be() -> None:
    copies = {path.parent.name: path.read_bytes() for path in COMPONENTS.glob("*/telling.py")}
    assert set(copies) == HAVE_IT
    assert len(set(copies.values())) == 1
