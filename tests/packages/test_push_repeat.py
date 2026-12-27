"""A push that could not be delivered is sent again: ``cave_push`` (issue #263).

The real ``mobile_app`` integration runs with one invented phone whose push service is the test's
HTTP client, so what is tested is what Home Assistant really does with a failed push: it logs it
and returns. The notifications package sends through ``cave_push`` as in a home.
"""

import asyncio
import logging
import sys
from collections.abc import Callable
from datetime import timedelta
from types import ModuleType, SimpleNamespace
from typing import Any

import homeassistant.components
import pytest
from aiohttp import ClientError
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import CoreState, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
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

URL = "https://push.invalid/send"
PHONE = "notify.mobile_app_phone_a"
TAG = "cave_dwd_storm"
ERROR = "(Error|Timeout) sending notification to Phone A"
GIVEN_UP = "A push could not be delivered after 4 repeats; it is given up"

OK, DOWN, LIMITED, GARBLED = 201, 0, 429, 200


class Relay:
    """The phone app's push service: answers as ``outcomes`` say, then as ``otherwise``."""

    def __init__(self) -> None:
        self.outcomes: list[int] = []
        self.otherwise = OK
        self.sent: list[dict[str, Any]] = []
        self.on_post: Callable[[], Any] | None = None

    async def answer(self, method: str, url: Any, data: Any) -> AiohttpClientMockResponse:
        self.sent.append({k: v for k, v in data.items() if k in ("title", "message", "data")})
        outcome = self.outcomes.pop(0) if self.outcomes else self.otherwise
        if self.on_post is not None:
            await self.on_post()
        if outcome == DOWN:
            raise ClientError("unreachable")
        if outcome == GARBLED:
            return AiohttpClientMockResponse(method, url, status=200, response=b"not json")
        return AiohttpClientMockResponse(method, url, status=outcome, json={})

    @property
    def messages(self) -> list[str]:
        return [sent["message"] for sent in self.sent]


@pytest.fixture
def relay(aioclient_mock: AiohttpClientMocker) -> Relay:
    relay = Relay()
    aioclient_mock.post(URL, side_effect=relay.answer)
    return relay


@pytest.fixture
def expected_errors() -> list[str]:
    # The second is the camera component's, which mobile_app imports, on a machine without the
    # picture library.
    return [ERROR, "Error loading libturbojpeg; .*"]


@pytest.fixture
def app_data() -> dict[str, Any]:
    """How the app can be reached: through its push service."""
    return {"push_token": "token", "push_url": URL}


@pytest.fixture
def no_cloud(monkeypatch: pytest.MonkeyPatch) -> None:
    """``mobile_app`` imports Home Assistant's ``cloud`` and ``conversation``, which need
    packages that are not installed here (this system runs neither). A push touches neither."""
    for name in ("cloud", "conversation"):
        stub = ModuleType(f"homeassistant.components.{name}")
        monkeypatch.setitem(sys.modules, stub.__name__, stub)
        monkeypatch.setattr(homeassistant.components, name, stub, raising=False)
    cloud: Any = sys.modules["homeassistant.components.cloud"]
    cloud.CloudConnectionState = SimpleNamespace(CLOUD_DISCONNECTED=None)
    cloud.CloudNotAvailable = HomeAssistantError
    cloud.async_is_logged_in = cloud.async_is_connected = lambda hass: False
    cloud.async_listen_cloudhook_change = lambda *args: lambda: None
    cloud.async_listen_connection_change = lambda *args: lambda: None


@pytest.fixture
async def phone(
    no_cloud: None,
    hass: HomeAssistant,
    hass_admin_user: MockUser,
    relay: Relay,
    app_data: dict[str, Any],
) -> None:
    MockConfigEntry(
        domain="mobile_app",
        title="Phone A",
        data={
            "app_id": "io.example.app",
            "app_name": "App",
            "app_version": "1",
            "device_id": "device-a",
            "device_name": "Phone A",
            "manufacturer": "Maker",
            "model": "Model",
            "os_name": "Android",
            "os_version": "16",
            "supports_encryption": False,
            "user_id": hass_admin_user.id,
            "webhook_id": "webhook-a",
            "app_data": app_data,
        },
    ).add_to_hass(hass)
    assert await async_setup_component(hass, "mobile_app", {})
    await hass.async_block_till_done()
    assert hass.services.has_service("notify", "mobile_app_phone_a")


@pytest.fixture
async def package(hass: HomeAssistant, freezer: FrozenDateTimeFactory, phone: None) -> None:
    assert await async_setup_component(hass, "cave_push", {"cave_push": {}})
    await load_package(hass, freezer)
    await set_helper(hass, "cave_notify_service", PHONE)


async def notify(hass: HomeAssistant, message: str, **data: Any) -> None:
    await hass.services.async_call(
        "script", "cave_notify", {"title": "T", "message": message, **data}, blocking=True
    )
    await idle(hass)


async def clear(hass: HomeAssistant, tag: str) -> None:
    await hass.services.async_call("script", "cave_notify_clear", {"tag": tag}, blocking=True)
    await idle(hass)


async def test_a_push_that_fails_is_sent_again_with_the_same_tag_until_it_arrives(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN, DOWN]
    buttons = [{"action": "URI", "title": "Open", "uri": "/x"}]
    await notify(hass, "Storm", tag=TAG, actions=buttons)
    assert relay.messages == ["Storm"]
    await advance(hass, freezer, 1)
    assert relay.messages == ["Storm"] * 2
    await advance(hass, freezer, 4)
    assert relay.messages == ["Storm"] * 2, "the second repeat waits five minutes"
    await advance(hass, freezer, 1)
    assert relay.messages == ["Storm"] * 3
    await advance(hass, freezer, 60)
    assert relay.messages == ["Storm"] * 3, "it arrived"
    assert relay.sent[0] == relay.sent[1] == relay.sent[2]
    assert relay.sent[0]["data"] == {"actions": buttons, "tag": TAG}


async def test_a_push_that_arrives_is_sent_once(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    await notify(hass, "Storm", tag=TAG)
    await advance(hass, freezer, 60)
    assert relay.sent == [{"title": "T", "message": "Storm", "data": {"tag": TAG}}]


async def test_a_message_without_a_tag_gets_one_that_its_repeat_keeps(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN]
    await notify(hass, "Door opened")
    await notify(hass, "Door opened")
    await advance(hass, freezer, 1)
    first, second, repeat = (sent["data"]["tag"] for sent in relay.sent)
    assert first.startswith("cave_push_")
    assert first == repeat != second, "a later message does not replace an earlier one"


async def test_it_gives_up_after_four_repeats_with_one_line_without_the_message(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    caplog: pytest.LogCaptureFixture,
) -> None:
    relay.otherwise = DOWN
    await notify(hass, "Frost", tag=TAG)
    await advance(hass, freezer, 1 + 5 + 15 + 30)
    assert len(relay.sent) == 5
    await advance(hass, freezer, 120)
    assert len(relay.sent) == 5
    ours = [r for r in caplog.records if r.name == "custom_components.cave_push"]
    assert [r.getMessage() for r in ours] == [GIVEN_UP]


async def test_a_rate_limit_is_not_repeated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.otherwise = LIMITED
    await notify(hass, "Storm", tag=TAG)
    await advance(hass, freezer, 60)
    assert len(relay.sent) == 1


async def test_only_the_newest_message_of_a_tag_is_repeated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN]
    await notify(hass, "Warning", tag=TAG)
    await notify(hass, "Severe warning", tag=TAG)
    await advance(hass, freezer, 60)
    assert relay.messages == ["Warning", "Severe warning"]


async def test_a_cleared_message_does_not_come_back_and_a_failed_clear_is_repeated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN, DOWN]
    await notify(hass, "Storm", tag=TAG)
    await clear(hass, TAG)
    await advance(hass, freezer, 60)
    assert relay.messages == ["Storm", "clear_notification", "clear_notification"]


async def test_a_message_during_a_repeat_under_way_goes_after_it(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    """The clear arrives while the repeat is being posted: it must not overtake it, and the
    repeat that fails after it is not repeated again."""
    order: list[str] = []
    relay.outcomes = [DOWN, DOWN]
    await notify(hass, "Storm", tag=TAG)

    async def clear_meanwhile() -> None:
        relay.on_post = None
        await hass.services.async_call("script", "cave_notify_clear", {"tag": TAG}, blocking=True)
        for _ in range(20):
            await asyncio.sleep(0)
        order.append(f"repeat done after {len(relay.sent)} posts")

    relay.on_post = clear_meanwhile
    await advance(hass, freezer, 1)
    assert relay.messages == ["Storm", "Storm", "clear_notification"]
    assert order == ["repeat done after 2 posts"]
    await advance(hass, freezer, 60)
    assert len(relay.sent) == 3


async def test_a_waiting_repeat_holds_up_no_other_message(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN]
    await notify(hass, "Storm", tag=TAG)
    await notify(hass, "Bins", tag="cave_bins_collection")
    assert relay.messages == ["Storm", "Bins"]
    await advance(hass, freezer, 1)
    assert relay.messages == ["Storm", "Bins", "Storm"]


async def test_what_waits_is_dropped_when_home_assistant_stops(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    """The stated limit: a restart loses the waiting repeats."""
    relay.outcomes = [DOWN]
    await notify(hass, "Storm", tag=TAG)
    hass.bus.async_fire("homeassistant_stop")  # the event alone is no stop, and uses nothing up
    hass.set_state(CoreState.stopping)
    hass.bus.async_fire("homeassistant_stop")
    await hass.async_block_till_done()
    await advance(hass, freezer, 60)
    assert len(relay.sent) == 1
    assert not any(
        type(h).__module__ == cave_push.__name__
        for h in logging.getLogger(cave_push.PUSH_LOGGER).handlers
    )


async def test_a_stop_event_while_home_assistant_runs_drops_nothing(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    """The core's state says whether Home Assistant stops, not the event."""
    relay.outcomes = [DOWN]
    await notify(hass, "Storm", tag=TAG)
    hass.bus.async_fire("homeassistant_stop")
    await hass.async_block_till_done()
    await advance(hass, freezer, 60)
    assert relay.messages == ["Storm", "Storm"]
    relay.outcomes = [DOWN]  # and a later one is still seen to fail
    await notify(hass, "Bins", tag="cave_bins_collection")
    await advance(hass, freezer, 60)
    assert relay.messages == ["Storm", "Storm", "Bins", "Bins"]


async def test_the_fallback_of_an_unconfirmed_local_push_is_repeated_too(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
) -> None:
    """The app is connected and does not confirm: after 10 s the integration tries the push
    service, long after the call returned, and that failure counts as this message's."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "mobile_app/push_notification_channel",
            "webhook_id": "webhook-a",
            "support_confirm": True,
        }
    )
    assert (await client.receive_json())["success"]
    relay.outcomes = [DOWN]
    await notify(hass, "Storm", tag=TAG)
    assert relay.sent == [], "it went to the app's connection"
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await idle(hass)
    assert relay.messages == ["Storm"]
    await advance(hass, freezer, 1)
    assert relay.messages == ["Storm", "Storm"]


async def test_an_action_that_does_not_exist_is_not_repeated(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    expected_errors: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    expected_errors[:] = [r".*mobile_app_gone.*"]
    await notify(hass, "Storm", notify_service="notify.mobile_app_gone")
    await advance(hass, freezer, 60)
    assert relay.sent == []
    assert not [r for r in caplog.records if r.name == "custom_components.cave_push"]


async def test_cave_push_calls_nothing_but_the_phone_apps_action(
    hass: HomeAssistant, package: None
) -> None:
    calls = async_mock_service(hass, "notify", "other")
    with pytest.raises(Exception, match="does not match"):
        await hass.services.async_call(
            "cave_push",
            "send",
            {"action": "notify.other", "data": {"message": "x"}},
            blocking=True,
        )
    assert calls == []


async def test_only_so_many_messages_are_kept_and_the_oldest_waiting_one_is_given_up(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cave_push, "KEPT", 2)
    relay.outcomes = [DOWN, DOWN, DOWN]
    for message in ("one", "two", "three"):
        await notify(hass, message, tag=f"cave_{message}")
    await advance(hass, freezer, 1)
    assert sorted(relay.messages[3:]) == ["three", "two"]


# --- The persistent notification the message belongs to -----------------------------------


async def dismiss(hass: HomeAssistant, notification_id: str) -> None:
    await hass.services.async_call(
        "persistent_notification",
        "dismiss",
        {"notification_id": notification_id},
        blocking=True,
    )
    await idle(hass)


@pytest.mark.parametrize("how", ["dismiss", "clear by id only"])
async def test_a_message_whose_notification_was_removed_is_not_repeated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay, how: str
) -> None:
    """No tag, as most callers: only the notification id connects the two."""
    relay.outcomes = [DOWN]
    await notify(hass, "Battery low", notification_id="cave_battery_hall")
    if how == "dismiss":
        await dismiss(hass, "cave_battery_hall")
    else:
        await hass.services.async_call(
            "script", "cave_notify_clear", {"notification_id": "cave_battery_hall"}, blocking=True
        )
        await idle(hass)
    await advance(hass, freezer, 60)
    assert len(relay.sent) == 1


async def test_the_notification_id_never_reaches_the_phone(
    hass: HomeAssistant, package: None, relay: Relay
) -> None:
    await notify(hass, "Battery low", notification_id="cave_battery_hall", tag=TAG)
    assert relay.sent == [{"title": "T", "message": "Battery low", "data": {"tag": TAG}}]


async def test_a_newer_message_of_the_same_id_takes_the_older_ones_place(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN]
    await notify(hass, "Mould risk", notification_id="cave_mould")
    await notify(hass, "Risk over", notification_id="cave_mould")
    await advance(hass, freezer, 60)
    assert relay.messages == ["Mould risk", "Risk over"]


async def test_off_then_on_with_the_same_id_during_an_outage_repeats_only_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.otherwise = DOWN
    await notify(hass, "Off", notification_id="cave_state")
    await advance(hass, freezer, 3)
    await dismiss(hass, "cave_state")
    await notify(hass, "On", notification_id="cave_state")
    await advance(hass, freezer, 4)
    relay.otherwise = OK
    await advance(hass, freezer, 60)
    assert relay.messages[:2] == ["Off", "Off"]
    assert set(relay.messages[2:]) == {"On"}


async def test_a_removal_ends_the_repeats_also_when_the_id_is_used_again_silently(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN]
    await notify(hass, "Off", notification_id="cave_state")
    await dismiss(hass, "cave_state")
    await notify(hass, "On", notification_id="cave_state", copy=False)
    await advance(hass, freezer, 60)
    assert len(relay.sent) == 1


async def test_a_message_dismissed_while_it_was_still_queued_is_not_repeated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    async def dismiss_the_waiting_one() -> None:
        relay.on_post = None
        await hass.services.async_call(
            "script",
            "cave_notify",
            {"title": "T", "message": "Second", "notification_id": "cave_second"},
            blocking=True,
        )
        await hass.services.async_call(
            "persistent_notification",
            "dismiss",
            {"notification_id": "cave_second"},
            blocking=True,
        )

    relay.on_post = dismiss_the_waiting_one
    relay.outcomes = [OK, DOWN]
    await notify(hass, "First")
    assert relay.messages == ["First", "Second"], "sent once, as without cave_push"
    await advance(hass, freezer, 60)
    assert relay.messages == ["First", "Second"]


async def test_a_message_without_a_notification_of_its_own_is_repeated(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    """The package's summary goes to the phone alone, by the event, without any notification."""
    relay.outcomes = [DOWN]
    hass.bus.async_fire("cave_notify_copy", {"title": "T", "message": "Summary"})
    await idle(hass)
    await advance(hass, freezer, 1)
    assert relay.messages == ["Summary", "Summary"]


# --- The other ways an attempt fails ------------------------------------------------------


@pytest.mark.parametrize("app_data", [{"push_websocket_channel": True}])
async def test_an_app_that_is_not_connected_is_tried_again_until_it_is(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    expected_errors: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An app without a push service: the action raises while it is not connected."""
    await notify(hass, "Storm", tag=TAG)
    ours = [r.getMessage() for r in caplog.records if r.name == "custom_components.cave_push"]
    assert ours == ["A push could not be sent (HomeAssistantError)"]
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "mobile_app/push_notification_channel", "webhook_id": "webhook-a"}
    )
    assert (await client.receive_json())["success"]
    await advance(hass, freezer, 1)
    assert (await client.receive_json())["event"]["message"] == "Storm"


async def test_an_action_that_goes_away_between_the_attempts_is_waited_for(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN]
    await notify(hass, "Storm", tag=TAG)
    hass.services.async_remove("notify", "mobile_app_phone_a")
    await advance(hass, freezer, 1)
    back = async_mock_service(hass, "notify", "mobile_app_phone_a")
    await advance(hass, freezer, 5)
    assert [call.data["message"] for call in back] == ["Storm"]


async def test_an_answer_that_cannot_be_read_is_repeated_and_logged_as_before(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    expected_errors: list[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    expected_errors.append("(Cave: send a notification copy|Unexpected error while executing).*")
    relay.outcomes = [GARBLED]
    await notify(hass, "Storm", tag=TAG)
    failed = "Unexpected error while executing automation automation.cave_send_a_notification_copy"
    assert any(r.getMessage().startswith(failed) for r in caplog.records)
    await advance(hass, freezer, 1)
    assert relay.messages == ["Storm", "Storm"]


async def test_a_message_that_waits_is_not_the_one_forgotten(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cave_push, "KEPT", 2)
    relay.outcomes = [DOWN]
    for message in ("one", "two", "three", "four"):
        await notify(hass, message, tag=f"cave_{message}")
    await advance(hass, freezer, 1)
    assert relay.messages == ["one", "two", "three", "four", "one"]


async def test_another_notify_action_is_not_sent_through_cave_push(
    hass: HomeAssistant, package: None
) -> None:
    other = async_mock_service(hass, "notify", "other")
    through: list[Event] = []

    @callback
    def seen(event: Event) -> None:
        if event.data["domain"] == "cave_push":
            through.append(event)

    hass.bus.async_listen("call_service", seen)
    await set_helper(hass, "cave_notify_service", "notify.other")
    await notify(hass, "Storm", tag=TAG, notification_id="cave_x")
    assert [dict(call.data) for call in other] == [{"title": "T", "message": "Storm"}]
    assert through == []


async def test_a_removal_while_the_push_is_posted_counts_though_the_id_is_there_again(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    async def remove_and_show_again() -> None:
        relay.on_post = None
        for service, data in (("dismiss", {}), ("create", {"message": "On"})):
            await hass.services.async_call(
                "persistent_notification",
                service,
                {"notification_id": "cave_state", **data},
                blocking=True,
            )

    relay.on_post = remove_and_show_again
    relay.outcomes = [DOWN]
    await notify(hass, "Off", notification_id="cave_state")
    await advance(hass, freezer, 60)
    assert relay.messages == ["Off"]


@pytest.mark.parametrize("tag", [{"tag": TAG}, {}], ids=["tag", "no tag"])
async def test_another_phones_message_of_the_same_id_does_not_end_this_ones_repeat(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    package: None,
    relay: Relay,
    tag: dict[str, str],
) -> None:
    other = async_mock_service(hass, "notify", "mobile_app_phone_b")
    relay.outcomes = [DOWN]
    await notify(hass, "Laundry done", notification_id="cave_laundry", **tag)
    await notify(
        hass,
        "Laundry done",
        notification_id="cave_laundry",
        notify_service="notify.mobile_app_phone_b",
        **tag,
    )
    await advance(hass, freezer, 60)
    assert relay.messages == ["Laundry done"] * 2
    assert len(other) == 1


async def test_a_clear_whose_notification_is_already_gone_is_repeated_until_it_arrives(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, package: None, relay: Relay
) -> None:
    relay.outcomes = [DOWN, DOWN]
    await hass.services.async_call(
        "script", "cave_notify_clear", {"notification_id": TAG, "tag": TAG}, blocking=True
    )
    await idle(hass)
    await advance(hass, freezer, 60)
    assert relay.messages == ["clear_notification"] * 3
