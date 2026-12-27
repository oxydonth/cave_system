"""Who may use the IMAP actions of Home Assistant on the parcels' mailbox (concept section 19.3,
P11): administrators and calls without a user.

The IMAP integration is Home Assistant's own, set up from a config entry; the mail server alone is
made up. Every message is invented.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import probatio as vol
import pytest
from aioimaplib import Response
from freezegun.api import FrozenDateTimeFactory
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components.imap import services as imap_services
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import (
    Context,
    CoreState,
    Event,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.setup import async_set_domains_to_be_loaded, async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import CLIENT_ID, MockConfigEntry

from custom_components.cave_parcels import mailbox_access

from . import messages as m
from .rig import CONFIG, PARCELS, Server, raw, write_applied

ISSUE = ("cave_parcels", "mailbox_access")
OTHER = "other@example.org"
REPO = Path(__file__).parents[2]
SUBJECT = m.DHL_TODAY.subject
SENDER = m.DHL_TODAY.sender

ANSWERS = ("fetch", "fetch_part")
CHANGES = ("seen", "move", "delete")
MORE: dict[str, dict[str, Any]] = {"fetch_part": {"part": "0"}, "move": {"target_folder": "Old"}}


class MailServer(Server):
    """The folder, also for the integration's own polling, and what was done to it."""

    timeout = 10

    def __init__(self) -> None:
        super().__init__()
        self.changes: list[str] = []
        self.other = asyncio.Event()  # the server of a second entry answers once it is set

    def has_capability(self, _name: str) -> bool:
        return False

    def has_pending_idle(self) -> bool:
        return False

    async def stop_wait_server_push(self) -> None:
        pass

    async def logout(self) -> None:
        pass

    async def noop(self) -> None:
        pass

    async def search(self, *_: Any, **__: Any) -> tuple[str, list[bytes]]:
        numbers = " ".join(str(n + 1) for n in range(len(self.folder)))
        return "OK", [numbers.encode(), b"done"]

    async def store(self, uid: str, flags: str) -> Response:
        self.changes.append(f"store {uid} {flags}")
        return Response("OK", [])

    async def copy(self, uid: str, folder: str) -> Response:
        self.changes.append(f"copy {uid} {folder}")
        return Response("OK", [])

    @property
    def protocol(self) -> Any:
        server = self
        base = super().protocol

        class Protocol:
            transport = base.transport

            async def expunge(self, uid: str, by_uid: bool) -> Response:
                server.changes.append(f"expunge {uid}")
                return Response("OK", [])

        return Protocol()


@pytest.fixture
def mailbox() -> Iterator[MailServer]:
    found = MailServer()
    found.folder = [raw(m.DHL_TODAY, html="<p>An example</p>")]

    async def connect(data: Any) -> MailServer:
        if data["username"] == OTHER:
            await found.other.wait()
        return found

    with (
        patch("homeassistant.components.imap.connect_to_server", connect),
        patch("homeassistant.components.imap.coordinator.connect_to_server", connect),
        patch("homeassistant.components.imap.services.connect_to_server", connect),
    ):
        yield found


def imap_entry(address: str) -> MockConfigEntry:
    return MockConfigEntry(
        domain="imap",
        title=address,
        data={
            "server": "imap.example.org",
            "port": 993,
            "username": address,
            "password": "example",
            "charset": "utf-8",
            "folder": "INBOX",
            "search": "ALL",
            "enable_push": False,
            "event_message_data": [],
        },
    )


class Home:
    """Home Assistant with its IMAP integration, the parcels and four logins."""

    def __init__(self, hass: HomeAssistant, mailbox: MailServer) -> None:
        self.hass = hass
        self.mailbox = mailbox
        self.entry = imap_entry("parcels@example.org")
        self.users: dict[str, str | None] = {"nobody": None}
        self.tokens: dict[str, str] = {}

    async def prepare(self) -> None:
        self.entry.add_to_hass(self.hass)
        er.async_get(self.hass).async_get_or_create(
            "sensor",
            "imap",
            self.entry.entry_id,
            config_entry=self.entry,
            suggested_object_id="parcel_mailbox",
        )
        write_applied(self.hass, CONFIG)
        # The owner is an administrator whatever the groups say, so the first user is not used.
        await self.hass.auth.async_create_user("owner", group_ids=[GROUP_ID_ADMIN])
        for name, group in {
            "administrator": GROUP_ID_ADMIN,
            "ordinary": GROUP_ID_USER,
            "wall": GROUP_ID_USER,
        }.items():
            user = await self.hass.auth.async_create_user(name, group_ids=[group])
            token = await self.hass.auth.async_create_refresh_token(user, CLIENT_ID)
            self.users[name] = user.id
            self.tokens[name] = self.hass.auth.async_create_access_token(token)

    async def set_up(self, *domains: str) -> None:
        for domain in domains:
            assert await async_setup_component(self.hass, domain, {"cave_parcels": {}})
            await self.settle()

    async def settle(self) -> None:
        await self.hass.async_block_till_done(wait_background_tasks=True)

    def data(self, action: str) -> dict[str, Any]:
        return {"entry": self.entry.entry_id, "uid": "1", **MORE.get(action, {})}

    async def call(self, action: str, who: str, **data: Any) -> Any:
        return await self.hass.services.async_call(
            "imap",
            action,
            self.data(action) | data,
            blocking=True,
            context=Context(user_id=self.users[who]),
            return_response=self.hass.services.supports_response("imap", action)
            is not SupportsResponse.NONE,
        )

    async def handler(self, action: str) -> Any:
        """What Home Assistant's own handler answers, without a registry between."""
        handler = {
            "fetch": imap_services._async_fetch,
            "fetch_part": imap_services._async_fetch_part,
        }[action]
        return await handler(ServiceCall(self.hass, "imap", action, self.data(action)))

    async def assert_limited(self) -> None:
        """Every action answers the administrator and no user, and refuses everybody else."""
        actions = self.hass.services.async_services_for_domain("imap")
        assert set(actions) >= {*ANSWERS, *CHANGES}
        for action in actions:
            for who in ("ordinary", "wall"):
                before = [*self.mailbox.commands], [*self.mailbox.changes]
                with pytest.raises(Unauthorized):
                    await self.call(action, who)
                assert before == (self.mailbox.commands, self.mailbox.changes)
        for who in ("administrator", "nobody"):
            for action in ANSWERS:
                assert await self.call(action, who) == await self.handler(action)
            for action in CHANGES:
                self.mailbox.changes.clear()
                await self.call(action, who)
                assert self.mailbox.changes

    def parcels(self) -> tuple[str, str]:
        state = self.hass.states.get(PARCELS)
        assert state is not None
        return state.state, state.attributes["mailbox"]

    def issue(self) -> ir.IssueEntry | None:
        return ir.async_get(self.hass).async_get_issue(*ISSUE)


@pytest.fixture
async def home(
    hass: HomeAssistant, mailbox: MailServer, freezer: FrozenDateTimeFactory
) -> AsyncIterator[Home]:
    freezer.move_to(dt_util.as_utc(m.SENT))
    found = Home(hass, mailbox)
    await found.prepare()
    yield found
    await hass.config_entries.async_unload(found.entry.entry_id)


ORDERS = [("imap", "cave_parcels"), ("cave_parcels", "imap")]


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_the_actions_are_for_administrators(home: Home, order: tuple[str, str]) -> None:
    await home.set_up(*order)
    assert home.entry.state is ConfigEntryState.LOADED
    await home.assert_limited()
    assert home.issue() is None


async def test_the_answer_is_the_message(home: Home) -> None:
    """What ``assert_limited`` compares is an answer with the message in it."""
    await home.set_up(*ORDERS[0])
    answer = await home.call("fetch", "administrator")
    assert (answer["subject"], answer["sender"]) == (SUBJECT, SENDER)
    assert m.DHL_NUMBER in answer["text"]
    assert (await home.call("fetch_part", "administrator"))["content_type"] == "text/plain"


async def test_a_user_who_does_not_exist_any_more_is_refused(home: Home) -> None:
    await home.set_up(*ORDERS[0])
    home.users["gone"] = "0" * 32
    with pytest.raises(UnknownUser):
        await home.call("fetch", "gone")


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_schema_and_response_are_kept(home: Home, order: tuple[str, str]) -> None:
    await home.set_up(*order)
    for action in ANSWERS:
        assert home.hass.services.supports_response("imap", action) is SupportsResponse.ONLY
        with pytest.raises(ServiceValidationError, match="return_response"):
            await home.hass.services.async_call("imap", action, home.data(action), blocking=True)
    for action in CHANGES:
        assert home.hass.services.supports_response("imap", action) is SupportsResponse.NONE
    for action in (*ANSWERS, *CHANGES):
        for wrong in ({"uid": "1\r\nNOOP"}, {"unknown": 1}):
            with pytest.raises(vol.Invalid):
                await home.call(action, "administrator", **wrong)


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_the_parcels_are_read_as_before(home: Home, order: tuple[str, str]) -> None:
    await home.set_up(*order)
    await home.hass.services.async_call("cave_parcels", "reload", blocking=True)
    await home.settle()
    state = home.hass.states.get(PARCELS)
    assert state is not None
    assert (state.state, state.attributes["mailbox"]) == ("1", "ok")


async def test_the_limit_waits_for_no_mail_server(home: Home) -> None:
    """Both integrations are set up together, as at a start of Home Assistant, and a second IMAP
    entry is still connecting."""
    hass = home.hass
    other = imap_entry(OTHER)
    other.add_to_hass(hass)
    domains = ["imap", "cave_parcels"]
    async_set_domains_to_be_loaded(hass, set(domains))
    start = asyncio.gather(
        *(async_setup_component(hass, domain, {"cave_parcels": {}}) for domain in domains)
    )
    for _ in range(300):
        if home.entry.state is ConfigEntryState.LOADED and "cave_parcels" in hass.config.components:
            break
        # Not ``asyncio.sleep``: the test's clock stands still.
        await hass.async_add_executor_job(time.sleep, 0.01)
    assert home.entry.state is ConfigEntryState.LOADED
    assert other.state is ConfigEntryState.SETUP_IN_PROGRESS
    try:
        await home.assert_limited()
        assert other.state is ConfigEntryState.SETUP_IN_PROGRESS
    finally:
        home.mailbox.other.set()
        assert await start == [True, True]
        await home.settle()
    await home.assert_limited()
    await hass.config_entries.async_unload(other.entry_id)


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_the_mailbox_is_read_once_home_assistant_has_started(
    home: Home, order: tuple[str, str]
) -> None:
    """Until then the parcels are as last known, whichever integration is there first."""
    home.hass.set_state(CoreState.not_running)
    await home.set_up(*order)
    assert home.parcels() == ("0", "ok")
    home.hass.set_state(CoreState.starting)
    home.hass.bus.async_fire("imap_content", {"entry_id": home.entry.entry_id, "uid": "1"})
    await home.settle()
    assert home.parcels() == ("0", "ok")
    # The event alone is no start.
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.settle()
    assert home.parcels() == ("0", "ok")
    home.hass.set_state(CoreState.running)
    home.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await home.settle()
    assert home.parcels() == ("1", "ok")


async def test_a_mailbox_that_comes_after_the_start_is_read_at_once(home: Home) -> None:
    await home.set_up("cave_parcels")
    assert home.parcels() == ("0", "unreachable")
    await home.set_up("imap")
    await home.settle()
    assert home.parcels() == ("1", "ok")


async def test_a_reload_of_the_mailbox_is_read_at_once(home: Home) -> None:
    await home.set_up(*ORDERS[0])
    home.mailbox.folder.append(raw(m.HERMES_TODAY))
    assert await home.hass.config_entries.async_reload(home.entry.entry_id)
    await home.settle()
    assert home.parcels() == ("2", "ok")


async def _reload_parcels_entry(home: Home) -> None:
    (entry,) = home.hass.config_entries.async_entries("cave_parcels")
    assert await home.hass.config_entries.async_reload(entry.entry_id)


async def _reload_parcels_file(home: Home) -> None:
    write_applied(home.hass, f"{CONFIG}forget_after: 5\n")
    await home.hass.services.async_call("cave_parcels", "reload", blocking=True)


async def _reload_imap_entry(home: Home) -> None:
    assert await home.hass.config_entries.async_reload(home.entry.entry_id)


async def _register_again(home: Home) -> None:
    imap_services.async_setup_services(home.hass)


async def _remove_and_register(home: Home) -> None:
    for action in home.hass.services.async_services_for_domain("imap"):
        home.hass.services.async_remove("imap", action)
    imap_services.async_setup_services(home.hass)


async def _register_during_an_event(home: Home) -> None:
    """A registration while another event is handled is announced only after it."""

    @callback
    def register(_event: Event) -> None:
        imap_services.async_setup_services(home.hass)

    home.hass.bus.async_listen_once("example", register)
    home.hass.bus.async_fire("example")


@pytest.mark.parametrize(
    "again",
    [
        _reload_parcels_entry,
        _reload_parcels_file,
        _reload_imap_entry,
        _register_again,
        _remove_and_register,
        _register_during_an_event,
    ],
)
@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_a_reload_changes_nothing(
    home: Home, order: tuple[str, str], again: Callable[[Home], Any]
) -> None:
    await home.set_up(*order)
    for _ in range(2):
        await again(home)
        await home.assert_limited()
    assert home.issue() is None


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_each_registration_is_answered_once(home: Home, order: tuple[str, str]) -> None:
    """Its own registration is announced as well, and is not limited again."""
    with patch.object(
        mailbox_access, "async_register_admin_service", wraps=async_register_admin_service
    ) as register:
        await home.set_up(*order)
        first = [call.args[2] for call in register.call_args_list]
        assert sorted(first) == sorted([*ANSWERS, *CHANGES])
        imap_services.async_setup_services(home.hass)
        assert register.call_count == 2 * len(first)


async def test_a_registration_leaves_no_moment_open(home: Home) -> None:
    """The action is limited before the code that registered it goes on."""
    await home.set_up(*ORDERS[0])
    imap_services.async_setup_services(home.hass)
    call = home.call("fetch", "ordinary")
    with pytest.raises(Unauthorized):
        call.send(None)
    call.close()


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_an_action_of_a_later_home_assistant_is_limited_too(
    home: Home, order: tuple[str, str]
) -> None:
    async def summary(call: ServiceCall) -> ServiceResponse:
        return {"summary": call.data["uid"]}

    @callback
    def register() -> None:
        home.hass.services.async_register(
            "imap",
            "summary",
            summary,
            supports_response=SupportsResponse.OPTIONAL,
            description_placeholders={"example": "yes"},
        )

    if order[0] == "imap":
        register()  # there before the parcels are
    await home.set_up(*order)
    register()
    await home.assert_limited()
    assert await home.call("summary", "administrator") == {"summary": "1"}
    found = home.hass.services.async_services_for_domain("imap")["summary"]
    assert found.supports_response is SupportsResponse.OPTIONAL
    assert found.description_placeholders == {"example": "yes"}


async def test_other_integrations_are_left_alone(home: Home) -> None:
    async def other(call: ServiceCall) -> None:
        pass

    await home.set_up(*ORDERS[0])
    home.hass.services.async_register("example", "fetch", other)
    found = home.hass.services.async_services_for_domain("example")["fetch"]
    assert found.job.target is other


async def test_without_the_parcels_file_the_actions_are_limited_as_well(home: Home) -> None:
    write_applied(home.hass, None)
    await home.set_up(*ORDERS[0])
    assert home.hass.states.get(PARCELS) is None
    await home.assert_limited()


async def test_without_the_imap_integration_nothing_is_said(home: Home) -> None:
    await home.set_up("cave_parcels")
    assert home.issue() is None
    assert home.hass.services.async_services_for_domain("imap") == {}


async def test_a_script_acts_for_who_started_it_and_an_automation_for_nobody(home: Home) -> None:
    hass = home.hass
    await home.set_up(*ORDERS[0])
    steps = [
        {
            "action": "imap.fetch",
            "data": home.data("fetch"),
            "response_variable": "mail",
        },
        {"event": "example_done", "event_data": {"subject": "{{ mail.subject }}"}},
    ]
    done: list[str] = []

    @callback
    def note(event: Event) -> None:
        done.append(event.data["subject"])

    hass.bus.async_listen("example_done", note)
    assert await async_setup_component(hass, "script", {"script": {"read": {"sequence": steps}}})
    assert await async_setup_component(
        hass,
        "automation",
        {"automation": {"trigger": {"platform": "event", "event_type": "go"}, "action": steps}},
    )

    async def run(who: str) -> None:
        context = Context(user_id=home.users[who])
        await hass.services.async_call("script", "read", blocking=True, context=context)

    with pytest.raises(Unauthorized):
        await run("ordinary")
    assert done == []
    await run("administrator")
    await run("nobody")
    assert done == [SUBJECT] * 2
    hass.bus.async_fire("go", context=Context(user_id=home.users["ordinary"]))
    await home.settle()
    assert done == [SUBJECT] * 3


async def test_through_the_real_interfaces(
    home: Home, hass_ws_client: Any, hass_client: Any
) -> None:
    hass = home.hass
    await home.set_up("api", "websocket_api", *ORDERS[0])
    for who, allowed in (("ordinary", False), ("wall", False), ("administrator", True)):
        socket = await hass_ws_client(hass, home.tokens[who])
        await socket.send_json_auto_id(
            {
                "type": "call_service",
                "domain": "imap",
                "service": "fetch",
                "service_data": home.data("fetch"),
                "return_response": True,
            }
        )
        answer = await socket.receive_json()
        assert answer["success"] is allowed
        assert (SUBJECT in json.dumps(answer, ensure_ascii=False)) is allowed
        if not allowed:
            assert answer["error"]["message"] == "Unauthorized"

        client = await hass_client(home.tokens[who])
        response = await client.post(
            "/api/services/imap/fetch?return_response", json=home.data("fetch")
        )
        assert response.status == (200 if allowed else 401)
        assert (SUBJECT in json.dumps(await _body(response), ensure_ascii=False)) is allowed


async def _body(response: Any) -> Any:
    text = await response.text()
    return json.loads(text) if response.status == 200 else text


async def test_the_event_of_a_message_is_for_administrators(
    home: Home, hass_ws_client: Any
) -> None:
    """Home Assistant's own rule, which the parcels rest on: the event holds sender and subject."""
    await home.set_up("websocket_api", *ORDERS[0])
    for who, allowed in (("ordinary", False), ("administrator", True)):
        socket = await hass_ws_client(home.hass, home.tokens[who])
        for asked in ({"event_type": "imap_content"}, {}):  # {}: every event
            await socket.send_json_auto_id({"type": "subscribe_events", **asked})
            assert (await socket.receive_json())["success"] is allowed


async def test_no_state_holds_what_a_message_says(home: Home) -> None:
    await home.set_up(*ORDERS[0])
    states = [state.as_dict() for state in home.hass.states.async_all()]
    assert {"sensor.parcel_mailbox", PARCELS} <= {state["entity_id"] for state in states}
    said = json.dumps(states, default=str, ensure_ascii=False)
    for word in (SUBJECT, SENDER, m.DHL_NUMBER):
        assert word not in said


# --- when it fails


@pytest.mark.parametrize("order", ORDERS, ids=lambda order: f"{order[0]} first")
async def test_an_action_that_cannot_be_limited_is_said_and_stops_nothing(
    home: Home, order: tuple[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    def failing(hass: HomeAssistant, domain: str, service: str, *args: Any, **more: Any) -> None:
        if service in ("fetch", "move"):
            raise TypeError("another signature")
        async_register_admin_service(hass, domain, service, *args, **more)

    with patch.object(mailbox_access, "async_register_admin_service", failing):
        await home.set_up(*order)
    issue = home.issue()
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.ERROR
    assert issue.translation_placeholders == {"actions": "imap.fetch, imap.move"}
    said = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
    assert "imap.fetch could not be limited to administrators" in said
    # The others are limited, and the parcels are read.
    for action in ("fetch_part", "seen", "delete"):
        with pytest.raises(Unauthorized):
            await home.call(action, "ordinary")
    state = home.hass.states.get(PARCELS)
    assert state is not None
    await home.hass.services.async_call("cave_parcels", "reload", blocking=True)
    await home.settle()
    state = home.hass.states.get(PARCELS)
    assert state is not None
    assert (state.state, state.attributes["mailbox"]) == ("1", "ok")

    # Registered again, each is limited; the notice goes with the last one.
    imap_services.async_setup_services(home.hass)
    await home.assert_limited()
    assert home.issue() is None
    caplog.clear()


async def test_when_the_actions_cannot_even_be_listed_the_parcels_start(
    home: Home, caplog: pytest.LogCaptureFixture
) -> None:
    await home.set_up("imap")
    with patch.object(
        type(home.hass.services), "async_services_for_domain", side_effect=AttributeError("gone")
    ):
        await home.set_up("cave_parcels")
    issue = home.issue()
    assert issue is not None
    assert issue.translation_placeholders == {"actions": "imap.*"}
    state = home.hass.states.get(PARCELS)
    assert state is not None
    assert state.state == "1"
    caplog.clear()


@pytest.mark.parametrize("language", ["en", "de"])
def test_the_notice_has_a_text(language: str) -> None:
    path = REPO / "custom_components" / "cave_parcels" / "translations" / f"{language}.json"
    text = json.loads(path.read_text("utf-8"))["issues"][mailbox_access.ISSUE_ACCESS]
    assert text["title"]
    assert "{actions}" in text["description"]
