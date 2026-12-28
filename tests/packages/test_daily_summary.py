"""The daily summary (work package 100, concept section 6): what can wait comes as one message
at the chosen time, and nothing else changes.

The real ``mobile_app`` integration runs with two invented phones whose push service is the
test's HTTP client, and the notifications package sends through ``cave_push`` as in a home. The
home is in Europe/Berlin; day 0 is 14 January 2026, 13:00.
"""

import asyncio
import json
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from aiohttp import ClientError
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import persistent_notification
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, EventBus, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.entity import entity_sources
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockConfigEntry,
    MockUser,
    async_fire_time_changed,
    async_mock_service,
)
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker, AiohttpClientMockResponse
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components import cave_push
from tests.packages.helpers import advance, idle, load_package, set_helper
from tests.packages.test_push_repeat import no_cloud  # noqa: F401  (a fixture)

URL = "https://push.invalid/send"
ZONE = ZoneInfo("Europe/Berlin")
A, B = "notify.mobile_app_phone_a", "notify.mobile_app_phone_b"
HELPER = "cave_notify_summary_at"
OK, DOWN, LIMITED = 201, 0, 429
NOTIFY = {"title": "T", "later": True}


class Relay:
    """The phone app's push service; which phone by its token."""

    def __init__(self) -> None:
        self.outcomes: dict[str, list[int]] = {}
        self.otherwise: dict[str, int] = {}
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.on_post: Callable[[], Any] | None = None

    async def answer(self, method: str, url: Any, data: Any) -> AiohttpClientMockResponse:
        phone = data["push_token"]
        self.posts.append(
            (phone, {k: v for k, v in data.items() if k in ("title", "message", "data")})
        )
        queued = self.outcomes.get(phone)
        outcome = queued.pop(0) if queued else self.otherwise.get(phone, OK)
        if self.on_post is not None:
            await self.on_post()
        if outcome == DOWN:
            raise ClientError("unreachable")
        return AiohttpClientMockResponse(method, url, status=outcome, json={})

    def sent(self, phone: str = "a") -> list[dict[str, Any]]:
        return [data for token, data in self.posts if token == phone]

    def messages(self, phone: str = "a") -> list[str]:
        return [data["message"] for data in self.sent(phone)]


@pytest.fixture
def relay(aioclient_mock: AiohttpClientMocker) -> Relay:
    relay = Relay()
    aioclient_mock.post(URL, side_effect=relay.answer)
    return relay


@pytest.fixture
def expected_errors() -> list[str]:
    return ["(Error|Timeout) sending notification to Phone .", "Error loading libturbojpeg; .*"]


@pytest.fixture
async def phones(
    no_cloud: None,  # noqa: F811
    hass: HomeAssistant,
    hass_admin_user: MockUser,
    relay: Relay,
) -> None:
    for phone in ("a", "b"):
        MockConfigEntry(
            domain="mobile_app",
            title=f"Phone {phone.upper()}",
            data={
                "app_id": "io.example.app",
                "app_name": "App",
                "app_version": "1",
                "device_id": f"device-{phone}",
                "device_name": f"Phone {phone.upper()}",
                "manufacturer": "Maker",
                "model": "Model",
                "os_name": "Android",
                "os_version": "16",
                "supports_encryption": False,
                "user_id": hass_admin_user.id,
                "webhook_id": f"webhook-{phone}",
                "app_data": {"push_token": phone, "push_url": URL},
            },
        ).add_to_hass(hass)
    assert await async_setup_component(hass, "mobile_app", {})
    await hass.async_block_till_done()
    assert hass.services.has_service("notify", "mobile_app_phone_b")


class Home:
    def __init__(self, hass: HomeAssistant, freezer: FrozenDateTimeFactory, relay: Relay) -> None:
        self.hass, self.freezer, self.relay = hass, freezer, relay
        self.stops: list[Callable[..., Any]] = []
        self.hearing: list[Callable[[], None]] = []
        self.path = Path(hass.config.path(".storage", "cave_push.later"))

    async def push_setup(self) -> None:
        """Set ``cave_push`` up, keeping what it does when Home Assistant stops."""
        listen = EventBus.async_listen

        def spy(bus: EventBus, event: Any, listener: Any, *args: Any, **kwargs: Any) -> Any:
            if event == "homeassistant_stop" and listener.__module__ == cave_push.__name__:
                self.stops.append(listener)
            return listen(bus, event, listener, *args, **kwargs)

        register = persistent_notification.async_register_callback

        def hear(*args: Any) -> Callable[[], None]:
            self.hearing.append(register(*args))
            return self.hearing[-1]

        with (
            patch.object(EventBus, "async_listen", spy),
            patch.object(persistent_notification, "async_register_callback", hear),
        ):
            assert await cave_push.async_setup(self.hass, {})

    async def start(self, summary: str | None = "08:30") -> None:
        await self.hass.config.async_set_time_zone("Europe/Berlin")
        await self.push_setup()
        await load_package(self.hass, self.freezer)
        await set_helper(self.hass, "cave_notify_service", A)
        if summary is not None:
            await self.helper(summary)

    async def helper(self, value: str, name: str = HELPER) -> None:
        await set_helper(self.hass, name, value)
        await idle(self.hass)

    async def say(self, message: str, *, later: bool = True, **data: Any) -> None:
        data = {"title": "T", "message": message, "later": later, **data}
        await self.hass.services.async_call("script", "cave_notify", data, blocking=True)
        await idle(self.hass)

    async def clear(self, **data: Any) -> None:
        await self.hass.services.async_call("script", "cave_notify_clear", data, blocking=True)
        await idle(self.hass)

    async def dismiss(self, notification_id: str) -> None:
        await self.hass.services.async_call(
            "persistent_notification",
            "dismiss",
            {"notification_id": notification_id},
            blocking=True,
        )
        await idle(self.hass)

    async def at(self, clock: str, day: int = 1) -> None:
        """Move to ``clock`` (30 seconds in) of day ``day``, as one step."""
        hour, minute = map(int, clock.split(":"))
        target = datetime(2026, 1, 14, hour, minute, 30, tzinfo=ZONE) + timedelta(days=day)
        back = target < datetime.now(tz=ZONE)
        self.freezer.move_to(target)
        # A clock set back does not stop Home Assistant's timers, which count the time that
        # passed; freezegun sets that back too, so they are fired here.
        async_fire_time_changed(self.hass, fire_all=back)
        await idle(self.hass)

    async def minutes(self, count: int) -> None:
        await advance(self.hass, self.freezer, count)

    async def chosen(self, clock: str = "08:30", day: int = 1) -> None:
        """The chosen minute, and the minute after in which a failure may still be heard."""
        await self.at(clock, day)
        await self.minutes(1)

    def waiting(self) -> list[str]:
        if not self.path.exists():
            return []
        return [item["message"] for item in json.loads(self.path.read_text())["waiting"]]

    def notices(self) -> dict[str, str]:
        found = persistent_notification.helpers._async_get_or_create_notifications(self.hass)
        return {key: value["message"] for key, value in found.items()}

    async def stop(self) -> None:
        before = self.hass.state
        self.hass.set_state(CoreState.stopping)
        self.stops.pop()(None)
        self.hass.set_state(before)
        await idle(self.hass)

    async def end(self) -> None:
        """Stop, and the process is gone: it hears of no notification any more."""
        await self.stop()
        self.hearing.pop()()

    async def turns(self) -> None:
        """Let what is under way go on, without waiting for it to end."""
        for _ in range(30):
            await asyncio.sleep(0)

    def hold_write(self, monkeypatch: pytest.MonkeyPatch) -> asyncio.Event:
        """The next write of the list is a thread that does not come back until the event is
        set; a write after it is on disk at once, so no test waits for a real thread."""
        release, held = asyncio.Event(), []
        real = self.hass.async_add_executor_job

        def job(target: Any, *args: Any) -> Any:
            if getattr(target, "__name__", "") != "_save":
                return real(target, *args)
            if held:
                target(*args)
                done = asyncio.get_running_loop().create_future()
                done.set_result(None)
                return done

            async def thread() -> None:
                await release.wait()
                target(*args)

            held.append(asyncio.ensure_future(thread()))
            return asyncio.shield(held[0])

        monkeypatch.setattr(self.hass, "async_add_executor_job", job)
        return release

    async def restart(self, *, starting: bool = False) -> None:
        """A restart: the notifications are gone, and ``cave_push`` begins from its file."""
        await self.end()
        persistent_notification.async_dismiss_all(self.hass)
        if starting:
            self.hass.set_state(CoreState.starting)
        await self.push_setup()
        await idle(self.hass)

    async def started(self) -> None:
        self.hass.set_state(CoreState.running)
        self.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await idle(self.hass)


@pytest.fixture
def home(hass: HomeAssistant, freezer: FrozenDateTimeFactory, relay: Relay, phones: None) -> Home:
    return Home(hass, freezer, relay)


def summary_of(*lines: str, date: str = "2026-01-15") -> dict[str, Any]:
    button = {"action": "URI", "title": "Open dashboard", "uri": "/cave-heating/rooms"}
    return {
        "title": f"Daily summary, {date}",
        "message": "\n".join(lines),
        "data": {"actions": [button], "tag": "cave_push_summary"},
    }


def ours(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "custom_components.cave_push"]


# --- Without the setting nothing changes --------------------------------------------------

BUTTONS = [{"action": "URI", "title": "Open", "uri": "/x"}]
SENDERS = {
    "batteries soon": {"notification_id": "cave_batteries_soon", "tag": "cave_batteries_soon"},
    "bins": {"notification_id": "cave_bins_unknown", "tag": "cave_bins_unknown"},
    "care": {"notification_id": "cave_laundry_w_care_x", "actions": BUTTONS},
    "care to a named phone": {
        "notification_id": "cave_laundry_w_care_x",
        "actions": BUTTONS,
        "notify_service": B,
        "tag": "cave_laundry_w_care_x",
    },
    "weekly summary, pre-heat": {"notification_id": "cave_heating_week"},
    "dry air, radiator": {
        "notification_id": "cave_heating_dry_air",
        "tag": "cave_heating_dry_air",
        "actions": BUTTONS,
    },
    "low battery": {
        "notification_id": "cave_battery_sensor.hall",
        "actions": BUTTONS,
    },
    "no tag, no id": {},
}


@pytest.mark.parametrize("value", [None, "", "unknown"], ids=["never set", "empty", "unknown"])
@pytest.mark.parametrize("sender", SENDERS)
async def test_without_the_setting_the_phone_gets_what_it_got_before(
    home: Home, value: str | None, sender: str
) -> None:
    """The same calls, at the same moment, with the same data, as a message without ``later``."""
    await home.start(summary=None)
    if value == "":
        await home.helper("")
    elif value == "unknown":
        home.hass.states.async_set(f"input_text.{HELPER}", "unknown")
    fields = SENDERS[sender]
    await home.say("Text", later=False, **fields)
    before = home.relay.posts[:]
    home.relay.posts.clear()
    await home.say("Text", **fields)

    def plain(posts: list[tuple[str, dict[str, Any]]]) -> list[Any]:
        found = json.loads(json.dumps(posts))
        for _, data in found:
            if data["data"].get("tag", "").startswith("cave_push_"):
                data["data"]["tag"] = "random"
        return found

    assert before
    assert plain(home.relay.posts) == plain(before)
    assert not home.path.exists(), home.path.read_text()


async def test_an_earlier_cave_push_gets_no_field_it_would_refuse(home: Home) -> None:
    await home.start()
    home.hass.states.async_set("cave_push.ready", "on")
    calls: list[dict[str, Any]] = []

    @callback
    def seen(event: Event) -> None:
        if event.data["domain"] == "cave_push":
            calls.append(dict(event.data["service_data"]))

    home.hass.bus.async_listen("call_service", seen)
    await home.say("x")
    await home.clear(tag="t")
    assert [sorted(call) for call in calls] == [
        ["action", "data", "notification_id"],
        ["action", "data"],
    ]


async def test_without_cave_push_a_message_that_can_wait_goes_at_once(home: Home) -> None:
    await home.start()
    home.hass.states.async_remove("cave_push.ready")
    await home.say("x")
    assert home.relay.messages() == ["x"]
    assert not home.path.exists()


# --- What waits (V1, V3) ------------------------------------------------------------------


async def test_a_message_that_can_wait_is_in_the_interface_at_once_and_on_the_phone_later(
    home: Home,
) -> None:
    await home.start()
    await home.say("Battery", notification_id="cave_x", actions=BUTTONS)
    assert home.notices() == {"cave_x": "Battery"}
    assert home.relay.posts == []
    assert home.waiting() == ["Battery"]
    await home.chosen()
    [sent] = home.relay.sent()
    assert sent["message"] == "Battery"
    assert sent["title"] == "T"
    assert sent["data"]["actions"] == BUTTONS
    assert sent["data"]["tag"].startswith("cave_push_")
    assert home.waiting() == []


@pytest.mark.parametrize(
    "why",
    [
        "no later",
        "no time",
        "another notify action",
        "tv",
        "3001 bytes",
        "an unexpected field",
    ],
)
async def test_each_reason_to_send_at_once(home: Home, why: str) -> None:
    await home.start(summary="" if why == "no time" else "08:30")
    other = async_mock_service(home.hass, "notify", "other")
    if why == "another notify action":
        await home.helper("notify.other", "cave_notify_service")
    if why == "an unexpected field":
        await home.hass.services.async_call(
            "cave_push",
            "send",
            {"action": A, "later": True, "data": {"message": "x", "title": "T", "data": {"a": 1}}},
            blocking=True,
        )
        await idle(home.hass)
    else:
        await home.say(
            "x" * 2998 if why == "3001 bytes" else "x",
            later=why != "no later",
            **({"tv": True} if why == "tv" else {}),
        )
    assert len(other) + len(home.relay.posts) == 1
    assert home.waiting() == []


async def test_a_line_of_3000_bytes_waits(home: Home) -> None:
    await home.start()
    await home.say("x" * 2997)
    assert home.relay.posts == []


async def test_the_51st_message_for_one_recipient_comes_at_once(home: Home) -> None:
    await home.start()
    for number in range(50):
        await home.say(f"m{number}")
    assert home.relay.posts == []
    await home.say("the 51st")
    assert home.relay.messages() == ["the 51st"]
    await home.say("for the other", notify_service=B)
    assert home.relay.messages("b") == []


async def test_an_error_while_taking_a_message_sends_it_at_once(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    await home.start()

    def broken(*_args: Any) -> bool:
        raise RuntimeError("a fault")

    monkeypatch.setattr(cave_push, "fits", broken)
    await home.say("x")
    assert home.relay.messages() == ["x"]


async def test_a_write_that_fails_while_taking_sends_at_once_and_leaves_nothing(
    home: Home, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()

    def full(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(cave_push, "save_json", full)
    await home.say("secret text")
    assert home.relay.messages() == ["secret text"]
    monkeypatch.undo()
    await home.say("next")
    assert home.relay.messages() == ["secret text"], "a taking that failed does not stop the next"
    assert home.waiting() == ["next"]
    assert "secret text" not in " ".join(ours(caplog))


LATER = {"action": A, "later": True, "data": {"title": "T", "message": "x"}}


async def test_a_removal_while_the_write_is_held_is_not_back_after_a_restart(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The writes follow one another: the held one, which has the message, cannot land last."""
    await home.start()
    release = home.hold_write(monkeypatch)
    await home.hass.services.async_call(
        "script",
        "cave_notify",
        {"title": "T", "message": "x", "later": True, "notification_id": "cave_x"},
        blocking=True,
    )
    await home.turns()
    await home.hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": "cave_x"}, blocking=True
    )
    await home.turns()
    release.set()
    await idle(home.hass)
    assert home.waiting() == []
    await home.restart()
    await home.chosen()
    assert home.relay.posts == []


@pytest.mark.timeout(30, func_only=True)
async def test_a_write_that_hangs_holds_no_message_up_for_long(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    await home.start()
    release = home.hold_write(monkeypatch)
    sending = home.hass.async_create_task(
        home.hass.services.async_call("cave_push", "send", LATER, blocking=True)
    )
    await home.turns()
    assert home.relay.posts == []
    home.freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(home.hass)
    await home.turns()
    assert sending.done()
    assert home.relay.messages() == ["x"]
    await home.hass.services.async_call("cave_push", "send", LATER, blocking=True)
    assert home.relay.messages() == ["x", "x"], "nothing is taken while the write hangs"
    release.set()
    await idle(home.hass)
    assert home.waiting() == []
    await home.say("next")
    assert home.waiting() == ["next"]


async def test_a_taking_that_is_cancelled_lets_no_older_list_land_last(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    await home.start()
    await home.hass.services.async_call(
        "persistent_notification",
        "create",
        {"notification_id": "cave_x", "message": "x"},
        blocking=True,
    )
    release = home.hold_write(monkeypatch)
    sending = home.hass.async_create_task(
        home.hass.services.async_call(
            "cave_push", "send", {**LATER, "notification_id": "cave_x"}, blocking=True
        )
    )
    await home.turns()
    sending.cancel()
    await home.turns()
    await home.hass.services.async_call(
        "persistent_notification", "dismiss", {"notification_id": "cave_x"}, blocking=True
    )
    await home.turns()
    release.set()
    await idle(home.hass)
    assert home.waiting() == []


async def test_the_taken_message_is_on_disk_before_it_counts(home: Home) -> None:
    await home.start()
    await home.say("x")
    written = json.loads(home.path.read_text())
    assert written["version"] == 1
    assert written["waiting"][0]["recipient"] == ""
    assert home.path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "content",
    ["not json {", '{"version": 1}', '{"version": 9, "waiting": []}'],
    ids=["no json", "another shape", "another version"],
)
async def test_a_damaged_list_is_set_aside_and_cave_push_still_sends_and_repeats(
    home: Home, content: str, expected_errors: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    expected_errors.append("(Could not parse JSON content|JSON file reading failed).*")
    home.path.parent.mkdir(parents=True, exist_ok=True)
    home.path.write_text(content)
    await home.start()
    [aside] = home.path.parent.glob("cave_push.later.damaged-*")
    assert aside.read_text() == content
    assert any("damaged" in line for line in ours(caplog))
    home.relay.outcomes["a"] = [DOWN]
    await home.say("Storm", later=False)
    await home.minutes(1)
    assert home.relay.messages() == ["Storm", "Storm"]
    await home.say("x")
    assert home.waiting() == ["x"]


# --- What leaves the list (V4) ------------------------------------------------------------


@pytest.mark.parametrize("how", ["dismissed", "done", "cleared by the tag"])
async def test_what_ended_before_the_summary_is_not_in_it_nor_back_after_a_restart(
    home: Home, how: str
) -> None:
    await home.start()
    await home.say("Ends", notification_id="cave_dry", tag="cave_dry")
    await home.say("Stays", notification_id="cave_other")
    if how == "cleared by the tag":
        await home.clear(tag="cave_dry")
        assert home.relay.messages() == ["clear_notification"], "the clear still goes"
    elif how == "done":
        await home.clear(notification_id="cave_dry")
    else:
        await home.dismiss("cave_dry")
    assert home.waiting() == ["Stays"]
    await home.restart()
    home.relay.posts.clear()
    await home.chosen()
    assert home.relay.messages() == ["Stays"]


async def test_a_notification_removed_while_the_copy_is_queued_is_left_out(home: Home) -> None:
    await home.start()

    async def meanwhile() -> None:
        home.relay.on_post = None
        data = {"title": "T", "message": "x", "later": True, "notification_id": "cave_x"}
        await home.hass.services.async_call("script", "cave_notify", data, blocking=True)
        await home.hass.services.async_call(
            "persistent_notification", "dismiss", {"notification_id": "cave_x"}, blocking=True
        )

    home.relay.on_post = meanwhile
    await home.say("first", later=False)
    assert home.waiting() == []
    await home.chosen()
    assert home.relay.messages() == ["first"]


async def test_two_recipients_of_one_message_with_one_tag_both_get_it(home: Home) -> None:
    await home.start()
    for service in (A, B):
        await home.say("Care", notification_id="cave_c", tag="cave_c", notify_service=service)
    await home.chosen()
    assert home.relay.messages("a") == ["Care"]
    assert home.relay.messages("b") == ["Care"]


async def test_a_newer_message_of_a_tag_takes_the_older_ones_place(home: Home) -> None:
    await home.start()
    await home.say("Soon: one", notification_id="cave_batteries_soon", tag="cave_batteries_soon")
    await home.say("Soon: two", notification_id="cave_batteries_soon", tag="cave_batteries_soon")
    assert home.waiting() == ["Soon: two"]
    await home.say("Now", later=False, tag="cave_batteries_soon")
    assert home.waiting() == []


async def test_two_messages_under_one_id_are_both_in_it_and_the_same_one_once(home: Home) -> None:
    await home.start()
    for message in ("Room one", "Room two", "Room two"):
        await home.say(message, notification_id="cave_heating_preheat")
    await home.chosen()
    assert home.relay.sent() == [summary_of("T: Room one", "T: Room two")]


async def test_a_list_from_three_weeks_ago_is_neither_sent_nor_shown(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()
    await home.say("Old news", notification_id="cave_x")
    await home.end()
    persistent_notification.async_dismiss_all(home.hass)
    home.freezer.tick(timedelta(days=21))
    await home.push_setup()
    await idle(home.hass)
    assert home.notices() == {}
    assert home.waiting() == []
    await home.chosen(day=23)
    assert home.relay.posts == []
    assert any("older than 7 days" in line for line in ours(caplog))
    assert "Old news" not in " ".join(ours(caplog))


# --- Restarts and the clock (V5, V6) ------------------------------------------------------


@pytest.mark.parametrize(
    ("down", "up", "day"),
    [("07:00", "07:30", 1), ("08:00", "09:00", 2)],
    ids=["a restart before", "off over the chosen minute"],
)
async def test_after_a_restart_it_comes_at_the_chosen_minute(
    home: Home, down: str, up: str, day: int
) -> None:
    await home.start()
    await home.say("x", notification_id="cave_x")
    await home.at(down)
    await home.end()
    persistent_notification.async_dismiss_all(home.hass)
    home.freezer.move_to(datetime(2026, 1, 15, *map(int, up.split(":")), 30, tzinfo=ZONE))
    await home.push_setup()
    await idle(home.hass)
    assert home.notices() == {"cave_x": "x"}, "shown again (V5)"
    if day == 2:
        await home.at("12:00")
        assert home.relay.posts == [], "nothing at the server's return, nor in the night"
    await home.chosen(day=day)
    assert home.relay.messages() == ["x"]


async def test_after_a_restart_a_notification_says_what_it_said_and_the_phone_its_own_words(
    home: Home,
) -> None:
    """A message with a text from outside, which its sender escaped for the UI (V5)."""
    await home.start()
    await home.say("A *b* [x](y)", notification_id="cave_x", ui_message=r"A \*b\* \[x\](y)")
    await home.end()
    persistent_notification.async_dismiss_all(home.hass)
    await home.push_setup()
    await idle(home.hass)
    assert home.notices() == {"cave_x": r"A \*b\* \[x\](y)"}
    await home.chosen()
    assert home.relay.messages() == ["A *b* [x](y)"]


async def test_a_list_of_an_earlier_release_is_shown_again_as_it_was_sent(home: Home) -> None:
    """It holds no words for the UI of their own."""
    await home.start()
    await home.say("x", notification_id="cave_x")
    await home.end()
    persistent_notification.async_dismiss_all(home.hass)
    stored = json.loads(home.path.read_text(encoding="utf-8"))
    assert stored["waiting"][0].pop("in_ui") == "x"
    home.path.write_text(json.dumps(stored), encoding="utf-8")
    await home.push_setup()
    await idle(home.hass)
    assert home.notices() == {"cave_x": "x"}


async def test_a_server_off_from_the_evening_into_the_night_sends_at_the_usual_time(
    home: Home,
) -> None:
    await home.start()
    await home.say("x")
    await home.at("22:00", day=0)
    await home.end()
    home.freezer.move_to(datetime(2026, 1, 15, 2, 0, 30, tzinfo=ZONE))
    await home.push_setup()
    await idle(home.hass)
    await home.at("02:01")
    assert home.relay.posts == []
    await home.chosen()
    assert home.relay.messages() == ["x"]


async def test_a_restart_after_the_chosen_minute_waits_for_the_next_day(home: Home) -> None:
    await home.start()
    await home.at("08:45")
    await home.say("x")
    await home.restart()
    await home.at("09:00")
    assert home.relay.posts == []
    await home.chosen(day=2)
    assert home.relay.messages() == ["x"]


async def test_a_reason_that_ended_while_it_was_off_is_withdrawn_at_the_first_check(
    home: Home,
) -> None:
    await home.start()
    await home.say("x", notification_id="cave_x")
    await home.restart(starting=True)
    await home.started()
    await home.dismiss("cave_x")
    await home.chosen()
    assert home.relay.posts == []


async def test_a_message_without_an_id_is_not_shown_again_and_still_comes(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.restart()
    assert home.notices() == {}
    await home.chosen()
    assert home.relay.messages() == ["x"]


@pytest.mark.parametrize("starts", ["08:29", "08:30", "08:31"])
async def test_a_start_that_ends_around_the_chosen_minute(home: Home, starts: str) -> None:
    await home.start()
    await home.say("x")
    await home.restart(starting=True)
    await home.at(starts)
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)  # the event alone is no start
    await idle(home.hass)
    assert home.relay.posts == [], "not before Home Assistant has started"
    await home.started()
    await home.minutes(1)
    assert home.relay.messages() == ([] if starts == "08:31" else ["x"])
    if starts == "08:31":
        await home.chosen(day=2)
        assert home.relay.messages() == ["x"]


async def test_the_clock_set_back_and_forward_by_a_day(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.at("08:00", day=-1)
    assert home.relay.posts == []
    await home.chosen(day=-1)
    assert home.relay.messages() == ["x"]
    await home.say("y")
    await home.at("08:00", day=3)
    await home.chosen(day=3)
    assert home.relay.messages() == ["x", "y"]


@pytest.mark.parametrize("day", [datetime(2026, 3, 29), datetime(2026, 10, 25)])
async def test_both_days_of_the_clock_change(home: Home, day: datetime) -> None:
    home.freezer.move_to(day.replace(hour=1, second=30, tzinfo=ZONE) - timedelta(days=1))
    await home.start()
    await home.say("x")
    offset = (day - datetime(2026, 1, 14)).days
    await home.at("08:29", day=offset)
    assert home.relay.posts == []
    await home.chosen(day=offset)
    assert home.relay.messages() == ["x"]


# --- The setting changed, and the phones (V7 to V9) ---------------------------------------


async def test_the_time_moved_holds_from_the_next_minute(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.say("y")
    await home.helper("10:00")
    await home.at("08:30")
    assert home.relay.posts == []
    await home.chosen("10:00")
    assert home.relay.sent() == [summary_of("T: x", "T: y")]


async def test_emptied_each_waiting_message_is_given_back_once(home: Home) -> None:
    await home.start()
    await home.say("x", actions=BUTTONS, tag="cave_x")
    await home.say("y", notify_service=B)
    await home.helper("")
    await home.minutes(1)
    assert home.relay.sent("a") == [
        {"title": "T", "message": "x", "data": {"actions": BUTTONS, "tag": "cave_x"}}
    ]
    assert home.relay.messages("b") == ["y"]
    await home.minutes(3)
    await home.chosen()
    assert len(home.relay.posts) == 2
    assert home.waiting() == []


async def test_nothing_is_given_back_while_the_copys_automation_is_off(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.hass.services.async_call(
        "automation",
        "turn_off",
        {"entity_id": "automation.cave_send_a_notification_copy"},
        blocking=True,
    )
    await home.helper("")
    await home.minutes(2)
    assert home.waiting() == ["x"]
    assert home.relay.posts == []


async def test_many_messages_are_given_back_a_minute_apart(home: Home) -> None:
    await home.start()
    for number in range(45):
        await home.say(f"m{number}")
    await home.helper("")
    await home.minutes(1)
    assert len(home.relay.posts) == 10, "not all at once: the copy's queue is bounded"
    await home.minutes(1)
    assert len(home.relay.posts) == 20, "ten at each look"
    await home.minutes(3)
    assert home.relay.messages() == [f"m{number}" for number in range(45)]


@pytest.mark.parametrize(
    "changed", [("phone b", B), ("another kind", "notify.other"), ("nothing", "")]
)
async def test_the_helper_that_names_the_phone_changed(
    home: Home, changed: tuple[str, str]
) -> None:
    await home.start()
    other = async_mock_service(home.hass, "notify", "other")
    await home.say("x")
    await home.say("y")
    await home.helper(changed[1], "cave_notify_service")
    await home.chosen()
    await home.minutes(1)
    if changed[1] == B:
        assert home.relay.sent("b") == [summary_of("T: x", "T: y")]
        assert home.relay.sent("a") == []
    else:
        assert home.relay.posts == []
        assert [call.data["message"] for call in other] == (
            ["x", "y"] if changed[1] == "notify.other" else []
        )
    assert home.waiting() == []


@pytest.mark.parametrize("state", ["unavailable", None], ids=["unavailable", "absent"])
async def test_helpers_that_cannot_be_read_for_a_minute_lose_nothing(
    home: Home, state: str | None
) -> None:
    await home.start()
    await home.say("x")
    await home.say("y")
    await home.at("08:28")
    for name in (HELPER, "cave_notify_service"):
        if state is None:
            home.hass.states.async_remove(f"input_text.{name}")
        else:
            home.hass.states.async_set(f"input_text.{name}", state)
    await home.minutes(2)
    assert home.relay.posts == []
    assert home.waiting() == ["x", "y"]
    home.hass.states.async_set(f"input_text.{HELPER}", "08:30")
    home.hass.states.async_set("input_text.cave_notify_service", A)
    await home.minutes(1)
    assert home.relay.sent() == [summary_of("T: x", "T: y")], "the first minute it can be read"


async def test_the_phone_helper_unreadable_in_the_chosen_minute(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.say("y")
    await home.at("08:29")
    home.hass.states.async_set("input_text.cave_notify_service", "unavailable")
    await home.minutes(2)
    assert home.relay.posts == []
    home.hass.states.async_set("input_text.cave_notify_service", A)
    await home.minutes(1)
    assert home.relay.sent() == [summary_of("T: x", "T: y")]


async def test_the_helper_and_a_named_recipient_that_are_one_phone_get_one_summary(
    home: Home,
) -> None:
    await home.start()
    await home.say("x")
    await home.say("y", notify_service=A)
    await home.say("z", notify_service="mobile_app_phone_a")
    await home.chosen()
    assert home.relay.sent() == [summary_of("T: x", "T: y", "T: z")]


async def test_an_action_that_is_missing_and_back_is_sent_an_hour_after_the_attempt(
    home: Home, expected_errors: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()
    gone = "notify.mobile_app_gone"
    await home.say("x", notify_service=gone)
    await home.at("08:30")
    assert any("does not exist" in line for line in ours(caplog))
    await home.minutes(10)
    back = async_mock_service(home.hass, "notify", "mobile_app_gone")
    await home.minutes(45)
    assert back == []
    await home.minutes(8)
    assert [call.data["message"] for call in back] == ["x"]


async def test_an_action_that_stays_missing_is_told_once_a_day(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()
    await home.say("x", notify_service="notify.mobile_app_gone")
    await home.at("08:30")
    await home.minutes(130)
    await home.chosen(day=2)
    assert len([line for line in ours(caplog) if "does not exist" in line]) == 2
    assert home.waiting() == ["x"]


# --- The message (V10, V11, V12) ----------------------------------------------------------


async def test_nothing_waiting_sends_nothing(home: Home) -> None:
    await home.start()
    await home.chosen()
    assert home.relay.posts == []


async def test_one_waiting_message_keeps_its_buttons_tag_and_removal(home: Home) -> None:
    await home.start()
    await home.say("Care", notification_id="cave_c", tag="cave_c", actions=BUTTONS)
    await home.chosen()
    assert home.relay.sent() == [
        {"title": "T", "message": "Care", "data": {"actions": BUTTONS, "tag": "cave_c"}}
    ]
    await home.clear(tag="cave_c")
    assert home.relay.sent()[-1] == {"message": "clear_notification", "data": {"tag": "cave_c"}}


async def test_two_phones_with_different_lists_one_of_which_fails(home: Home) -> None:
    await home.start()
    await home.say("a1")
    await home.say("a2")
    await home.say("b1", notify_service=B)
    home.relay.outcomes["a"] = [DOWN]
    await home.chosen()
    assert home.waiting() == ["a1", "a2"]
    assert home.relay.messages("b") == ["b1"]
    await home.minutes(61)
    assert home.relay.sent("a")[-1] == summary_of("T: a1", "T: a2")
    assert home.relay.messages("b") == ["b1"]


async def test_forty_long_messages_each_arrive_once_over_the_next_days(home: Home) -> None:
    await home.start()
    for number in range(40):
        await home.say(f"{number:02d} " + "ü" * 200)
    for day in range(1, 8):
        await home.chosen(day=day)
    arrived = []
    for sent in home.relay.sent():
        lines = sent["message"].split("\n")
        if lines[-1].endswith(("to come", "folgen")):
            lines = lines[:-1]
        assert len("\n".join(lines).encode()) <= 3000
        arrived += [line.split(" ")[1] for line in lines]
    assert arrived == [f"{number:02d}" for number in range(40)]
    assert home.waiting() == []


async def test_the_date_is_in_the_title_in_german(home: Home) -> None:
    await home.start()
    await home.hass.services.async_call(
        "input_select",
        "select_option",
        {"entity_id": "input_select.cave_message_language", "option": "Deutsch"},
        blocking=True,
    )
    await home.say("x")
    await home.say("y")
    await home.chosen()
    assert home.relay.sent()[0]["title"] == "Tagesübersicht, 15.01.2026"


async def test_the_second_summary_replaces_the_first(home: Home) -> None:
    await home.start()
    for day in (1, 2):
        await home.say(f"x{day}")
        await home.say(f"y{day}")
        await home.chosen(day=day)
    first, second = home.relay.sent()
    assert first["data"]["tag"] == second["data"]["tag"]
    assert second["title"] == "Daily summary, 2026-01-16"
    assert second["message"] == "T: x2\nT: y2"


# --- Forgotten only when it arrived (V13) -------------------------------------------------


@pytest.mark.parametrize("tag", [None, "cave_t"], ids=["another", "the tag of one just sent"])
@pytest.mark.parametrize("when", ["the push service holds its answer", "within the minute"])
async def test_a_message_taken_during_an_attempt_is_in_the_next_summary(
    home: Home, tag: str | None, when: str
) -> None:
    await home.start()
    await home.say("sent one", **({"tag": "cave_t"} if tag else {}))
    await home.say("sent two")
    extra = {"tag": tag} if tag else {}

    async def meanwhile() -> None:
        home.relay.on_post = None
        data = {"title": "T", "message": "came", "later": True, **extra}
        await home.hass.services.async_call("script", "cave_notify", data, blocking=True)
        for _ in range(20):
            await asyncio.sleep(0)

    if when == "within the minute":
        await home.at("08:30")
        await home.say("came", **extra)
    else:
        home.relay.on_post = meanwhile
        await home.at("08:30")
    await home.minutes(2)
    assert home.waiting() == ["came"]
    home.relay.posts.clear()
    await home.chosen(day=2)
    assert home.relay.messages() == ["came"]


@pytest.mark.parametrize("change", ["emptied", "moved by one minute"])
async def test_the_setting_changed_within_the_minute_sends_nothing_twice(
    home: Home, change: str
) -> None:
    await home.start()
    await home.say("x")
    await home.say("y")
    await home.at("08:30")
    await home.helper("" if change == "emptied" else "08:31")
    await home.minutes(5)
    assert home.relay.sent() == [summary_of("T: x", "T: y")]
    assert home.waiting() == []


async def test_emptied_within_the_minute_of_a_failed_attempt_gives_back(home: Home) -> None:
    await home.start()
    await home.say("x")
    home.relay.outcomes["a"] = [DOWN]
    await home.at("08:30")
    await home.helper("")
    await home.minutes(3)
    assert home.relay.messages() == ["x", "x"]
    assert home.waiting() == []


async def test_the_service_down_for_three_hours_one_summary_with_what_came(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.say("y")
    home.relay.otherwise["a"] = DOWN
    await home.at("08:30")
    await home.minutes(90)
    await home.say("z")
    await home.minutes(90)
    home.relay.otherwise["a"] = OK
    home.relay.posts.clear()
    await home.minutes(70)
    assert home.relay.sent() == [summary_of("T: x", "T: y", "T: z")]
    await home.minutes(120)
    assert len(home.relay.posts) == 1
    assert home.waiting() == []


async def test_no_retry_after_2159_and_the_next_at_the_chosen_minute(home: Home) -> None:
    await home.start(summary="21:30")
    await home.say("x")
    home.relay.outcomes["a"] = [DOWN]
    await home.chosen("21:30")
    await home.minutes(100)
    assert len(home.relay.posts) == 1
    await home.chosen("21:30", day=2)
    assert home.relay.messages() == ["x", "x"]


async def test_a_local_push_that_fails_after_ten_seconds_keeps_the_message(
    home: Home, hass_ws_client: WebSocketGenerator
) -> None:
    await home.start()
    client = await hass_ws_client(home.hass)
    await client.send_json_auto_id(
        {
            "type": "mobile_app/push_notification_channel",
            "webhook_id": "webhook-a",
            "support_confirm": True,
        }
    )
    assert (await client.receive_json())["success"]
    await home.say("x")
    home.relay.outcomes["a"] = [DOWN]
    await home.at("08:30")
    home.freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(home.hass)
    await idle(home.hass)
    assert home.relay.messages() == ["x"]
    await home.minutes(2)
    assert home.waiting() == ["x"]


async def test_a_rate_limit_keeps_the_summary_and_an_ordinary_one_is_not_repeated(
    home: Home,
) -> None:
    await home.start()
    home.relay.otherwise["a"] = LIMITED
    await home.say("ordinary", later=False)
    await home.minutes(40)
    assert home.relay.messages() == ["ordinary"]
    await home.say("x")
    await home.at("08:30")
    await home.minutes(1)
    assert home.waiting() == ["x"]
    home.relay.otherwise["a"] = OK
    await home.minutes(62)
    assert home.relay.messages() == ["ordinary", "x", "x"]
    assert home.waiting() == []


async def test_a_stop_in_the_minute_after_sending_sends_once_more_at_the_next_day(
    home: Home,
) -> None:
    await home.start()
    await home.say("x")
    await home.at("08:30")
    await home.end()
    await home.at("08:31")
    await home.push_setup()
    await home.minutes(90)
    assert home.relay.messages() == ["x"]
    await home.chosen(day=2)
    await home.minutes(90)
    assert home.relay.messages() == ["x", "x"]
    assert home.waiting() == []


async def test_a_restart_after_a_failed_attempt_sends_at_the_next_days(home: Home) -> None:
    await home.start()
    await home.say("x")
    home.relay.outcomes["a"] = [DOWN]
    await home.chosen()
    await home.restart()
    await home.minutes(120)
    assert home.relay.messages() == ["x"]
    await home.chosen(day=2)
    assert home.relay.messages() == ["x", "x"]


async def test_a_clear_is_not_overtaken_by_the_summarys_single_message(home: Home) -> None:
    await home.start()
    await home.say("x", tag="cave_t")

    async def clear_meanwhile() -> None:
        home.relay.on_post = None
        await home.hass.services.async_call(
            "script", "cave_notify_clear", {"tag": "cave_t"}, blocking=True
        )
        for _ in range(20):
            await asyncio.sleep(0)
        assert home.relay.messages() == ["x"]

    home.relay.on_post = clear_meanwhile
    await home.at("08:30")
    assert home.relay.messages() == ["x", "clear_notification"]


async def test_an_older_repeat_of_the_tag_ends_when_the_summary_sends_it(home: Home) -> None:
    """The newer message waits; the older one's repeat must not land on top of it."""
    await home.start(summary="13:03")
    home.relay.outcomes["a"] = [DOWN, DOWN]
    await home.say("old", later=False, tag="cave_t")
    await home.say("waits", tag="cave_t")
    assert home.relay.messages() == ["old"]
    await home.minutes(30)
    assert home.relay.messages() == ["old", "old", "waits"]


# --- A write that fails (V14), a text that cannot be made (V15), no nagging (V16) ---------


@pytest.mark.parametrize("after", ["sending", "a removal"])
async def test_a_write_that_fails_after_a_change(
    home: Home,
    after: str,
    monkeypatch: pytest.MonkeyPatch,
    expected_errors: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    expected_errors.append("The list of waiting messages cannot be written.*")
    await home.start()
    await home.say("x", notification_id="cave_x")
    await home.say("y", notification_id="cave_y")

    def full(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(cave_push, "save_json", full)
    if after == "sending":
        await home.chosen()
        assert home.relay.sent() == [summary_of("T: x", "T: y")]
    else:
        await home.dismiss("cave_x")
    home.relay.posts.clear()
    await home.say("new")
    assert home.relay.messages() == ["new"], "until a write succeeds everything comes at once"
    home.relay.posts.clear()
    await home.chosen(day=2)
    assert home.relay.messages() == ([] if after == "sending" else ["y"])
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == 1
    monkeypatch.undo()
    home.relay.posts.clear()
    await home.say("still")
    assert home.relay.messages() == ["still"], "nothing is taken before a write has succeeded"
    await home.minutes(61)
    await home.say("z")
    assert home.waiting() == ["z"]


async def test_a_text_that_cannot_be_made_gives_each_message_back_once(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    await home.start()
    await home.say("x")
    await home.say("y")

    def broken(*_args: Any) -> Any:
        raise RuntimeError("a fault")

    monkeypatch.setattr(cave_push, "summary", broken)
    await home.chosen()
    await home.minutes(3)
    assert home.relay.messages() == ["x", "y"]
    assert home.waiting() == []


async def test_what_was_in_a_summary_is_not_in_the_next(home: Home) -> None:
    await home.start()
    await home.say("low", notification_id="cave_battery")
    await home.chosen()
    await home.say("other")
    await home.chosen(day=2)
    assert home.relay.messages() == ["low", "other"]


# --- The package's "Low battery" ----------------------------------------------------------


def battery(hass: HomeAssistant, kind: str) -> str:
    """A low battery of a device of ``kind``."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", kind)}
    )
    entities = er.async_get(hass)
    domain = "binary_sensor" if kind == "flag" else "sensor"
    platform, config_entry = "test", entry
    if kind == "phone":
        # A phone's sensor is only checked with "Cave watch".
        platform = "mobile_app"
        [config_entry, _] = hass.config_entries.async_entries("mobile_app")
        label = lr.async_get(hass).async_create("Cave watch")
        dr.async_get(hass).async_update_device(device.id, labels={label.label_id})
    entity = entities.async_get_or_create(
        domain,
        platform,
        kind,
        suggested_object_id=f"{kind}_battery",
        device_id=device.id,
        config_entry=config_entry,
    ).entity_id
    if kind == "phone":
        # What the app's own sensors have once they are loaded; the package finds them by it.
        entity_sources(hass)[entity] = {"domain": "mobile_app"}
    extra = {
        "vacuum": ("vacuum", None),
        "mower": ("lawn_mower", None),
        "charging": ("binary_sensor", "battery_charging"),
        "plug": ("binary_sensor", "plug"),
    }.get(kind)
    if extra:
        other = entities.async_get_or_create(
            extra[0], "test", f"{kind}_other", device_id=device.id
        ).entity_id
        hass.states.async_set(other, "off", {"device_class": extra[1]} if extra[1] else {})
    hass.states.async_set(
        entity,
        "on" if kind == "flag" else "12",
        {"device_class": "battery", "friendly_name": kind, "unit_of_measurement": "%"},
    )
    return entity


@pytest.mark.parametrize(
    ("kind", "waits"),
    [
        ("percentage", True),
        ("flag", False),
        ("phone", False),
        ("vacuum", False),
        ("mower", False),
        ("charging", False),
        ("plug", False),
    ],
)
async def test_which_low_battery_waits(home: Home, kind: str, waits: bool) -> None:
    await home.start()
    battery(home.hass, kind)
    await home.minutes(2)
    assert len(home.waiting()) == (1 if waits else 0)
    assert len(home.relay.posts) == (0 if waits else 1)


# --- After the review: stopping, restarting, the clock and the registry -------------------


async def test_while_home_assistant_stops_a_message_is_taken_and_a_dismissal_counts(
    home: Home,
) -> None:
    await home.start()
    await home.say("read", notification_id="cave_read")
    await home.stop()
    await home.say("x", notification_id="cave_x")
    await home.dismiss("cave_read")
    assert home.waiting() == ["x"]
    assert home.relay.posts == []


async def test_a_push_of_a_notification_older_than_cave_push_is_sent_once(home: Home) -> None:
    """As before the daily summary: what was not heard of counts as gone, for the repeats."""
    assert await async_setup_component(home.hass, "persistent_notification", {})
    await home.hass.services.async_call(
        "persistent_notification",
        "create",
        {"notification_id": "cave_old", "message": "Old"},
        blocking=True,
    )
    await home.start(summary=None)
    home.relay.outcomes["a"] = [DOWN]
    await home.hass.services.async_call(
        "cave_push",
        "send",
        {"action": A, "notification_id": "cave_old", "data": {"message": "Old"}},
        blocking=True,
    )
    await home.minutes(10)
    assert home.relay.messages() == ["Old"]


async def test_after_a_restart_a_new_message_overwrites_none_and_each_keeps_its_phone(
    home: Home,
) -> None:
    await home.start()
    await home.say("for b", notify_service=B)
    await home.restart()
    await home.say("new")
    assert home.waiting() == ["for b", "new"]
    await home.chosen()
    assert home.relay.messages("a") == ["new"]
    assert home.relay.messages("b") == ["for b"]


async def test_a_summary_leaves_out_what_has_no_notification_any_more(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also a removal that was not acted on when it came (V4, "again when the summary is
    made")."""
    monkeypatch.setattr(cave_push._Collector, "removed", lambda self, ids: None)
    await home.start()
    await home.say("x", notification_id="cave_x")
    await home.dismiss("cave_x")
    await home.chosen()
    assert home.relay.posts == []
    assert home.waiting() == []


async def test_a_message_expires_also_while_home_assistant_runs(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await home.start()
    await home.say("x")
    await home.chosen(day=8)
    assert home.relay.posts == []
    assert home.waiting() == []
    assert any("older than 7 days" in line for line in ours(caplog))


async def test_a_clear_for_a_named_phone_takes_its_message(home: Home) -> None:
    await home.start()
    await home.say("x", tag="cave_t", notify_service=B)
    await home.clear(tag="cave_t", notify_service=B)
    assert home.waiting() == []


async def test_a_retry_goes_to_the_phone_the_helper_names_then(home: Home) -> None:
    await home.start()
    await home.say("x")
    home.relay.outcomes["a"] = [DOWN]
    await home.chosen()
    await home.helper(B, "cave_notify_service")
    await home.minutes(61)
    assert home.relay.messages("b") == ["x"]
    assert home.relay.messages("a") == ["x"]


async def test_a_retry_waits_for_a_time_moved_to_later(home: Home) -> None:
    await home.start()
    await home.say("x")
    home.relay.outcomes["a"] = [DOWN]
    await home.chosen()
    await home.helper("18:00")
    await home.minutes(130)
    assert home.relay.messages() == ["x"]
    await home.chosen("18:00")
    assert home.relay.messages() == ["x", "x"]


async def test_a_helper_readable_again_at_night_sends_nothing_then(home: Home) -> None:
    await home.start()
    await home.say("x")
    await home.at("08:29")
    home.hass.states.async_set(f"input_text.{HELPER}", "unavailable")
    await home.minutes(2)
    await home.at("22:30")
    home.hass.states.async_set(f"input_text.{HELPER}", "08:30")
    await home.minutes(2)
    assert home.relay.posts == []
    await home.chosen(day=2)
    assert home.relay.messages() == ["x"]


@pytest.mark.parametrize(
    ("chosen", "before", "after", "sent"),
    [
        ("08:30", "08:29", "08:31", True),
        ("08:30", "08:28", "08:33", True),
        ("08:30", "08:24", "08:31", False),
        ("21:59", "21:58", "22:01", False),
    ],
    ids=["slept over", "a few minutes", "too long", "not at night"],
)
async def test_a_chosen_minute_slept_over(
    home: Home, chosen: str, before: str, after: str, sent: bool
) -> None:
    await home.start(summary=chosen)
    await home.say("x")
    await home.at(before)
    await home.at(after)
    await home.turns()
    assert home.relay.messages() == (["x"] if sent else [])


async def test_a_renamed_copy_automation_still_gives_back(home: Home) -> None:
    await home.start()
    await home.say("x")
    er.async_get(home.hass).async_update_entity(
        "automation.cave_send_a_notification_copy", new_entity_id="automation.my_copies"
    )
    await idle(home.hass)
    await home.helper("")
    await home.minutes(1)
    assert home.relay.messages() == ["x"]


async def test_only_the_newest_damaged_list_is_kept(home: Home, expected_errors: list[str]) -> None:
    expected_errors.append("Could not parse JSON content.*")
    home.path.parent.mkdir(parents=True, exist_ok=True)
    older = home.path.with_name("cave_push.later.damaged-1")
    older.write_text("older")
    home.path.write_text("not json {")
    await home.start()
    [aside] = home.path.parent.glob("cave_push.later.damaged-*")
    assert aside.read_text() == "not json {"


async def test_an_older_damaged_list_that_cannot_be_deleted_changes_nothing(
    home: Home, expected_errors: list[str]
) -> None:
    """The newest is set aside, so the list works: a message that can wait waits."""
    expected_errors.append("Could not parse JSON content.*")
    home.path.parent.mkdir(parents=True, exist_ok=True)
    home.path.with_name("cave_push.later.damaged-1").mkdir()
    home.path.write_text("not json {")
    await home.start()
    await home.hass.services.async_call("cave_push", "send", LATER, blocking=True)
    assert home.relay.posts == []


async def test_a_damaged_list_that_cannot_be_set_aside_is_never_written_over(
    home: Home, monkeypatch: pytest.MonkeyPatch, expected_errors: list[str]
) -> None:
    expected_errors.append("Could not parse JSON content.*")
    home.path.parent.mkdir(parents=True, exist_ok=True)
    home.path.write_text("not json {")

    def refused(*_args: Any) -> None:
        raise OSError("read-only")

    monkeypatch.setattr(cave_push.os, "replace", refused)
    await home.start()
    monkeypatch.undo()
    await home.say("x")
    await home.minutes(70)
    assert home.relay.messages() == ["x"]
    assert home.path.read_text() == "not json {"


async def test_the_summarys_message_does_not_overtake_an_older_push_of_its_tag(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A repeat of the same tag is being posted as the summary's message goes: it waits for it,
    or the older text would land on top."""
    await home.start(summary="13:04")
    release, posted = asyncio.Event(), []
    notify = cave_push._Pusher._notify

    async def slow(pusher: Any, service: str, data: dict[str, Any]) -> None:
        if data["message"] == "old" and posted:
            await release.wait()
        posted.append(data["message"])
        await notify(pusher, service, data)

    monkeypatch.setattr(cave_push._Pusher, "_notify", slow)
    home.relay.outcomes["a"] = [DOWN]
    await home.say("old", later=False, tag="cave_t")
    await home.say("waits", tag="cave_t")
    for _ in range(4):  # the repeat after one minute, then the chosen one
        home.freezer.tick(timedelta(minutes=1))
        async_fire_time_changed(home.hass)
        await home.turns()
    assert posted == ["old"], "the summary's message waits for the repeat under way"
    release.set()
    await idle(home.hass)
    assert posted == ["old", "old", "waits"]
