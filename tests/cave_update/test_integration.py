"""cave_update with the real update, button and ``homeassistant`` components (concept section 4.6,
work package 34, "Home Assistant's side, in-process").

The server is a stand-in (``fakes.FakeServer``) that writes the two files and takes a request by
renaming it, as the request service does. Install's 60 seconds are a fraction of a second here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockUser, async_fire_time_changed
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.cave_update import model
from custom_components.cave_update import runtime as runtime_module
from custom_components.cave_update.const import DOMAIN, ISSUE_NOT_SET_UP
from custom_components.cave_update.runtime import UpdateRuntime
from custom_components.cave_update.shown import cleaned, markdown_stranger
from tests.cave_update.conftest import Clock
from tests.cave_update.fakes import INSTALLED, LATEST, FakeServer, as_read

UPDATE = "update.cave_system"
BUTTON = "button.cave_system_check_for_updates"
COMMAND = "sudo /opt/cave/scripts/provision-host.sh"
NOT_READY = ["missing", "disabled", "failed", "outdated", "directories"]


# --- helpers ----------------------------------------------------------------------------------


async def set_up(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, DOMAIN, {DOMAIN: {}})
    await hass.async_block_till_done()


def runtime(hass: HomeAssistant) -> UpdateRuntime:
    (entry,) = hass.config_entries.async_entries(DOMAIN)
    found: UpdateRuntime = entry.runtime_data
    return found


async def reread(hass: HomeAssistant) -> None:
    """What the integration's own timer does every 30 or 5 seconds."""
    await runtime(hass).async_refresh()
    await hass.async_block_till_done()


def attributes(hass: HomeAssistant) -> dict[str, Any]:
    state = hass.states.get(UPDATE)
    assert state is not None
    return dict(state.attributes)


def state_of(hass: HomeAssistant, entity_id: str = UPDATE) -> str:
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def install(hass: HomeAssistant, user: str | None = None) -> None:
    await hass.services.async_call(
        "update",
        "install",
        {"entity_id": UPDATE},
        blocking=True,
        context=Context(user_id=user),
    )


async def update_entity(hass: HomeAssistant, user: str | None = None) -> None:
    """Home Assistant's "Check for updates", as the frontend calls it."""
    await hass.services.async_call(
        "homeassistant",
        "update_entity",
        {"entity_id": [UPDATE]},
        blocking=True,
        context=Context(user_id=user),
    )


async def press(hass: HomeAssistant, user: str | None = None) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": BUTTON}, blocking=True, context=Context(user_id=user)
    )


# How often the helpers below look, every 5 ms: 20 seconds at least. Install flushes the request to
# the disk (fsync), which took longer than 2 seconds on a busy runner on 26 December 2026.
LOOKS = 4000


async def waiting_request(
    server: FakeServer, pressed: asyncio.Task[None] | None = None
) -> dict[str, Any]:
    """The request Install wrote, as soon as it is there. With ``pressed``, the task of the press,
    its own error is raised when it ends without a request."""
    for _ in range(LOOKS):
        found = server.waiting()
        if found is not None:
            return found
        if pressed is not None and pressed.done():
            pressed.result()
            break
        await asyncio.sleep(0.005)
    pytest.fail("no request was written")


async def shown_in_progress(hass: HomeAssistant) -> dict[str, Any]:
    """The entity's attributes once it shows the request just written: Install writes the file
    in the executor and the state when it is back in the event loop, a moment later."""
    for _ in range(LOOKS):
        found = attributes(hass)
        if found["in_progress"] is True:
            return found
        await asyncio.sleep(0.005)
    pytest.fail("the entity never showed the request in progress")


async def install_answered(
    hass: HomeAssistant, server: FakeServer, outcome: str, user: str | None = None, **fields: Any
) -> dict[str, Any]:
    """Press Install; the server takes the request and answers ``outcome``."""
    task = hass.async_create_task(install(hass, user))
    await waiting_request(server, task)
    request = server.take()
    server.answer(request, outcome, **fields)
    await task
    return request


@pytest.fixture
async def partner(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """A user who is not an administrator but may control entities, as the owner's partner."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    return MockUser(groups=[group]).add_to_hass(hass)


def issue(hass: HomeAssistant) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_NOT_SET_UP)


# --- the entities and their attributes --------------------------------------------------------


async def test_the_two_entities_on_one_device_and_their_attributes(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    registry = er.async_get(hass)
    update, button = registry.async_get(UPDATE), registry.async_get(BUTTON)
    assert update is not None
    assert button is not None
    assert update.device_id == button.device_id
    assert state_of(hass) == "on"
    found = attributes(hass)
    assert found["installed_version"] == INSTALLED
    assert found["latest_version"] == LATEST
    assert found["in_progress"] is False  # not None: Home Assistant's Install refuses that
    assert found["update_percentage"] is None
    assert found["release_url"].endswith(f"/releases/tag/{LATEST}")
    assert found["auto_update"] is False
    assert found["release_summary"] == (
        "Manual updates only. Installing restarts Home Assistant for about a minute; this page "
        "reconnects by itself."
    )
    assert found["title"] == "cave_system"
    assert found["stage"] is None
    assert found["friendly_name"] == "cave_system"
    assert "entity_picture" not in found  # no picture at the brands service
    assert found["supported_features"] == 1 | 4 | 16  # install, progress, release notes
    assert hass.states.get(BUTTON) is not None


async def test_an_entry_without_a_newer_release_is_off(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release(latest=INSTALLED, auto_update=True, notes=[], notes_url="")
    await set_up(hass)
    assert state_of(hass) == "off"
    assert attributes(hass)["release_url"] is None
    assert attributes(hass)["auto_update"] is True


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        json.dumps({"format": 2}),
        json.dumps({"format": 1, "installed": INSTALLED, "latest": LATEST}),
    ],
    ids=["unreadable", "unknown format", "incomplete"],
)
async def test_a_file_that_cannot_be_used_makes_the_entity_unavailable(
    hass: HomeAssistant, server: FakeServer, raw: str
) -> None:
    server.write_release_raw(raw)
    await set_up(hass)
    assert state_of(hass) == "unavailable"
    server.release()
    await reread(hass)
    assert state_of(hass) == "on"


async def test_a_release_file_that_cannot_be_read_makes_the_entity_unavailable(
    hass: HomeAssistant, server: FakeServer
) -> None:
    (server.status / "release.json").mkdir()
    await set_up(hass)
    assert state_of(hass) == "unavailable"


async def test_the_summary_stays_within_255_characters(
    hass: HomeAssistant, server: FakeServer
) -> None:
    failed = [{"release": f"v2026.11.{day:02}.1", "time": "x"} for day in range(1, 29)]
    server.release(failed=failed, button={"state": "missing", "concerned": ["x" * 80] * 5})
    await set_up(hass)
    summary = attributes(hass)["release_summary"]
    assert len(summary) <= 255
    assert COMMAND in summary


async def test_a_run_shows_its_stage_and_a_stale_run_ends_without_a_word(
    hass: HomeAssistant, server: FakeServer, clock: Clock
) -> None:
    server.run("switching")
    await set_up(hass)
    found = attributes(hass)
    assert found["in_progress"] is True
    assert found["update_percentage"] == 60
    assert found["stage"] == "switching"
    server.run("rolling-back")
    await reread(hass)
    assert attributes(hass)["update_percentage"] == 90
    clock.advance(5 * 3600 + 1)
    await reread(hass)
    found = attributes(hass)
    assert found["in_progress"] is False
    assert found["stage"] is None
    assert "see cave status on the server" in found["release_summary"]


async def test_after_a_rollback_the_failed_release_is_no_longer_offered(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release(latest=INSTALLED, failed=[{"release": LATEST, "time": "now"}], auto_update=True)
    server.last(id="a" * 32, release=LATEST, outcome="rolled-back", ended=server.last()["taken"])
    await set_up(hass)
    assert state_of(hass) == "off"
    summary = attributes(hass)["release_summary"]
    assert f"Failed and skipped: {LATEST}." in summary
    assert "failed and was rolled back" in summary


async def test_the_entity_is_not_polled_by_home_assistants_timer(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    entity = hass.data["entity_components"]["update"].get_entity(UPDATE)
    assert entity.should_poll is False
    for minutes in (1, 5, 30, 120):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=minutes))
        await hass.async_block_till_done()
    assert server.files() == []


# --- who may do what ---------------------------------------------------------------------------


@pytest.mark.parametrize("service", ["install", "skip", "clear_skipped"])
async def test_install_and_skip_are_refused_to_users_who_are_not_administrators(
    hass: HomeAssistant,
    server: FakeServer,
    hass_read_only_user: MockUser,
    partner: MockUser,
    service: str,
) -> None:
    server.release()
    await set_up(hass)
    for user in (hass_read_only_user, partner):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                "update",
                service,
                {"entity_id": UPDATE},
                blocking=True,
                context=Context(user_id=user.id),
            )
    assert server.files() == []


async def test_the_full_release_notes_are_for_administrators_only(
    hass: HomeAssistant,
    server: FakeServer,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    server.release()
    await set_up(hass)
    admin = await hass_ws_client(hass)
    await admin.send_json({"id": 1, "type": "update/release_notes", "entity_id": UPDATE})
    result = await admin.receive_json()
    assert result["success"] is True
    # Since Home Assistant 2026.12 the answer is an object: the entity's notes, and the messages
    # an entity may show above them, of which this one has none.
    assert result["result"] == {
        "release_notes": (
            "What v2026\\.12\\.03\\.2 brings\\, since the installed v2026\\.12\\.03\\.1\\, "
            "newest first\\:\n\n"
            "Installing restarts Home Assistant for about a minute\\; this page reconnects by "
            "itself\\.\n\n"
            "- WP34\\: the update in Home Assistant \\(\\#74\\)\n- Fix the \\*dashboard\\*"
        ),
        "messages": [],
    }
    other = await hass_ws_client(hass, hass_read_only_access_token)
    await other.send_json({"id": 1, "type": "update/release_notes", "entity_id": UPDATE})
    result = await other.receive_json()
    assert result["success"] is False
    assert result["error"]["code"] == "unauthorized"


async def test_the_notes_asked_for_are_always_those_of_the_release_offered_then(
    hass: HomeAssistant, server: FakeServer, hass_ws_client: WebSocketGenerator
) -> None:
    """Work package 44: Home Assistant's dialog asks for the notes once, when it opens. Asked
    again after the offer changed (the server found a newer release when Install was pressed),
    the integration answers with the new offer's notes, whose first line names it."""
    server.release(notes=["v2026.12.03.2: WP40: dashboard rework (#113)"])
    await set_up(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "update/release_notes", "entity_id": UPDATE})
    first = (await client.receive_json())["result"]["release_notes"]
    newer = "v2026.12.04.1"
    server.release(
        latest=newer,
        notes=[
            f"{newer}: Fix: releases wait (#114)",
            "v2026.12.03.2: WP40: dashboard rework (#113)",
        ],
    )
    await reread(hass)

    await client.send_json({"id": 2, "type": "update/release_notes", "entity_id": UPDATE})
    second = (await client.receive_json())["result"]["release_notes"]

    assert (
        as_read(first).splitlines()[0]
        == f"What {LATEST} brings, since the installed {INSTALLED}, newest first:"
    )
    assert as_read(second).splitlines() == [
        f"What {newer} brings, since the installed {INSTALLED}, newest first:",
        "",
        "Installing restarts Home Assistant for about a minute; this page reconnects by itself.",
        "",
        f"- {newer}: Fix: releases wait (#114)",
        "- v2026.12.03.2: WP40: dashboard rework (#113)",
    ]
    assert attributes(hass)["latest_version"] == newer


async def test_an_administrator_installs_and_the_request_names_them(
    hass: HomeAssistant, server: FakeServer, hass_admin_user: MockUser
) -> None:
    server.release()
    await set_up(hass)
    request = await install_answered(hass, server, "accepted", hass_admin_user.id)
    assert request["user"] == hass_admin_user.id
    assert request["release"] == LATEST


async def test_an_automation_installs_without_a_user(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    request = await install_answered(hass, server, "accepted")
    assert request["user"] is None


async def test_an_administrator_skips_only_while_updates_are_manual(
    hass: HomeAssistant, server: FakeServer, hass_admin_user: MockUser
) -> None:
    server.release(auto_update=True)
    await set_up(hass)
    with pytest.raises(HomeAssistantError) as caught:
        await hass.services.async_call(
            "update",
            "skip",
            {"entity_id": UPDATE},
            blocking=True,
            context=Context(user_id=hass_admin_user.id),
        )
    assert caught.value.translation_key == "skip_not_supported"
    server.release(auto_update=False)
    await reread(hass)
    await hass.services.async_call(
        "update",
        "skip",
        {"entity_id": UPDATE},
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    assert state_of(hass) == "off"
    assert attributes(hass)["skipped_version"] == LATEST
    assert server.files() == []


# --- Install -----------------------------------------------------------------------------------


async def test_the_request_is_written_exactly_in_its_format(
    hass: HomeAssistant, server: FakeServer, clock: Clock, hass_admin_user: MockUser
) -> None:
    server.release()
    await set_up(hass)
    task = hass.async_create_task(install(hass, hass_admin_user.id))
    await waiting_request(server)
    assert server.files() == ["request.json"]  # no temporary file is left beside it
    raw = server.request_file.read_text(encoding="utf-8")
    request = json.loads(raw)
    assert list(request) == ["format", "kind", "release", "id", "requested_at", "user"]
    assert request["format"] == 1
    assert type(request["format"]) is int
    assert request["kind"] == "install"
    assert request["release"] == LATEST
    assert re.fullmatch(r"[0-9a-f]{32}", request["id"])
    assert datetime.fromisoformat(request["requested_at"]) == clock.now
    assert request["requested_at"].endswith("+00:00")
    assert request["user"] == hass_admin_user.id
    # While it waits to be taken: in progress, waiting, 0 percent.
    found = await shown_in_progress(hass)
    assert found["stage"] == "waiting"
    assert found["update_percentage"] == 0
    server.answer(server.take(), "accepted")
    await task


async def test_an_accepted_install_shows_its_progress_and_its_end(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    request = await install_answered(hass, server, "accepted", waiting="a backup")
    found = attributes(hass)
    assert found["in_progress"] is True
    assert found["stage"] == "waiting"
    assert "waits for a backup" in found["release_summary"]
    server.run("preparing", ident=request["id"])
    server.answer(request, "accepted")
    await reread(hass)
    assert attributes(hass)["stage"] == "preparing"
    assert attributes(hass)["update_percentage"] == 30
    server.release(installed=LATEST, latest=LATEST)
    server.answer(request, "installed", message=f"Installed {LATEST}")
    await reread(hass)
    found = attributes(hass)
    assert state_of(hass) == "off"
    assert found["in_progress"] is False
    assert found["installed_version"] == LATEST
    assert f"Installed {LATEST} at " in found["release_summary"]


async def test_a_refusal_fails_with_the_servers_reason(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    reason = "an install less than 5 minutes after the last one"
    with pytest.raises(ServiceValidationError) as caught:
        await install_answered(hass, server, "refused", message=reason)
    assert caught.value.translation_key == "refused"
    assert caught.value.translation_placeholders == {"message": reason}
    assert str(caught.value) == f"The server refused the request: {reason}"
    assert attributes(hass)["in_progress"] is False


async def test_a_request_not_taken_in_time_is_withdrawn_and_install_fails(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    with pytest.raises(ServiceValidationError) as caught:
        await install(hass)
    assert caught.value.translation_key == "not_taken"
    message = str(caught.value)
    assert "did not take the request" in message
    assert "cave-update-request.path" in message
    assert COMMAND in message
    assert server.files() == []  # withdrawn: nothing will be installed
    found = attributes(hass)
    assert found["in_progress"] is False
    assert "the server did not take the request" in found["release_summary"]


async def test_a_request_taken_in_the_last_moment_does_not_end_in_an_error(
    hass: HomeAssistant, server: FakeServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    server.release()
    await set_up(hass)
    withdraw = model.withdraw

    def taken_just_before(request_dir: Any, ident: str) -> bool | None:
        request = server.take()  # the server's rename comes first
        result = withdraw(request_dir, ident)
        server.answer(request, "accepted")
        return result

    monkeypatch.setattr(model, "withdraw", taken_just_before)
    await install(hass)
    assert len(server.taken) == 1
    assert attributes(hass)["in_progress"] is True  # the accepted install


async def test_install_is_refused_while_a_run_is_under_way(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.run("preparing")
    await set_up(hass)
    with pytest.raises(HomeAssistantError) as caught:
        await install(hass)
    assert caught.value.translation_key == "update_in_progress"
    assert server.files() == []


async def test_install_is_refused_while_a_request_waits(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    other = {"format": 1, "kind": "check", "id": "f" * 32}
    server.request_file.write_text(json.dumps(other), encoding="utf-8")
    await set_up(hass)
    with pytest.raises(ServiceValidationError) as caught:
        await install(hass)
    assert caught.value.translation_key == "request_waits"
    assert server.waiting() == other


async def test_install_is_refused_when_nothing_is_newer(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release(latest=INSTALLED)
    await set_up(hass)
    with pytest.raises(HomeAssistantError) as caught:
        await install(hass)
    assert caught.value.translation_key == "no_update_available"
    assert server.files() == []


async def test_an_old_request_is_removed_at_setup_and_a_younger_one_left(
    hass: HomeAssistant, server: FakeServer, clock: Clock
) -> None:
    server.release()
    server.old_request(timedelta(minutes=11), dt_util.utcnow())
    await set_up(hass)
    assert server.files() == []


async def test_a_younger_request_is_left_at_setup(hass: HomeAssistant, server: FakeServer) -> None:
    server.release()
    server.old_request(timedelta(minutes=5), dt_util.utcnow())
    await set_up(hass)
    assert server.files() == ["request.json"]


# --- the check ----------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["admin", "partner"])
async def test_check_for_updates_writes_one_check_request(
    hass: HomeAssistant,
    server: FakeServer,
    clock: Clock,
    hass_admin_user: MockUser,
    partner: MockUser,
    who: str,
) -> None:
    user = hass_admin_user if who == "admin" else partner
    server.release(latest=INSTALLED)
    await set_up(hass)
    await update_entity(hass, user.id)
    request = server.waiting()
    assert request is not None
    assert request["kind"] == "check"
    assert request["release"] is None
    assert request["user"] is None  # Home Assistant does not pass the caller to the entity
    found = attributes(hass)
    assert found["stage"] == "checking"
    assert found["in_progress"] is False  # a check is no progress
    assert "Checking for a new release." in found["release_summary"]
    # A second within the minute writes none, and says nothing.
    server.take()
    server.answer(request, "checking")
    await update_entity(hass, user.id)
    assert server.waiting() is None
    # The answer: a newer release.
    clock.advance(20)
    server.release()
    server.answer(request, "checked", newer=True)
    await reread(hass)
    found = attributes(hass)
    assert found["stage"] is None
    assert found["latest_version"] == LATEST
    assert f"{LATEST} is available." in found["release_summary"]
    assert state_of(hass) == "on"
    # A minute from the end of that check, not from its request.
    clock.advance(59)
    await update_entity(hass, user.id)
    assert server.waiting() is None
    clock.advance(2)
    await update_entity(hass, user.id)
    second = server.waiting()
    assert second is not None
    assert second["id"] != request["id"]


@pytest.mark.parametrize("who", ["admin", "partner"])
async def test_the_button_writes_one_check_request_naming_who_pressed(
    hass: HomeAssistant,
    server: FakeServer,
    clock: Clock,
    hass_admin_user: MockUser,
    partner: MockUser,
    who: str,
) -> None:
    user = hass_admin_user if who == "admin" else partner
    server.release(latest=INSTALLED)
    await set_up(hass)
    await press(hass, user.id)
    request = server.waiting()
    assert request is not None
    assert request["kind"] == "check"
    assert request["user"] == user.id
    server.take()
    server.answer(request, "checked", newer=False)
    await reread(hass)
    assert "no newer release." in attributes(hass)["release_summary"]
    clock.advance(30)
    with pytest.raises(ServiceValidationError) as caught:
        await press(hass, user.id)
    assert caught.value.translation_key == "too_soon"
    assert server.waiting() is None


async def test_no_check_while_a_request_waits(hass: HomeAssistant, server: FakeServer) -> None:
    server.release()
    other = {"format": 1, "kind": "install", "id": "f" * 32}
    server.request_file.write_text(json.dumps(other), encoding="utf-8")
    await set_up(hass)
    await update_entity(hass)
    with pytest.raises(ServiceValidationError) as caught:
        await press(hass)
    assert caught.value.translation_key == "request_waits"
    assert server.waiting() == other


@pytest.mark.parametrize("running", ["run", "accepted install"])
async def test_no_check_while_an_update_runs_and_no_word_about_it(
    hass: HomeAssistant, server: FakeServer, running: str
) -> None:
    if running == "run":
        server.run("preparing")
    else:
        server.release()
        server.last(id="a" * 32, release=LATEST, outcome="accepted", waiting="the release check")
    await set_up(hass)
    await update_entity(hass)
    await press(hass)
    assert server.files() == []


async def test_install_is_possible_during_a_check(hass: HomeAssistant, server: FakeServer) -> None:
    server.release()
    await set_up(hass)
    await press(hass)
    check = server.take()
    server.answer(check, "checking")
    await reread(hass)
    assert attributes(hass)["stage"] == "checking"
    request = await install_answered(hass, server, "accepted")
    assert request["kind"] == "install"


async def test_install_during_a_long_check_waits_for_the_check_to_end(
    hass: HomeAssistant, server: FakeServer
) -> None:
    """Review N4: the request service takes the next request only once its check has ended. An
    Install pressed during a check that took longer than Install waits was withdrawn, and the
    refusal blamed the path unit."""
    server.release()
    await set_up(hass)
    await press(hass)
    check = server.take()
    server.answer(check, "checking")
    await reread(hass)
    task = hass.async_create_task(install(hass))
    await waiting_request(server)

    await asyncio.sleep(runtime_module.TAKE_TIMEOUT * 1.5)  # longer than Install waits otherwise
    assert not task.done()
    server.answer(check, "checked", newer=True)
    request = server.take()
    server.answer(request, "accepted")
    await task

    assert request["kind"] == "install"
    assert server.files() == []
    assert attributes(hass)["in_progress"] is True


async def test_install_during_a_check_that_never_ends_is_withdrawn_in_the_end(
    hass: HomeAssistant, server: FakeServer
) -> None:
    """Install's longer wait during a check has its limit, after which it is withdrawn."""
    server.release()
    await set_up(hass)
    await press(hass)
    server.answer(server.take(), "checking")
    await reread(hass)

    with pytest.raises(ServiceValidationError) as caught:
        await asyncio.wait_for(install(hass), timeout=10)

    assert caught.value.translation_key == "not_taken"
    assert server.files() == []


async def test_a_check_request_not_taken_is_withdrawn(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release()
    await set_up(hass)
    await press(hass)
    assert server.waiting() is not None
    for _ in range(200):
        if server.waiting() is None:
            break
        await asyncio.sleep(0.01)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert server.files() == []
    found = attributes(hass)
    assert found["stage"] is None
    assert "Check at " in found["release_summary"]
    assert "the server did not take the request" in found["release_summary"]


# --- the button not set up --------------------------------------------------------------------


@pytest.mark.parametrize("button", [*NOT_READY, None])
async def test_a_button_not_set_up_is_shown_and_refuses_at_once(
    hass: HomeAssistant, server: FakeServer, button: str | None
) -> None:
    if button is None:
        server.remove_release()
    else:
        server.release(button={"state": button, "concerned": ["cave-update-request.path"]})
    await set_up(hass)
    found = issue(hass)
    assert found is not None
    assert found.translation_placeholders is not None
    assert found.translation_placeholders["command"] == COMMAND
    summary = attributes(hass)["release_summary"]
    assert COMMAND in summary
    with pytest.raises(HomeAssistantError) as caught:
        await install(hass)
    if button is not None:  # without a release file Home Assistant itself has nothing to offer
        assert caught.value.translation_key == "not_set_up"
        assert COMMAND in str(caught.value)
    with pytest.raises(ServiceValidationError) as caught:
        await press(hass)
    assert caught.value.translation_key == "not_set_up"
    await update_entity(hass)
    assert server.files() == []
    # The server says ready: the issue is gone, and Install writes its request.
    server.release()
    await reread(hass)
    assert issue(hass) is None
    await install_answered(hass, server, "accepted")
    assert len(server.taken) == 1


async def test_the_servers_names_are_text_in_the_repair_issue(
    hass: HomeAssistant, server: FakeServer
) -> None:
    """Repairs are read as Markdown; the refusal is not and has the name as it is."""
    unit = "[a](http://x.invalid) *b*\u202e.path"
    server.release(button={"state": NOT_READY[0], "concerned": [unit]})
    await set_up(hass)
    found = issue(hass)
    assert found is not None
    assert found.translation_placeholders is not None
    reason = found.translation_placeholders["reason"]
    assert reason == f"{NOT_READY[0]}: {markdown_stranger(cleaned(unit))}"
    assert "](" not in reason
    with pytest.raises(ServiceValidationError) as caught:
        await press(hass)
    assert caught.value.translation_placeholders is not None
    assert unit in caught.value.translation_placeholders["reason"]


async def test_without_systemd_there_is_no_repair_issue(
    hass: HomeAssistant, server: FakeServer
) -> None:
    server.release(button="no-systemd")
    await set_up(hass)
    assert issue(hass) is None
    assert "need the server's systemd units" in attributes(hass)["release_summary"]
    with pytest.raises(ServiceValidationError) as caught:
        await install(hass)
    assert caught.value.translation_key == "no_systemd"
    assert server.files() == []


@pytest.mark.parametrize(
    "situation",
    [
        *NOT_READY,
        "no release file",
        "unreadable",
        "no-systemd",
        "request waits",
        "too soon",
        "runs",
    ],
)
async def test_check_for_updates_never_raises(
    hass: HomeAssistant,
    server: FakeServer,
    caplog: pytest.LogCaptureFixture,
    situation: str,
) -> None:
    """Point a: Home Assistant's "Check for updates" calls update_entity on every update entity;
    whatever the state, it neither fails nor logs an error."""
    if situation in NOT_READY:
        server.release(button=situation)
    elif situation == "unreadable":
        server.write_release_raw("{")
    elif situation == "no-systemd":
        server.release(button="no-systemd")
    elif situation == "runs":
        server.run("starting")
    elif situation != "no release file":
        server.release()
    if situation == "request waits":
        server.request_file.write_text('{"id": "x"}', encoding="utf-8")
    await set_up(hass)
    if situation == "too soon":
        await update_entity(hass)
        server.take()
    before = server.files()
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="custom_components.cave_update"):
        await update_entity(hass)
    assert server.files() == before
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert [r.message for r in caplog.records if r.name == "custom_components.cave_update"]
